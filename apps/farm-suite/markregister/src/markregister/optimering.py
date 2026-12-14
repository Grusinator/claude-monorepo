"""Optimisation (V21): the crop plan that earns the most within the farm's N emission quota.
Per dyrkningsområde since PO 2026-12-13 (below, "field" means an area).

For each field the candidates are a set of common crops plus the plan's own crop, each with and
without a catch crop (where one can follow) and with and without irrigation (where the field can
be irrigated). Every candidate is worked out like the plan (markplan.py): gross margin with standard
costs, emission to the coast (V14). A crop that breaks a serious rotation rule (V20) on the field
is left out, and so is one without yield or price figures (fallow and the like are always in).

The choice across fields is a multiple-choice knapsack: the most gross margin with the farm's
emission under a ceiling (by default the UMR quota from Markdata), solved exactly by dynamic
programming over whole kg N, keeping only the Pareto front. It is a suggestion: it can be saved as
a scenario and from there carried over to the plan by the user.
"""

from dataclasses import dataclass, field
from decimal import Decimal

from markregister import antagelser as A
from markregister import efterafgroeder, markplan, saasaed, saedskifte, scenarier, striber
from markregister.markplan import Choice

FALLOW = 310  # Brak, slåning
MAIZE = (5, 216)  # P14: catch crops may be undersown in maize
CANDIDATES = (1, 2, 3, 10, 11, 14, 16, 21, 22, 30, 31, FALLOW)


@dataclass
class Option:
    kode: int
    navn: str
    db_kr: Decimal
    udledning_kg: Decimal
    n_kg: Decimal = Decimal(0)
    vandes: bool = False
    efterafgroede: bool = False
    efter_navn: str = ""  # P14: which catch crop

    @property
    def choice(self) -> Choice:
        return Choice(self.kode, self.vandes, self.efterafgroede)

    @property
    def label(self) -> str:
        extra = [
            t for t, on in (("vandes", self.vandes), ("efterafgrøde", self.efterafgroede)) if on
        ]
        return self.navn + (f" ({', '.join(extra)})" if extra else "")


@dataclass
class Suggestion:
    loft_kg: Decimal
    loft_kilde: str
    valg: dict = field(default_factory=dict)  # area id -> Option
    db_kr: Decimal = Decimal(0)
    udledning_kg: Decimal = Decimal(0)
    n_kg: Decimal = Decimal(0)
    udeladt: dict = field(default_factory=dict)  # area id -> [why a crop was left out]
    marknr: dict = field(default_factory=dict)  # area id -> its name
    muligt: bool = True
    noter: list = field(default_factory=list)  # P10: what the crop share ceiling did


locked = markplan.locked  # P10


def options(db, saeson: int, ctx=None) -> tuple[dict[int, list[Option]], dict, dict]:
    """(area id -> candidates, area id -> [left out], area id -> area name)."""
    ctx = ctx or markplan.Context(db, saeson)
    plan = markplan.plan_choices(db, saeson)
    crops = [k for k in CANDIDATES if k in ctx.names]
    catch_names = catch_candidates(db)
    out: dict[int, list[Option]] = {}
    left_out: dict[int, list[str]] = {}
    numbers = {}
    for o, v, mark in ctx.units:
        numbers[o.id] = o.navn
        mine = plan.get(o.id, Choice(None))
        own = mine.kode
        opts = []
        fixed = bool(own and locked(o, own))  # P10: a locked area keeps its whole choice
        pool = {own} if fixed else {*crops, *([own] if own else [])}
        for kode in sorted(pool):
            found, _ = ctx.rotation(v.mark_id, kode)
            if any(f.alvor == saedskifte.SERIOUS for f in found):
                left_out.setdefault(o.id, []).append(f"{ctx.names[kode]}: sædskifte")
                continue
            group = ctx.groups.get(kode)
            waters = (False, True) if mark.kan_vandes else (False,)
            catches = (False, True) if group in A.CATCH_CROP_GROUPS else (False,)
            if fixed:
                waters, catches = (bool(mine.vandes),), (bool(mine.efterafgroede),)
            for vandes in waters:
                variants = []
                for catch in catches:
                    names = [""]
                    if catch:
                        names = ([ctx.catch_name(o.id)] if fixed else
                                 _distinct(ctx, v, kode, group, catch_names))  # fmt: skip
                    for name in names:
                        fp = markplan.field_plan(ctx, v, mark, Choice(kode, vandes, catch),
                                                 area=o, catch_name=name)  # fmt: skip
                        if fp.db_kr is None:
                            break  # no figures for the crop: not a candidate
                        variants.append(Option(
                            kode, ctx.names[kode], fp.db_kr, fp.udledning_kg or Decimal(0),
                            fp.n_kvote_kg or Decimal(0), vandes, catch, name,
                        ))  # fmt: skip
                    if not variants:
                        break
                opts += variants if fixed else _front(variants)
        out[o.id] = opts
    return out, left_out, numbers


