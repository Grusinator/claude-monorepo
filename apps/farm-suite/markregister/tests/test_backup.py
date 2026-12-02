"""T0.5: backup and restore of database, Caddy's CA and .env.

The round trip runs on a throwaway compose project (`mrbackuptest`, own volumes, no ports), so it
never touches the real data. Opt-in, because it starts containers:

    $env:MARKREGISTER_DOCKER_TESTS=1; uv run pytest tests/test_backup.py
"""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

APP_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP_DIR / "scripts"))

from ops import OpsError, Stack, backup, prune, restore, row_counts, verify  # noqa: E402

PROJECT = "mrbackuptest"
CA_ROOT = "/data/caddy/pki/authorities/local/root.crt"

docker = pytest.mark.skipif(
    os.environ.get("MARKREGISTER_DOCKER_TESTS") != "1",
    reason="set MARKREGISTER_DOCKER_TESTS=1 to run container tests",
)

SEED = """
INSERT INTO bedrift (id, navn) VALUES (1, 'Testgård');
INSERT INTO afgroede (kode, navn, gruppe) VALUES (1, 'Vårbyg', 'korn'), (2, 'Vinterhvede', 'korn');
INSERT INTO mark (id, bedrift_id, marknr, navn, aktiv) VALUES (1, 1, '3', 'Bakken', true);
INSERT INTO mark_version (id, mark_id, saeson, geometri)
  VALUES (1, 1, 2027, ST_Multi(ST_MakeEnvelope(530000, 6120000, 530100, 6121000, 25832)));
INSERT INTO dyrkningsomraade (id, mark_version_id, navn, geometri, sortering) VALUES
  (1, 1, '3a', ST_Multi(ST_MakeEnvelope(530000, 6120000, 530020, 6121000, 25832)), 0),
  (2, 1, '3b', ST_Multi(ST_MakeEnvelope(530020, 6120000, 530100, 6121000, 25832)), 1);
INSERT INTO afgroedevalg (omraade_id, hovedafgroede_kode, raekkeafstand_cm)
  VALUES (1, 1, 25), (2, 2, 12);
"""


@pytest.fixture(scope="module")
def stack(tmp_path_factory):
    env = tmp_path_factory.mktemp("env") / ".env"
    env.write_text("MARKREGISTER_SECRET_KEY=dGVzdC1rZXktb25seS1mb3ItdGVzdHMtMTIzNDU2Nzg=\n")
    s = Stack(
        project=PROJECT,
        files=[APP_DIR / "compose.yaml", APP_DIR / "tests" / "compose.backuptest.yaml"],
        env_file=env,
    )
    s.compose("up", "-d", "--build", "--wait")
    yield s
    _down(s)


def _down(s: Stack) -> None:
    # Safety: only ever delete this project's own volumes.
    names = json.loads(s.compose("config", "--format", "json"))["volumes"]
    assert all(v["name"].startswith("mrbackuptest-") for v in names.values()), names
    s.compose("down", "-v")


def _ca(s: Stack) -> str:
    return s.compose("exec", "-T", "markregister-proxy", "cat", CA_ROOT)


@docker
def test_backup_wipe_restore_round_trip(stack, tmp_path):
    stack.psql(SEED)
    before = row_counts(stack)
    ca_before = _ca(stack)
    assert before["dyrkningsomraade"] == 2 and before["mark"] == 1

    bundle = backup(tmp_path / "backups", stack)

    # Dated name and all parts present.
    assert re.fullmatch(r"markregister-\d{8}-\d{6}", bundle.name)
    manifest = verify(bundle)
    assert manifest["row_counts"] == before
    assert manifest["schema_revision"] == "0002"
    assert "db.dump" in manifest["files"] and "env" in manifest["files"]
    assert any(f.endswith("authorities/local/root.key") for f in manifest["files"])

    # Disaster: every volume is gone. A fresh stack has an empty database and a new CA.
    _down(stack)
    stack.compose("up", "-d", "--wait")
    assert row_counts(stack)["mark"] == 0
    assert _ca(stack) != ca_before
    stack.env_file.write_text("MARKREGISTER_SECRET_KEY=en-anden-noegle\n")

    restored = restore(bundle, stack)

    assert restored == before
    assert _ca(stack) == ca_before  # phones keep trusting the server
    assert "dGVzdC1rZXktb25seS1mb3ItdGVzdHMtMTIzNDU2Nzg=" in stack.env_file.read_text()
    assert list(stack.env_file.parent.glob(".env.before-restore-*"))  # the old .env is kept
    area = stack.psql("SELECT areal_ha FROM dyrkningsomraade WHERE navn = '3b'").strip()
    assert float(area) == 8.0
    health = subprocess.run(
        [
            "docker",
            "compose",
            "-p",
            PROJECT,
            "exec",
            "-T",
            "markregister",
            "python",
            "-c",
            "import urllib.request;print(urllib.request.urlopen('http://localhost:8000/health').read())",
        ],
        cwd=APP_DIR,
        capture_output=True,
        text=True,
    )
    assert '"db":"ok"' in health.stdout


@docker
def test_damaged_backup_is_refused_before_anything_changes(stack, tmp_path):
    bundle = backup(tmp_path / "backups", stack)
    counts = row_counts(stack)
    with (bundle / "db.dump").open("ab") as f:
        f.write(b"damage")
    with pytest.raises(OpsError, match="db.dump"):
        restore(bundle, stack)
    assert row_counts(stack) == counts


def test_incomplete_backup_without_manifest_is_refused(tmp_path):
    (tmp_path / "markregister-20270101-120000").mkdir()
    with pytest.raises(OpsError, match="manifest"):
        verify(tmp_path / "markregister-20270101-120000")


def test_prune_keeps_the_newest_complete_backups(tmp_path):
    for stamp in ("20270101-120000", "20270102-120000", "20270103-120000", "20270104-120000"):
        d = tmp_path / f"markregister-{stamp}"
        d.mkdir()
        (d / "manifest.json").write_text("{}")
    (tmp_path / ".markregister-20270105-120000.partial").mkdir()  # an interrupted one
    removed = prune(tmp_path, keep=2)
    assert [p.name for p in removed] == [
        "markregister-20270101-120000",
        "markregister-20270102-120000",
    ]
    left = sorted(p.name for p in tmp_path.iterdir())
    assert left == [
        ".markregister-20270105-120000.partial",
        "markregister-20270103-120000",
        "markregister-20270104-120000",
    ]
