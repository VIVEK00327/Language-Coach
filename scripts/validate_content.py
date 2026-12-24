#!/usr/bin/env python3
"""Validate all data/content/*.json practice lists (schema_version 2)."""
import json
from pathlib import Path
import sys
from typing import Dict, List, Tuple

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ml.content.difficulty import compute_difficulty
from ml.languages import SUPPORTED_LANGUAGES, get_language_spec

TARGETS_PATH = ROOT / "ml" / "content" / "targets.json"
VALID_TYPES = {"sound", "pair", "word", "phrase", "sentence", "twister"}
REQUIRED_FIELDS = {"id", "type", "level", "text", "translit", "tags", "difficulty", "source", "reviewed", "reviewer", "reviewed_on"}


def _has_ascii_alpha(text: str) -> bool:
    return any(("a" <= c.lower() <= "z") for c in text)


def _has_devanagari(text: str) -> bool:
    return any("\u0900" <= c <= "\u097f" for c in text)


def _load_minimums() -> Dict[str, int]:
    if not TARGETS_PATH.exists():
        return {}
    return json.loads(TARGETS_PATH.read_text(encoding="utf-8")).get("minimums", {})


def validate_language_content(language: str, content_dir: Path | None = None) -> Tuple[List[str], List[str]]:
    """Return (errors, warnings) for *language*."""
    errors: List[str] = []
    warnings: List[str] = []
    spec = get_language_spec(language)
    path = (content_dir / f"{spec.key}.json") if content_dir else spec.content_path

    if not path.exists():
        return [f"[{language}] Missing content file: {path}"], warnings

    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("schema_version") != 2:
        errors.append(f"[{language}] Expected schema_version 2, got {data.get('schema_version')}")
    if data.get("language") != language:
        errors.append(f"[{language}] JSON 'language' field mismatch: {data.get('language')}")

    items = data.get("items")
    if not isinstance(items, list) or not items:
        errors.append(f"[{language}] 'items' must be a non-empty list.")
        return errors, warnings

    seen_ids = set()
    seen_texts = set()
    level_counts: Dict[int, int] = {1: 0, 2: 0, 3: 0, 4: 0, 5: 0}
    level_diffs: Dict[int, List[int]] = {1: [], 2: [], 3: [], 4: [], 5: []}

    for it in items:
        missing = REQUIRED_FIELDS - set(it.keys())
        if missing:
            errors.append(f"[{language}] Item missing fields {sorted(missing)}: {it.get('id')}")
            continue

        iid = it["id"]
        if iid in seen_ids:
            errors.append(f"[{language}] Duplicate id: {iid}")
        seen_ids.add(iid)

        txt = (it["text"] or "").strip()
        if not txt:
            errors.append(f"[{language}] Empty text in {iid}")
            continue
        if txt.lower() in seen_texts:
            errors.append(f"[{language}] Duplicate text: '{txt}'")
        seen_texts.add(txt.lower())

        if it["type"] not in VALID_TYPES:
            errors.append(f"[{language}] Invalid type '{it['type']}' in {iid}")
        if it["type"] == "twister" and len(txt.split()) < 8:
            errors.append(f"[{language}] Twister '{iid}' must have at least 8 words.")

        lvl = it["level"]
        if not isinstance(lvl, int) or lvl not in (1, 2, 3, 4, 5):
            errors.append(f"[{language}] Invalid level '{lvl}' in {iid}")
        else:
            level_counts[lvl] += 1
            level_diffs[lvl].append(int(it["difficulty"]))

        if spec.script == "Devanagari":
            if _has_ascii_alpha(txt) or not _has_devanagari(txt):
                errors.append(f"[{language}] Script error in {iid}: '{txt}'")
        else:
            if _has_devanagari(txt):
                errors.append(f"[{language}] Unexpected Devanagari in {iid}: '{txt}'")

        if it["reviewed"] and (not it["reviewer"] or not it["reviewed_on"]):
            errors.append(f"[{language}] Reviewed item {iid} must have reviewer and reviewed_on.")

        try:
            _, phones = compute_difficulty(txt, language)
            if not phones:
                errors.append(f"[{language}] Empty phonemization for {iid}: '{txt}'")
        except Exception as exc:
            errors.append(f"[{language}] Phonemization failed for {iid}: {exc}")

    # Check minimum targets as warnings
    for k, min_cnt in _load_minimums().items():
        lvl_i = int(k)
        if level_counts.get(lvl_i, 0) < int(min_cnt):
            warnings.append(f"[{language}] Level {lvl_i} has {level_counts.get(lvl_i, 0)}/{min_cnt} items.")

    return errors, warnings


def validate_all(content_dir: Path | None = None) -> List[str]:
    all_errors: List[str] = []
    for lang in SUPPORTED_LANGUAGES:
        errs, _ = validate_language_content(lang, content_dir=content_dir)
        all_errors.extend(errs)
    return all_errors


def main() -> None:
    any_err = False
    for lang in SUPPORTED_LANGUAGES:
        errs, warns = validate_language_content(lang)
        for w in warns:
            print(f"WARN: {w}")
        if errs:
            any_err = True
            for e in errs:
                print(f"FAIL: {e}")
        else:
            print(f"PASS: {lang}")
    sys.exit(1 if any_err else 0)


if __name__ == "__main__":
    main()
