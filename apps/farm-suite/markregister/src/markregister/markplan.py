"""The field plan (markplan): each field's choice worked out with the models, and the farm total.

A choice per field is a crop, irrigation yes/no and a catch crop after harvest yes/no. For each:

- yield: the yield model (V12), on sand times the regulation's irrigated/non-irrigated yield ratio
  when irrigated;
- price: the farm's own or the public price (V17/V18);
- costs: standard direct costs per crop group + the N quota at the N price + catch crop +
  irrigation (antagelser.py; the planned mm, or the mm registered on the irrigation page when
  more), so choices can be compared before any pass is planned;
- N: the norm (irrigated column when irrigated) less the preceding crop (V9);
- leaching and emission to the coast (V14, udvaskning.py) against the field's UMR limit;
- rotation score (V20).

The same function works out the plan (its crops, irrigation and catch crops), a scenario (V19)
and every candidate the optimiser (V21) weighs.
"""

from dataclasses import dataclass, field
from decimal import Decimal
from typing import NamedTuple

from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister import (
    afgroedeprofiler,
    kvaelstof,
    kvaelstofkurver,
    marker,
    priser,
    saedskifte,
    tilskud,
    udbyttemodel,
    udvaskning,
    vanding,
)
from markregister import antagelser as A
from markregister.models import (
    Afgroede,
    Afgroedevalg,
    Dyrkningsomraade,
    Mark,
    MarkFakta,
    MarkVersion,
)

NO_INCOME = {"brak", "natur", "skov"}  # no sale expected: not counted as missing
SAND = {"uvandet_grovsand", "uvandet_finsand"}


class Choice(NamedTuple):
    kode: int | None
    vandes: bool = False
    efterafgroede: bool = False


def locked(v, kode: int | None) -> bool:
    """P10: the field is kept out of the optimiser's suggestions: its own lock, else when the crop
    is perennial (willow, clover grass …)."""
    if v.laast is not None:
        return bool(v.laast)
    return afgroedeprofiler.is_perennial(kode)


def as_choice(c) -> Choice:
    return c if isinstance(c, Choice) else Choice(c)


@dataclass
class FieldPlan:
    mark_id: int
    marknr: str
    areal_ha: Decimal
    afgroede_kode: int | None
    afgroede: str | None
    vandes: bool = False
    efterafgroede: bool = False
    kan_vandes: bool = False
    udbytte_t_ha: float | None = None
    udbytte_antaget: bool = False  # P10: from the assumed curve (afgroedeprofiler)
    pris_antaget: bool = False  # P10: an assumed price
    laast: bool = False  # P10: kept out of the optimiser's suggestions
    laast_valg: bool | None = None  # the field's own setting (None: from the crop)
    vanding_faktor: float = 1.0
    pris_kr_t: Decimal | None = None
    pris_offentlig: bool = False
    indtaegt_kr: Decimal | None = None
    omkostning_kr: Decimal = Decimal(0)
    db_kr: Decimal | None = None
    n_kvote_kg: Decimal | None = None
    n_kg_ha: Decimal | None = None
    udvaskning_kg_ha: float | None = None
    udledning_kg: Decimal | None = None
    udledning_graense_kg: Decimal | None = None  # the field's share of the farm's UMR quota
    udvaskning_forklaring: list = field(default_factory=list)
    saedskifte_point: int | None = None
    saedskifte_fund: list = field(default_factory=list)
    mangler: list = field(default_factory=list)

    @property
    def over_graensen(self) -> bool:
        return (
            self.udledning_kg is not None
            and self.udledning_graense_kg is not None
            and self.udledning_kg > self.udledning_graense_kg
        )


