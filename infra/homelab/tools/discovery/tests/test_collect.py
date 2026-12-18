"""The facts collector that runs inside the discovery image (acceptance criterion 2).

It reads /sys and /proc under a root folder and runs a few tools (lsblk, smartctl, lspci,
ethtool, dmidecode); here the root is a fake tree and the tools return captured output.
"""

import json
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from homelab_discovery.collect import collect, send
from homelab_discovery.proposal import propose_all
from homelab_discovery.receiver import store_facts

LSBLK = json.dumps(
    {
        "blockdevices": [
            {"name": "loop0", "size": 1048576, "model": None, "rota": False, "rm": False,
             "tran": None, "type": "loop"},
            {"name": "sda", "size": 1000204886016, "model": "HGST HTS721010A9", "rota": True,
             "rm": False, "tran": "sata", "type": "disk"},
            {"name": "nvme0n1", "size": "256060514304", "model": "TOSHIBA THNSN5256GPUK",
             "rota": "0", "rm": "0", "tran": "nvme", "type": "disk"},
            {"name": "sdb", "size": 32010928128, "model": "Ultra", "rota": False, "rm": True,
             "tran": "usb", "type": "disk"},
            {"name": "sr0", "size": 1073741312, "model": "DVD", "rota": True, "rm": True,
             "tran": "sata", "type": "rom"},
        ]
    }
)  # fmt: skip

LSPCI = """\
00:02.0 "VGA compatible controller [0300]" "Intel Corporation [8086]" "HD Graphics 630 [591b]" -r04 "Micro-Star International Co., Ltd. [MSI] [1462]" "Device [115a]"
01:00.0 "VGA compatible controller [0300]" "NVIDIA Corporation [10de]" "GP106M [GeForce GTX 1060 Mobile] [1c20]" -ra1 "Micro-Star International Co., Ltd. [MSI] [1462]" "Device [115a]"
02:00.0 "Ethernet controller [0200]" "Qualcomm Atheros [1969]" "Killer E2400 Gigabit Ethernet Controller [e0a1]" -r10 "Micro-Star International Co., Ltd. [MSI] [1462]" "Device [115a]"
"""  # noqa: E501

ETHTOOL = """\
Settings for enp3s0:
\tSupported ports: [ TP ]
\tSpeed: 1000Mb/s
\tSupports Wake-on: pg
\tWake-on: d
\tLink detected: yes
"""

DMIDECODE_MEMORY = """\
# dmidecode 3.6
Handle 0x003D, DMI type 17, 40 bytes
Memory Device
\tTotal Width: 64 bits
\tSize: 8 GB
\tLocator: ChannelA-DIMM0

Handle 0x003E, DMI type 17, 40 bytes
Memory Device
\tSize: No Module Installed

Handle 0x003F, DMI type 17, 40 bytes
Memory Device
\tSize: 8192 MB
"""

CPUINFO = "".join(
    f"processor\t: {i}\nmodel name\t: Intel(R) Core(TM) i7-7700HQ CPU @ 2.80GHz\n"
    f"physical id\t: 0\ncore id\t\t: {i % 4}\n\n"
    for i in range(8)
)


def _write(root: Path, rel: str, content: str | bytes) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, bytes):
        path.write_bytes(content)
    else:
        path.write_text(content, encoding="utf-8")


