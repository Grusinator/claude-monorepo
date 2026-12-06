"""Settings from environment variables, optionally loaded from server/.env."""
from __future__ import annotations

import os
import secrets
from dataclasses import dataclass
from pathlib import Path

SERVER_DIR = Path(__file__).resolve().parent.parent
ENV_FILE = SERVER_DIR / ".env"


def load_env_file(path: Path = ENV_FILE) -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


@dataclass
class Settings:
    master_key: bytes
    admin_token: str
    db_path: str
    serial_port: str
    http_host: str
    http_port: int
    ntfy_url: str
    webhook_url: str
    low_batt_mv: int
    inactivity_reports: int
    offline_minutes: int

    @classmethod
    def from_env(cls) -> "Settings":
        load_env_file()
        key_hex = os.environ.get("FLOCK_MASTER_KEY", "")
        if len(key_hex) != 64:
            raise SystemExit("FLOCK_MASTER_KEY missing or not 64 hex chars. Run: python -m flockfence.cli init")
        return cls(
            master_key=bytes.fromhex(key_hex),
            admin_token=os.environ.get("FLOCK_ADMIN_TOKEN", ""),
            db_path=os.environ.get("FLOCK_DB", str(SERVER_DIR / "flockfence.db")),
            serial_port=os.environ.get("FLOCK_SERIAL_PORT", ""),
            http_host=os.environ.get("FLOCK_HTTP_HOST", "0.0.0.0"),
            http_port=int(os.environ.get("FLOCK_HTTP_PORT", "8080")),
            ntfy_url=os.environ.get("FLOCK_NTFY_URL", ""),
            webhook_url=os.environ.get("FLOCK_WEBHOOK_URL", ""),
            low_batt_mv=int(os.environ.get("FLOCK_LOW_BATT_MV", "3550")),
            inactivity_reports=int(os.environ.get("FLOCK_INACTIVITY_REPORTS", "6")),
            offline_minutes=int(os.environ.get("FLOCK_OFFLINE_MINUTES", "60")),
        )


def write_new_env(path: Path = ENV_FILE, serial_port: str = "") -> bool:
    """Create .env with fresh random secrets. Returns False if it already exists."""
    if path.exists():
        return False
    path.write_text(
        "# FlockFence server settings. KEEP SECRET: the master key derives every collar key.\n"
        f"FLOCK_MASTER_KEY={secrets.token_hex(32)}\n"
        f"FLOCK_ADMIN_TOKEN={secrets.token_urlsafe(18)}\n"
        f"FLOCK_SERIAL_PORT={serial_port}\n"
        "FLOCK_HTTP_HOST=0.0.0.0\n"
        "FLOCK_HTTP_PORT=8080\n"
        "# Push alerts to your phone with the ntfy app, e.g. https://ntfy.sh/<long-random-topic>\n"
        "FLOCK_NTFY_URL=\n"
        "FLOCK_WEBHOOK_URL=\n"
        "FLOCK_LOW_BATT_MV=3550\n"
        "FLOCK_INACTIVITY_REPORTS=6\n"
        "FLOCK_OFFLINE_MINUTES=60\n",
        encoding="utf-8",
    )
    return True
