"""Scenarios (V19): a choice per field for a season (crop, irrigation, catch crop), worked out
like the plan (markplan.py) and compared with it.

A scenario starts as a copy of the plan's choices and is changed freely; the plan is only changed
when the user carries a scenario over to it (apply_to_plan), field by field, and fields whose
crop is locked (a done sowing) keep their crop.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister import markplan, plan, striber
from markregister.markplan import Choice, Result
from markregister.models import Afgroede, Dyrkningsomraade, MarkVersion, Scenarie, ScenarieMark

__all__ = ["Choice", "Result"]


class ScenarioError(ValueError):
    pass


def plan_crops(db: Session, saeson: int) -> dict[int, int | None]:
    """field id -> the plan's main crop this season."""
    return {m: c.kode for m, c in markplan.plan_choices(db, saeson).items()}


def create(db: Session, saeson: int, navn: str) -> Scenarie:
    navn = " ".join((navn or "").split())[:200]
    if not navn:
        raise ScenarioError("Giv scenariet et navn.")
    choices = markplan.plan_choices(db, saeson)
    if not choices:
        raise ScenarioError(f"Der er ingen marker i {saeson}.")
    s = Scenarie(saeson=saeson, navn=navn)
    db.add(s)
    db.flush()
    for mark_id, c in choices.items():
        db.add(
            ScenarieMark(
                scenarie_id=s.id, mark_id=mark_id, afgroede_kode=c.kode,
                vandes=c.vandes, efterafgroede=c.efterafgroede,
            )
        )  # fmt: skip
    db.flush()
    return s


def set_choices(db: Session, scenarie_id: int, choices: dict) -> None:
    """field id -> crop code or Choice."""
    s = db.get(Scenarie, scenarie_id)
    if s is None:
        raise ScenarioError("Scenariet findes ikke.")
    known = set(db.scalars(select(Afgroede.kode)))
    for mark_id, c in choices.items():
        c = markplan.as_choice(c)
        if c.kode is not None and c.kode not in known:
            raise ScenarioError(f"Ukendt afgrødekode {c.kode}.")
        row = db.get(ScenarieMark, (scenarie_id, mark_id))
        if row is None:
            raise ScenarioError("Marken hører ikke til scenariet.")
        row.afgroede_kode, row.vandes, row.efterafgroede = c.kode, c.vandes, c.efterafgroede
    db.flush()


set_crops = set_choices


def choices_of(db: Session, scenarie_id: int) -> dict[int, Choice]:
    rows = db.scalars(select(ScenarieMark).where(ScenarieMark.scenarie_id == scenarie_id))
    return {r.mark_id: Choice(r.afgroede_kode, r.vandes, r.efterafgroede) for r in rows}


def crops_of(db: Session, scenarie_id: int) -> dict[int, int | None]:
    return {m: c.kode for m, c in choices_of(db, scenarie_id).items()}


def delete(db: Session, scenarie_id: int) -> None:
    s = db.get(Scenarie, scenarie_id)
    if s is None:
        raise ScenarioError("Scenariet findes ikke.")
    db.delete(s)
    db.flush()


def evaluate(db: Session, saeson: int, choices: dict, navn: str, ctx=None) -> Result:
    return markplan.evaluate(db, saeson, choices, navn, ctx)


def apply_to_plan(db: Session, scenarie_id: int) -> tuple[list[str], list[str]]:
    """Carry the scenario over to the plan. Returns (fields changed, fields kept with why)."""
    s = db.get(Scenarie, scenarie_id)
    if s is None:
        raise ScenarioError("Scenariet findes ikke.")
    current = markplan.plan_choices(db, s.saeson)
    changed, kept = [], []
    for mark_id, c in choices_of(db, scenarie_id).items():
        v = db.scalar(
            select(MarkVersion).where(
                MarkVersion.mark_id == mark_id, MarkVersion.saeson == s.saeson
            )
        )
        if v is None:
            continue
        nr = v.mark.marknr
        if c.kode is not None and c.kode != current.get(mark_id, Choice(None)).kode:
            areas = list(
                db.scalars(
                    select(Dyrkningsomraade.id).where(Dyrkningsomraade.mark_version_id == v.id)
                )
            )
            try:
                with db.begin_nested():
                    plan.set_crop(db, s.saeson, areas, striber.CropInput(c.kode, None))
            except plan.PlanError as e:
                kept.append(f"Mark {nr}: {e}")
                continue
            changed.append(f"Mark {nr}")
        if (v.vandes, v.efterafgroede) != (c.vandes, c.efterafgroede):
            v.vandes, v.efterafgroede = c.vandes, c.efterafgroede
            if c.vandes:
                v.mark.kan_vandes = True
            if f"Mark {nr}" not in changed:
                changed.append(f"Mark {nr}")
    db.flush()
    return changed, kept
