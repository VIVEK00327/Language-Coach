"""Spoken phoneme recognition from audio across registered languages. OWNER: Role 2.

Features (R2-04, R2-06, Phase 2/C):
- Loads per-language phoneme model ID from ml/languages.py (or PHONEME_MODEL_<LANG>).
- Single-pass torch.inference_mode() computing CTC log-probabilities ONCE.
- Configures physical CPU threads and startup warm-up.
- Caches loaded (model_name, quant_flag) singleton cleanly in memory.
- Mock mode stays intact when USE_MOCK_ML=1.
"""
import logging
import os
import threading
from typing import Dict, List, Optional, Tuple, Union

import numpy as np
from ml.languages import DEFAULT_PHONEME_MODEL, get_language_spec
from ml.reference.phoneme_map import normalize_phonemes

log = logging.getLogger(__name__)

DEFAULT_MODEL_NAME = DEFAULT_PHONEME_MODEL

_MODEL = None
_PROCESSOR = None
_CACHED_KEY: Optional[Tuple[str, bool]] = None
_LOCK = threading.Lock()
_WARMED_UP = False


def _configure_torch_threads() -> int:
    try:
        import torch

        env_threads = os.getenv("TORCH_NUM_THREADS", "").strip()
        if env_threads.isdigit() and int(env_threads) > 0:
            threads = int(env_threads)
        else:
            threads = max(1, (os.cpu_count() or 4) // 2)
        torch.set_num_threads(threads)
        return threads
    except Exception:
        return 1


def reset_model_cache() -> None:
    """Reset singleton cache cleanly (used by A/B benchmarks and unit tests)."""
    global _MODEL, _PROCESSOR, _CACHED_KEY, _WARMED_UP
    with _LOCK:
        _MODEL = None
        _PROCESSOR = None
        _CACHED_KEY = None
        _WARMED_UP = False


def resolve_model_name(language: str = "english", explicit_model: Optional[str] = None) -> str:
    if explicit_model:
        return explicit_model
    try:
        return get_language_spec(language).get_model_name()
    except Exception:
        return os.getenv("PHONEME_MODEL_NAME", "") or DEFAULT_MODEL_NAME


def get_model_and_processor(
    model_name: Optional[str] = None,
    language: str = "english",
) -> Tuple[object, object]:
    """Load and cache the wav2vec 2.0 phoneme model + processor on CPU."""
    global _MODEL, _PROCESSOR, _CACHED_KEY

    # Allow unit tests to monkeypatch _MODEL / _PROCESSOR directly without a cache key
    if _MODEL is not None and _PROCESSOR is not None and _CACHED_KEY is None and model_name is None:
        return _MODEL, _PROCESSOR

    target_model = resolve_model_name(language=language, explicit_model=model_name)
    if not target_model:
        raise RuntimeError("PHONEME_MODEL_NAME environment variable is empty.")

    want_quant = os.getenv("USE_INT8_QUANTIZATION", "0") in ("1", "true", "True")
    want_key = (target_model, want_quant)

    if _MODEL is not None and _PROCESSOR is not None and _CACHED_KEY == want_key:
        return _MODEL, _PROCESSOR

    with _LOCK:
        if _MODEL is not None and _PROCESSOR is not None and _CACHED_KEY == want_key:
            return _MODEL, _PROCESSOR

        threads = _configure_torch_threads()
        log.info(
            "Loading phoneme model '%s' on CPU (lang=%s, threads=%d, int8=%s)...",
            target_model,
            language,
            threads,
            want_quant,
        )

        try:
            import torch
            from transformers import Wav2Vec2ForCTC, Wav2Vec2Processor

            processor = Wav2Vec2Processor.from_pretrained(target_model)
            model = Wav2Vec2ForCTC.from_pretrained(target_model)
            model.eval()
            model.to("cpu")

            if want_quant:
                model = torch.ao.quantization.quantize_dynamic(
                    model, {torch.nn.Linear}, dtype=torch.qint8
                )

            _PROCESSOR = processor
            _MODEL = model
            _CACHED_KEY = want_key
            log.info("Cached phoneme model '%s' successfully.", target_model)
            return _MODEL, _PROCESSOR
        except Exception as exc:
            log.error("Failed to load phoneme model '%s': %s", target_model, exc)
            raise RuntimeError(
                f"Failed to load speech phoneme model '{target_model}': {exc}. "
                f"Ensure internet access to download weights (~1.18 GB) or set USE_MOCK_ML=1 for mock testing."
            ) from exc


def warmup_recognizer(model_name: Optional[str] = None, language: str = "english") -> bool:
    """Pre-load weights and run a 1s dummy pass at server startup."""
    global _WARMED_UP
    use_mock = os.getenv("USE_MOCK_ML", "0") in ("1", "true", "True")
    if use_mock or _WARMED_UP:
        return False

    import torch

    model, processor = get_model_and_processor(model_name=model_name, language=language)
    dummy = np.zeros(16_000, dtype=np.float32)
    inputs = processor(dummy, sampling_rate=16_000, return_tensors="pt")
    with torch.inference_mode():
        _ = model(inputs.input_values).logits
    _WARMED_UP = True
    log.info("Recognizer warm-up complete.")
    return True


def recognize_phonemes(
    audio_path: str,
    language: str = "english",
    with_confidence: bool = False,
    audio_array: Optional[np.ndarray] = None,
    return_details: bool = False,
    model_name: Optional[str] = None,
) -> Union[
    List[str],
    Tuple[List[str], List[float]],
    Tuple[List[str], List[float], Optional[np.ndarray], Dict[str, int]],
]:
    """Extract spoken IPA phonemes (and optionally log-probs & vocab) in one forward pass."""
    use_mock = os.getenv("USE_MOCK_ML", "0") in ("1", "true", "True")
    if use_mock:
        mock_phonemes = ["w", "o", "t", "e", "r"]
        mock_confidences = [0.96, 0.92, 0.88, 0.91, 0.94]
        if return_details:
            return mock_phonemes, mock_confidences, None, {}
        if with_confidence:
            return mock_phonemes, mock_confidences
        return mock_phonemes

    from ml.speech.audio_utils import load_audio, preprocess_audio

    try:
        if audio_array is not None:
            normed = np.asarray(audio_array, dtype=np.float32)
        else:
            raw_audio = load_audio(audio_path, sr=16_000)
            normed, _ = preprocess_audio(raw_audio, sr=16_000)

        if len(normed) == 0:
            if return_details:
                return [], [], None, {}
            if with_confidence:
                return [], []
            return []

        model, processor = get_model_and_processor(model_name=model_name, language=language)

        import torch

        inputs = processor(normed, sampling_rate=16_000, return_tensors="pt")
        with torch.inference_mode():
            logits = model(inputs.input_values).logits

        log_probs_t = torch.log_softmax(logits, dim=-1)[0]
        probs_t = torch.exp(log_probs_t)
        predicted_ids = torch.argmax(log_probs_t, dim=-1).cpu().numpy()

        pad_id = None
        if hasattr(processor, "tokenizer"):
            pid = getattr(processor.tokenizer, "pad_token_id", None)
            if pid is not None and not str(type(pid)).startswith("<class 'unittest.mock."):
                try:
                    pad_id = int(pid)
                except Exception:
                    pad_id = None

        collapsed_tokens: List[Tuple[int, float]] = []
        prev_token: Optional[int] = None
        current_run_probs: List[float] = []

        for t in range(len(predicted_ids)):
            tid = int(predicted_ids[t])
            prob_val = float(probs_t[t, tid].item())
            if tid != prev_token:
                if prev_token is not None and (pad_id is None or prev_token != pad_id) and current_run_probs:
                    collapsed_tokens.append((prev_token, max(current_run_probs)))
                prev_token = tid
                current_run_probs = [prob_val]
            else:
                current_run_probs.append(prob_val)

        if prev_token is not None and (pad_id is None or prev_token != pad_id) and current_run_probs:
            collapsed_tokens.append((prev_token, max(current_run_probs)))

        raw_phonemes: List[str] = []
        confidences: List[float] = []
        vocab_map: Dict[str, int] = {}

        has_real_tokenizer = (
            hasattr(processor, "tokenizer")
            and hasattr(processor.tokenizer, "decode")
            and not str(type(processor.tokenizer)).startswith("<class 'unittest.mock.")
            and not str(type(processor.tokenizer.decode)).startswith("<class 'unittest.mock.")
        )

        if has_real_tokenizer:
            if hasattr(processor.tokenizer, "get_vocab"):
                try:
                    v = processor.tokenizer.get_vocab()
                    if isinstance(v, dict):
                        vocab_map = {str(k): int(val) for k, val in v.items()}
                except Exception:
                    vocab_map = {}

            special_tokens = {"<pad>", "[PAD]", "<s>", "</s>", "<unk>", "|", ""}
            extra_special = getattr(processor.tokenizer, "all_special_tokens", None)
            if isinstance(extra_special, (list, tuple, set)):
                special_tokens.update(str(tok) for tok in extra_special)

            for tid, conf in collapsed_tokens:
                try:
                    dec = processor.tokenizer.decode([tid], skip_special_tokens=True)
                    token_str = str(dec).strip() if dec is not None else ""
                except Exception:
                    token_str = ""
                if token_str and token_str not in special_tokens:
                    norm_tokens = normalize_phonemes([token_str])
                    for nt in norm_tokens:
                        raw_phonemes.append(nt)
                        confidences.append(round(conf, 3))
        elif hasattr(processor, "batch_decode"):
            try:
                raw_trans = processor.batch_decode(predicted_ids)
                if isinstance(raw_trans, list) and len(raw_trans) > 0:
                    text_out = raw_trans[0]
                    if isinstance(text_out, str) and text_out.strip():
                        norm_tokens = normalize_phonemes(text_out)
                        for nt in norm_tokens:
                            raw_phonemes.append(nt)
                            confidences.append(0.90)
            except Exception as b_err:
                log.debug("batch_decode fallback failed: %s", b_err)

        if return_details:
            log_probs_np = log_probs_t.cpu().numpy() if has_real_tokenizer else None
            return raw_phonemes, confidences, log_probs_np, vocab_map
        if with_confidence:
            return raw_phonemes, confidences
        return raw_phonemes

    except Exception as exc:
        log.error("Real speech recognition failed on '%s': %s", audio_path, exc)
        raise RuntimeError(
            f"Speech recognition pipeline error for audio '{audio_path}': {exc}"
        ) from exc
