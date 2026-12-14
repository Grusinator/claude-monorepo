"""P8: what the season's planned work needs, per input and per crop and variety."""

from datetime import date
from decimal import Decimal

from sqlalchemy.orm import Session

from markregister import aktiviteter, behov, goedning, inputs, plan
from markregister.models import Dyrkningsomraade, MarkVersion
from tests.test_markside import crops, field, parts  # noqa: F401  (fixtures)


def _ns(db):
    n, p, k, s = goedning.form_values("goedning", "27", "", "", "4")
    return inputs.create(db, inputs.parse_form("goedning", "NS 27-4", "kg", "", n, p, k, s, ""))


def _sow(db, area, **detaljer):
    """A sowing from before seed was required (S2): the plan may still hold them."""
    part = db.get(Dyrkningsomraade, area)
    form = aktiviteter.ActivityForm(
        "saaning",
        db.get(MarkVersion, part.mark_version_id).mark_id,
        2027,
        date(2027, 4, 2),
        [area],
        detaljer={"afgroede_kode": 1, **detaljer},
        status="planlagt",
    )
    aktiviteter.save(db, form, None)


def test_planned_amounts_stock_and_seed(client, app_db, field, parts):  # noqa: F811
    a, b = parts["3a"], parts["3b"]  # 4 ha and 6 ha
    with Session(app_db) as db:
        ns = _ns(db)
        goedning.register(db, ns.id, date(2026, 11, 1), "koeb", Decimal(1500), None, None)
        work = plan.PlannedWork(
            "goedskning", date(2027, 4, 1), input_id=ns.id, dosis_pr_ha=Decimal(200)
        )
        plan.plan_work(db, 2027, [a, b], work, None)  # 2000 kg in one pass
        plan.plan_work(db, 2027, [a], work, None)  # 800 kg more
        done = plan.PlannedWork(
            "goedskning",
            date(2026, 11, 1),
            input_id=ns.id,
            dosis_pr_ha=Decimal(100),
            status="udfoert",
        )
        plan.plan_work(db, 2027, [b], done, None)  # done: not a need, but uses 600 kg of stock
        (deleted,) = plan.plan_work(db, 2027, [b], work, None)
        db.flush()
        plan.delete_planned(db, deleted.id)  # deleted: not counted
        rate = {"udsaed_maengde": Decimal(180), "udsaed_enhed": "kg/ha"}
        _sow(db, a, sort="Sheriff", **rate)
        _sow(db, b, sort="Sheriff ", **rate)
        _sow(db, b, sort="Laurikka")
        db.commit()
        (group,) = behov.per_input(db, 2027)
        seeds = behov.per_crop(db, 2027)
    (row,) = group.rows
    assert group.label == inputs.TYPE_LABELS["goedning"] and row.navn == "NS 27-4"
    assert row.maengde == 2800 and row.koersler == 2
    assert row.beholdning == 900 and row.mangler == 1900
    sheriff = next(s for s in seeds if s.sort == "Sheriff")
    assert sheriff.areal_ha == 10 and sheriff.kg == 1800 and sheriff.uden_maengde == 0
    laurikka = next(s for s in seeds if s.sort == "Laurikka")
    assert laurikka.kg is None and laurikka.uden_maengde == 1
    page = client.get("/plan/behov?saeson=2027")
    assert page.status_code == 200
    assert "NS 27-4" in page.text and "Sheriff" in page.text and "1.800 kg" in page.text
    assert "1.900 kg" in page.text  # what must be bought
    # PO 2026-12-13 (UI approved): a tab under Ressourcer
    assert 'href="/plan/behov?aar=2027" aria-current="page"' in page.text


def test_no_planned_work_says_so(client, field):  # noqa: F811
    page = client.get("/plan/behov?aar=2027").text
    assert "Ingen planlagte kørsler" in page
