"""Tests for audio_utils.py (R2-02, R2-06).
Uses generated audio (sine waves, silence, quiet, clipped) — no real audio needed.
"""
import numpy as np
import pytest
import soundfile as sf
from pathlib import Path

from ml.speech.audio_utils import (
    load_audio,
    trim_silence,
    normalise,
    highpass_filter,
    denoise_audio,
    check_audio_quality,
    preprocess_audio,
    TARGET_SR,
    TARGET_PEAK_DBFS,
)


def _make_sine_wav(
    path: str,
    freq: float = 440.0,
    duration: float = 0.5,
    sr: int = TARGET_SR,
    channels: int = 1,
    amplitude: float = 0.5,
) -> None:
    """Write a synthetic sine-wave WAV file for testing."""
    t = np.linspace(0, duration, int(sr * duration), endpoint=False, dtype=np.float32)
    wave = amplitude * np.sin(2 * np.pi * freq * t)
    if channels > 1:
        wave = np.column_stack([wave] * channels)
    sf.write(path, wave, sr)


class TestLoadAudio:
    def test_loads_mono_16k(self, tmp_path):
        wav = str(tmp_path / "mono.wav")
        _make_sine_wav(wav, sr=TARGET_SR, channels=1)
        audio = load_audio(wav)
        assert audio.ndim == 1
        assert audio.dtype == np.float32
        assert len(audio) == int(TARGET_SR * 0.5)

    def test_stereo_to_mono(self, tmp_path):
        wav = str(tmp_path / "stereo.wav")
        _make_sine_wav(wav, sr=TARGET_SR, channels=2)
        audio = load_audio(wav)
        assert audio.ndim == 1

    def test_resamples_from_44100(self, tmp_path):
        wav = str(tmp_path / "hi_sr.wav")
        _make_sine_wav(wav, sr=44100, channels=1, duration=0.5)
        audio = load_audio(wav, sr=TARGET_SR)
        expected_len = int(TARGET_SR * 0.5)
        assert abs(len(audio) - expected_len) < 100


class TestHighPassFilter:
    def test_attenuates_sub_80hz_rumble(self):
        t = np.linspace(0, 1.0, TARGET_SR, endpoint=False, dtype=np.float32)
        # 25 Hz rumble (below 80 Hz cutoff)
        rumble = 0.5 * np.sin(2 * np.pi * 25 * t)
        # 400 Hz voice tone
        voice = 0.5 * np.sin(2 * np.pi * 400 * t)
        mixed = rumble + voice

        filtered = highpass_filter(mixed, cutoff_hz=80.0, sr=TARGET_SR)
        assert len(filtered) == len(mixed)
        # 25 Hz energy must be substantially reduced
        rumble_only_filtered = highpass_filter(rumble, cutoff_hz=80.0, sr=TARGET_SR)
        assert np.max(np.abs(rumble_only_filtered)) < 0.25 * np.max(np.abs(rumble))


class TestTrimSilence:
    def test_trims_with_padding_preserved(self):
        sr = TARGET_SR
        silence = np.zeros(sr, dtype=np.float32)  # 1s silence
        t = np.linspace(0, 0.4, int(sr * 0.4), endpoint=False, dtype=np.float32)
        tone = 0.6 * np.sin(2 * np.pi * 440 * t)
        audio = np.concatenate([silence, tone, silence])

        trimmed = trim_silence(audio, threshold_db=40.0, pad_ms=150.0, sr=sr)
        assert len(trimmed) < len(audio)
        assert len(trimmed) > len(tone)  # Must include pad_ms margin

    def test_all_silent_never_empty(self):
        silent = np.zeros(TARGET_SR, dtype=np.float32)
        trimmed = trim_silence(silent, threshold_db=40.0, pad_ms=150.0, sr=TARGET_SR)
        assert len(trimmed) > 0  # Guarantees never trimming to empty clip
        assert len(trimmed) <= len(silent)


class TestNormalise:
    def test_peak_scales_to_minus_3_dbfs(self):
        audio = np.array([0.0, 0.25, -0.5, 0.1], dtype=np.float32)
        normed = normalise(audio, target_dbfs=-3.0)
        expected_peak = 10.0 ** (-3.0 / 20.0)  # ~0.707945
        assert pytest.approx(float(np.max(np.abs(normed))), abs=1e-4) == expected_peak

    def test_silent_unchanged(self):
        silent = np.zeros(100, dtype=np.float32)
        normed = normalise(silent)
        assert np.allclose(normed, silent)