def catch_candidates(db) -> list[str]:
    """P14: the catch crops the optimiser may choose: the farm's own catch crop seed and mixtures
    (mixtures first); without any, the standard list."""
    own = saasaed.for_crop_picker(db)[1]
    return own or [n for n in striber.CATCH_CROP_SUGGESTIONS if n != "Blanding"]


def _distinct(ctx, v, kode, group, names) -> list[str]:
    """One catch crop per distinct effect and price (the first named): the others give the same
    figures. Undersown crops only in cereals and maize; none that cannot be sown in time."""
    seen, out = set(), []
    for name in names:
        last = ctx.catch_cache.get(("frist", name))
        if last is None:
            last = efterafgroeder.deadline(name, ctx.db)
            ctx.catch_cache[("frist", name)] = last
        if last == efterafgroeder.UNDERSOWN and group != "korn" and kode not in MAIZE:
            continue
        factor, _ = efterafgroeder.timing(ctx.db, kode, name, ctx.next_crops(v.mark_id),
                                          ctx.catch_cache, ctx.a)  # fmt: skip
        key = (factor, ctx.catch_cost(name))
        if factor > 0 and key not in seen:
            seen.add(key)
            out.append(name)
    return out


def _front(options: list[Option]) -> list[Option]:
    """The options no other beats on both gross margin and emission (P14: keeps the catch crops
    worth weighing, and drops one that costs without lowering the emission)."""
    out = []
    for o in options:
        if not any(p is not o and p.db_kr >= o.db_kr and p.udledning_kg <= o.udledning_kg
                   and (p.db_kr > o.db_kr or p.udledning_kg < o.udledning_kg)
                   for p in options):  # fmt: skip
            out.append(o)
    return out


