"""Scenarios (V19): a crop per field for a season, worked out like the plan and compared with it.

A scenario starts as a copy of the plan's main crops and is changed freely; the plan itself is
never touched. Each one is worked out with the same parts as the rest: expected yield (V12) x the
price to plan with (V17/V18), the N quota after the norms (V9) and the rotation score (V20).
Costs are not in the comparison yet (a scenario has no passes), so it compares income.
"""

from dataclasses import dataclass, field
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister import kvaelstof, marker, priser, saedskifte, udbyttemodel
from markregister.models import Afgroede, Mark, MarkFakta, MarkVersion, Scenarie, ScenarieMark

NO_INCOME = {"brak", "natur", "skov"}  # no sale expected: not counted as missing


class ScenarioError(ValueError):
    pass


def plan_crops(db: Session, saeson: int) -> dict[int, int | None]:
    """field id -> the plan's main crop this season."""
    return {
        v.mark_id: kvaelstof._main_crop(db, v.id)
        for v in db.scalars(select(MarkVersion).where(MarkVersion.saeson == saeson))
    }


def create(db: Session, saeson: int, navn: str) -> Scenarie:
    navn = " ".join((navn or "").split())[:200]
    if not navn:
        raise ScenarioError("Giv scenariet et navn.")
    crops = plan_crops(db, saeson)
    if not crops:
        raise ScenarioError(f"Der er ingen marker i {saeson}.")
    s = Scenarie(saeson=saeson, navn=navn)
    db.add(s)
    db.flush()
    for mark_id, kode in crops.items():
        db.add(ScenarieMark(scenarie_id=s.id, mark_id=mark_id, afgroede_kode=kode))
    db.flush()
    return s


def set_crops(db: Session, scenarie_id: int, crops: dict[int, int | None]) -> None:
    s = db.get(Scenarie, scenarie_id)
    if s is None:
        raise ScenarioError("Scenariet findes ikke.")
    known = set(db.scalars(select(Afgroede.kode)))
    for mark_id, kode in crops.items():
        if kode is not None and kode not in known:
            raise ScenarioError(f"Ukendt afgrødekode {kode}.")
        row = db.get(ScenarieMark, (scenarie_id, mark_id))
        if row is None:
            raise ScenarioError("Marken hører ikke til scenariet.")
        row.afgroede_kode = kode
    db.flush()


def crops_of(db: Session, scenarie_id: int) -> dict[int, int | None]:
    return dict(
        db.execute(
            select(ScenarieMark.mark_id, ScenarieMark.afgroede_kode).where(
                ScenarieMark.scenarie_id == scenarie_id
            )
        ).all()
    )


def delete(db: Session, scenarie_id: int) -> None:
    s = db.get(Scenarie, scenarie_id)
    if s is None:
        raise ScenarioError("Scenariet findes ikke.")
    db.delete(s)
    db.flush()


@dataclass
class FieldResult:
    mark_id: int
    marknr: str
    areal_ha: Decimal
    afgroede_kode: int | None
    afgroede: str | None
    udbytte_t_ha: float | None = None
    pris_kr_t: Decimal | None = None
    indtaegt_kr: Decimal | None = None
    n_kvote_kg: Decimal | None = None
    saedskifte_point: int | None = None
    saedskifte_fund: list = field(default_factory=list)


@dataclass
class Result:
    navn: str
    marker: list
    indtaegt_kr: Decimal = Decimal(0)
    n_kvote_kg: Decimal = Decimal(0)
    saedskifte_point: int | None = None  # area-weighted mean
    alvorlige: int = 0
    mangler: int = 0  # fields without income (no estimate or price)
    afgroeder: dict = field(default_factory=dict)  # crop name -> ha


def evaluate(db: Session, saeson: int, crops: dict[int, int | None], navn: str) -> Result:
    farm = marker.default_farm(db)
    own, public = priser.plan_prices(db), priser.public_prices(db)
    names = dict(db.execute(select(Afgroede.kode, Afgroede.navn)).all())
    groups = dict(db.execute(select(Afgroede.kode, Afgroede.gruppe)).all())
    rotation = {
        r.mark_id: r
        for r in saedskifte.per_field(db, saeson, {m: c for m, c in crops.items() if c})
    }
    out = Result(navn, [])
    points, weight = Decimal(0), Decimal(0)
    for v, nr in db.execute(
        select(MarkVersion, Mark.marknr)
        .join(Mark, Mark.id == MarkVersion.mark_id)
        .where(MarkVersion.saeson == saeson)
        .order_by(Mark.marknr)
    ).all():
        kode = crops.get(v.mark_id)
        ha = Decimal(str(v.areal_ha or 0))
        fr = FieldResult(v.mark_id, nr, ha, kode, names.get(kode) if kode else None)
        out.marker.append(fr)
        if kode is None:
            continue
        out.afgroeder[fr.afgroede] = out.afgroeder.get(fr.afgroede, Decimal(0)) + ha
        est = udbyttemodel.estimate(db, farm, v, saeson, kode)
        price = priser.price_for(db, kode, own, public=public)
        fr.udbytte_t_ha = est.forventet_t_ha
        fr.pris_kr_t = price.kr_pr_t if price else None
        if fr.udbytte_t_ha is not None and fr.pris_kr_t is not None:
            fr.indtaegt_kr = (Decimal(str(fr.udbytte_t_ha)) * fr.pris_kr_t * ha).quantize(
                Decimal("1")
            )
            out.indtaegt_kr += fr.indtaegt_kr
        elif groups.get(kode) not in NO_INCOME:
            out.mangler += 1
        facts = db.get(MarkFakta, v.id)
        jb = facts.dominerende_jb if facts else None
        prev = None
        if facts and facts.historik:
            last = next((h for h in facts.historik if h["aar"] == saeson - 1), None)
            prev = last["kode"] if last else None
        n = kvaelstof.norm(saeson, kode, jb, prev)
        if n.kvote_kg_ha is not None:
            fr.n_kvote_kg = (n.kvote_kg_ha * ha).quantize(Decimal("1"))
            out.n_kvote_kg += fr.n_kvote_kg
        rot = rotation.get(v.mark_id)
        if rot and rot.score is not None:
            fr.saedskifte_point, fr.saedskifte_fund = rot.score, rot.fund
            points += rot.score * ha
            weight += ha
            out.alvorlige += sum(1 for f in rot.fund if f.alvor == saedskifte.SERIOUS)
    if weight:
        out.saedskifte_point = int(round(points / weight))
    return out
