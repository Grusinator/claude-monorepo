"""Backup and restore of the whole markregister stack, run on the host (needs Docker).

A backup is one folder `markregister-YYYYMMDD-HHMMSS/` with:

    db.dump          the database (pg_dump custom format, consistent while the app runs)
    caddy-data/      Caddy's local CA (private key!) and certificates: phones trust this CA
    env              a copy of .env: MARKREGISTER_SECRET_KEY decrypts every user's 2FA secret
    manifest.json    time, schema revision, row counts per table and SHA-256 of every file

The folder holds every key to the system. Keep it somewhere safe (encrypted disk, offline copy).
"""

import hashlib
import json
import shutil
import subprocess
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

APP_DIR = Path(__file__).resolve().parents[1]
DB, APP, PROXY = "markregister-db", "markregister", "markregister-proxy"
DB_USER = DB_NAME = "markregister"
CADDY_DATA = "/data"
BUNDLE_PREFIX = "markregister-"


class OpsError(RuntimeError):
    pass


@dataclass
class Stack:
    """How to reach the compose stack. Tests point this at a throwaway project."""

    project: str | None = None
    files: list[Path] = field(default_factory=lambda: [APP_DIR / "compose.yaml"])
    env_file: Path = APP_DIR / ".env"

    def compose(self, *args: str, capture: bool = True, check: bool = True) -> str:
        cmd = ["docker", "compose"]
        if self.project:
            cmd += ["-p", self.project]
        for f in self.files:
            cmd += ["-f", str(f)]
        result = subprocess.run(
            [*cmd, *args], cwd=APP_DIR, capture_output=capture, text=True, check=False
        )
        if check and result.returncode != 0:
            raise OpsError(f"docker compose {' '.join(args)} failed:\n{result.stderr}")
        return result.stdout if capture else ""

    def psql(self, sql: str) -> str:
        return self.compose("exec", "-T", DB, "psql", "-U", DB_USER, "-d", DB_NAME, "-tAc", sql)


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def files_in(folder: Path) -> list[Path]:
    return sorted(p for p in folder.rglob("*") if p.is_file() and p.name != "manifest.json")


def row_counts(stack: Stack) -> dict[str, int]:
    tables = stack.psql(
        "SELECT tablename FROM pg_tables WHERE schemaname = 'public' "
        "AND tablename <> 'spatial_ref_sys' ORDER BY tablename"
    ).split()
    if not tables:
        return {}
    union = " UNION ALL ".join(f"SELECT '{t}', count(*) FROM public.\"{t}\"" for t in tables)
    counts = {}
    for line in stack.psql(union).splitlines():
        name, _, n = line.partition("|")
        counts[name] = int(n)
    return counts


def schema_revision(stack: Stack) -> str | None:
    out = stack.psql("SELECT version_num FROM alembic_version").strip()
    return out or None


# --- backup ---


