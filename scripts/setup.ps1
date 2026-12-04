<#
.SYNOPSIS
    Zero-to-Hero Windows setup script for Language Coach.
.DESCRIPTION
    Creates .venv, installs CPU-only PyTorch and all pinned dependencies from
    requirements.txt, initializes .env from .env.example if missing, checks eSpeak NG,
    and runs scripts\check_setup.py + pytest.
.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
#>

$ErrorActionPreference = "Stop"

Write-Host "=================================================================" -ForegroundColor Cyan
Write-Host " Language Coach - Automated Windows Setup (0 to Hero)" -ForegroundColor Cyan
Write-Host "=================================================================" -ForegroundColor Cyan

# Ensure we run from repository root
$RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
Set-Location $RepoRoot
Write-Host "[1/7] Working directory: $RepoRoot"

# Check Python 3.10+
$pythonCmd = Get-Command python -ErrorAction SilentlyContinue
if (-not $pythonCmd) {
    Write-Host "[FAIL] 'python' not found in PATH. Install Python 3.10+ from https://www.python.org/downloads/ and check 'Add python.exe to PATH'." -ForegroundColor Red
    exit 1
}

$pyOk = & python -c "import sys; print('1' if sys.version_info >= (3, 10) else '0')"
$pyVer = & python --version
if ($pyOk.Trim() -ne "1") {
    Write-Host "[FAIL] $pyVer detected, but Python 3.10+ is required." -ForegroundColor Red
    exit 1
}
Write-Host "[PASS] $pyVer" -ForegroundColor Green

# Create virtual environment
Write-Host "`n[2/7] Setting up virtual environment (.venv)..."
if (-not (Test-Path ".venv\Scripts\python.exe")) {
    python -m venv .venv
    Write-Host "[PASS] Created .venv" -ForegroundColor Green
} else {
    Write-Host "[PASS] .venv already exists" -ForegroundColor Green
}

$VenvPython = Join-Path $RepoRoot ".venv\Scripts\python.exe"
$VenvPip = Join-Path $RepoRoot ".venv\Scripts\pip.exe"

# Upgrade pip & install CPU PyTorch + requirements
Write-Host "`n[3/7] Upgrading pip and installing dependencies..."
& $VenvPython -m pip install --upgrade pip

Write-Host "       Installing CPU-only PyTorch (avoids multi-GB CUDA drivers)..."
& $VenvPip install torch==2.15.0 --index-url https://download.pytorch.org/whl/cpu

Write-Host "       Installing remaining pinned packages from requirements.txt..."
& $VenvPip install -r requirements.txt

# Check eSpeak NG
Write-Host "`n[4/7] Checking eSpeak NG (phoneme G2P engine)..."
$espeakExe = Get-Command espeak-ng -ErrorAction SilentlyContinue
$defaultDll = "C:\Program Files\eSpeak NG\libespeak-ng.dll"
if ($espeakExe) {
    Write-Host "[PASS] Found eSpeak NG binary: $($espeakExe.Source)" -ForegroundColor Green
} elseif (Test-Path $defaultDll) {
    Write-Host "[PASS] Found eSpeak NG library at $defaultDll" -ForegroundColor Green
    $env:PHONEMIZER_ESPEAK_LIBRARY = $defaultDll
} else {
    Write-Host "[WARN] eSpeak NG was not detected." -ForegroundColor Yellow
    Write-Host "       Download and install the Windows .msi from: https://github.com/espeak-ng/espeak-ng/releases" -ForegroundColor Yellow
    Write-Host "       Then reopen PowerShell (or run: `$env:PHONEMIZER_ESPEAK_LIBRARY=`"$defaultDll`")." -ForegroundColor Yellow
}

# Initialize .env safely (never overwrite existing .env or print values)
Write-Host "`n[5/7] Checking .env configuration..."
if (-not (Test-Path ".env")) {
    Copy-Item ".env.example" ".env"
    Write-Host "[PASS] Created .env from .env.example (default: USE_MOCK_ML=1)" -ForegroundColor Green
} else {
    Write-Host "[PASS] Existing .env preserved" -ForegroundColor Green
}

# Create runtime directories
New-Item -ItemType Directory -Force -Path "instance" | Out-Null
New-Item -ItemType Directory -Force -Path "data\raw" | Out-Null

# Run diagnostic doctor and test suite
Write-Host "`n[6/7] Running environment doctor..."
& $VenvPython scripts\check_setup.py

Write-Host "`n[7/7] Running full automated test suite..."
& $VenvPython -m pytest tests

Write-Host "`n=================================================================" -ForegroundColor Cyan
Write-Host " Setup Complete! Next Steps:" -ForegroundColor Cyan
Write-Host "   1. Activate venv:     .\.venv\Scripts\Activate.ps1"
Write-Host "   2. Start app (mock):  python run.py"
Write-Host "   3. Open browser:      http://127.0.0.1:5000"
Write-Host "   4. Enable Real AI:    Set USE_MOCK_ML=0 in .env and restart run.py"
Write-Host "=================================================================" -ForegroundColor Cyan
