"""Audio loading, quality assessment, and preprocessing utilities. OWNER: Role 2.

Provides functions for robust speech audio pipeline:
  load_audio          – load audio file as 16 kHz mono float32 numpy array
  highpass_filter     – 80 Hz high-pass filter to remove DC rumble and low-frequency pops
  trim_silence        – gentle silence trimming (top_db=40) with 150 ms padding
  normalise           – peak-normalise waveform to approximately -3 dBFS (~0.7079)
  check_audio_quality – assess quietness, clipping, duration, and SNR before scoring
  preprocess_audio    – combined quality check + filtering + trimming + normalisation
"""
import logging
from pathlib import Path
from typing import Dict, Tuple, Union

import numpy as np

log = logging.getLogger(__name__)

TARGET_SR = 16_000  # 16 kHz standard sample rate for acoustic speech models
TARGET_PEAK_DBFS = -3.0  # -3 dBFS target amplitude (~0.707945)


def load_audio(path: Union[str, Path], sr: int = TARGET_SR) -> np.ndarray:
    """Load an audio file and return a 1-D float32 array at *sr* Hz.

    Uses soundfile (fast, no external ffmpeg required for RIFF WAV).
    Stereo is downmixed to mono by averaging channels.
    """
    import soundfile as sf

    data, file_sr = sf.read(str(path), dtype="float32", always_2d=True)
    # Downmix to mono: average across channels (axis 1)
    if data.shape[1] > 1:
        data = data.mean(axis=1)
    else:
        data = data[:, 0]

    # Resample if sample rate differs
    if file_sr != sr:
        import librosa
        data = librosa.resample(data, orig_sr=file_sr, target_sr=sr)
        log.debug("Resampled %s from %d Hz to %d Hz", path, file_sr, sr)

    return data.astype(np.float32)


def highpass_filter(audio: np.ndarray, cutoff_hz: float = 80.0, sr: int = TARGET_SR) -> np.ndarray:
    """Apply a Butterworth high-pass filter around 80 Hz to remove DC rumble and mic pops."""
    if len(audio) < 32:
        return audio

    try:
        from scipy.signal import butter, sosfilt
        # 4th-order Butterworth high-pass filter
        sos = butter(4, cutoff_hz, btype="highpass", fs=sr, output="sos")
        filtered = sosfilt(sos, audio).astype(np.float32)
        return filtered
    except Exception as exc:
        log.warning("highpass_filter fallback: %s", exc)
        return audio


def trim_silence(
    audio: np.ndarray,
    threshold_db: float = 40.0,
    frame_length: int = 2048,
    hop_length: int = 512,
    pad_ms: float = 150.0,
    sr: int = TARGET_SR,
) -> np.ndarray:
    """Remove leading and trailing silence gently.

    *threshold_db*: dB below peak amplitude treated as silence (default 40 dB).
    *pad_ms*: duration in milliseconds (default 150 ms) kept before and after speech,
              ensuring soft voiceless onsets/codas (/s/, /ʃ/, /f/, /θ/) are never truncated.
    Guarantees: Never returns an empty clip. If silence detector trims to empty, returns original audio.
    """
    if len(audio) == 0:
        return audio

    import librosa

    try:
        _, index = librosa.effects.trim(
            audio, top_db=threshold_db, frame_length=frame_length, hop_length=hop_length
        )
        pad_samples = int((pad_ms / 1000.0) * sr)
        start_idx = max(0, index[0] - pad_samples)
        end_idx = min(len(audio), index[1] + pad_samples)

        trimmed = audio[start_idx:end_idx]
        if len(trimmed) == 0:
            log.warning("trim_silence produced empty array, preserving untrimmed audio.")
            return audio
        return trimmed.astype(np.float32)
    except Exception as exc:
        log.warning("trim_silence error (%s), returning original audio.", exc)
        return audio


def normalise(audio: np.ndarray, target_dbfs: float = TARGET_PEAK_DBFS) -> np.ndarray:
    """Peak-normalise a waveform to approximately *target_dbfs* (default -3 dBFS ~= 0.7079).

    If the signal is all zeros or near silence, returns it unchanged.
    """
    if len(audio) == 0:
        return audio

    peak = float(np.max(np.abs(audio)))
    if peak < 1e-8:
        return audio

    target_peak = 10.0 ** (target_dbfs / 20.0)  # -3 dBFS -> 0.70794578
    scale = target_peak / peak
    return (audio * scale).astype(np.float32)


