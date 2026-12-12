"""Planning as one process (P10 part 5): five steps, each "klar" or what is missing.

1. Marker, 2. Markfakta, 3. Afgrøder og kvælstof (the planning board), 4. Markplan pr. mark (passes
from the templates), 5. Behov og udskrift. Approving a step stores a fingerprint of it and the steps
before it (table `plan_trin`); when one of them changes, the step shows "skal tjekkes igen".
Nothing is deleted.
"""

import hashlib
import json
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from markregister import goedning, markplan, plan, saesonplan, skabeloner
from markregister.models import (
    Aktivitet,
    Dyrkningsomraade,
    Input,
    MarkFakta,
    MarkVersion,
    PlanTrin,
)

NAMES = {
    1: "Marker",
    2: "Markfakta",
    3: "Afgrøder og kvælstof",
    4: "Markplan pr. mark",
    5: "Behov og udskrift",
}
WHAT = {"saaning": "udsæd", "sproejtning": "middel", "kalkning": "kalk", "goedskning": "gødning"}


@dataclass
class Step:
    nr: int
    navn: str
    tilstand: str  # "klar", "mangler", "godkendt" or "skal tjekkes igen"
    mangler: list[str] = field(default_factory=list)
    godkendt: object | None = None


def _fields(db: Session, saeson: int) -> list[MarkVersion]:
    rows = db.scalars(select(MarkVersion).where(MarkVersion.saeson == saeson)).all()
    return sorted(rows, key=lambda v: (len(v.mark.marknr), v.mark.marknr))


def _passes(db: Session, saeson: int) -> list[Aktivitet]:
    return db.scalars(
        saesonplan._live(select(Aktivitet).where(Aktivitet.saeson == saeson)).order_by(Aktivitet.id)
    ).all()


def _facts(db: Session, fields: list[MarkVersion]) -> dict[int, MarkFakta]:
    q = select(MarkFakta).where(MarkFakta.mark_version_id.in_([v.id for v in fields]))
    return {f.mark_version_id: f for f in db.scalars(q)}


def _hash(value) -> str:
    return hashlib.sha256(json.dumps(value, default=str, sort_keys=True).encode()).hexdigest()[:16]


def fingerprints(db: Session, saeson: int) -> dict[int, str]:
    """What each step is built from, as a short hash."""
    fields = _fields(db, saeson)
    areas = dict(db.execute(
        select(Dyrkningsomraade.mark_version_id, func.count())
        .where(Dyrkningsomraade.mark_version_id.in_([v.id for v in fields]))
        .group_by(Dyrkningsomraade.mark_version_id)
    ).all())  # fmt: skip
    facts = _facts(db, fields)
    choices = markplan.plan_choices(db, saeson)
    return {
        1: _hash([(v.mark_id, v.areal_ha, areas.get(v.id, 0)) for v in fields]),
        2: _hash(
            [
                (
                    v.mark_id,
                    getattr(facts.get(v.id), "dominerende_jb", None),
                    getattr(facts.get(v.id), "historik", None),
                    v.mark.kan_vandes,
                )
                for v in fields
            ]
        ),  # fmt: skip
        3: _hash(
            [(m, tuple(c)) for m, c in sorted(choices.items())]
            + [(v.mark_id, v.planlagt_n_kg_ha, v.laast) for v in fields]
        ),  # fmt: skip
        4: _hash([(a.id, a.type, a.dato, a.dato_til, a.status) for a in _passes(db, saeson)]),
        5: "",
    }


def _missing(db: Session, saeson: int) -> dict[int, list[str]]:
    fields = _fields(db, saeson)
    out: dict[int, list[str]] = {n: [] for n in NAMES}
    if not fields:
        out[1].append(f"Ingen marker i {saeson}.")
    facts = _facts(db, fields)
    for v in fields:
        f = facts.get(v.id)
        if f is None or f.dominerende_jb is None:
            out[2].append(f"Mark {v.mark.marknr}: jordtype (bruger middelmarken).")
    result = markplan.evaluate(db, saeson, markplan.plan_choices(db, saeson), "Planen")
    with_crop = set()
    for fp in result.marker:
        if fp.afgroede_kode is None:
            out[3].append(f"Mark {fp.marknr}: ingen afgrøde.")
            continue
        with_crop.add(fp.mark_id)
        if fp.db_kr is None:
            out[3].append(f"Mark {fp.marknr}: {fp.afgroede} mangler pris eller udbytte.")
    quota = result.udledning_kvote_kg
    if quota is not None and result.udledning_kg > quota:
        out[3].append(f"Udledningen er {result.udledning_kg} kg, over kvoten på {quota} kg.")
    worked = {a.mark_id for a in _passes(db, saeson)}
    for v in fields:
        if v.mark_id in with_crop and v.mark_id not in worked:
            out[4].append(f"Mark {v.mark.marknr}: ingen kørsler.")
    if out[4] or not fields:
        out[5].append("Lav først markplanen (trin 4).")
    return out