@pytest.fixture
def root(tmp_path: Path) -> Path:
    """A fake / for an MSI GE62 7RE gaming laptop."""
    r = tmp_path / "root"
    dmi = "sys/class/dmi/id"
    _write(r, f"{dmi}/sys_vendor", "Micro-Star International Co., Ltd.\n")
    _write(r, f"{dmi}/product_name", "GE62 7RE\n")
    _write(r, f"{dmi}/product_serial", "K1701N0012345\n")
    _write(r, f"{dmi}/chassis_type", "10\n")
    _write(r, "proc/cpuinfo", CPUINFO)
    _write(r, "proc/meminfo", "MemTotal:       16303412 kB\nMemFree:  100 kB\n")
    _write(r, "proc/cmdline", "ip=dhcp homelab_mac=30:9C:23:11:22:33 homelab_server=http://x\n")
    # wired NIC, Wi-Fi NIC, loopback (no device -> ignored)
    _write(r, "sys/class/net/enp3s0/address", "30:9c:23:11:22:33\n")
    _write(r, "sys/class/net/enp3s0/speed", "1000\n")
    _write(r, "sys/class/net/enp3s0/device/uevent", "DRIVER=alx\nPCI_ID=1969:E0A1\n")
    _write(r, "sys/class/net/wlp2s0/address", "9c:b6:d0:00:00:01\n")
    _write(r, "sys/class/net/wlp2s0/device/uevent", "DRIVER=ath10k_pci\n")
    (r / "sys/class/net/wlp2s0/wireless").mkdir(parents=True)
    _write(r, "sys/class/net/lo/address", "00:00:00:00:00:00\n")
    # battery at 82 % of design capacity; the AC adapter is not a battery
    _write(r, "sys/class/power_supply/AC/type", "Mains\n")
    _write(r, "sys/class/power_supply/BAT1/type", "Battery\n")
    _write(r, "sys/class/power_supply/BAT1/energy_full", "41000000\n")
    _write(r, "sys/class/power_supply/BAT1/energy_full_design", "50000000\n")
    # UEFI with Secure Boot on (4 attribute bytes, then the value)
    _write(
        r,
        "sys/firmware/efi/efivars/SecureBoot-8be4df61-93ca-11d2-aa0d-00e098032b8c",
        b"\x06\x00\x00\x00\x01",
    )
    return r


def fake_run(outputs: dict[str, str | None]):
    """Return a `run` that answers by command name; unknown commands fail (None)."""
    calls = []

    def run(cmd: list[str]) -> str | None:
        calls.append(cmd)
        key = cmd[0] if cmd[0] != "smartctl" else f"smartctl {cmd[-1]}"
        return outputs.get(key)

    run.calls = calls
    return run


@pytest.fixture
def run():
    return fake_run(
        {
            "lsblk": LSBLK,
            "lspci": LSPCI,
            "ethtool": ETHTOOL,
            "dmidecode": DMIDECODE_MEMORY,
            "smartctl /dev/sda": json.dumps({"smart_status": {"passed": True}}),
            "smartctl /dev/nvme0n1": json.dumps({"smart_status": {"passed": False}}),
        }
    )


def test_system_cpu_memory(root, run):
    facts = collect(root, run)

    assert facts["schema"] == 1
    assert facts["mac"] == "30:9c:23:11:22:33"
    assert facts["system"] == {
        "vendor": "Micro-Star International Co., Ltd.",
        "product": "GE62 7RE",
        "serial": "K1701N0012345",
        "chassis": "Notebook",
    }
    assert facts["cpu"] == {
        "model": "Intel(R) Core(TM) i7-7700HQ CPU @ 2.80GHz",
        "cores": 4,
        "threads": 8,
    }
    assert facts["memory_mb"] == 16384  # installed modules, not MemTotal


def test_memory_falls_back_to_meminfo_without_dmidecode(root):
    facts = collect(root, fake_run({}))

    assert facts["memory_mb"] == 15921  # 16303412 kB


def test_disks_skip_loop_and_cdrom_and_record_health(root, run):
    disks = {d["name"]: d for d in collect(root, run)["disks"]}

    assert set(disks) == {"sda", "nvme0n1", "sdb"}
    assert disks["sda"] == {
        "name": "sda",
        "size_bytes": 1000204886016,
        "model": "HGST HTS721010A9",
        "rotational": True,
        "removable": False,
        "transport": "sata",
        "smart_ok": True,
    }
    assert disks["nvme0n1"]["size_bytes"] == 256060514304
    assert disks["nvme0n1"]["rotational"] is False
    assert disks["nvme0n1"]["smart_ok"] is False
    assert disks["sdb"]["removable"] is True
    assert disks["sdb"]["smart_ok"] is None  # smartctl gave nothing


