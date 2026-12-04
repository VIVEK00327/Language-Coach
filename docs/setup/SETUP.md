# Language Coach — Setup & Installation Guide (0 to Hero)

This guide walks any teammate or evaluator through setting up, verifying, and running **Language Coach** from a fresh machine to live real-AI pronunciation scoring.

---

## 1. System Prerequisites

| Requirement | Minimum Specification | Recommended |
|---|---|---|
| **Operating System** | Windows 10/11, macOS 12+, or Ubuntu/Debian 20.04+ | Windows 11 or Ubuntu 22.04 LTS |
| **Python** | Python 3.10+ (verified up to Python 3.14) | Python 3.11 – 3.14 |
| **RAM** | 4 GB (mock mode) | 8 GB+ (for CPU wav2vec 2.0 inference) |
| **Disk Space** | 2 GB free (mock mode) | 5 GB free (CPU PyTorch + ~1.18 GB wav2vec 2.0 cache) |
| **Audio Hardware** | Working microphone & speakers / headphones | Built-in or USB mic |
| **Internet** | Needed once for `pip install` & model download | Works 100% offline once cached |

### 1.1 Verify Python and Git

**Windows PowerShell:**
```powershell
python --version
git --version
```

**macOS / Linux:**
```bash
python3 --version
git --version
```
*(Python must report `3.10.0` or higher. On Windows, ensure "Add python.exe to PATH" was checked during Python installation.)*

### 1.2 Install eSpeak NG (Phoneme Reference G2P Engine)
Language Coach converts expected words and sentences into IPA phonemes using eSpeak NG via `phonemizer`:

- **Windows:**
  1. Download the `.msi` installer from [eSpeak NG GitHub Releases](https://github.com/espeak-ng/espeak-ng/releases).
  2. Run the installer (default path: `C:\Program Files\eSpeak NG`).
  3. Add `C:\Program Files\eSpeak NG` to your Windows `PATH` (or set the library variable in PowerShell if needed):
     ```powershell
     $env:PHONEMIZER_ESPEAK_LIBRARY="C:\Program Files\eSpeak NG\libespeak-ng.dll"
     ```
- **macOS (Homebrew):**
  ```bash
  brew install espeak-ng
  ```
- **Ubuntu / Debian Linux:**
  ```bash
  sudo apt-get update
  sudo apt-get install -y espeak-ng libespeak-ng-dev
  ```

---

## 2. Clone the Repository

```powershell
git clone <repository-url>
cd "Major Project"
```

---

## 3. Automated One-Script Setup (Recommended for Teammates)

You can let our cross-platform setup script build `.venv`, install CPU-only PyTorch + `requirements.txt`, create `.env` from `.env.example`, verify eSpeak NG, and run all 50 tests automatically:

**Windows PowerShell:**
```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
```

**macOS / Linux:**
```bash
bash scripts/setup.sh
```

If you prefer executing each command manually (or need to troubleshoot step by step), follow **Section 4** below.

---

## 4. Manual Step-by-Step Installation

### 4.1 Create & Activate Virtual Environment

**Windows PowerShell (one command per line — never use `&&`):**
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```
*(If PowerShell blocks script execution, run `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` and activate again.)*

**macOS / Linux:**
```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 4.2 Install CPU PyTorch & Pinned Dependencies

Installing CPU-only PyTorch first avoids downloading multi-gigabyte CUDA GPU packages:

**Windows PowerShell:**
```powershell
python -m pip install --upgrade pip
pip install torch==2.15.0 --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements.txt
```

**Linux:**
```bash
python3 -m pip install --upgrade pip
pip install torch==2.15.0 --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements.txt
```

**macOS:**
```bash
python3 -m pip install --upgrade pip
pip install -r requirements.txt
```

### 4.3 Create `.env` Configuration

Never commit `.env` to Git. Copy the template `.env.example`:

**Windows PowerShell:**
```powershell
Copy-Item .env.example .env
```

**macOS / Linux:**
```bash
cp .env.example .env
```

### Environment Variables Reference

| Variable Name | Purpose & Allowed Values | Default in `.env.example` |
|---|---|---|
| `SECRET_KEY` | Flask session key. Optional locally; generate with `python -c "import secrets; print(secrets.token_hex(24))"`. | *(empty — random fallback)* |
| `FLASK_DEBUG` | Flask reloader & debug logs (`1` = enabled, `0` = off). | `1` |
| `DATABASE_PATH` | SQLite database file path. | `instance/coach.db` |
| `UPLOAD_MAX_MB` | Maximum uploaded WAV clip size in MB. | `10` |
| `USE_MOCK_ML` | **Core toggle:** `1` = instant deterministic mock recognizer (no weights needed); `0` = real wav2vec 2.0 CPU inference + eSpeak NG. | `1` |
| `SAVE_DEBUG_AUDIO` | `1` = saves each submitted 16 kHz WAV clip to `data/raw/debug/` and logs peak/RMS/duration telemetry. | `0` |
| `PHONEME_MODEL_NAME` | Hugging Face acoustic phoneme model ID. | `facebook/wav2vec2-lv-60-espeak-cv-ft` |
| `WHISPER_MODEL_SIZE` | Optional Whisper fallback size (`tiny`, `base`, `small`). | `base` |
| `HF_TOKEN` | Optional Hugging Face token (not needed for public models). | *(empty)* |
| `LLM_API_KEY` | Optional Phase-2 coaching LLM key. | *(empty)* |

---

## 5. Run Environment Diagnostic Doctor

Verify that Python, all required libraries (`Flask`, `python-dotenv`, `numpy`, `scipy`, `librosa`, `soundfile`, `phonemizer`, `pytest`, `torch`, `transformers`, `sounddevice`), eSpeak NG, and `.env` are configured cleanly:

**Windows PowerShell:**
```powershell
python scripts\check_setup.py
```

**macOS / Linux:**
```bash
python3 scripts/check_setup.py
```

Expected result:
```text
 Diagnostic Result: HEALTHY. Ready to run Language Coach.
 Command to start: python run.py
```

---

## 6. Run the Automated Test Suite

Verify all unit and API integration tests pass locally:

**Windows PowerShell:**
```powershell
python -m pytest tests -v
```

**macOS / Linux:**
```bash
python3 -m pytest tests -v
```
*Expected: **50 passed**.*

---

## 7. Running the Web Application

### Mode A: Mock Mode (Fast First Run)
Keep `USE_MOCK_ML=1` in `.env`, then run:

**Windows PowerShell:**
```powershell
python run.py
```
Open **`http://127.0.0.1:5000`** in your browser.
*(Always use `http://127.0.0.1:5000` or `http://localhost:5000`; modern browsers treat localhost as a secure origin and allow microphone access without HTTPS.)*

### Mode B: Real Acoustic AI Mode (Live Evaluation)
1. Edit `.env` and set:
   ```ini
   USE_MOCK_ML=0
   PHONEME_MODEL_NAME=facebook/wav2vec2-lv-60-espeak-cv-ft
   ```
2. Restart the server (`Ctrl+C`, then `python run.py`).
3. **First Request Weight Download:** On your very first recording submission with `USE_MOCK_ML=0`, Hugging Face `transformers` downloads `facebook/wav2vec2-lv-60-espeak-cv-ft` (~1.18 GB) into `~/.cache/huggingface/hub/` and caches it as a singleton in CPU RAM. Subsequent assessments complete in ~0.5–1.5 seconds.

### Optional: Recording Debug Clips & CLI Smoke Test
- Enable `SAVE_DEBUG_AUDIO=1` in `.env` to save uploaded 16 kHz mono WAVs to `data/raw/debug/` for playback inspection.
- Record a standalone WAV clip via microphone (`scripts/record_clip.py`):
  ```powershell
  python scripts\record_clip.py 3 ship_correct.wav
  ```
- Run the end-to-end CLI pipeline smoke test (`evaluation/smoke_test.py`):
  ```powershell
  python evaluation\smoke_test.py
  ```

---

## 8. "How to Know It Is Working" Browser Checklist

Open **`http://127.0.0.1:5000`**:

1. **Home Page (`/`):**
   - [ ] Ambient glowing gradient background renders and dark/light toggle works instantly.
   - [ ] Clicking **Practice English** opens `/practice?lang=english`.
2. **Practice Studio (`/practice`):**
   - [ ] Clicking **Listen** plays the word via browser speech synthesis.
   - [ ] Clicking **Record** captures mic audio with live waveform and countdown timer.
   - [ ] Clicking **Stop & Check** renders the Audio Quality Pill (e.g., *"Sounded clear"*), circular score ring (0–100%), word breakdown cards, green/red/grey (`chip-unsure`) IPA sound chips, and stage latency telemetry.
3. **Progress Dashboard (`/progress`):**
   - [ ] Displays total attempts, average score, top language, HTML5 canvas trend chart, and SQLite attempt history table.

---

## 9. Setup Completion Checklist

- [ ] Python 3.10+ installed and on PATH
- [ ] eSpeak NG installed and detected
- [ ] `.venv` created and activated
- [ ] CPU PyTorch + `requirements.txt` installed cleanly
- [ ] `.env` created from `.env.example`
- [ ] `python scripts\check_setup.py` exits `0` (`HEALTHY`)
- [ ] `python -m pytest tests` reports **50 passed**
- [ ] `http://127.0.0.1:5000` works end-to-end in browser