def solve(opts: dict[int, list[Option]], ceiling: Decimal) -> dict[int, Option] | None:
    """The most gross margin with the sum of emissions <= ceiling (whole kg); None if no choice
    fits. Dynamic programming over the fields, keeping only the Pareto front (more emission must
    mean more gross margin), so the state count stays small."""
    cap = int(ceiling)
    best: list[tuple[int, Decimal, list]] = [(0, Decimal(0), [])]  # (kg, gross margin, picks)
    for mark_id, choices in opts.items():
        if not choices:
            continue
        nxt = []
        for used, value, picks in best:
            for o in choices:
                u = used + int(-(-o.udledning_kg // 1))  # whole kg, rounded up
                if u <= cap:
                    nxt.append((u, value + o.db_kr, [*picks, (mark_id, o)]))
        if not nxt:
            return None
        nxt.sort(key=lambda t: (t[0], -t[1]))
        best, top = [], None
        for state in nxt:
            if top is None or state[1] > top:
                best.append(state)
                top = state[1]
    return dict(max(best, key=lambda t: t[1])[2])


def limit_shares(
    opts: dict[int, list[Option]], picks: dict[int, Option], areas: dict[int, Decimal],
    cap_pct: Decimal, ceiling: Decimal, names: dict,
) -> list[str]:  # fmt: skip
    """P10: no crop on more than `cap_pct` of the area (one field of a crop is always allowed).
    The dynamic programme cannot hold this, so it is repaired afterwards: the field whose next
    best choice costs the least gross margin changes, as long as the emission stays under the
    ceiling and the new crop stays under its share. Changes `picks`; returns notes."""
    total = sum((areas[m] for m in picks), Decimal(0))
    limit = total * Decimal(cap_pct) / 100
    notes, changed, given_up = [], 0, set()

    def area_of(kode):
        return sum((areas[m] for m, o in picks.items() if o.kode == kode), Decimal(0))

    while True:
        over = [k for k in {o.kode for o in picks.values()} - given_up
                if area_of(k) > limit and sum(o.kode == k for o in picks.values()) > 1]  # fmt: skip
        if not over:
            break
        k = max(over, key=area_of)
        used = sum((o.udledning_kg for o in picks.values()), Decimal(0))
        best = None
        for m, now in picks.items():
            if now.kode != k:
                continue
            for o in opts.get(m, []):
                fits = area_of(o.kode) + areas[m] <= limit or area_of(o.kode) == 0
                if o.kode == k or not fits or used - now.udledning_kg + o.udledning_kg > ceiling:
                    continue
                loss = now.db_kr - o.db_kr
                if best is None or loss < best[0]:
                    best = (loss, m, o)
        if best is None:
            given_up.add(k)
            fields = [m for m, o in picks.items() if o.kode == k]
            locked_all = all({o.kode for o in opts.get(m, [])} == {k} for m in fields)
            why = "markerne er låst" if locked_all else "ingen anden afgrøde passer under loftet"
            notes.append(f"{names.get(k, k)} fylder mere end {cap_pct} % af arealet: {why}.")
            continue
        picks[best[1]] = best[2]
        changed += 1
    if changed:
        notes.insert(0, f"Hver afgrøde højst {cap_pct} % af arealet (Antagelser): {changed} "
                        f"mark{'er' if changed > 1 else ''} fik et andet forslag.")  # fmt: skip
    return notes


def suggest(db, saeson: int, ceiling: Decimal | None = None) -> Suggestion:
    ctx = markplan.Context(db, saeson)
    opts, left_out, numbers = options(db, saeson, ctx)
    if ceiling is None:
        plan = markplan.evaluate(db, saeson, markplan.plan_choices(db, saeson), "Planen", ctx)
        if plan.udledning_kvote_kg is not None:
            ceiling, source = plan.udledning_kvote_kg, "bedriftens udledningskvote (Markdata)"
        else:
            ceiling, source = plan.udledning_kg, "planens egen udledning (hent Markdata for kvoten)"
    else:
        source = "valgt loft"
    s = Suggestion(Decimal(ceiling), source, udeladt=left_out, marknr=numbers)
    picks = solve(opts, s.loft_kg)
    if picks is None:
        s.muligt = False
        picks = {}
    if picks:
        areas = {o.id: Decimal(str(o.areal_ha or 0)) for o, _, _ in ctx.units}
        cap = Decimal(str(ctx.a.MAX_CROP_SHARE_PCT))
        s.noter = limit_shares(opts, picks, areas, cap, s.loft_kg, ctx.names)
    s.valg = picks
    s.db_kr = sum((o.db_kr for o in picks.values()), Decimal(0))
    s.udledning_kg = sum((o.udledning_kg for o in picks.values()), Decimal(0))
    s.n_kg = sum((o.n_kg for o in picks.values()), Decimal(0))
    return s


def save_as_scenario(db, saeson: int, s: Suggestion, navn: str):
    sc = scenarier.create(db, saeson, navn)
    scenarier.set_choices(db, sc.id, {m: o.choice for m, o in s.valg.items()})
    return sc
