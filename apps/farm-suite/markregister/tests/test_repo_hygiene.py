import subprocess
from pathlib import Path

from markregister.config import Settings

APP_DIR = Path(__file__).resolve().parents[1]


def test_env_file_is_ignored_by_git():
    r = subprocess.run(["git", "check-ignore", "-q", str(APP_DIR / ".env")], cwd=APP_DIR)
    assert r.returncode == 0


def test_env_example_documents_every_setting():
    example = (APP_DIR / ".env.example").read_text(encoding="utf-8")
    for name in Settings.model_fields:
        if name in {"app_name", "db_connect_timeout_s"}:
            continue  # internal defaults, not meant to be configured
        assert f"MARKREGISTER_{name.upper()}=" in example, name


def test_settings_accept_a_full_env_file(tmp_path, monkeypatch):
    """The app must start from a .env copied from .env.example (it has compose/test vars too)."""
    (tmp_path / ".env").write_text(
        (APP_DIR / ".env.example").read_text(encoding="utf-8"), encoding="utf-8"
    )
    monkeypatch.chdir(tmp_path)
    Settings()
