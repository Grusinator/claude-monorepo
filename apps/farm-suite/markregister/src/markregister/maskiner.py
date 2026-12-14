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
    kapacitet_ha_t: Decimal | None = None
    diesel_l_t: Decimal | None = None
    maskinstation_kr_ha: Decimal | None = None
    effekt_kw: Decimal | None = None  # P16: electric power (irrigator, pump)
    vand_m3_t: Decimal | None = None  # P16: water an hour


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
        "Tallerkengødningsspreder", "goedningsspreder", "15", "", "8",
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
    kapacitet: str = "",
    diesel: str = "",
    maskinstation: str = "",
    effekt: str = "",
    vand: str = "",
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
        kapacitet_ha_t=_num(kapacitet, "Effektiv kapacitet (ha/time)", 0.01, 100),
        diesel_l_t=_num(diesel, "Diesel (l/time)", 0, 200),
        maskinstation_kr_ha=_num(
            (maskinstation or "").replace(".", "").replace(" ", ""),
            "Maskinstation (kr/ha)",
            0,
            100000,
        ),
        effekt_kw=_num(effekt, "Strøm (kW)", 0, 2000),
        vand_m3_t=_num(vand, "Vand (m³/time)", 0.1, 2000),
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
        "kapacitet_ha_t": plain(m.kapacitet_ha_t),
        "diesel_l_t": plain(m.diesel_l_t),
        "maskinstation_kr_ha": plain(m.maskinstation_kr_ha),
        "effekt_kw": plain(m.effekt_kw),
        "vand_m3_t": plain(m.vand_m3_t),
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
    """Hectares per hour: the farm's own effective figure (P10), else width (m) x speed (km/h) / 10
    x the share of the time spent working."""
    if m.kapacitet_ha_t:
        return D(m.kapacitet_ha_t)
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


# P10: proposed figures per kind for an old ~80 hp tractor (IH 80s) and ordinary implements, used
# until the farm types its own: effective ha per hour (turns and filling included) and diesel l/h.
PROPOSED = {
    "plov": ("0.6", "14"), "grubber": ("1.5", "14"), "harve": ("1.8", "10"),
    "tallerkenharve": ("1.8", "14"), "rotorharve": ("0.9", "14"), "fraeser": ("0.6", "13"),
    "tromle": ("3.5", "7"), "strigle": ("6", "6"), "radrenser": ("1.2", "6"),
    "saamaskine": ("1.6", "8"), "goedningsspreder": ("7", "6"), "gyllevogn": ("1.5", "10"),
    "sproejte": ("6", "6"), "mejetaersker": ("0.8", "18"), "presser": ("2", "10"),
    "andet": ("1.5", "10"),
    # P16: moving the irrigator's hose and gun, ha watered per hour of work; electric, no diesel
    "vandingsmaskine": ("4", "0"),
}  # fmt: skip


@dataclass
class Proposal:
    kapacitet_ha_t: Decimal | None
    diesel_l_t: Decimal | None


def proposed(m: Maskine) -> Proposal:
    cap, diesel = PROPOSED.get(m.kategori, (None, None))
    return Proposal(D(cap) if cap else None, D(diesel) if diesel else None)


@dataclass
class HoursAndCosts:
    """One pass's hours and what it costs, kept apart (P10): diesel, contractor, own machines."""

    timer: Decimal | None
    diesel_l: Decimal = Decimal(0)
    diesel_kr: Decimal = Decimal(0)
    maskinstation_kr: Decimal = Decimal(0)
    egne_kr: Decimal = Decimal(0)
    foreslaaet: bool = False  # a proposed figure was used
    mangler: str | None = None


def hours_and_costs(
    m: Maskine, areal_ha, diesel_kr_l, efficiency=None, hours: Decimal | None = None
) -> HoursAndCosts:
    """Hours for `areal_ha` with the machine (or the hours given, from a track), and the costs:
    a contractor's price per ha replaces diesel and own costs."""
    ha, guess = D(areal_ha), False
    if m.maskinstation_kr_ha is not None:
        return HoursAndCosts(None, maskinstation_kr=(ha * D(m.maskinstation_kr_ha)).quantize(
            Decimal("1")))  # fmt: skip
    prop = proposed(m)
    if hours is None:
        cap = capacity_ha_t(m, efficiency) if efficiency is not None else (
            D(m.kapacitet_ha_t) if m.kapacitet_ha_t else None)  # fmt: skip
        if cap is None:
            cap, guess = prop.kapacitet_ha_t, True
        if not cap:
            return HoursAndCosts(None, mangler=f"ha/time for {m.navn}")
        hours = (ha / cap).quantize(Decimal("0.01"))
    per_hour = D(m.diesel_l_t) if m.diesel_l_t is not None else prop.diesel_l_t
    if m.diesel_l_t is None and per_hour is not None:
        guess = True
    litres = (hours * per_hour).quantize(Decimal("0.1")) if per_hour is not None else Decimal(0)
    own = (hours * D(m.pris_kr_time)).quantize(Decimal("1")) if m.pris_kr_time else Decimal(0)
    return HoursAndCosts(
        hours, litres, (litres * D(diesel_kr_l)).quantize(Decimal("1")), Decimal(0), own, guess
    )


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
