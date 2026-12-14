"""P17 (PO 2026-12-14): the irrigation plan.

- Each irrigated area gets a planned irrigation pass for each expected irrigation in Driftsplan:
  the norm's number, on the median days of DMI's past seasons, else spread over the template's
  irrigation window.
- While the season runs, the balance and DMI's forecast move them; done irrigation and the user's
  own passes count and are left alone.
- One irrigator: irrigations that overlap are queued (hours a day).
- Afgrødeplan shows the number; "I dag" tells of moves; DMI's weather on Vanding recomputes it;
  every morning in the season it runs by itself.
"""

from datetime import date, datetime, timedelta
from decimal import Decimal as D

import pytest
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from markregister import antagelser as A
from markregister import kvaelstof, proces, skabeloner, vanding, vandingsbehov, vandingsplan, vejr
from markregister.models import Aktivitet, Dyrkningsomraade, Vanding
from tests.helpers import area_of, csrf_from, login
from tests.test_afgroedeplan_p16 import PAST, TODAY, cell_of, weather
from tests.test_udbyttemodel import setup


def irrigated(db, jb=1):
    v = setup(db, jb=jb)  # 4 ha spring barley on coarse sand
    v.mark.kan_vandes = True
    area = area_of(db, v)
    db.get(Dyrkningsomraade, area).vandes = True
    db.flush()
    return v, area


def plan_passes(db, area=None):
    q = (
        select(Aktivitet)
        .where(Aktivitet.type == "vanding", Aktivitet.slettet.is_(None))
        .order_by(Aktivitet.dato)
    )
    return [a for a in db.scalars(q) if area is None or area in {o.id for o in _areas(db, a)}]


def _areas(db, a):
    from markregister.models import AktivitetOmraade

    q = select(AktivitetOmraade).where(AktivitetOmraade.aktivitet_id == a.id)
    return [db.get(Dyrkningsomraade, x.omraade_id) for x in db.scalars(q)]


def test_dates_follow_dmis_past_seasons_else_the_templates_window(db):
    v, area = irrigated(db)
    norm_n = 3  # the fallback: 100 mm / 30 mm = 3.3
    (it1, it2, it3) = vandingsplan.wanted(db, 2027, TODAY)
    window = skabeloner.period(
        next(s for s in skabeloner.for_crop(db, 1)[0].trin if s.type == "vanding"), 2027
    )
    assert [i.oensket for i in (it1, it2, it3)] == vandingsplan.spread(norm_n, *window)
    assert all(window[0] <= i.dato <= window[1] for i in (it1, it2, it3))
    # with DMI's history: the k'th irrigation on the median day of the past seasons
    cell = cell_of(db, v)
    weather(db, cell)
    items = vandingsplan.wanted(db, 2027, TODAY)
    a = A.of(db)
    taw = float(a.AWC_MM_PER_DM[kvaelstof.column(1)] * a.ROOT_DM["vaarsaed"])
    et = {vanding.window(2020)[0] + timedelta(days=i): 3.0 for i in range(183)}
    start = vanding.window(2020)[0]
    days = vandingsbehov.irrigation_days(et, {}, "vaarsaed", taw, taw * a.IRRIGATION_THRESHOLD,
                                         30, start, vanding.window(2020)[1])  # fmt: skip
    norm = vandingsbehov.norm(db, cell, "vaarsaed", taw, 2027, a, today=TODAY)
    assert len(items) == round(norm.gange) == len(days)  # the same every year
    expected = [vanding.window(2027)[0] + (d - start) for d, _ in days]
    assert [i.oensket for i in items] == expected


def test_driftsplan_gets_one_pass_per_irrigation_and_a_second_run_changes_nothing(db):
    v, area = irrigated(db)
    weather(db, cell_of(db, v))
    r = vandingsplan.sync(db, 2027, None, TODAY)
    passes = plan_passes(db, area)
    assert r.oprettet == len(passes) == len(r.vandinger) > 0
    assert all(p.status == "planlagt" and p.vandingsplan_dato == p.dato for p in passes)
    assert all("30 mm (vandingsplan)" in p.note for p in passes)
    assert vandingsplan.counts(db, 2027) == {area: len(passes)}
    again = vandingsplan.sync(db, 2027, None, TODAY)
    assert (again.oprettet, again.flyttet, again.fjernet) == (0, 0, 0)
    # the area is no longer irrigated: the plan's passes go
    db.get(Dyrkningsomraade, area).vandes = False
    gone = vandingsplan.sync(db, 2027, None, TODAY)
    assert gone.fjernet == len(passes) and plan_passes(db, area) == []


def test_done_irrigation_and_the_users_own_passes_count_and_stay(db):
    v, area = irrigated(db)
    weather(db, cell_of(db, v))
    vandingsplan.sync(db, 2027, None, TODAY)
    n = len(plan_passes(db, area))
    first, *_ = plan_passes(db, area)
    first.dato, first.dato_til = first.dato + timedelta(days=3), None  # moved by hand: the user's
    moved_to = first.dato
    r = vandingsplan.sync(db, 2027, None, TODAY)
    passes = plan_passes(db, area)
    assert len(passes) == n and (r.oprettet, r.flyttet, r.fjernet) == (0, 0, 0)  # it counts
    assert any(p.id == first.id and p.dato == moved_to for p in passes)
    # irrigation registered on Vanding counts too
    db.add(Vanding(mark_id=v.mark_id, dato=date(2027, 5, 2), mm=D(30)))
    db.flush()
    vandingsplan.sync(db, 2027, None, TODAY)
    assert len(plan_passes(db, area)) == n - 1


