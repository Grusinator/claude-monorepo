"""The fællesskema list (O4): areas, hectares with 2 decimals, crop code, catch crop, CSV."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister import indberetning, marker
from markregister.models import Afgroedevalg, Dyrkningsomraade
from tests.geofixtures import rect
from tests.helpers import login
from tests.test_udbyttemodel import setup


def _data(db):
    v = setup(db)  # field 1: 4 ha spring barley in 2027
    area = db.scalar(select(Dyrkningsomraade).where(Dyrkningsomraade.mark_version_id == v.id))
    db.scalar(
        select(Afgroedevalg).where(Afgroedevalg.omraade_id == area.id)
    ).efterafgroede = "Olieræddike"
    marker.create_field(db, 2027, "2", "Engen", rect(200, 0, 100, 123), confirm_overlap=True)
    db.flush()


def test_rows_warnings_and_csv(db):
    _data(db)
    fields = indberetning.rows(db, 2027)
    assert [f.marknr for f in fields] == ["1", "2"]
    a = fields[0].omraader[0]
    assert a.kode == 1 and a.areal_ha == indberetning.ha2(4) and a.efterafgroede == "Olieræddike"
    assert str(fields[1].omraader[0].areal_ha) == "1.23"
    assert indberetning.warnings(fields) == [
        f"Mark 2, {fields[1].omraader[0].navn}: dyrket, men ingen afgrødekode"
    ]
    text = indberetning.as_csv(fields)
    assert text.startswith("\ufeffMarknr;") and ";4,00;ja;1;Vårbyg;Olieræddike" in text
    assert ";1,23;ja;;;" in text


def test_page_and_download(client, user, app_db):
    with Session(app_db) as db:
        _data(db)
        db.commit()
    login(client, user)
    page = client.get("/bedrift/indberetning?saeson=2027").text
    assert "Fællesskema 2027" in page and "uden afgrødekode" in page and "Olieræddike" in page
    r = client.get("/bedrift/indberetning.csv?saeson=2027")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert "faellesskema-2027.csv" in r.headers["content-disposition"]
    assert "Vårbyg" in r.content.decode("utf-8")
