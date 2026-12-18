"""The `propose` command: dry run by default, --write to write files."""

import json

from homelab_discovery.cli import main


def _facts_dir(tmp_path, *facts):
    d = tmp_path / "incoming"
    d.mkdir()
    for f in facts:
        (d / (f["mac"].lower().replace(":", "-") + ".json")).write_text(json.dumps(f), "utf-8")
    return d


def test_dry_run_prints_proposal_and_writes_nothing(
    tmp_path, inventory_dir, hardware_md, gaming, capsys
):
    before = hardware_md.read_text(encoding="utf-8")
    code = main(
        [
            "propose",
            "--facts",
            str(_facts_dir(tmp_path, gaming)),
            "--inventory",
            str(inventory_dir),
            "--hardware-md",
            str(hardware_md),
        ]
    )

    out = capsys.readouterr().out
    assert code == 0
    assert "lap1" in out and "worker, gpu" in out and "Wake-on-LAN" in out
    assert list((inventory_dir / "nodes").iterdir()) == []
    assert hardware_md.read_text(encoding="utf-8") == before


def test_write_creates_files_and_second_run_reports_known(
    tmp_path, inventory_dir, hardware_md, gaming, capsys
):
    facts = _facts_dir(tmp_path, gaming)
    args = [
        "propose",
        "--facts",
        str(facts),
        "--inventory",
        str(inventory_dir),
        "--hardware-md",
        str(hardware_md),
        "--facts-store",
        str(tmp_path / "store"),
        "--write",
    ]

    assert main(args) == 0
    assert (inventory_dir / "nodes" / "lap1.yaml").exists()

    capsys.readouterr()
    assert main(args) == 0
    assert "known" in capsys.readouterr().out
    assert sorted(p.name for p in (inventory_dir / "nodes").iterdir()) == ["lap1.yaml"]


def test_bad_facts_file_gives_error_exit_code(tmp_path, inventory_dir, hardware_md, capsys):
    d = tmp_path / "incoming"
    d.mkdir()
    (d / "broken.json").write_text("{not json", encoding="utf-8")

    code = main(
        [
            "propose",
            "--facts",
            str(d),
            "--inventory",
            str(inventory_dir),
            "--hardware-md",
            str(hardware_md),
        ]
    )

    assert code == 1
    assert "broken.json" in capsys.readouterr().err