def test_the_running_season_moves_the_plan_by_the_balance(db):
    v, area = irrigated(db)
    cell = cell_of(db, v)
    weather(db, cell)
    vandingsplan.sync(db, 2027, None, TODAY)  # before the season: the past seasons' days
    before = [p.dato for p in plan_passes(db, area)]
    weather(db, cell, years=[2027], et=4.0)  # a dry spring, nothing irrigated yet
    today = date(2027, 6, 10)
    fw = next(f for f in vanding.balance(db, 2027, today, None).marker if f.mark_id == v.mark_id)
    assert fw.dage_til_taerskel == 0  # the root zone is dry: irrigate now
    r = vandingsplan.sync(db, 2027, None, today)
    after = [p.dato for p in plan_passes(db, area)]
    assert after[0] == today and r.flyttet >= 1
    assert all(d >= today for d in after)
    p = plan_passes(db, area)[0]
    assert p.vandingsplan_fra == before[0] and p.vandingsplan_flyttet is not None
    (line, *_) = vandingsplan.moved(db, 2027)  # the last 7 days, by the clock
    assert line == (f"Mosen, område {db.get(Dyrkningsomraade, area).navn}: vanding flyttet "
                    f"fra {before[0].day}/{before[0].month} til 10/6.")  # fmt: skip


def test_irrigations_that_overlap_are_queued_on_the_one_irrigator():
    day = date(2027, 5, 10)
    a = vandingsplan.Item(1, "A", 4.0, 30, day, timer=30)  # 1200 m3 at 40 m3 an hour
    b = vandingsplan.Item(2, "B", 4.0, 30, day, timer=30)
    own = vandingsplan.Item(3, "C", 2.0, 30, day, timer=15, fast=True)
    vandingsplan.queue([a, b, own], 20)
    assert (own.dato, own.dato_til) == (day, None)  # the user's own keeps its day
    assert (a.dato, a.dato_til) == (day, day + timedelta(days=2))  # 5 + 20 + 5 hours
    assert (b.dato, b.dato_til) == (day + timedelta(days=2), day + timedelta(days=3))


def test_making_the_field_plan_uses_the_irrigation_plan(db):
    v, area = irrigated(db)
    weather(db, cell_of(db, v))
    made = proces.make_field_plan(db, 2027, {}, None, None, TODAY)
    passes = plan_passes(db, area)
    assert passes and all(p.vandingsplan_dato == p.dato for p in passes)  # no template window
    assert made.koersler >= len(passes)


@pytest.mark.parametrize(
    ("now", "run"),
    [
        (datetime(2026, 12, 14, 10), datetime(2027, 4, 1, 6)),
        (datetime(2027, 5, 3, 5), datetime(2027, 5, 3, 6)),
        (datetime(2027, 5, 3, 6), datetime(2027, 5, 4, 6)),
        (datetime(2027, 9, 30, 7), datetime(2028, 4, 1, 6)),
    ],
)
def test_the_morning_job_runs_at_six_in_the_season(now, run):
    assert vandingsplan.next_run(now) == run


def test_the_pages(client, user, app_db, monkeypatch):
    with Session(app_db) as db:
        v, area = irrigated(db)
        weather(db, cell_of(db, v), years=PAST)
        db.commit()
        mark_id = v.mark_id
    login(client, user)
    # DMI's weather on Vanding recomputes the plan
    monkeypatch.setattr(vanding, "refresh", lambda db, saeson, **kw: 0)
    monkeypatch.setattr(vejr, "forecast", lambda db, http=None: None)
    page = client.get("/bedrift/vanding?saeson=2027")
    r = client.post("/bedrift/vanding/hent", data={"csrf_token": csrf_from(page), "saeson": "2027"},
                    follow_redirects=True)  # fmt: skip
    assert r.status_code == 200 and "Vandingsplanen:" in r.text
    with Session(app_db) as db:
        n = len(plan_passes(db, area))
        assert n > 0
        first = plan_passes(db, area)[0]
        first.vandingsplan_fra = first.dato + timedelta(days=5)  # as a morning move would leave it
        first.vandingsplan_flyttet = datetime.now().astimezone()
        db.commit()
    board = client.get("/plan/bord?saeson=2027").text
    assert f"{n} vandinger · " in board
    today = client.get("/idag?aar=2027").text
    assert "Vandingsplanen er flyttet" in today and "vanding flyttet fra" in today
    assert mark_id
    with app_db.begin() as conn:  # irrigation passes must not outlive the test: the next run's
        conn.execute(text("TRUNCATE aktivitet RESTART IDENTITY CASCADE"))  # downgrade refuses


def test_dmi_down_the_plan_is_made_with_the_weather_there_is(db, monkeypatch):
    v, area = irrigated(db)

    def down(*args, **kw):
        raise vejr.WeatherError("DMI svarede ikke.")

    monkeypatch.setattr(vanding, "refresh", down)
    monkeypatch.setattr(vejr, "forecast", down)
    got, r = vandingsplan.refresh(db, 2027, None, today=date(2027, 6, 10))
    assert got == 0 and r.oprettet == len(plan_passes(db, area)) > 0
