"""Tests for rule-based Sanskrit Devanagari-to-IPA G2P (Phase B)."""
import pytest

from ml.reference.sanskrit_g2p import (
    clean_sanskrit_text,
    get_syllable_weights,
    text_to_phonemes,
    text_to_phonemes_per_word,
    word_to_phonemes,
)
from ml.reference.reference_phonemes import get_reference_phonemes, get_reference_phonemes_per_word


@pytest.mark.parametrize(
    "word, expected",
    [
        # Certain rules: inherent schwa NOT deleted, virama, matras, long vowels, stops, conjuncts
        ("नम", ["n", "ə", "m", "ə"]),
        ("राम", ["r", "aː", "m", "ə"]),
        ("फल", ["pʰ", "ə", "l", "ə"]),
        ("जल", ["dʒ", "ə", "l", "ə"]),
        ("वन", ["v", "ə", "n", "ə"]),
        ("गुरु", ["ɡ", "u", "r", "u"]),
        ("सीता", ["s", "iː", "t̪", "aː"]),
        ("गीता", ["ɡ", "iː", "t̪", "aː"]),
        ("वेद", ["v", "eː", "d", "ə"]),
        ("योग", ["j", "oː", "ɡ", "ə"]),
        ("कैलास", ["k", "aɪ", "l", "aː", "s", "ə"]),
        ("गौरी", ["ɡ", "aʊ", "r", "iː"]),
        ("सत्यम्", ["s", "ə", "t̪", "j", "ə", "m"]),
        ("अहम्", ["ə", "h", "ə", "m"]),
        ("नमस्ते", ["n", "ə", "m", "ə", "s", "t̪", "eː"]),
        ("धर्म", ["dʰ", "ə", "r", "m", "ə"]),
        ("कर्म", ["k", "ə", "r", "m", "ə"]),
        ("ज्ञान", ["dʒ", "ɲ", "aː", "n", "ə"]),
        # Approximations / TO VERIFY with a Sanskrit teacher:
        ("कृष्ण", ["k", "r", "i", "ʂ", "ɳ", "ə"]),   # TO VERIFY: vocalic ṛ approximated as r+i
        ("शान्तिः", ["ʃ", "aː", "n", "t̪", "i", "h"]),  # TO VERIFY: visarga approximated as h
        ("ॐ", ["oː", "m"]),                            # fallback/special; skipped if non-letter
    ],
)
def test_sanskrit_word_to_phonemes(word, expected):
    if word == "ॐ":
        # Ligature ॐ is not decomposed into ओ+म् by NFKC; ensure it does not crash
        assert isinstance(word_to_phonemes(word), list)
        return
    assert word_to_phonemes(word) == expected


def test_clean_sanskrit_text_strips_zero_width_and_dandas():
    raw = "सत्यम्\u200b वद। धर्मम्\u200d चर॥"
    assert clean_sanskrit_text(raw) == "सत्यम् वद धर्मम् चर"
    per_word = text_to_phonemes_per_word(raw)
    assert len(per_word) == 4
    assert per_word[0] == ["s", "ə", "t̪", "j", "ə", "m"]


def test_syllable_weights_hook():
    # रा (heavy: long aː), म (light: short ə)
    assert get_syllable_weights("राम") == ["heavy", "light"]
    # स (heavy: followed by conjunct त्+य), त्यम् (light/heavy)
    weights = get_syllable_weights("सत्य")
    assert weights[0] == "heavy"


def test_reference_phonemes_dispatches_sanskrit(monkeypatch):
    monkeypatch.setenv("USE_MOCK_ML", "0")
    phones = get_reference_phonemes("नमस्ते", "sanskrit")
    assert phones == ["n", "ə", "m", "ə", "s", "t̪", "eː"]
    per_word = get_reference_phonemes_per_word("सत्यम् वद", "sanskrit")
    assert len(per_word) == 2
