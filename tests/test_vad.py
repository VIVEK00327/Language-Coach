"""Unit tests for client-side VAD pure state machine and mic test classifier (app/static/js/vad.js)."""
import json
import shutil
import subprocess
from pathlib import Path
import pytest

VAD_JS = Path(__file__).resolve().parent.parent / "app" / "static" / "js" / "vad.js"
NODE_BIN = shutil.which("node")


def _run_vad_script(js_body: str) -> dict:
    if not NODE_BIN:
        pytest.skip("Node.js not installed; skipping JS VAD execution check.")
    script = f"const vad = require({json.dumps(str(VAD_JS))});\n{js_body}\n"
    res = subprocess.run([NODE_BIN, "-e", script], capture_output=True, text=True, check=True)
    return json.loads(res.stdout.strip())


def test_vad_config_constants_and_never_autostops_before_speech():
    out = _run_vad_script(
        """
        const cfg = vad.VAD_CONFIG;
        const eng = vad.createVadEngine({ isSentence: false, autoStopEnabled: true });
        // 5 seconds of pure room noise (0.005 RMS)
        let snap = null;
        for (let t = 0; t < 5000; t += 20) {
          snap = eng.update(0.005, 20);
        }
        console.log(JSON.stringify({ cfg, snap }));
        """
    )
    cfg = out["cfg"]
    assert cfg["PRE_ROLL_MS"] == 300
    assert cfg["WORD_SILENCE_TIMEOUT_MS"] == 1000
    assert cfg["SENTENCE_SILENCE_TIMEOUT_MS"] == 1600
    assert cfg["HARD_LIMIT_MS"] == 15000
    assert cfg["MIN_SPEECH_DURATION_MS"] == 300

    snap = out["snap"]
    assert snap["speechDetected"] is False
    assert snap["shouldAutoStop"] is False


def test_vad_single_word_vs_sentence_silence_timeouts_and_hysteresis():
    out = _run_vad_script(
        """
        function simulate(isSentence, postSilenceMs) {
          const eng = vad.createVadEngine({ isSentence, autoStopEnabled: true, initialNoiseFloorRms: 0.006 });
          // 500 ms speech burst at 0.08 RMS (well above start threshold)
          for (let t = 0; t < 500; t += 20) eng.update(0.08, 20);
          // Optional silence gap at 0.006 RMS
          let snap = eng.snapshot();
          for (let t = 0; t < postSilenceMs; t += 20) {
            snap = eng.update(0.006, 20);
            if (snap.shouldAutoStop) break;
          }
          return snap;
        }
        const wordAt900 = simulate(false, 900);
        const wordAt1050 = simulate(false, 1050);
        const sentAt1100 = simulate(true, 1100);
        const sentAt1650 = simulate(true, 1650);
        console.log(JSON.stringify({ wordAt900, wordAt1050, sentAt1100, sentAt1650 }));
        """
    )
    assert out["wordAt900"]["speechDetected"] is True
    assert out["wordAt900"]["shouldAutoStop"] is False
    assert out["wordAt1050"]["shouldAutoStop"] is True
    assert out["wordAt1050"]["stopReason"] == "silence_after_speech"

    # Sentence allows short 1.1s pause without cutting off; stops at 1.6s
    assert out["sentAt1100"]["shouldAutoStop"] is False
    assert out["sentAt1650"]["shouldAutoStop"] is True


def test_vad_enforces_15s_hard_limit_and_classify_mic_test():
    out = _run_vad_script(
        """
        const eng = vad.createVadEngine({ isSentence: true, autoStopEnabled: false });
        let snap = null;
        for (let t = 0; t < 15100; t += 50) {
          snap = eng.update(0.09, 50);
          if (snap.shouldAutoStop) break;
        }
        const quietVerdict = vad.classifyMicTest(-55, -38, -48);
        const clipVerdict = vad.classifyMicTest(-55, -0.1, -12);
        const noisyVerdict = vad.classifyMicTest(-30, -22, -26);
        const goodVerdict = vad.classifyMicTest(-56, -12, -22);
        console.log(JSON.stringify({ snap, quietVerdict, clipVerdict, noisyVerdict, goodVerdict }));
        """
    )
    assert out["snap"]["shouldAutoStop"] is True
    assert out["snap"]["stopReason"] == "hard_limit"
    assert out["quietVerdict"]["status"] == "too_quiet"
    assert "Windows" in out["quietVerdict"]["message"]
    assert out["clipVerdict"]["status"] == "clipping"
    assert out["noisyVerdict"]["status"] == "too_noisy"
    assert out["goodVerdict"]["status"] == "good"
