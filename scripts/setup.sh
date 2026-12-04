#!/usr/bin/env bash
# Zero-to-Hero macOS / Linux setup script for Language Coach.
# Usage: bash scripts/setup.sh

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

echo "================================================================="
echo " Language Coach - Automated macOS/Linux Setup (0 to Hero)"
echo "================================================================="
echo "[1/7] Working directory: $REPO_ROOT"

# Select Python 3.10+
PYTHON_BIN="${PYTHON_BIN:-python3}"
if ! command -v "$PYTHON_BIN" >/dev/null 2>&1; then
  echo "[FAIL] python3 not found. Please install Python 3.10 or higher."
  exit 1
fi

PY_OK="$("$PYTHON_BIN" -c 'import sys; print("1" if sys.version_info >= (3, 10) else "0")')"
PY_VER="$("$PYTHON_BIN" --version)"
if [ "$PY_OK" != "1" ]; then
  echo "[FAIL] $PY_VER detected, but Python 3.10+ is required."
  exit 1
fi
echo "[PASS] $PY_VER"

echo ""
echo "[2/7] Setting up virtual environment (.venv)..."
if [ ! -x ".venv/bin/python" ]; then
  "$PYTHON_BIN" -m venv .venv
  echo "[PASS] Created .venv"
else
  echo "[PASS] .venv already exists"
fi

VENV_PY="$REPO_ROOT/.venv/bin/python"
VENV_PIP="$REPO_ROOT/.venv/bin/pip"

echo ""
echo "[3/7] Upgrading pip and installing dependencies..."
"$VENV_PY" -m pip install --upgrade pip

OS_NAME="$(uname -s)"
if [ "$OS_NAME" = "Linux" ]; then
  echo "       Installing CPU-only PyTorch wheel for Linux..."
  "$VENV_PIP" install torch==2.15.0 --index-url https://download.pytorch.org/whl/cpu
fi

echo "       Installing pinned packages from requirements.txt..."
"$VENV_PIP" install -r requirements.txt

echo ""
echo "[4/7] Checking eSpeak NG (phoneme G2P engine)..."
if command -v espeak-ng >/dev/null 2>&1 || command -v espeak >/dev/null 2>&1; then
  echo "[PASS] eSpeak NG found"
else
  echo "[WARN] eSpeak NG not found on PATH."
  if [ "$OS_NAME" = "Darwin" ]; then
    echo "       Install on macOS: brew install espeak-ng"
  else
    echo "       Install on Debian/Ubuntu: sudo apt-get update && sudo apt-get install -y espeak-ng libespeak-ng-dev"
  fi
fi

echo ""
echo "[5/7] Checking .env configuration..."
if [ ! -f ".env" ]; then
  cp .env.example .env
  echo "[PASS] Created .env from .env.example (default: USE_MOCK_ML=1)"
else
  echo "[PASS] Existing .env preserved"
fi

mkdir -p instance data/raw

echo ""
echo "[6/7] Running environment doctor..."
"$VENV_PY" scripts/check_setup.py

echo ""
echo "[7/7] Running full automated test suite..."
"$VENV_PY" -m pytest tests

echo ""
echo "================================================================="
echo " Setup Complete! Next Steps:"
echo "   1. Activate venv:     source .venv/bin/activate"
echo "   2. Start app (mock):  python run.py"
echo "   3. Open browser:      http://127.0.0.1:5000"
echo "   4. Enable Real AI:    Set USE_MOCK_ML=0 in .env and restart run.py"
echo "================================================================="
