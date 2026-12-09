"""Field work: passes (kørsler) — what was done, where, when, and with what.

A pass has its own surface (geometri): a copy of the chosen cultivation areas, a drawn part of
them, or later a GPS track. Its link to the areas (AktivitetOmraade, with hectares) is worked out
from that surface when it is registered. What is specific to the kind of work (tool and depth,
seed, nutrients, spray, harvest) is in its own detail table.

Planned work is an intention and is simply changed. Done work is never overwritten: corrections
are new versions, and the database enforces it.

The rules live here, not in the web layer, so they can be tested directly and reused by the
offline sync (T4.5) and other modules.
"""

from dataclasses import dataclass, field, replace
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union
from shapely.validation import make_valid
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from markregister import hoest, omraader, striber
from markregister.models import (
    ACTIVITY_TYPES,
    DETAIL_MODELS,
    HARVEST_METHODS,
    Afgroede,
    Afgroedevalg,
    Aktivitet,
    AktivitetInput,
    AktivitetOmraade,
    Dyrkningsomraade,
    Input,
    Mark,
    MarkVersion,
    Maskine,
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
    "vanding": "Vanding",
    "andet": "Andet",
}
# P10: the kind of tillage, and the kind a machine does when nothing else is said
TILLAGE_LABELS = {
    "ploejning": "Pløjning",
    "harvning": "Harvning",
    "stubbearbejdning": "Stubbearbejdning",
    "grubning": "Grubning",
    "fraesning": "Fræsning",
    "direkte": "Direkte såning (ingen bearbejdning)",
}
ART_OF_KIND = {
    "plov": "ploejning",
    "harve": "harvning",
    "tallerkenharve": "stubbearbejdning",
    "rotorharve": "harvning",
    "grubber": "grubning",
    "fraeser": "fraesning",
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
# A drawn surface counts on an area only where it covers more than this (slivers at edges).
MIN_OVERLAP_M2 = 10
TO_KG = {"kg": Decimal(1), "t": Decimal(1000), "m3": Decimal(1000)}  # m³ of slurry counts as 1 t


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
    dato_til: date | None = None  # planned work: the last day of its period
    areal_ha: Decimal | None = None  # None: the surface's own area (legacy: part of the areas)
    flade: BaseGeometry | None = None  # EPSG:25832; None: the whole of the chosen areas
    flade_kilde: str | None = None
    maskine: str | None = None
    redskab_id: int | None = None  # the implement (maskine.id); fills in tool, depth, turning
    note: str | None = None
    detaljer: dict = field(default_factory=dict)  # per kind of work, see DETAIL_FIELDS
    inputs: list[InputLine] = field(default_factory=list)
    status: str = "udfoert"
    klient_uuid: str | None = None
    # kept for the old form (/log/ny): they go into detaljer
    redskab: str | None = None
    dybde_cm: int | None = None
    vender_jord: bool | None = None
    afgroede_kode: int | None = None
    sort: str | None = None
    udsaed_maengde: Decimal | None = None
    udsaed_enhed: str | None = None
    parti: str | None = None
    raekkeafstand_cm: int | None = None

    def all_details(self) -> dict:
        old = {
            "redskab": self.redskab,
            "dybde_cm": self.dybde_cm,
            "vender_jord": self.vender_jord,
            "afgroede_kode": self.afgroede_kode,
            "sort": self.sort,
            "udsaed_maengde": self.udsaed_maengde,
            "udsaed_enhed": self.udsaed_enhed,
            "parti": self.parti,
            "raekkeafstand_cm": self.raekkeafstand_cm,
        }
        return {**{k: v for k, v in old.items() if v is not None}, **self.detaljer}


@dataclass
class Saved:
    aktivitet: Aktivitet
    areal_ha: Decimal
    advarsler: list[str]


# Fields a user gives per kind of work (nutrients are worked out, not given).
DETAIL_FIELDS = {
    "jordbearbejdning": ("redskab", "dybde_cm", "vender_jord", "art"),
    "saaning": (
        "afgroede_kode",
        "sort",
        "udsaed_maengde",
        "udsaed_enhed",
        "parti",
        "raekkeafstand_cm",
    ),
    "sproejtning": ("formaal", "vand_l_ha"),
    "hoest": (
        "maengde_t",
        "maengde_t_ha",  # instead of the total: worked out from the pass's area, not stored
        "vand_pct",
        "metode",
        "halm_baller",
        "halm_t_balle",
        "halm_t",
        "halm_metode",
    ),
}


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


def _machine(db: Session, type_: str, redskab_id: int | None, values: dict) -> dict:
    """Details filled in from the chosen implement: its name as the tool, and its usual depth
    and soil turning where the form gives none."""
    if not redskab_id:
        return values
    m = db.get(Maskine, int(redskab_id))
    if m is None:
        raise ActivityError("Vælg en maskine fra listen.")
    if type_ != "jordbearbejdning":
        return values
    out = {**values, "redskab": m.navn}
    if not out.get("art"):
        out["art"] = ART_OF_KIND.get(m.kategori)
    if out.get("dybde_cm") is None:
        out["dybde_cm"] = m.dybde_cm
    if out.get("vender_jord") is None:
        out["vender_jord"] = m.vender_jord
    return out


def _check_period(start: date, end: date | None) -> None:
    if end is not None and end < start:
        raise ActivityError("Perioden kan ikke slutte, før den begynder.")


def _check_machine(db: Session, redskab_id: int | None) -> None:
    if redskab_id:
        m = db.get(Maskine, int(redskab_id))
        if m is None or not m.aktiv:
            raise ActivityError("Vælg en maskine fra listen.")


def _surface(areas: list[Dyrkningsomraade], flade: BaseGeometry | None):
    """The worked surface (within the chosen areas) and the hectares on each area."""
    shapes = {a.id: omraader.to_shape(a.geometri) for a in areas}
    whole = unary_union(list(shapes.values()))
    if flade is None:
        return omraader.as_multipolygon(whole), {a.id: Decimal(str(a.areal_ha)) for a in areas}
    part = make_valid(flade).intersection(whole)
    if part.is_empty or part.area < MIN_OVERLAP_M2:
        raise ActivityError("Det tegnede stykke ligger ikke i de valgte områder.")
    per_area = {}
    for aid, shape in shapes.items():
        overlap = shape.intersection(part).area
        if overlap >= MIN_OVERLAP_M2:
            per_area[aid] = _q(Decimal(str(overlap)) / 10_000, "0.0001")
    return omraader.as_multipolygon(part), per_area


def nutrients(
    db: Session, lines: list[tuple[Input, Decimal, Decimal]]
) -> tuple[Decimal, Decimal, Decimal]:
    """kg N, P and K per ha from input lines (input, dose per ha in its unit, total)."""
    n = p = k = Decimal(0)
    for item, dose, _ in lines:
        factor = TO_KG.get(item.enhed)
        if factor is None:
            continue
        kg = dose * factor / 100
        n += kg * Decimal(str(item.n_pct or 0))
        p += kg * Decimal(str(item.p_pct or 0))
        k += kg * Decimal(str(item.k_pct or 0))
    return _q(n, "0.01"), _q(p, "0.01"), _q(k, "0.01")


def _details(db: Session, type_: str, values: dict) -> dict:
    """Check and normalise the details of one kind of work."""
    v = {k: values.get(k) for k in DETAIL_FIELDS.get(type_, ())}
    if type_ == "jordbearbejdning":
        v["redskab"] = text(v["redskab"], 100, "Redskab")
        if not v["redskab"]:
            raise ActivityError("Vælg hvilket redskab der bruges.")
        if v["dybde_cm"] is not None and not 0 <= int(v["dybde_cm"]) <= 100:
            raise ActivityError("Dybden skal være mellem 0 og 100 cm.")
        if v["vender_jord"] is None:
            v["vender_jord"] = default_turns_soil(v["redskab"])
        v["art"] = v["art"] or None
        if v["art"] is not None and v["art"] not in TILLAGE_LABELS:
            raise ActivityError("Vælg hvilken slags jordbearbejdning det er.")
    elif type_ == "saaning":
        if v["afgroede_kode"] is not None and db.get(Afgroede, int(v["afgroede_kode"])) is None:
            raise ActivityError("Vælg en afgrøde fra listen.")
        if v["udsaed_enhed"] and v["udsaed_enhed"] not in SEED_UNITS:
            raise ActivityError("Vælg kg/ha eller frø/m² for udsæden.")
        if v["raekkeafstand_cm"] is not None and not 5 <= int(v["raekkeafstand_cm"]) <= 300:
            raise ActivityError("Rækkeafstand skal være mellem 5 og 300 cm.")
        v["sort"] = text(v["sort"], 100, "Sort")
        v["parti"] = text(v["parti"], 100, "Parti")
    elif type_ == "sproejtning":
        v["formaal"] = text(v["formaal"], 200, "Formål")
    elif type_ == "hoest":
        v["metode"] = v["metode"] or "skoen"
        if v["metode"] not in HARVEST_METHODS:
            raise ActivityError("Vælg om mængden er skønnet, talt i læs eller vejet.")
        if v["vand_pct"] is not None and not 0 <= Decimal(str(v["vand_pct"])) < 100:
            raise ActivityError("Vand % skal være mellem 0 og 100.")
        if v["maengde_t"] is not None:
            v["maengde_t_ha"] = None  # the total wins
        if v["halm_t"] is None:
            v["halm_t"] = hoest.straw_total(v["halm_baller"], v["halm_t_balle"])
        if v["halm_baller"] is not None and v["halm_t_balle"] is None and v["halm_t"] is not None:
            if int(v["halm_baller"]) > 0:
                v["halm_t_balle"] = (Decimal(str(v["halm_t"])) / int(v["halm_baller"])).quantize(
                    Decimal("0.001")
                )
        if v["halm_t"] is None:
            v["halm_metode"] = None
        else:
            v["halm_metode"] = v["halm_metode"] or "skoen"
            if v["halm_metode"] not in HARVEST_METHODS:
                raise ActivityError("Vælg om halmen er skønnet, talt i læs eller vejet.")
    return v


def _seed(type_: str, values: dict, lines) -> dict:
    """A sowing with seed from the stock: crop and variety from the seed where the form gives
    none, and the seed rate is the seed line's dose (kg per ha)."""
    seed = next(((i, d) for i, d, _ in lines if i.type == "froe"), None)
    if type_ != "saaning" or seed is None:
        return values
    item, dose = seed
    out = dict(values)
    if item.afgroede_kode:
        code = int(out.get("afgroede_kode") or item.afgroede_kode)
        if code != item.afgroede_kode and code not in item.andre_koder:
            raise ActivityError(f"{item.navn} har ikke afgrødekode {code}.")
        out["afgroede_kode"] = code
    if not out.get("sort") and item.sort:
        out["sort"] = item.sort
    out["udsaed_maengde"], out["udsaed_enhed"] = _q(dose, "0.01"), "kg/ha"
    return out


def _write_details(db: Session, a: Aktivitet, values: dict, lines) -> None:
    model = DETAIL_MODELS.get(a.type)
    if model is None:
        return
    row = db.get(model, a.id) or model(aktivitet_id=a.id)
    if a.type == "goedskning":
        row.n_kg_ha, row.p_kg_ha, row.k_kg_ha = nutrients(db, lines)
    else:
        values = dict(_seed(a.type, values, lines))
        per_ha = values.pop("maengde_t_ha", None)
        if a.type == "hoest" and values.get("maengde_t") is None and per_ha is not None:
            db.flush()
            values["maengde_t"] = hoest.total_from_per_ha(per_ha, _area_ha(db, a.id))
        for k, val in values.items():
            setattr(row, k, val)
    db.add(row)


def work_name(db: Session, a: Aktivitet) -> str:
    """The pass's kind of work as shown: tillage by its own kind (P10)."""
    if a.type == "jordbearbejdning":
        art = detail_dict(db, a).get("art")
        if art:
            return TILLAGE_LABELS[art]
    return TYPE_LABELS.get(a.type, a.type)


def detail_dict(db: Session, a: Aktivitet) -> dict:
    model = DETAIL_MODELS.get(a.type)
    row = db.get(model, a.id) if model else None
    if row is None:
        return {}
    out = {}
    for c in model.__table__.columns:
        if c.key == "aktivitet_id":
            continue
        val = getattr(row, c.key)
        out[c.key] = float(val) if isinstance(val, Decimal) else val
    return out


def _lines(
    db: Session, inputs: list[InputLine], area: Decimal
) -> list[tuple[Input, Decimal, Decimal]]:
    """Input lines: dose per ha or total; the other is worked out from the area."""
    lines = []
    for n, line in enumerate(inputs, start=1):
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
    return lines


def save(db: Session, form: ActivityForm, bruger_id: int | None) -> Saved:
    """Validate and store one pass. Raises ActivityError with a message for the user."""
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
    surface, per_area = _surface(chosen, form.flade)
    worked_ha = sum(per_area.values())
    if form.flade is None and form.areal_ha is not None:  # the old form: a part, but not where
        if form.areal_ha <= 0:
            raise ActivityError("Arealet skal være større end 0.")
        if form.areal_ha > worked_ha + AREA_TOLERANCE_HA:
            raise ActivityError(
                f"Arealet ({form.areal_ha:.2f} ha) er større end de valgte områder "
                f"({worked_ha:.2f} ha)."
            )
        per_area = {k: _q(v / worked_ha * form.areal_ha, "0.0001") for k, v in per_area.items()}
        worked_ha = form.areal_ha
    if form.dato > date.today() and form.status == "udfoert":
        warnings.append("Datoen ligger i fremtiden. Er det en planlagt aktivitet?")
    _check_period(form.dato, form.dato_til)
    if form.dato.year not in (form.saeson, form.saeson - 1):
        warnings.append(f"Datoen ligger ikke i {form.saeson} eller året før.")

    _check_machine(db, form.redskab_id)
    given = _machine(db, form.type, form.redskab_id, form.all_details())
    lines = _lines(db, form.inputs, worked_ha)
    details = _details(db, form.type, _seed(form.type, given, lines))
    if form.type == "sproejtning" and not any(i.type == "middel" for i, _, _ in lines):
        raise ActivityError("En sprøjtning skal have mindst ét plantebeskyttelsesmiddel.")

    activity = Aktivitet(
        saeson=form.saeson,
        mark_id=mark.id,
        type=form.type,
        status=form.status,
        dato=form.dato,
        dato_til=form.dato_til if form.status == "planlagt" else None,
        maskine=form.maskine,
        redskab_id=form.redskab_id or None,
        note=form.note,
        geometri=omraader.ewkt(surface),
        flade_kilde=form.flade_kilde or ("tegnet" if form.flade is not None else "omraader"),
        udfoert_af=bruger_id,
        registreret_af=bruger_id,
        klient_uuid=form.klient_uuid,
    )
    db.add(activity)
    db.flush()
    for aid, ha in per_area.items():
        db.add(AktivitetOmraade(aktivitet_id=activity.id, omraade_id=aid, areal_ha=ha))
    for item, dose, total in lines:
        db.add(
            AktivitetInput(
                aktivitet_id=activity.id, input_id=item.id, maengde=total, dosis_pr_ha=dose
            )
        )
    _write_details(db, activity, details, lines)

    # Sowing sets the crop of the areas it covers (no need to register it twice).
    # Only the fields the sowing gives are overwritten; e.g. a catch crop already set stays.
    # Catch crop seed (U7) leaves the main crop alone and only names the area's catch crop.
    catch_seed = next((i for i, _, _ in lines if i.type == "froe" and i.er_efterafgroede), None)
    if form.type == "saaning" and catch_seed is not None:
        for choice in db.scalars(select(Afgroedevalg).where(Afgroedevalg.omraade_id.in_(per_area))):
            choice.efterafgroede = choice.efterafgroede or catch_seed.navn[:100]
    elif form.type == "saaning" and details.get("afgroede_kode"):
        for p in chosen:
            if p.id not in per_area:
                continue
            old = db.scalar(select(Afgroedevalg).where(Afgroedevalg.omraade_id == p.id))
            crop = striber.CropInput(
                int(details["afgroede_kode"]),
                details.get("sort") or (old.sort if old else None),
                old.efterafgroede if old else None,
                details.get("raekkeafstand_cm") or (old.raekkeafstand_cm if old else None),
            )
            try:
                striber.set_crop(db, p, crop)
            except striber.StripError as e:
                raise ActivityError(str(e)) from e
    db.flush()
    return Saved(activity, _q(worked_ha, "0.01"), warnings)


# --- planned work: edit and carry out; done work: correct and cancel (never overwritten) ---


KEEP = object()


@dataclass
class Revision:
    """What a user may change on a pass: date, note, doses, details, and the worked surface
    (within the same areas; replan to move it to other areas)."""

    dato: date
    note: str | None = None
    dato_til: date | object | None = KEEP  # the end of a planned period; None: no period
    doser: dict[int, Decimal] = field(default_factory=dict)  # input_id -> dose per ha
    detaljer: dict = field(default_factory=dict)
    flade: BaseGeometry | None = None  # None: keep the surface
    hele: bool = False  # True: back to the whole of its areas
    redskab_id: int | None = None  # None: keep the implement; 0: none
    kilde: str = "tegnet"  # where a new surface comes from: drawn, or a GPS track ("spor")
    # kept for callers that give tool and depth directly
    redskab: str | None = None
    dybde_cm: int | None = None

    def all_details(self) -> dict:
        old = {"redskab": self.redskab, "dybde_cm": self.dybde_cm}
        return {**{k: v for k, v in old.items() if v is not None}, **self.detaljer}


def _snapshot(db: Session, a: Aktivitet) -> dict:
    lines = db.execute(
        select(AktivitetInput.input_id, AktivitetInput.dosis_pr_ha).where(
            AktivitetInput.aktivitet_id == a.id
        )
    ).all()
    return {
        "dato": a.dato.isoformat(),
        "dato_til": a.dato_til.isoformat() if a.dato_til else None,
        "note": a.note,
        "areal_ha": str(_area_ha(db, a.id)),
        "flade": a.flade_kilde,
        "redskab_id": a.redskab_id,
        "detaljer": {k: v for k, v in detail_dict(db, a).items() if v is not None},
        "doser": {str(i): str(d) for i, d in lines},
    }


def _area_ha(db: Session, activity_id: int) -> Decimal:
    total = db.scalar(
        select(func.sum(AktivitetOmraade.areal_ha)).where(
            AktivitetOmraade.aktivitet_id == activity_id
        )
    )
    return Decimal(str(total or 0))


def _get(db: Session, activity_id: int) -> Aktivitet:
    a = db.get(Aktivitet, activity_id)
    if a is None or a.slettet is not None:
        raise ActivityError("Opgaven findes ikke.")
    return a


def _areas_of(db: Session, activity_id: int) -> list[Dyrkningsomraade]:
    return list(
        db.scalars(
            select(Dyrkningsomraade)
            .join(AktivitetOmraade, AktivitetOmraade.omraade_id == Dyrkningsomraade.id)
            .where(AktivitetOmraade.aktivitet_id == activity_id)
        )
    )


def _plain(d: dict) -> dict:
    """Values comparable across Decimal, float, int and str (form input)."""
    out = {}
    for k, v in d.items():
        if isinstance(v, bool) or v is None:
            out[k] = v
        else:
            try:
                out[k] = float(v)
            except (TypeError, ValueError):
                out[k] = v
    return out


def _merged_details(db: Session, a: Aktivitet, rev: Revision) -> dict:
    current = detail_dict(db, a)
    given = rev.all_details()
    if rev.redskab_id and rev.redskab_id != a.redskab_id:
        _check_machine(db, rev.redskab_id)
        given = _machine(db, a.type, rev.redskab_id, given)
    if a.type == "hoest":  # a new per-ha figure or bale count replaces the old totals
        if given.get("maengde_t_ha") is not None and given.get("maengde_t") is None:
            current.pop("maengde_t", None)
        if given.get("halm_t") is None and (
            given.get("halm_baller") is not None or given.get("halm_t_balle") is not None
        ):
            current.pop("halm_t", None)
        if given.get("halm_t") is not None and given.get("halm_t_balle") is None:
            current.pop("halm_t_balle", None)
    return _details(db, a.type, {**current, **given})


def _new_surface(db: Session, a: Aktivitet, rev: Revision):
    """(surface, hectares per area, kilde) after a revision, or None to keep the current."""
    if rev.flade is None and not rev.hele:
        return None
    areas = _areas_of(db, a.id)
    surface, per_area = _surface(areas, None if rev.hele else rev.flade)
    return surface, per_area, "omraader" if rev.hele else rev.kilde


def revision_area(db: Session, activity_id: int, rev: Revision) -> Decimal:
    """The hectares a pass will cover after a revision (to turn a total into a dose per ha)."""
    a = _get(db, activity_id)
    new = _new_surface(db, a, rev)
    if new is None:
        return _area_ha(db, a.id)
    return sum(new[1].values(), Decimal(0))


def edit_planned(db: Session, activity_id: int, rev: Revision) -> tuple[dict, dict]:
    """Planned work is an intention: it is simply changed (the audit log keeps who and what)."""
    a = _get(db, activity_id)
    if a.status != "planlagt":
        raise ActivityError('Udført arbejde rettes med "Ret", som laver en ny version.')
    before = _snapshot(db, a)
    end = rev.dato_til
    if end is KEEP:  # a new first day keeps the last one, unless it is later
        end = a.dato_til if a.dato_til and a.dato_til >= rev.dato else None
    _check_period(rev.dato, end)
    details = _merged_details(db, a, rev)
    for dose in rev.doser.values():
        if dose is None or dose <= 0:
            raise ActivityError("En dosis skal være større end 0.")
    new = _new_surface(db, a, rev)
    if new is not None:
        surface, per_area, kilde = new
        for row in db.scalars(
            select(AktivitetOmraade).where(AktivitetOmraade.aktivitet_id == a.id)
        ):
            if row.omraade_id in per_area:
                row.areal_ha = per_area[row.omraade_id]
            else:
                db.delete(row)
        a.geometri, a.flade_kilde = omraader.ewkt(surface), kilde
        db.flush()
    area = _area_ha(db, a.id)
    lines = []
    for line in db.scalars(select(AktivitetInput).where(AktivitetInput.aktivitet_id == a.id)):
        if line.input_id in rev.doser:
            line.dosis_pr_ha = _q(rev.doser[line.input_id])
        line.maengde = _q(Decimal(str(line.dosis_pr_ha)) * area)
        lines.append((db.get(Input, line.input_id), Decimal(str(line.dosis_pr_ha)), line.maengde))
    a.dato, a.dato_til, a.note = rev.dato, end, rev.note
    if rev.redskab_id is not None:
        a.redskab_id = rev.redskab_id or None
    _write_details(db, a, details, lines)
    db.flush()
    return before, _snapshot(db, a)


def carry_out(db: Session, activity_id: int, rev: Revision, bruger_id: int | None) -> Aktivitet:
    """Planned work is done: the same row becomes done work, with the real date and amounts."""
    a = _get(db, activity_id)
    if a.status != "planlagt":
        raise ActivityError("Opgaven er allerede udført.")
    if rev.dato > date.today():
        raise ActivityError("Udført arbejde kan ikke have en dato i fremtiden.")
    rev = replace(rev, dato_til=None)  # done on a day, not in a period
    edit_planned(db, activity_id, rev)  # dates, surface and doses first, while still planned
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
    if rev.dato > date.today():
        raise ActivityError("Udført arbejde kan ikke have en dato i fremtiden.")
    for dose in rev.doser.values():
        if dose is None or dose <= 0:
            raise ActivityError("En dosis skal være større end 0.")
    details = _merged_details(db, old, rev)
    new_surface = _new_surface(db, old, rev)
    old_links = {
        r.omraade_id: Decimal(str(r.areal_ha))
        for r in db.scalars(select(AktivitetOmraade).where(AktivitetOmraade.aktivitet_id == old.id))
    }
    surface, per_area, kilde = new_surface or (None, old_links, old.flade_kilde)
    area = sum(per_area.values())
    old_lines = list(
        db.scalars(select(AktivitetInput).where(AktivitetInput.aktivitet_id == old.id))
    )
    lines = [
        (
            db.get(Input, ln.input_id),
            _q(rev.doser.get(ln.input_id, Decimal(str(ln.dosis_pr_ha)))),
            None,
        )
        for ln in old_lines
    ]
    lines = [(i, d, _q(d * area)) for i, d, _ in lines]
    tool = old.redskab_id if rev.redskab_id is None else (rev.redskab_id or None)
    changed = (
        rev.dato != old.dato
        or tool != old.redskab_id
        or rev.note != old.note
        or new_surface is not None
        or any(
            d != _q(Decimal(str(ln.dosis_pr_ha)))
            for (_, d, _), ln in zip(lines, old_lines, strict=True)
        )
        or _plain(details) != _plain({k: detail_dict(db, old).get(k) for k in details})
    )
    if not changed:
        raise ActivityError("Intet er ændret.")
    new = Aktivitet(
        saeson=old.saeson,
        mark_id=old.mark_id,
        type=old.type,
        status="udfoert",
        dato=rev.dato,
        maskine=old.maskine,
        redskab_id=tool,
        note=rev.note,
        geometri=omraader.ewkt(surface) if surface is not None else old.geometri,
        flade_kilde=kilde,
        udfoert_af=old.udfoert_af,
        registreret_af=bruger_id,
        erstatter_id=old.id,
        rettelse_grund=text(grund, 500, "Begrundelsen"),
    )
    db.add(new)
    db.flush()
    for aid, ha in per_area.items():
        db.add(AktivitetOmraade(aktivitet_id=new.id, omraade_id=aid, areal_ha=ha))
    for item, dose, total in lines:
        db.add(
            AktivitetInput(aktivitet_id=new.id, input_id=item.id, dosis_pr_ha=dose, maengde=total)
        )
    _write_details(db, new, details, lines)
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