@dataclass
class Result:
    navn: str
    marker: list
    indtaegt_kr: Decimal = Decimal(0)
    omkostning_kr: Decimal = Decimal(0)
    db_kr: Decimal = Decimal(0)
    n_kvote_kg: Decimal = Decimal(0)
    udledning_kg: Decimal = Decimal(0)
    udledning_kvote_kg: Decimal | None = None  # the farm's UMR quota (fields with a limit)
    saedskifte_point: int | None = None  # area-weighted mean
    alvorlige: int = 0
    mangler: int = 0  # fields without income figures
    afgroeder: dict = field(default_factory=dict)  # crop name -> ha
    tilskud_kr: Decimal = Decimal(0)  # area subsidies the plan meets (conventional)

    @property
    def db_med_tilskud_kr(self) -> Decimal:
        return self.db_kr + self.tilskud_kr

    @property
    def udledning_rest_kg(self) -> Decimal | None:
        if self.udledning_kvote_kg is None:
            return None
        return self.udledning_kvote_kg - self.udledning_kg


def _d(x) -> Decimal:
    return Decimal(str(x))


class Context:
    """What every field's calculation needs, read once per page."""

    def __init__(self, db: Session, saeson: int):
        self.db, self.saeson = db, saeson
        self.farm = marker.default_farm(db)
        self.form = priser.farm_form(db)  # P10: an organic farm plans with organic prices
        self.own, self.public = priser.plan_prices(db), priser.public_prices(db, self.form)
        self.names = dict(db.execute(select(Afgroede.kode, Afgroede.navn)).all())
        self.groups = dict(db.execute(select(Afgroede.kode, Afgroede.gruppe)).all())
        self.fields = db.execute(
            select(MarkVersion, Mark)
            .join(Mark, Mark.id == MarkVersion.mark_id)
            .where(MarkVersion.saeson == saeson)
            .order_by(Mark.marknr)
        ).all()
        self.facts = {v.id: db.get(MarkFakta, v.id) for v, _ in self.fields}
        self.vandet = vanding.totals(db, saeson)  # mm registered (V24)
        self.a = A.of(db)  # the farm's assumptions (V25)
        self._estimates: dict = {}

    def estimate(self, v: MarkVersion, kode: int):
        key = (v.id, kode)
        if key not in self._estimates:
            self._estimates[key] = udbyttemodel.estimate(self.db, self.farm, v, self.saeson, kode)
        return self._estimates[key]

    def soil(self, v: MarkVersion) -> tuple[int | None, int | None, float | None]:
        """(JB, preceding crop, retention %) of the field."""
        f = self.facts.get(v.id)
        if f is None:
            return None, None, None
        prev = None
        if f.historik:
            last = next((h for h in f.historik if h["aar"] == self.saeson - 1), None)
            prev = last["kode"] if last else None
        ret = float(f.retention_pct) if f.retention_pct is not None else None
        return f.dominerende_jb, prev, ret


def _kr(x) -> Decimal:
    return Decimal(str(x)).quantize(Decimal("1"))


