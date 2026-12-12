"""S1: the farm picks its machines from a list of common ones; they are then its own."""

from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister import maskiner
from markregister.models import AuditLog, Maskine
from tests.helpers import csrf_from, login


def test_only_the_chosen_machines_are_added_and_can_be_changed(db):
    made = maskiner.add_standard(db, ["saamaskine-3", "strigle-12"])
    assert [(m.kategori, m.arbejdsbredde_m) for m in made] == [
        ("saamaskine", Decimal(3)),
        ("strigle", Decimal(12)),
    ]
    assert all(m.hastighed_kmt and m.pris_kr_time is None for m in made)
    assert len(maskiner.active(db)) == 2
    maskiner.update(db, made[0].id, maskiner.parse_form("Nordsten 3 m", "saamaskine", "3", "3"))
    assert made[0].navn == "Nordsten 3 m"


def test_a_standard_machine_is_not_added_twice(db):
    (drill,) = maskiner.add_standard(db, ["saamaskine-3"])
    maskiner.update(db, drill.id, maskiner.parse_form("Nordsten", "saamaskine", "3"))
    assert maskiner.owned_standard(db) == {"saamaskine-3"}  # also under another name
    with pytest.raises(maskiner.MachineError, match="allerede"):
        maskiner.add_standard(db, ["strigle-12", "saamaskine-3"])
    maskiner.remove(db, drill.id)
    assert maskiner.owned_standard(db) == set()
    # one typed in by hand under the same name counts too
    name = maskiner.STANDARD["strigle-12"].navn
    maskiner.create(db, maskiner.parse_form(name, "strigle", "12"))
    assert maskiner.owned_standard(db) == {"strigle-12"}


def test_unknown_or_no_choice_is_refused(db):
    for keys in ([], ["rumskib"]):
        with pytest.raises(maskiner.MachineError, match="Vælg"):
            maskiner.add_standard(db, keys)


def test_the_list_has_the_farms_machines(db):
    kinds = {s.kategori for s in maskiner.STANDARD.values() if s.forvalgt}
    assert kinds == {
        "saamaskine", "strigle", "plov", "goedningsspreder", "vandingsmaskine", "mejetaersker",
    }  # fmt: skip
    (water,) = maskiner.add_standard(db, ["vandingsmaskine"])
    assert maskiner.KIND_LABELS[water.kategori] == "Vandingsmaskine"


def test_the_page(client, user, app_db):
    login(client, user)
    page = client.get("/maskiner")
    assert "Tilføj standardmaskiner" in page.text and "Dronningborg 1250" in page.text
    token = csrf_from(page)
    r = client.post(
        "/maskiner/standard", data={"csrf_token": token, "valg": ["plov-4", "strigle-12"]}
    )
    assert r.status_code == 303
    with Session(app_db) as db:
        assert {m.standard for m in db.scalars(select(Maskine))} == {"plov-4", "strigle-12"}
        assert db.scalar(select(AuditLog).where(AuditLog.handling == "maskiner_tilfoejet"))
    page = client.get("/maskiner").text
    assert 'value="plov-4"' not in page and 'value="saamaskine-3"' in page
    again = client.post("/maskiner/standard", data={"csrf_token": token, "valg": ["plov-4"]})
    assert again.status_code == 422 and "allerede" in again.text
