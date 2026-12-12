"""Container checks. They build and run the image, so they are opt-in:
MARKREGISTER_DOCKER_TESTS=1 uv run pytest -m docker
"""

import os
import subprocess
from pathlib import Path

import pytest

APP_DIR = Path(__file__).resolve().parents[1]

pytestmark = [
    pytest.mark.docker,
    pytest.mark.skipif(
        os.environ.get("MARKREGISTER_DOCKER_TESTS") != "1",
        reason="set MARKREGISTER_DOCKER_TESTS=1 to run container tests",
    ),
]


def _compose(*args: str) -> str:
    out = subprocess.run(
        ["docker", "compose", *args], cwd=APP_DIR, capture_output=True, text=True, check=True
    )
    return out.stdout.strip()


def test_container_runs_as_non_root():
    _compose("build", "markregister")
    uid = _compose("run", "--rm", "--no-deps", "--entrypoint", "id", "markregister", "-u")
    assert uid.splitlines()[-1] != "0"


def test_container_migrates_database_on_start():
    _compose("up", "-d", "--build", "--wait")
    tables = _compose(
        "exec",
        "-T",
        "markregister-db",
        "psql",
        "-U",
        "markregister",
        "-d",
        "markregister",
        "-tAc",
        "SELECT tablename FROM pg_tables WHERE schemaname = 'public'",
    ).split()
    assert {"mark", "mark_version", "dyrkningsomraade", "afgroede", "afgroedevalg"} <= set(tables)


def test_container_can_read_satellite_rasters():
    """V7: rasterio needs system libraries the slim image lacks unless the Dockerfile adds them."""
    _compose("build", "markregister")
    out = _compose(
        "run", "--rm", "--no-deps", "--entrypoint", "python", "markregister", "-c",
        "import openeo, rasterio; print('ok', rasterio.__gdal_version__)",
    )  # fmt: skip
    assert out.splitlines()[-1].startswith("ok")
