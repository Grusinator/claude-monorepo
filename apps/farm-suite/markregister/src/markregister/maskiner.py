"""Machines: the farm's tractors and implements, with what a pass with each usually is like
(working width, depth, whether it turns the soil, driving speed). A pass can name its
implement (aktivitet.redskab_id); its depth and soil turning are then filled in from it.

Machines are never deleted once a pass uses them: they are hidden (aktiv = False) instead.
"""

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister.models import MACHINE_KINDS, Aktivitet, Maskine

KIND_LABELS = {
    "traktor": "Traktor",
    "plov": "Plov",
    "grubber": "Grubber",
    "harve": "Harve (stub-/såbedsharve)",
    "tallerkenharve": "Tallerkenharve",
    "rotorharve": "Rotorharve",
    "fraeser": "Fræser",
    "tromle": "Tromle",
    "strigle": "Strigle",
    "radrenser": "Radrenser",
    "saamaskine": "Såmaskine",
    "goedningsspreder": "Gødningsspreder",
    "gyllevogn": "Gyllevogn",
    "sproejte": "Sprøjte",
    "mejetaersker": "Mejetærsker",
    "presser": "Presser",
    "andet": "Andet",
}
assert set(KIND_LABELS) == set(MACHINE_KINDS)

# Which implements fit which kind of work (the form shows these first).
FOR_WORK = {
    "jordbearbejdning": (
        "plov", "grubber", "harve", "tallerkenharve", "rotorharve", "fraeser", "tromle", "strigle",
    ),
    "ukrudtsharvning": ("strigle", "harve"),
    "radrensning": ("radrenser",),
    "valsning": ("tromle",),
    "saaning": ("saamaskine",),
    "goedskning": ("goedningsspreder", "gyllevogn"),
    "kalkning": ("goedningsspreder",),
    "hoest": ("mejetaersker", "presser"),
}  # fmt: skip
# Implements that turn the soil by default.
TURNS_SOIL = ("plov",)


class MachineError(ValueError):
    pass


@dataclass
class MachineForm:
    navn: str
    kategori: str
    arbejdsbredde_m: Decimal | None = None
    dybde_cm: int | None = None
    vender_jord: bool | None = None
    hastighed_kmt: Decimal | None = None
    note: str | None = None


def _num(value: str | None, label: str, low: float, high: float) -> Decimal | None:
    v = (value or "").strip().replace(",", ".")
    if not v:
        return None
    try:
        d = Decimal(v)
    except InvalidOperation as e:
        raise MachineError(f"{label} skal være et tal.") from e
    if not low <= d <= high:
        raise MachineError(f"{label} skal være mellem {low:g} og {high:g}.")
    return d


def parse_form(
    navn: str,
    kategori: str,
    bredde: str = "",
    dybde: str = "",
    vender_jord: str = "",
    hastighed: str = "",
    note: str = "",
) -> MachineForm:
    navn = " ".join((navn or "").split())
    if not navn:
        raise MachineError("Skriv et navn, fx Kverneland 3-furet.")
    if len(navn) > 100:
        raise MachineError("Navnet må højst være 100 tegn.")
    if kategori not in MACHINE_KINDS:
        raise MachineError("Vælg hvad det er for en maskine.")
    depth = _num(dybde, "Dybden (cm)", 0, 100)
    turns = {"ja": True, "nej": False}.get(vender_jord)
    if turns is None and vender_jord in ("", None):
        turns = True if kategori in TURNS_SOIL else None
    return MachineForm(
        navn=navn,
        kategori=kategori,
        arbejdsbredde_m=_num(bredde, "Arbejdsbredden (m)", 0.1, 60),
        dybde_cm=int(depth) if depth is not None else None,
        vender_jord=turns,
        hastighed_kmt=_num(hastighed, "Hastigheden (km/t)", 0.5, 40),
        note=" ".join((note or "").split())[:500] or None,
    )


def create(db: Session, form: MachineForm) -> Maskine:
    clash = db.scalar(select(Maskine.id).where(Maskine.navn == form.navn, Maskine.aktiv))
    if clash:
        raise MachineError(f"{form.navn} findes allerede.")
    m = Maskine(**form.__dict__, aktiv=True)
    db.add(m)
    db.flush()
    return m


def update(db: Session, machine_id: int, form: MachineForm) -> tuple[dict, dict]:
    """Settings of a machine are changed freely: passes keep the depth they were given."""
    m = get(db, machine_id)
    clash = db.scalar(
        select(Maskine.id).where(Maskine.navn == form.navn, Maskine.aktiv, Maskine.id != m.id)
    )
    if clash:
        raise MachineError(f"{form.navn} findes allerede.")
    before = as_dict(m)
    for k, v in form.__dict__.items():
        setattr(m, k, v)
    db.flush()
    return before, as_dict(m)


def get(db: Session, machine_id: int) -> Maskine:
    m = db.get(Maskine, machine_id)
    if m is None:
        raise MachineError("Maskinen findes ikke.")
    return m


def in_use(db: Session, machine_id: int) -> bool:
    return (
        db.scalar(select(Aktivitet.id).where(Aktivitet.redskab_id == machine_id).limit(1))
        is not None
    )


def remove(db: Session, machine_id: int) -> str:
    """Delete an unused machine; hide one that passes point to (history keeps it)."""
    m = get(db, machine_id)
    if in_use(db, m.id):
        m.aktiv = False
        db.flush()
        return "skjult"
    db.delete(m)
    db.flush()
    return "slettet"


def active(db: Session) -> list[Maskine]:
    order = {k: i for i, k in enumerate(MACHINE_KINDS)}
    rows = db.scalars(select(Maskine).where(Maskine.aktiv)).all()
    return sorted(rows, key=lambda m: (order[m.kategori], m.navn.lower()))


def for_work(db: Session, type_: str) -> list[Maskine]:
    kinds = FOR_WORK.get(type_, ())
    return [m for m in active(db) if m.kategori in kinds]


def as_dict(m: Maskine) -> dict:
    def plain(v):
        return float(v) if isinstance(v, Decimal) else v

    return {
        "id": m.id,
        "navn": m.navn,
        "kategori": m.kategori,
        "arbejdsbredde_m": plain(m.arbejdsbredde_m),
        "dybde_cm": m.dybde_cm,
        "vender_jord": m.vender_jord,
        "hastighed_kmt": plain(m.hastighed_kmt),
        "note": m.note,
    }


def summary(m: Maskine) -> str:
    """'3,0 m · 25 cm · vender jorden · 7 km/t'."""
    from markregister.display import number

    parts = []
    if m.arbejdsbredde_m is not None:
        parts.append(f"{number(m.arbejdsbredde_m)} m")
    if m.dybde_cm is not None:
        parts.append(f"{m.dybde_cm} cm")
    if m.vender_jord is True:
        parts.append("vender jorden")
    elif m.vender_jord is False and m.kategori in FOR_WORK["jordbearbejdning"]:
        parts.append("vender ikke jorden")
    if m.hastighed_kmt is not None:
        parts.append(f"{number(m.hastighed_kmt)} km/t")
    return " · ".join(parts)
