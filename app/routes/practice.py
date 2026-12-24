"""API routes and page views. OWNER: Role 4.
Provides Home (/), Practice (/practice), and Progress (/progress) pages,
plus /api/transcribe (fast Whisper preview), /api/assess, /api/languages, /api/content, /api/progress.
"""
from datetime import datetime
import csv
import io
import json
import logging
import os
import re
import tempfile
import time
from pathlib import Path
from flask import Blueprint, Response, jsonify, render_template, request
from app import db
from app.services import activities
from ml.pipeline import assess
from ml.languages import SUPPORTED_LANGUAGES, get_language_spec, list_languages_metadata
from ml.speech.audio_utils import load_audio, check_audio_quality
from ml.speech.transcriber import transcribe_audio

log = logging.getLogger(__name__)

bp = Blueprint("practice", __name__)
CONTENT_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "content"
DEBUG_AUDIO_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "raw" / "debug"
SUPPORTED = SUPPORTED_LANGUAGES


def _save_and_validate_wav(audio_file):
    """Save uploaded WAV to a temporary path and validate RIFF....WAVE signature.

    Returns (tmp_path, raw_audio, error_response_tuple_or_None).
    Caller MUST unlink tmp_path in finally.
    """
    if not audio_file or not audio_file.filename:
        return None, None, (jsonify({"error": "Audio must be a WAV recording, please try again."}), 400)

    tmp = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
    tmp_path = tmp.name
    tmp.close()

    try:
        audio_file.save(tmp_path)
        if os.path.getsize(tmp_path) < 44:
            return tmp_path, None, (jsonify({"error": "Audio must be a WAV recording, please try again."}), 400)

        with open(tmp_path, "rb") as f:
            header = f.read(12)
        if len(header) < 12 or header[:4] != b"RIFF" or header[8:12] != b"WAVE":
            return tmp_path, None, (jsonify({"error": "Audio must be a WAV recording, please try again."}), 400)

        raw_audio = load_audio(tmp_path, sr=16_000)
        return tmp_path, raw_audio, None
    except Exception as read_err:
        log.warning("Failed to load uploaded WAV '%s': %s", tmp_path, read_err)
        return tmp_path, None, (jsonify({"error": "Audio must be a WAV recording, please try again."}), 400)


# -------------------------------------------------------------------------
# Page Views
# -------------------------------------------------------------------------
@bp.get("/")
def index():
    """Landing page introducing Language Coach."""
    return render_template("home.html")


@bp.get("/practice")
def practice():
    """Interactive practice studio with live audio recording and phoneme scoring."""
    return render_template("practice.html")


@bp.get("/progress")
def progress_view():
    """Learner progress dashboard and attempt history."""
    return render_template("progress.html")


# -------------------------------------------------------------------------
# API Endpoints (Additive Contract)
# -------------------------------------------------------------------------
@bp.get("/api/languages")
def languages():
    return jsonify(SUPPORTED)


@bp.get("/api/languages/meta")
def languages_meta():
    """Return registry metadata (locales, accent modes, script, TTS notes)."""
    return jsonify(list_languages_metadata())


@bp.get("/api/content/<language>")
def content(language):
    path = CONTENT_DIR / f"{language}.json"
    if language not in SUPPORTED or not path.exists():
        return jsonify({"error": "unknown language"}), 404
    raw = json.loads(path.read_text(encoding="utf-8"))
    if "items" in raw and "levels" not in raw:
        levels = {"beginner": [], "intermediate": [], "advanced": []}
        for it in raw["items"]:
            lvl_num = int(it.get("level", 2))
            tier = "beginner" if lvl_num <= 2 else ("intermediate" if lvl_num == 3 else "advanced")
            entry = dict(it)
            entry["level_num"] = lvl_num
            entry["level"] = tier
            entry["transliteration"] = entry.get("translit", "")
            levels[tier].append(entry)
        raw["levels"] = levels
    return jsonify(raw)


def _load_content_index() -> dict:
    cache_path = CONTENT_DIR.parent / "processed" / "content_index.json"
    if not cache_path.exists():
        from scripts.build_content import build_index
        return build_index()
    return json.loads(cache_path.read_text(encoding="utf-8"))


