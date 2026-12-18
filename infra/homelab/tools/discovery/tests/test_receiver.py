"""Acceptance criterion 2 (receiver side): facts from a discovering laptop are stored on the Pi."""

import json
import threading
import urllib.error
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

import pytest

from homelab_discovery.receiver import MAX_BODY, FactsError, make_server, normalise_mac, store_facts

NOW = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    "raw",
    ["8C-16-45-AA-BB-01", "8c:16:45:aa:bb:01", "8C16.45AA.BB01", "8c1645aabb01"],
)
def test_normalise_mac_accepts_common_notations(raw):
    assert normalise_mac(raw) == "8c:16:45:aa:bb:01"


@pytest.mark.parametrize(
    "raw", ["", "not-a-mac", "8c:16:45:aa:bb", "../../etc/passwd", "gg:16:45:aa:bb:01"]
)
def test_normalise_mac_rejects_garbage(raw):
    with pytest.raises(ValueError):
        normalise_mac(raw)


def test_store_facts_writes_file_named_by_mac(tmp_path, thinkpad):
    path = store_facts(json.dumps(thinkpad).encode(), tmp_path, NOW)

    assert path == tmp_path / "8c-16-45-aa-bb-01.json"
    stored = json.loads(path.read_text(encoding="utf-8"))
    assert stored["mac"] == "8c:16:45:aa:bb:01"
    assert stored["received_at"] == "2026-12-18T12:00:00+00:00"
    assert stored["system"]["product"] == "ThinkPad T480"


def test_store_facts_overwrites_previous_report_of_same_machine(tmp_path, thinkpad):
    store_facts(json.dumps(thinkpad).encode(), tmp_path, NOW)
    thinkpad["memory_mb"] = 32768
    path = store_facts(json.dumps(thinkpad).encode(), tmp_path, NOW)

    assert len(list(tmp_path.iterdir())) == 1
    assert json.loads(path.read_text(encoding="utf-8"))["memory_mb"] == 32768


@pytest.mark.parametrize(
    "body",
    [
        b"{not json",
        b"[1, 2, 3]",
        json.dumps({"schema": 2, "mac": "8c:16:45:aa:bb:01"}).encode(),
        json.dumps({"schema": 1}).encode(),
        json.dumps({"schema": 1, "mac": "../../evil"}).encode(),
    ],
    ids=["bad-json", "not-an-object", "wrong-schema", "no-mac", "bad-mac"],
)
def test_store_facts_rejects_bad_input_and_stores_nothing(tmp_path, body):
    with pytest.raises(FactsError) as err:
        store_facts(body, tmp_path, NOW)

    assert err.value.status == 400
    assert list(tmp_path.iterdir()) == []


def test_store_facts_rejects_too_large_body(tmp_path):
    with pytest.raises(FactsError) as err:
        store_facts(b"x" * (MAX_BODY + 1), tmp_path, NOW)

    assert err.value.status == 413
    assert list(tmp_path.iterdir()) == []


@pytest.fixture
def server(tmp_path: Path):
    srv = make_server(tmp_path, host="127.0.0.1", port=0)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{srv.server_address[1]}", tmp_path
    srv.shutdown()
    srv.server_close()


def _post(url: str, body: bytes) -> int:
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status
    except urllib.error.HTTPError as e:
        return e.code


def test_http_post_facts_returns_201_and_stores(server, thinkpad):
    base, facts_dir = server
    assert _post(f"{base}/facts", json.dumps(thinkpad).encode()) == 201
    assert (facts_dir / "8c-16-45-aa-bb-01.json").exists()


def test_http_post_bad_facts_returns_400(server):
    base, facts_dir = server
    assert _post(f"{base}/facts", b"{not json") == 400
    assert list(facts_dir.iterdir()) == []


def test_http_unknown_path_returns_404(server, thinkpad):
    base, _ = server
    assert _post(f"{base}/other", json.dumps(thinkpad).encode()) == 404


def test_http_health(server):
    base, _ = server
    with urllib.request.urlopen(f"{base}/health", timeout=5) as resp:
        assert resp.status == 200
        assert resp.read() == b"ok"
