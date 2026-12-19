#!/usr/bin/env python3
"""Validate all data/content/*.json practice lists (Phase E).

Checks:
- Supported languages defined in ml/languages.py all have valid JSON files
- 30+ unique non-duplicate items per language across beginner/intermediate/advanced
- Strict script integrity (Devanagari-only letters for Hindi/Sanskrit; no mixed Latin/ASCII)
- Required item fields: text, level, reviewed (bool), plus transliteration (Devanagari) or ipa
"""
import json
import sys
from pathlib import Path
from typing import List

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ml.languages import SUPPORTED_LANGUAGES, get_language_spec


def _has_ascii_alpha(text: str) -> bool:
    return any(("a" <= c.lower() <= "z") for c in text)


def _has_devanagari(text: str) -> bool:
    return any("\u0900" <= c <= "\u097f" for c in text)


def validate_language_content(language: str) -> List[str]:
    errors: List[str] = []
    spec = get_language_spec(language)
    path = spec.content_path

    if not path.exists():
        return [f"[{language}] Missing content file: {path}"]

    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("language") != language:
        errors.append(f"[{language}] JSON 'language' field mismatch: {data.get('language')}")

    if language in ("hindi", "sanskrit", "french"):
        note = data.get("note", "")
        if "checked by a native speaker or teacher" not in note:
            errors.append(f"[{language}] Missing native-speaker verification note.")

    levels = data.get("levels", {})
    seen_texts = set()
    total = 0

    for tier in ("beginner", "intermediate", "advanced"):
        items = levels.get(tier)
        if not isinstance(items, list) or len(items) == 0:
            errors.append(f"[{language}] Missing or empty tier '{tier}'.")
            continue

        for idx, item in enumerate(items):
            text = (item.get("text") or "").strip()
            if not text:
                errors.append(f"[{language}:{tier}#{idx}] Empty text.")
                continue

            norm_key = " ".join(text.lower().split())
            if norm_key in seen_texts:
                errors.append(f"[{language}:{tier}#{idx}] Duplicate item: '{text}'.")
            seen_texts.add(norm_key)

            if item.get("level") != tier:
                errors.append(f"[{language}:{tier}#{idx}] 'level' field mismatch for '{text}'.")

            if not isinstance(item.get("reviewed"), bool):
                errors.append(f"[{language}:{tier}#{idx}] Missing boolean 'reviewed' flag for '{text}'.")

            if spec.script == "Devanagari":
                if not item.get("transliteration"):
                    errors.append(f"[{language}:{tier}#{idx}] Missing 'transliteration' hint for '{text}'.")
                if _has_ascii_alpha(text) or not _has_devanagari(text):
                    errors.append(f"[{language}:{tier}#{idx}] Mixed or non-Devanagari script in '{text}'.")
            else:
                if not item.get("ipa"):
                    errors.append(f"[{language}:{tier}#{idx}] Missing 'ipa' hint for '{text}'.")
                if _has_devanagari(text):
                    errors.append(f"[{language}:{tier}#{idx}] Unexpected Devanagari chars in '{text}'.")

            total += 1

    if total < 30:
        errors.append(f"[{language}] Expected at least 30 items, found {total}.")

    return errors


def validate_all() -> List[str]:
    all_errors: List[str] = []
    for lang in SUPPORTED_LANGUAGES:
        all_errors.extend(validate_language_content(lang))
    return all_errors


def main() -> int:
    errors = validate_all()
    if errors:
        for e in errors:
            print("ERROR:", e)
        return 1
    print(f"PASS: All {len(SUPPORTED_LANGUAGES)} language content lists validated cleanly (30+ unique items each).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
