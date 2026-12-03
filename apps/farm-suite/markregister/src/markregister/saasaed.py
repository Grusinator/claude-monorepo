"""Seed: types (crop, variety, thousand-grain weight, germination) and stock.

Seed is an input of type "froe" in kg. Stock works as for fertiliser (goedning.stock with the
seed type): purchases, own seed and counts minus done sowing. In a sowing the amount can be
given per ha, in total or as seeds per m²: kg per ha = seeds per m² × TKV (g) / 100.
"""

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister.display import number
from markregister.models import Afgroede, Input

SEED = ("froe",)


class SeedError(ValueError):
    pass


@dataclass
class SeedForm:
    navn: str
    afgroede_kode: int | None
    sort: str | None
    tkv_g: Decimal | None
    spireevne_pct: Decimal | None


def _num(value: str | None, label: str, low: float, high: float) -> Decimal | None:
    v = (value or "").strip().replace(",", ".")
    if not v:
        return None
    try:
        d = Decimal(v)
    except InvalidOperation as e:
        raise SeedError(f"{label} skal være et tal.") from e
    if not low <= d <= high:
        raise SeedError(f"{label} skal være mellem {low:g} og {high:g}.")
    return d


def parse_form(
    db: Session, navn: str, afgroede: str, sort: str, tkv: str, spireevne: str
) -> SeedForm:
    """The name defaults to crop and variety, e.g. 'Vårbyg Laureate'."""
    crop = None
    if (afgroede or "").strip():
        try:
            crop = db.get(Afgroede, int(afgroede))
        except ValueError:
            crop = None
        if crop is None:
            raise SeedError("Vælg en afgrøde fra listen.")
    sort = " ".join((sort or "").split())[:100] or None
    navn = " ".join((navn or "").split()) or " ".join(
        x for x in (crop.navn if crop else None, sort) if x
    )
    if not navn:
        raise SeedError("Vælg en afgrøde eller skriv et navn.")
    if len(navn) > 200:
        raise SeedError("Navnet må højst være 200 tegn.")
    return SeedForm(
        navn=navn,
        afgroede_kode=crop.kode if crop else None,
        sort=sort,
        tkv_g=_num(tkv, "Tusindkornsvægten (g)", 0.1, 2000),
        spireevne_pct=_num(spireevne, "Spireevnen (%)", 1, 100),
    )


def create(db: Session, form: SeedForm) -> Input:
    clash = db.scalar(
        select(Input.id).where(
            Input.type == "froe", Input.navn == form.navn, Input.arkiveret.is_(False)
        )
    )
    if clash:
        raise SeedError(f"{form.navn} findes allerede.")
    item = Input(type="froe", enhed="kg", arkiveret=False, **form.__dict__)
    db.add(item)
    db.flush()
    return item


def content_text(item: Input) -> str:
    """'Sort Laureate · TKV 48 g · spireevne 95 %'."""
    parts = []
    if item.sort:
        parts.append(f"sort {item.sort}")
    if item.tkv_g:
        parts.append(f"TKV {number(item.tkv_g, 1)} g")
    if item.spireevne_pct:
        parts.append(f"spireevne {number(item.spireevne_pct, 1)} %")
    text = " · ".join(parts)
    return text[:1].upper() + text[1:]


def kg_per_ha(seeds_m2: Decimal, tkv_g: Decimal) -> Decimal:
    """Seeds per m² × TKV (g) / 100 = kg per ha (10.000 m² × g / 1.000.000 g)."""
    return seeds_m2 * tkv_g / 100


def seeds_per_m2(kg_ha: Decimal, tkv_g: Decimal) -> Decimal:
    return kg_ha * 100 / tkv_g
