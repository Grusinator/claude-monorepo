"""T3.1 input catalogue, T4.1 registering field work, T4.6 tillage and sowing details."""

from datetime import date, timedelta
from decimal import Decimal

import pytest
from shapely.geometry import LineString
from sqlalchemy import select

from markregister import afgroeder, aktiviteter, inputs, marker, omraader
from markregister.aktiviteter import ActivityError, ActivityForm, InputLine
from markregister.models import (
    Afgroedevalg,
    Aktivitet,
    AktivitetInput,
    AktivitetOmraade,
    Dyrkningsomraade,
)
from tests.geofixtures import X0, Y0, rect

TODAY = date.today()


@pytest.fixture
def field(db):
    """Field A, 10 ha, split into 4 ha + 6 ha strips. Returns (mark_id, [strip ids])."""
    afgroeder.import_file(db, None)
    v = marker.create_field(db, 2027, "A", None, rect(0, 0, 100, 1000))
    omraader.split_field(db, v, "A", [LineString([(X0 + 40, Y0), (X0 + 40, Y0 + 1000)])])
    parts = db.scalars(
        select(Dyrkningsomraade)
        .where(Dyrkningsomraade.mark_version_id == v.id)
        .order_by(Dyrkningsomraade.sortering)
    ).all()
    return v.mark_id, [p.id for p in parts]


def middel(db, navn="Middel X"):
    return inputs.create(db, inputs.parse_form("middel", navn, "l", reg_nr="123-45"))


def form(mark_id, parts, **kw):
    base = {
        "type": "goedskning",
        "mark_id": mark_id,
        "saeson": 2027,
        "dato": TODAY.replace(year=2027) if TODAY.year == 2027 else date(2027, 4, 15),
        "omraader": parts,
    }
    return ActivityForm(**{**base, **kw})


# --- T3.1 input catalogue ---


def test_inputs_of_each_type_can_be_created(db):
    for t, extra in [
        ("froe", {}),
        ("goedning", {"n": "21", "p": "3,5", "k": "10"}),
        ("kalk", {}),
        ("middel", {"reg_nr": "1-2"}),
        ("andet", {}),
    ]:
        item = inputs.create(db, inputs.parse_form(t, f"Ting {t}", "", **extra))
        assert item.enhed == inputs.DEFAULT_UNIT[t]
    npk = db.scalar(select(inputs.Input).where(inputs.Input.type == "goedning"))
    assert (float(npk.n_pct), float(npk.p_pct), float(npk.k_pct)) == (21.0, 3.5, 10.0)


def test_plant_protection_product_needs_a_registration_number(db):
    with pytest.raises(inputs.InputError, match="registreringsnummer"):
        inputs.parse_form("middel", "Middel X", "l")


def test_used_input_is_archived_not_deleted(db, field):
    mark_id, parts = field
    gylle = inputs.create(db, inputs.parse_form("goedning", "NPK 21-3-10", "kg"))
    unused = inputs.create(db, inputs.parse_form("goedning", "Aldrig brugt", "kg"))
    aktiviteter.save(db, form(mark_id, parts, inputs=[InputLine(gylle.id, Decimal(300))]), None)
    assert inputs.remove(db, gylle) == "arkiveret" and gylle.arkiveret
    assert inputs.remove(db, unused) == "slettet"
    assert [i.navn for i in inputs.active(db)] == []
    # The history still points at the archived input.
    assert db.scalar(select(AktivitetInput.input_id)) == gylle.id


def test_duplicate_active_input_is_refused(db):
    inputs.create(db, inputs.parse_form("froe", "Vårbyg Laureate", "kg"))
    with pytest.raises(inputs.InputError, match="findes allerede"):
        inputs.create(db, inputs.parse_form("froe", "Vårbyg  Laureate", "kg"))


# --- T4.1 field work ---


