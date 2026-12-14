"""What the season's plan still misses, and passes made from the templates.

The Oversigt page with its five approved steps is gone (PO 2026-12-13); `missing` feeds the notes
on Afgrødeplan and Driftsplan, `make_field_plan` the button "Lav kørsler fra skabelonerne".
Groups: 1 fields, 2 field facts, 3 crops and nitrogen, 4 passes, 5 needs.
"""

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister import goedning, markplan, plan, saesonplan, skabeloner, vandingsplan
from markregister.models import (
    Aktivitet,
    Dyrkningsomraade,
    Input,
    MarkFakta,
    MarkVersion,
)

NAMES = {
    1: "Marker",
    2: "Markfakta",
    3: "Afgrøder og kvælstof",
    4: "Markplan pr. mark",
    5: "Behov og udskrift",
}
WHAT = {"saaning": "udsæd", "sproejtning": "middel", "kalkning": "kalk", "goedskning": "gødning"}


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


def missing(db: Session, saeson: int) -> dict[int, list[str]]:
    fields = _fields(db, saeson)
    out: dict[int, list[str]] = {n: [] for n in NAMES}
    if not fields:
        out[1].append(f"Ingen marker i {saeson}.")
    facts = _facts(db, fields)
    for v in fields:
        f = facts.get(v.id)
        if f is None or f.dominerende_jb is None:
            out[2].append(f"Markgrænse {v.mark.marknr}: jordtype (bruger middelmarken).")
    result = markplan.evaluate(db, saeson, markplan.plan_choices(db, saeson), "Planen")
    with_crop = set()
    for fp in result.marker:
        if fp.afgroede_kode is None:
            out[3].append(f"Område {fp.omraade}: ingen afgrøde.")
            continue
        with_crop.add(fp.mark_id)
        if fp.db_kr is None:
            out[3].append(f"Område {fp.omraade}: {fp.afgroede} mangler pris eller udbytte.")
    quota = result.udledning_kvote_kg
    if quota is not None and result.udledning_kg > quota:
        out[3].append(f"Udledningen er {result.udledning_kg} kg, over kvoten på {quota} kg.")
    worked = {a.mark_id for a in _passes(db, saeson)}
    for v in fields:
        if v.mark_id in with_crop and v.mark_id not in worked:
            out[4].append(f"Markgrænse {v.mark.marknr}: ingen kørsler.")
    if out[4] or not fields:
        out[5].append("Lav først kørslerne på Driftsplan.")
    return out


@dataclass
class Made:
    koersler: int = 0
    marker: list[str] = field(default_factory=list)
    mangler: list[str] = field(default_factory=list)


def template_choices(db: Session, saeson: int) -> list[tuple[Dyrkningsomraade, object, list]]:
    """Each dyrkningsområde with its planned crop and the templates that fit it (the first is the
    default). Per area since PO 2026-12-13: strips with different crops get their own passes."""
    choices = markplan.plan_choices(db, saeson)
    rows = db.execute(
        select(Dyrkningsomraade, MarkVersion)
        .join(MarkVersion, MarkVersion.id == Dyrkningsomraade.mark_version_id)
        .where(MarkVersion.saeson == saeson)
    ).all()
    rows.sort(key=lambda r: (len(r[1].mark.marknr), r[1].mark.marknr, r[0].sortering, r[0].navn))
    out = []
    for o, _ in rows:
        kode = choices.get(o.id, markplan.Choice(None)).kode
        out.append((o, kode, skabeloner.for_crop(db, kode) if kode is not None else []))
    return out


def make_field_plan(db: Session, saeson: int, chosen: dict[int, str], goedning_id: int | None,
                    bruger_id: int | None, today: date | None = None) -> Made:  # fmt: skip
    """Each area's passes from its crop's template (the chosen one, else the first), with the
    area's kg N (chosen on Afgrødeplan, else the norm) in the fertiliser passes. Irrigation comes
    from the irrigation plan (P17: one pass per expected irrigation of each irrigated area).
    Steps already there are not made twice; a step that needs
    seed or a product the farm has not chosen is left out and listed."""
    today = today or date.today()
    made = Made()
    item = db.get(Input, goedning_id) if goedning_id else None
    result = markplan.evaluate(db, saeson, markplan.plan_choices(db, saeson), "Planen")
    n_of = {fp.id: fp.n_kg_ha for fp in result.marker}
    for o, kode, templates in template_choices(db, saeson):
        if kode is None:
            continue
        label = f"Område {o.navn}"
        if not templates:
            made.mangler.append(f"{label}: ingen skabelon for afgrøden.")
            continue
        t = next((t for t in templates if t.noegle == chosen.get(o.id)), templates[0])
        areas = [o.id]
        # P17: irrigation comes from the irrigation plan (vandingsplan.sync, below)
        props = [p for p in skabeloner.propose(db, saeson, areas, t.noegle, today, True)
                 if p.valgt and p.type != "vanding"]  # fmt: skip
        n = Decimal(n_of.get(o.id) or 0)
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
    water = vandingsplan.sync(db, saeson, bruger_id, today)
    made.koersler += water.oprettet
    return made
