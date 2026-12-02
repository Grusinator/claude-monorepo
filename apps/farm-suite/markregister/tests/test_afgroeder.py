"""T1.1: import of crop codes."""

import pytest
from sqlalchemy import func, select

from markregister import afgroeder, cli
from markregister.models import CROP_GROUPS, Afgroede

HEADER = "kode;navn;gruppe;sektion;kategori;omdrift;grundbetaling;landbrugsareal\n"


def test_bundled_list_is_sgavs_2026_list():
    rows = afgroeder.parse(afgroeder.bundled_csv())
    by_code = {r["kode"]: r for r in rows}
    assert len(rows) == 320
    assert by_code[1]["navn"] == "Vårbyg" and by_code[1]["gruppe"] == "korn"
    assert by_code[31]["navn"] == "Hestebønner" and by_code[31]["gruppe"] == "baelgsaed"
    assert by_code[22]["gruppe"] == "olie"
    assert by_code[256]["navn"] == "Permanent kløvergræs, over 50% kløver/lucerne"
    assert by_code[256]["omdrift"] is False and by_code[1]["omdrift"] is True
    assert {r["gruppe"] for r in rows} <= set(CROP_GROUPS)


def test_import_creates_all_codes_and_is_idempotent(db):
    first = afgroeder.import_file(db, None)
    assert (first.rows, first.created, first.updated) == (320, 320, 0)
    second = afgroeder.import_file(db, None)
    assert (second.created, second.updated) == (0, 320)
    assert db.scalar(select(func.count()).select_from(Afgroede)) == 320
    assert db.get(Afgroede, 1).kilde == "SGAV 2026"


def test_import_updates_changed_names(db):
    afgroeder.import_crops(db, HEADER + "1;Vårbyg;korn;;;ja;ja;ja\n")
    afgroeder.import_crops(db, HEADER + "1;Vårbyg, malt;korn;;;ja;ja;ja\n")
    assert db.get(Afgroede, 1).navn == "Vårbyg, malt"


@pytest.mark.parametrize(
    "line, message",
    [
        ("x;Noget;korn;;;ja;ja;ja", "Linje 3: kode mangler eller er ikke et tal"),
        ("2;Vårhvede;mystik;;;ja;ja;ja", "Linje 3: ukendt gruppe 'mystik'"),
        ("2;;korn;;;ja;ja;ja", "Linje 3: kode 2 mangler navn"),
        ("1;Igen;korn;;;ja;ja;ja", "Linje 3: kode 1 findes allerede på linje 2"),
        ("2;Vårhvede;korn;;;måske;ja;ja", "Linje 3: omdrift skal være ja/nej"),
    ],
)
def test_bad_lines_are_reported_with_line_number_and_nothing_is_saved(db, line, message):
    text = HEADER + "1;Vårbyg;korn;;;ja;ja;ja\n" + line + "\n"
    with pytest.raises(afgroeder.CropImportError, match=message):
        afgroeder.import_crops(db, text)
    assert db.scalar(select(func.count()).select_from(Afgroede)) == 0


def test_missing_columns_are_reported():
    with pytest.raises(afgroeder.CropImportError, match="Linje 1: mangler kolonne"):
        afgroeder.parse("kode;navn\n1;Vårbyg\n")


def test_cli_imports_bundled_list(app_db, monkeypatch, capsys):
    monkeypatch.setattr(cli, "get_engine", lambda: app_db)
    assert cli.main(["import-afgroeder"]) == 0
    assert "320 afgrødekoder importeret" in capsys.readouterr().out


def test_cli_reports_bad_file_and_saves_nothing(app_db, monkeypatch, capsys, tmp_path):
    bad = tmp_path / "koder.csv"
    bad.write_text(
        HEADER + "1;Vårbyg;korn;;;ja;ja;ja\n2;Vårhvede;mystik;;;ja;ja;ja\n", encoding="utf-8"
    )
    monkeypatch.setattr(cli, "get_engine", lambda: app_db)
    assert cli.main(["import-afgroeder", "--fil", str(bad)]) == 1
    err = capsys.readouterr().err
    assert "intet er gemt" in err and "Linje 3" in err
