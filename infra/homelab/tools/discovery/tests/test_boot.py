"""Boot decisions on the Pi: discovery for unknown machines, install only when asked, else local.

Acceptance criteria 2, 4 and 5 (the PXE side) and the 2-failure limit from the phase 2 brief.
"""

import json
import threading
import urllib.error
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

import pytest
import yaml

from homelab_discovery.boot import BootService
from homelab_discovery.receiver import make_server

NOW = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)
BASE = "http://10.0.0.2"
LAP1 = "30:9c:23:11:22:33"
LAP1_URL = "30-9c-23-11-22-33"


def _config(**host_overrides) -> dict:
    host = {"hostname": "lap1", "install_generation": 1, "install_disk": "/dev/nvme0n1"}
    host.update(host_overrides)
    return {
        "settings": {
            "base_url": BASE,
            "max_attempts": 2,
            "admin_user": "ops",
            "ssh_keys": ["ssh-ed25519 AAAAC3NzaTEST ops@pc"],
            "apt_proxy": "http://10.0.0.2:3142",
            "timezone": "Europe/Copenhagen",
            "keyboard": "dk",
            "ubuntu": {
                "kernel": f"{BASE}/files/ubuntu/vmlinuz",
                "initrd": f"{BASE}/files/ubuntu/initrd",
                "iso": f"{BASE}/files/ubuntu/ubuntu-24.04-live-server-amd64.iso",
            },
            "alpine": {
                "kernel": f"{BASE}/files/alpine/vmlinuz-lts",
                "initrd": f"{BASE}/files/alpine/initramfs-lts",
                "modloop": f"{BASE}/files/alpine/modloop-lts",
                "repo": f"{BASE}/alpine/v3.22/main",
                "apkovl": f"{BASE}/files/discovery.apkovl.tar.gz",
            },
        },
        "hosts": {LAP1: host},
    }


@pytest.fixture
def make(tmp_path: Path):
    """Build a BootService from a config dict; the state file survives between calls."""

    def _make(config: dict) -> BootService:
        cfg = tmp_path / "config.json"
        cfg.write_text(json.dumps(config), encoding="utf-8")
        return BootService(cfg, tmp_path / "state.json")

    return _make


def test_unknown_mac_gets_discovery_and_never_the_installer(make):
    script = make(_config()).boot_script("8c:16:45:aa:bb:01", NOW)

    assert script.startswith("#!ipxe")
    assert f"{BASE}/files/alpine/vmlinuz-lts" in script
    assert "apkovl=" in script and "homelab_mac=8c:16:45:aa:bb:01" in script
    assert f"homelab_server={BASE}" in script
    assert "autoinstall" not in script and "ubuntu" not in script


def test_generation_zero_boots_local_disk(make):
    script = make(_config(install_generation=0)).boot_script(LAP1, NOW)

    assert "exit" in script.splitlines()
    assert "autoinstall" not in script


def test_bumped_generation_installs_once_then_local_after_success(make):
    service = make(_config())

    first = service.boot_script(LAP1, NOW)
    assert "autoinstall" in first
    assert f"ds=nocloud;s={BASE}/autoinstall/{LAP1_URL}/" in first
    assert f"url={BASE}/files/ubuntu/ubuntu-24.04-live-server-amd64.iso" in first
    assert f"kernel {BASE}/files/ubuntu/vmlinuz" in first

    assert service.installed(LAP1, 1, NOW) is True
    after = service.boot_script(LAP1, NOW)
    assert "autoinstall" not in after
    assert "exit" in after.splitlines()


def test_install_is_retried_once_then_stops(make):
    service = make(_config())

    assert "autoinstall" in service.boot_script(LAP1, NOW)  # attempt 1
    assert "autoinstall" in service.boot_script(LAP1, NOW)  # attempt 1 failed -> attempt 2
    third = service.boot_script(LAP1, NOW)  # attempt 2 failed -> stop
    assert "autoinstall" not in third
    assert "failed" in third.lower()
    assert service.status(LAP1)["failed"] is True


def test_bumping_generation_again_after_failures_allows_a_new_install(make):
    make(_config()).boot_script(LAP1, NOW)
    make(_config()).boot_script(LAP1, NOW)
    make(_config()).boot_script(LAP1, NOW)

    assert "autoinstall" in make(_config(install_generation=2)).boot_script(LAP1, NOW)