def field_plan(
    ctx: Context, v: MarkVersion, mark: Mark, choice: Choice, n_kg_ha: Decimal | None = None
) -> FieldPlan:
    """`n_kg_ha`: the kg N chosen on the board (P10); else the field's saved one, else the norm."""
    ha = Decimal(str(v.areal_ha or 0))
    kode = choice.kode
    fp = FieldPlan(
        v.mark_id, mark.marknr, ha, kode, ctx.names.get(kode) if kode else None,
        choice.vandes, choice.efterafgroede, mark.kan_vandes,
    )  # fmt: skip
    fp.laast, fp.laast_valg = locked(v, kode), v.laast
    facts = ctx.facts.get(v.id)
    if facts is not None and facts.kvote_kg is not None:
        fp.udledning_graense_kg = _kr(facts.kvote_kg)
    if kode is None:
        fp.mangler.append("ingen afgrøde")
        return fp
    group = ctx.groups.get(kode)
    jb, prev, retention = ctx.soil(v)
    col = kvaelstof.column(jb)
    # yield and price
    est = ctx.estimate(v, kode)
    profile = afgroedeprofiler.for_code(kode)
    n = kvaelstof.norm(ctx.saeson, kode, jb, prev, choice.vandes and jb is not None and jb <= 4)
    norm_ha = n.kvote_kg_ha if n.kvote_kg_ha is not None else Decimal(0)
    if n_kg_ha is None and v.planlagt_n_kg_ha is not None:
        n_kg_ha = Decimal(v.planlagt_n_kg_ha)
    n_ha = norm_ha if n_kg_ha is None else Decimal(n_kg_ha)
    curve = kvaelstofkurver.curve_for(ctx.db, kode, ctx.form) if profile is not None else None
    if est.forventet_t_ha is None and curve is not None:
        # P10: no statistics for the crop: the assumed curve at the chosen N (the norm)
        fp.udbytte_t_ha = round(curve.udbytte(float(n_ha)), 2)
        fp.udbytte_antaget = True
    elif est.forventet_t_ha is not None:
        fp.udbytte_t_ha = est.forventet_t_ha
        if choice.vandes and col in SAND:
            row = kvaelstof.table(kvaelstof.period_for(ctx.saeson)[0]).get(kode)
            if row and row.get("udbytte_vandet_sand") and row.get(f"udbytte_{col}"):
                fp.vanding_faktor = round(
                    float(row["udbytte_vandet_sand"]) / float(row[f"udbytte_{col}"]), 3
                )
                fp.udbytte_t_ha = round(fp.udbytte_t_ha * fp.vanding_faktor, 2)
        if curve is not None and n_ha != norm_ha and curve.udbytte(float(norm_ha)) > 0:
            # P10: the estimate is at the norm; another N moves it along the crop's curve
            ratio = curve.udbytte(float(n_ha)) / curve.udbytte(float(norm_ha))
            fp.udbytte_t_ha = round(fp.udbytte_t_ha * ratio, 2)
    price = priser.price_for(ctx.db, kode, ctx.own, ctx.form, public=ctx.public)
    if price is not None:
        fp.pris_kr_t, fp.pris_offentlig = price.kr_pr_t, price.offentlig
        fp.pris_antaget = price.antaget
    if fp.udbytte_t_ha is not None and fp.pris_kr_t is not None:
        fp.indtaegt_kr = _kr(Decimal(str(fp.udbytte_t_ha)) * fp.pris_kr_t * ha)
    elif group in NO_INCOME:
        fp.indtaegt_kr = Decimal(0)
    else:
        fp.mangler.append("udbytte" if fp.udbytte_t_ha is None else "pris")
    # nitrogen: the quota follows the norm, the cost and leaching the N given
    fp.n_kg_ha = n_ha
    fp.n_kvote_kg = _kr(norm_ha * ha)
    # costs (standard, see antagelser)
    a = ctx.a
    per_ha = _d(a.DIRECT_COSTS.get(group or "andet", 1500)) + n_ha * _d(a.N_KR_PER_KG)
    if choice.efterafgroede and group in a.CATCH_CROP_GROUPS:
        per_ha += _d(a.CATCH_CROP_KR_HA)
    if choice.vandes:
        mm = max(v.vanding_mm or a.IRRIGATION_MM, ctx.vandet.get(v.mark_id, 0))  # given counts
        per_ha += _d(mm) * _d(a.IRRIGATION_KR_PER_MM_HA)
    fp.omkostning_kr = _kr(per_ha * ha)
    if fp.indtaegt_kr is not None:
        fp.db_kr = fp.indtaegt_kr - fp.omkostning_kr
    # leaching and emission (N applied = the quota: fertilised to the norm)
    lea = udvaskning.leaching(
        col, fp.afgroede or str(kode), group, choice.efterafgroede,
        float(n_ha), float(norm_ha), retention_pct=retention, code=kode, a=a,
    )  # fmt: skip
    fp.udvaskning_kg_ha = lea.rodzone_kg_ha
    fp.udledning_kg = _kr(Decimal(str(lea.udledning_kg_ha)) * ha)
    fp.udvaskning_forklaring = lea.forklaring
    return fp


