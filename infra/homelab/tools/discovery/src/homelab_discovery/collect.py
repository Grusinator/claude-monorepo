"""Facts collector for the discovery image (Alpine in RAM). Standard library only.

This file is copied on its own into the discovery overlay, so it imports nothing from the rest
of the package. It only reads: /sys, /proc, and read-only tools (lsblk, `smartctl -H`, lspci,
ethtool, dmidecode). It never mounts or writes a disk.

    python3 collect.py            # collect, print and POST to homelab_server from /proc/cmdline
    python3 collect.py --print    # collect and print only
"""

from __future__ import annotations

import json
import re
import shlex
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path

SCHEMA = 1
SEND_FOR_SECONDS = 300
RETRY_EVERY_SECONDS = 10
SECURE_BOOT_VAR = "SecureBoot-8be4df61-93ca-11d2-aa0d-00e098032b8c"

# SMBIOS chassis types (DMTF DSP0134), the ones we are likely to meet.
CHASSIS = {
    3: "Desktop",
    4: "Low Profile Desktop",
    6: "Mini Tower",
    7: "Tower",
    8: "Portable",
    9: "Laptop",
    10: "Notebook",
    13: "All in One",
    14: "Sub Notebook",
    17: "Main Server Chassis",
    23: "Rack Mount Chassis",
    30: "Tablet",
    31: "Convertible",
    32: "Detachable",
    35: "Mini PC",
    36: "Stick PC",
}
PCI_VENDORS = {"10de": "NVIDIA", "8086": "Intel", "1002": "AMD"}

Run = Callable[[list[str]], "str | None"]


def run_command(cmd: list[str]) -> str | None:
    """Run a read-only tool; None if it is missing or prints nothing."""
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=60, check=False).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    return out or None


