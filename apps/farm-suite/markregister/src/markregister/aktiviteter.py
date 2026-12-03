"""Field work (T4.1, T4.6): what was done, where (which strips), when, and with what.

The rules live here, not in the web layer, so they can be tested directly and reused by the
offline sync (T4.5) and other modules.
"""

from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import func, select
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
        registreret_af=bruger_id,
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


# --- planned work: edit and carry out; done work: correct and cancel (never overwritten) ---


@dataclass
class Revision:
    """What a user may change on a piece of work (the areas stay; replan to change them)."""

    dato: date
    redskab: str | None = None
    dybde_cm: int | None = None
    note: str | None = None
    doser: dict[int, Decimal] = field(default_factory=dict)  # input_id -> dose per ha


def _snapshot(db: Session, a: Aktivitet) -> dict:
    lines = db.execute(
        select(AktivitetInput.input_id, AktivitetInput.dosis_pr_ha).where(
            AktivitetInput.aktivitet_id == a.id
        )
    ).all()
    return {
        "dato": a.dato.isoformat(),
        "redskab": a.redskab,
        "dybde_cm": a.dybde_cm,
        "note": a.note,
        "doser": {str(i): str(d) for i, d in lines},
    }


def _area_ha(db: Session, activity_id: int) -> Decimal:
    total = db.scalar(
        select(func.sum(AktivitetOmraade.areal_ha)).where(
            AktivitetOmraade.aktivitet_id == activity_id
        )
    )
    return Decimal(str(total or 0))


def _check(rev: Revision, type_: str) -> None:
    if type_ == "jordbearbejdning" and not rev.redskab:
        raise ActivityError("Vælg hvilket redskab der bruges.")
    if rev.dybde_cm is not None and not 0 <= rev.dybde_cm <= 100:
        raise ActivityError("Dybden skal være mellem 0 og 100 cm.")
    for dose in rev.doser.values():
        if dose is None or dose <= 0:
            raise ActivityError("En dosis skal være større end 0.")


def _get(db: Session, activity_id: int) -> Aktivitet:
    a = db.get(Aktivitet, activity_id)
    if a is None or a.slettet is not None:
        raise ActivityError("Opgaven findes ikke.")
    return a


def edit_planned(db: Session, activity_id: int, rev: Revision) -> tuple[dict, dict]:
    """Planned work is an intention: it is simply changed (the audit log keeps who and what)."""
    a = _get(db, activity_id)
    if a.status != "planlagt":
        raise ActivityError('Udført arbejde rettes med "Ret", som laver en ny version.')
    _check(rev, a.type)
    before = _snapshot(db, a)
    area = _area_ha(db, a.id)
    for line in db.scalars(select(AktivitetInput).where(AktivitetInput.aktivitet_id == a.id)):
        if line.input_id in rev.doser:
            line.dosis_pr_ha = _q(rev.doser[line.input_id])
            line.maengde = _q(rev.doser[line.input_id] * area)
    a.dato, a.redskab, a.dybde_cm, a.note = rev.dato, rev.redskab, rev.dybde_cm, rev.note
    if a.type == "jordbearbejdning":
        a.vender_jord = default_turns_soil(rev.redskab)
    db.flush()
    return before, _snapshot(db, a)


def carry_out(db: Session, activity_id: int, rev: Revision, bruger_id: int | None) -> Aktivitet:
    """Planned work is done: the same row becomes done work, with the real date and amounts."""
    a = _get(db, activity_id)
    if a.status != "planlagt":
        raise ActivityError("Opgaven er allerede udført.")
    if rev.dato > date.today():
        raise ActivityError("Udført arbejde kan ikke have en dato i fremtiden.")
    edit_planned(db, activity_id, rev)  # dates and doses first, while it is still planned
    a.status = "udfoert"
    a.udfoert_af = bruger_id
    a.registreret_af = bruger_id
    db.flush()
    return a


def _current(db: Session, activity_id: int) -> Aktivitet:
    a = _get(db, activity_id)
    if a.status != "udfoert":
        raise ActivityError("Kun udført arbejde rettes og annulleres her.")
    if a.erstattet is not None:
        raise ActivityError("Der findes en nyere version af registreringen. Ret den i stedet.")
    if a.annulleret is not None:
        raise ActivityError("Registreringen er annulleret.")
    return a


def correct(
    db: Session, activity_id: int, rev: Revision, grund: str | None, bruger_id: int | None
) -> Aktivitet:
    """Done work is never overwritten: the correction is a new version that replaces the old."""
    from datetime import datetime

    old = _current(db, activity_id)
    _check(rev, old.type)
    if rev.dato > date.today():
        raise ActivityError("Udført arbejde kan ikke have en dato i fremtiden.")
    before = _snapshot(db, old)
    doses = {i: _q(Decimal(d)) for i, d in before["doser"].items()}
    after = {
        "dato": rev.dato.isoformat(),
        "redskab": rev.redskab,
        "dybde_cm": rev.dybde_cm,
        "note": rev.note,
        "doser": {i: _q(rev.doser.get(int(i), d)) for i, d in doses.items()},
    }
    if after == {**before, "doser": doses}:
        raise ActivityError("Intet er ændret.")
    copy = {
        c.key: getattr(old, c.key)
        for c in Aktivitet.__table__.columns
        if c.key not in ("id", "oprettet", "aendret", "klient_uuid", "erstattet")
    }
    new = Aktivitet(
        **{
            **copy,
            "dato": rev.dato,
            "redskab": rev.redskab,
            "dybde_cm": rev.dybde_cm,
            "note": rev.note,
            "vender_jord": default_turns_soil(rev.redskab)
            if old.type == "jordbearbejdning"
            else old.vender_jord,
            "erstatter_id": old.id,
            "rettelse_grund": text(grund, 500, "Begrundelsen"),
            "registreret_af": bruger_id,
        }
    )
    db.add(new)
    db.flush()
    area = _area_ha(db, old.id)
    for row in db.scalars(select(AktivitetOmraade).where(AktivitetOmraade.aktivitet_id == old.id)):
        db.add(
            AktivitetOmraade(aktivitet_id=new.id, omraade_id=row.omraade_id, areal_ha=row.areal_ha)
        )
    for line in db.scalars(select(AktivitetInput).where(AktivitetInput.aktivitet_id == old.id)):
        dose = rev.doser.get(line.input_id, Decimal(str(line.dosis_pr_ha)))
        db.add(
            AktivitetInput(
                aktivitet_id=new.id,
                input_id=line.input_id,
                dosis_pr_ha=_q(dose),
                maengde=_q(dose * area),
            )
        )
    old.erstattet = datetime.now().astimezone()
    db.flush()
    return new


def cancel(db: Session, activity_id: int, grund: str | None, bruger_id: int | None) -> Aktivitet:
    """Done work that should not have been registered: kept, marked cancelled, with a reason."""
    from datetime import datetime

    a = _current(db, activity_id)
    reason = text(grund, 500, "Begrundelsen")
    if not reason:
        raise ActivityError("Skriv hvorfor registreringen annulleres.")
    a.annulleret = datetime.now().astimezone()
    a.annulleret_grund = reason
    a.annulleret_af = bruger_id
    db.flush()
    return a


def versions(db: Session, activity_id: int) -> list[Aktivitet]:
    """The registration and the versions it replaced, newest first."""
    chain, a = [], db.get(Aktivitet, activity_id)
    while a is not None:
        chain.append(a)
        a = db.get(Aktivitet, a.erstatter_id) if a.erstatter_id else None
    return chain
