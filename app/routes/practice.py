"""API routes and page views. OWNER: Role 4.
Provides Home (/), Practice (/practice), and Progress (/progress) pages,
plus the core /api/assess, /api/languages, /api/content, /api/progress endpoints.
"""
from datetime import datetime
import json
import logging
import os
import re
import tempfile
from pathlib import Path
from flask import Blueprint, jsonify, render_template, request
from app import db
from ml.pipeline import assess
from ml.reference.reference_phonemes import SUPPORTED
from ml.speech.audio_utils import load_audio, check_audio_quality

log = logging.getLogger(__name__)

bp = Blueprint("practice", __name__)
CONTENT_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "content"
DEBUG_AUDIO_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "raw" / "debug"

MAX_DURATION_SECONDS = 15.0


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
# API Endpoints (Stable Contracts)
# -------------------------------------------------------------------------
@bp.get("/api/languages")
def languages():
    return jsonify(SUPPORTED)


@bp.get("/api/content/<language>")
def content(language):
    path = CONTENT_DIR / f"{language}.json"
    if language not in SUPPORTED or not path.exists():
        return jsonify({"error": "unknown language"}), 404
    return jsonify(json.loads(path.read_text(encoding="utf-8")))


@bp.post("/api/assess")
def assess_route():
    audio = request.files.get("audio")
    language = request.form.get("language", "english").lower().strip()
    text = request.form.get("text", "").strip()

    if not text or language not in SUPPORTED:
        return jsonify({"error": "text and a supported language are required"}), 400

    if not audio or not audio.filename:
        return jsonify({"error": "Audio must be a WAV recording, please try again."}), 400

    # Create temporary file with .wav extension
    tmp = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
    tmp_path = tmp.name
    tmp.close()

    try:
        audio.save(tmp_path)

        file_size = os.path.getsize(tmp_path)
        if file_size < 44:
            return jsonify({"error": "Audio must be a WAV recording, please try again."}), 400

        # Validate RIFF....WAVE signature
        with open(tmp_path, "rb") as f:
            header = f.read(12)
        if len(header) < 12 or header[:4] != b"RIFF" or header[8:12] != b"WAVE":
            return jsonify({"error": "Audio must be a WAV recording, please try again."}), 400

        # Load audio data via soundfile/audio_utils
        try:
            raw_audio = load_audio(tmp_path, sr=16_000)
        except Exception as read_err:
            log.warning("Failed to load audio '%s': %s", tmp_path, read_err)
            return jsonify({"error": "Audio must be a WAV recording, please try again."}), 400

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
                peak_dbfs = 20.0 * (0.0 if peak <= 0 else -100.0 if peak < 1e-5 else (raw_audio.__abs__().max()))
                rms = float((raw_audio ** 2).mean() ** 0.5) if len(raw_audio) else 0.0

                log.info(
                    "DEBUG AUDIO SAVED: '%s' | Duration: %.2fs | Peak: %.4f | RMS: %.4f | SR: 16000 Hz",
                    debug_file.name, duration_sec, peak, rms
                )
            except Exception as debug_err:
                log.warning("Could not save debug audio: %s", debug_err)

        # Audio Quality Gate Check before scoring
        quality = check_audio_quality(raw_audio, sr=16_000)
        if not quality["usable"]:
            log.info("Audio rejected by quality gate: %s (%s)", quality["status"], quality["message"])
            return jsonify({
                "error": quality["message"],
                "audio_quality": quality
            }), 400

        # Execute ML assessment
        try:
            result = assess(tmp_path, text, language).to_dict()
            result["audio_quality"] = quality
        except Exception as pipeline_err:
            log.exception("Assessment failed on '%s' (%s): %s", text, language, pipeline_err)
            return jsonify({"error": f"Assessment service error: {pipeline_err}"}), 500

        db.save_attempt(result)
        return jsonify(result), 200

    finally:
        try:
            if os.path.exists(tmp_path):
                os.unlink(tmp_path)
        except Exception as cleanup_err:
            log.warning("Failed to remove temp file '%s': %s", tmp_path, cleanup_err)


@bp.get("/api/progress")
def progress():
    return jsonify(db.list_attempts())
