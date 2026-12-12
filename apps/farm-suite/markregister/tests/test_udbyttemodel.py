"""The yield model (V12): base figure x soil x preceding crop x the field's own years."""

from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister import afgroeder, marker, plan, striber, udbytte, udbyttemodel
from markregister.models import Dyrkningsomraade, MarkFakta, StatistikUdbytte
from tests.geofixtures import rect
from tests.helpers import login


def setup(db, history=None, jb=1):
    afgroeder.import_file(db, None)
    for year, hkg in ((2021, 50), (2022, 60), (2023, 55), (2024, 65), (2025, 70), (2018, 10)):
        db.add(
            StatistikUdbytte(
                kilde="DST", omraade="Hele landet", afgroede="Vårbyg", aar=year, hkg_ha=hkg
            )
        )
    v = marker.create_field(db, 2027, "1", "Mosen", rect(0, 0, 100, 400), confirm_overlap=True)
    area = db.scalar(select(Dyrkningsomraade.id).where(Dyrkningsomraade.mark_version_id == v.id))
    plan.set_crop(db, 2027, [area], striber.CropInput(1, None))  # spring barley
    db.add(
        MarkFakta(mark_version_id=v.id, dominerende_jb=jb, jb_kilde="test", historik=history or [])
    )
    db.flush()
    return v


def test_base_soil_and_preceding_crop(db):
    v = setup(db, [{"aar": 2026, "kode": 22, "afgroede": "Vinterraps", "pct": 100}])
    farm = marker.default_farm(db)
    e = udbyttemodel.estimate(db, farm, v, 2027, 1)
    base, soil, prev, own = e.faktorer
    assert base.vaerdi == 6.0 and "2021–2025" in base.kilde  # 2018 is outside the 5 years
    # spring barley, coarse sand 47 against the columns' mean (47+54+59+66+70+54)/6 = 58.33
    assert soil.vaerdi == pytest.approx(47 / (350 / 6), abs=0.001)
    assert prev.vaerdi == pytest.approx(52 / 47, abs=0.001)  # rape is not cereal
    assert own.vaerdi == 1.0
    assert e.forventet_t_ha == pytest.approx(6.0 * soil.vaerdi * prev.vaerdi, abs=0.02)
    assert e.lav_t_ha < e.forventet_t_ha < e.hoej_t_ha


def test_cereal_before_unknown_soil_and_own_years(db):
    v = setup(db, [{"aar": 2026, "kode": 11, "afgroede": "Vinterhvede", "pct": 100}], jb=None)
    farm = marker.default_farm(db)
    for year, t in ((2024, "7.8"), (2025, "8.4")):  # index 120 both years
        udbytte.add(db, v.mark_id, year, 1, Decimal(t), None, "vejet", None, None)
    e = udbyttemodel.estimate(db, farm, v, 2027, 1)
    _, soil, prev, own = e.faktorer
    assert soil.vaerdi == 1.0 and "mangler" in soil.forklaring
    assert prev.vaerdi == 1.0 and "korn" in prev.forklaring
    assert own.vaerdi == pytest.approx(1 + 0.2 * 2 / 4, abs=0.001)  # drawn halfway to 1


def test_no_statistics(db):
    afgroeder.import_file(db, None)
    v = marker.create_field(db, 2027, "1", None, rect(0, 0, 100, 400), confirm_overlap=True)
    e = udbyttemodel.estimate(db, marker.default_farm(db), v, 2027, 1)
    assert e.forventet_t_ha is None and "statistik" in e.note


def test_page_shows_the_estimate(client, user, app_db):
    with Session(app_db) as db:
        setup(db)
        db.commit()
    login(client, user)
    page = client.get("/bedrift/udbytte?saeson=2027").text
    assert "Forventet udbytte 2027" in page and "Jordtype" in page and "Grundtal" in page
