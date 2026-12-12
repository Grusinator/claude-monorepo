"""S3: the year wheel as swimlanes: the season's work along time, per field or per machine."""

from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy.orm import Session

from markregister import aktiviteter, maskiner, plan, saasaed, striber, svoemmebaner
from tests.helpers import login
from tests.test_saaning_saasaed import open_page  # noqa: F401 - the fixture
from tests.test_skabeloner import MAIZE, S, setup
from tests.test_soegeliste import browser  # noqa: F401 - the fixture

DAYS = 457  # 1 August 2026 to 31 October 2027


def pct(day):
    return (day - date(2026, 8, 1)).days / DAYS * 100


@pytest.fixture
def areas(db):
    return setup(db)


def work(db, areas, type_, day, end=None, **kw):
    made = plan.plan_work(db, S, areas, plan.PlannedWork(type_, day, dato_til=end, **kw), None)
    db.flush()
    return made


def test_a_lane_per_field_with_periods_and_single_days(areas, db):
    work(db, areas, "valsning", date(2027, 4, 1), date(2027, 4, 30))
    (one,) = work(db, areas[:1], "hoest", date(2027, 9, 1))
    c = svoemmebaner.chart(db, S, "marker")
    assert len(c.maaneder) == 15 and c.maaneder[0].navn == "aug" and c.maaneder[-1].navn == "okt"
    assert [r.titel for r in c.raekker] == ["Mark 3", "Mark 4"]
    rolled, harvest = c.raekker[0].maerker
    assert rolled.left == pytest.approx(pct(date(2027, 4, 1)), abs=0.01)
    assert rolled.width == pytest.approx(30 / DAYS * 100, abs=0.01)
    assert harvest.id == one.id and harvest.left == pytest.approx(pct(date(2027, 9, 1)), abs=0.01)
    assert harvest.href == f"/plan?aar={S}&vis={one.id}"
    for part in ("Høst", "Mark 3", "01.09.2027", "Ingen maskine", "Planlagt"):
        assert part in harvest.tekst


def test_marks_at_the_same_time_get_a_lane_each(areas, db):
    for _ in range(2):
        work(db, areas[:1], "valsning", date(2027, 4, 1), date(2027, 4, 30))
    work(db, areas[:1], "valsning", date(2027, 6, 1))
    row = svoemmebaner.chart(db, S, "marker").raekker[0]
    assert [m.bane for m in row.maerker] == [0, 1, 0] and row.baner == 2


def test_the_crop_stands_from_sowing_to_harvest(areas, db):
    seed = saasaed.create(db, saasaed.parse_form(db, "", str(MAIZE), "Ambition", "", ""))
    plan.set_crop(db, S, areas, striber.CropInput(MAIZE, None, "Olieræddike"))
    (band, catch) = svoemmebaner.chart(db, S, "marker").raekker[0].baand
    assert band.navn == "Majs til modenhed" and band.skoen  # neither sowing nor harvest is planned
    assert catch.navn == "Olieræddike" and catch.left >= band.left + band.width - 0.01
    work(db, areas[:1], "saaning", date(2027, 4, 25), input_id=seed.id, dosis_pr_ha=Decimal(25))
    work(db, areas[:1], "hoest", date(2027, 10, 1), date(2027, 10, 10))
    band = svoemmebaner.chart(db, S, "marker").raekker[0].baand[0]
    assert not band.skoen and band.left == pytest.approx(pct(date(2027, 4, 25)), abs=0.01)
    assert band.left + band.width == pytest.approx(pct(date(2027, 10, 11)), abs=0.01)


def test_a_lane_per_machine_with_its_hours(areas, db):
    m = maskiner.create(db, maskiner.parse_form("Tromle", "tromle", "4", hastighed="10"))
    idle = maskiner.create(db, maskiner.parse_form("Strigle", "strigle"))
    work(db, areas, "valsning", date(2027, 4, 1), redskab_id=m.id)  # 8 ha at 3 ha per hour
    work(db, areas[:1], "hoest", date(2027, 9, 1))
    c = svoemmebaner.chart(db, S, "maskiner")
    assert [r.titel for r in c.raekker] == ["Tromle", "Uden maskine"]
    assert c.raekker[0].undertekst == "2,7 timer" and len(c.raekker[0].maerker) == 2
    assert {x.kort for x in c.raekker[0].maerker} == {"3", "4"}  # the fields
    assert c.ubrugte == [idle.navn]


def test_hours_are_not_guessed_when_the_width_is_missing(areas, db):
    m = maskiner.create(db, maskiner.parse_form("Vandkanon", "vandingsmaskine"))
    work(db, areas[:1], "vanding", date(2027, 6, 1), redskab_id=m.id)
    assert "bredde og hastighed" in svoemmebaner.chart(db, S, "maskiner").raekker[0].undertekst


def test_done_cancelled_and_outside_the_period(areas, db):
    (done,) = work(db, areas[:1], "valsning", date(2026, 11, 1), status="udfoert")
    (gone,) = work(db, areas[:1], "valsning", date(2026, 11, 2), status="udfoert")
    aktiviteter.cancel(db, gone.id, "fejl", None)
    work(db, areas[:1], "valsning", date(2027, 11, 20))
    c = svoemmebaner.chart(db, S, "marker")
    (mark,) = c.raekker[0].maerker
    assert mark.id == done.id and mark.udfoert and "Udført" in mark.tekst
    assert mark.kort.startswith("✓") and c.udenfor == 1


def test_the_page(client, user, app_db):
    login(client, user)
    empty = client.get(f"/bedrift/aarshjul?saeson={S}").text
    assert "Ingen marker i 2027" in empty
    with Session(app_db) as db:
        areas = setup(db)
        db.commit()
        assert "Brug skabelon" in client.get(f"/bedrift/aarshjul?saeson={S}").text  # what to do
        work(db, areas, "valsning", date(2027, 4, 1), date(2027, 4, 30))
        db.commit()
    page = client.get(f"/bedrift/aarshjul?saeson={S}").text
    assert page.count('class="bane-maerke') == 2 and "Frister" in page
    assert "Tromling" in page and "style=" not in page
    page = client.get(f"/bedrift/aarshjul?saeson={S}&vis=maskiner").text
    assert "Uden maskine" in page


@pytest.fixture
def web(client, user):
    login(client, user)
    return client


@pytest.mark.parametrize("width", [390, 1280])
def test_in_the_browser(open_page, web, app_db, width):  # noqa: F811
    with Session(app_db) as db:
        areas = setup(db)
        work(db, areas, "valsning", date(2027, 4, 1), date(2027, 4, 30))
        pass_id = work(db, areas[:1], "hoest", date(2027, 9, 1))[0].id
        db.commit()
    page = open_page(f"/bedrift/aarshjul?saeson={S}", viewport={"width": width, "height": 800})
    assert not page.evaluate("document.documentElement.scrollWidth > window.innerWidth")
    box = page.locator(".baner")
    name = page.locator(".bane-navn").first
    before = name.bounding_box()["x"]
    box.evaluate("e => { e.scrollLeft = 300; }")
    assert abs(name.bounding_box()["x"] - before) < 1  # the names stay
    mark = page.locator(f'.bane-maerke[data-id="{pass_id}"]')
    mark.click()
    info = page.locator("#bane-info")
    assert "Høst" in info.inner_text() and "Mark 3" in info.inner_text()
    assert info.locator("a").get_attribute("href") == f"/plan?aar={S}&vis={pass_id}"
    page.locator(".bane-maerke").first.focus()
    assert "Tromling" in info.inner_text() and not page.errors
