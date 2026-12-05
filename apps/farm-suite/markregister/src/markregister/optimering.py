"""Optimisation (V21): a suggested crop per field that earns the most under the limits.

For each field the candidates are the crops with a yield estimate and a price (V12, V17/V18) and
fallow; a candidate that breaks a serious rotation rule (V20) on the field is left out. The choice
across fields is a multiple-choice knapsack: the most expected income with the sum of the N quotas
(V9) under a ceiling, solved exactly by dynamic programming over whole kg N, keeping only the Pareto
front. The farm is small (tens of fields, a dozen candidates), so this is quick and needs no solver.
Costs and subsidies are not in yet: the suggestion maximises income, and says so. It is only a
suggestion: it can be saved as a scenario, never written into the plan.
"""

from dataclasses import dataclass, field
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister import kvaelstof, marker, priser, saedskifte, scenarier, udbyttemodel
from markregister.models import Afgroede, Mark, MarkFakta, MarkVersion

FALLOW = 310  # Brak, slåning
CANDIDATES = (1, 2, 3, 10, 11, 14, 16, 21, 22, 30, 31, FALLOW)


@dataclass
class Option:
    kode: int
    navn: str
    indtaegt_kr: Decimal
    n_kg: Decimal


@dataclass
class Suggestion:
    loft_kg: Decimal
    valg: dict = field(default_factory=dict)  # field id -> Option
    indtaegt_kr: Decimal = Decimal(0)
    n_kg: Decimal = Decimal(0)
    udeladt: dict = field(default_factory=dict)  # field id -> [why a crop was left out]
    marknr: dict = field(default_factory=dict)


def options(db: Session, saeson: int) -> tuple[dict[int, list[Option]], dict, dict]:
    """(field id -> candidates, field id -> [left out], field id -> field number)."""
    farm = marker.default_farm(db)
    own, public = priser.plan_prices(db), priser.public_prices(db)
    names = dict(db.execute(select(Afgroede.kode, Afgroede.navn)).all())
    groups = dict(db.execute(select(Afgroede.kode, Afgroede.gruppe)).all())
    out: dict[int, list[Option]] = {}
    left_out: dict[int, list[str]] = {}
    numbers = {}
    versions = db.execute(
        select(MarkVersion, Mark.marknr)
        .join(Mark, Mark.id == MarkVersion.mark_id)
        .where(MarkVersion.saeson == saeson)
        .order_by(Mark.marknr)
    ).all()
    rotations = {
        kode: {r.mark_id: r for r in saedskifte.per_field(db, saeson, _all(versions, kode))}
        for kode in CANDIDATES
        if kode in names
    }
    for v, nr in versions:
        numbers[v.mark_id] = nr
        ha = Decimal(str(v.areal_ha or 0))
        facts = db.get(MarkFakta, v.id)
        jb = facts.dominerende_jb if facts else None
        prev = None
        if facts and facts.historik:
            last = next((h for h in facts.historik if h["aar"] == saeson - 1), None)
            prev = last["kode"] if last else None
        opts = []
        for kode in rotations:
            rot = rotations[kode].get(v.mark_id)
            if rot and any(f.alvor == saedskifte.SERIOUS for f in rot.fund):
                left_out.setdefault(v.mark_id, []).append(f"{names[kode]}: sædskifte")
                continue
            n = kvaelstof.norm(saeson, kode, jb, prev)
            n_kg = (n.kvote_kg_ha or Decimal(0)) * ha
            if kode == FALLOW or groups.get(kode) == "brak":
                opts.append(Option(kode, names[kode], Decimal(0), Decimal(0)))
                continue
            est = udbyttemodel.estimate(db, farm, v, saeson, kode)
            price = priser.price_for(db, kode, own, public=public)
            if est.forventet_t_ha is None or price is None:
                continue  # no figures: not a candidate
            income = (Decimal(str(est.forventet_t_ha)) * price.kr_pr_t * ha).quantize(Decimal("1"))
            opts.append(Option(kode, names[kode], income, n_kg.quantize(Decimal("1"))))
        out[v.mark_id] = opts
    return out, left_out, numbers


def _all(versions, kode: int) -> dict[int, int]:
    return {v.mark_id: kode for v, _ in versions}


def solve(opts: dict[int, list[Option]], ceiling: Decimal) -> dict[int, Option] | None:
    """The most income with sum(n_kg) <= ceiling (whole kg); None if no choice fits.

    Dynamic programming over the fields; after each field only the states on the Pareto front are
    kept (more N used must mean more income), so the state count stays small."""
    cap = int(ceiling)
    best: list[tuple[int, Decimal, list]] = [(0, Decimal(0), [])]  # (kg used, income, picks)
    for mark_id, choices in opts.items():
        if not choices:
            continue
        nxt = []
        for used, income, picks in best:
            for o in choices:
                u = used + int(o.n_kg)
                if u <= cap:
                    nxt.append((u, income + o.indtaegt_kr, [*picks, (mark_id, o)]))
        if not nxt:
            return None
        nxt.sort(key=lambda t: (t[0], -t[1]))
        best, top = [], None
        for state in nxt:
            if top is None or state[1] > top:
                best.append(state)
                top = state[1]
    return dict(max(best, key=lambda t: t[1])[2])


def suggest(db: Session, saeson: int, ceiling: Decimal | None = None) -> Suggestion:
    opts, left_out, numbers = options(db, saeson)
    if ceiling is None:  # the plan's own N quota
        plan = scenarier.evaluate(db, saeson, scenarier.plan_crops(db, saeson), "Planen")
        ceiling = plan.n_kvote_kg
    s = Suggestion(ceiling, udeladt=left_out, marknr=numbers)
    picks = solve(opts, ceiling) or {}
    s.valg = picks
    s.indtaegt_kr = sum((o.indtaegt_kr for o in picks.values()), Decimal(0))
    s.n_kg = sum((o.n_kg for o in picks.values()), Decimal(0))
    return s


def save_as_scenario(db: Session, saeson: int, s: Suggestion, navn: str):
    sc = scenarier.create(db, saeson, navn)
    scenarier.set_crops(db, sc.id, {m: o.kode for m, o in s.valg.items()})
    return sc
