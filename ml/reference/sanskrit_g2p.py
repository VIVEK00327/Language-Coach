"""Rule-based Devanagari-to-IPA converter for Sanskrit (Phase B).
OWNER: Role 3.

Converts Sanskrit Devanagari text into the shared IPA symbol inventory used by
`wav2vec2-*-espeak-cv-ft` and `ml/reference/phoneme_map.py`.
Does NOT depend on espeak-ng (which has no `sa` voice).
"""
import re
import unicodedata
from typing import Dict, List, Tuple

from ml.reference.phoneme_map import normalize_phonemes

_ZERO_WIDTH_RE = re.compile(r"[\u200b\u200c\u200d\u200e\u200f\ufeff]")
_DANDA_RE = re.compile(r"[।॥]+")

VIRAMA = "\u094d"
ANUSVARA = "\u0902"
VISARGA = "\u0903"
CHANDRABINDU = "\u0901"
AVAGRAHA = "\u093d"

# Independent vowels -> IPA
INDEPENDENT_VOWELS: Dict[str, Tuple[str, ...]] = {
    "अ": ("ə",),
    "आ": ("aː",),
    "इ": ("i",),
    "ई": ("iː",),
    "उ": ("u",),
    "ऊ": ("uː",),
    "ऋ": ("r", "i"),      # Approximated: vocalic r̩ not in wav2vec2 vocab
    "ॠ": ("r", "iː"),     # Approximated: long vocalic r̩ː not in vocab
    "ऌ": ("l", "i"),      # Approximated: vocalic l̩
    "ए": ("eː",),
    "ऐ": ("aɪ",),
    "ओ": ("oː",),
    "औ": ("aʊ",),
}

# Vowel matras (dependent signs) -> IPA
MATRAS: Dict[str, Tuple[str, ...]] = {
    "ा": ("aː",),
    "ि": ("i",),
    "ी": ("iː",),
    "ु": ("u",),
    "ू": ("uː",),
    "ृ": ("r", "i"),
    "ॄ": ("r", "iː"),
    "ॢ": ("l", "i"),
    "े": ("eː",),
    "ै": ("aɪ",),
    "ो": ("oː",),
    "ौ": ("aʊ",),
}

# Consonants -> IPA (base consonant without inherent 'ə')
CONSONANTS: Dict[str, str] = {
    # Velar
    "क": "k", "ख": "kʰ", "ग": "ɡ", "घ": "ɡʰ", "ङ": "ŋ",
    # Palatal (affricates in modern/classical IPA)
    "च": "tʃ", "छ": "tʃʰ", "ज": "dʒ", "झ": "dʒʰ", "ञ": "ɲ",
    # Retroflex
    "ट": "ʈ", "ठ": "ʈʰ", "ड": "ɖ", "ढ": "ɖʰ", "ण": "ɳ",
    # Dental
    "त": "t̪", "थ": "tʰ", "द": "d", "ध": "dʰ", "न": "n",
    # Labial
    "प": "p", "फ": "pʰ", "ब": "b", "भ": "bʰ", "म": "m",
    # Semivowels
    "य": "j", "र": "r", "ल": "l", "व": "v",
    # Sibilants & glottal
    "श": "ʃ", "ष": "ʂ", "स": "s", "ह": "h",
}

# Place-dependent nasal for anusvara before a stop
_STOP_TO_NASAL: Dict[str, str] = {
    "क": "ŋ", "ख": "ŋ", "ग": "ŋ", "घ": "ŋ", "ङ": "ŋ",
    "च": "ɲ", "छ": "ɲ", "ज": "ɲ", "झ": "ɲ", "ञ": "ɲ",
    "ट": "ɳ", "ठ": "ɳ", "ड": "ɳ", "ढ": "ɳ", "ण": "ɳ",
    "त": "n", "थ": "n", "द": "n", "ध": "n", "न": "n",
    "प": "m", "फ": "m", "ब": "m", "भ": "m", "म": "m",
}

