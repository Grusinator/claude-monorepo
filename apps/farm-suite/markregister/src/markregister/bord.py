"""The planning board (P10 part 4): try changes on the season's plan before saving them.

A draft is the saved plan's choices (markplan.plan_choices) with the board's changes laid over:
a field's crop, irrigation, catch crop and kg N per ha. Both are worked out with the same context
(markplan.evaluate), so every field and the totals show + and - against the plan. Nothing is
written until `save`. The optimiser's plan comes as single changes (`suggestions`), one per field,
to take or leave. Hours and costs come from the first fitting template of each field's crop
(skabeloner.for_crop) and the farm's machines, else the proposed figures (maskiner.PROPOSED).
"""

from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal
from typing import NamedTuple

from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister import (
    antagelser,
    kvaelstof,
    kvaelstofkurver,
    markplan,
    maskiner,
    optimering,
    plan,
    priser,
    skabeloner,
    striber,
)
from markregister.markplan import Choice, FieldPlan, Result
from markregister.models import Dyrkningsomraade, MarkVersion, Maskine

ZERO = Decimal(0)


def _z(x) -> Decimal:
    return Decimal(str(x)) if x is not None else ZERO


@dataclass
class Row:
    mark_id: int
    plan: FieldPlan
    kladde: FieldPlan
    valg: Choice

    @property
    def aendret(self) -> bool:
        p, k = self.plan, self.kladde
        return (p.afgroede_kode, p.vandes, p.efterafgroede, p.n_kg_ha) != (
            k.afgroede_kode, k.vandes, k.efterafgroede, k.n_kg_ha)  # fmt: skip

    @property
    def delta_db_kr(self) -> Decimal:
        return _z(self.kladde.db_kr) - _z(self.plan.db_kr)

    @property
    def delta_udbytte_t_ha(self) -> Decimal:
        return _z(self.kladde.udbytte_t_ha) - _z(self.plan.udbytte_t_ha)

    @property
    def delta_n_kg(self) -> Decimal:
        ha = self.kladde.areal_ha
        return (_z(self.kladde.n_kg_ha) - _z(self.plan.n_kg_ha)) * ha

    @property
    def delta_udledning_kg(self) -> Decimal:
        return _z(self.kladde.udledning_kg) - _z(self.plan.udledning_kg)

    @property
    def delta_point(self) -> int:
        return (self.kladde.saedskifte_point or 0) - (self.plan.saedskifte_point or 0)


@dataclass
class Board:
    saeson: int
    plan: Result
    kladde: Result
    rows: list[Row]

    def row(self, mark_id: int) -> Row:
        return next(r for r in self.rows if r.mark_id == mark_id)

    @property
    def aendret(self) -> bool:
        return any(r.aendret for r in self.rows)

    @property
    def delta_db_kr(self) -> Decimal:
        return self.kladde.db_kr - self.plan.db_kr

    @property
    def delta_udledning_kg(self) -> Decimal:
        return self.kladde.udledning_kg - self.plan.udledning_kg

    @property
    def delta_n_kg(self) -> Decimal:
        return sum((r.delta_n_kg for r in self.rows), ZERO)

    @property
    def delta_point(self) -> int:
        return (self.kladde.saedskifte_point or 0) - (self.plan.saedskifte_point or 0)


def draft(db: Session, saeson: int, changes: dict) -> dict[int, Choice]:
    """The plan's choices with the board's changes laid over."""
    out = dict(markplan.plan_choices(db, saeson))
    out.update({m: markplan.as_choice(c) for m, c in changes.items()})
    return out


def compute(db: Session, saeson: int, changes: dict, n: dict | None = None,
            ctx: markplan.Context | None = None) -> Board:  # fmt: skip
    ctx = ctx or markplan.Context(db, saeson)
    saved = markplan.plan_choices(db, saeson)
    choices = draft(db, saeson, changes)
    before = markplan.evaluate(db, saeson, saved, "Planen", ctx)
    after = markplan.evaluate(db, saeson, choices, "Kladden", ctx, n_valg=n or {})
    by_id = {fp.mark_id: fp for fp in before.marker}
    rows = [Row(fp.mark_id, by_id[fp.mark_id], fp, choices.get(fp.mark_id, Choice(None)))
            for fp in after.marker]  # fmt: skip
    return Board(saeson, before, after, rows)


