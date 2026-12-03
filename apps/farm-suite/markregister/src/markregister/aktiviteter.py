"""Field work (T4.1, T4.6): what was done, where (which strips), when, and with what.

The rules live here, not in the web layer, so they can be tested directly and reused by the
offline sync (T4.5) and other modules.
"""

from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister import striber
from markregister.models import (
    ACTIVITY_TYPES,
    Afgroedevalg,
    Aktivitet,
    AktivitetInput,
    AktivitetOmraade,
    Dyrkningsomraade,
    Input,
    Mark,
    MarkVersion,
)

TYPE_LABELS = {
    "jordbearbejdning": "Jordbearbejdning",
    "saaning": "Såning",
    "goedskning": "Gødskning",
    "kalkning": "Kalkning",
    "radrensning": "Radrensning",
    "ukrudtsharvning": "Ukrudtsharvning",
    "valsning": "Tromling/valsning",
    "sproejtning": "Sprøjtning",
    "slaet": "Slæt",
    "hoest": "Høst",
    "andet": "Andet",
}
TILLAGE_TOOLS = (
    "Plov",
    "Grubber",
    "Tallerkenharve",
    "Stubharve",
    "Rotorharve",
    "Kultivator",
    "Fræser",
    "Såbedsharve",
    "Strigle",
    "Direkte såning (ingen bearbejdning)",
)
SEED_UNITS = ("kg/ha", "frø/m²")
AREA_TOLERANCE_HA = Decimal("0.005")


class ActivityError(ValueError):
    pass


@dataclass
class InputLine:
    input_id: int
    dosis_pr_ha: Decimal | None = None
    maengde: Decimal | None = None


@dataclass
class ActivityForm:
    type: str
    mark_id: int
    saeson: int
    dato: date
    omraader: list[int]
    areal_ha: Decimal | None = None  # None: the whole of the chosen strips
    maskine: str | None = None
    note: str | None = None
    redskab: str | None = None
    dybde_cm: int | None = None
    vender_jord: bool | None = None
    afgroede_kode: int | None = None
    sort: str | None = None
    udsaed_maengde: Decimal | None = None
    udsaed_enhed: str | None = None
    parti: str | None = None
    raekkeafstand_cm: int | None = None
    inputs: list[InputLine] = field(default_factory=list)
    status: str = "udfoert"
    klient_uuid: str | None = None


@dataclass
class Saved:
    aktivitet: Aktivitet
    areal_ha: Decimal
    advarsler: list[str]


def number(value: str | None, label: str, *, integer: bool = False) -> Decimal | int | None:
    v = (value or "").strip().replace(",", ".")
    if not v:
        return None
    try:
        d = Decimal(v)
    except ArithmeticError as e:
        raise ActivityError(f"{label} skal være et tal.") from e
    if d < 0:
        raise ActivityError(f"{label} må ikke være negativ.")
    if integer:
        if d != d.to_integral_value():
            raise ActivityError(f"{label} skal være et helt tal.")
        return int(d)
    return d


def text(value: str | None, limit: int, label: str) -> str | None:
    v = " ".join((value or "").split()) or None
    if v and len(v) > limit:
        raise ActivityError(f"{label} må højst være {limit} tegn.")
    return v


def default_turns_soil(tool: str | None) -> bool | None:
    """Ploughing turns the soil; other tools by default do not."""
    if not tool:
        return None
    return "plov" in tool.lower()


def _q(d: Decimal, places: str = "0.001") -> Decimal:
    return d.quantize(Decimal(places), rounding=ROUND_HALF_UP)


