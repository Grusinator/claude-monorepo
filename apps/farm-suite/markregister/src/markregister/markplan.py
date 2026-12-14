"""The crop plan (markplan): each dyrkningsområde's choice worked out with the models, and the
farm total. Since PO 2026-12-13 the plan is per area, not per markgrænse: a markgrænse with strips
of different crops is worked out strip by strip. The soil, history, yield estimate and the UMR
limit (shared by area) come from the area's markgrænse.

A choice per area is a crop, irrigation yes/no and a catch crop after harvest yes/no. For each:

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
    efterafgroeder,
    goedning,
    kvaelstof,
    kvaelstofkurver,
    marker,
    priser,
    saedskifte,
    tilskud,
    udbyttemodel,
    udvaskning,
    vanding,
    vandingsbehov,
)
from markregister import antagelser as A
from markregister.models import (
    Afgroede,
    Afgroedevalg,
    Dyrkningsomraade,
    Input,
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
    """P10: the area (or field) is kept out of the optimiser's suggestions: its own lock, else
    when the crop is perennial (willow, clover grass …)."""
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
    efterafgroede_navn: str = ""  # P14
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
    # P16: the nitrogen account per area: norm (the fertiliser quota), given, caught, leached
    n_norm_kg_ha: Decimal | None = None
    efterafgroede_kg_ha: float = 0.0
    udledning_kg_ha: float | None = None
    retention_pct: float | None = None
    # P16: irrigation from the norm (vandingsbehov) and its cost
    vanding_norm: object | None = None  # vandingsbehov.Norm, also when not irrigated
    vanding_mm: float = 0.0
    vanding_gange: float = 0.0
    vanding_kwh: Decimal = Decimal(0)
    vanding_kr: Decimal = Decimal(0)
    vanding_timer: Decimal = Decimal(0)
    vanding_forklaring: list = field(default_factory=list)
    udvaskning_forklaring: list = field(default_factory=list)
    saedskifte_point: int | None = None
    saedskifte_fund: list = field(default_factory=list)
    mangler: list = field(default_factory=list)
    omraade_id: int | None = None  # the dyrkningsområde worked out (PO 2026-12-13)
    omraade: str | None = None  # its name
    marknavn: str | None = None  # the markgrænse's name

    @property
    def id(self) -> int:
        """The unit's key in choices: the area, else the field."""
        return self.omraade_id if self.omraade_id is not None else self.mark_id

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
    # P16: the farm's nitrogen account and irrigation
    n_tildelt_kg: Decimal = Decimal(0)
    efterafgroede_kg: Decimal = Decimal(0)
    udvasket_kg: Decimal = Decimal(0)
    vanding_m3: Decimal = Decimal(0)
    vanding_kwh: Decimal = Decimal(0)
    vanding_kr: Decimal = Decimal(0)
    vanding_timer: Decimal = Decimal(0)
    vandet_ha: Decimal = Decimal(0)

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
        # the units of the plan: every area of the season with its markgrænse
        self.units = db.execute(
            select(Dyrkningsomraade, MarkVersion, Mark)
            .join(MarkVersion, MarkVersion.id == Dyrkningsomraade.mark_version_id)
            .join(Mark, Mark.id == MarkVersion.mark_id)
            .where(MarkVersion.saeson == saeson)
            .order_by(Mark.marknr, Dyrkningsomraade.sortering, Dyrkningsomraade.navn)
        ).all()
        self._history: dict | None = None
        self._rotations: dict = {}
        self.vandet = vanding.totals(db, saeson)  # mm registered (V24)
        self.a = A.of(db)  # the farm's assumptions (V25)
        self._estimates: dict = {}
        self._catch_names: dict | None = None  # P14: area id -> the plan's catch crop name
        self._next: dict | None = None  # P14: markgrænse id -> next season's crops
        self.catch_cache: dict = {}  # P14: templates and last sowing days
        self._catch_cost: dict = {}
        self.manure_kg_ha = goedning.manure_n_per_ha(db, saeson)  # P15: decides the catch effect
        self._cells: dict | None = None  # P16: field id -> DMI grid cell
        self._irrigator: list | None = None
        self.water_cache: dict = {}

    def water_setup(self, v: MarkVersion, kode: int) -> tuple[str | None, str, float]:
        """P16/P17: the field's DMI grid cell, the crop's profile and the root zone's water (mm)."""
        if self._cells is None:
            self._cells = vanding.cells(self.db, self.saeson)
        col = kvaelstof.column(self.soil(v)[0])
        prof = vanding.profile(self.groups.get(kode), self.names.get(kode))
        taw = float(self.a.AWC_MM_PER_DM.get(col, self.a.AWC_UNKNOWN) * self.a.ROOT_DM[prof])
        return self._cells.get(v.mark_id), prof, taw

    def water_norm(self, v: MarkVersion, kode: int):
        """P16: the irrigation norm of the crop on the field's soil and grid cell."""
        cell, prof, taw = self.water_setup(v, kode)
        key = ("norm", cell, prof, taw)
        if key not in self.water_cache:
            self.water_cache[key] = (
                vandingsbehov.norm(self.db, cell, prof, taw, self.saeson, self.a, self.water_cache)
                if cell else vandingsbehov.norm(self.db, "", prof, taw, 0, self.a)
            )  # fmt: skip
        return self.water_cache[key]

    @property
    def irrigator(self):
        if self._irrigator is None:
            self._irrigator = [vandingsbehov.irrigator(self.db)]
        return self._irrigator[0]

    def catch_name(self, area_id: int) -> str:
        """The catch crop named in the plan for the area ("" for none)."""
        if self._catch_names is None:
            self._catch_names = {
                o: (n or "") for o, n in self.db.execute(
                    select(Afgroedevalg.omraade_id, Afgroedevalg.efterafgroede))
            }  # fmt: skip
        return self._catch_names.get(area_id, "")

    def next_crops(self, mark_id: int) -> list[int]:
        if self._next is None:
            self._next = efterafgroeder.next_crops(self.db, self.saeson)
        return self._next.get(mark_id, [])

    def catch_cost(self, name: str) -> Decimal:
        """kr/ha for the catch crop: own seed with seeds per m², TKV and a price (a mixture) is
        the seed + sowing; else the standard (P14)."""
        if name not in self._catch_cost:
            cost = _d(self.a.CATCH_CROP_KR_HA)
            item = self.db.scalar(select(Input).where(
                Input.type == "froe", Input.navn == name, Input.arkiveret.is_(False)))  # fmt: skip
            if item is not None and item.froe_pr_m2 and item.tkv_g:
                price = goedning.unit_price(self.db, item.id)
                if price is not None:
                    kg_ha = _d(item.froe_pr_m2) * _d(item.tkv_g) / 100
                    cost = kg_ha * price + _d(self.a.CATCH_CROP_SOW_KR_HA)
            self._catch_cost[name] = cost
        return self._catch_cost[name]

    def estimate(self, v: MarkVersion, kode: int):
        key = (v.id, kode)
        if key not in self._estimates:
            self._estimates[key] = udbyttemodel.estimate(self.db, self.farm, v, self.saeson, kode)
        return self._estimates[key]

    def rotation(self, mark_id: int, kode: int | None):
        """(findings, score) for the crop on the field's history (V20); (None, None) without."""
        if self._history is None:
            self._history = {r.mark_id: r.folge for r in saedskifte.per_field(self.db, self.saeson)}
        key = (mark_id, kode)
        if key not in self._rotations:
            seq = [s for s in self._history.get(mark_id, []) if s[0] < self.saeson]
            if kode is None or mark_id not in self._history:
                self._rotations[key] = ([], None)
            else:
                seq.append((self.saeson, kode, self.names.get(kode, str(kode)), True))
                self._rotations[key] = saedskifte.check(seq, self.groups)
        return self._rotations[key]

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
    ctx: Context,
    v: MarkVersion,
    mark: Mark,
    choice: Choice,
    n_kg_ha: Decimal | None = None,
    area: Dyrkningsomraade | None = None,
    catch_name: str | None = None,
) -> FieldPlan:
    """`area`: the dyrkningsområde worked out (else the whole markgrænse). `n_kg_ha`: the kg N
    chosen on the board (P10); else the saved one, else the norm."""
    own = area if area is not None else v
    ha = Decimal(str(own.areal_ha or 0))
    kode = choice.kode
    fp = FieldPlan(
        v.mark_id, mark.marknr, ha, kode, ctx.names.get(kode) if kode else None,
        choice.vandes, choice.efterafgroede, mark.kan_vandes,
    )  # fmt: skip
    fp.marknavn = mark.navn
    if area is not None:
        fp.omraade_id, fp.omraade = area.id, area.navn
    fp.laast, fp.laast_valg = locked(own, kode), own.laast
    facts = ctx.facts.get(v.id)
    if facts is not None and facts.kvote_kg is not None:
        whole = Decimal(str(v.areal_ha or 0))
        share = ha / whole if area is not None and whole else Decimal(1)
        fp.udledning_graense_kg = _kr(facts.kvote_kg * share)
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
    if n_kg_ha is None and own.planlagt_n_kg_ha is not None:
        n_kg_ha = Decimal(own.planlagt_n_kg_ha)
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
    fp.n_norm_kg_ha = norm_ha
    fp.n_kvote_kg = _kr(norm_ha * ha)
    # costs (standard, see antagelser)
    a = ctx.a
    per_ha = _d(a.DIRECT_COSTS.get(group or "andet", 1500)) + n_ha * _d(a.N_KR_PER_KG)
    catch, factor, catch_why = "", 1.0, ""
    if choice.efterafgroede:
        catch = catch_name if catch_name is not None else (
            ctx.catch_name(area.id) if area is not None else "")  # fmt: skip
        factor, catch_why = efterafgroeder.timing(
            ctx.db, kode, catch, ctx.next_crops(v.mark_id), ctx.catch_cache, a)  # fmt: skip
        fp.efterafgroede_navn = catch
    if choice.efterafgroede and group in a.CATCH_CROP_GROUPS:
        per_ha += ctx.catch_cost(catch) if catch else _d(a.CATCH_CROP_KR_HA)
    if mark.kan_vandes or choice.vandes:  # P16: the norm from DMI's past seasons
        fp.vanding_norm = ctx.water_norm(v, kode)
    if choice.vandes:
        norm_w = fp.vanding_norm
        given = float(ctx.vandet.get(v.mark_id, 0))  # registered irrigation counts when more
        mm = max(norm_w.mm, given)
        times = norm_w.gange * mm / norm_w.mm if norm_w.mm else mm / float(a.IRRIGATION_DOSE_MM)
        c = vandingsbehov.cost(mm, ha, times, ctx.irrigator, a)
        fp.vanding_mm, fp.vanding_gange = mm, round(times, 1)
        fp.vanding_kwh, fp.vanding_kr, fp.vanding_timer = c.kwh, c.kr, c.timer
        fp.vanding_forklaring = c.forklaring
    fp.omkostning_kr = _kr(per_ha * ha + fp.vanding_kr)
    if fp.indtaegt_kr is not None:
        fp.db_kr = fp.indtaegt_kr - fp.omkostning_kr
    # leaching and emission (N applied = the quota: fertilised to the norm)
    lea = udvaskning.leaching(
        col, fp.afgroede or str(kode), group, choice.efterafgroede,
        float(n_ha), float(norm_ha), retention_pct=retention, code=kode, a=a,
        catch_factor=factor, catch_why=catch_why, manure_kg_ha=float(ctx.manure_kg_ha),
    )  # fmt: skip
    fp.udvaskning_kg_ha = lea.rodzone_kg_ha
    fp.udledning_kg_ha, fp.retention_pct = lea.udledning_kg_ha, lea.retention_pct
    fp.efterafgroede_kg_ha = lea.efterafgroede_kg_ha
    fp.udledning_kg = _kr(Decimal(str(lea.udledning_kg_ha)) * ha)
    fp.udvaskning_forklaring = lea.forklaring
    return fp