def swap(choices: dict[int, Choice], a: int, b: int) -> dict[int, Choice]:
    """The two fields swap crops; irrigation and catch crop stay with each field."""
    out = dict(choices)
    ca, cb = out.get(a, Choice(None)), out.get(b, Choice(None))
    out[a], out[b] = ca._replace(kode=cb.kode), cb._replace(kode=ca.kode)
    return out


class NoSolution(Exception):
    """The optimiser found no plan under the ceiling; the board is left as it is."""


@dataclass
class Change:
    mark_id: int
    marknr: str
    fra: Choice
    til: Choice
    tekst: str
    delta_db_kr: Decimal
    delta_udledning_kg: Decimal


def _describe(fra: Choice, til: Choice, names: dict) -> str:
    out = []
    if fra.kode != til.kode:
        out.append(f"{names.get(fra.kode, '–')} → {names.get(til.kode, '–')}")
    if fra.efterafgroede != til.efterafgroede:
        out.append("med efterafgrøde" if til.efterafgroede else "uden efterafgrøde")
    if fra.vandes != til.vandes:
        out.append("vandes" if til.vandes else "vandes ikke")
    return ", ".join(out)


def suggestions(
    db: Session, saeson: int, choices: dict[int, Choice], ceiling: Decimal | None = None,
    notes: list | None = None,
) -> list[Change]:  # fmt: skip
    """The optimiser's plan as single changes against the draft, best gross margin first.
    The optimiser's notes (the crop share ceiling) are added to `notes`."""
    s = optimering.suggest(db, saeson, ceiling)
    if notes is not None:
        notes.extend(s.noter)
    if not s.muligt:
        raise NoSolution("Beregneren fandt ingen plan under udledningskvoten. Intet er ændret.")
    ctx = markplan.Context(db, saeson)
    now = {fp.mark_id: fp for fp in markplan.evaluate(db, saeson, choices, "Kladden", ctx).marker}
    out = []
    for mark_id, option in s.valg.items():
        fra = choices.get(mark_id, Choice(None))
        if option.choice == fra or mark_id not in now:
            continue
        fp = now[mark_id]
        out.append(Change(
            mark_id, fp.marknr, fra, option.choice, _describe(fra, option.choice, ctx.names),
            option.db_kr - _z(fp.db_kr), option.udledning_kg - _z(fp.udledning_kg),
        ))  # fmt: skip
    return sorted(out, key=lambda c: -c.delta_db_kr)


@dataclass
class Work:
    timer: Decimal = ZERO
    timer_pr_maaned: dict = field(default_factory=dict)  # month -> hours
    diesel_l: Decimal = ZERO
    diesel_kr: Decimal = ZERO
    maskinstation_kr: Decimal = ZERO
    egne_kr: Decimal = ZERO
    foreslaaet: bool = False
    mangler: list = field(default_factory=list)


def work(db: Session, saeson: int, choices: dict[int, Choice]) -> Work:
    """Hours (in all and per month) and costs kept apart: diesel, contractor, own machines."""
    a = antagelser.of(db)
    machines = maskiner.active(db)
    out, months = Work(), defaultdict(lambda: ZERO)
    fields = db.scalars(select(MarkVersion).where(MarkVersion.saeson == saeson)).all()
    for v in fields:
        c = choices.get(v.mark_id)
        if c is None or c.kode is None:
            continue
        templates = skabeloner.for_crop(db, c.kode)
        if not templates:
            out.mangler.append(f"Mark {v.mark.marknr}: ingen skabelon")
            continue
        for s in templates[0].trin:
            if s.type == "vanding" and not c.vandes:
                continue
            m = next((x for x in machines if x.id == s.maskine_id), None) or next(
                (x for x in machines if s.maskintype and x.kategori == s.maskintype), None
            )
            if m is None and s.maskintype:
                m = Maskine(navn=maskiner.KIND_LABELS.get(s.maskintype, s.maskintype),
                            kategori=s.maskintype)  # fmt: skip
            if m is None:
                continue
            hc = maskiner.hours_and_costs(m, v.areal_ha or 0, a.DIESEL_KR_PER_L,
                                          a.FIELD_EFFICIENCY)  # fmt: skip
            out.foreslaaet |= hc.foreslaaet
            if hc.mangler:
                out.mangler.append(hc.mangler)
            if hc.timer:
                start, end = skabeloner.period(s, saeson)
                month = (start + (end - start) / 2).month
                months[month] += hc.timer
                out.timer += hc.timer
            out.diesel_l += hc.diesel_l
            out.diesel_kr += hc.diesel_kr
            out.maskinstation_kr += hc.maskinstation_kr
            out.egne_kr += hc.egne_kr
    out.timer_pr_maaned = dict(sorted(months.items()))
    return out


