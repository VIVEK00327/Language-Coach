"""Expected phonemes for a target text across all registry languages. OWNER: Role 3.

Features (R3-02, R3-03, Phase B):
- Reads language voices/varieties cleanly from `ml/languages.py`.
- Whole-sentence eSpeak NG batch call using word separator `|` so cross-word features
  (French liaisons/elisions, Hindi schwa/sandhi context) AND per-word attribution stay exact.
- Normalizes UTF-8 / Devanagari text (NFKC + zero-width character stripping) before eSpeak.
- LRU cached per (normalized_text, espeak_voice_code).
- Mock fallback stays active when USE_MOCK_ML=1.
"""
import functools
import logging
import os
import re
import unicodedata
from typing import Dict, List, Tuple

from ml.languages import SUPPORTED_LANGUAGES, get_language_spec
from ml.reference.phoneme_map import normalize_phonemes
from ml.reference import sanskrit_g2p

log = logging.getLogger(__name__)

# Re-export SUPPORTED for backward API/test compatibility
SUPPORTED = SUPPORTED_LANGUAGES

_BACKENDS: Dict[str, object] = {}
_USE_MOCK = os.getenv("USE_MOCK_ML", "0") in ("1", "true", "True")

_ZERO_WIDTH_RE = re.compile(r"[\u200b\u200c\u200d\u200e\u200f\ufeff]")
_WORD_BOUNDARY = "|"


def _is_mock_enabled() -> bool:
    env_val = os.getenv("USE_MOCK_ML")
    if env_val is not None:
        return env_val in ("1", "true", "True")
    return bool(_USE_MOCK)


def clean_input_text(text: str) -> str:
    """Apply Unicode NFKC normalization, strip zero-width joiners/BOM, and collapse spaces."""
    normed = unicodedata.normalize("NFKC", text or "")
    stripped = _ZERO_WIDTH_RE.sub("", normed)
    return " ".join(stripped.strip().lower().split())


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
def _phonemize_sentence_cached(clean_text: str, lang_code: str) -> Tuple[Tuple[str, ...], ...]:
    """Phonemize an entire phrase/sentence in ONE eSpeak call with caching.

    Uses word separator ` | ` so multi-word sentences preserve French liaisons
    (e.g. `les amis` -> `lez | ami`) and word splits in a single eSpeak invocation.
    """
    if not clean_text:
        return ()

    from phonemizer.separator import Separator

    backend = _get_espeak_backend(lang_code)
    sep = Separator(phone="", word=" | ")
    raw_sentence = backend.phonemize([clean_text], separator=sep, strip=True)[0]

    raw_words = [chunk.strip() for chunk in raw_sentence.split(_WORD_BOUNDARY) if chunk.strip()]
    return tuple(tuple(normalize_phonemes(rw)) for rw in raw_words)


def _phonemize_mock(text: str) -> List[str]:
    """Mock fallback: split text into lowercase non-space characters."""
    return [c for c in text.lower() if not c.isspace()]


def get_reference_phonemes(text: str, language: str, variety: str = "") -> List[str]:
    """Return flattened expected phoneme list for *text* in *language*."""
    spec = get_language_spec(language)
    if _is_mock_enabled():
        return _phonemize_mock(text)

    if spec.key == "sanskrit":
        return sanskrit_g2p.text_to_phonemes(text)

    lang_code = variety or spec.espeak_voice
    clean = clean_input_text(text)
    if not clean:
        return []

    per_word = _phonemize_sentence_cached(clean, lang_code)
    merged: List[str] = []
    for wp in per_word:
        merged.extend(wp)
    return merged


def get_reference_phonemes_per_word(
    text: str, language: str, variety: str = ""
) -> List[List[str]]:
    """Return per-word expected phonemes from one whole-sentence cached call."""
    spec = get_language_spec(language)
    if _is_mock_enabled():
        return [_phonemize_mock(w) for w in text.strip().split() if w]

    if spec.key == "sanskrit":
        return sanskrit_g2p.text_to_phonemes_per_word(text)

    clean = clean_input_text(text)
    if not clean:
        return []

    lang_code = variety or spec.espeak_voice
    input_words = clean.split()
    phon_words = [list(wp) for wp in _phonemize_sentence_cached(clean, lang_code)]

    # Align length defensively if eSpeak cliticized/split hyphenated tokens differently
    if len(phon_words) == len(input_words):
        return phon_words
    if len(input_words) == 1:
        merged = [ph for wp in phon_words for ph in wp]
        return [merged]
    if len(phon_words) > len(input_words):
        head = phon_words[: len(input_words) - 1]
        tail = [ph for wp in phon_words[len(input_words) - 1 :] for ph in wp]
        return head + [tail]
    # Fewer output words (e.g. merged contractions): pad/distribute cleanly
    while len(phon_words) < len(input_words):
        phon_words.append([])
    return phon_words


def get_reference_alternatives(text: str, language: str) -> List[Tuple[str, List[List[str]]]]:
    """Return alternative reference pronunciations defined in ml/languages.py (e.g. en-us, en-gb)."""
    spec = get_language_spec(language)
    if _is_mock_enabled():
        words = [w for w in text.strip().split() if w]
        return [("mock", [_phonemize_mock(w) for w in words])]

    alts: List[Tuple[str, List[List[str]]]] = []
    seen = set()
    for var in spec.espeak_varieties:
        per_word = get_reference_phonemes_per_word(text, language, variety=var)
        sig = tuple(tuple(w) for w in per_word)
        if sig not in seen:
            seen.add(sig)
            alts.append((var, per_word))
    return alts
