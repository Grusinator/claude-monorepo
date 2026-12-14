"""Planning a season: crops, planned field work with dates, splitting and joining."""

from datetime import date
from decimal import Decimal

import pytest
from shapely.geometry import LineString
from sqlalchemy import func, select

from markregister import afgroeder, aktiviteter, inputs, marker, omraader, plan, saasaed, striber
from markregister.models import (
    Afgroedevalg,
    Aktivitet,
    AktivitetOmraade,
    Dyrkningsomraade,
    Mark,
    MarkVersion,
)
from tests.geofixtures import X0, Y0, rect

S = 2027


def vline(x):
    return LineString([(X0 + x, Y0 - 1), (X0 + x, Y0 + 601)])


@pytest.fixture
def farm(db):
    """Field 3 (240 x 600 m) split into 3a, 3b, 3c; field 4 (100 x 600 m) next to it."""
    afgroeder.import_file(db, None)
    v3 = marker.create_field(db, S, "3", "Mosen", rect(0, 0, 240, 600), confirm_overlap=True)
    omraader.split_field(db, v3, "3", [vline(80), vline(160)])
    marker.create_field(db, S, "4", "Engen", rect(240, 0, 100, 600), confirm_overlap=True)
    db.flush()
    return db


def area(db, name) -> Dyrkningsomraade:
    return db.scalar(
        select(Dyrkningsomraade)
        .join(MarkVersion, MarkVersion.id == Dyrkningsomraade.mark_version_id)
        .where(MarkVersion.saeson == S, Dyrkningsomraade.navn == name)
    )


def crop_of(db, a) -> int | None:
    return db.scalar(select(Afgroedevalg.hovedafgroede_kode).where(Afgroedevalg.omraade_id == a.id))


def test_crop_for_several_areas_in_several_fields(farm):
    db = farm
    names = plan.set_crop(db, S, [area(db, "3a").id, area(db, "4").id], striber.CropInput(1))
    assert names == ["3a", "4"]
    assert crop_of(db, area(db, "3a")) == 1 and crop_of(db, area(db, "4")) == 1
    assert crop_of(db, area(db, "3b")) is None
    with pytest.raises(plan.PlanError, match="Vælg mindst ét område"):
        plan.set_crop(db, S, [], striber.CropInput(1))


def test_planned_tillage_on_areas_in_two_fields_gives_one_task_per_field(farm):
    db = farm
    work = plan.PlannedWork("jordbearbejdning", date(2027, 3, 20), redskab="Plov", dybde_cm=20)
    created = plan.plan_work(
        db, S, [area(db, "3a").id, area(db, "3b").id, area(db, "4").id], work, None
    )
    assert len(created) == 2 and all(a.status == "planlagt" for a in created)
    assert aktiviteter.detail_dict(db, created[0])["vender_jord"] is True  # a plough turns the soil
    rows = plan.planned(db, S)
    assert [r.omraader for r in rows] == ["Mark 3: 3a, 3b", "Mark 4: 4"]
    assert abs(rows[0].areal_ha - 9.6) < 0.01 and rows[0].detaljer == "Plov, 20 cm"
    with pytest.raises(plan.PlanError, match="redskab"):
        plan.plan_work(
            db, S, [area(db, "3c").id], plan.PlannedWork("jordbearbejdning", date(2027, 3, 1)), None
        )