@bp.get("/api/curriculum")
def curriculum():
    lang = (request.args.get("language") or "english").strip().lower()
    if lang not in SUPPORTED:
        return jsonify({"error": "unknown language"}), 404
    idx = _load_content_index()
    items = (idx.get("languages", {}).get(lang) or {}).get("items", [])
    levels = []
    for lvl in (1, 2, 3, 4, 5):
        lvl_items = [it for it in items if int(it.get("level", 0)) == lvl]
        levels.append({
            "level": lvl,
            "count": len(lvl_items),
            "reviewed_count": sum(1 for it in lvl_items if it.get("reviewed")),
        })
    return jsonify({"language": lang, "total": len(items), "levels": levels})


@bp.get("/api/items")
def list_items_route():
    lang = (request.args.get("language") or "english").strip().lower()
    if lang not in SUPPORTED:
        return jsonify({"error": "unknown language"}), 404
    level_raw = request.args.get("level", "").strip()
    itype = request.args.get("type", "").strip().lower()
    idx = _load_content_index()
    items = (idx.get("languages", {}).get(lang) or {}).get("items", [])
    if level_raw.isdigit():
        items = [it for it in items if int(it.get("level", 0)) == int(level_raw)]
    if itype:
        items = [it for it in items if (it.get("type") or "").lower() == itype]
    return jsonify({"language": lang, "count": len(items), "items": items})


@bp.post("/api/transcribe")
def transcribe_route():
    """Fast Whisper heard-text preview endpoint for voice-assistant UX."""
    t0 = time.perf_counter()
    audio = request.files.get("audio")
    language = request.form.get("language", "english").lower().strip()
    text = request.form.get("text", "").strip()

    if language not in SUPPORTED:
        language = "english"

    tmp_path, raw_audio, err_resp = _save_and_validate_wav(audio)
    try:
        if err_resp is not None:
            return err_resp

        quality = check_audio_quality(raw_audio, sr=16_000)
        if not quality["ok"]:
            return jsonify({
                "heard_text": "",
                "heard_match": None,
                "audio_quality": quality,
                "error": quality["message"],
            }), 400

        res = transcribe_audio(raw_audio, target_text=text, language=language)
        return jsonify({
            "heard_text": res.get("heard_text") or "",
            "target_text": text,
            "heard_match": res.get("heard_match"),
            "whisper_model": res.get("whisper_model"),
            "transcribe_sec": round(time.perf_counter() - t0, 4),
        }), 200
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except Exception as cleanup_err:
                log.warning("Failed to cleanup temp WAV '%s': %s", tmp_path, cleanup_err)


@bp.post("/api/assess")
def assess_route():
    audio = request.files.get("audio")
    language = request.form.get("language", "english").lower().strip()
    text = request.form.get("text", "").strip()
    if not text or language not in SUPPORTED:
        return jsonify({"error": "text and a supported language are required"}), 400

    spec = get_language_spec(language)
    accent = request.form.get("accent", os.getenv("TARGET_ACCENT", "standard")).lower().strip()
    if accent not in spec.accent_modes:
        accent = spec.accent_modes[0] if spec.accent_modes else "standard"

    tmp_path, raw_audio, err_resp = _save_and_validate_wav(audio)
    try:
        if err_resp is not None:
            return err_resp

        # Optional Debug Audio Logging (SAVE_DEBUG_AUDIO=1)
        if os.getenv("SAVE_DEBUG_AUDIO", "0") in ("1", "true", "True"):
            try:
                DEBUG_AUDIO_DIR.mkdir(parents=True, exist_ok=True)
                timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
                clean_slug = re.sub(r"[^\w\-_]", "_", text)[:25]
                debug_file = DEBUG_AUDIO_DIR / f"{timestamp}_{language}_{clean_slug}.wav"

                import soundfile as sf
                sf.write(str(debug_file), raw_audio, 16_000, subtype="PCM_16")

                duration_sec = len(raw_audio) / 16_000.0
                peak = float(abs(raw_audio).max()) if len(raw_audio) else 0.0
                rms = float((raw_audio ** 2).mean() ** 0.5) if len(raw_audio) else 0.0
                log.info(
                    "DEBUG AUDIO SAVED: '%s' | Duration: %.2fs | Peak: %.4f | RMS: %.4f | SR: 16000 Hz",
                    debug_file.name, duration_sec, peak, rms,
                )
            except Exception as debug_err:
                log.warning("Could not save debug audio: %s", debug_err)

        # Quality Gate Check before scoring
        quality = check_audio_quality(raw_audio, sr=16_000)
        if not quality["ok"]:
            log.info("Audio rejected by quality gate: %s (%s)", quality["status"], quality["issues"])
            return jsonify({
                "error": quality["message"],
                "audio_quality": quality,
            }), 400

        try:
            result = assess(tmp_path, text, language, accent_mode=accent).to_dict()
            result["audio_quality"] = quality
        except Exception as pipeline_err:
            log.exception("Assessment failed on '%s' (%s): %s", text, language, pipeline_err)
            return jsonify({"error": f"Assessment service error: {pipeline_err}"}), 500

        profile_id_raw = request.form.get("profile_id")
        profile_id = int(profile_id_raw) if (profile_id_raw and profile_id_raw.isdigit()) else None
        mode = (request.form.get("mode") or "free").strip().lower()
        db.save_attempt(result, profile_id=profile_id, mode=mode)
        return jsonify(result), 200
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except Exception as cleanup_err:
                log.warning("Failed to remove temp file '%s': %s", tmp_path, cleanup_err)


