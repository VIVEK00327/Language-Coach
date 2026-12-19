"""Content list validation tests (Phase E)."""
import sys
import subprocess
from pathlib import Path
from scripts.validate_content import validate_all, ROOT


def test_content_files_valid():
    errors = validate_all()
    assert errors == [], f"Content validation errors:\n" + "\n".join(errors)


def test_validate_content_script_cli():
    res = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "validate_content.py")],
        capture_output=True,
        text=True,
        cwd=str(ROOT),
    )
    assert res.returncode == 0
    assert "PASS:" in res.stdout