def test_fertiliser_and_spraying_need_the_right_input(farm):
    db = farm
    ns = inputs.create(db, inputs.parse_form("goedning", "NS 27-4", "kg", "", "27", "", ""))
    middel = inputs.create(db, inputs.parse_form("middel", "Roundup", "l", "123-45", "", "", ""))
    a3 = [area(db, "3a").id]
    plan.plan_work(
        db,
        S,
        a3,
        plan.PlannedWork("goedskning", date(2027, 4, 1), input_id=ns.id, dosis_pr_ha=Decimal(300)),
        None,
    )
    assert plan.planned(db, S)[0].detaljer == "NS 27-4 300 kg/ha"
    with pytest.raises(plan.PlanError, match="Vælg hvad"):
        plan.plan_work(db, S, a3, plan.PlannedWork("goedskning", date(2027, 4, 1)), None)
    with pytest.raises(plan.PlanError, match="kan ikke bruges"):
        plan.plan_work(
            db,
            S,
            a3,
            plan.PlannedWork(
                "sproejtning", date(2027, 5, 1), input_id=ns.id, dosis_pr_ha=Decimal(1)
            ),
            None,
        )
    with pytest.raises(plan.PlanError, match="mængden"):
        plan.plan_work(
            db, S, a3, plan.PlannedWork("sproejtning", date(2027, 5, 1), input_id=middel.id), None
        )
    plan.plan_work(
        db,
        S,
        a3,
        plan.PlannedWork(
            "sproejtning", date(2027, 5, 1), input_id=middel.id, dosis_pr_ha=Decimal("1.5")
        ),
        None,
    )
    assert plan.planned(db, S)[1].detaljer == "Roundup 1.5 l/ha"


def test_harvest_is_planned_with_a_date_and_tasks_are_listed_by_date(farm):
    db = farm
    a = [area(db, "4").id]
    plan.plan_work(db, S, a, plan.PlannedWork("hoest", date(2027, 8, 10), note="mejetærsker"), None)
    plan.plan_work(
        db, S, a, plan.PlannedWork("jordbearbejdning", date(2027, 3, 1), redskab="Grubber"), None
    )
    rows = plan.planned(db, S)
    assert [r.label for r in rows] == ["Jordbearbejdning", "Høst"]
    assert rows[1].detaljer == "mejetærsker"


def test_a_planned_task_can_be_deleted_but_not_done_work(farm):
    db = farm
    (task,) = plan.plan_work(
        db, S, [area(db, "4").id], plan.PlannedWork("hoest", date(2027, 8, 10)), None
    )
    plan.delete_planned(db, task.id)
    assert plan.planned(db, S) == [] and db.get(Aktivitet, task.id).slettet is not None
    task.status = "udfoert"
    task.slettet = None
    db.flush()
    with pytest.raises(plan.PlanError, match="Kun planlagte"):
        plan.delete_planned(db, task.id)


def test_splitting_an_area_keeps_its_crop_and_the_other_areas(farm):
    db = farm
    a = area(db, "3a")
    striber.set_crop(db, a, striber.CropInput(1, "Laureate"))
    line = LineString([(X0 - 1, Y0 + 300), (X0 + 81, Y0 + 300)])
    pieces = plan.split_area(db, S, a.id, [line])
    assert sorted(p.navn for p in pieces) == ["3aa", "3ab"]
    assert all(crop_of(db, p) == 1 for p in pieces)
    v = db.scalar(select(MarkVersion).join(Mark).where(Mark.marknr == "3"))
    names = sorted(
        db.scalars(select(Dyrkningsomraade.navn).where(Dyrkningsomraade.mark_version_id == v.id))
    )
    assert names == ["3aa", "3ab", "3b", "3c"]
    omraader.check_partition(
        omraader.to_shape(v.geometri),
        [omraader.to_shape(p.geometri) for p in omraader.parts_of(db, v)],
    )


