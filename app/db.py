"""SQLite helper with safe migrations, profiles, and analytics. OWNER: Role 4."""
from datetime import date, datetime, timedelta, timezone
import json
import sqlite3
from pathlib import Path
from typing import Dict, List, Optional

from app.config import Config

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / Config.DATABASE_PATH
VALID_MODES = ("free", "daily", "weak", "pairs", "sentence", "pre", "post")


def _migrate(conn: sqlite3.Connection) -> None:
    """Safely migrate existing SQLite database without losing attempts."""
    conn.execute("""CREATE TABLE IF NOT EXISTS attempts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP,
        language TEXT, target_text TEXT, overall_score REAL, result_json TEXT)""")

    conn.execute("""CREATE TABLE IF NOT EXISTS profiles (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT UNIQUE NOT NULL,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP)""")

    conn.execute("INSERT OR IGNORE INTO profiles (name) VALUES ('Guest')")
    guest_row = conn.execute("SELECT id FROM profiles WHERE name = 'Guest'").fetchone()
    guest_id = int(guest_row["id"]) if guest_row else 1

    cols = {r["name"] for r in conn.execute("PRAGMA table_info(attempts)").fetchall()}
    if "profile_id" not in cols:
        conn.execute(f"ALTER TABLE attempts ADD COLUMN profile_id INTEGER DEFAULT {guest_id}")
        conn.execute("UPDATE attempts SET profile_id = ? WHERE profile_id IS NULL", (guest_id,))
    if "mode" not in cols:
        conn.execute("ALTER TABLE attempts ADD COLUMN mode TEXT DEFAULT 'free'")
        conn.execute("UPDATE attempts SET mode = 'free' WHERE mode IS NULL")


def get_conn() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    _migrate(conn)
    return conn


def list_profiles() -> List[dict]:
    with get_conn() as c:
        rows = c.execute("SELECT id, name, created_at FROM profiles ORDER BY id ASC").fetchall()
    return [dict(r) for r in rows]


def create_profile(name: str) -> dict:
    clean = " ".join((name or "").strip().split())
    if not clean:
        raise ValueError("Profile name cannot be empty.")
    if len(clean) > 40:
        raise ValueError("Profile name must be 40 characters or fewer.")
    with get_conn() as c:
        existing = c.execute("SELECT id FROM profiles WHERE LOWER(name) = LOWER(?)", (clean,)).fetchone()
        if existing:
            raise ValueError(f"Profile '{clean}' already exists.")
        cur = c.execute("INSERT INTO profiles (name) VALUES (?)", (clean,))
        row = c.execute("SELECT id, name, created_at FROM profiles WHERE id = ?", (cur.lastrowid,)).fetchone()
    return dict(row)


def get_or_default_profile_id(profile_id: Optional[int] = None) -> int:
    with get_conn() as c:
        if profile_id is not None:
            row = c.execute("SELECT id FROM profiles WHERE id = ?", (int(profile_id),)).fetchone()
            if row:
                return int(row["id"])
        row = c.execute("SELECT id FROM profiles WHERE name = 'Guest'").fetchone()
        return int(row["id"]) if row else 1


def save_attempt(result: dict, profile_id: Optional[int] = None, mode: str = "free") -> None:
    pid = get_or_default_profile_id(profile_id)
    clean_mode = mode if mode in VALID_MODES else "free"
    with get_conn() as c:
        c.execute(
            "INSERT INTO attempts (language, target_text, overall_score, result_json, profile_id, mode) "
            "VALUES (?,?,?,?,?,?)",
            (result["language"], result["target_text"], result["overall_score"], json.dumps(result), pid, clean_mode),
        )


def _build_where(
    profile_id: Optional[int] = None,
    language: Optional[str] = None,
    days: Optional[int] = None,
):
    clauses = []
    params: list = []
    if profile_id is not None:
        clauses.append("profile_id = ?")
        params.append(int(profile_id))
    if language:
        clauses.append("language = ?")
        params.append(language.lower().strip())
    if days is not None and int(days) > 0:
        cutoff = (datetime.now(timezone.utc) - timedelta(days=int(days))).strftime("%Y-%m-%d %H:%M:%S")
        clauses.append("created_at >= ?")
        params.append(cutoff)
    where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
    return where_sql, params


