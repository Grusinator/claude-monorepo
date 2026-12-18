"""Acceptance criterion 3: facts become a reviewed inventory entry and hardware.md row."""

from datetime import date

import pytest
import yaml

from homelab_discovery.proposal import (
    human_size,
    load_inventory,
    propose_all,
    short_cpu,
    write_proposal,
)

TODAY = date(2026, 12, 18)


def test_short_cpu():
    assert short_cpu("Intel(R) Core(TM) i5-8350U CPU @ 1.70GHz") == "Intel Core i5-8350U"
    assert short_cpu("AMD Ryzen 5 3500U with Radeon Vega Mobile Gfx") == (
        "AMD Ryzen 5 3500U with Radeon Vega Mobile Gfx"
    )


@pytest.mark.parametrize(
    ("size", "text"),
    [(256060514304, "256 GB"), (32010928128, "32 GB"), (1000204886016, "1.0 TB")],
)
def test_human_size(size, text):
    assert human_size(size) == text


def test_laptop_without_nvidia_becomes_worker(thinkpad):
    [p] = propose_all([thinkpad], known={}, today=TODAY)

    assert p.status == "new"
    assert p.hostname == "lap1"
    assert p.roles == ["worker"]
    assert p.mac == "8c:16:45:aa:bb:01"


def test_laptop_with_nvidia_gets_gpu_role(gaming):
    [p] = propose_all([gaming], known={}, today=TODAY)

    assert p.roles == ["worker", "gpu"]


def test_install_disk_is_internal_and_never_usb(thinkpad):
    [p] = propose_all([thinkpad], known={}, today=TODAY)

    assert p.install_disk == "/dev/nvme0n1"


def test_install_disk_prefers_ssd_over_bigger_hdd(gaming):
    [p] = propose_all([gaming], known={}, today=TODAY)

    assert p.install_disk == "/dev/nvme0n1"


def test_no_internal_disk_gives_warning_and_no_install_disk(thinkpad):
    thinkpad["disks"] = [d for d in thinkpad["disks"] if d["transport"] == "usb"]
    [p] = propose_all([thinkpad], known={}, today=TODAY)

    assert p.install_disk is None
    assert any("no internal disk" in w for w in p.warnings)


def test_two_new_laptops_get_different_names(thinkpad, gaming):
    proposals = propose_all([thinkpad, gaming], known={}, today=TODAY)

    assert [p.hostname for p in proposals] == ["lap1", "lap2"]


def test_numbering_skips_names_already_in_inventory(thinkpad):
    [p] = propose_all([thinkpad], known={"aa:aa:aa:aa:aa:aa": "lap1"}, today=TODAY)

    assert p.hostname == "lap2"


def test_desktop_chassis_gets_pc_prefix(thinkpad):
    thinkpad["system"]["chassis"] = "Desktop"
    [p] = propose_all([thinkpad], known={}, today=TODAY)

    assert p.hostname == "pc1"


def test_known_mac_is_not_proposed_again(thinkpad):
    [p] = propose_all([thinkpad], known={"8c:16:45:aa:bb:01": "lap7"}, today=TODAY)

    assert p.status == "known"
    assert p.hostname == "lap7"


def test_warnings_for_worn_battery_and_missing_wake_on_lan_and_secure_boot(thinkpad, gaming):
    [t, g] = propose_all([thinkpad, gaming], known={}, today=TODAY)

    assert any("battery" in w and "55%" in w for w in t.warnings)
    assert not any("Wake-on-LAN" in w for w in t.warnings)
    assert any("Wake-on-LAN" in w for w in g.warnings)
    assert any("Secure Boot" in w for w in g.warnings)
    assert not any("battery" in w for w in g.warnings)


def test_failing_disk_and_little_ram_give_warnings(thinkpad):
    thinkpad["disks"][0]["smart_ok"] = False
    thinkpad["memory_mb"] = 2048
    [p] = propose_all([thinkpad], known={}, today=TODAY)

    assert any("nvme0n1" in w and "SMART" in w for w in p.warnings)
    assert any("RAM" in w for w in p.warnings)


def test_unsupported_schema_is_rejected(thinkpad):
    thinkpad["schema"] = 2
    with pytest.raises(ValueError, match="schema"):
        propose_all([thinkpad], known={}, today=TODAY)


def test_inventory_yaml_is_a_valid_ansible_inventory_with_install_off(gaming):
    [p] = propose_all([gaming], known={}, today=TODAY)

    data = yaml.safe_load(p.inventory_yaml)
    host = data["all"]["children"]["nodes"]["hosts"]["lap1"]
    assert host == {
        "mac": "30:9c:23:11:22:33",
        "roles": ["worker", "gpu"],
        "install_disk": "/dev/nvme0n1",
        "install_generation": 0,
    }


def test_hardware_row(gaming):
    [p] = propose_all([gaming], known={}, today=TODAY)

    cells = [c.strip() for c in p.hardware_row.strip().strip("|").split("|")]
    assert cells[0] == "lap1"
    assert "GE62 7RE" in cells[1]
    assert "Intel Core i7-7700HQ" in cells[2] and "16 GB" in cells[2] and "256 GB" in cells[2]
    assert "GTX 1060" in cells[3] and "6 GB" in cells[3]
    assert "1000 Mbit" in cells[4]
    assert cells[5] == "worker, gpu"
    assert cells[7] == "discovered 2026-12-18"
    assert len(cells) == 8


def test_load_inventory_reads_macs_from_node_files(inventory_dir):
    (inventory_dir / "nodes" / "lap3.yaml").write_text(
        "all:\n  children:\n    nodes:\n      hosts:\n        lap3:\n"
        "          mac: '8c:16:45:aa:bb:01'\n          roles: [worker]\n",
        encoding="utf-8",
    )

    assert load_inventory(inventory_dir) == {"8c:16:45:aa:bb:01": "lap3"}


def test_write_proposal_creates_node_file_facts_copy_and_table_row(
    tmp_path, inventory_dir, hardware_md, thinkpad
):
    facts_store = tmp_path / "facts"
    [p] = propose_all([thinkpad], known={}, today=TODAY)

    written = write_proposal(p, inventory_dir, facts_store, hardware_md)

    node_file = inventory_dir / "nodes" / "lap1.yaml"
    assert node_file in written and node_file.read_text(encoding="utf-8") == p.inventory_yaml
    assert load_inventory(inventory_dir) == {"8c:16:45:aa:bb:01": "lap1"}
    assert (facts_store / "lap1.json").exists()

    lines = hardware_md.read_text(encoding="utf-8").splitlines()
    marker = next(i for i, line in enumerate(lines) if "discovery:rows" in line)
    assert lines[marker - 1] == p.hardware_row
    assert lines[marker - 2].startswith("| pi |")
    assert lines[-1] == "More text."


def test_write_proposal_refuses_to_overwrite_existing_node_file(
    tmp_path, inventory_dir, hardware_md, thinkpad
):
    (inventory_dir / "nodes" / "lap1.yaml").write_text("hand-edited\n", encoding="utf-8")
    [p] = propose_all([thinkpad], known={}, today=TODAY)

    with pytest.raises(FileExistsError):
        write_proposal(p, inventory_dir, tmp_path / "facts", hardware_md)
    assert (inventory_dir / "nodes" / "lap1.yaml").read_text(encoding="utf-8") == "hand-edited\n"