def evaluate(
    db: Session, saeson: int, choices: dict, navn: str, ctx: Context | None = None,
    n_valg: dict | None = None, efter: dict | None = None,
) -> Result:  # fmt: skip
    """`choices`, `n_valg` and `efter` (catch crop names; else the plan's) are keyed by
    dyrkningsområde (FieldPlan.id)."""
    ctx = ctx or Context(db, saeson)
    choices = {m: as_choice(c) for m, c in choices.items()}
    out = Result(navn, [])
    points, weight, quota = Decimal(0), Decimal(0), None
    for o, v, mark in ctx.units:
        n_given = (n_valg or {}).get(o.id)
        fp = field_plan(ctx, v, mark, choices.get(o.id, Choice(None)), n_given, o,
                        (efter or {}).get(o.id))  # fmt: skip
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
        out.n_tildelt_kg += _kr((fp.n_kg_ha or 0) * fp.areal_ha)
        out.udvasket_kg += _kr(Decimal(str(fp.udvaskning_kg_ha or 0)) * fp.areal_ha)
        out.efterafgroede_kg += _kr(Decimal(str(fp.efterafgroede_kg_ha)) * fp.areal_ha)
        if fp.vandes:
            out.vandet_ha += fp.areal_ha
            out.vanding_m3 += _kr(Decimal(str(fp.vanding_mm)) * 10 * fp.areal_ha)
            out.vanding_kwh += fp.vanding_kwh
            out.vanding_kr += fp.vanding_kr
            out.vanding_timer += fp.vanding_timer
        found, score = ctx.rotation(v.mark_id, fp.afgroede_kode)
        if score is not None:
            fp.saedskifte_point, fp.saedskifte_fund = score, found
            points += score * fp.areal_ha
            weight += fp.areal_ha
            out.alvorlige += sum(1 for f in found if f.alvor == saedskifte.SERIOUS)
    out.udledning_kvote_kg = quota
    out.tilskud_kr = tilskud.overview(db, saeson, out.marker).kr_opfyldt
    if weight:
        out.saedskifte_point = int(round(points / weight))
    return out


