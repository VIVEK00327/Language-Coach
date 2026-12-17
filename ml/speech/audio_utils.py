"""Audio loading, spectral denoising, Silero VAD trimming, and quality gate. OWNER: Role 2.

Provides functions for robust speech audio pipeline:
  load_audio          – load audio file as 16 kHz mono float32 numpy array
  highpass_filter     – 80 Hz high-pass filter to remove DC rumble and low-frequency pops
  denoise_audio       – non-stationary spectral gating (noisereduce, prop_decrease=0.8)
  trim_silence        – Silero VAD speech segmentation with 200 ms padding (librosa fallback top_db=35)
  normalise           – peak-normalise waveform to approximately -3 dBFS (~0.7079)
  check_audio_quality – quality gate returning {ok, issues, snr_db, peak, duration} + UI status fields
  preprocess_audio    – end-to-end preprocessing chain
"""
import logging
import os
import threading
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Union

import numpy as np

log = logging.getLogger(__name__)

TARGET_SR = 16_000
TARGET_PEAK_DBFS = -3.0

_SILERO_MODEL = None
_SILERO_FAILED = False
_SILERO_LOCK = threading.Lock()


def load_audio(path: Union[str, Path], sr: int = TARGET_SR) -> np.ndarray:
    """Load an audio file and return a 1-D float32 array at *sr* Hz.

    Uses soundfile (fast, no external ffmpeg required for RIFF WAV).
    Stereo is downmixed to mono by averaging channels.
    """
    import soundfile as sf

    data, file_sr = sf.read(str(path), dtype="float32", always_2d=True)
    if data.shape[1] > 1:
        data = data.mean(axis=1)
    else:
        data = data[:, 0]

    if file_sr != sr:
        import librosa
        data = librosa.resample(data, orig_sr=file_sr, target_sr=sr)
        log.debug("Resampled %s from %d Hz to %d Hz", path, file_sr, sr)

    return data.astype(np.float32)


def highpass_filter(audio: np.ndarray, cutoff_hz: float = 80.0, sr: int = TARGET_SR) -> np.ndarray:
    """Apply a 4th-order Butterworth high-pass filter around 80 Hz."""
    if len(audio) < 32:
        return audio
    try:
        from scipy.signal import butter, sosfilt
        sos = butter(4, cutoff_hz, btype="highpass", fs=sr, output="sos")
        return sosfilt(sos, audio).astype(np.float32)
    except Exception as exc:
        log.warning("highpass_filter fallback: %s", exc)
        return audio


def _extract_noise_profile(audio: np.ndarray, sr: int = TARGET_SR) -> Optional[np.ndarray]:
    """Select quietest 20% of frames (or initial 300 ms) for non-stationary spectral gating."""
    if len(audio) < 1024:
        return None

    frame_len = 512
    hop = 256
    num_frames = (len(audio) - frame_len) // hop + 1
    if num_frames < 5:
        first_300ms = min(len(audio), int(0.3 * sr))
        return audio[:first_300ms] if first_300ms >= 256 else None

    frame_energies = np.array(
        [float(np.mean(audio[i * hop : i * hop + frame_len] ** 2)) for i in range(num_frames)],
        dtype=np.float32,
    )
    k = max(2, int(np.ceil(0.20 * num_frames)))
    quiet_indices = np.argsort(frame_energies)[:k]
    quiet_segments = [audio[idx * hop : idx * hop + frame_len] for idx in sorted(quiet_indices)]
    quiet_clip = np.concatenate(quiet_segments)

    # Also inspect first 300 ms: if its RMS is comparable to quietest frames, prefer contiguous prefix
    n_300 = min(len(audio), int(0.3 * sr))
    if n_300 >= frame_len:
        prefix_energy = float(np.mean(audio[:n_300] ** 2))
        quiet_med = float(np.median(frame_energies[quiet_indices]))
        if prefix_energy <= max(1e-8, quiet_med * 1.5):
            return audio[:n_300]

    return quiet_clip if len(quiet_clip) >= 512 else audio[:n_300]


def denoise_audio(
    audio: np.ndarray,
    sr: int = TARGET_SR,
    prop_decrease: float = 0.8,
) -> np.ndarray:
    """Reduce background noise gently using spectral gating (noisereduce).

    Uses stationary=False and a noise profile estimated from the initial 300 ms
    or the quietest 20% of frames so fricatives (/s/, /ʃ/, /f/, /θ/) stay intact.
    """
    if len(audio) < 1024 or float(np.max(np.abs(audio))) < 1e-6:
        return audio

    try:
        import noisereduce as nr

        noise_clip = _extract_noise_profile(audio, sr=sr)
        if noise_clip is not None and len(noise_clip) >= 512:
            reduced = nr.reduce_noise(
                y=audio,
                sr=sr,
                y_noise=noise_clip,
                stationary=False,
                prop_decrease=prop_decrease,
            )
        else:
            reduced = nr.reduce_noise(
                y=audio,
                sr=sr,
                stationary=False,
                prop_decrease=prop_decrease,
            )
        if np.isnan(reduced).any() or np.max(np.abs(reduced)) < 1e-8:
            return audio
        return reduced.astype(np.float32)
    except Exception as exc:
        log.warning("denoise_audio fallback (%s), using original audio.", exc)
        return audio


