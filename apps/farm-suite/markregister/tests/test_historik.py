"""Plan can be changed; done work never is: corrections are new versions, and
cancellations keep the row. The database itself refuses to rewrite done work or the
audit log (migration 0011)."""

from datetime import date, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from markregister import afgroeder, aktiviteter, inputs, marker, plan
from markregister.aktiviteter import ActivityError, Revision
from markregister.models import (
    Aktivitet,
    AktivitetInput,
    AktivitetOmraade,
    AuditLog,
    Dyrkningsomraade,
)
from tests.geofixtures import rect

S = 2026  # a season that has begun, so done work can have today's date


@pytest.fixture
def setup(db):
    afgroeder.import_file(db, None)
    marker.create_field(db, S, "4", "Engen", rect(0, 0, 100, 600), confirm_overlap=True)  # 6 ha
    ns = inputs.create(db, inputs.parse_form("goedning", "NS 27-4", "kg", "", "27", "", ""))
    area = db.scalar(select(Dyrkningsomraade))
    (task,) = plan.plan_work(
        db,
        S,
        [area.id],
        plan.PlannedWork("goedskning", date(2026, 4, 1), input_id=ns.id, dosis_pr_ha=Decimal(300)),
        None,
    )
    return db, task, ns


def dose_and_total(db, activity_id):
    line = db.scalar(select(AktivitetInput).where(AktivitetInput.aktivitet_id == activity_id))
    return float(line.dosis_pr_ha), float(line.maengde)


def test_planned_work_is_simply_changed(setup):
    db, task, ns = setup
    before, after = aktiviteter.edit_planned(
        db, task.id, Revision(date(2026, 4, 5), note="før regn", doser={ns.id: Decimal(250)})
    )
    assert (
        before["dato"] == "2026-04-01"
        and after["dato"] == "2026-04-05"
        and after["doser"] == {str(ns.id): "250.000"}
    )
    assert dose_and_total(db, task.id) == (250.0, 1500.0)
    assert db.scalar(select(Aktivitet).where(Aktivitet.id == task.id)).note == "før regn"


def test_carrying_out_turns_the_same_row_into_done_work(setup):
    db, task, ns = setup
    with pytest.raises(ActivityError, match="fremtiden"):
        aktiviteter.carry_out(db, task.id, Revision(date.today() + timedelta(days=1)), None)
    done = aktiviteter.carry_out(
        db, task.id, Revision(date(2026, 4, 3), doser={ns.id: Decimal(280)}), None
    )
    assert done.id == task.id and done.status == "udfoert" and done.dato == date(2026, 4, 3)
    assert dose_and_total(db, task.id) == (280.0, 1680.0)
    assert plan.planned(db, S) == [] and [r.id for r in plan.done(db, S)] == [task.id]
    with pytest.raises(ActivityError, match="allerede udført"):
        aktiviteter.carry_out(db, task.id, Revision(date(2026, 4, 3)), None)
    with pytest.raises(ActivityError, match="ny version"):
        aktiviteter.edit_planned(db, task.id, Revision(date(2026, 4, 4)))


def test_correcting_done_work_makes_a_new_version_and_keeps_the_old(setup):
    db, task, ns = setup
    aktiviteter.carry_out(
        db, task.id, Revision(date(2026, 4, 3), doser={ns.id: Decimal(280)}), None
    )
    with pytest.raises(ActivityError, match="Intet er ændret"):
        aktiviteter.correct(
            db, task.id, Revision(date(2026, 4, 3), doser={ns.id: Decimal(280)}), None, None
        )
    new = aktiviteter.correct(
        db, task.id, Revision(date(2026, 4, 3), doser={ns.id: Decimal(250)}), "Vejet: 1,5 t", None
    )
    old = db.get(Aktivitet, task.id)
    assert new.id != old.id and new.erstatter_id == old.id and old.erstattet is not None
    assert dose_and_total(db, old.id) == (280.0, 1680.0)  # the old version is unchanged
    assert dose_and_total(db, new.id) == (250.0, 1500.0) and new.rettelse_grund == "Vejet: 1,5 t"
    assert db.scalars(
        select(AktivitetOmraade.omraade_id).where(AktivitetOmraade.aktivitet_id == new.id)
    ).all()
    rows = plan.done(db, S)
    assert [r.id for r in rows] == [new.id] and rows[0].rettet and rows[0].versioner == 2
    with pytest.raises(ActivityError, match="nyere version"):
        aktiviteter.correct(db, old.id, Revision(date(2026, 4, 2)), None, None)
    third = aktiviteter.correct(
        db, new.id, Revision(date(2026, 4, 2), doser={ns.id: Decimal(250)}), None, None
    )
    assert [v.id for v in aktiviteter.versions(db, third.id)] == [third.id, new.id, old.id]


