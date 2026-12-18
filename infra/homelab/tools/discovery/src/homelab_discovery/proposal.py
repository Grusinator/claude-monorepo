"""Turn discovery facts into inventory proposals (runs on the PC)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from pathlib import Path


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
    raise NotImplementedError


def human_size(size_bytes: int) -> str:
    """Decimal units as on the label: 256060514304 -> '256 GB', 1000204886016 -> '1.0 TB'."""
    raise NotImplementedError


def load_inventory(inventory_dir: Path) -> dict[str, str]:
    """Return {mac: hostname} for every host in the inventory that has a `mac`."""
    raise NotImplementedError


def propose_all(facts_list: list[dict], known: dict[str, str], today: date) -> list[Proposal]:
    """One proposal per facts object, numbering new hosts without clashes."""
    raise NotImplementedError


def write_proposal(
    proposal: Proposal, inventory_dir: Path, facts_store: Path, hardware_md: Path
) -> list[Path]:
    """Write node file, facts copy and hardware.md row for a new host; return paths written."""
    raise NotImplementedError
