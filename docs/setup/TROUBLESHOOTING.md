# Language Coach — Troubleshooting Guide

This matrix catalogs common setup, runtime, audio quality, and environment issues with their root causes and verified fixes.

---

## Troubleshooting Matrix

| Symptom | Root Cause | Verified Fix |
|---|---|---|
| **Assessment result looks fake (spoken sounds always `w, o, t, e, r`, latency 0s).** | `USE_MOCK_ML=1` is active in `.env`. | Open `.env`, set `USE_MOCK_ML=0`, ensure `PHONEME_MODEL_NAME=facebook/wav2vec2-lv-60-espeak-cv-ft`, press `Ctrl+C`, and restart `python run.py`. |
| **`RuntimeError: PHONEME_MODEL_NAME environment variable is empty` or model load error** | `USE_MOCK_ML=0` is enabled, but `PHONEME_MODEL_NAME` is empty or offline cache is not downloaded yet. | Set `PHONEME_MODEL_NAME=facebook/wav2vec2-lv-60-espeak-cv-ft` in `.env`, ensure internet access on the very first run (~1.18 GB download), and restart `python run.py`. |
| **Changes made in `.env` have no effect.** | `.env` is read once at server startup in `app/config.py`. | Stop the server (`Ctrl+C`) and restart with `python run.py`. |
| **UI shows `"Too quiet, move closer to your microphone."`** | Server Audio Quality Gate detected `peak < 0.025` or `RMS < -42 dBFS`. | Speak closer to your microphone (`15–20 cm`), increase OS mic input gain, and re-record. Set `SAVE_DEBUG_AUDIO=1` in `.env` to listen to the exact saved WAV in `data/raw/debug/`. |
| **UI shows `"Microphone clipping detected..."`** | Over 3% of audio samples hit full-scale saturation (`>= 0.985`). | Lower microphone boost/gain in OS Sound Settings or sit slightly further back from the mic. |
| **UI shows `"Background noise detected..."`** | Low estimated SNR (`< 4 dB` with elevated noise floor). | Move away from loud fans/ACs, close open windows, or wear a headset microphone. |
| **UI shows `"Recording too short (under 0.3s)"`** | Click-to-stop happened too fast, or the initial 150 ms click-skip trimmed nearly the whole clip. | Wait half a second after clicking **Record**, speak clearly, then click **Stop & Check**. |
| **`ModuleNotFoundError: No module named 'scipy'` (or `'torch'`, `'transformers'`)** | Dependencies were partially installed before `requirements.txt` was updated. | Activate `.venv` and run:<br>`pip install torch==2.15.0 --index-url https://download.pytorch.org/whl/cpu`<br>`pip install -r requirements.txt` |
| **`phonemizer.backend.EspeakBackendError: espeak not installed`** | eSpeak NG binary/DLL is missing from `PATH`. | **Windows:** Install `.msi` from eSpeak NG Releases; if needed set `$env:PHONEMIZER_ESPEAK_LIBRARY="C:\Program Files\eSpeak NG\libespeak-ng.dll"`.<br>**Linux:** `sudo apt-get install -y espeak-ng libespeak-ng-dev`.<br>**macOS:** `brew install espeak-ng`. |
| **PowerShell error: `The token '&&' is not a valid statement separator`** | Windows PowerShell 5.1 does not support bash `&&`. | Run commands on separate lines (one command per line). |
| **Microphone blocked: `"Microphone Access Denied"` in browser** | Browser permission denied, or app accessed over non-localhost IP. | Open `http://127.0.0.1:5000` (trusted origin), click the lock/site icon next to the URL bar, allow Microphone, and reload. |
| **First real assessment request takes 60–90 seconds.** | One-time Hugging Face weight download (~1.18 GB) + CPU model warm-up. | Wait once; the UI shows a progress notice and caches weights in `~/.cache/huggingface/hub/` and CPU RAM. Later requests take ~0.5–1.5s. |
| **`OSError: Address already in use` / `[WinError 10048]` on port 5000** | Another process (old Flask server or macOS AirPlay) is using port 5000. | **Windows:** Kill owner on port 5000:<br>`Get-Process -Id (Get-NetTCPConnection -LocalPort 5000).OwningProcess \| Stop-Process`<br>**macOS/Linux:** `lsof -ti:5000 \| xargs kill -9`<br>Or start Flask on port 5001: `flask --app run run --port 5001`. |
| **PyTorch install hangs or downloads >2 GB CUDA wheels** | Standard `pip install torch` pulls NVIDIA CUDA libraries unnecessary on CPU laptops. | Install CPU-only wheel first:<br>`pip install torch==2.15.0 --index-url https://download.pytorch.org/whl/cpu` |
| **`OSError: [Errno 28] No space left on device` during model download** | System drive holding `~/.cache/huggingface/` is full. | Point Hugging Face cache to a drive with 5+ GB free:<br>`$env:HF_HOME="D:\hf_cache"` |
| **`git status` shows `.env` or `.wav` files** | `.env` or audio file was staged/tracked prematurely. | Untrack without deleting locally:<br>`git rm --cached .env`<br>Confirm `.gitignore` includes `.env` and `*.wav`. |

---

## Quick Diagnostic Commands

Run the doctor script:
```powershell
python scripts\check_setup.py
```

Run the full test suite:
```powershell
python -m pytest tests -v
```

Run targeted module tests:
- Audio preprocessing & quality gate: `python -m pytest tests/test_audio_utils.py -v`
- Recognizer & CTC confidence: `python -m pytest tests/test_recognizer.py -v`
- Reference phonemizer: `python -m pytest tests/test_reference.py -v`
- Phoneme scoring & feedback: `python -m pytest tests/test_scorer.py -v`
- Flask API routes: `python -m pytest tests/test_api.py -v`