def test_cancelling_keeps_the_row_with_a_reason(setup):
    db, task, ns = setup
    aktiviteter.carry_out(
        db, task.id, Revision(date(2026, 4, 3), doser={ns.id: Decimal(280)}), None
    )
    with pytest.raises(ActivityError, match="hvorfor"):
        aktiviteter.cancel(db, task.id, "  ", None)
    a = aktiviteter.cancel(db, task.id, "Registreret på forkert mark", None)
    assert (
        a.annulleret is not None and plan.done(db, S)[0].annulleret == "Registreret på forkert mark"
    )
    with pytest.raises(ActivityError, match="annulleret"):
        aktiviteter.correct(db, task.id, Revision(date(2026, 4, 2)), None, None)


def refused(db, sql: str, **params):
    nested = db.begin_nested()
    with pytest.raises(DBAPIError):
        db.execute(text(sql), params)
        db.flush()
    nested.rollback()


def test_the_database_refuses_to_rewrite_done_work(setup):
    db, task, ns = setup
    db.execute(
        text("UPDATE aktivitet SET dato = '2026-04-02' WHERE id = :i"), {"i": task.id}
    )  # planned: fine
    aktiviteter.carry_out(
        db, task.id, Revision(date(2026, 4, 3), doser={ns.id: Decimal(280)}), None
    )
    refused(db, "UPDATE aktivitet SET dato = '2026-01-01' WHERE id = :i", i=task.id)
    refused(db, "UPDATE aktivitet SET status = 'planlagt' WHERE id = :i", i=task.id)
    refused(db, "DELETE FROM aktivitet WHERE id = :i", i=task.id)
    refused(db, "UPDATE aktivitet_input SET dosis_pr_ha = 1 WHERE aktivitet_id = :i", i=task.id)
    refused(db, "DELETE FROM aktivitet_omraade WHERE aktivitet_id = :i", i=task.id)
    aktiviteter.correct(
        db, task.id, Revision(date(2026, 4, 3), doser={ns.id: Decimal(250)}), None, None
    )
    refused(db, "UPDATE aktivitet SET erstattet = now() WHERE id = :i", i=task.id)  # only once


def test_the_audit_log_can_only_be_added_to(db):
    db.add(AuditLog(handling="test", efter={"a": 1}))
    db.flush()
    refused(db, "UPDATE audit_log SET handling = 'x'")
    refused(db, "DELETE FROM audit_log")


def test_a_deleted_user_is_only_emptied_from_history(setup):
    from markregister.models import Bruger

    db, task, ns = setup
    who = Bruger(
        navn="Tidl.", email="tidl@example.com", kodeord_hash="x", totp_secret_krypteret="x"
    )
    other = Bruger(
        navn="Anden", email="anden@example.com", kodeord_hash="x", totp_secret_krypteret="x"
    )
    db.add_all([who, other])
    db.flush()
    db.add(AuditLog(handling="test", bruger_id=who.id))
    rev = Revision(date(2026, 4, 3), doser={ns.id: Decimal(280)})
    aktiviteter.carry_out(db, task.id, rev, who.id)
    db.delete(who)
    db.flush()
    assert db.scalar(select(AuditLog.bruger_id).where(AuditLog.handling == "test")) is None
    db.expire_all()
    assert db.get(Aktivitet, task.id).udfoert_af is None
    sql = "UPDATE aktivitet SET udfoert_af = :u WHERE id = :i"
    refused(db, sql, u=other.id, i=task.id)  # never someone else
    aktiviteter.cancel(db, task.id, "dobbelt registreret", other.id)  # cancelling sets who did it
