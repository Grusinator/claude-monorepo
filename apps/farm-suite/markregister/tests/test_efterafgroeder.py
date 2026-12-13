"""P13 (PO 2026-12-13): can the catch crop be sown after the harvest, and can it stand until it may
be destroyed before next year's crop is sown?

The dates are the 2026/27 rules (Landbrugsstyrelsen's guide on catch crops for 2026/27): crucifers,
honeywort, rye, spring barley and oats by 20 August; other cereals, chicory and grass by 1 August;
undersown crops grow in the main crop; destroyed at the earliest on 20 October. From 2027 catch
crops are a means against the emission quota (UMR), not a requirement, so the plan warns and
refuses nothing. The harvest is the crop template's harvest window."""

from datetime import date

from sqlalchemy.orm import Session

from markregister import efterafgroeder, marker, plan, saasaed, striber
from tests.geofixtures import rect
from tests.helpers import area_of, csrf_from, login
from tests.test_udbyttemodel import setup

BARLEY, WINTER_BARLEY, WHEAT, BEANS, MAIZE, MUSTARD = 1, 10, 11, 31, 5, 180


def test_the_last_sowing_day_of_each_kind():
    assert efterafgroeder.deadline("Gul sennep") == date(2000, 8, 20)
    assert efterafgroeder.deadline("Olieræddike") == date(2000, 8, 20)
    assert efterafgroeder.deadline("Vinterrug") == date(2000, 8, 20)
    assert efterafgroeder.deadline("Havre") == date(2000, 8, 20)
    assert efterafgroeder.deadline("Vinterbyg") == date(2000, 8, 1)
    assert efterafgroeder.deadline("Cikorie") == date(2000, 8, 1)
    assert efterafgroeder.deadline("Græs (udlæg)") == efterafgroeder.UNDERSOWN
    assert efterafgroeder.deadline("Blanding") is None  # unknown: nothing is said


def test_the_harvest_decides_whether_it_can_be_sown(db):
    setup(db)
    late = efterafgroeder.check(db, BEANS, "Gul sennep")
    assert late == ["Kan ikke nås: Hestebønner høstes 25/8–20/9, og Gul sennep skal være sået "
                    "senest 20/8."]  # fmt: skip
    early = efterafgroeder.check(db, BARLEY, "Gul sennep")
    assert early == ["Kun ved tidlig høst: Vårbyg høstes 1/8–25/8, og Gul sennep skal være sået "
                     "senest 20/8."]  # fmt: skip
    assert efterafgroeder.check(db, WINTER_BARLEY, "Gul sennep") == []  # harvested by 10/8
    assert efterafgroeder.check(db, MAIZE, "Græs (udlæg)") == []  # grows in the maize
    assert (
        efterafgroeder.check(db, BARLEY, "") == [] and efterafgroeder.check(db, None, "Rug") == []
    )


def test_next_years_winter_crop_comes_before_it_may_be_destroyed(db):
    setup(db)
    told = efterafgroeder.check(db, WINTER_BARLEY, "Gul sennep", naeste=[WHEAT])
    assert told == ["Næste års Vinterhvede sås fra 12/9, men efterafgrøden må tidligst "
                    "destrueres 20/10."]  # fmt: skip
    assert efterafgroeder.check(db, WINTER_BARLEY, "Gul sennep", naeste=[BARLEY]) == []


def test_a_mixture_takes_the_earliest_last_day_of_its_parts(db):
    setup(db)
    mustard = saasaed.create(db, saasaed.parse_form(db, "Gul sennep", str(MUSTARD), "", "6", "",
                                                    efterafgroede=True))  # fmt: skip
    barley = saasaed.create(db, saasaed.parse_form(db, "Vinterbyg", str(WINTER_BARLEY), "", "45",
                                                   "", efterafgroede=True))  # fmt: skip
    from markregister import blandinger

    blandinger.create(db, blandinger.parse_form(db, "Sennep/vinterbyg", "efterafgroede", "300", "",
                      [(str(mustard.id), "50"), (str(barley.id), "50")]))  # fmt: skip
    assert efterafgroeder.deadline("Sennep/vinterbyg", db) == date(2000, 8, 1)
    assert efterafgroeder.check(db, BARLEY, "Sennep/vinterbyg") == [
        "Kun ved tidlig høst: Vårbyg høstes 1/8–25/8, og Sennep/vinterbyg skal være sået "
        "senest 1/8."
    ]


def test_the_warning_is_shown_on_the_board(client, user, app_db):
    with Session(app_db) as db:
        v = setup(db)
        area = area_of(db, v)
        nxt = marker.create_field(db, 2028, "1", "Mosen", rect(0, 0, 100, 400),
                                  confirm_overlap=True)  # fmt: skip
        plan.set_crop(db, 2028, [area_of(db, nxt)], striber.CropInput(WHEAT, None))
        db.commit()
    login(client, user)
    page = client.get("/plan/bord?saeson=2027")
    data = {"csrf_token": csrf_from(page), "saeson": "2027", f"kode_{area}": str(BARLEY),
            f"efter_{area}": "Gul sennep", f"n_{area}": "100", f"n0_{area}": "100"}  # fmt: skip
    r = client.post("/plan/bord", data=data)
    assert r.status_code == 200
    assert "Kun ved tidlig høst: Vårbyg høstes 1/8–25/8" in r.text
    assert "Næste års Vinterhvede sås fra 12/9" in r.text
    assert "ikke gemt" in r.text  # nothing refused: the draft is worked out as usual