def save(db: Session, form: ActivityForm, bruger_id: int | None) -> Saved:
    """Validate and store one activity. Raises ActivityError with a message for the user."""
    warnings: list[str] = []
    if form.type not in ACTIVITY_TYPES:
        raise ActivityError("Vælg hvilket arbejde det er.")
    if form.klient_uuid:
        existing = db.scalar(select(Aktivitet).where(Aktivitet.klient_uuid == form.klient_uuid))
        if existing is not None:  # the same registration sent twice (offline sync, T4.5)
            return Saved(existing, Decimal(0), ["Registreringen var allerede gemt."])

    mark = db.get(Mark, form.mark_id)
    version = db.scalar(
        select(MarkVersion).where(
            MarkVersion.mark_id == form.mark_id, MarkVersion.saeson == form.saeson
        )
    )
    if mark is None or version is None:
        raise ActivityError(f"Marken findes ikke i {form.saeson}.")
    parts = db.scalars(
        select(Dyrkningsomraade).where(Dyrkningsomraade.mark_version_id == version.id)
    ).all()
    chosen = [p for p in parts if p.id in set(form.omraader)]
    if not chosen or len(chosen) != len(set(form.omraader)):
        raise ActivityError("Vælg mindst ét område i marken.")
    chosen_ha = sum(Decimal(str(p.areal_ha)) for p in chosen)
    area = form.areal_ha if form.areal_ha is not None else chosen_ha
    if area <= 0:
        raise ActivityError("Arealet skal være større end 0.")
    if area > chosen_ha + AREA_TOLERANCE_HA:
        raise ActivityError(
            f"Arealet ({area:.2f} ha) er større end de valgte områder ({chosen_ha:.2f} ha)."
        )
    if form.dato > date.today():
        warnings.append("Datoen ligger i fremtiden. Er det en planlagt aktivitet?")
    if form.dato.year not in (form.saeson, form.saeson - 1):
        warnings.append(f"Datoen ligger ikke i {form.saeson} eller året før.")

    # Type rules (T4.6)
    if form.type == "jordbearbejdning" and not form.redskab:
        raise ActivityError("Vælg hvilket redskab der blev brugt.")
    if form.dybde_cm is not None and not 0 <= form.dybde_cm <= 100:
        raise ActivityError("Dybden skal være mellem 0 og 100 cm.")
    if form.udsaed_enhed and form.udsaed_enhed not in SEED_UNITS:
        raise ActivityError("Vælg kg/ha eller frø/m² for udsæden.")
    if form.raekkeafstand_cm is not None and not 5 <= form.raekkeafstand_cm <= 300:
        raise ActivityError("Rækkeafstand skal være mellem 5 og 300 cm.")

    # Input lines: dose per ha or total, the other is computed from the treated area.
    lines: list[tuple[Input, Decimal, Decimal]] = []
    for n, line in enumerate(form.inputs, start=1):
        item = db.get(Input, line.input_id)
        if item is None:
            raise ActivityError(f"Input {n} findes ikke.")
        if line.dosis_pr_ha is None and line.maengde is None:
            raise ActivityError(f"Angiv dosis pr. ha eller samlet mængde for {item.navn}.")
        if line.dosis_pr_ha is not None and line.maengde is not None:
            if abs(line.dosis_pr_ha * area - line.maengde) > Decimal("0.01") * max(line.maengde, 1):
                raise ActivityError(f"Dosis og samlet mængde for {item.navn} passer ikke sammen.")
        dose = line.dosis_pr_ha if line.dosis_pr_ha is not None else line.maengde / area
        total = line.maengde if line.maengde is not None else line.dosis_pr_ha * area
        lines.append((item, _q(dose), _q(total)))
    if form.type == "sproejtning" and not any(i.type == "middel" for i, _, _ in lines):
        raise ActivityError("En sprøjtning skal have mindst ét plantebeskyttelsesmiddel.")

    activity = Aktivitet(
        saeson=form.saeson,
        mark_id=mark.id,
        type=form.type,
        status=form.status,
        dato=form.dato,
        maskine=form.maskine,
        note=form.note,
        redskab=form.redskab,
        dybde_cm=form.dybde_cm,
        vender_jord=form.vender_jord
        if form.vender_jord is not None
        else default_turns_soil(form.redskab)
        if form.type == "jordbearbejdning"
        else None,
        sort=form.sort,
        udsaed_maengde=form.udsaed_maengde,
        udsaed_enhed=form.udsaed_enhed,
        parti=form.parti,
        raekkeafstand_cm=form.raekkeafstand_cm,
        udfoert_af=bruger_id,
        klient_uuid=form.klient_uuid,
    )
    db.add(activity)
    db.flush()
    # Spread a smaller treated area proportionally over the chosen strips.
    for p in chosen:
        share = Decimal(str(p.areal_ha)) / chosen_ha * area
        db.add(
            AktivitetOmraade(
                aktivitet_id=activity.id, omraade_id=p.id, areal_ha=_q(share, "0.0001")
            )
        )
    for item, dose, total in lines:
        db.add(
            AktivitetInput(
                aktivitet_id=activity.id, input_id=item.id, maengde=total, dosis_pr_ha=dose
            )
        )

    # Sowing sets the crop of the strips for the year (no need to register it twice).
    # Only the fields the sowing gives are overwritten; e.g. a catch crop already set stays.
    if form.type == "saaning" and form.afgroede_kode:
        for p in chosen:
            old = db.scalar(select(Afgroedevalg).where(Afgroedevalg.omraade_id == p.id))
            crop = striber.CropInput(
                form.afgroede_kode,
                form.sort or (old.sort if old else None),
                old.efterafgroede if old else None,
                form.raekkeafstand_cm or (old.raekkeafstand_cm if old else None),
            )
            try:
                striber.set_crop(db, p, crop)
            except striber.StripError as e:
                raise ActivityError(str(e)) from e
    db.flush()
    return Saved(activity, _q(area, "0.01"), warnings)