def _read(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return None


def _int(value) -> int | None:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return None


def _bool(value) -> bool:
    return value is True or str(value).strip().lower() in ("1", "true")


def _mac(value: str) -> str | None:
    digits = re.sub(r"[^0-9a-f]", "", (value or "").lower())
    if len(digits) != 12:
        return None
    return ":".join(digits[i : i + 2] for i in range(0, 12, 2))


# --- pieces -------------------------------------------------------------------------------------


def _system(root: Path) -> dict:
    dmi = root / "sys/class/dmi/id"
    chassis_no = _int(_read(dmi / "chassis_type"))
    return {
        "vendor": _read(dmi / "sys_vendor"),
        "product": _read(dmi / "product_name"),
        "serial": _read(dmi / "product_serial"),
        "chassis": CHASSIS.get(chassis_no, f"type {chassis_no}" if chassis_no else None),
    }


def _cpu(root: Path) -> dict:
    model, threads, cores = None, 0, set()
    physical = core = None
    for line in (_read(root / "proc/cpuinfo") or "").splitlines() + [""]:
        key, _, value = (part.strip() for part in line.partition(":"))
        if key == "processor":
            threads += 1
        elif key == "model name" and model is None:
            model = value
        elif key == "physical id":
            physical = value
        elif key == "core id":
            core = value
        elif not key:
            if core is not None:
                cores.add((physical, core))
            physical = core = None
    return {"model": model, "cores": len(cores) or threads or None, "threads": threads or None}


def _memory_mb(root: Path, run: Run) -> int | None:
    installed = 0
    for line in (run(["dmidecode", "-t", "17"]) or "").splitlines():
        m = re.match(r"\s*Size:\s*(\d+)\s*(MB|GB|TB)\b", line)
        if m:
            installed += int(m.group(1)) * {"MB": 1, "GB": 1024, "TB": 1024 * 1024}[m.group(2)]
    if installed:
        return installed
    m = re.search(r"MemTotal:\s*(\d+)\s*kB", _read(root / "proc/meminfo") or "")
    return int(m.group(1)) // 1024 if m else None


def _smart_ok(name: str, run: Run) -> bool | None:
    out = run(["smartctl", "-H", "-j", f"/dev/{name}"])
    try:
        passed = json.loads(out or "")["smart_status"]["passed"]
    except (ValueError, KeyError, TypeError):
        return None
    return bool(passed)


def _disks(run: Run) -> list[dict]:
    out = run(["lsblk", "-J", "-b", "-d", "-o", "NAME,SIZE,MODEL,ROTA,RM,TRAN,TYPE"])
    try:
        devices = json.loads(out or "")["blockdevices"]
    except (ValueError, KeyError, TypeError):
        return []
    disks = []
    for d in devices:
        if d.get("type") != "disk" or str(d.get("name", "")).startswith(("loop", "ram", "zram")):
            continue
        disks.append(
            {
                "name": d["name"],
                "size_bytes": _int(d.get("size")),
                "model": (d.get("model") or "").strip() or None,
                "rotational": _bool(d.get("rota")),
                "removable": _bool(d.get("rm")),
                "transport": d.get("tran"),
                "smart_ok": _smart_ok(d["name"], run),
            }
        )
    return disks


def _gpus(run: Run) -> list[dict]:
    gpus = []
    for line in (run(["lspci", "-mm", "-nn"]) or "").splitlines():
        try:
            fields = shlex.split(line)
        except ValueError:
            continue
        if len(fields) < 4 or not re.search(r"\[03[0-9a-f]{2}\]", fields[1]):
            continue  # class 03xx = display controllers
        vendor_id = re.search(r"\[([0-9a-f]{4})\]\s*$", fields[2])
        vendor = PCI_VENDORS.get(vendor_id.group(1) if vendor_id else "")
        vendor = vendor or re.sub(r"\s*\[[0-9a-f]{4}\]\s*$", "", fields[2])
        device = re.sub(r"\s*\[[0-9a-f]{4}\]\s*$", "", fields[3])
        marketing = re.search(r"\[([^\]]+)\]\s*$", device)  # "GP106M [GeForce GTX 1060 Mobile]"
        gpus.append(
            {
                "vendor": vendor,
                "model": marketing.group(1) if marketing else device,
                "vram_mb": None,  # not knowable without the vendor driver
            }
        )
    return gpus


def _wol(name: str, run: Run) -> str:
    m = re.search(r"Supports Wake-on:\s*(\S*)", run(["ethtool", name]) or "")
    return m.group(1) if m else ""


def _nics(root: Path, run: Run) -> list[dict]:
    nics = []
    base = root / "sys/class/net"
    for nic in sorted(base.iterdir()) if base.is_dir() else []:
        if not (nic / "device").exists():
            continue  # lo, bridges, tunnels
        uevent = _read(nic / "device/uevent") or ""
        driver = re.search(r"^DRIVER=(.*)$", uevent, re.M)
        wired = not (nic / "wireless").exists() and not (nic / "phy80211").exists()
        speed = _int(_read(nic / "speed"))
        nics.append(
            {
                "name": nic.name,
                "mac": _mac(_read(nic / "address") or ""),
                "driver": driver.group(1) if driver else None,
                "speed_mbps": speed if speed and speed > 0 else None,
                "wol": _wol(nic.name, run) if wired else "",
                "wired": wired,
            }
        )
    return nics


def _battery(root: Path) -> dict | None:
    base = root / "sys/class/power_supply"
    for supply in sorted(base.iterdir()) if base.is_dir() else []:
        if _read(supply / "type") != "Battery":
            continue
        for kind in ("energy", "charge"):
            full = _int(_read(supply / f"{kind}_full"))
            design = _int(_read(supply / f"{kind}_full_design"))
            if full and design:
                return {"present": True, "health_pct": round(100 * full / design)}
        return {"present": True, "health_pct": None}
    return None


def _firmware(root: Path) -> dict:
    efi = root / "sys/firmware/efi"
    if not efi.is_dir():
        return {"uefi": False, "secure_boot": None}
    try:
        data = (efi / "efivars" / SECURE_BOOT_VAR).read_bytes()
    except OSError:
        return {"uefi": True, "secure_boot": None}
    return {"uefi": True, "secure_boot": len(data) >= 5 and data[4] == 1}


def _boot_mac(root: Path, nics: list[dict]) -> str | None:
    m = re.search(r"(?:^|\s)homelab_mac=(\S+)", _read(root / "proc/cmdline") or "")
    if m and _mac(m.group(1)):
        return _mac(m.group(1))
    return next((n["mac"] for n in nics if n["wired"] and n["mac"]), None)


# --- public -------------------------------------------------------------------------------------


def collect(root: Path, run: Run = run_command) -> dict:
    """All facts as one schema-1 dict (see FACTS.md)."""
    nics = _nics(root, run)
    return {
        "schema": SCHEMA,
        "mac": _boot_mac(root, nics),
        "system": _system(root),
        "cpu": _cpu(root),
        "memory_mb": _memory_mb(root, run),
        "disks": _disks(run),
        "gpus": _gpus(run),
        "nics": nics,
        "battery": _battery(root),
        "firmware": _firmware(root),
    }


def _http_post(url: str, body: bytes) -> int:
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return resp.status
    except urllib.error.HTTPError as e:
        return e.code


def send(
    facts: dict,
    server: str,
    post: Callable[[str, bytes], int] = _http_post,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> bool:
    """POST the facts; retry network errors and 5xx for SEND_FOR_SECONDS, never a 4xx."""
    url = server.rstrip("/") + "/facts"
    body = json.dumps(facts).encode()
    start = clock()
    while True:
        try:
            status = post(url, body)
            if 200 <= status < 300:
                return True
            if 400 <= status < 500:
                print(f"discovery: server rejected the facts (HTTP {status})", file=sys.stderr)
                return False
            problem = f"HTTP {status}"
        except OSError as e:
            problem = str(e)
        if clock() - start >= SEND_FOR_SECONDS:
            print(f"discovery: giving up after {SEND_FOR_SECONDS}s: {problem}", file=sys.stderr)
            return False
        print(f"discovery: {problem}; retrying in {RETRY_EVERY_SECONDS}s", file=sys.stderr)
        sleep(RETRY_EVERY_SECONDS)


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    facts = collect(Path("/"))
    print(json.dumps(facts, indent=2))
    if "--print" in argv:
        return 0
    m = re.search(r"(?:^|\s)homelab_server=(\S+)", _read(Path("/proc/cmdline")) or "")
    if not m:
        print("discovery: no homelab_server= on the kernel command line", file=sys.stderr)
        return 2
    return 0 if send(facts, m.group(1)) else 1


if __name__ == "__main__":
    raise SystemExit(main())
