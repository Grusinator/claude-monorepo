"""P10: the optimiser keeps each crop to at most a share of the area (assumption
MAX_CROP_SHARE_PCT, 34 %), so a suggestion is not one crop everywhere. One field of a crop is
always allowed, and a locked field is never changed."""

from decimal import Decimal as D

from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister import antagelser, marker, optimering, plan, striber
from markregister.models import Dyrkningsomraade, MarkFakta
from tests.geofixtures import rect
from tests.helpers import area_of, csrf_from, login
from tests.test_optimering import RAPE, field


def more(db, nr, x, kode=1):
    v = marker.create_field(db, 2027, nr, f"Mark {nr}", rect(x, 0, 100, 400), confirm_overlap=True)
    area = db.scalar(select(Dyrkningsomraade.id).where(Dyrkningsomraade.mark_version_id == v.id))
    plan.set_crop(db, 2027, [area], striber.CropInput(kode, None))
    db.add(MarkFakta(mark_version_id=v.id, dominerende_jb=1, jb_kilde="test", historik=RAPE))
    db.flush()
    return v


def crops(s):
    return [o.kode for o in s.valg.values()]


def within(s, pct):
    """Every crop is at most pct % of the area, or on one field only."""
    areas = {m: 4 for m in s.valg}  # the three fields are 4 ha each
    total = sum(areas.values())
    for k in set(crops(s)):
        mine = [m for m, o in s.valg.items() if o.kode == k]
        assert len(mine) == 1 or sum(areas[m] for m in mine) * 100 <= pct * total, k
    return True


def test_no_crop_takes_more_than_its_share(db):
    field(db)
    more(db, "2", 300), more(db, "3", 600)  # three like fields: one crop is best on all
    s = optimering.suggest(db, 2027, D(10_000))
    assert len(set(crops(s))) == 3 and within(s, 34)  # each field gets its own crop
    assert s.muligt and any("højst 34 %" in n for n in s.noter)
    assert s.udledning_kg <= D(10_000)


def test_the_share_is_an_assumption(db):
    field(db)
    more(db, "2", 300), more(db, "3", 600)
    antagelser.change(db, "MAX_CROP_SHARE_PCT", "100", "test", None)
    s = optimering.suggest(db, 2027, D(10_000))
    assert len(set(crops(s))) == 1 and not s.noter  # no ceiling: the best crop everywhere
    antagelser.change(db, "MAX_CROP_SHARE_PCT", "67", "test", None)
    s = optimering.suggest(db, 2027, D(10_000))
    assert len(set(crops(s))) == 2 and within(s, 67)


def test_when_the_share_cannot_be_kept_it_says_so(db, no_assumed_figures):
    field(db)
    more(db, "2", 300), more(db, "3", 600)  # only barley and fallow have figures
    s = optimering.suggest(db, 2027, D(10_000))
    assert sorted(crops(s)) == [1, 1, 310] and s.muligt
    assert any("ingen anden afgrøde passer" in n for n in s.noter)


def test_a_locked_field_is_not_changed_by_the_share(db):
    a = field(db)
    b, c = more(db, "2", 300), more(db, "3", 600)
    for v in (a, b, c):  # PO 2026-12-13: the lock is per dyrkningsområde
        db.get(Dyrkningsomraade, area_of(db, v)).laast = True
    s = optimering.suggest(db, 2027, D(10_000))
    assert crops(s).count(1) == 3  # all locked: kept, and said so
    assert any("låst" in n for n in s.noter)


def test_the_board_shows_what_the_share_did(client, user, app_db):
    with Session(app_db) as db:
        field(db)
        more(db, "2", 300), more(db, "3", 600)
        db.commit()
    login(client, user)
    page = client.get("/plan/bord?saeson=2027")
    r = client.post("/plan/bord", data={"csrf_token": csrf_from(page), "saeson": "2027",
                                        "handling": "foreslaa"})  # fmt: skip
    assert r.status_code == 200 and "højst 34 % af arealet" in r.text
