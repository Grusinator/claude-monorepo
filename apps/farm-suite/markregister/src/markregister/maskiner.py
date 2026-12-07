"""Machines: the farm's tractors and implements, with what a pass with each usually is like
(working width, depth, whether it turns the soil, driving speed) and what an hour with it costs.
A pass can name its implement (aktivitet.redskab_id); its depth and soil turning are then filled
in from it, and its cost goes into the gross margin (V17): hours from the GPS track when there is
one, else area / capacity, capacity = width x speed / 10 x the field efficiency (an assumption).

Machines are never deleted once a pass uses them: they are hidden (aktiv = False) instead.
"""

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from markregister.models import (
    MACHINE_KINDS,
    Aktivitet,
    AktivitetOmraade,
    AktivitetSpor,
    Maskine,
)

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
    "vandingsmaskine": "Vandingsmaskine",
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
    "sproejtning": ("sproejte",),
    "vanding": ("vandingsmaskine",),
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
    pris_kr_time: Decimal | None = None


@dataclass(frozen=True)
class Standard:
    """A common machine to pick from a list (S1). Speeds and depths are estimates."""

    navn: str
    kategori: str
    bredde: str = ""
    dybde: str = ""
    hastighed: str = ""
    note: str = ""
    forvalgt: bool = True  # ticked beforehand: the farm has said it has one


STANDARD = {
    "plov-4": Standard("4-furet vendeplov", "plov", "1,4", "20", "6", "Bredde antaget"),
    "harve-3": Standard("Såbedsharve 3 m", "harve", "3", "6", "8", "Bredde antaget", False),
    "saamaskine-3": Standard("Såmaskine 3 m", "saamaskine", "3", "3", "8"),
    "strigle-12": Standard("Strigle 12 m", "strigle", "12", "2", "7"),
    "goedningsspreder": Standard(
        "Tallerkengødningsspreder", "goedningsspreder", "12", "", "8",
        "Blå med tragt. Model mangler, bredde antaget",
    ),
    "sproejte-12": Standard("Sprøjte 12 m", "sproejte", "12", "", "6", "Bredde antaget", False),
    "vandingsmaskine": Standard("Vandingsmaskine", "vandingsmaskine"),
    "mejetaersker-3": Standard("Dronningborg 1250", "mejetaersker", "3", "", "4", "3 m skærebord"),
}  # fmt: skip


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
    pris: str = "",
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
        pris_kr_time=_whole(pris),
    )


def _whole(pris: str) -> Decimal | None:
    v = _num((pris or "").replace(".", "").replace(" ", ""), "Prisen pr. time", 0, 100000)
    return v.quantize(Decimal("1")) if v is not None else None


def create(db: Session, form: MachineForm) -> Maskine:
    clash = db.scalar(select(Maskine.id).where(Maskine.navn == form.navn, Maskine.aktiv))
    if clash:
        raise MachineError(f"{form.navn} findes allerede.")
    m = Maskine(**form.__dict__, aktiv=True)
    db.add(m)
    db.flush()
    return m


def owned_standard(db: Session) -> set[str]:
    """The standard machines the farm has: added from the list, or typed in under the same name."""
    mine = active(db)
    names = {m.navn for m in mine}
    return {m.standard for m in mine if m.standard} | {
        k for k, s in STANDARD.items() if s.navn in names
    }


def add_standard(db: Session, keys: list[str]) -> list[Maskine]:
    if not keys or set(keys) - set(STANDARD):
        raise MachineError("Vælg mindst én maskine fra listen.")
    there = [STANDARD[k].navn for k in STANDARD if k in owned_standard(db) & set(keys)]
    if there:
        raise MachineError(f"{', '.join(there)} er allerede tilføjet.")
    made = []
    for key in dict.fromkeys(keys):
        s = STANDARD[key]
        m = create(
            db,
            parse_form(s.navn, s.kategori, s.bredde, s.dybde, hastighed=s.hastighed, note=s.note),
        )
        m.standard = key
        made.append(m)
    db.flush()
    return made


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
        "pris_kr_time": plain(m.pris_kr_time),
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


# --- cost (V17) ---


def capacity_ha_t(m: Maskine, efficiency) -> Decimal | None:
    """Hectares per hour: width (m) x speed (km/h) / 10 x the share of the time spent working."""
    if not m.arbejdsbredde_m or not m.hastighed_kmt:
        return None
    ha = D(m.arbejdsbredde_m) * D(m.hastighed_kmt) / 10 * D(efficiency)
    return ha.quantize(Decimal("0.01"))


def cost_kr_ha(m: Maskine, efficiency) -> Decimal | None:
    cap = capacity_ha_t(m, efficiency)
    if not cap or m.pris_kr_time is None:
        return None
    return (D(m.pris_kr_time) / cap).quantize(Decimal("1"))


def D(x) -> Decimal:
    return x if isinstance(x, Decimal) else Decimal(str(x))


@dataclass
class PassCost:
    maskine: str
    areal_ha: Decimal
    timer: Decimal | None
    fra_spor: bool
    kr: Decimal | None
    mangler: str | None = None


def pass_costs(db: Session, mark_id: int, saeson: int, efficiency) -> list[PassCost]:
    """Machine cost of a field's passes in a season (planned and done) that name an implement."""
    rows = db.execute(
        select(Aktivitet.id, Maskine, func.sum(AktivitetOmraade.areal_ha))
        .join(Maskine, Maskine.id == Aktivitet.redskab_id)
        .join(AktivitetOmraade, AktivitetOmraade.aktivitet_id == Aktivitet.id)
        .where(
            Aktivitet.mark_id == mark_id,
            Aktivitet.saeson == saeson,
            Aktivitet.slettet.is_(None),
            Aktivitet.erstattet.is_(None),
            Aktivitet.annulleret.is_(None),
        )
        .group_by(Aktivitet.id, Maskine.id)
        .order_by(Aktivitet.id)
    ).all()
    if not rows:
        return []
    seconds = dict(
        db.execute(
            select(AktivitetSpor.aktivitet_id, func.sum(AktivitetSpor.koerselstid_s))
            .where(AktivitetSpor.aktivitet_id.in_([r[0] for r in rows]))
            .group_by(AktivitetSpor.aktivitet_id)
        ).all()
    )
    out = []
    for aktivitet_id, m, ha in rows:
        ha = D(ha or 0)
        secs = seconds.get(aktivitet_id)
        cap = capacity_ha_t(m, efficiency)
        if secs:
            hours = (Decimal(secs) / 3600).quantize(Decimal("0.01"))
        elif cap:
            hours = (ha / cap).quantize(Decimal("0.01"))
        else:
            out.append(PassCost(m.navn, ha, None, False, None, f"bredde og hastighed for {m.navn}"))
            continue
        if m.pris_kr_time is None:
            out.append(PassCost(m.navn, ha, hours, bool(secs), None, f"timepris for {m.navn}"))
            continue
        kr = (hours * D(m.pris_kr_time)).quantize(Decimal("1"))
        out.append(PassCost(m.navn, ha, hours, bool(secs), kr))
    return out
