"""Facts about each field from SGAV (V1, V2, V10): soil, peaty lowland, N limit, crop history."""

import json

import httpx
import pytest
from shapely.geometry import mapping
from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister import marker, markfakta
from markregister.adapters import sgav
from markregister.models import MarkFakta
from tests.geofixtures import rect
from tests.helpers import csrf_from, login

S = 2026


def fc(features):
    return {
        "type": "FeatureCollection",
        "features": [
            {"type": "Feature", "properties": p, "geometry": mapping(g)} for p, g in features
        ],
    }


def fake_sgav(request: httpx.Request) -> httpx.Response:
    """A field of 100 x 100 m at rect(0, 0, 100, 100): JB 4 on 60 %, JB 1 on 40 %, peaty
    lowland on a quarter, N limit 15.8 kg/ha, spring barley 2025, winter wheat on 70 % 2024."""
    layer = request.url.params["typeNames"]
    if layer == sgav.SOIL_LAYER:
        body = fc(
            [
                ({"JB_kode": 4, "Jordtype": "Finsandet jord, lerblandet"}, rect(0, 0, 60, 100)),
                ({"JB_kode": 1, "Jordtype": "Grovsandet jord"}, rect(60, 0, 40, 100)),
            ]
        )
    elif layer == sgav.PEAT_LAYER:
        body = fc([({"TOERV_PROC": "6-12"}, rect(0, 0, 50, 50))])
    elif layer == sgav.LIMIT_LAYER:
        body = fc([({"Udledgr": 15.8, "KystvandNa": "Ringkøbing Fjord"}, rect(-10, -10, 120, 120))])
    elif layer == sgav.RETENTION_LAYER:  # 80 % on the west half, 60 % on the east half
        body = fc(
            [({"RetTot": 80.0}, rect(0, 0, 50, 100)), ({"RetTot": 60.0}, rect(50, 0, 50, 100))]
        )
    elif layer == "Marker:Marker_2025":
        body = fc([({"Marknr": "1", "Afgkode": 1, "Afgroede": "Vårbyg"}, rect(0, 0, 100, 100))])
    elif layer == "Marker:Marker_2024":
        body = fc(
            [
                ({"Marknr": "1", "Afgkode": 11, "Afgroede": "Vinterhvede"}, rect(0, 0, 70, 100)),
                ({"Marknr": "1a", "Afgkode": 1, "Afgroede": "Vårbyg"}, rect(70, 0, 30, 100)),
            ]
        )
    else:
        body = fc([])
    return httpx.Response(
        200,
        content=json.dumps(body).encode("cp1252", errors="replace"),
        headers={"content-type": "application/json;charset=ISO-8859-1"},
    )


@pytest.fixture
def fake(monkeypatch):
    monkeypatch.setattr(
        sgav, "client", lambda: httpx.Client(transport=httpx.MockTransport(fake_sgav))
    )


def test_facts_are_laid_on_the_field_and_a_hand_set_jb_stays(db, fake):
    v = marker.create_field(db, S, "1", "Mosen", rect(0, 0, 100, 100), confirm_overlap=True)
    assert markfakta.fetch(db, S) == 1
    f = db.get(MarkFakta, v.id)
    assert [(j["jb"], j["pct"]) for j in f.jordbund] == [(4, 60.0), (1, 40.0)]
    assert (f.dominerende_jb, f.jb_kilde) == (4, markfakta.SOIL_SOURCE)
    assert float(f.lavbund_pct) == 25.0
    assert float(f.retention_pct) == 70.0
    assert (float(f.udledgr_kg_ha), float(f.kvote_kg), f.kystvand) == (
        15.8,
        15.8,
        "Ringkøbing Fjord",
    )
    assert [(h["aar"], h["afgroede"], h["pct"]) for h in f.historik] == [
        (2025, "Vårbyg", 100),
        (2024, "Vinterhvede", 70),
    ]
    (row,) = markfakta.per_field(db, S)
    assert row.forfrugt["afgroede"] == "Vårbyg"
    markfakta.set_jb(db, v.id, 6)
    markfakta.fetch(db, S)
    f = db.get(MarkFakta, v.id)
    db.refresh(f)
    assert (f.dominerende_jb, f.jb_kilde) == (6, "manuel")
    with pytest.raises(markfakta.FactsError, match="mellem 1 og 12"):
        markfakta.set_jb(db, v.id, 13)


def test_field_data_page(client, user, app_db, fake):
    with Session(app_db) as db:
        marker.create_field(db, S, "1", "Mosen", rect(0, 0, 100, 100), confirm_overlap=True)
        db.commit()
    login(client, user)
    page = client.get(f"/bedrift/markdata?saeson={S}")
    assert page.status_code == 200 and "ikke hentet" in page.text
    r = client.post(f"/bedrift/markdata/hent?saeson={S}", data={"csrf_token": csrf_from(page)})
    assert r.status_code == 303 and "fejl" not in r.headers["location"]
    page = client.get(f"/bedrift/markdata?saeson={S}")
    assert "JB 4" in page.text and "15,8 kg N/ha" in page.text and "2025 Vårbyg" in page.text
    assert "16 kg N" in page.text  # the farm's estimate
    with Session(app_db) as db:
        vid = db.scalar(select(MarkFakta.mark_version_id))
    r = client.post(f"/bedrift/markdata/{vid}/jb", data={"csrf_token": csrf_from(page), "jb": "6"})
    assert r.status_code == 303
    assert "rettet i hånden" in client.get(f"/bedrift/markdata?saeson={S}").text
    assert 'href="/bedrift/markdata?saeson=' in client.get(f"/bedrift?aar={S}").text