def plan_choices(db: Session, saeson: int) -> dict[int, Choice]:
    """dyrkningsområde id -> the plan's choice this season (its crop, irrigation, catch crop: its
    own flag, or a catch crop named on its crop)."""
    rows = db.execute(
        select(Dyrkningsomraade, Afgroedevalg)
        .join(MarkVersion, MarkVersion.id == Dyrkningsomraade.mark_version_id)
        .outerjoin(Afgroedevalg, Afgroedevalg.omraade_id == Dyrkningsomraade.id)
        .where(MarkVersion.saeson == saeson)
    ).all()
    return {
        o.id: Choice(
            c.hovedafgroede_kode if c else None,
            bool(o.vandes),
            bool(o.efterafgroede or (c is not None and c.efterafgroede)),
        )
        for o, c in rows
    }


class PlanError(ValueError):
    pass


def sync_field(db: Session, v: MarkVersion) -> None:
    """The markgrænse's summary of its areas (PO 2026-12-13): irrigated or with a catch crop when
    any of its areas is, for the pages that read it per field (irrigation, reporting). An area that
    is irrigated means the field can be."""
    own = select(Dyrkningsomraade).where(Dyrkningsomraade.mark_version_id == v.id)
    areas = list(db.scalars(own))
    v.vandes = any(o.vandes for o in areas)
    v.efterafgroede = any(o.efterafgroede for o in areas)
    if v.vandes:
        v.mark.kan_vandes = True
    db.flush()
