"""The front page I dag (D6): due and overdue work, rests, the latest done work with Gentag."""

from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister import inputs, plan
from markregister.models import Aktivitet, Dyrkningsomraade, MarkVersion
from tests.helpers import login
from tests.test_drift import LANES, S, points, web  # noqa: F401  (fixture)


def test_front_page_is_i_dag(web):  # noqa: F811
    r = web.get("/", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/idag"
    page = web.get(f"/idag?aar={S}").text
    # PO 2026-12-13 (UI approved): the tab says where you are, no heading
    assert "<title>I dag" in page and 'href="/idag" aria-current="page">I dag</a>' in page
    # the pass planned for 1 April is overdue, with links to drive it and to register it by hand
    # P10: tillage is shown by its kind (the pass uses a harrow), no longer as "Jordbearbejdning"
    assert "Forfaldent" in page and "Harvning" in page
    assert f"/drift?aar={S}#opgave-{web.task}" in page
    assert f"/plan?aar={S}&amp;udfoer={web.task}" in page
    assert "Ingen udførte kørsler" in page


def test_soon_later_rests_and_repeat(web, app_db):  # noqa: F811
    with Session(app_db) as db:
        area = db.scalar(
            select(Dyrkningsomraade.id)
            .join(MarkVersion, MarkVersion.id == Dyrkningsomraade.mark_version_id)
            .where(MarkVersion.saeson == S)
        )
        today = date.today()
        seed = inputs.create(db, inputs.parse_form("froe", "Laureate", "kg"))
        for days in (3, 40):
            day = today + timedelta(days=days)
            work = plan.PlannedWork("saaning", day, input_id=seed.id, dosis_pr_ha=Decimal(150))
            plan.plan_work(db, S, [area], work, None)
        db.commit()
    uuid = "idag-half"
    web.post(
        f"/api/spor/{uuid}/punkter", json={"aktivitet_id": web.task, "punkter": points(LANES[:4])}
    )
    web.post(f"/api/drift/arbejde/{web.task}/udfoer", json={"spor": uuid, "dato": "2026-04-02"})
    with Session(app_db) as db:
        rest = db.scalar(select(Aktivitet).where(Aktivitet.rest_af_id == web.task))
    page = web.get(f"/idag?aar={S}").text
    assert "De næste 14 dage" in page and "Såning" in page and "1 planlagt senere" in page
    assert "rest: 2,40 ha tilbage" in page and f"udfoer={rest.id}" in page
    assert "Senest udført" in page and f"/plan?aar={S}&amp;gentag={web.task}" in page
    plan_page = web.get(f"/plan?aar={S}&gentag={web.task}")
    assert plan_page.status_code == 200
    data = web.get(f"/api/plan/arbejde/{web.task}").json()
    assert data["omraade_ids"] == [area] and data["status"] == "udfoert"


def test_without_fields_the_front_page_goes_to_the_farm(client, user):
    login(client, user)
    r = client.get("/idag", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/bedrift"
