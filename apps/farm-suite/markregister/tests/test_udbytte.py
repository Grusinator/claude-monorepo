"""Yields (V6): from the harvest pass and typed in, at 15 % water, compared with the statistics."""

from datetime import date
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister import afgroeder, marker, plan, striber, udbytte
from markregister.adapters import dst
from markregister.models import Bedrift, Dyrkningsomraade, Mark, StatistikUdbytte
from tests.geofixtures import rect
from tests.helpers import csrf_from, login


def test_yield_at_15_percent_water():
    assert udbytte.at_15(Decimal("5.00"), Decimal("18")) == Decimal("4.82")
    assert udbytte.at_15(Decimal("5.00"), None) is None


def harvested_field(db):
    afgroeder.import_file(db, None)
    v = marker.create_field(
        db, 2026, "3", "Mosen", rect(0, 0, 100, 600), confirm_overlap=True
    )  # 6 ha
    area = db.scalar(select(Dyrkningsomraade.id).where(Dyrkningsomraade.mark_version_id == v.id))
    plan.set_crop(db, 2026, [area], striber.CropInput(1, "Laureate"))  # vårbyg
    plan.plan_work(
        db,
        2026,
        [area],
        plan.PlannedWork(
            "hoest",
            date(2026, 8, 10),
            detaljer={"maengde_t": Decimal(30), "vand_pct": Decimal(18)},
            status="udfoert",
        ),
        None,
    )
    return v.mark_id


def test_history_from_harvest_and_typed_in_with_index(db):
    mark_id = harvested_field(db)
    db.add_all(
        [
            StatistikUdbytte(
                kilde="HST88", omraade="Hele landet", afgroede="Vårbyg", aar=2026, hkg_ha=58
            ),
            StatistikUdbytte(
                kilde="HST77", omraade="Hele landet", afgroede="Vinterhvede", aar=2024, hkg_ha=80
            ),
        ]
    )
    udbytte.add(db, mark_id, 2024, 11, Decimal("8.5"), None, "vejet", None, None)
    farm = db.scalar(select(Bedrift))
    rows = udbytte.history(db, farm)
    assert [(r.aar, r.afgroede, r.t_ha, r.t_ha_15, r.kilde, r.indeks) for r in rows] == [
        (2026, "Vårbyg", Decimal("5.00"), Decimal("4.82"), "høst", 83),
        (2024, "Vinterhvede", Decimal("8.50"), None, "indtastet", 106),
    ]
    udbytte.add(
        db, mark_id, 2024, 11, Decimal("9"), None, "vejet", None, None
    )  # corrected, not doubled
    assert [r.t_ha for r in udbytte.history(db, farm) if r.aar == 2024] == [Decimal("9.00")]
    with pytest.raises(udbytte.YieldError, match="mellem 0 og 200"):
        udbytte.add(db, mark_id, 2023, 11, Decimal("0"), None, "skoen", None, None)


class FakeDst:
    def handler(self, request: httpx.Request) -> httpx.Response:
        body = request.read().decode()
        if request.url.path.endswith("/tableinfo"):
            return httpx.Response(
                200,
                json={
                    "variables": [
                        {
                            "id": "LANDSDEL" if "HST88" in body else "OMRÅDE",
                            "values": [
                                {"id": "000", "text": "Hele landet"},
                                {"id": "082", "text": "Region Midtjylland"},
                            ],
                        },
                        {"id": "AFGRØDE", "values": [{"id": "1", "text": "Vårbyg"}]},
                        {
                            "id": "MÆNGDE4",
                            "values": [
                                {"id": "A", "text": "Areal (1000 hektar)"},
                                {"id": "U", "text": "Gennemsnitsudbytte (hkg pr. hektar)"},
                            ],
                        },
                        {"id": "Tid", "values": [{"id": "2024", "text": "2024"}]},
                    ]
                },
            )
        assert '"values": ["U"]' in body or '"values":["U"]' in body  # only the average yield
        assert body.count('"082"') == 1 and '"000"' not in body  # only the chosen area
        table = "HST77" if "HST77" in body else "HST88"
        year = 2024 if table == "HST77" else 2025
        head = "OMRÅDE;AFGRØDE;MÆNGDE4;TID;INDHOLD\n"
        csv = f"{head}Region Midtjylland;Vårbyg;Gennemsnitsudbytte;{year};61,5\n"
        return httpx.Response(200, content=csv.encode("utf-8"))


def test_statistics_page_and_typed_in_yield(client, user, app_db, monkeypatch):
    monkeypatch.setattr(
        dst, "client", lambda: httpx.Client(transport=httpx.MockTransport(FakeDst().handler))
    )
    with Session(app_db) as db:
        harvested_field(db)
        db.commit()
        mark_id = db.scalar(select(Mark.id))
    login(client, user)
    page = client.get("/bedrift/udbytte")
    assert page.status_code == 200 and "Mark for mark" in page.text and "4,82" in page.text
    assert 'href="/bedrift/udbytte?saeson=2026"' in client.get("/overblik?saeson=2026").text
    csrf = csrf_from(page)
    r = client.post(
        "/bedrift/udbytte/statistik", data={"csrf_token": csrf, "omraade": "Region Midtjylland"}
    )
    assert r.status_code == 303, r.text
    with Session(app_db) as db:
        assert {(s.aar, float(s.hkg_ha)) for s in db.scalars(select(StatistikUdbytte))} == {
            (2024, 61.5),
            (2025, 61.5),
        }
    r = client.post(
        "/bedrift/udbytte",
        data={
            "csrf_token": csrf,
            "mark_id": str(mark_id),
            "aar": "2024",
            "afgroede": "1",
            "t_ha": "6,15",
            "vand": "15",
        },
    )
    assert r.status_code == 303
    page = client.get("/bedrift/udbytte").text
    assert "Region Midtjylland" in page and "<strong>100</strong>" in page  # 6.15 t = 61.5 hkg
    bad = client.post(
        "/bedrift/udbytte",
        data={
            "csrf_token": csrf,
            "mark_id": str(mark_id),
            "aar": "2024",
            "afgroede": "1",
            "t_ha": "mange",
        },
    )
    assert bad.status_code == 422