def _get_silero_vad():
    """Load and cache bundled Silero VAD model once (zero network needed)."""
    global _SILERO_MODEL, _SILERO_FAILED
    if _SILERO_MODEL is not None:
        return _SILERO_MODEL
    if _SILERO_FAILED:
        return None
    with _SILERO_LOCK:
        if _SILERO_MODEL is not None:
            return _SILERO_MODEL
        if _SILERO_FAILED:
            return None
        try:
            from silero_vad import load_silero_vad
            _SILERO_MODEL = load_silero_vad()
            log.info("Loaded Silero VAD model.")
            return _SILERO_MODEL
        except Exception as exc:
            _SILERO_FAILED = True
            log.warning("Silero VAD unavailable (%s); falling back to librosa trim.", exc)
            return None


def trim_silence(
    audio: np.ndarray,
    threshold_db: float = 35.0,
    frame_length: int = 2048,
    hop_length: int = 512,
    pad_ms: float = 200.0,
    sr: int = TARGET_SR,
) -> np.ndarray:
    """Trim leading and trailing silence using Silero VAD (200 ms pad), falling back to librosa.

    Guarantees: Never returns an empty array. Soft voiceless starts (/s/, /ʃ/, /f/, /θ/)
    are protected by >= 200 ms padding on both sides.
    """
    if len(audio) == 0:
        return audio

    pad_samples = int((pad_ms / 1000.0) * sr)

    # 1. Try Silero VAD segmentation
    vad_model = _get_silero_vad()
    if vad_model is not None and sr == 16_000 and len(audio) >= 512:
        try:
            import torch
            from silero_vad import get_speech_timestamps

            tensor = torch.from_numpy(audio.astype(np.float32))
            timestamps = get_speech_timestamps(
                tensor,
                vad_model,
                sampling_rate=sr,
                threshold=0.35,
                min_speech_duration_ms=100,
                speech_pad_ms=int(pad_ms),
            )
            if timestamps:
                start_idx = max(0, int(timestamps[0]["start"]) - pad_samples // 2)
                end_idx = min(len(audio), int(timestamps[-1]["end"]) + pad_samples // 2)
                trimmed = audio[start_idx:end_idx]
                if len(trimmed) > 0:
                    return trimmed.astype(np.float32)
        except Exception as vad_exc:
            log.debug("Silero VAD trim fallback to librosa: %s", vad_exc)

    # 2. Fallback: librosa energy-based trim with top_db=35 and 200 ms padding
    try:
        import librosa

        _, index = librosa.effects.trim(
            audio, top_db=threshold_db, frame_length=frame_length, hop_length=hop_length
        )
        start_idx = max(0, int(index[0]) - pad_samples)
        end_idx = min(len(audio), int(index[1]) + pad_samples)
        trimmed = audio[start_idx:end_idx]
        if len(trimmed) == 0:
            log.warning("trim_silence produced empty array, preserving untrimmed audio.")
            return audio
        return trimmed.astype(np.float32)
    except Exception as exc:
        log.warning("trim_silence error (%s), returning original audio.", exc)
        return audio


def normalise(audio: np.ndarray, target_dbfs: float = TARGET_PEAK_DBFS) -> np.ndarray:
    """Peak-normalise a waveform to *target_dbfs* (default -3 dBFS ~= 0.7079)."""
    if len(audio) == 0:
        return audio

    peak = float(np.max(np.abs(audio)))
    if peak < 1e-8:
        return audio

    target_peak = 10.0 ** (target_dbfs / 20.0)
    scale = target_peak / peak
    return (audio * scale).astype(np.float32)


def check_audio_quality(
    audio: np.ndarray, sr: int = TARGET_SR
) -> Dict[str, Union[bool, str, float, List[str]]]:
    """Quality gate evaluating usability, issues list, SNR, peak, and duration."""
    duration = float(len(audio)) / float(sr) if sr > 0 else 0.0

    if len(audio) == 0:
        return {
            "ok": False,
            "usable": False,
            "status": "too_quiet",
            "issues": ["silent"],
            "message": "Recording is empty, please record again.",
            "duration": 0.0,
            "duration_sec": 0.0,
            "peak": 0.0,
            "peak_dbfs": -100.0,
            "rms_dbfs": -100.0,
            "snr_db": 0.0,
            "clipped_ratio": 0.0,
        }

    peak = float(np.max(np.abs(audio)))
    peak_dbfs = 20.0 * np.log10(max(1e-8, peak))

    mean_square = float(np.mean(audio ** 2))
    rms = np.sqrt(mean_square)
    rms_dbfs = 20.0 * np.log10(max(1e-8, rms))

    clipped_count = np.sum(np.abs(audio) >= 0.985)
    clipped_ratio = float(clipped_count) / float(len(audio))

    # Frame-level SNR estimation
    snr_db = 25.0
    crest_factor = float(peak / max(1e-8, rms))
    if len(audio) >= 1024:
        frame_len = 512
        hop = 256
        num_frames = (len(audio) - frame_len) // hop + 1
        if num_frames > 4:
            frame_energies = np.array(
                [float(np.mean(audio[i * hop : i * hop + frame_len] ** 2)) for i in range(num_frames)]
            )
            p_noise = float(np.percentile(frame_energies, 15))
            p_speech = float(np.percentile(frame_energies, 85))
            if p_noise <= 1e-4:
                snr_db = 30.0
            elif p_speech > p_noise * 2.5:
                snr_db = 10.0 * np.log10(p_speech / max(1e-8, p_noise))
            elif crest_factor < 2.0:
                snr_db = 25.0
            else:
                snr_db = max(0.0, 10.0 * np.log10(max(1.0, p_speech / max(1e-8, p_noise))))

    issues: List[str] = []
    primary_status = "good"
    message = "Sounded clear"

    if duration < 0.3:
        issues.append("too_short")
        primary_status = "too_short"
        message = "Recording too short (under 0.3s), please record again and speak the full word."
    elif duration > 15.0:
        issues.append("too_long")
        primary_status = "too_long"
        message = f"Recording too long ({duration:.1f}s, max limit is 15.0s), please record again."

    if peak < 0.025 or rms_dbfs < -42.0:
        issues.append("too_quiet")
        if primary_status == "good":
            primary_status = "too_quiet"
            message = "Too quiet — move closer or raise Windows mic input volume, and please record again."

    if clipped_ratio > 0.03:
        issues.append("clipping")
        if primary_status == "good":
            primary_status = "clipping"
            message = "Microphone clipping detected — lower input volume or step back, and please record again."

    if snr_db < 4.0 and peak_dbfs > -25.0:
        issues.append("low_snr")
        if primary_status == "good":
            primary_status = "noisy"
            message = "Too much background noise (low SNR), please record again in a quieter room."

    ok = len(issues) == 0
    if ok and snr_db < 7.0:
        message = "Sounded clear (mild background noise)"

    return {
        "ok": ok,
        "usable": ok,
        "status": primary_status,
        "issues": issues,
        "message": message,
        "duration": round(duration, 3),
        "duration_sec": round(duration, 3),
        "peak": round(peak, 4),
        "peak_dbfs": round(peak_dbfs, 1),
        "rms_dbfs": round(rms_dbfs, 1),
        "snr_db": round(snr_db, 1),
        "clipped_ratio": round(clipped_ratio, 4),
    }


def preprocess_audio(
    audio: np.ndarray,
    sr: int = TARGET_SR,
    enable_denoise: Optional[bool] = None,
) -> Tuple[np.ndarray, Dict[str, Union[bool, str, float, List[str]]]]:
    """Run quality gate, 80 Hz HPF, optional spectral denoise, Silero VAD trim, -3 dBFS normalise."""
    quality = check_audio_quality(audio, sr=sr)
    if not quality["ok"]:
        return audio, quality

    use_denoise = (
        enable_denoise
        if enable_denoise is not None
        else os.getenv("USE_DENOISE", "0") in ("1", "true", "True")
    )

    # 1. 80 Hz high-pass filter
    proc = highpass_filter(audio, cutoff_hz=80.0, sr=sr)

    # 2. Optional spectral gating denoise (only enabled via USE_DENOISE=1 or A/B flag)
    if use_denoise:
        proc = denoise_audio(proc, sr=sr, prop_decrease=0.8)

    # 3. Silero VAD (or librosa top_db=35) trim with 200 ms padding
    proc = trim_silence(proc, threshold_db=35.0, pad_ms=200.0, sr=sr)

    # 4. Peak-normalise to -3 dBFS
    normed = normalise(proc, target_dbfs=TARGET_PEAK_DBFS)

    return normed, quality
