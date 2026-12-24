"""Tests for Content Management System (schema v2, difficulty, validator, build cache, endpoints)."""
import json

from app import create_app
from ml.content.difficulty import compute_difficulty
from scripts.build_content import build_index
from scripts.validate_content import validate_language_content


def test_difficulty_ordering_on_known_examples():
    d_easy, _ = compute_difficulty("cat", "english")
    d_hard, _ = compute_difficulty("thirty three thousand", "english")
    assert 1 <= d_easy <= 5
    assert 1 <= d_hard <= 5
    assert d_hard > d_easy


def test_validator_catches_bad_fixtures(tmp_path):
    bad_dir = tmp_path / "content"
    bad_dir.mkdir()
    bad_data = {
        "schema_version": 2,
        "language": "english",
        "items": [
            {
                "id": "en-w-0001", "type": "word", "level": 1, "text": "cat",
                "translit": "", "tags": [], "difficulty": 1, "source": "original",
                "reviewed": True, "reviewer": "", "reviewed_on": "",
            },
            {
                "id": "en-w-0001", "type": "twister", "level": 5, "text": "short twister",
                "translit": "", "tags": [], "difficulty": 1, "source": "original",
                "reviewed": False, "reviewer": "", "reviewed_on": "",
            },
        ],
    }
    (bad_dir / "english.json").write_text(json.dumps(bad_data), encoding="utf-8")
    errs, _ = validate_language_content("english", content_dir=bad_dir)
    joined = "\n".join(errs)
    assert "Duplicate id" in joined
    assert "Twister" in joined
    assert "reviewer" in joined


def test_build_cache_and_curriculum_endpoints():
    idx = build_index()
    assert idx["schema_version"] == 2
    assert len(idx["languages"]["english"]["items"]) >= 30

    app = create_app()
    app.config["TESTING"] = True
    client = app.test_client()

    cur = client.get("/api/curriculum?language=english")
    assert cur.status_code == 200
    assert cur.get_json()["total"] >= 30

    items = client.get("/api/items?language=english&type=word")
    assert items.status_code == 200
    assert items.get_json()["count"] > 0
