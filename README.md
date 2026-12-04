# Language Coach — AI Multilingual Pronunciation Learning System

> **B.Tech Computer Science & Engineering — Final Year Major Project (2026–27)**  
> *Department of Computer Engineering & Applications*

**Language Coach** is a local-first, privacy-preserving web application that listens to a learner's pronunciation and delivers **sound-by-sound International Phonetic Alphabet (IPA) feedback**. Instead of giving a binary pass/fail grade or autocorrecting mistakes via a word-level language model, it decodes spoken acoustics into IPA phonemes on a standard laptop CPU, compares them against eSpeak NG reference sounds with weighted phonetic distance, and pinpoints exact substitutions (for example: *`You said /s/ in 'ship'; expected /ʃ/`*).

---

## Why Language Coach?

- **Phoneme-Level Diagnostics:** Green chips for matched sounds, red chips for expected &rarr; spoken substitutions, and neutral grey chips when the acoustic model is low-confidence (`< 0.50`).
- **Weighted Phonetic Similarity:** Dynamic alignment awards partial credit (`0.5`) for acoustically close pairs (e.g., `/s/` vs `/ʃ/`, `/t/` vs `/d/`, `/p/` vs `/b/`, American flap `/ɾ/`).
- **Audio Path & Quality Gate:**
  - Browser capture uses `echoCancellation`, `noiseSuppression`, `autoGainControl`, mono downmixing, 150 ms click-transient trimming, and client-side **16 kHz mono 16-bit PCM WAV** encoding (`OfflineAudioContext`) — **zero server ffmpeg required**.
  - Server preprocessing runs an **80 Hz Butterworth high-pass filter**, gentle silence trimming (`top_db=40`, **150 ms padding** so soft `/s/`, `/ʃ/`, `/f/`, `/θ/` onsets aren't clipped), and **-3 dBFS peak normalisation**.
  - Pre-scoring **Quality Gate** rejects silent, too-short (`< 0.3s`), clipped, or noisy clips with clear corrective guidance before running ML inference.
- **4 Languages & Tiered Curricula:** Beginner, intermediate, and advanced items across **English, Hindi, Sanskrit, and French** (22+ items each).
- **100% Local & Offline-Capable:** Runs on consumer laptop CPUs with cached `facebook/wav2vec2-lv-60-espeak-cv-ft` weights and a local SQLite database (`instance/coach.db`).
- **Modern Glassmorphic UI:** Zero-CDN HTML/CSS/Vanilla JS interface with instant light/dark theme switcher, live acoustic waveform, circular score ring, and HTML5 canvas progress chart.

---

## Application Previews

| Light Mode Practice Studio | Dark Mode Progress Dashboard |
|---|---|
| ![Home Light](docs/assets/home-light.png)<br>*(TODO: Add screenshot `docs/assets/home-light.png`)* | ![Progress Dashboard](docs/assets/progress-dashboard.png)<br>*(TODO: Add screenshot `docs/assets/progress-dashboard.png`)* |

---

## Zero-to-Hero Installation (For Teammates & Evaluators)

### Step 0: Install External Prerequisites

1. **Python 3.10+** (verified on Python 3.10 – 3.14) — download from [python.org](https://www.python.org/downloads/) (on Windows, check **"Add python.exe to PATH"**).
2. **Git** — download from [git-scm.com](https://git-scm.com/).
3. **eSpeak NG (Phoneme Reference Engine):**
   - **Windows:** Download and install the `.msi` from [eSpeak NG Releases](https://github.com/espeak-ng/espeak-ng/releases) (defaults to `C:\Program Files\eSpeak NG`). Ensure it is on your `PATH` (or set `$env:PHONEMIZER_ESPEAK_LIBRARY="C:\Program Files\eSpeak NG\libespeak-ng.dll"`).
   - **macOS:** `brew install espeak-ng`
   - **Ubuntu / Debian Linux:** `sudo apt-get update && sudo apt-get install -y espeak-ng libespeak-ng-dev`

---

### Option A: One-Script Automated Setup (Recommended)

After cloning the repository, run the automated installer script for your OS. It creates `.venv`, installs CPU-only PyTorch + all pinned packages from `requirements.txt`, creates `.env` from `.env.example`, checks eSpeak NG, runs `scripts/check_setup.py`, and executes all 50 unit tests.

**Windows PowerShell:**
```powershell
git clone <repository-url>
cd "Major Project"
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
```

**macOS / Linux:**
```bash
git clone <repository-url>
cd "Major Project"
bash scripts/setup.sh
```

---

### Option B: Manual Step-by-Step Setup

#### Windows PowerShell (one command per line — never use `&&`):
```powershell
# 1. Create and activate virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. Upgrade pip and install CPU-only PyTorch (saves >2 GB vs CUDA wheels)
python -m pip install --upgrade pip
pip install torch==2.15.0 --index-url https://download.pytorch.org/whl/cpu

# 3. Install all remaining pinned project dependencies
pip install -r requirements.txt

# 4. Create local environment config from template (never commit .env)
Copy-Item .env.example .env

# 5. Run environment diagnostic doctor
python scripts\check_setup.py

# 6. Run full automated test suite (50 tests)
python -m pytest tests

# 7. Launch the Flask web app
python run.py
```

#### macOS / Linux:
```bash
# 1. Create and activate virtual environment
python3 -m venv .venv
source .venv/bin/activate

# 2. Upgrade pip and install dependencies (Linux CPU PyTorch line optional on macOS)
python3 -m pip install --upgrade pip
pip install -r requirements.txt

# 3. Create local environment config from template
cp .env.example .env

# 4. Validate setup and run tests
python3 scripts/check_setup.py
python3 -m pytest tests

# 5. Launch the Flask web app
python3 run.py
```

Open **`http://127.0.0.1:5000`** in Chrome, Edge, or Firefox (`127.0.0.1` grants microphone access without HTTPS).

---

## Choosing Mock Mode vs. Real AI Mode

Controlled cleanly via `.env` (never committed to Git):

| Setting in `.env` | Mode | Best For | Behaviour |
|---|---|---|---|
| `USE_MOCK_ML=1` *(default)* | **Mock Mode** | Instant UI dev, CI tests, offline demos without weights | Returns deterministic dummy phonemes immediately with zero model download. |
| `USE_MOCK_ML=0` | **Real AI Mode** | Real pronunciation scoring & live demos | Loads `facebook/wav2vec2-lv-60-espeak-cv-ft` (~1.18 GB download on first inference, cached thereafter in `~/.cache/huggingface/hub/` and kept in CPU RAM as a singleton). |
| `SAVE_DEBUG_AUDIO=1` | **Audio Telemetry** | Mic troubleshooting | Saves each uploaded 16 kHz WAV clip to `data/raw/debug/` (git-ignored) and logs duration, peak, RMS, and sample rate. |

> **Important:** After editing `.env`, press `Ctrl+C` in your terminal and restart `python run.py`. Live servers do not reload `.env` changes automatically.

---

## Verify Everything Works (0-to-Hero Checklist)

1. **Doctor Script Passes:** `python scripts\check_setup.py` prints `[PASS]` for Python, core packages, PyTorch/Transformers, eSpeak NG, `.env`, and `sounddevice`.
2. **Test Suite Passes:** `python -m pytest tests -v` shows **50 passed**.
3. **Pipeline Smoke Test (CLI):**
   ```powershell
   python evaluation\smoke_test.py
   ```
   *(Optionally record your own clip first with `python scripts\record_clip.py 3 ship_correct.wav`.)*
4. **Browser Walkthrough (`http://127.0.0.1:5000`):**
   - **Home (`/`):** Toggle the sun/moon light/dark switcher; pick a language card.
   - **Practice Studio (`/practice`):** Select **English &rarr; "ship"**, click **Listen**, click **Record**, speak *"ship"*, click **Stop & Check**. Verify the audio quality badge says *"Sounded clear"*, the animated circular score ring appears, and green/red/grey IPA chips render below.
   - **Progress Dashboard (`/progress`):** Confirm your recorded attempt is saved in `instance/coach.db` and plotted on the trend chart.

---

## Repository Map

```text
Major Project/
├── app/                     # R4: Flask web app, SQLite persistence, frontend UI
│   ├── routes/practice.py   # Page routes & REST API (/api/languages, /api/content, /api/assess, /api/progress)
│   ├── static/css/style.css # Design system tokens, light/dark themes, glass components
│   ├── static/js/           # Modular vanilla JS: wav.js, waveform.js, practice.js, progress.js, theme.js
│   └── templates/           # Jinja2 templates: base.html, home.html, practice.html, progress.html, 404.html
├── ml/                      # R1/R2/R3: Decoupled ML & Phonetics Engine (zero Flask imports)
│   ├── contracts.py         # PhonemeResult, WordResult, AssessmentResult dataclasses
│   ├── pipeline.py          # R1: Orchestrates quality check, reference, recognizer, scorer + stage timings
│   ├── reference/           # R3: eSpeak NG G2P + PHONEME_MAP symbol normalizer
│   ├── speech/              # R2: audio_utils (HPF, trim, -3 dBFS, quality gate) & wav2vec 2.0 recognizer
│   └── scoring/             # R3: Weighted phonetic edit-distance aligner & feedback generator
├── data/content/            # R5: Curated tiered word/sentence JSON files (en, hi, sa, fr)
├── scripts/                 # Automated setup (setup.ps1, setup.sh), check_setup.py, record_clip.py
├── evaluation/              # Pipeline smoke_test.py & future human correlation scripts
├── tests/                   # 50 automated pytest tests across API, audio, contracts, G2P, recognizer, scorer
├── docs/                    # Full documentation portal, PRD, TASKS, MEMORY, architecture, team & demo guides
├── .env.example             # Environment variable template (safe to commit)
├── requirements.txt         # Exact pinned Python dependencies
└── run.py                   # Application entry point (localhost:5000)
```

---

## API Endpoints

| Endpoint | Method | Purpose |
|---|---|---|
| `/` | `GET` | Landing page with language cards and theme switcher |
| `/practice` | `GET` | Interactive pronunciation recording & sound-chip studio |
| `/progress` | `GET` | Learner history dashboard & score trend chart |
| `/api/languages` | `GET` | Supported language list |
| `/api/content/<language>` | `GET` | Tiered curriculum items for a language |
| `/api/assess` | `POST` | Assess 16 kHz WAV upload against target text; returns score, words, phonemes, feedback, `audio_quality`, and `timing` |
| `/api/progress` | `GET` | Historical attempts from SQLite |

---

## Documentation Portal & Teammate Onboarding

Start at [`docs/README.md`](docs/README.md) for the complete index:

- **Teammate Guides:**
  - [Full Setup & Installation Guide](docs/setup/SETUP.md) — detailed walkthrough, environment variable table, and verification steps.
  - [Troubleshooting Matrix](docs/setup/TROUBLESHOOTING.md) — fixes for 16+ common Windows/macOS/Linux, eSpeak NG, PyTorch, mic, and audio quality errors.
  - [Team & Contribution Guide](docs/team/TEAM_GUIDE.md) — roles R1–R5, daily workflow, and Git conventions.
  - [Task Tracker (`docs/TASKS.md`)](docs/TASKS.md) & [Project Memory (`docs/MEMORY.md`)](docs/MEMORY.md).
- **Mentor & Evaluation Materials:**
  - [Executive Project Overview](docs/project/OVERVIEW.md)
  - [System Architecture & Mermaid Diagrams](docs/project/ARCHITECTURE.md)
  - [Milestone Progress Report](docs/project/PROGRESS_REPORT.md)
  - [3-Minute Live Demo Script](docs/project/DEMO_GUIDE.md)

---

## Team Ownership (R1–R5)

| Role | Subsystem | Owned Paths |
|---|---|---|
| **R1** | Lead & Integration | `ml/contracts.py`, `ml/pipeline.py`, `run.py`, `requirements.txt`, `scripts/check_setup.py` |
| **R2** | Speech Modeling & Audio | `ml/speech/`, `scripts/record_clip.py`, `tests/test_audio_utils.py`, `tests/test_recognizer.py` |
| **R3** | Reference Phonetics & Scoring | `ml/reference/`, `ml/scoring/`, `tests/test_reference.py`, `tests/test_scorer.py`, `tests/test_phoneme_map.py` |
| **R4** | Web Application & UI/UX | `app/`, `tests/test_api.py` |
| **R5** | Data Curation & Reporting | `data/content/`, `evaluation/`, `docs/report/`, `tests/test_content.py` |

---

## Daily Git Routine (PowerShell — One Command Per Line)

```powershell
python -m pytest tests
git status
git add -A
git status
git commit -m "R<role>: concise summary of change"
git push
```

> **Strict Rules:** Never commit `.env`, `.wav`/`.webm` recordings, model weights, or `instance/coach.db`. All are excluded by `.gitignore`.

---

## Credits & Core Stack

- **Acoustic Model:** [`facebook/wav2vec2-lv-60-espeak-cv-ft`](https://huggingface.co/facebook/wav2vec2-lv-60-espeak-cv-ft) (Hugging Face `transformers` + PyTorch CPU)
- **G2P Reference:** [eSpeak NG](https://github.com/espeak-ng/espeak-ng) + `phonemizer`
- **Audio & Web Stack:** Flask 3.1, SQLite 3, SciPy, Librosa, SoundFile, Web Audio API