def test_dose_per_ha_gives_the_total_for_the_whole_field(db, field):
    mark_id, parts = field
    x = middel(db)
    saved = aktiviteter.save(
        db,
        form(
            mark_id, parts, type="sproejtning", inputs=[InputLine(x.id, dosis_pr_ha=Decimal("0.5"))]
        ),
        None,
    )
    assert saved.areal_ha == Decimal("10.00")
    line = db.scalar(select(AktivitetInput))
    assert (float(line.dosis_pr_ha), float(line.maengde)) == (0.5, 5.0)


def test_total_on_part_of_the_field_gives_the_dose(db, field):
    mark_id, parts = field
    x = middel(db)
    aktiviteter.save(
        db,
        form(
            mark_id,
            parts,
            type="sproejtning",
            areal_ha=Decimal(8),
            inputs=[InputLine(x.id, maengde=Decimal(4))],
        ),
        None,
    )
    line = db.scalar(select(AktivitetInput))
    assert (float(line.dosis_pr_ha), float(line.maengde)) == (0.5, 4.0)
    # The 8 ha are spread over the strips in proportion: 3.2 + 4.8.
    shares = sorted(float(a) for a in db.scalars(select(AktivitetOmraade.areal_ha)))
    assert shares == [3.2, 4.8]


def test_one_strip_only(db, field):
    mark_id, parts = field
    saved = aktiviteter.save(db, form(mark_id, [parts[0]], type="radrensning"), None)
    assert saved.areal_ha == Decimal("4.00")


def test_area_larger_than_the_chosen_strips_is_refused(db, field):
    mark_id, parts = field
    with pytest.raises(ActivityError, match="større end de valgte områder"):
        aktiviteter.save(db, form(mark_id, [parts[0]], areal_ha=Decimal(5)), None)


def test_spraying_needs_a_plant_protection_product(db, field):
    mark_id, parts = field
    npk = inputs.create(db, inputs.parse_form("goedning", "NPK", "kg"))
    with pytest.raises(ActivityError, match="mindst ét plantebeskyttelsesmiddel"):
        aktiviteter.save(
            db, form(mark_id, parts, type="sproejtning", inputs=[InputLine(npk.id, Decimal(1))]), 1
        )


def test_a_future_date_is_a_warning_not_an_error(db, field):
    mark_id, parts = field
    saved = aktiviteter.save(
        db,
        form(
            mark_id,
            parts,
            dato=TODAY + timedelta(days=3),
            saeson=TODAY.year if TODAY.year == 2027 else 2027,
        ),
        None,
    )
    assert any("fremtiden" in w for w in saved.advarsler)


def test_dose_and_total_that_disagree_are_refused(db, field):
    mark_id, parts = field
    npk = inputs.create(db, inputs.parse_form("goedning", "NPK", "kg"))
    with pytest.raises(ActivityError, match="passer ikke sammen"):
        aktiviteter.save(
            db,
            form(
                mark_id,
                parts,
                inputs=[InputLine(npk.id, dosis_pr_ha=Decimal(300), maengde=Decimal(1000))],
            ),
            None,
        )


def test_who_did_it_is_recorded(db, field):
    from markregister import users

    mark_id, parts = field
    users.create_user(db, "Bo", "bo@example.com", "Rug og havre 2027!")
    bo = users.get_user(db, "bo@example.com")
    saved = aktiviteter.save(db, form(mark_id, parts), bo.id)
    assert saved.aktivitet.udfoert_af == bo.id  # the T0.4 criterion moved here


def test_strips_of_another_field_are_refused(db, field):
    mark_id, parts = field
    other = marker.create_field(db, 2027, "B", None, rect(500, 0, 100, 100))
    other_part = db.scalar(
        select(Dyrkningsomraade.id).where(Dyrkningsomraade.mark_version_id == other.id)
    )
    with pytest.raises(ActivityError, match="mindst ét område"):
        aktiviteter.save(db, form(mark_id, [other_part]), None)


def test_the_same_registration_sent_twice_is_saved_once(db, field):
    mark_id, parts = field
    f = form(mark_id, parts, klient_uuid="0b8d4a9e-1111-4aaa-8bbb-123456789abc")
    first = aktiviteter.save(db, f, None)
    second = aktiviteter.save(db, f, None)
    assert first.aktivitet.id == second.aktivitet.id
    assert len(db.scalars(select(Aktivitet)).all()) == 1


