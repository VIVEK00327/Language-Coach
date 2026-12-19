"""API endpoint tests (R4-07)."""
import io
import numpy as np
import pytest
import soundfile as sf
from app import create_app


@pytest.fixture
def client():
    app = create_app()
    app.config["TESTING"] = True
    return app.test_client()


def _make_wav_bytes(duration_sec: float = 0.5, sr: int = 16000) -> bytes:
    """Generate in-memory 16 kHz mono 16-bit PCM WAV bytes."""
    t = np.linspace(0, duration_sec, int(sr * duration_sec), endpoint=False, dtype=np.float32)
    sine = 0.5 * np.sin(2 * np.pi * 440 * t)
    buf = io.BytesIO()
    sf.write(buf, sine, sr, format="WAV", subtype="PCM_16")
    buf.seek(0)
    return buf.read()


def test_page_routes_return_200(client):
    """Verify all front-end pages and modular static assets render/load cleanly."""
    for path in ["/", "/practice", "/progress"]:
        res = client.get(path)
        assert res.status_code == 200
        assert b"Language Coach" in res.data
        assert b"aurora-canvas" in res.data

    home_res = client.get("/")
    assert b"hero-try-orb" in home_res.data
    assert b"Speak with" in home_res.data

    practice_res = client.get("/practice")
    assert b"orb-bars" in practice_res.data
    assert b"wav.js" in practice_res.data
    for pid in [
        b"primary-action-btn",
        b"word-list-panel",
        b"mic-drawer-toggle",
        b"mic-drawer",
        b"result-sheet",
        b"result-empty",
        b"next-word-btn",
        b"nav-mic-dot",
    ]:
        assert pid in practice_res.data

    progress_res = client.get("/progress")
    assert b"progress-split" in progress_res.data
    assert b"stats-grid" in progress_res.data

    for asset in [
        "/static/css/style.css",
        "/static/js/theme.js",
        "/static/js/background.js",
        "/static/js/reveal.js",
        "/static/js/home.js",
        "/static/js/vad.js",
        "/static/js/wav.js",
        "/static/js/waveform.js",
        "/static/js/practice.js",
        "/static/js/progress.js",
    ]:
        res = client.get(asset)
        assert res.status_code == 200


def test_transcribe_fast_endpoint_returns_200(client, monkeypatch):
    monkeypatch.setenv("USE_MOCK_ML", "1")
    wav_bytes = _make_wav_bytes(duration_sec=0.5)
    data = {
        "text": "ship",
        "language": "english",
        "audio": (io.BytesIO(wav_bytes), "recording.wav", "audio/wav"),
    }
    res = client.post("/api/transcribe", data=data, content_type="multipart/form-data")
    assert res.status_code == 200
    j = res.get_json()
    assert j["heard_text"] == "ship"
    assert j["heard_match"] is True
    assert "transcribe_sec" in j


def test_progress_api_returns_list(client):
    res = client.get("/api/progress")
    assert res.status_code == 200
    assert isinstance(res.get_json(), list)


def test_404_page(client):
    """Verify custom 404 page renders with status 404."""
    res = client.get("/non-existent-page-url")
    assert res.status_code == 404
    assert b"404" in res.data
    assert b"Page not found" in res.data


def test_languages_and_content(client):
    assert "english" in client.get("/api/languages").get_json()
    meta_res = client.get("/api/languages/meta")
    assert meta_res.status_code == 200
    meta = {m["key"]: m for m in meta_res.get_json()}
    assert meta["hindi"]["speech_synthesis_locale"] == "hi-IN"
    assert meta["french"]["speech_synthesis_locale"] == "fr-FR"
    assert client.get("/api/content/english").status_code == 200
    assert client.get("/api/content/klingon").status_code == 404


