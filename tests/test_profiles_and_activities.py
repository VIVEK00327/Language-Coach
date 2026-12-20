"""Tests for profiles, SQLite migration, weak-sound analytics, daily set, and CSV export (F8/F9)."""
import json
import sqlite3
import pytest

from app import create_app, db
from app.services import activities


@pytest.fixture
def isolated_db(tmp_path, monkeypatch):
    db_file = tmp_path / "test_progress.db"
    monkeypatch.setattr(db, "DB_PATH", db_file)
    return db_file


def test_sqlite_migration_preserves_old_attempts(isolated_db):
    # Create legacy schema without profiles, profile_id, or mode
    conn = sqlite3.connect(isolated_db)
    conn.execute("""CREATE TABLE attempts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP,
        language TEXT, target_text TEXT, overall_score REAL, result_json TEXT)""")
    conn.execute(
        "INSERT INTO attempts (language, target_text, overall_score, result_json) VALUES (?,?,?,?)",
        ("english", "ship", 85.0, json.dumps({"words": []})),
    )
    conn.commit()
    conn.close()

    rows = db.list_attempts()
    assert len(rows) == 1
    assert rows[0]["target_text"] == "ship"
    assert rows[0]["mode"] == "free"
    assert rows[0]["profile_id"] == 1
    profiles = db.list_profiles()
    assert any(p["name"] == "Guest" for p in profiles)


def test_weak_sounds_min_attempts_and_error_rate(isolated_db):
    res_wrong = {
        "language": "english",
        "target_text": "ship",
        "overall_score": 50.0,
        "words": [{"word": "ship", "phonemes": [
            {"expected": "ʃ", "status": "wrong"},
            {"expected": "ɪ", "status": "correct"},
        ]}],
    }
    for _ in range(5):
        db.save_attempt(res_wrong, profile_id=1, mode="free")

    weak = db.get_weak_sounds(profile_id=1, language="english", min_attempts=5)
    assert len(weak) == 2
    assert weak[0]["phoneme"] == "ʃ"
    assert weak[0]["error_rate"] == 1.0
    assert "ship" in weak[0]["examples"]


def test_daily_set_is_deterministic(isolated_db):
    d1 = activities.get_daily_set(profile_id=1, language="english", target_date="2026-12-20")
    d2 = activities.get_daily_set(profile_id=1, language="english", target_date="2026-12-20")
    assert len(d1["items"]) == 5
    assert [i["text"] for i in d1["items"]] == [i["text"] for i in d2["items"]]


def test_profiles_stats_and_csv_endpoints(isolated_db):
    app = create_app()
    app.config["TESTING"] = True
    client = app.test_client()

    r_create = client.post("/api/profiles", json={"name": "Asha"})
    assert r_create.status_code == 201
    asha_id = r_create.get_json()["id"]

    # Duplicate rejected
    assert client.post("/api/profiles", json={"name": "Asha"}).status_code == 400

    db.save_attempt({"language": "english", "target_text": "hello", "overall_score": 90.0}, profile_id=asha_id, mode="daily")
    stats = client.get(f"/api/stats?profile={asha_id}&language=english").get_json()
    assert stats["attempt_count"] == 1
    assert stats["best_score"] == 90.0

    csv_res = client.get(f"/api/attempts.csv?profile={asha_id}")
    assert csv_res.status_code == 200
    assert "text/csv" in csv_res.content_type
    assert b"date,language,text,score,mode" in csv_res.data
    assert b"hello" in csv_res.data

    mp_res = client.get("/api/minimal-pairs/english")
    assert mp_res.status_code == 200
    assert len(mp_res.get_json()["pairs"]) >= 5