# --- T4.6 tillage and sowing ---


def test_tillage_needs_a_tool_and_ploughing_turns_the_soil(db, field):
    mark_id, parts = field
    with pytest.raises(ActivityError, match="redskab"):
        aktiviteter.save(db, form(mark_id, parts, type="jordbearbejdning"), None)
    plough = aktiviteter.save(
        db, form(mark_id, parts, type="jordbearbejdning", redskab="Plov", dybde_cm=22), None
    ).aktivitet
    harrow = aktiviteter.save(
        db,
        form(mark_id, parts, type="jordbearbejdning", redskab="Tallerkenharve", dybde_cm=8),
        None,
    ).aktivitet
    d = aktiviteter.detail_dict
    assert d(db, plough)["vender_jord"] is True and d(db, harrow)["vender_jord"] is False
    explicit = aktiviteter.save(
        db, form(mark_id, parts, type="jordbearbejdning", redskab="Plov", vender_jord=False), None
    ).aktivitet
    assert d(db, explicit)["vender_jord"] is False


def test_depth_outside_0_to_100_cm_is_refused(db, field):
    mark_id, parts = field
    with pytest.raises(ActivityError, match="mellem 0 og 100 cm"):
        aktiviteter.save(
            db, form(mark_id, parts, type="jordbearbejdning", redskab="Plov", dybde_cm=150), 1
        )


def test_sowing_stores_seed_details_and_sets_the_crop_on_the_strips(db, field):
    mark_id, parts = field
    seed = inputs.create(db, inputs.parse_form("froe", "Hestebønner Fuego", "kg"))
    # A catch crop already planned on the first strip must survive the sowing.
    from markregister import striber

    striber.set_crop(
        db, db.get(Dyrkningsomraade, parts[0]), striber.CropInput(1, None, "Olieræddike")
    )
    a = aktiviteter.save(
        db,
        form(
            mark_id,
            parts,
            type="saaning",
            afgroede_kode=31,
            sort="Fuego",
            udsaed_maengde=Decimal(220),
            udsaed_enhed="kg/ha",
            parti="L-2027-04",
            raekkeafstand_cm=50,
            inputs=[InputLine(seed.id, Decimal(220))],
        ),
        None,
    ).aktivitet
    d = aktiviteter.detail_dict(db, a)
    assert (
        d["sort"],
        d["udsaed_maengde"],
        d["udsaed_enhed"],
        d["parti"],
        d["raekkeafstand_cm"],
    ) == (
        "Fuego",
        220.0,
        "kg/ha",
        "L-2027-04",
        50,
    )
    choices = {c.omraade_id: c for c in db.scalars(select(Afgroedevalg))}
    assert {c.hovedafgroede_kode for c in choices.values()} == {31}
    assert {c.raekkeafstand_cm for c in choices.values()} == {50}
    assert choices[parts[0]].efterafgroede == "Olieræddike"


def test_seed_unit_must_be_known(db, field):
    mark_id, parts = field
    with pytest.raises(ActivityError, match="kg/ha eller frø/m²"):
        aktiviteter.save(
            db,
            form(mark_id, parts, type="saaning", udsaed_maengde=Decimal(1), udsaed_enhed="sække"),
            None,
        )


def test_strips_with_field_work_cannot_be_split_or_cut_away(db, field):
    """History must not disappear: a strip with registered work is never deleted."""
    from markregister.omraader import PartitionError

    mark_id, parts = field
    aktiviteter.save(db, form(mark_id, [parts[0]], type="radrensning"), None)
    version = db.scalar(
        select(Dyrkningsomraade).where(Dyrkningsomraade.id == parts[0])
    ).mark_version
    with pytest.raises(PartitionError, match="markarbejde registreret"):
        omraader.split_field(db, version, "A", [LineString([(X0 + 70, Y0), (X0 + 70, Y0 + 1000)])])
    with pytest.raises(PartitionError, match="ville forsvinde.*markarbejde"):
        omraader.set_boundary(db, version, rect(40, 0, 60, 1000))  # would cut away strip Aa
