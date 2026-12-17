"""Flask app factory. OWNER: R4."""
import logging
import os
import threading
from pathlib import Path
from flask import Flask, render_template
from app.config import Config

log = logging.getLogger(__name__)


def _start_background_warmup():
    try:
        from ml.speech.recognizer import warmup_recognizer
        warmup_recognizer()
    except Exception as exc:
        log.warning("Startup model warm-up skipped: %s", exc)


def create_app():
    app = Flask(__name__)
    app.config.from_object(Config)

    @app.context_processor
    def inject_media_flags():
        video_path = Path(app.static_folder or "") / "video" / "hero.mp4"
        return {"has_hero_video": video_path.exists()}

    @app.errorhandler(404)
    def page_not_found(e):
        return render_template("404.html"), 404

    from app.routes.practice import bp as practice_bp
    app.register_blueprint(practice_bp)

    # Warm up wav2vec2 at server startup when real ML is enabled (non-blocking background thread)
    is_mock = os.getenv("USE_MOCK_ML", "1") in ("1", "true", "True")
    is_testing = os.getenv("PYTEST_CURRENT_TEST") or app.config.get("TESTING")
    if not is_mock and not is_testing:
        threading.Thread(target=_start_background_warmup, daemon=True).start()

    return app