def check_audio_quality(audio: np.ndarray, sr: int = TARGET_SR) -> Dict[str, Union[bool, str, float]]:
    """Analyze audio quality before running speech recognition and scoring.

    Detects:
      - Too short (< 0.3s)
      - Too long (> 15.0s)
      - Too quiet (peak < 0.025 or RMS < -42 dBFS)
      - Severe microphone clipping (samples pinned near +/-1.0)
      - High background noise (low signal-to-noise estimate)

    Returns a dictionary with:
      usable: bool (False if audio cannot be evaluated reliably)
      status: str ("good" | "too_quiet" | "clipping" | "too_short" | "too_long" | "noisy")
      message: str (User-friendly diagnosis to display in the UI)
    """
    duration = float(len(audio)) / float(sr)
    if len(audio) == 0:
        return {
            "usable": False,
            "status": "too_quiet",
            "message": "Recording is empty, please speak into your microphone.",
            "duration_sec": 0.0,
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

    # Signal-to-noise ratio estimation using frame energies
    snr_db = 25.0
    crest_factor = float(peak / max(1e-8, rms))
    if len(audio) >= 1024:
        frame_len = 512
        hop = 256
        num_frames = (len(audio) - frame_len) // hop + 1
        if num_frames > 4:
            frame_energies = []
            for i in range(num_frames):
                frame = audio[i * hop : i * hop + frame_len]
                fe = float(np.mean(frame ** 2))
                frame_energies.append(fe)
            frame_energies = np.array(frame_energies)
            # Estimate noise floor from quietest 15% and signal peak from loudest 15%
            p_noise = float(np.percentile(frame_energies, 15))
            p_speech = float(np.percentile(frame_energies, 85))
            if p_noise <= 1e-4:
                # Noise floor is virtually silent (clean room or direct tone)
                snr_db = 30.0
            elif p_speech > p_noise * 2.5:
                # Clear speech contrast over noise floor
                snr_db = 10.0 * np.log10(p_speech / max(1e-8, p_noise))
            elif crest_factor < 2.0:
                # Uniform clean periodic harmonic signal (e.g. test tone or sustained vowel)
                snr_db = 25.0
            else:
                # Random background noise floor (fan, traffic, hiss)
                snr_db = max(0.0, 10.0 * np.log10(max(1.0, p_speech / max(1e-8, p_noise))))

    # Diagnostic decision rules
    if duration < 0.3:
        return {
            "usable": False,
            "status": "too_short",
            "message": "Recording too short (under 0.3s), please speak the full word.",
            "duration_sec": round(duration, 3),
            "peak_dbfs": round(peak_dbfs, 1),
            "rms_dbfs": round(rms_dbfs, 1),
            "snr_db": round(snr_db, 1),
            "clipped_ratio": round(clipped_ratio, 4),
        }

    if duration > 15.0:
        return {
            "usable": False,
            "status": "too_long",
            "message": f"Recording too long ({duration:.1f}s, max limit is 15.0s), please keep practice clips concise.",
            "duration_sec": round(duration, 3),
            "peak_dbfs": round(peak_dbfs, 1),
            "rms_dbfs": round(rms_dbfs, 1),
            "snr_db": round(snr_db, 1),
            "clipped_ratio": round(clipped_ratio, 4),
        }

    if peak < 0.025 or rms_dbfs < -42.0:
        return {
            "usable": False,
            "status": "too_quiet",
            "message": "Too quiet, move closer to your microphone.",
            "duration_sec": round(duration, 3),
            "peak_dbfs": round(peak_dbfs, 1),
            "rms_dbfs": round(rms_dbfs, 1),
            "snr_db": round(snr_db, 1),
            "clipped_ratio": round(clipped_ratio, 4),
        }

    if clipped_ratio > 0.03:
        # Over 3% samples severely clipped
        return {
            "usable": False,
            "status": "clipping",
            "message": "Microphone clipping detected, please lower input volume or speak slightly further away.",
            "duration_sec": round(duration, 3),
            "peak_dbfs": round(peak_dbfs, 1),
            "rms_dbfs": round(rms_dbfs, 1),
            "snr_db": round(snr_db, 1),
            "clipped_ratio": round(clipped_ratio, 4),
        }

    if snr_db < 4.0 and peak_dbfs > -25.0:
        # High background noise floor
        return {
            "usable": False,
            "status": "noisy",
            "message": "Background noise detected, please record in a quieter space.",
            "duration_sec": round(duration, 3),
            "peak_dbfs": round(peak_dbfs, 1),
            "rms_dbfs": round(rms_dbfs, 1),
            "snr_db": round(snr_db, 1),
            "clipped_ratio": round(clipped_ratio, 4),
        }

    # Audio is usable and clean
    quality_message = "Sounded clear"
    if snr_db < 7.0:
        quality_message = "Sounded clear (mild background noise)"

    return {
        "usable": True,
        "status": "good",
        "message": quality_message,
        "duration_sec": round(duration, 3),
        "peak_dbfs": round(peak_dbfs, 1),
        "rms_dbfs": round(rms_dbfs, 1),
        "snr_db": round(snr_db, 1),
        "clipped_ratio": round(clipped_ratio, 4),
    }


def preprocess_audio(audio: np.ndarray, sr: int = TARGET_SR) -> Tuple[np.ndarray, Dict[str, Union[bool, str, float]]]:
    """Execute end-to-end audio pipeline: quality check, highpass filter, gentle trim, -3 dBFS normalisation."""
    quality = check_audio_quality(audio, sr=sr)
    if not quality["usable"]:
        return audio, quality

    # 1. 80 Hz high-pass filter
    filtered = highpass_filter(audio, cutoff_hz=80.0, sr=sr)

    # 2. Gentle silence trimming (top_db=40, pad=150ms)
    trimmed = trim_silence(filtered, threshold_db=40.0, pad_ms=150.0, sr=sr)

    # 3. Peak-normalise to -3 dBFS
    normed = normalise(trimmed, target_dbfs=TARGET_PEAK_DBFS)

    return normed, quality
