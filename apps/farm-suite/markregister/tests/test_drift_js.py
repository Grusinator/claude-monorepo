"""The Drift page's script, run in Node without a browser (skipped when Node is not installed)."""

import shutil
import subprocess
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[1]


@pytest.mark.skipif(shutil.which("node") is None, reason="Node is not installed")
def test_recording_runs_upload_and_offline_queue():
    r = subprocess.run(
        [
            "node",
            str(APP / "tests/js/drift_harness.js"),
            str(APP / "src/markregister/web/static/drift.js"),
        ],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert r.returncode == 0, r.stdout + r.stderr
    assert "offline ok" in r.stdout