def test_no_install_disk_means_no_install(make):
    script = make(_config(install_disk=None)).boot_script(LAP1, NOW)

    assert "autoinstall" not in script
    assert "install_disk" in script


def test_installed_report_for_another_generation_is_rejected(make):
    service = make(_config())
    service.boot_script(LAP1, NOW)

    assert service.installed(LAP1, 7, NOW) is False
    assert service.installed("aa:aa:aa:aa:aa:aa", 1, NOW) is False
    assert "autoinstall" in service.boot_script(LAP1, NOW)


def test_state_survives_a_restart(make):
    make(_config()).boot_script(LAP1, NOW)
    make(_config()).installed(LAP1, 1, NOW)

    assert "autoinstall" not in make(_config()).boot_script(LAP1, NOW)


def test_user_data_only_while_an_install_is_running(make):
    service = make(_config())
    assert service.user_data(LAP1) is None  # nothing handed out yet

    service.boot_script(LAP1, NOW)
    assert service.user_data(LAP1) is not None

    service.installed(LAP1, 1, NOW)
    assert service.user_data(LAP1) is None
    assert service.user_data("8c:16:45:aa:bb:01") is None


def test_user_data_is_a_safe_autoinstall_config(make):
    service = make(_config())
    service.boot_script(LAP1, NOW)

    text = service.user_data(LAP1)
    assert text.startswith("#cloud-config\n")
    auto = yaml.safe_load(text)["autoinstall"]
    assert auto["version"] == 1
    assert auto["storage"]["layout"]["match"] == {"path": "/dev/nvme0n1"}
    assert auto["ssh"] == {"install-server": True, "allow-pw": False}
    assert auto["apt"]["proxy"] == "http://10.0.0.2:3142"
    assert auto["timezone"] == "Europe/Copenhagen"
    user_data = auto["user-data"]
    assert user_data["hostname"] == "lap1"
    [user] = user_data["users"]
    assert user["name"] == "ops"
    assert user["lock_passwd"] is True
    assert "passwd" not in user and "password" not in json.dumps(auto)
    assert user["ssh_authorized_keys"] == ["ssh-ed25519 AAAAC3NzaTEST ops@pc"]
    assert any(f"{BASE}/installed/{LAP1_URL}/1" in c for c in auto["late-commands"])


def test_meta_data_has_an_instance_id_per_generation(make):
    service = make(_config())
    service.boot_script(LAP1, NOW)

    assert service.meta_data(LAP1) == "instance-id: lap1-1\nlocal-hostname: lap1\n"


# --- over HTTP, behind the same server as the facts receiver --------------------------------


@pytest.fixture
def server(tmp_path: Path, make):
    service = make(_config())
    srv = make_server(tmp_path / "facts", host="127.0.0.1", port=0, boot=service)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()
    srv.server_close()


def _get(url: str) -> tuple[int, str]:
    try:
        with urllib.request.urlopen(url, timeout=5) as resp:
            return resp.status, resp.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, ""


def _post(url: str) -> int:
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data=b""), timeout=5) as resp:
            return resp.status
    except urllib.error.HTTPError as e:
        return e.code


def test_http_install_flow(server):
    status, script = _get(f"{server}/boot?mac={LAP1_URL}")
    assert status == 200 and "autoinstall" in script

    status, text = _get(f"{server}/autoinstall/{LAP1_URL}/user-data")
    assert status == 200 and text.startswith("#cloud-config")
    assert _get(f"{server}/autoinstall/{LAP1_URL}/meta-data")[0] == 200
    assert _get(f"{server}/autoinstall/{LAP1_URL}/vendor-data")[0] == 200

    assert _post(f"{server}/installed/{LAP1_URL}/1") == 204
    assert _get(f"{server}/autoinstall/{LAP1_URL}/user-data")[0] == 404
    assert "exit" in _get(f"{server}/boot?mac={LAP1_URL}")[1]


def test_http_rejects_bad_input(server):
    assert _get(f"{server}/boot?mac=../../etc")[0] == 400
    assert _get(f"{server}/boot")[0] == 400
    assert _post(f"{server}/installed/{LAP1_URL}/x") == 400
    assert _post(f"{server}/installed/{LAP1_URL}/9") == 409
    assert _get(f"{server}/autoinstall/8c-16-45-aa-bb-01/user-data")[0] == 404
