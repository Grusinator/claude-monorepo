"""Scenarios (V19): a choice per dyrkningsområde for a season (crop, irrigation, catch crop),
worked out like the plan (markplan.py) and compared with it. Per area since PO 2026-12-13.

A scenario starts as a copy of the plan's choices and is changed freely; the plan is only changed
when the user carries a scenario over to it (apply_to_plan), area by area, and areas whose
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
    """area id -> the plan's crop this season."""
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
    fields = dict(db.execute(
        select(Dyrkningsomraade.id, MarkVersion.mark_id)
        .join(MarkVersion, MarkVersion.id == Dyrkningsomraade.mark_version_id)
        .where(Dyrkningsomraade.id.in_(list(choices)))).all())  # fmt: skip
    for area_id, c in choices.items():
        db.add(
            ScenarieMark(
                scenarie_id=s.id, omraade_id=area_id, mark_id=fields[area_id], afgroede_kode=c.kode,
                vandes=c.vandes, efterafgroede=c.efterafgroede,
            )
        )  # fmt: skip
    db.flush()
    return s


def set_choices(db: Session, scenarie_id: int, choices: dict) -> None:
    """area id -> crop code or Choice."""
    s = db.get(Scenarie, scenarie_id)
    if s is None:
        raise ScenarioError("Scenariet findes ikke.")
    known = set(db.scalars(select(Afgroede.kode)))
    for area_id, c in choices.items():
        c = markplan.as_choice(c)
        if c.kode is not None and c.kode not in known:
            raise ScenarioError(f"Ukendt afgrødekode {c.kode}.")
        row = db.get(ScenarieMark, (scenarie_id, area_id))
        if row is None:
            raise ScenarioError("Området hører ikke til scenariet.")
        row.afgroede_kode, row.vandes, row.efterafgroede = c.kode, c.vandes, c.efterafgroede
    db.flush()


set_crops = set_choices


def choices_of(db: Session, scenarie_id: int) -> dict[int, Choice]:
    rows = db.scalars(select(ScenarieMark).where(ScenarieMark.scenarie_id == scenarie_id))
    return {r.omraade_id: Choice(r.afgroede_kode, r.vandes, r.efterafgroede) for r in rows}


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
    """Carry the scenario over to the plan. Returns (areas changed, areas kept with why)."""
    s = db.get(Scenarie, scenarie_id)
    if s is None:
        raise ScenarioError("Scenariet findes ikke.")
    current = markplan.plan_choices(db, s.saeson)
    changed, kept, fields = [], [], set()
    for area_id, c in choices_of(db, scenarie_id).items():
        o = db.get(Dyrkningsomraade, area_id)
        if o is None or o.mark_version_id is None:
            continue  # split or joined away since
        v = db.get(MarkVersion, o.mark_version_id)
        if v.saeson != s.saeson:
            continue
        label = f"Område {o.navn}"
        if c.kode is not None and c.kode != current.get(area_id, Choice(None)).kode:
            try:
                with db.begin_nested():
                    plan.set_crop(db, s.saeson, [area_id], striber.CropInput(c.kode, None))
            except plan.PlanError as e:
                kept.append(f"{label}: {e}")
                continue
            changed.append(label)
        if (o.vandes, o.efterafgroede) != (c.vandes, c.efterafgroede):
            o.vandes, o.efterafgroede = c.vandes, c.efterafgroede
            if label not in changed:
                changed.append(label)
        fields.add(v)
    for v in fields:
        markplan.sync_field(db, v)
    db.flush()
    return changed, kept
