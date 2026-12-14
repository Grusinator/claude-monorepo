"""Harvest and straw as estimates (D5).

The yield can be given in tonnes in all or per ha (the other is worked out from the pass's area).
With a water % the amount is also shown at the crop's standard water (15 % for cereals, an
assumption the farm can change): t × (100 − water) / (100 − standard). Straw is given as bales
× tonnes per bale, or tonnes in all; the method (estimate, loads, weighed) is kept so a weighing
can come later.
"""

from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister import antagelser
from markregister.models import Afgroede, Afgroedevalg, AktivitetOmraade

METHOD_NAMES = {"skoen": "skøn", "laes": "læs", "vejet": "vejet"}


def _d(x) -> Decimal | None:
    if x is None or x == "":
        return None
    return x if isinstance(x, Decimal) else Decimal(str(x))


def _q(x: Decimal, places: str = "0.01") -> Decimal:
    return x.quantize(Decimal(places), ROUND_HALF_UP)


def total_from_per_ha(t_ha, area_ha) -> Decimal | None:
    t_ha, area = _d(t_ha), _d(area_ha)
    if t_ha is None or area is None:
        return None
    return _q(t_ha * area)


def straw_total(bales, t_per_bale) -> Decimal | None:
    if bales is None or t_per_bale is None:
        return None
    return _q(Decimal(int(bales)) * _d(t_per_bale))


def at_standard(t, water, standard) -> Decimal | None:
    """The amount at the standard water %, from the amount as harvested at a known water %."""
    t, water, standard = _d(t), _d(water), _d(standard)
    if t is None or water is None or standard is None or standard >= 100:
        return None
    return _q(t * (100 - water) / (100 - standard))


def standard_water(db: Session, group: str | None):
    """The crop group's standard water %, or None when it has none (grass, potatoes ...)."""
    if group is None:
        return None
    return antagelser.of(db).STANDARD_WATER.get(group)


def crop_group(db: Session, activity_id: int) -> str | None:
    """The crop group of the areas a pass covers (the first one, when they differ)."""
    return db.scalar(
        select(Afgroede.gruppe)
        .join(Afgroedevalg, Afgroedevalg.hovedafgroede_kode == Afgroede.kode)
        .join(AktivitetOmraade, AktivitetOmraade.omraade_id == Afgroedevalg.omraade_id)
        .where(AktivitetOmraade.aktivitet_id == activity_id)
        .limit(1)
    )


def _t(x: Decimal, places: str = "0.1") -> str:
    return f"{_q(x, places)}".replace(".", ",")


def summary(details: dict, area_ha, standard) -> list[str]:
    """Short texts for the harvest of one pass: amount, per ha, at standard water, straw."""
    out = []
    t, area = _d(details.get("maengde_t")), _d(area_ha)
    if t is not None:
        text = f"{_t(t)} t"
        if area:
            text += f" ({_t(t / area)} t/ha)"
        water = _d(details.get("vand_pct"))
        if water is not None:
            text += f", {_t(water)} % vand"
            std = at_standard(t, water, standard)
            if std is not None:
                text += f" = {_t(std)} t ved {_t(_d(standard), '1')} %"
        method = METHOD_NAMES.get(details.get("metode") or "skoen")
        out.append(f"{text} ({method})")
    straw = _d(details.get("halm_t"))
    if straw is not None:
        text = f"halm {_t(straw)} t"
        bales, per = details.get("halm_baller"), _d(details.get("halm_t_balle"))
        if bales and per is not None:
            text += f" ({int(bales)} baller à {_t(per, '0.01')} t)"
        method = METHOD_NAMES.get(details.get("halm_metode") or "skoen")
        out.append(f"{text} ({method})")
    return out
