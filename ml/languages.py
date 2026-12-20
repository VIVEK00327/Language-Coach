"""Single source of truth for supported languages, voices, models, accents, and thresholds.
OWNER: Role 1 / Role 3.

Adding a new language only requires adding a LanguageSpec entry here plus
its curriculum JSON file in data/content/<language>.json.
"""
from dataclasses import dataclass, asdict
import os
from pathlib import Path
from typing import Dict, List

ROOT_DIR = Path(__file__).resolve().parent.parent
CONTENT_DIR = ROOT_DIR / "data" / "content"
SCORING_DIR = ROOT_DIR / "ml" / "scoring"

DEFAULT_PHONEME_MODEL = "facebook/wav2vec2-lv-60-espeak-cv-ft"
MULTILINGUAL_PHONEME_MODEL = "facebook/wav2vec2-xlsr-53-espeak-cv-ft"


@dataclass(frozen=True)
class LanguageSpec:
    key: str
    display_name: str
    native_name: str
    script: str                  # "Latin" | "Devanagari"
    espeak_voice: str            # Primary voice code (en-us, hi, fr-fr)
    espeak_varieties: List[str]  # Candidate voices evaluated (best match wins)
    whisper_code: str            # ISO-639-1 language code for faster-whisper
    speech_synthesis_locale: str # BCP-47 locale for browser window.speechSynthesis
    speech_synthesis_note: str   # Honest browser voice note (e.g. Sanskrit fallback)
    accent_modes: List[str]      # Supported strictness / accent modes
    default_model: str           # Default wav2vec2 eSpeak phoneme model ID
    thresholds_file: str         # Per-language thresholds JSON filename in ml/scoring/
    is_placeholder: bool = False # True when target uses proxy G2P/ASR (Sanskrit)

    @property
    def thresholds_path(self) -> Path:
        return SCORING_DIR / self.thresholds_file

    @property
    def content_path(self) -> Path:
        return CONTENT_DIR / f"{self.key}.json"

    def get_model_name(self) -> str:
        """Resolve phoneme model ID from per-language env var, global env var, or registry default."""
        per_lang = os.getenv(f"PHONEME_MODEL_{self.key.upper()}", "").strip()
        if per_lang:
            return per_lang
        global_env = os.getenv("PHONEME_MODEL_NAME", "").strip()
        if global_env and self.key == "english":
            return global_env
        return self.default_model

    def to_public_dict(self) -> Dict[str, object]:
        d = asdict(self)
        d["model_name"] = self.get_model_name()
        d["thresholds_file"] = self.thresholds_file
        return d


LANGUAGE_REGISTRY: Dict[str, LanguageSpec] = {
    "english": LanguageSpec(
        key="english",
        display_name="English",
        native_name="English",
        script="Latin",
        espeak_voice="en-us",
        espeak_varieties=["en-us", "en-gb"],
        whisper_code="en",
        speech_synthesis_locale="en-US",
        speech_synthesis_note="",
        accent_modes=["standard", "lenient", "indian_english"],
        default_model=DEFAULT_PHONEME_MODEL,
        thresholds_file="thresholds_english.json",
        is_placeholder=False,
    ),
    "hindi": LanguageSpec(
        key="hindi",
        display_name="Hindi",
        native_name="हिन्दी",
        script="Devanagari",
        espeak_voice="hi",
        espeak_varieties=["hi"],
        whisper_code="hi",
        speech_synthesis_locale="hi-IN",
        speech_synthesis_note="",
        accent_modes=["standard"],
        # Default uses locally cached lv-60 for offline reliability; switchable to
        # facebook/wav2vec2-xlsr-53-espeak-cv-ft via PHONEME_MODEL_HINDI after A/B bench.
        default_model=DEFAULT_PHONEME_MODEL,
        thresholds_file="thresholds_hindi.json",
        is_placeholder=False,
    ),
    "french": LanguageSpec(
        key="french",
        display_name="French",
        native_name="Français",
        script="Latin",
        espeak_voice="fr-fr",
        espeak_varieties=["fr-fr"],
        whisper_code="fr",
        speech_synthesis_locale="fr-FR",
        speech_synthesis_note="",
        accent_modes=["standard", "lenient"],
        # Default uses locally cached lv-60 for offline reliability; switchable to
        # facebook/wav2vec2-xlsr-53-espeak-cv-ft via PHONEME_MODEL_FRENCH after A/B bench.
        default_model=DEFAULT_PHONEME_MODEL,
        thresholds_file="thresholds_french.json",
        is_placeholder=False,
    ),
    "sanskrit": LanguageSpec(
        key="sanskrit",
        display_name="Sanskrit",
        native_name="संस्कृतम्",
        script="Devanagari",
        espeak_voice="hi",
        espeak_varieties=["hi"],
        whisper_code="hi",
        speech_synthesis_locale="hi-IN",
        speech_synthesis_note="Experimental: rule-based reference, approximate recognition. Browser uses hi-IN voice if no Sanskrit voice exists.",
        accent_modes=["standard"],
        default_model=DEFAULT_PHONEME_MODEL,
        thresholds_file="thresholds_sanskrit.json",
        is_placeholder=True,
    ),
}

SUPPORTED_LANGUAGES: List[str] = list(LANGUAGE_REGISTRY.keys())


def get_language_spec(language: str) -> LanguageSpec:
    """Lookup LanguageSpec by key (case-insensitive); raises ValueError if unknown."""
    key = (language or "").lower().strip()
    if key not in LANGUAGE_REGISTRY:
        raise ValueError(f"Unsupported language: {language}")
    return LANGUAGE_REGISTRY[key]


def list_languages_metadata() -> List[Dict[str, object]]:
    """Return UI-safe metadata list for all registered languages."""
    return [LANGUAGE_REGISTRY[k].to_public_dict() for k in SUPPORTED_LANGUAGES]
