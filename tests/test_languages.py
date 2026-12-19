"""Tests for ml/languages.py centralized registry and per-language threshold configs."""
import pytest
from ml.languages import (
    SUPPORTED_LANGUAGES,
    get_language_spec,
    list_languages_metadata,
)
from ml.scoring.scorer import load_thresholds


def test_language_registry_has_all_four_languages():
    assert SUPPORTED_LANGUAGES == ["english", "hindi", "french", "sanskrit"]

    en = get_language_spec("english")
    assert en.espeak_voice == "en-us"
    assert en.espeak_varieties == ["en-us", "en-gb"]
    assert en.whisper_code == "en"
    assert en.speech_synthesis_locale == "en-US"
    assert "indian_english" in en.accent_modes

    hi = get_language_spec("hindi")
    assert hi.script == "Devanagari"
    assert hi.espeak_voice == "hi"
    assert hi.whisper_code == "hi"
    assert hi.speech_synthesis_locale == "hi-IN"
    assert hi.accent_modes == ["standard"]

    fr = get_language_spec("french")
    assert fr.script == "Latin"
    assert fr.espeak_voice == "fr-fr"
    assert fr.whisper_code == "fr"
    assert fr.speech_synthesis_locale == "fr-FR"
    assert fr.accent_modes == ["standard", "lenient"]

    sa = get_language_spec("sanskrit")
    assert sa.is_placeholder is True
    assert sa.speech_synthesis_locale == "hi-IN"
    assert "hi-IN" in sa.speech_synthesis_note

    with pytest.raises(ValueError):
        get_language_spec("klingon")


def test_all_registered_thresholds_load_and_meta_exports():
    meta = list_languages_metadata()
    assert len(meta) == 4
    for m in meta:
        assert m["model_name"]
        cfg = load_thresholds(language=m["key"])
        assert "accents" in cfg
        assert "standard" in cfg["accents"]
