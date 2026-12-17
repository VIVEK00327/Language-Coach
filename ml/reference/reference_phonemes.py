"""Expected phonemes for a target text. OWNER: Role 3.

Features (R3-02, R3-03, Phase 2 & Phase 3):
- Whole-sentence batch phonemization in a single eSpeak NG call cached per (text, lang_code).
- Alternative pronunciations for English: en-us and en-gb (best match wins).
- Standardized symbol normalization (length marks, diphthongs, stress stripping).
- Mock fallback: USE_MOCK_ML=1 splits text into letters.
"""
import functools
import logging
import os
from typing import Dict, List, Tuple
from ml.reference.phoneme_map import normalize_phonemes

log = logging.getLogger(__name__)

SUPPORTED = ["english", "hindi", "sanskrit", "french"]

_LANG_MAP = {
    "english": "en-us",
    "hindi": "hi",
    "french": "fr-fr",
    "sanskrit": "hi",
}

_VARIETIES_MAP = {
    "english": ["en-us", "en-gb"],
    "hindi": ["hi"],
    "french": ["fr-fr"],
    "sanskrit": ["hi"],
}

_BACKENDS: Dict[str, object] = {}
_USE_MOCK = os.getenv("USE_MOCK_ML", "0") in ("1", "true", "True")


def _is_mock_enabled() -> bool:
    env_val = os.getenv("USE_MOCK_ML")
    if env_val is not None:
        return env_val in ("1", "true", "True")
    return bool(_USE_MOCK)


def _get_espeak_backend(lang_code: str):
    """Retrieve or initialize a persistent EspeakBackend singleton."""
    global _BACKENDS
    if lang_code not in _BACKENDS:
        espeak_lib = os.getenv("PHONEMIZER_ESPEAK_LIBRARY", "")
        if not espeak_lib:
            default_path = r"C:\Program Files\eSpeak NG\libespeak-ng.dll"
            if os.path.exists(default_path):
                os.environ["PHONEMIZER_ESPEAK_LIBRARY"] = default_path

        from phonemizer.backend import EspeakBackend
        _BACKENDS[lang_code] = EspeakBackend(lang_code)
    return _BACKENDS[lang_code]


@functools.lru_cache(maxsize=4096)
def _phonemize_cached(clean_text: str, lang_code: str) -> Tuple[str, ...]:
    """Phonemize whole phrase in ONE eSpeak call and cache by (text, lang_code)."""
    if not clean_text:
        return ()
    backend = _get_espeak_backend(lang_code)
    raw = backend.phonemize([clean_text], strip=True)[0]
    return tuple(normalize_phonemes(raw))


@functools.lru_cache(maxsize=4096)
def _phonemize_sentence_words_cached(clean_text: str, lang_code: str) -> Tuple[Tuple[str, ...], ...]:
    """Phonemize all words of a sentence in a single eSpeak batch call (with spaces preserving word boundaries)."""
    words = clean_text.split()
    if not words:
        return ()
    backend = _get_espeak_backend(lang_code)
    # Use punctuation/word-level list in ONE call if multi-word
    raw_list = backend.phonemize(words, strip=True)
    return tuple(tuple(normalize_phonemes(raw)) for raw in raw_list)


def _phonemize_mock(text: str) -> List[str]:
    """Mock fallback: split text into lowercase non-space characters."""
    return [c for c in text.lower() if not c.isspace()]


def get_reference_phonemes(text: str, language: str, variety: str = "") -> List[str]:
    """Return expected phoneme list for *text* in *language*.

    Uses mock when USE_MOCK_ML=1; otherwise uses whole-phrase LRU-cached eSpeak NG.
    """
    language = language.lower().strip()
    if language not in SUPPORTED:
        raise ValueError(f"Unsupported language: {language}")

    if _is_mock_enabled():
        return _phonemize_mock(text)

    lang_code = variety or _LANG_MAP.get(language, "en-us")
    clean = " ".join(text.strip().lower().split())
    if not clean:
        return []

    if " " not in clean:
        return list(_phonemize_cached(clean, lang_code))

    per_word = _phonemize_sentence_words_cached(clean, lang_code)
    merged: List[str] = []
    for wp in per_word:
        merged.extend(wp)
    return merged


def get_reference_phonemes_per_word(
    text: str, language: str, variety: str = ""
) -> List[List[str]]:
    """Return per-word expected phonemes via one cached batch call."""
    language = language.lower().strip()
    if language not in SUPPORTED:
        raise ValueError(f"Unsupported language: {language}")

    words = text.strip().split()
    if not words:
        return []

    if _is_mock_enabled():
        return [_phonemize_mock(w) for w in words]

    lang_code = variety or _LANG_MAP.get(language, "en-us")
    clean = " ".join(w.lower() for w in words)
    per_word = _phonemize_sentence_words_cached(clean, lang_code)
    return [list(wp) for wp in per_word]


def get_reference_alternatives(text: str, language: str) -> List[Tuple[str, List[List[str]]]]:
    """Return alternative reference pronunciations per language (e.g. en-us and en-gb)."""
    language = language.lower().strip()
    if language not in SUPPORTED:
        raise ValueError(f"Unsupported language: {language}")

    if _is_mock_enabled():
        words = text.strip().split()
        return [("mock", [_phonemize_mock(w) for w in words])]

    varieties = _VARIETIES_MAP.get(language, [_LANG_MAP.get(language, "en-us")])
    alts: List[Tuple[str, List[List[str]]]] = []
    seen = set()
    for var in varieties:
        per_word = get_reference_phonemes_per_word(text, language, variety=var)
        sig = tuple(tuple(w) for w in per_word)
        if sig not in seen:
            seen.add(sig)
            alts.append((var, per_word))
    return alts
