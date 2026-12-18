import json
from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures"


def load_fixture(name: str) -> dict:
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


@pytest.fixture
def thinkpad() -> dict:
    return load_fixture("thinkpad_t480")


@pytest.fixture
def gaming() -> dict:
    return load_fixture("gaming_gtx1060")


@pytest.fixture
def inventory_dir(tmp_path: Path) -> Path:
    """A minimal inventory like the real one: bootstrap.yaml + an empty nodes/ folder."""
    inv = tmp_path / "inventory"
    (inv / "nodes").mkdir(parents=True)
    (inv / "bootstrap.yaml").write_text(
        "all:\n  children:\n    bootstrap:\n      hosts:\n"
        "        pi:\n          ansible_host: null\n",
        encoding="utf-8",
    )
    return inv


@pytest.fixture
def hardware_md(tmp_path: Path) -> Path:
    md = tmp_path / "hardware.md"
    md.write_text(
        "# Hardware\n\n"
        "| Name | Device | CPU / RAM / disk | GPU | Network | Role | Idle W | Status |\n"
        "|------|--------|------------------|-----|---------|------|--------|--------|\n"
        "| pi | Raspberry Pi 3 | 1 GB | - | 100 Mbit | bootstrap | 3 | owned |\n"
        "<!-- discovery:rows - the discovery tool inserts new rows above this line -->\n"
        "\nMore text.\n",
        encoding="utf-8",
    )
    return md
