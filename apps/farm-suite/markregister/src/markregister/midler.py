"""Other products spread on the fields: lime, compost, soil improvers and the like.

Each has a unit, a concentration (in % of something, e.g. 80 % CaCO₃ or 38 % Ca), the weight
of one unit and a description. Stock works as for fertiliser (goedning.stock with these types).
Plant protection products are left out for now.
"""

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister.display import number
from markregister.models import INPUT_UNITS, Input

TYPES = ("kalk", "andet")
TYPE_LABELS = {"kalk": "Kalk", "andet": "Andet middel"}
UNIT_LABELS = {"kg": "kg", "t": "t", "l": "liter", "m3": "m³", "stk": "stk. (sæk, bigbag)"}
# Weight of one unit in kg where it follows from the unit
UNIT_KG = {"kg": Decimal(1), "t": Decimal(1000)}


class ProductError(ValueError):
    pass


@dataclass
class ProductForm:
    type: str
    navn: str
    enhed: str
    koncentration_pct: Decimal | None
    koncentration_af: str | None
    vaegt_kg_pr_enhed: Decimal | None
    beskrivelse: str | None


def _num(value: str | None, label: str, low: float, high: float) -> Decimal | None:
    v = (value or "").strip().replace(" ", "")
    if "," in v:
        v = v.replace(".", "").replace(",", ".")
    if not v:
        return None
    try:
        d = Decimal(v)
    except InvalidOperation as e:
        raise ProductError(f"{label} skal være et tal.") from e
    if not low <= d <= high:
        raise ProductError(f"{label} skal være mellem {number(low)} og {number(high)}.")
    return d


def parse_form(
    type_: str,
    navn: str,
    enhed: str,
    koncentration: str = "",
    af: str = "",
    vaegt: str = "",
    beskrivelse: str = "",
) -> ProductForm:
    if type_ not in TYPES:
        raise ProductError("Vælg kalk eller andet middel.")
    navn = " ".join((navn or "").split())
    if not navn:
        raise ProductError("Skriv et navn, fx Kalkstensmel.")
    if len(navn) > 200:
        raise ProductError("Navnet må højst være 200 tegn.")
    enhed = enhed or ("t" if type_ == "kalk" else "kg")
    if enhed not in INPUT_UNITS:
        raise ProductError("Vælg en enhed.")
    conc = _num(koncentration, "Koncentrationen (%)", 0, 100)
    af = " ".join((af or "").split())[:100] or None
    if conc is not None and not af:
        raise ProductError("Skriv hvad koncentrationen er af, fx CaCO₃ eller Ca.")
    weight = _num(vaegt, "Vægten pr. enhed (kg)", 0.001, 100000)
    if enhed in UNIT_KG and weight is not None and weight != UNIT_KG[enhed]:
        weight = None  # 1 t is 1.000 kg: nothing to store
    return ProductForm(
        type=type_,
        navn=navn,
        enhed=enhed,
        koncentration_pct=conc,
        koncentration_af=af if conc is not None else None,
        vaegt_kg_pr_enhed=weight,
        beskrivelse=" ".join((beskrivelse or "").split())[:1000] or None,
    )


def create(db: Session, form: ProductForm) -> Input:
    clash = db.scalar(
        select(Input.id).where(
            Input.type.in_(TYPES), Input.navn == form.navn, Input.arkiveret.is_(False)
        )
    )
    if clash:
        raise ProductError(f"{form.navn} findes allerede.")
    item = Input(arkiveret=False, **form.__dict__)
    db.add(item)
    db.flush()
    return item


def kg_per_unit(item: Input) -> Decimal | None:
    if item.enhed in UNIT_KG:
        return UNIT_KG[item.enhed]
    return Decimal(str(item.vaegt_kg_pr_enhed)) if item.vaegt_kg_pr_enhed else None


def content_text(item: Input) -> str:
    """'80 % CaCO₃ · 600 kg pr. stk.'"""
    parts = []
    if item.koncentration_pct is not None:
        parts.append(f"{number(item.koncentration_pct)} % {item.koncentration_af or ''}".strip())
    if item.vaegt_kg_pr_enhed and item.enhed not in UNIT_KG:
        unit = {"l": "liter", "m3": "m³", "stk": "stk."}.get(item.enhed, item.enhed)
        parts.append(f"{number(item.vaegt_kg_pr_enhed, 3)} kg pr. {unit}")
    return " · ".join(parts)