def test_planned_work_follows_a_split_and_done_work_keeps_the_old_area(farm):
    db = farm
    a = area(db, "3a")
    (planned,) = plan.plan_work(db, S, [a.id], plan.PlannedWork("hoest", date(2027, 8, 1)), None)
    (done,) = plan.plan_work(
        db,
        S,
        [a.id],
        plan.PlannedWork("jordbearbejdning", date(2026, 11, 1), redskab="Plov", status="udfoert"),
        None,
    )
    line = LineString([(X0 - 1, Y0 + 300), (X0 + 81, Y0 + 300)])
    pieces = plan.split_area(db, S, a.id, [line])
    links = lambda act: sorted(  # noqa: E731
        db.scalars(
            select(Dyrkningsomraade.navn)
            .join(AktivitetOmraade, AktivitetOmraade.omraade_id == Dyrkningsomraade.id)
            .where(AktivitetOmraade.aktivitet_id == act.id)
        )
    )
    assert links(planned) == ["3aa", "3ab"]  # the plan moved to the pieces
    assert links(done) == ["3a"]  # done work still points to the old area ...
    old = db.get(Dyrkningsomraade, a.id)
    assert old.mark_version_id is None and old.nedlagt is not None  # ... which is retired
    assert all(p.forgaenger_id == a.id for p in pieces)
    assert "3a" not in [
        p.navn for p in omraader.parts_of(db, db.get(MarkVersion, old.nedlagt_version_id))
    ]
    with pytest.raises(plan.PlanError, match="krydser ikke"):
        plan.split_area(
            db, S, area(db, "3b").id, [LineString([(X0 + 90, Y0 + 10), (X0 + 100, Y0 + 20)])]
        )


def test_a_sown_area_is_locked(farm):
    db = farm
    a = area(db, "3b")
    wheat = saasaed.create(db, saasaed.parse_form(db, "", "11", "Informer", "", ""))
    plan.plan_work(
        db,
        S,
        [a.id],
        plan.PlannedWork(
            "saaning",
            date(2026, 9, 20),
            status="udfoert",
            input_id=wheat.id,
            dosis_pr_ha=Decimal(160),
            detaljer={"afgroede_kode": 11},
        ),
        None,
    )
    line = LineString([(X0 + 79, Y0 + 300), (X0 + 161, Y0 + 300)])
    with pytest.raises(plan.PlanError, match="er sået"):
        plan.split_area(db, S, a.id, [line])
    with pytest.raises(plan.PlanError, match="er sået"):
        plan.merge_areas(db, S, [area(db, "3a").id, a.id])
    assert crop_of(db, a) == 11  # the sowing set the crop


def test_merging_neighbouring_areas_keeps_the_crop_of_the_largest(farm):
    db = farm
    with pytest.raises(plan.PlanError, match="grænser ikke"):
        plan.merge_areas(db, S, [area(db, "3a").id, area(db, "3c").id])  # 3b lies between them
    with pytest.raises(plan.PlanError, match="forskellige marker"):
        plan.merge_areas(db, S, [area(db, "3c").id, area(db, "4").id])
    striber.set_crop(db, area(db, "3b"), striber.CropInput(1))
    striber.set_crop(db, area(db, "3c"), striber.CropInput(11))
    kept = plan.merge_areas(db, S, [area(db, "3b").id, area(db, "3c").id])
    assert abs(float(kept.areal_ha) - 9.6) < 0.01 and crop_of(db, kept) in (1, 11)
    assert db.scalar(select(func.count()).select_from(Dyrkningsomraade)) == 3  # 3a, merged, 4


def test_joining_fields_keeps_every_area_and_moves_field_work(farm):
    db = farm
    striber.set_crop(db, area(db, "4"), striber.CropInput(1))
    (task,) = plan.plan_work(
        db, S, [area(db, "4").id], plan.PlannedWork("hoest", date(2027, 8, 1)), None
    )
    joined = plan.merge_fields(db, S, [area(db, "3a").id, area(db, "4").id])
    assert joined.marknr == "4"  # the field of the largest chosen area (4: 6 ha, 3a: 4.8 ha)
    names = sorted(
        db.scalars(
            select(Dyrkningsomraade.navn)
            .join(MarkVersion, MarkVersion.id == Dyrkningsomraade.mark_version_id)
            .where(MarkVersion.mark_id == joined.id)
        )
    )
    assert names == ["3a", "3b", "3c", "4"]
    v = db.scalar(select(MarkVersion).where(MarkVersion.mark_id == joined.id))
    assert abs(float(v.areal_ha) - 20.4) < 0.01
    assert db.get(Aktivitet, task.id).mark_id == joined.id
    assert db.scalar(select(func.count()).select_from(Mark)) == 1
    assert crop_of(db, area(db, "4")) == 1
    assert db.scalar(select(func.count()).select_from(AktivitetOmraade)) == 1


