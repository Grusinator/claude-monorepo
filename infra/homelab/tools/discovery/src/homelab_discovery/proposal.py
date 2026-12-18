"""Turn discovery facts into inventory proposals (runs on the PC)."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import yaml

from homelab_discovery.receiver import SCHEMA, normalise_mac

MARKER = "<!-- discovery:rows"
LAPTOP_CHASSIS = {"notebook", "laptop", "portable", "sub notebook", "convertible", "detachable"}
MIN_BATTERY_PCT = 60
MIN_RAM_MB = 4096


@dataclass
class Proposal:
    mac: str
    status: str  # "new" or "known"
    hostname: str
    roles: list[str] = field(default_factory=list)
    install_disk: str | None = None
    warnings: list[str] = field(default_factory=list)
    inventory_yaml: str = ""
    hardware_row: str = ""
    facts: dict = field(default_factory=dict)


def short_cpu(model: str) -> str:
    """'Intel(R) Core(TM) i5-8350U CPU @ 1.70GHz' -> 'Intel Core i5-8350U'."""
    text = re.sub(r"\((R|TM|tm|r)\)", "", model)
    text = re.sub(r"\s+@.*$", "", text)
    text = re.sub(r"\s+CPU\b", "", text)
    return " ".join(text.split())


def human_size(size_bytes: int) -> str:
    """Decimal units as on the label: 256060514304 -> '256 GB', 1000204886016 -> '1.0 TB'."""
    if size_bytes >= 1000**4:
        return f"{size_bytes / 1000**4:.1f} TB"
    return f"{round(size_bytes / 1000**3)} GB"


def load_inventory(inventory_dir: Path) -> dict[str, str]:
    """Return {mac: hostname} for every host in the inventory that has a `mac`."""
    found: dict[str, str] = {}
    for path in sorted(inventory_dir.rglob("*.y*ml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        for name, host_vars in _hosts(data):
            mac = (host_vars or {}).get("mac")
            if mac:
                found[normalise_mac(str(mac))] = name
    return found


def _hosts(group: dict):
    """Yield (name, vars) for every host in an Ansible YAML inventory group tree."""
    for value in group.values():
        if not isinstance(value, dict):
            continue
        yield from (value.get("hosts") or {}).items()
        yield from _hosts(value.get("children") or {})


def propose_all(facts_list: list[dict], known: dict[str, str], today: date) -> list[Proposal]:
    """One proposal per facts object, numbering new hosts without clashes."""
    used = set(known.values())
    proposals = []
    for facts in facts_list:
        if facts.get("schema") != SCHEMA:
            raise ValueError(f"unsupported facts schema {facts.get('schema')!r}")
        mac = normalise_mac(facts["mac"])
        if mac in known:
            proposals.append(Proposal(mac=mac, status="known", hostname=known[mac], facts=facts))
            continue
        hostname = _next_name(_prefix(facts), used)
        used.add(hostname)
        proposals.append(_new_proposal(facts, mac, hostname, today))
    return proposals


def _prefix(facts: dict) -> str:
    chassis = str((facts.get("system") or {}).get("chassis") or "").lower()
    return "lap" if chassis in LAPTOP_CHASSIS else "pc"


def _next_name(prefix: str, used: set[str]) -> str:
    n = 1
    while f"{prefix}{n}" in used:
        n += 1
    return f"{prefix}{n}"


def _nvidia(facts: dict) -> list[dict]:
    return [g for g in facts.get("gpus") or [] if str(g.get("vendor", "")).upper() == "NVIDIA"]


def _pick_install_disk(facts: dict) -> dict | None:
    internal = [
        d
        for d in facts.get("disks") or []
        if not d.get("removable") and d.get("transport") != "usb"
    ]
    if not internal:
        return None
    # Healthy first, then SSD before HDD, then NVMe, then the biggest.
    return min(
        internal,
        key=lambda d: (
            d.get("smart_ok") is False,
            bool(d.get("rotational")),
            d.get("transport") != "nvme",
            -int(d.get("size_bytes") or 0),
        ),
    )


def _boot_nic(facts: dict, mac: str) -> dict | None:
    nics = facts.get("nics") or []
    for nic in nics:
        try:
            if normalise_mac(str(nic.get("mac"))) == mac:
                return nic
        except ValueError:
            continue
    return next((n for n in nics if n.get("wired")), None)


def _warnings(facts: dict, mac: str, disk: dict | None) -> list[str]:
    warnings = []
    if disk is None:
        warnings.append("no internal disk found: set install_disk by hand")
    for d in facts.get("disks") or []:
        if d.get("smart_ok") is False:
            warnings.append(f"disk {d.get('name')} fails its SMART self-check: replace it")
    memory = facts.get("memory_mb") or 0
    if memory < MIN_RAM_MB:
        warnings.append(f"only {memory} MB RAM: below {MIN_RAM_MB} MB, too little for k3s")
    battery = facts.get("battery") or {}
    health = battery.get("health_pct")
    if battery.get("present") and health is not None and health < MIN_BATTERY_PCT:
        warnings.append(f"battery worn ({health}% of design capacity): it will not bridge outages")
    nic = _boot_nic(facts, mac)
    if nic is None or "g" not in str(nic.get("wol") or ""):
        warnings.append(
            "Wake-on-LAN (magic packet) is off or unsupported: enable it in UEFI, "
            "or the power manager cannot wake this node"
        )
    if (facts.get("firmware") or {}).get("secure_boot"):
        warnings.append("Secure Boot is on: turn it off in UEFI before installing")
    return warnings


def _new_proposal(facts: dict, mac: str, hostname: str, today: date) -> Proposal:
    roles = ["worker"] + (["gpu"] if _nvidia(facts) else [])
    disk = _pick_install_disk(facts)
    install_disk = f"/dev/{disk['name']}" if disk else None
    host_vars = {
        "mac": mac,
        "roles": roles,
        "install_disk": install_disk,
        "install_generation": 0,
    }
    inventory = {"all": {"children": {"nodes": {"hosts": {hostname: host_vars}}}}}
    inventory_yaml = (
        f"# {hostname}: proposed by homelab-discovery on {today.isoformat()}.\n"
        "# Set install_generation to 1 (and raise it later) to (re)install this node.\n"
        + yaml.safe_dump(inventory, sort_keys=False, default_flow_style=False)
    )
    return Proposal(
        mac=mac,
        status="new",
        hostname=hostname,
        roles=roles,
        install_disk=install_disk,
        warnings=_warnings(facts, mac, disk),
        inventory_yaml=inventory_yaml,
        hardware_row=_hardware_row(facts, mac, hostname, roles, disk, today),
        facts=facts,
    )


def _hardware_row(
    facts: dict, mac: str, hostname: str, roles: list[str], disk: dict | None, today: date
) -> str:
    system = facts.get("system") or {}
    vendor = str(system.get("vendor") or "").split(",")[0].split(" Co")[0].strip()
    device = " ".join(x for x in (vendor, str(system.get("product") or "")) if x)
    cpu = short_cpu(str((facts.get("cpu") or {}).get("model") or "?"))
    ram = f"{round((facts.get('memory_mb') or 0) / 1024)} GB"
    disk_text = human_size(int(disk["size_bytes"])) if disk else "no disk"
    gpus = _nvidia(facts)
    if gpus:
        gpu_text = ", ".join(
            g["model"].replace("GeForce ", "")
            + (f" {round(g['vram_mb'] / 1024)} GB" if g.get("vram_mb") else "")
            for g in gpus
        )
    else:
        gpu_text = "-"
    nic = _boot_nic(facts, mac)
    speed = (nic or {}).get("speed_mbps")
    network = f"{speed} Mbit" if speed else "?"
    cells = [
        hostname,
        device or "?",
        f"{cpu} / {ram} / {disk_text}",
        gpu_text,
        network,
        ", ".join(roles),
        "?",
        f"discovered {today.isoformat()}",
    ]
    return "| " + " | ".join(c.replace("|", "/") for c in cells) + " |"


def write_proposal(
    proposal: Proposal, inventory_dir: Path, facts_store: Path, hardware_md: Path
) -> list[Path]:
    """Write node file, facts copy and hardware.md row for a new host; return paths written."""
    if proposal.status != "new":
        raise ValueError(f"{proposal.hostname} is already in the inventory")
    node_file = inventory_dir / "nodes" / f"{proposal.hostname}.yaml"
    if node_file.exists():
        raise FileExistsError(node_file)
    lines = hardware_md.read_text(encoding="utf-8").splitlines(keepends=True)
    marker = next((i for i, line in enumerate(lines) if MARKER in line), None)
    if marker is None:
        raise ValueError(f"{hardware_md} has no '{MARKER}' marker line")

    node_file.parent.mkdir(parents=True, exist_ok=True)
    with node_file.open("x", encoding="utf-8", newline="\n") as f:
        f.write(proposal.inventory_yaml)

    facts_store.mkdir(parents=True, exist_ok=True)
    facts_copy = facts_store / f"{proposal.hostname}.json"
    facts_copy.write_text(
        json.dumps(proposal.facts, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n"
    )

    lines.insert(marker, proposal.hardware_row + "\n")
    hardware_md.write_text("".join(lines), encoding="utf-8", newline="\n")
    return [node_file, facts_copy, hardware_md]