def _parse_int_arg(name: str, default=None):
    val = request.args.get(name, "").strip()
    if not val:
        return default
    try:
        return int(val)
    except ValueError:
        return default


@bp.get("/api/progress")
def progress():
    profile_id = _parse_int_arg("profile")
    language = request.args.get("language", "").strip().lower() or None
    days = _parse_int_arg("days")
    limit = _parse_int_arg("limit", 50)
    include_result = request.args.get("include_result", "0") in ("1", "true", "True")
    return jsonify(db.list_attempts(limit=limit, profile_id=profile_id, language=language, days=days, include_result=include_result))


@bp.get("/api/profiles")
def get_profiles():
    return jsonify(db.list_profiles())


@bp.post("/api/profiles")
def create_profile_route():
    body = request.get_json(silent=True) or {}
    name = body.get("name", "")
    try:
        profile = db.create_profile(name)
        return jsonify(profile), 201
    except ValueError as err:
        return jsonify({"error": str(err)}), 400


@bp.get("/api/stats")
def get_stats_route():
    profile_id = _parse_int_arg("profile")
    language = request.args.get("language", "").strip().lower() or None
    days = _parse_int_arg("days")
    return jsonify(db.get_stats(profile_id=profile_id, language=language, days=days))


@bp.get("/api/weak-sounds")
def get_weak_sounds_route():
    profile_id = _parse_int_arg("profile")
    language = request.args.get("language", "").strip().lower() or None
    min_att = _parse_int_arg("min_attempts", 5)
    return jsonify(db.get_weak_sounds(profile_id=profile_id, language=language, min_attempts=min_att))


@bp.get("/api/daily-set")
def get_daily_set_route():
    profile_id = db.get_or_default_profile_id(_parse_int_arg("profile"))
    language = (request.args.get("language") or "english").strip().lower()
    if language not in SUPPORTED:
        return jsonify({"error": "Unsupported language"}), 404
    return jsonify(activities.get_daily_set(profile_id=profile_id, language=language))


@bp.get("/api/weak-drill")
def get_weak_drill_route():
    language = (request.args.get("language") or "english").strip().lower()
    phoneme = request.args.get("phoneme", "").strip()
    if language not in SUPPORTED:
        return jsonify({"error": "Unsupported language"}), 404
    return jsonify({"language": language, "phoneme": phoneme, "items": activities.get_words_for_phoneme(language, phoneme)})


@bp.get("/api/minimal-pairs/<language>")
def get_minimal_pairs_route(language: str):
    lang = language.lower().strip()
    if lang not in SUPPORTED:
        return jsonify({"error": "Unsupported language"}), 404
    mp_path = CONTENT_DIR / "minimal_pairs.json"
    if not mp_path.exists():
        return jsonify({"language": lang, "pairs": []})
    data = json.loads(mp_path.read_text(encoding="utf-8"))
    return jsonify({"language": lang, "pairs": data.get(lang, [])})


@bp.get("/api/study/config")
def study_config():
    enabled = os.getenv("STUDY_MODE", "0") in ("1", "true", "True")
    return jsonify({
        "enabled": enabled,
        "pre_post_words": ["ship", "sheep", "thin", "this", "thirty", "water", "vine", "wine"],
    })


@bp.get("/api/attempts.csv")
def export_attempts_csv():
    profile_id = _parse_int_arg("profile")
    language = request.args.get("language", "").strip().lower() or None
    days = _parse_int_arg("days")
    rows = db.list_attempts(limit=500, profile_id=profile_id, language=language, days=days)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["date", "language", "text", "score", "mode"])
    for r in rows:
        writer.writerow([r["created_at"], r["language"], r["target_text"], r["overall_score"], r["mode"]])
    return Response(
        buf.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=attempts.csv"},
    )