# --- passes on a part of an area, details per kind of work ---


def test_fertiliser_on_half_an_area_gives_half_the_hectares_and_kg_n(farm):
    from markregister.models import AktivitetGoedning, AktivitetInput

    db = farm
    ns = inputs.create(db, inputs.parse_form("goedning", "NS 27-4", "kg", "", "27", "", "4"))
    a = area(db, "3a")  # 80 x 600 m = 4.8 ha
    half = rect(0, 0, 80, 300)
    (task,) = plan.plan_work(
        db,
        S,
        [a.id],
        plan.PlannedWork(
            "goedskning", date(2027, 4, 1), input_id=ns.id, dosis_pr_ha=Decimal(300), flade=half
        ),
        None,
    )
    assert task.flade_kilde == "tegnet"
    assert abs(omraader.to_shape(task.geometri).area / 10_000 - 2.4) < 0.001
    link = db.scalar(select(AktivitetOmraade).where(AktivitetOmraade.aktivitet_id == task.id))
    assert float(link.areal_ha) == 2.4 and link.omraade_id == a.id  # still linked to the area
    line = db.scalar(select(AktivitetInput).where(AktivitetInput.aktivitet_id == task.id))
    assert float(line.maengde) == 720.0  # 300 kg/ha x 2.4 ha
    n = db.get(AktivitetGoedning, task.id)
    assert (float(n.n_kg_ha), float(n.k_kg_ha)) == (81.0, 12.0)
    row = plan.planned(db, S)[0]
    assert row.del_af_omraade and "kun en del" in row.detaljer and abs(row.areal_ha - 2.4) < 1e-9


def test_a_drawn_part_must_lie_in_the_chosen_areas(farm):
    db = farm
    with pytest.raises(plan.PlanError, match="ligger ikke"):
        plan.plan_work(
            db,
            S,
            [area(db, "3a").id],
            plan.PlannedWork("hoest", date(2027, 8, 1), flade=rect(500, 0, 50, 50)),
            None,
        )


def test_a_part_across_two_fields_gives_one_pass_per_field_it_touches(farm):
    db = farm
    strip = rect(200, 0, 80, 100)  # 3c (160-240) and 4 (240-340)
    created = plan.plan_work(
        db,
        S,
        [area(db, "3c").id, area(db, "4").id, area(db, "3a").id],
        plan.PlannedWork("hoest", date(2027, 8, 1), flade=strip),
        None,
    )
    assert len(created) == 2  # 3a is not touched: no pass on field 3 for it
    total = sum(r.areal_ha for r in plan.planned(db, S))
    assert abs(total - 0.8) < 0.001


def test_carrying_out_on_only_part_of_the_planned_area(farm):
    db = farm
    a = area(db, "4")  # 6 ha
    (task,) = plan.plan_work(
        db,
        S,
        [a.id],
        plan.PlannedWork("jordbearbejdning", date(2026, 11, 1), redskab="Grubber"),
        None,
    )
    done = aktiviteter.carry_out(
        db, task.id, aktiviteter.Revision(date(2026, 11, 2), flade=rect(240, 0, 100, 150)), None
    )
    assert done.status == "udfoert" and done.flade_kilde == "tegnet"
    assert abs(plan.done(db, S)[0].areal_ha - 1.5) < 1e-9
    again = aktiviteter.correct(
        db,
        done.id,
        aktiviteter.Revision(date(2026, 11, 2), hele=True),
        "hele marken alligevel",
        None,
    )
    assert again.flade_kilde == "omraader" and abs(plan.done(db, S)[0].areal_ha - 6.0) < 1e-9
