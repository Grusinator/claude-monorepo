"""P10 part 3: a template for every crop profile and farming form (and a few regenerative ones),
the farm's forms choosing the templates, tillage named by its kind, fallow cut once a year and
irrigation only proposed where a field can be irrigated."""

from datetime import date

from sqlalchemy import select

from markregister import afgroedeprofiler as P
from markregister import aktiviteter, marker, plan, skabeloner
from markregister.models import AktivitetJordbearbejdning, Dyrkningsomraade, Mark, MarkVersion
from tests.test_skabeloner import (
    TODAY,
    S,
    areas,  # noqa: F401 - the fixture
    choice,
    row,
)

ANNUAL_WITHOUT_SOWING = {"kloevergraes", "pil", "brak", "kommen"}


def test_every_crop_profile_has_an_organic_and_a_conventional_template():
    std = list(skabeloner.STANDARD.values())
    for key, profile in P.PROFILES.items():
        for form in ("oekologisk", "konventionel"):
            hits = [t for t in std if t.dyrkningsform == form and not t.regenerativ
                    and any(t.fits(k) for k in profile.koder)]  # fmt: skip
            assert hits, (key, form)
            kinds = [s.type for s in hits[0].trin]
            if key not in ANNUAL_WITHOUT_SOWING:
                assert "saaning" in kinds and "hoest" in kinds, (key, form)
    assert sum(t.regenerativ for t in std) >= 2
    for t in std:
        kinds = [s.type for s in t.trin]
        assert set(kinds) <= set(plan.PLAN_TYPES), t.navn
        if t.dyrkningsform == "oekologisk":
            assert "sproejtning" not in kinds, t.navn
        for s in t.trin:
            start, end = skabeloner.period(s, S)
            assert date(2026, 7, 1) <= start <= end <= date(2027, 12, 31), (t.navn, s)
            if s.type == "jordbearbejdning":
                assert s.art in skabeloner.TILLAGE_KINDS, (t.navn, s)
    fallow = [t for t in std if t.fits(310)]
    assert fallow and all([s.type for s in t.trin] == ["slaet"] for t in fallow)
    assert skabeloner.STANDARD["vaarbyg-oekologisk"].trin[1].art == "ploejning"


def test_the_farms_forms_choose_the_templates(areas, db):  # noqa: F811
    farm = marker.default_farm(db)
    farm.dyrkningsformer = ["oekologisk"]
    db.flush()
    wheat = skabeloner.for_crop(db, 11)
    assert wheat and all(t.dyrkningsform == "oekologisk" and not t.regenerativ for t in wheat)
    assert wheat[0].noegle == "vinterhvede-oekologisk"  # the first is the default
    farm.dyrkningsformer = ["oekologisk", "regenerativ"]
    db.flush()
    assert any(t.regenerativ for t in skabeloner.for_crop(db, 11))
    farm.dyrkningsformer = ["konventionel"]
    db.flush()
    assert {t.dyrkningsform for t in skabeloner.for_crop(db, 11)} == {"konventionel"}
    assert skabeloner.for_crop(db, 999999) == []


def test_tillage_is_named_by_its_kind(areas, db):  # noqa: F811
    made = skabeloner.apply(db, S, areas[:1], [
        choice("jordbearbejdning", date(2027, 4, 1), date(2027, 4, 20), redskab="slags:plov",
               art="ploejning"),
        choice("jordbearbejdning", date(2027, 4, 21), date(2027, 5, 1), redskab="slags:harve"),
    ], None)  # fmt: skip
    arts = [db.get(AktivitetJordbearbejdning, a.id).art for a in made]
    assert arts == ["ploejning", "harvning"]  # the second from the kind of machine
    assert [aktiviteter.work_name(db, a) for a in made] == ["Pløjning", "Harvning"]
    own = skabeloner.create(db, skabeloner.parse_form(db, "Min hvede", "11", "oekologisk", "", [
        row("jordbearbejdning", "1/9", "20/9", aar="foer", redskab="slags:grubber",
            art="stubbearbejdning")], regenerativ=True))  # fmt: skip
    got = skabeloner.get(db, str(own.id))
    assert got.regenerativ and got.trin[0].art == "stubbearbejdning"


def test_irrigation_is_only_proposed_where_a_field_can_be_irrigated(areas, db):  # noqa: F811
    barley = "vaarbyg-oekologisk"
    steps = skabeloner.propose(db, S, areas, barley, TODAY, kun_vandbare=True)
    water = next(p for p in steps if p.type == "vanding")
    assert not water.valgt and any("kan vandes" in w for w in water.advarsler)
    mark_id = db.scalar(
        select(MarkVersion.mark_id)
        .join(Dyrkningsomraade, Dyrkningsomraade.mark_version_id == MarkVersion.id)
        .where(Dyrkningsomraade.id == areas[0])
    )
    db.get(Mark, mark_id).kan_vandes = True
    db.flush()
    again = skabeloner.propose(db, S, areas, barley, TODAY, kun_vandbare=True)
    water = next(p for p in again if p.type == "vanding")
    assert water.valgt
    made = skabeloner.apply(db, S, areas, [choice("vanding", date(2027, 6, 1), date(2027, 6, 30))],
                            None, kun_vandbare=True)  # fmt: skip
    assert len(made) == 1  # only the field that can be irrigated


def test_the_template_form_has_regenerative_and_the_kind_of_tillage(client, user, app_db):
    from sqlalchemy.orm import Session

    from tests.helpers import csrf_from, login

    with Session(app_db) as db:
        from markregister import afgroeder

        afgroeder.import_file(db, None)
        db.commit()
    login(client, user)
    listing = client.get("/plan/skabeloner")
    assert "regenerativ" in listing.text and "Pløjning" in listing.text
    page = client.get("/plan/skabeloner/ny")
    assert 'name="regenerativ"' in page.text and 'name="art"' in page.text
    r = client.post("/plan/skabeloner/ny", data={
        "csrf_token": csrf_from(page), "navn": "Hvede uden plov", "afgroede": "11",
        "dyrkningsform": "oekologisk", "regenerativ": "1", "skabelonnote": "",
        "type": "jordbearbejdning", "fra": "1/9", "til": "20/9", "aar": "foer",
        "redskab": "slags:grubber", "input_id": "", "dosis": "", "note": "",
        "art": "stubbearbejdning"}, follow_redirects=False)  # fmt: skip
    assert r.status_code == 303, r.text[:300]
    with Session(app_db) as db:
        t = next(t for t in skabeloner.own(db) if t.navn == "Hvede uden plov")
        assert t.regenerativ and t.trin[0].art == "stubbearbejdning"
