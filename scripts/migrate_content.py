#!/usr/bin/env python3
"""Migrate data/content/*.json from tiered v1 format to schema_version 2."""
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ml.content.difficulty import compute_difficulty, load_hard_sounds
from ml.languages import SUPPORTED_LANGUAGES

CONTENT_DIR = ROOT / "data" / "content"
REPORT_PATH = ROOT / "docs" / "report" / "content_migration.md"

_LANG_PREFIX = {"english": "en", "hindi": "hi", "french": "fr", "sanskrit": "sa"}
_TYPE_PREFIX = {"sound": "s", "pair": "p", "word": "w", "phrase": "ph", "sentence": "se", "twister": "tw"}


def _infer_type_and_level(text: str, old_tier: str) -> tuple[str, int]:
    wc = len((text or "").strip().split())
    if wc <= 1:
        item_type = "word"
        level = 1 if old_tier == "beginner" else (2 if old_tier == "intermediate" else 4)
    elif wc <= 4:
        item_type = "phrase"
        level = 3 if old_tier != "advanced" else 4
    else:
        item_type = "sentence"
        level = 5
    return item_type, level


def migrate_file(lang: str) -> dict:
    path = CONTENT_DIR / f"{lang}.json"
    raw = json.loads(path.read_text(encoding="utf-8"))
    if raw.get("schema_version") == 2 and "items" in raw:
        return {"language": lang, "migrated": 0, "total": len(raw["items"]), "note": "Already v2"}

    hard_set = set(load_hard_sounds().get(lang, []))
    items = []
    idx = 1
    levels = raw.get("levels") or {}
    for tier in ("beginner", "intermediate", "advanced"):
        for old in levels.get(tier) or []:
            text = old["text"].strip()
            itype, lvl = _infer_type_and_level(text, tier)
            diff, phones = compute_difficulty(text, lang)
            tags = sorted({p for p in phones if p in hard_set})
            item_id = f"{_LANG_PREFIX[lang]}-{_TYPE_PREFIX[itype]}-{idx:04d}"
            idx += 1
            items.append({
                "id": item_id,
                "type": itype,
                "level": lvl,
                "text": text,
                "translit": old.get("transliteration") or old.get("translit") or "",
                "tags": tags,
                "difficulty": diff,
                "source": "TO VERIFY",
                "reviewed": bool(old.get("reviewed", False)),
                "reviewer": "",
                "reviewed_on": "",
                "notes": old.get("ipa", ""),
            })

    out = {
        "schema_version": 2,
        "language": lang,
        "note": raw.get("note", "not yet checked by a native speaker or teacher"),
        "items": items,
    }
    path.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return {"language": lang, "migrated": len(items), "total": len(items), "note": "Migrated v1 -> v2"}


def main() -> None:
    lines = ["# Content Migration Report (v1 -> schema_version 2)", ""]
    for lang in SUPPORTED_LANGUAGES:
        res = migrate_file(lang)
        lines.append(f"- **{lang}**: {res['note']} ({res['total']} items)")
        print(f"{lang}: {res['note']} ({res['total']} items)")
    REPORT_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Wrote {REPORT_PATH}")


if __name__ == "__main__":
    main()
