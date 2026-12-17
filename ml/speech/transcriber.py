"""Fast "Heard Text" transcription engine powered by faster-whisper (int8, CPU). OWNER: Role 2.

Features (Phase 3 / Phase 4):
- Uses faster-whisper (default: base, compute_type="int8") cached once as a CPU singleton.
- Returns normalized heard text and whether it matches the target word/phrase.
- When USE_MOCK_ML=1 or Whisper fails softly, degrades gracefully without breaking pipeline.
"""
import logging
import os
import re
import threading
from typing import Dict, Optional, Union

import numpy as np

log = logging.getLogger(__name__)

_WHISPER_MODEL = None
_WHISPER_SIZE = None
_WHISPER_LOCK = threading.Lock()

_LANG_TO_ISO = {
    "english": "en",
    "hindi": "hi",
    "french": "fr",
    "sanskrit": "hi",
}


def _normalize_text(text: str) -> str:
    cleaned = re.sub(r"[^\w\s]", "", (text or "").lower(), flags=re.UNICODE)
    return " ".join(cleaned.split())


def words_match(target_text: str, heard_text: str) -> bool:
    """Compare target phrase and Whisper transcript cleanly ignoring case and punctuation."""
    t_norm = _normalize_text(target_text)
    h_norm = _normalize_text(heard_text)
    if not t_norm or not h_norm:
        return False
    return t_norm == h_norm


def _get_whisper_model(model_size: Optional[str] = None):
    global _WHISPER_MODEL, _WHISPER_SIZE
    target_size = (model_size or os.getenv("WHISPER_MODEL_SIZE", "base") or "base").strip()
    if _WHISPER_MODEL is not None and _WHISPER_SIZE == target_size:
        return _WHISPER_MODEL

    with _WHISPER_LOCK:
        if _WHISPER_MODEL is not None and _WHISPER_SIZE == target_size:
            return _WHISPER_MODEL

        from faster_whisper import WhisperModel

        num_threads = int(os.getenv("TORCH_NUM_THREADS") or max(1, (os.cpu_count() or 4) // 2))
        log.info("Loading faster-whisper '%s' (int8, CPU threads=%d)...", target_size, num_threads)
        _WHISPER_MODEL = WhisperModel(
            target_size,
            device="cpu",
            compute_type="int8",
            cpu_threads=num_threads,
        )
        _WHISPER_SIZE = target_size
        return _WHISPER_MODEL


def transcribe_audio(
    audio_or_path: Union[str, np.ndarray],
    target_text: str = "",
    language: str = "english",
    model_size: Optional[str] = None,
) -> Dict[str, Optional[Union[str, bool]]]:
    """Return {heard_text, heard_match, whisper_model} quickly for voice-assistant feedback."""
    use_mock = os.getenv("USE_MOCK_ML", "0") in ("1", "true", "True")
    if use_mock:
        heard = target_text.strip() or "water"
        return {
            "heard_text": heard,
            "heard_match": words_match(target_text, heard) if target_text else True,
            "whisper_model": "mock",
        }

    try:
        from ml.speech.audio_utils import load_audio

        if isinstance(audio_or_path, str):
            audio = load_audio(audio_or_path, sr=16_000)
        else:
            audio = np.asarray(audio_or_path, dtype=np.float32)

        model = _get_whisper_model(model_size)
        iso_lang = _LANG_TO_ISO.get(language.lower().strip(), "en")

        segments, _ = model.transcribe(
            audio,
            language=iso_lang,
            beam_size=1,
            best_of=1,
            condition_on_previous_text=False,
            vad_filter=False,
        )
        heard = " ".join(seg.text.strip() for seg in segments if seg.text).strip()
        return {
            "heard_text": heard,
            "heard_match": words_match(target_text, heard) if target_text else None,
            "whisper_model": os.getenv("WHISPER_MODEL_SIZE", "base"),
        }
    except Exception as exc:
        log.warning("faster-whisper transcription unavailable (%s)", exc)
        return {
            "heard_text": "",
            "heard_match": None,
            "whisper_model": "unavailable",
        }