@dataclass
class Panel:
    mark_id: int
    afgroede: str
    svg: str
    norm_kg_ha: int
    optimum_kg_ha: int | None
    valgt_kg_ha: int
    pris_kr_t: Decimal | None


def curve_panel(
    db: Session, saeson: int, mark_id: int, n: Decimal | None, kode: int | None = None,
    ctx: markplan.Context | None = None,
) -> Panel | None:  # fmt: skip
    """The field's nitrogen curve with the norm, the economic optimum and the chosen kg N."""
    ctx = ctx or markplan.Context(db, saeson)
    found = next(((v, mk) for v, mk in ctx.fields if v.mark_id == mark_id), None)
    if found is None:
        return None
    v, _ = found
    if kode is None:
        kode = markplan.plan_choices(db, saeson).get(mark_id, Choice(None)).kode
    curve = kvaelstofkurver.curve_for(db, kode, ctx.form)
    if curve is None:
        return None
    jb, prev, _ = ctx.soil(v)
    norm = int(kvaelstof.norm(saeson, kode, jb, prev, False).kvote_kg_ha or 0)
    price = priser.price_for(db, kode, ctx.own, ctx.form, public=ctx.public)
    opt = curve.optimum(price.kr_pr_t, Decimal(str(ctx.a.N_KR_PER_KG))) if price else None
    chosen = int(n) if n is not None else norm
    marks = [("norm", norm), ("valgt", chosen)] + ([("optimum", opt)] if opt else [])
    return Panel(mark_id, ctx.names.get(kode, str(kode)), kvaelstofkurver.svg(curve, (), marks),
                 norm, opt, chosen, price.kr_pr_t if price else None)  # fmt: skip


def save(db: Session, saeson: int, changes: dict, n: dict | None = None) -> list[str]:
    """Write the board to the plan; returns the fields changed. A field whose crop cannot change
    (a done sowing) raises plan.PlanError, and nothing is saved."""
    current = markplan.plan_choices(db, saeson)
    done = []
    with db.begin_nested():
        for v in db.scalars(select(MarkVersion).where(MarkVersion.saeson == saeson)):
            c = markplan.as_choice(changes[v.mark_id]) if v.mark_id in changes else None
            touched = False
            if c is not None:
                if c.kode is not None and c.kode != current.get(v.mark_id, Choice(None)).kode:
                    areas = list(db.scalars(select(Dyrkningsomraade.id).where(
                        Dyrkningsomraade.mark_version_id == v.id)))  # fmt: skip
                    plan.set_crop(db, saeson, areas, striber.CropInput(c.kode, None))
                    touched = True
                if (v.vandes, v.efterafgroede) != (c.vandes, c.efterafgroede):
                    v.vandes, v.efterafgroede = c.vandes, c.efterafgroede
                    if c.vandes:
                        v.mark.kan_vandes = True
                    touched = True
            if n and v.mark_id in n and v.planlagt_n_kg_ha != n[v.mark_id]:
                v.planlagt_n_kg_ha = n[v.mark_id]
                touched = True
            if touched:
                done.append(f"Mark {v.mark.marknr}")
        db.flush()
    return done


class Fact(NamedTuple):
    """A field's facts set on the board (moved from Markplan, P10): can it be irrigated, the
    water in mm, and its lock for the optimiser (None: from the crop)."""

    kan_vandes: bool
    vanding_mm: int | None
    laast: bool | None


def apply_facts(db: Session, saeson: int, facts: dict[int, Fact]) -> list[str]:
    """Set the facts on the season's fields, without committing: the board and its suggestions
    then use them, and they are kept only if the board is saved. Returns the fields changed."""
    done = []
    for v in db.scalars(select(MarkVersion).where(MarkVersion.saeson == saeson)):
        f = facts.get(v.mark_id)
        if f is None:
            continue
        if f.vanding_mm is not None and not 0 <= f.vanding_mm <= 500:
            raise plan.PlanError("Vandmængden skal være mellem 0 og 500 mm.")
        kan = f.kan_vandes or bool(v.vandes)
        mm = f.vanding_mm if kan else None
        if (v.mark.kan_vandes, v.vanding_mm, v.laast) != (kan, mm, f.laast):
            v.mark.kan_vandes, v.vanding_mm, v.laast = kan, mm, f.laast
            done.append(f"Mark {v.mark.marknr}")
    db.flush()
    return done