def evaluate(
    db: Session, saeson: int, choices: dict, navn: str, ctx: Context | None = None,
    n_valg: dict | None = None,
) -> Result:  # fmt: skip
    ctx = ctx or Context(db, saeson)
    choices = {m: as_choice(c) for m, c in choices.items()}
    rotation = {
        r.mark_id: r
        for r in saedskifte.per_field(db, saeson, {m: c.kode for m, c in choices.items() if c.kode})
    }
    out = Result(navn, [])
    points, weight, quota = Decimal(0), Decimal(0), None
    for v, mark in ctx.fields:
        n_given = (n_valg or {}).get(v.mark_id)
        fp = field_plan(ctx, v, mark, choices.get(v.mark_id, Choice(None)), n_given)
        out.marker.append(fp)
        if fp.udledning_graense_kg is not None:
            quota = (quota or Decimal(0)) + fp.udledning_graense_kg
        if fp.afgroede_kode is None:
            continue
        out.afgroeder[fp.afgroede] = out.afgroeder.get(fp.afgroede, Decimal(0)) + fp.areal_ha
        if fp.indtaegt_kr is None:
            out.mangler += 1
        else:
            out.indtaegt_kr += fp.indtaegt_kr
            out.db_kr += fp.db_kr
        out.omkostning_kr += fp.omkostning_kr
        out.n_kvote_kg += fp.n_kvote_kg or 0
        out.udledning_kg += fp.udledning_kg or 0
        rot = rotation.get(v.mark_id)
        if rot and rot.score is not None:
            fp.saedskifte_point, fp.saedskifte_fund = rot.score, rot.fund
            points += rot.score * fp.areal_ha
            weight += fp.areal_ha
            out.alvorlige += sum(1 for f in rot.fund if f.alvor == saedskifte.SERIOUS)
    out.udledning_kvote_kg = quota
    out.tilskud_kr = tilskud.overview(db, saeson, out.marker).kr_opfyldt
    if weight:
        out.saedskifte_point = int(round(points / weight))
    return out


def plan_choices(db: Session, saeson: int) -> dict[int, Choice]:
    """field id -> the plan's choice this season (main crop, irrigation, catch crop: the field's
    own flag, or a catch crop named on one of its areas)."""
    with_catch = set(
        db.scalars(
            select(Dyrkningsomraade.mark_version_id)
            .join(Afgroedevalg, Afgroedevalg.omraade_id == Dyrkningsomraade.id)
            .where(Afgroedevalg.efterafgroede.is_not(None))
        )
    )
    return {
        v.mark_id: Choice(
            kvaelstof._main_crop(db, v.id), v.vandes, v.efterafgroede or v.id in with_catch
        )
        for v in db.scalars(select(MarkVersion).where(MarkVersion.saeson == saeson))
    }


class PlanError(ValueError):
    pass


def set_field(
    db: Session, saeson: int, mark_id: int, vandes: bool, vanding_mm: int | None,
    efterafgroede: bool, kan_vandes: bool, laast: bool | None = None,
) -> MarkVersion:  # fmt: skip
    v = db.scalar(
        select(MarkVersion).where(MarkVersion.mark_id == mark_id, MarkVersion.saeson == saeson)
    )
    if v is None:
        raise PlanError("Marken findes ikke i året.")
    if vanding_mm is not None and not 0 <= vanding_mm <= 500:
        raise PlanError("Vandmængden skal være mellem 0 og 500 mm.")
    mark = db.get(Mark, mark_id)
    mark.kan_vandes = kan_vandes or vandes
    v.vandes, v.vanding_mm, v.efterafgroede = vandes, vanding_mm if vandes else None, efterafgroede
    v.laast = laast
    db.flush()
    return v