class TestCheckAudioQuality:
    def test_normal_clean_audio(self):
        t = np.linspace(0, 1.0, TARGET_SR, endpoint=False, dtype=np.float32)
        wave = 0.6 * np.sin(2 * np.pi * 350 * t)
        q = check_audio_quality(wave, sr=TARGET_SR)
        assert q["ok"] is True
        assert q["usable"] is True
        assert q["issues"] == []
        assert q["duration"] == 1.0
        assert q["peak"] > 0.5
        assert q["status"] == "good"
        assert "Sounded clear" in q["message"]

    def test_too_quiet_audio(self):
        t = np.linspace(0, 1.0, TARGET_SR, endpoint=False, dtype=np.float32)
        wave = 0.005 * np.sin(2 * np.pi * 350 * t)  # Very faint
        q = check_audio_quality(wave, sr=TARGET_SR)
        assert q["ok"] is False
        assert q["usable"] is False
        assert "too_quiet" in q["issues"]
        assert q["status"] == "too_quiet"
        assert "Too quiet" in q["message"]

    def test_silent_audio(self):
        silent = np.zeros(TARGET_SR, dtype=np.float32)
        q = check_audio_quality(silent, sr=TARGET_SR)
        assert q["ok"] is False
        assert q["usable"] is False
        assert q["status"] == "too_quiet"

    def test_too_short_audio(self):
        # 0.15s clip (< 0.3s)
        t = np.linspace(0, 0.15, int(TARGET_SR * 0.15), endpoint=False, dtype=np.float32)
        wave = 0.5 * np.sin(2 * np.pi * 350 * t)
        q = check_audio_quality(wave, sr=TARGET_SR)
        assert q["ok"] is False
        assert q["usable"] is False
        assert "too_short" in q["issues"]
        assert q["status"] == "too_short"
        assert "too short" in q["message"]

    def test_clipped_audio(self):
        t = np.linspace(0, 1.0, TARGET_SR, endpoint=False, dtype=np.float32)
        wave = 1.8 * np.sin(2 * np.pi * 350 * t)
        # Severe clipping: over 3% samples clamped at +/- 1.0
        clipped = np.clip(wave, -1.0, 1.0)
        q = check_audio_quality(clipped, sr=TARGET_SR)
        assert q["ok"] is False
        assert q["usable"] is False
        assert "clipping" in q["issues"]
        assert q["status"] == "clipping"
        assert "clipping" in q["message"]

    def test_noisy_low_snr_audio(self):
        rng = np.random.default_rng(42)
        noise = (0.18 * rng.standard_normal(TARGET_SR)).astype(np.float32)
        q = check_audio_quality(noise, sr=TARGET_SR)
        assert q["ok"] is False
        assert "low_snr" in q["issues"]
        assert q["status"] == "noisy"


class TestDenoiseAudio:
    def test_denoise_preserves_length_and_runs_cleanly(self):
        rng = np.random.default_rng(7)
        t = np.linspace(0, 1.0, TARGET_SR, endpoint=False, dtype=np.float32)
        noise = 0.03 * rng.standard_normal(TARGET_SR).astype(np.float32)
        tone = 0.4 * np.sin(2 * np.pi * 440 * t)
        # Keep first 350ms noisy silence followed by tone
        tone[: int(0.35 * TARGET_SR)] = 0.0
        noisy_speech = noise + tone
        denoised = denoise_audio(noisy_speech, sr=TARGET_SR, prop_decrease=0.8)
        assert denoised.dtype == np.float32
        assert len(denoised) == len(noisy_speech)
        assert float(np.max(np.abs(denoised))) > 0.05


class TestPreprocessAudio:
    def test_preprocess_usable_chain(self):
        t = np.linspace(0, 0.8, int(TARGET_SR * 0.8), endpoint=False, dtype=np.float32)
        wave = 0.4 * np.sin(2 * np.pi * 400 * t)
        normed, q = preprocess_audio(wave, sr=TARGET_SR)
        assert q["ok"] is True
        expected_peak = 10.0 ** (-3.0 / 20.0)
        assert pytest.approx(float(np.max(np.abs(normed))), abs=1e-3) == expected_peak
