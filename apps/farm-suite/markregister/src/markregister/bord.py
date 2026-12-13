"""The planning board (P10 part 4, the page Afgrødeplan): try changes on the season's plan
before saving them. One row per dyrkningsområde (PO 2026-12-13), grouped under its markgrænse.

A draft is the saved plan's choices (markplan.plan_choices) with the board's changes laid over:
an area's crop, variety, irrigation, catch crop and kg N per ha. Both are worked out with the same
context (markplan.evaluate), so every area and the totals show + and - against the plan. Nothing
is written until `save`. The optimiser's plan comes as single changes (`suggestions`), one per
area, to take or leave. Hours and costs come from the first fitting template of each area's crop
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
from markregister.models import Afgroedevalg, Dyrkningsomraade, MarkVersion, Maskine

ZERO = Decimal(0)


def _z(x) -> Decimal:
    return Decimal(str(x)) if x is not None else ZERO


class Text(NamedTuple):
    """An area's texts on the board: the variety and the catch crop's name (empty: none)."""

    sort: str = ""
    efterafgroede: str = ""


@dataclass
class Row:
    id: int  # the dyrkningsområde
    plan: FieldPlan
    kladde: FieldPlan
    valg: Choice
    tekst: Text = Text()
    gemt_tekst: Text = Text()

    @property
    def mark_id(self) -> int:
        return self.kladde.mark_id

    @property
    def aendret(self) -> bool:
        p, k = self.plan, self.kladde
        return (p.afgroede_kode, p.vandes, p.efterafgroede, p.n_kg_ha) != (
            k.afgroede_kode, k.vandes, k.efterafgroede, k.n_kg_ha
        ) or self.tekst != self.gemt_tekst  # fmt: skip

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

    def row(self, area_id: int) -> Row:
        return next(r for r in self.rows if r.id == area_id)

    @property
    def groups(self) -> list[tuple[FieldPlan, list[Row]]]:
        """The rows under their markgrænse, in order: (the first row's plan, rows)."""
        out: list[tuple[FieldPlan, list[Row]]] = []
        for r in self.rows:
            if not out or out[-1][1][0].mark_id != r.mark_id:
                out.append((r.kladde, []))
            out[-1][1].append(r)
        return out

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


def saved_texts(db: Session, saeson: int) -> dict[int, Text]:
    """area id -> its saved variety and catch crop name. An area marked with a catch crop but no
    name (from before the names) shows "Efterafgrøde"."""
    rows = db.execute(
        select(Dyrkningsomraade, Afgroedevalg)
        .join(MarkVersion, MarkVersion.id == Dyrkningsomraade.mark_version_id)
        .outerjoin(Afgroedevalg, Afgroedevalg.omraade_id == Dyrkningsomraade.id)
        .where(MarkVersion.saeson == saeson)
    ).all()
    out = {}
    for o, c in rows:
        catch = (c.efterafgroede if c else None) or ("Efterafgrøde" if o.efterafgroede else "")
        out[o.id] = Text((c.sort if c else None) or "", catch)
    return out


def draft(db: Session, saeson: int, changes: dict) -> dict[int, Choice]:
    """The plan's choices with the board's changes laid over (keyed by area)."""
    out = dict(markplan.plan_choices(db, saeson))
    out.update({m: markplan.as_choice(c) for m, c in changes.items()})
    return out


def compute(db: Session, saeson: int, changes: dict, n: dict | None = None,
            ctx: markplan.Context | None = None, texts: dict | None = None) -> Board:  # fmt: skip
    """`changes`, `n` and `texts` are keyed by area."""
    ctx = ctx or markplan.Context(db, saeson)
    saved = markplan.plan_choices(db, saeson)
    choices = draft(db, saeson, changes)
    before = markplan.evaluate(db, saeson, saved, "Planen", ctx)
    names = {i: t.efterafgroede for i, t in (texts or {}).items()}  # P14: the draft's catch crops
    after = markplan.evaluate(db, saeson, choices, "Kladden", ctx, n_valg=n or {}, efter=names)
    by_id = {fp.id: fp for fp in before.marker}
    stored = saved_texts(db, saeson)
    rows = []
    for fp in after.marker:
        old = stored.get(fp.id, Text())
        rows.append(Row(fp.id, by_id[fp.id], fp, choices.get(fp.id, Choice(None)),
                        (texts or {}).get(fp.id, old), old))  # fmt: skip
    return Board(saeson, before, after, rows)


class NoSolution(Exception):
    """The optimiser found no plan under the ceiling; the board is left as it is."""


@dataclass
class Change:
    id: int  # the dyrkningsområde
    navn: str
    fra: Choice
    til: Choice
    tekst: str
    delta_db_kr: Decimal
    delta_udledning_kg: Decimal
    efter_navn: str = ""  # P14: the catch crop suggested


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
    notes: list | None = None, texts: dict | None = None,
) -> list[Change]:  # fmt: skip
    """The optimiser's plan as single changes per area against the draft, best gross margin first.
    The optimiser's notes (the crop share ceiling) are added to `notes`."""
    s = optimering.suggest(db, saeson, ceiling)
    if notes is not None:
        notes.extend(s.noter)
    if not s.muligt:
        raise NoSolution("Beregneren fandt ingen plan under udledningskvoten. Intet er ændret.")
    ctx = markplan.Context(db, saeson)
    names = {i: t.efterafgroede for i, t in (texts or {}).items()}
    now = {fp.id: fp for fp in markplan.evaluate(db, saeson, choices, "Kladden", ctx,
                                                  efter=names or None).marker}  # fmt: skip
    out = []
    for area_id, option in s.valg.items():
        fra = choices.get(area_id, Choice(None))
        if area_id not in now:
            continue
        fp = now[area_id]
        same_catch = not option.efterafgroede or option.efter_navn == fp.efterafgroede_navn
        if option.choice == fra and (
            same_catch
            or (option.db_kr <= _z(fp.db_kr) and option.udledning_kg >= _z(fp.udledning_kg))
        ):
            continue  # only another name, and nothing gained
        text = _describe(fra, option.choice, ctx.names)
        if option.efterafgroede and option.efter_navn:
            if "med efterafgrøde" in text:
                text = text.replace("med efterafgrøde", f"med efterafgrøde ({option.efter_navn})")
            else:
                text = (text + ", " if text else "") + f"efterafgrøde: {option.efter_navn}"
        out.append(Change(
            area_id, fp.omraade or fp.marknr, fra, option.choice, text,
            option.db_kr - _z(fp.db_kr), option.udledning_kg - _z(fp.udledning_kg),
            option.efter_navn,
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
    """Hours (in all and per month) and costs kept apart: diesel, contractor, own machines.
    `choices` is keyed by area."""
    a = antagelser.of(db)
    machines = maskiner.active(db)
    out, months = Work(), defaultdict(lambda: ZERO)
    areas = db.scalars(select(Dyrkningsomraade).join(
        MarkVersion, MarkVersion.id == Dyrkningsomraade.mark_version_id).where(
        MarkVersion.saeson == saeson)).all()  # fmt: skip
    for v in areas:
        c = choices.get(v.id)
        if c is None or c.kode is None:
            continue
        templates = skabeloner.for_crop(db, c.kode)
        if not templates:
            out.mangler.append(f"Område {v.navn}: ingen skabelon")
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
    id: int  # the dyrkningsområde
    afgroede: str
    svg: str
    norm_kg_ha: int
    optimum_kg_ha: int | None
    valgt_kg_ha: int
    pris_kr_t: Decimal | None


def curve_panel(
    db: Session, saeson: int, area_id: int, n: Decimal | None, kode: int | None = None,
    ctx: markplan.Context | None = None,
) -> Panel | None:  # fmt: skip
    """The area's nitrogen curve with the norm, the economic optimum and the chosen kg N (the
    soil and preceding crop from its markgrænse)."""
    ctx = ctx or markplan.Context(db, saeson)
    found = next((v for o, v, _ in ctx.units if o.id == area_id), None)
    if found is None:
        return None
    v = found
    if kode is None:
        kode = markplan.plan_choices(db, saeson).get(area_id, Choice(None)).kode
    curve = kvaelstofkurver.curve_for(db, kode, ctx.form)
    if curve is None:
        return None
    jb, prev, _ = ctx.soil(v)
    norm = int(kvaelstof.norm(saeson, kode, jb, prev, False).kvote_kg_ha or 0)
    price = priser.price_for(db, kode, ctx.own, ctx.form, public=ctx.public)
    opt = curve.optimum(price.kr_pr_t, Decimal(str(ctx.a.N_KR_PER_KG))) if price else None
    chosen = int(n) if n is not None else norm
    marks = [("norm", norm), ("valgt", chosen)] + ([("optimum", opt)] if opt else [])
    return Panel(area_id, ctx.names.get(kode, str(kode)), kvaelstofkurver.svg(curve, (), marks),
                 norm, opt, chosen, price.kr_pr_t if price else None)  # fmt: skip


def save(db: Session, saeson: int, changes: dict, n: dict | None = None,
         texts: dict | None = None) -> list[str]:  # fmt: skip
    """Write the board to the plan, area by area; returns the areas changed. An area whose crop
    cannot change (a done sowing) raises plan.PlanError, and nothing is saved."""
    current = markplan.plan_choices(db, saeson)
    stored = saved_texts(db, saeson)
    done, fields = [], set()
    rows = db.execute(
        select(Dyrkningsomraade, MarkVersion)
        .join(MarkVersion, MarkVersion.id == Dyrkningsomraade.mark_version_id)
        .where(MarkVersion.saeson == saeson)
    ).all()
    with db.begin_nested():
        for o, v in rows:
            c = markplan.as_choice(changes[o.id]) if o.id in changes else None
            text = (texts or {}).get(o.id)
            old = stored.get(o.id, Text())
            touched = False
            if c is not None:
                kode = c.kode if c.kode is not None else current.get(o.id, Choice(None)).kode
                new_text = text if text is not None else old
                if kode is not None and (kode != current.get(o.id, Choice(None)).kode
                                         or new_text != old):  # fmt: skip
                    catch = new_text.efterafgroede if c.efterafgroede else ""
                    if catch == "Efterafgrøde":
                        catch = ""  # the placeholder for a catch crop without a name
                    plan.set_crop(db, saeson, [o.id], striber.CropInput(
                        kode, new_text.sort or None, catch or None))  # fmt: skip
                    touched = True
                if (o.vandes, o.efterafgroede) != (c.vandes, c.efterafgroede):
                    o.vandes, o.efterafgroede = c.vandes, c.efterafgroede
                    touched = True
            if n and o.id in n and o.planlagt_n_kg_ha != n[o.id]:
                o.planlagt_n_kg_ha = n[o.id]
                touched = True
            if touched:
                done.append(f"Område {o.navn}")
                fields.add(v)
        for v in fields:
            markplan.sync_field(db, v)
        db.flush()
    return done


class Fact(NamedTuple):
    """A markgrænse's facts set on the board (moved from Markplan, P10): can it be irrigated and
    the water in mm."""

    kan_vandes: bool
    vanding_mm: int | None


def apply_facts(db: Session, saeson: int, facts: dict[int, Fact],
                locks: dict[int, bool | None] | None = None) -> list[str]:  # fmt: skip
    """Set the facts on the season's markgrænser (keyed by field) and the locks on its areas,
    without committing: the board and its suggestions then use them, and they are kept only if
    the board is saved. Returns what changed."""
    done = []
    for v in db.scalars(select(MarkVersion).where(MarkVersion.saeson == saeson)):
        f = facts.get(v.mark_id)
        if f is None:
            continue
        if f.vanding_mm is not None and not 0 <= f.vanding_mm <= 500:
            raise plan.PlanError("Vandmængden skal være mellem 0 og 500 mm.")
        kan = f.kan_vandes or bool(v.vandes)
        mm = f.vanding_mm if kan else None
        if (v.mark.kan_vandes, v.vanding_mm) != (kan, mm):
            v.mark.kan_vandes, v.vanding_mm = kan, mm
            done.append(f"Markgrænse {v.mark.marknr}")
    for area_id, lock in (locks or {}).items():
        o = db.get(Dyrkningsomraade, area_id)
        if o is not None and o.laast != lock:
            o.laast = lock
            done.append(f"Område {o.navn}")
    db.flush()
    return done
