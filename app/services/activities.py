"""Practice activity generators: Daily Set & Weak-Sound Drill (F9). OWNER: Role 4."""
from datetime import date
import functools
import json
import random
from pathlib import Path
from typing import Dict, List

from app import db
from ml.languages import get_language_spec
from ml.reference.reference_phonemes import get_reference_phonemes_per_word

CONTENT_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "content"


def load_language_items(language: str) -> List[dict]:
    """Load flattened content items for *language* (supports v2 items and legacy levels)."""
    spec = get_language_spec(language)
    path = CONTENT_DIR / f"{spec.key}.json"
    if not path.exists():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    if "items" in data:
        out = []
        for it in data["items"]:
            entry = dict(it)
            lvl_num = int(entry.get("level", 2))
            entry["tier"] = "beginner" if lvl_num <= 2 else ("intermediate" if lvl_num == 3 else "advanced")
            entry["transliteration"] = entry.get("translit", "")
            out.append(entry)
        return out
    items: List[dict] = []
    levels = data.get("levels") or {}
    for lvl in ("beginner", "intermediate", "advanced"):
        for item in levels.get(lvl) or []:
            entry = dict(item)
            entry.setdefault("level", lvl)
            items.append(entry)
    return items


@functools.lru_cache(maxsize=2048)
def _cached_word_phonemes(language: str, text: str) -> tuple:
    per_word = get_reference_phonemes_per_word(text, language)
    merged = []
    for wp in per_word:
        merged.extend(wp)
    return tuple(merged)


def get_words_for_phoneme(language: str, phoneme: str) -> List[dict]:
    """Return content items in *language* whose reference IPA contains *phoneme*."""
    target = (phoneme or "").strip()
    if not target:
        return []
    matched = []
    for item in load_language_items(language):
        phones = _cached_word_phonemes(language, item["text"])
        if target in phones:
            matched.append({**item, "phonemes": list(phones)})
    return matched


def get_daily_set(profile_id: int, language: str, target_date: str = "") -> dict:
    """Return deterministic 5-item Daily Set for (date, profile_id, language)."""
    day_str = target_date or date.today().isoformat()
    all_items = load_language_items(language)
    if not all_items:
        return {"date": day_str, "language": language, "items": [], "completed": 0, "total": 0}

    rng = random.Random(f"{day_str}:{profile_id}:{language}")
    single_words = [it for it in all_items if len(it["text"].split()) == 1]
    sentences = [it for it in all_items if len(it["text"].split()) > 1]
    if not single_words:
        single_words = list(all_items)

    chosen: List[dict] = []
    seen_texts = set()

    def _pick(pool: List[dict], count: int, reason: str):
        shuffled = list(pool)
        rng.shuffle(shuffled)
        for it in shuffled:
            if len(chosen) >= 5 or count <= 0:
                break
            if it["text"] not in seen_texts:
                seen_texts.add(it["text"])
                chosen.append({**it, "reason": reason})
                count -= 1

    # 1. Up to 2 words containing weakest sounds
    weak = db.get_weak_sounds(profile_id=profile_id, language=language, min_attempts=5)
    weak_pool: List[dict] = []
    for w in weak[:3]:
        weak_pool.extend(get_words_for_phoneme(language, w["phoneme"]))
    if weak_pool:
        _pick(weak_pool, 2, "weak_sound")

    # 2. Least-practised or beginner words
    recent = db.list_attempts(limit=200, profile_id=profile_id, language=language)
    counts: Dict[str, int] = {}
    for r in recent:
        counts[r["target_text"]] = counts.get(r["target_text"], 0) + 1
    if not recent:
        beginners = [it for it in single_words if it.get("level") == "beginner"]
        _pick(beginners or single_words, 4 - len(chosen), "beginner")
    else:
        least = sorted(single_words, key=lambda it: counts.get(it["text"], 0))
        _pick(least[:12], 4 - len(chosen), "least_practised")

    # 3. 1 sentence
    if sentences:
        _pick(sentences, 1, "sentence")
    if len(chosen) < 5:
        _pick(all_items, 5 - len(chosen), "practice")

    # Count completed today in daily mode
    today_attempts = db.list_attempts(limit=100, profile_id=profile_id, language=language, days=1)
    done_texts = {
        a["target_text"]
        for a in today_attempts
        if a.get("mode") == "daily" and str(a.get("created_at", "")).startswith(day_str)
    }
    for it in chosen:
        it["done"] = it["text"] in done_texts

    completed = sum(1 for it in chosen if it["done"])
    return {
        "date": day_str,
        "language": language,
        "items": chosen,
        "completed": completed,
        "total": len(chosen),
    }
