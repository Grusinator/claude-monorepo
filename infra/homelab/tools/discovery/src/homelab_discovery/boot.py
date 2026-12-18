"""Boot decisions for PXE clients (runs on the Pi; standard library only).

Every PXE boot asks `GET /boot?mac=...` which machine it is and gets an iPXE script back:

- unknown MAC                      -> discovery image (RAM only, the disk is not touched)
- known, install_generation 0      -> local disk
- known, generation already done   -> local disk
- known, newer generation          -> Ubuntu autoinstall, at most `max_attempts` times;
                                      after that local disk and the node is marked failed

The installer reports success with `POST /installed/<mac>/<generation>` (a late-command), so
nothing has to be set back in git afterwards. Config (`config.json`, rendered by Ansible from the
inventory) is re-read on every request; state lives in `state.json`.
"""

from __future__ import annotations

import json
import os
import tempfile
import threading
from datetime import datetime
from pathlib import Path

from homelab_discovery.receiver import normalise_mac


def url_mac(mac: str) -> str:
    """'30:9c:23:11:22:33' -> '30-9c-23-11-22-33' (safe in paths and URLs)."""
    return mac.replace(":", "-")


class BootService:
    def __init__(self, config_path: Path, state_path: Path) -> None:
        self.config_path = config_path
        self.state_path = state_path
        self._lock = threading.Lock()

    # --- config and state ------------------------------------------------------------------

    def _config(self) -> tuple[dict, dict]:
        config = json.loads(self.config_path.read_text(encoding="utf-8"))
        hosts = {normalise_mac(mac): host for mac, host in (config.get("hosts") or {}).items()}
        return config["settings"], hosts

    def _load_state(self) -> dict:
        if not self.state_path.exists():
            return {}
        return json.loads(self.state_path.read_text(encoding="utf-8"))

    def _save_state(self, state: dict) -> None:
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.state_path.parent, prefix=".state-", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(state, f, indent=2, sort_keys=True)
            os.replace(tmp, self.state_path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise

    @staticmethod
    def _entry(state: dict, mac: str) -> dict:
        return state.setdefault(mac, {"done_generation": 0, "attempts": {}})

    def _pending(self, mac: str) -> tuple[dict, dict] | None:
        """(settings, host) if an install of the host's current generation is in progress."""
        settings, hosts = self._config()
        host = hosts.get(mac)
        if host is None:
            return None
        generation = int(host.get("install_generation") or 0)
        entry = self._load_state().get(mac) or {}
        attempts = int((entry.get("attempts") or {}).get(str(generation), 0))
        if generation <= 0 or entry.get("done_generation", 0) >= generation or attempts < 1:
            return None
        if not host.get("install_disk"):
            return None
        return settings, host

    # --- public API ------------------------------------------------------------------------

    def boot_script(self, mac: str, now: datetime) -> str:
        mac = normalise_mac(mac)
        settings, hosts = self._config()
        host = hosts.get(mac)
        if host is None:
            return self._discovery_script(mac, settings)

        name = host["hostname"]
        generation = int(host.get("install_generation") or 0)
        max_attempts = int(settings.get("max_attempts", 2))
        with self._lock:
            state = self._load_state()
            entry = self._entry(state, mac)
            entry["last_boot"] = now.isoformat()
            attempts = int(entry["attempts"].get(str(generation), 0))
            if generation <= 0:
                decision = ("local", "install_generation is 0")
            elif entry["done_generation"] >= generation:
                decision = ("local", f"generation {generation} is installed")
            elif not host.get("install_disk"):
                decision = ("local", "no install_disk set in the inventory: not installing")
            elif attempts >= max_attempts:
                decision = (
                    "local",
                    f"install of generation {generation} FAILED {attempts} times: "
                    "check the console, then bump install_generation to try again",
                )
            else:
                attempts += 1
                entry["attempts"][str(generation)] = attempts
                decision = (
                    "install",
                    f"generation {generation}, attempt {attempts}/{max_attempts}",
                )
            entry["last_decision"] = decision[0]
            self._save_state(state)

        if decision[0] == "install":
            return self._install_script(mac, name, host, settings, decision[1])
        return self._local_script(name, decision[1])

    def installed(self, mac: str, generation: int, now: datetime) -> bool:
        """Record a finished install; False if no install of that generation is running."""
        mac = normalise_mac(mac)
        _, hosts = self._config()
        host = hosts.get(mac)
        if host is None or int(host.get("install_generation") or 0) != generation:
            return False
        with self._lock:
            state = self._load_state()
            entry = self._entry(state, mac)
            if int(entry["attempts"].get(str(generation), 0)) < 1:
                return False
            entry["done_generation"] = generation
            entry["installed_at"] = now.isoformat()
            self._save_state(state)
        return True

    def status(self, mac: str) -> dict:
        mac = normalise_mac(mac)
        settings, hosts = self._config()
        host = hosts.get(mac) or {}
        generation = int(host.get("install_generation") or 0)
        entry = self._load_state().get(mac) or {"done_generation": 0, "attempts": {}}
        attempts = int(entry["attempts"].get(str(generation), 0))
        failed = generation > entry["done_generation"] and attempts >= int(
            settings.get("max_attempts", 2)
        )
        return {**entry, "hostname": host.get("hostname"), "failed": failed}

    def user_data(self, mac: str) -> str | None:
        pending = self._pending(normalise_mac(mac))
        if pending is None:
            return None
        settings, host = pending
        return render_user_data(normalise_mac(mac), host, settings)

    def meta_data(self, mac: str) -> str | None:
        pending = self._pending(normalise_mac(mac))
        if pending is None:
            return None
        _, host = pending
        return (
            f"instance-id: {host['hostname']}-{int(host['install_generation'])}\n"
            f"local-hostname: {host['hostname']}\n"
        )

    # --- iPXE scripts ------------------------------------------------------------------------

    @staticmethod
    def _discovery_script(mac: str, settings: dict) -> str:
        a = settings["alpine"]
        args = " ".join(
            [
                "initrd=initramfs",
                "ip=dhcp",
                f"alpine_repo={a['repo']}",
                f"modloop={a['modloop']}",
                f"apkovl={a['apkovl']}",
                "modules=loop,squashfs,sd-mod,usb-storage",
                f"homelab_mac={mac}",
                f"homelab_server={settings['base_url']}",
            ]
        )
        return (
            "#!ipxe\n"
            f"echo homelab: unknown machine {mac}: running discovery in RAM (disk not touched)\n"
            f"kernel {a['kernel']} {args}\n"
            f"initrd --name initramfs {a['initrd']}\n"
            "boot\n"
        )

    @staticmethod
    def _install_script(mac: str, name: str, host: dict, settings: dict, what: str) -> str:
        u = settings["ubuntu"]
        seed = f"{settings['base_url']}/autoinstall/{url_mac(mac)}/"
        args = " ".join(
            [
                "initrd=initrd",
                "ip=dhcp",
                f"url={u['iso']}",
                "autoinstall",
                f"ds=nocloud;s={seed}",
                "cloud-config-url=/dev/null",
                "---",
            ]
        )
        return (
            "#!ipxe\n"
            f"echo homelab: {name}: installing Ubuntu ({what}); WIPES {host['install_disk']}\n"
            "sleep 5\n"
            f"kernel {u['kernel']} {args}\n"
            f"initrd --name initrd {u['initrd']}\n"
            "boot\n"
        )

    @staticmethod
    def _local_script(name: str, reason: str) -> str:
        return f"#!ipxe\necho homelab: {name}: booting local disk ({reason})\nsleep 3\nexit\n"


def render_user_data(mac: str, host: dict, settings: dict) -> str:
    """Ubuntu autoinstall user-data. JSON is valid YAML, so no YAML library is needed here."""
    generation = int(host["install_generation"])
    report = f"{settings['base_url']}/installed/{url_mac(mac)}/{generation}"
    autoinstall: dict = {
        "version": 1,
        "interactive-sections": [],
        "refresh-installer": {"update": False},
        "locale": "en_US.UTF-8",
        "keyboard": {"layout": settings.get("keyboard", "us")},
        "timezone": settings.get("timezone", "Etc/UTC"),
        "storage": {"layout": {"name": "direct", "match": {"path": host["install_disk"]}}},
        "ssh": {"install-server": True, "allow-pw": False},
        "updates": "security",
        "user-data": {
            "hostname": host["hostname"],
            "users": [
                {
                    "name": settings["admin_user"],
                    "groups": ["sudo"],
                    "shell": "/bin/bash",
                    "lock_passwd": True,
                    "sudo": "ALL=(ALL) NOPASSWD:ALL",
                    "ssh_authorized_keys": list(settings["ssh_keys"]),
                }
            ],
        },
        "late-commands": [f"curl -fsS -m 30 -X POST {report} || true"],
        "shutdown": "reboot",
    }
    if settings.get("apt_proxy"):
        autoinstall["apt"] = {"proxy": settings["apt_proxy"]}
    return "#cloud-config\n" + json.dumps({"autoinstall": autoinstall}, indent=2) + "\n"
