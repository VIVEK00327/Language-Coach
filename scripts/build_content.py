#!/usr/bin/env python3
"""Build data/processed/content_index.json with precomputed phonemes & difficulty."""
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ml.content.difficulty import compute_difficulty
from ml.languages import SUPPORTED_LANGUAGES, get_language_spec
from scripts.validate_content import validate_all

OUT_PATH = ROOT / "data" / "processed" / "content_index.json"


def build_index() -> dict:
    errors = validate_all()
    if errors:
        raise RuntimeError("Content validation failed:\n" + "\n".join(errors))

    index: dict = {"schema_version": 2, "languages": {}}
    for lang in SUPPORTED_LANGUAGES:
        spec = get_language_spec(lang)
        raw = json.loads(spec.content_path.read_text(encoding="utf-8"))
        built_items = []
        for it in raw.get("items", []):
            diff, phones = compute_difficulty(it["text"], lang)
            entry = dict(it)
            entry["difficulty"] = diff
            entry["phonemes"] = phones
            built_items.append(entry)
        index["languages"][lang] = {
            "language": lang,
            "note": raw.get("note", ""),
            "items": built_items,
        }

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(index, indent=2, ensure_ascii=False), encoding="utf-8")
    return index


def main() -> None:
    idx = build_index()
    for lang, d in idx["languages"].items():
        print(f"Built {lang}: {len(d['items'])} items")
    print(f"Wrote {OUT_PATH}")


if __name__ == "__main__":
    main()