def test_assess_valid_wav_returns_200(client, monkeypatch):
    monkeypatch.setenv("USE_MOCK_ML", "1")
    wav_bytes = _make_wav_bytes(duration_sec=0.5)

    data = {
        "text": "water",
        "language": "english",
        "accent": "indian_english",
        "audio": (io.BytesIO(wav_bytes), "recording.wav", "audio/wav"),
    }

    res = client.post("/api/assess", data=data, content_type="multipart/form-data")
    assert res.status_code == 200
    json_data = res.get_json()
    assert "overall_score" in json_data
    assert "words" in json_data
    assert "feedback" in json_data
    assert "timing" in json_data
    assert "audio_prep_sec" in json_data["timing"]
    assert "audio_quality" in json_data
    assert json_data["audio_quality"]["ok"] is True
    assert json_data["audio_quality"]["usable"] is True
    assert json_data["accent_mode"] == "indian_english"
    assert "heard_text" in json_data
    assert "scoring_method" in json_data


def test_assess_rejects_too_quiet_recording(client):
    # Very faint sine wave
    quiet_wav = _make_wav_bytes(duration_sec=0.5)
    # Scale down raw bytes
    data_np, sr = sf.read(io.BytesIO(quiet_wav), dtype="float32")
    quiet_np = data_np * 0.001
    buf = io.BytesIO()
    sf.write(buf, quiet_np, sr, format="WAV", subtype="PCM_16")
    buf.seek(0)

    data = {
        "text": "water",
        "language": "english",
        "audio": (buf, "quiet.wav", "audio/wav"),
    }
    res = client.post("/api/assess", data=data, content_type="multipart/form-data")
    assert res.status_code == 400
    json_data = res.get_json()
    assert "Too quiet" in json_data["error"]


def test_assess_saves_debug_audio_when_enabled(client, monkeypatch):
    monkeypatch.setenv("SAVE_DEBUG_AUDIO", "1")
    monkeypatch.setenv("USE_MOCK_ML", "1")
    wav_bytes = _make_wav_bytes(duration_sec=0.5)

    data = {
        "text": "ship",
        "language": "english",
        "audio": (io.BytesIO(wav_bytes), "recording.wav", "audio/wav"),
    }
    res = client.post("/api/assess", data=data, content_type="multipart/form-data")
    assert res.status_code == 200
    from pathlib import Path
    debug_dir = Path("data/raw/debug")
    assert debug_dir.exists()
    debug_files = list(debug_dir.glob("*_english_ship.wav"))
    assert len(debug_files) > 0


def test_assess_rejects_non_wav_upload(client):
    # Upload webm/raw text instead of RIFF WAV
    data = {
        "text": "water",
        "language": "english",
        "audio": (io.BytesIO(b"GBLOB_DATA_NOT_A_VALID_RIFF_WAVE"), "recording.webm", "audio/webm"),
    }

    res = client.post("/api/assess", data=data, content_type="multipart/form-data")
    assert res.status_code == 400
    json_data = res.get_json()
    assert "Audio must be a WAV recording, please try again." in json_data["error"]


def test_assess_rejects_empty_file(client):
    data = {
        "text": "water",
        "language": "english",
        "audio": (io.BytesIO(b""), "empty.wav", "audio/wav"),
    }

    res = client.post("/api/assess", data=data, content_type="multipart/form-data")
    assert res.status_code == 400
    json_data = res.get_json()
    assert "Audio must be a WAV recording" in json_data["error"]


def test_assess_rejects_overly_long_clip(client):
    # Generate 16.0s clip (exceeds 15.0s maximum limit)
    long_wav = _make_wav_bytes(duration_sec=16.0)

    data = {
        "text": "water",
        "language": "english",
        "audio": (io.BytesIO(long_wav), "long.wav", "audio/wav"),
    }

    res = client.post("/api/assess", data=data, content_type="multipart/form-data")
    assert res.status_code == 400
    json_data = res.get_json()
    assert "max limit is 15.0s" in json_data["error"]