def test_smartctl_is_only_run_read_only(root, run):
    collect(root, run)

    smart = [c for c in run.calls if c[0] == "smartctl"]
    assert smart and all(c[1:3] == ["-H", "-j"] for c in smart)


def test_gpus(root, run):
    assert collect(root, run)["gpus"] == [
        {"vendor": "Intel", "model": "HD Graphics 630", "vram_mb": None},
        {"vendor": "NVIDIA", "model": "GeForce GTX 1060 Mobile", "vram_mb": None},
    ]


def test_nics(root, run):
    nics = {n["name"]: n for n in collect(root, run)["nics"]}

    assert set(nics) == {"enp3s0", "wlp2s0"}
    assert nics["enp3s0"] == {
        "name": "enp3s0",
        "mac": "30:9c:23:11:22:33",
        "driver": "alx",
        "speed_mbps": 1000,
        "wol": "pg",
        "wired": True,
    }
    assert nics["wlp2s0"]["wired"] is False
    assert nics["wlp2s0"]["speed_mbps"] is None


def test_battery_and_firmware(root, run):
    facts = collect(root, run)

    assert facts["battery"] == {"present": True, "health_pct": 82}
    assert facts["firmware"] == {"uefi": True, "secure_boot": True}


def test_desktop_without_battery_or_uefi(root, run):
    _write(root, "sys/class/dmi/id/chassis_type", "3\n")
    for f in (root / "sys/class/power_supply/BAT1").iterdir():
        f.unlink()
    (root / "sys/class/power_supply/BAT1").rmdir()
    efi = root / "sys/firmware/efi/efivars"
    next(efi.iterdir()).unlink()
    efi.rmdir()
    (root / "sys/firmware/efi").rmdir()

    facts = collect(root, run)

    assert facts["system"]["chassis"] == "Desktop"
    assert facts["battery"] is None
    assert facts["firmware"] == {"uefi": False, "secure_boot": None}


def test_mac_falls_back_to_first_wired_nic_without_cmdline(root, run):
    _write(root, "proc/cmdline", "ip=dhcp\n")

    assert collect(root, run)["mac"] == "30:9c:23:11:22:33"


def test_collected_facts_are_accepted_by_receiver_and_proposal(root, run, tmp_path):
    facts = collect(root, run)

    stored = store_facts(json.dumps(facts).encode(), tmp_path / "facts", datetime.now(UTC))
    [p] = propose_all([json.loads(stored.read_text(encoding="utf-8"))], {}, date(2026, 12, 18))
    assert p.hostname == "lap1"
    assert p.roles == ["worker", "gpu"]
    assert p.install_disk == "/dev/sda"  # the NVMe fails SMART, so the healthy HDD is chosen
    assert any("nvme0n1" in w and "SMART" in w for w in p.warnings)


# --- sending, with retries for at most 5 minutes ---------------------------------------------


class FakeClock:
    def __init__(self):
        self.t = 0.0

    def now(self) -> float:
        return self.t

    def sleep(self, seconds: float) -> None:
        self.t += seconds


def test_send_retries_until_the_server_answers():
    clock = FakeClock()
    answers = iter([OSError("refused"), OSError("refused"), 201])
    posted = []

    def post(url, body):
        posted.append(url)
        a = next(answers)
        if isinstance(a, Exception):
            raise a
        return a

    assert send({"schema": 1}, "http://pi", post=post, sleep=clock.sleep, clock=clock.now)
    assert posted == ["http://pi/facts"] * 3


def test_send_gives_up_after_five_minutes():
    clock = FakeClock()

    def post(url, body):
        raise OSError("no route to host")

    assert not send({"schema": 1}, "http://pi", post=post, sleep=clock.sleep, clock=clock.now)
    assert 300 <= clock.t <= 330


def test_send_does_not_retry_a_rejected_report():
    clock = FakeClock()
    calls = []

    def post(url, body):
        calls.append(url)
        return 400

    assert not send({"schema": 1}, "http://pi", post=post, sleep=clock.sleep, clock=clock.now)
    assert len(calls) == 1