def backup(out_dir: Path, stack: Stack | None = None, keep: int | None = None) -> Path:
    stack = stack or Stack()
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    bundle = out_dir / f"{BUNDLE_PREFIX}{stamp}"
    work = out_dir / f".{bundle.name}.partial"
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)

    # 1. Database: dump inside the container, then copy the file out (no binary through a pipe).
    tmp = f"/tmp/{bundle.name}.dump"
    stack.compose("exec", "-T", DB, "pg_dump", "-U", DB_USER, "-d", DB_NAME, "-Fc", "-f", tmp)
    stack.compose("cp", f"{DB}:{tmp}", str(work / "db.dump"))
    stack.compose("exec", "-T", DB, "rm", "-f", tmp)

    # 2. Caddy's CA and certificates.
    stack.compose("cp", f"{PROXY}:{CADDY_DATA}/.", str(work / "caddy-data"))

    # 3. The secret key and other settings.
    if stack.env_file.exists():
        shutil.copyfile(stack.env_file, work / "env")

    manifest = {
        "created": datetime.now().astimezone().isoformat(timespec="seconds"),
        "schema_revision": schema_revision(stack),
        "row_counts": row_counts(stack),
        "files": {str(p.relative_to(work)).replace("\\", "/"): sha256(p) for p in files_in(work)},
    }
    (work / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    work.rename(bundle)  # only complete backups get the final name

    if keep:
        prune(out_dir, keep)
    return bundle


def prune(out_dir: Path, keep: int) -> list[Path]:
    """Delete all but the newest `keep` complete backups in out_dir."""
    bundles = sorted(p for p in out_dir.glob(f"{BUNDLE_PREFIX}*") if (p / "manifest.json").exists())
    removed = bundles[:-keep] if keep > 0 else []
    for p in removed:
        shutil.rmtree(p)
    return removed


# --- restore ---


def verify(bundle: Path) -> dict:
    """Check that every file is present and unchanged. Returns the manifest."""
    manifest_path = bundle / "manifest.json"
    if not manifest_path.exists():
        raise OpsError(f"{bundle} has no manifest.json; it is not a complete backup.")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    for rel, digest in manifest["files"].items():
        path = bundle / rel
        if not path.exists():
            raise OpsError(f"Missing file in backup: {rel}")
        if sha256(path) != digest:
            raise OpsError(f"File changed or damaged since the backup: {rel}")
    if "db.dump" not in manifest["files"]:
        raise OpsError("The backup has no database dump.")
    return manifest


def wait_healthy(stack: Stack, service: str, timeout_s: int = 120) -> None:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        state = stack.compose("ps", "--format", "{{.Service}} {{.Health}}", service)
        if f"{service} healthy" in state:
            return
        time.sleep(2)
    raise OpsError(f"{service} did not become healthy within {timeout_s} s")


def restore(bundle: Path, stack: Stack | None = None) -> dict[str, int]:
    """Replace the database, Caddy's data and .env with the backup. Returns the row counts."""
    stack = stack or Stack()
    manifest = verify(bundle)

    stack.compose("up", "-d", "--wait", DB)
    stack.compose("stop", APP, PROXY)

    # Database: recreate it empty and load the dump.
    stack.compose("exec", "-T", DB, "dropdb", "-U", DB_USER, "--if-exists", "--force", DB_NAME)
    stack.compose("exec", "-T", DB, "createdb", "-U", DB_USER, DB_NAME)
    # The dump grants rights to the app's role (migration 0017): on a new server, make it first.
    stack.compose(
        "exec", "-T", DB, "psql", "-U", DB_USER, "-d", DB_NAME, "-c",
        "DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'markregister_app') "
        "THEN CREATE ROLE markregister_app NOLOGIN NOSUPERUSER NOBYPASSRLS; END IF; END $$;",
    )  # fmt: skip
    tmp = "/tmp/restore.dump"
    stack.compose("cp", str(bundle / "db.dump"), f"{DB}:{tmp}")
    stack.compose(
        "exec",
        "-T",
        DB,
        "pg_restore",
        "-U",
        DB_USER,
        "-d",
        DB_NAME,
        "--no-owner",
        "--exit-on-error",
        tmp,
    )
    stack.compose("exec", "-T", DB, "rm", "-f", tmp)

    # Caddy: the CA the phones trust. Copy into the (stopped) container's volume.
    if (bundle / "caddy-data").exists():
        stack.compose("cp", f"{bundle / 'caddy-data'}/.", f"{PROXY}:{CADDY_DATA}")

    # .env: keep the current one aside if it differs.
    if (bundle / "env").exists():
        current = stack.env_file
        if current.exists() and sha256(current) != sha256(bundle / "env"):
            aside = current.with_name(f".env.before-restore-{datetime.now():%Y%m%d-%H%M%S}")
            shutil.copyfile(current, aside)
        shutil.copyfile(bundle / "env", current)

    # Recreate, so the containers read the restored .env.
    stack.compose("up", "-d", "--force-recreate", APP, PROXY)
    wait_healthy(stack, APP)

    counts = row_counts(stack)
    if counts != manifest["row_counts"]:
        raise OpsError(
            "Row counts differ after restore.\n"
            f"Backup:   {manifest['row_counts']}\nRestored: {counts}"
        )
    return counts
