"""Computed pronunciation difficulty (1-5) using reference phonemes (CMS). OWNER: Role 3/5."""
import json
from pathlib import Path
from typing import Dict, List, Tuple

from ml.reference.reference_phonemes import get_reference_phonemes

HARD_SOUNDS_PATH = Path(__file__).resolve().parent / "hard_sounds.json"
_VOWEL_CHARS = set("aeiouəɪʊɛɔɑæʌɒyøœː̃")


def load_hard_sounds() -> Dict[str, List[str]]:
    if not HARD_SOUNDS_PATH.exists():
        return {}
    data = json.loads(HARD_SOUNDS_PATH.read_text(encoding="utf-8"))
    return {k: v.get("sounds", []) for k, v in data.items() if isinstance(v, dict)}


def _is_consonant(phoneme: str) -> bool:
    return bool(phoneme) and not any(ch in _VOWEL_CHARS for ch in phoneme)


def compute_difficulty(text: str, language: str) -> Tuple[int, List[str]]:
    """Compute difficulty 1-5 from phoneme count, consonant clusters, and hard sounds."""
    phones = get_reference_phonemes(text, language)
    n_phones = len(phones)

    clusters = 0
    run = 0
    for p in phones:
        if _is_consonant(p):
            run += 1
            if run == 2:
                clusters += 1
        else:
            run = 0

    hard_set = set(load_hard_sounds().get(language.lower(), []))
    n_hard = sum(1 for p in phones if p in hard_set)

    # Weighted complexity score mapped cleanly to 1..5
    raw = n_phones * 0.35 + clusters * 1.2 + n_hard * 0.8
    if raw <= 2.5:
        lvl = 1
    elif raw <= 4.5:
        lvl = 2
    elif raw <= 7.0:
        lvl = 3
    elif raw <= 10.5:
        lvl = 4
    else:
        lvl = 5
    return lvl, phones