_LONG_VOWELS = {"aː", "iː", "uː", "eː", "oː", "aɪ", "aʊ"}


def clean_sanskrit_text(text: str) -> str:
    """Normalize Unicode (NFKC), strip zero-width chars, and replace dandas with spaces."""
    normed = unicodedata.normalize("NFKC", text or "")
    stripped = _ZERO_WIDTH_RE.sub("", normed)
    no_danda = _DANDA_RE.sub(" ", stripped)
    return " ".join(no_danda.strip().split())


def word_to_phonemes(word: str) -> List[str]:
    """Convert a single Sanskrit Devanagari word to a normalized IPA phoneme list."""
    phones: List[str] = []
    chars = list(word)
    n = len(chars)
    i = 0

    while i < n:
        ch = chars[i]

        if ch == AVAGRAHA or ch in (" ", "\t", ",", ".", "-", "!", "?"):
            i += 1
            continue

        if ch in INDEPENDENT_VOWELS:
            phones.extend(INDEPENDENT_VOWELS[ch])
            i += 1
            continue

        if ch in CONSONANTS:
            phones.append(CONSONANTS[ch])
            # Look ahead for virama or matra
            if i + 1 < n and chars[i + 1] == VIRAMA:
                i += 2  # Inherent vowel suppressed (conjunct or word-final consonant)
            elif i + 1 < n and chars[i + 1] in MATRAS:
                phones.extend(MATRAS[chars[i + 1]])
                i += 2
            else:
                # Inherent short 'a' (ə) is NOT deleted in Sanskrit
                phones.append("ə")
                i += 1
            continue

        if ch == ANUSVARA:
            # Place-dependent nasal if followed by a stop; otherwise nasalize previous vowel
            next_ch = chars[i + 1] if i + 1 < n else ""
            if next_ch in _STOP_TO_NASAL:
                phones.append(_STOP_TO_NASAL[next_ch])
            elif phones and not phones[-1].endswith("\u0303"):
                phones[-1] = phones[-1] + "\u0303"
            else:
                phones.append("m")
            i += 1
            continue

        if ch == CHANDRABINDU:
            if phones and not phones[-1].endswith("\u0303"):
                phones[-1] = phones[-1] + "\u0303"
            i += 1
            continue

        if ch == VISARGA:
            phones.append("h")
            i += 1
            continue

        # Fallback: skip unknown punctuation/combining marks
        i += 1

    return normalize_phonemes(" ".join(phones))


def text_to_phonemes_per_word(text: str) -> List[List[str]]:
    """Return per-word IPA phoneme lists for a Sanskrit phrase or sentence."""
    clean = clean_sanskrit_text(text)
    if not clean:
        return []
    return [wp for w in clean.split() if (wp := word_to_phonemes(w))]


def text_to_phonemes(text: str) -> List[str]:
    """Return flattened IPA phoneme list for a Sanskrit phrase or sentence."""
    merged: List[str] = []
    for wp in text_to_phonemes_per_word(text):
        merged.extend(wp)
    return merged


def get_syllable_weights(word: str) -> List[str]:
    """Return 'heavy' (guru) or 'light' (laghu) weight per syllable (hook for future prosody)."""
    phones = word_to_phonemes(word)
    weights: List[str] = []
    vowel_bases = {"ə", "aː", "i", "iː", "u", "uː", "eː", "oː", "aɪ", "aʊ"}
    for idx, p in enumerate(phones):
        base = p.rstrip("\u0303")
        if base in vowel_bases:
            is_long = base in _LONG_VOWELS or p.endswith("\u0303")
            # Heavy if followed by two consonants (conjunct) or word-final consonant/visarga
            next_c = idx + 1 < len(phones) and phones[idx + 1].rstrip("\u0303") not in vowel_bases
            next_c2 = idx + 2 < len(phones) and phones[idx + 2].rstrip("\u0303") not in vowel_bases
            weights.append("heavy" if (is_long or (next_c and next_c2)) else "light")
    return weights