def list_attempts(
    limit: int = 50,
    profile_id: Optional[int] = None,
    language: Optional[str] = None,
    days: Optional[int] = None,
    include_result: bool = False,
) -> List[dict]:
    where_sql, params = _build_where(profile_id=profile_id, language=language, days=days)
    cols = "id, created_at, language, target_text, overall_score, profile_id, COALESCE(mode, 'free') AS mode"
    if include_result:
        cols += ", result_json"
    sql = f"SELECT {cols} FROM attempts {where_sql} ORDER BY id DESC LIMIT ?"
    params.append(int(limit))
    with get_conn() as c:
        rows = c.execute(sql, params).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        if include_result and d.get("result_json"):
            try:
                d["result"] = json.loads(d.pop("result_json"))
            except Exception:
                d["result"] = {}
        out.append(d)
    return out


def get_stats(
    profile_id: Optional[int] = None,
    language: Optional[str] = None,
    days: Optional[int] = None,
) -> dict:
    where_sql, params = _build_where(profile_id=profile_id, language=language, days=days)
    with get_conn() as c:
        agg = c.execute(
            f"SELECT COUNT(*) AS cnt, AVG(overall_score) AS avg_s, MAX(overall_score) AS max_s "
            f"FROM attempts {where_sql}",
            params,
        ).fetchone()
        # Streak & 30-day calendar use all dates for this profile/language (not truncated by days=7)
        cal_where, cal_params = _build_where(profile_id=profile_id, language=language, days=None)
        date_rows = c.execute(
            f"SELECT substr(created_at, 1, 10) AS d, COUNT(*) AS cnt FROM attempts {cal_where} GROUP BY d",
            cal_params,
        ).fetchall()

    daily_counts: Dict[str, int] = {r["d"]: int(r["cnt"]) for r in date_rows if r["d"]}
    today = date.today()
    streak = 0
    cursor = today if today.isoformat() in daily_counts else (today - timedelta(days=1))
    while cursor.isoformat() in daily_counts:
        streak += 1
        cursor -= timedelta(days=1)

    return {
        "attempt_count": int(agg["cnt"] or 0),
        "average_score": round(float(agg["avg_s"]), 1) if agg["avg_s"] is not None else 0.0,
        "best_score": round(float(agg["max_s"]), 1) if agg["max_s"] is not None else 0.0,
        "streak_days": streak,
        "daily_counts": daily_counts,
    }


def get_weak_sounds(
    profile_id: Optional[int] = None,
    language: Optional[str] = None,
    min_attempts: int = 5,
) -> List[dict]:
    where_sql, params = _build_where(profile_id=profile_id, language=language, days=None)
    with get_conn() as c:
        rows = c.execute(
            f"SELECT target_text, result_json FROM attempts {where_sql} ORDER BY id DESC LIMIT 500",
            params,
        ).fetchall()

    counts: Dict[str, Dict[str, object]] = {}
    for r in rows:
        try:
            res = json.loads(r["result_json"] or "{}")
        except Exception:
            continue
        target = r["target_text"] or ""
        for w in res.get("words") or []:
            for p in w.get("phonemes") or []:
                sym = (p.get("expected") or "").strip()
                if not sym:
                    continue
                entry = counts.setdefault(sym, {"attempts": 0, "wrong": 0, "examples": []})
                entry["attempts"] = int(entry["attempts"]) + 1
                if p.get("status") == "wrong":
                    entry["wrong"] = int(entry["wrong"]) + 1
                    ex: List[str] = entry["examples"]  # type: ignore[assignment]
                    if target and target not in ex and len(ex) < 3:
                        ex.append(target)

    out = []
    for sym, data in counts.items():
        att = int(data["attempts"])
        if att < min_attempts:
            continue
        wrong = int(data["wrong"])
        out.append({
            "phoneme": sym,
            "attempts": att,
            "wrong": wrong,
            "error_rate": round(wrong / att, 3),
            "examples": data["examples"],
        })
    out.sort(key=lambda x: (-x["error_rate"], -x["attempts"], x["phoneme"]))
    return out