def steps(db: Session, saeson: int) -> list[Step]:
    missing = _missing(db, saeson)
    now = fingerprints(db, saeson)
    approved = {r.trin: r for r in db.scalars(select(PlanTrin).where(PlanTrin.saeson == saeson))}
    out = []
    for nr, name in NAMES.items():
        row = approved.get(nr)
        if missing[nr]:
            state = "mangler"
        elif row is None:
            state = "klar"
        elif all(row.aftryk.get(str(k)) == now[k] for k in range(1, nr + 1)):
            state = "godkendt"
        else:
            state = "skal tjekkes igen"
        out.append(Step(nr, name, state, missing[nr], row.godkendt if row else None))
    return out


def approve(db: Session, saeson: int, nr: int, bruger_id: int | None) -> PlanTrin:
    """The step as it is now, and the steps before it, are approved."""
    if nr not in NAMES:
        raise ValueError("Ukendt trin.")
    now = fingerprints(db, saeson)
    row = db.scalar(select(PlanTrin).where(PlanTrin.saeson == saeson, PlanTrin.trin == nr))
    if row is None:
        row = PlanTrin(saeson=saeson, trin=nr)
        db.add(row)
    row.aftryk = {str(k): now[k] for k in range(1, nr + 1)}
    row.godkendt, row.bruger_id = func.now(), bruger_id
    db.flush()
    return row


@dataclass
class Made:
    koersler: int = 0
    marker: list[str] = field(default_factory=list)
    mangler: list[str] = field(default_factory=list)


def template_choices(db: Session, saeson: int) -> list[tuple[MarkVersion, object, list]]:
    """Each field with its planned crop and the templates that fit it (the first is the default)."""
    choices = markplan.plan_choices(db, saeson)
    out = []
    for v in _fields(db, saeson):
        kode = choices.get(v.mark_id, markplan.Choice(None)).kode
        out.append((v, kode, skabeloner.for_crop(db, kode) if kode is not None else []))
    return out


def make_field_plan(db: Session, saeson: int, chosen: dict[int, str], goedning_id: int | None,
                    bruger_id: int | None, today: date | None = None) -> Made:  # fmt: skip
    """Step 4: each field's passes from its crop's template (the chosen one, else the first),
    with the field's kg N (chosen on the board, else the norm) in the fertiliser passes and
    irrigation only where the field can be irrigated. Steps already there are not made twice;
    a step that needs seed or a product the farm has not chosen is left out and listed."""
    today = today or date.today()
    made = Made()
    item = db.get(Input, goedning_id) if goedning_id else None
    result = markplan.evaluate(db, saeson, markplan.plan_choices(db, saeson), "Planen")
    n_of = {fp.mark_id: fp.n_kg_ha for fp in result.marker}
    for v, kode, templates in template_choices(db, saeson):
        if kode is None:
            continue
        label = f"Mark {v.mark.marknr}"
        if not templates:
            made.mangler.append(f"{label}: ingen skabelon for afgrøden.")
            continue
        t = next((t for t in templates if t.noegle == chosen.get(v.mark_id)), templates[0])
        areas = list(db.scalars(select(Dyrkningsomraade.id).where(
            Dyrkningsomraade.mark_version_id == v.id)))  # fmt: skip
        if not areas:
            continue
        props = [p for p in skabeloner.propose(db, saeson, areas, t.noegle, today, True)
                 if p.valgt]  # fmt: skip
        n = Decimal(n_of.get(v.mark_id) or 0)
        ferts = [p for p in props if p.type == "goedskning"]
        steps_ = []
        for p in props:
            if p.type == "goedskning":
                if n <= 0:
                    continue
                split = (n / len(ferts)).quantize(Decimal("1"))
                if item is not None:
                    try:
                        p.input_id = item.id
                        p.dosis = goedning.dose_per_ha(item, "kg_n", split, Decimal(1))
                    except goedning.FertiliserError as e:
                        made.mangler.append(f"{label}: {e}")
                        continue
                else:
                    made.mangler.append(f"{label}: gødning ({split} kg N/ha) mangler gødningstype.")
                    continue
            elif p.type in plan.NEEDS_INPUT and not p.input_id:
                what = WHAT.get(p.type, "input")
                made.mangler.append(f"{label}: {plan.PLAN_TYPES[p.type].lower()} mangler {what}.")
                continue
            steps_.append(p)
        if not steps_:
            continue
        try:
            new = skabeloner.apply(db, saeson, areas, steps_, bruger_id, kun_vandbare=True)
        except plan.PlanError as e:
            made.mangler.append(f"{label}: {e}")
            continue
        made.koersler += len(new)
        made.marker.append(label)
    return made
