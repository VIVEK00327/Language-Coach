"""Glue: audio + text + language (+ accent) -> AssessmentResult. OWNER: Role 1.
Coordinates audio preprocessing + quality gate, eSpeak NG en-us/en-gb references,
single-pass wav2vec2 CTC log-probabilities + Faster-Whisper heard text,
and forced-alignment GOP scoring with per-stage timing telemetry.
"""
import logging
import os
import time
from typing import Optional

from ml.contracts import AssessmentResult
from ml.reference.reference_phonemes import get_reference_alternatives
from ml.speech.recognizer import recognize_phonemes
from ml.speech.audio_utils import load_audio, check_audio_quality, preprocess_audio
from ml.speech.transcriber import transcribe_audio
from ml.scoring.scorer import score_with_alternatives, generate_feedback

log = logging.getLogger(__name__)


def assess(
    audio_path: str,
    target_text: str,
    language: str,
    accent_mode: Optional[str] = None,
) -> AssessmentResult:
    start_total = time.perf_counter()
    language = language.lower().strip()
    accent = (accent_mode or os.getenv("TARGET_ACCENT", "standard") or "standard").lower().strip()
    words_list = target_text.split()

    # Stage 0: Audio load + quality gate + preprocessing ONCE
    t0 = time.perf_counter()
    if os.path.exists(audio_path):
        raw_audio = load_audio(audio_path, sr=16_000)
        normed_audio, quality = preprocess_audio(raw_audio, sr=16_000)
    else:
        normed_audio = None
        quality = {
            "ok": True,
            "usable": True,
            "status": "good",
            "issues": [],
            "message": "Sounded clear",
            "duration": 1.0,
            "duration_sec": 1.0,
            "peak": 0.5,
            "peak_dbfs": -3.0,
            "rms_dbfs": -12.0,
            "snr_db": 25.0,
            "clipped_ratio": 0.0,
        }
    t_prep = time.perf_counter() - t0
    log.info("Stage [audio_prep] took %.4f s for '%s' (%s)", t_prep, target_text, language)

    # Stage 1: Reference phoneme alternatives (en-us & en-gb for English, LRU cached)
    t0 = time.perf_counter()
    alternatives = get_reference_alternatives(target_text, language)
    t_ref = time.perf_counter() - t0
    log.info("Stage [reference] took %.4f s for '%s' (%s)", t_ref, target_text, language)

    # Stage 2: Single-pass wav2vec2 CTC inference + Faster-Whisper heard text
    t0 = time.perf_counter()
    spoken, confidences, log_probs, vocab = recognize_phonemes(
        audio_path,
        language,
        audio_array=normed_audio,
        return_details=True,
    )
    whisper_info = transcribe_audio(
        normed_audio if normed_audio is not None else audio_path,
        target_text=target_text,
        language=language,
    )
    heard_text = str(whisper_info.get("heard_text") or "")
    heard_match = whisper_info.get("heard_match")
    t_rec = time.perf_counter() - t0
    log.info("Stage [recognizer+whisper] took %.4f s for '%s' (%s)", t_rec, target_text, language)

    # Stage 3: Forced-alignment GOP (with SequenceMatcher fallback) + decisive feedback
    t0 = time.perf_counter()
    overall, word_results, scoring_method, matched_variety = score_with_alternatives(
        words=words_list,
        alternatives=alternatives,
        spoken=spoken,
        confidences=confidences,
        log_probs=log_probs,
        vocab=vocab,
        accent_mode=accent,
        language=language,
    )
    feedback = generate_feedback(
        word_results,
        heard_text=heard_text,
        heard_match=heard_match,
        target_text=target_text,
        language=language,
    )
    t_score = time.perf_counter() - t0
    log.info("Stage [scoring:%s] took %.4f s for '%s' (%s)", scoring_method, t_score, target_text, language)

    total_time = time.perf_counter() - start_total
    log.info("Total assessment pipeline took %.4f s", total_time)

    timing_dict = {
        "audio_prep_sec": round(t_prep, 4),
        "reference_sec": round(t_ref, 4),
        "recognizer_sec": round(t_rec, 4),
        "scoring_sec": round(t_score, 4),
        "total_sec": round(total_time, 4),
    }

    return AssessmentResult(
        language=language,
        target_text=target_text,
        overall_score=overall,
        words=word_results,
        feedback=feedback,
        timing=timing_dict,
        audio_quality=quality,
        heard_text=heard_text,
        heard_match=heard_match,
        scoring_method=scoring_method,
        accent_mode=accent,
        matched_variety=matched_variety,
    )
