"""Planning a season on the map: crops for cultivation areas, planned field work (tillage,
fertiliser, spraying, harvest) with dates, and splitting or joining areas and fields.

Areas with registered field work are never split, joined or moved: that would rewrite history.
Areas that only have a crop can be: the pieces keep the crop.
"""

from collections import defaultdict
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from decimal import Decimal

from shapely.geometry import Polygon
from shapely.ops import unary_union
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from markregister import aktiviteter, goedning, hoest, omraader, striber
from markregister.models import (
    Afgroedevalg,
    Aktivitet,
    AktivitetInput,
    AktivitetOmraade,
    AktivitetSpor,
    Dyrkningsomraade,
    Input,
    Mark,
    MarkVersion,
    Maskine,
)

PLAN_TYPES = {
    "jordbearbejdning": "Jordbearbejdning",
    "saaning": "Såning",
    "goedskning": "Gødning",
    "kalkning": "Kalkning",
    "sproejtning": "Sprøjtning",
    "ukrudtsharvning": "Ukrudtsharvning",
    "radrensning": "Radrensning",
    "valsning": "Tromling",
    "slaet": "Slæt",
    "hoest": "Høst",
    "vanding": "Vanding",
    "andet": "Andet",
}
NEEDS_INPUT = {
    "saaning": ("froe",),
    "goedskning": ("goedning", "husdyrgoedning"),
    "kalkning": ("kalk", "andet"),
    "sproejtning": ("middel",),
}
MAY_USE_INPUT = NEEDS_INPUT  # other kinds of work have no product


class PlanError(ValueError):
    pass


def _areas(db: Session, saeson: int, ids: list[int]) -> list[Dyrkningsomraade]:
    """The chosen areas, all in this season, or an error."""
    ids = list(dict.fromkeys(int(i) for i in ids))
    if not ids:
        raise PlanError("Vælg mindst ét område på kortet.")
    rows = db.scalars(
        select(Dyrkningsomraade)
        .join(MarkVersion, MarkVersion.id == Dyrkningsomraade.mark_version_id)
        .where(Dyrkningsomraade.id.in_(ids), MarkVersion.saeson == saeson)
    ).all()
    if len(rows) != len(ids):
        raise PlanError(f"Et af de valgte områder findes ikke i {saeson}. Opdatér siden.")
    return sorted(rows, key=lambda a: ids.index(a.id))


def _sown(db: Session, area_ids: list[int]) -> str | None:
    """The name of an area that has a done sowing: its layout is then fixed for the season."""
    return db.scalar(
        select(Dyrkningsomraade.navn)
        .join(AktivitetOmraade, AktivitetOmraade.omraade_id == Dyrkningsomraade.id)
        .join(Aktivitet, Aktivitet.id == AktivitetOmraade.aktivitet_id)
        .where(
            AktivitetOmraade.omraade_id.in_(area_ids),
            Aktivitet.type == "saaning",
            Aktivitet.status == "udfoert",
            Aktivitet.erstattet.is_(None),
            Aktivitet.annulleret.is_(None),
        )
        .limit(1)
    )


LOCKED = (
    "{} er sået, så opdelingen ligger fast for sæsonen. "
    'Arbejde på en del af området registreres med "Kun en del".'
)


def _retire(db: Session, old: list[Dyrkningsomraade], new: list[Dyrkningsomraade]) -> None:
    """Replace areas: planned work moves to the new areas (by its surface), done work keeps
    pointing to the old ones, which are retired (nedlagt) instead of deleted."""
    from datetime import datetime

    old_ids = [a.id for a in old]
    links = db.scalars(
        select(AktivitetOmraade).where(AktivitetOmraade.omraade_id.in_(old_ids))
    ).all()
    planned = {
        link.aktivitet_id
        for link in links
        if db.get(Aktivitet, link.aktivitet_id).status == "planlagt"
    }
    for link in links:
        if link.aktivitet_id in planned:
            db.delete(link)
    db.flush()
    shapes = {n.id: omraader.to_shape(n.geometri) for n in new}
    for aid in planned:
        surface = omraader.to_shape(db.get(Aktivitet, aid).geometri)
        for nid, shape in shapes.items():
            overlap = shape.intersection(surface).area
            if overlap >= aktiviteter.MIN_OVERLAP_M2:
                existing = db.get(AktivitetOmraade, (aid, nid))
                ha = Decimal(str(round(overlap / 10_000, 4)))
                if existing:
                    existing.areal_ha = Decimal(str(existing.areal_ha)) + ha
                else:
                    db.add(AktivitetOmraade(aktivitet_id=aid, omraade_id=nid, areal_ha=ha))
    db.flush()
    still_linked = set(
        db.scalars(
            select(AktivitetOmraade.omraade_id).where(AktivitetOmraade.omraade_id.in_(old_ids))
        )
    )
    for a in old:
        if a.id in still_linked:
            a.nedlagt_version_id, a.mark_version_id = a.mark_version_id, None
            a.nedlagt = datetime.now().astimezone()
        else:
            db.execute(delete(Dyrkningsomraade).where(Dyrkningsomraade.id == a.id))
    db.flush()


def _label(db: Session, area: Dyrkningsomraade) -> str:
    mark = db.scalar(select(Mark).join(MarkVersion).where(MarkVersion.id == area.mark_version_id))
    return area.navn if area.navn.startswith(mark.marknr) else f"{mark.marknr} {area.navn}"


# --- crops ---


def set_crop(db: Session, saeson: int, area_ids: list[int], crop: striber.CropInput) -> list[str]:
    names = []
    for area in _areas(db, saeson, area_ids):
        before = db.scalar(select(Afgroedevalg).where(Afgroedevalg.omraade_id == area.id))
        keep = before is not None and before.hovedafgroede_kode == crop.kode
        if keep and crop.raekkeafstand_cm is None:  # not a field when planning
            chosen = replace(crop, raekkeafstand_cm=before.raekkeafstand_cm)
        else:
            chosen = crop
        try:
            striber.set_crop(db, area, chosen)
        except striber.StripError as e:
            raise PlanError(str(e)) from e
        names.append(_label(db, area))
    return names


# --- planned field work ---


@dataclass
class PlannedWork:
    type: str
    dato: date
    redskab: str | None = None
    dybde_cm: int | None = None
    redskab_id: int | None = None  # the implement (maskine.id)
    input_id: int | None = None
    dosis_pr_ha: Decimal | None = None
    note: str | None = None
    detaljer: dict = field(default_factory=dict)  # per kind of work (aktiviteter.DETAIL_FIELDS)
    flade: object | None = None  # EPSG:25832: only this part of the chosen areas
    status: str = "planlagt"  # or "udfoert": registered as done straight away
    # The amount of the input given another way: "i_alt" (total) or "kg_n" (kg N per ha)
    maengde_type: str = "pr_ha"
    maengde: Decimal | None = None
    dato_til: date | None = None  # the last day of a planned period (S2)


def plan_work(
    db: Session, saeson: int, area_ids: list[int], work: PlannedWork, bruger_id: int | None
) -> list[Aktivitet]:
    """One pass per field, covering the chosen areas of that field (or a drawn part of them)."""
    if work.type not in PLAN_TYPES:
        raise PlanError("Vælg hvilket arbejde der skal planlægges.")
    allowed = MAY_USE_INPUT.get(work.type)
    item = None
    if work.input_id:
        item = db.get(Input, work.input_id)
        if item is None or item.arkiveret:
            raise PlanError("Vælg et input fra kataloget.")
        if allowed and item.type not in allowed:
            raise PlanError(f"{item.navn} kan ikke bruges til {PLAN_TYPES[work.type].lower()}.")
        if work.maengde is None and work.dosis_pr_ha is None:
            raise PlanError(f"Angiv mængden af {item.navn}.")
    elif work.type in NEEDS_INPUT:
        raise PlanError(f"Vælg hvad der skal bruges til {PLAN_TYPES[work.type].lower()}.")
    if work.status not in ("planlagt", "udfoert"):
        raise PlanError("Vælg planlagt eller udført.")
    if work.status == "udfoert" and work.dato > date.today():
        raise PlanError("Udført arbejde kan ikke have en dato i fremtiden.")
    by_mark: dict[int, list[Dyrkningsomraade]] = defaultdict(list)
    for area in _areas(db, saeson, area_ids):
        mark_id = db.scalar(
            select(MarkVersion.mark_id).where(MarkVersion.id == area.mark_version_id)
        )
        by_mark[mark_id].append(area)
    if work.flade is not None:  # only fields the drawn part touches
        by_mark = {
            m: areas
            for m, areas in by_mark.items()
            if unary_union([omraader.to_shape(a.geometri) for a in areas])
            .intersection(work.flade)
            .area
            >= aktiviteter.MIN_OVERLAP_M2
        }
        if not by_mark:
            raise PlanError("Det tegnede stykke ligger ikke i de valgte områder.")
    inputs = []
    if item is not None:
        whole = [omraader.to_shape(a.geometri) for areas in by_mark.values() for a in areas]
        worked = unary_union(whole)
        if work.flade is not None:
            worked = worked.intersection(work.flade)
        area_ha = Decimal(str(round(worked.area / 10_000, 4)))
        kind, value = (
            (work.maengde_type, work.maengde)
            if work.maengde is not None
            else ("pr_ha", work.dosis_pr_ha)
        )
        try:
            dose = goedning.dose_per_ha(item, kind, value, area_ha)
        except goedning.FertiliserError as e:
            raise PlanError(str(e)) from e
        inputs = [aktiviteter.InputLine(item.id, dosis_pr_ha=dose)]
    created = []
    for mark_id, areas in by_mark.items():
        ids = [a.id for a in areas]
        try:
            saved = aktiviteter.save(
                db,
                aktiviteter.ActivityForm(
                    type=work.type,
                    mark_id=mark_id,
                    saeson=saeson,
                    dato=work.dato,
                    dato_til=work.dato_til,
                    omraader=ids,
                    redskab=work.redskab,
                    dybde_cm=work.dybde_cm,
                    redskab_id=work.redskab_id,
                    note=work.note,
                    inputs=inputs,
                    detaljer=work.detaljer,
                    flade=work.flade,
                    status=work.status,
                ),
                bruger_id,
            )
        except aktiviteter.ActivityError as e:
            raise PlanError(str(e)) from e
        created.append(saved.aktivitet)
    return created


@dataclass
class PlanRow:
    id: int
    mark_id: int
    dato: date
    type: str
    label: str
    omraader: str
    areal_ha: float
    detaljer: str
    redskab: str | None = None
    dybde_cm: int | None = None
    redskab_id: int | None = None
    note: str | None = None
    felter: dict | None = None  # the details of the kind of work, by field name
    del_af_omraade: bool = False
    doser: list[dict] | None = None  # [{"input_id", "navn", "enhed", "dosis"}]
    rettet: bool = False
    versioner: int = 1
    annulleret: str | None = None  # the reason, when cancelled
    dato_til: date | None = None  # the last day of a planned period (S2)
    nummer: int | None = None  # D4: the n-th done pass of this kind on these areas in the season


def _row(db: Session, a: Aktivitet) -> PlanRow:
    mark = db.get(Mark, a.mark_id)
    areas = db.execute(
        select(Dyrkningsomraade.navn, AktivitetOmraade.areal_ha)
        .join(AktivitetOmraade, AktivitetOmraade.omraade_id == Dyrkningsomraade.id)
        .where(AktivitetOmraade.aktivitet_id == a.id)
        .order_by(Dyrkningsomraade.navn)
    ).all()
    details, doses = [], []
    d = aktiviteter.detail_dict(db, a)
    if d.get("redskab"):
        details.append(
            d["redskab"] + (f", {d['dybde_cm']} cm" if d.get("dybde_cm") is not None else "")
        )
    if a.redskab_id and not d.get("redskab"):
        machine = db.get(Maskine, a.redskab_id)
        details.append(machine.navn)
    if d.get("sort"):
        details.append(f"sort {d['sort']}")
    if d.get("formaal"):
        details.append(d["formaal"])
    if a.type == "hoest":
        area_ha = sum((Decimal(str(h)) for _, h in areas), Decimal(0))
        group = hoest.crop_group(db, a.id)
        details += hoest.summary(d, area_ha, hoest.standard_water(db, group))
    for input_id, name, dose, unit in db.execute(
        select(Input.id, Input.navn, AktivitetInput.dosis_pr_ha, Input.enhed)
        .join(AktivitetInput, AktivitetInput.input_id == Input.id)
        .where(AktivitetInput.aktivitet_id == a.id)
    ):
        details.append(f"{name} {float(dose):g} {unit}/ha")
        doses.append({"input_id": input_id, "navn": name, "enhed": unit, "dosis": float(dose)})
    if a.flade_kilde == "spor":
        link = db.get(AktivitetSpor, a.id)
        details.append(
            "GPS-spor"
            + (
                f", {float(link.km):.2f} km, {float(link.arbejdsbredde_m):g} m bredde"
                if link
                else ""
            )
        )
    elif a.flade_kilde != "omraader":
        details.append("kun en del")
    if a.note:
        details.append(a.note)
    return PlanRow(
        id=a.id,
        mark_id=a.mark_id,
        dato=a.dato,
        dato_til=a.dato_til,
        type=a.type,
        label=aktiviteter.TILLAGE_LABELS.get(d.get("art")) or PLAN_TYPES.get(a.type, a.type),
        omraader=f"Mark {mark.marknr}: " + ", ".join(n for n, _ in areas),
        areal_ha=float(sum(Decimal(str(h)) for _, h in areas)),
        detaljer=" · ".join(details),
        redskab=d.get("redskab"),
        dybde_cm=d.get("dybde_cm"),
        redskab_id=a.redskab_id,
        felter=d,
        del_af_omraade=a.flade_kilde != "omraader",
        note=a.note,
        doser=doses,
        rettet=a.erstatter_id is not None,
        versioner=len(aktiviteter.versions(db, a.id)),
        annulleret=a.annulleret_grund if a.annulleret else None,
    )


def planned(db: Session, saeson: int) -> list[PlanRow]:
    """The season's planned field work, by date."""
    acts = db.scalars(
        select(Aktivitet)
        .where(
            Aktivitet.saeson == saeson,
            Aktivitet.status == "planlagt",
            Aktivitet.slettet.is_(None),
        )
        .order_by(Aktivitet.dato, Aktivitet.id)
    ).all()
    return [_row(db, a) for a in acts]


def done(db: Session, saeson: int) -> list[PlanRow]:
    """The season's done field work (newest versions; cancelled ones too, marked), newest first."""
    acts = db.scalars(
        select(Aktivitet)
        .where(
            Aktivitet.saeson == saeson,
            Aktivitet.status == "udfoert",
            Aktivitet.erstattet.is_(None),
        )
        .order_by(Aktivitet.dato.desc(), Aktivitet.id.desc())
    ).all()
    rows = [_row(db, a) for a in acts]
    numbers = pass_numbers(db, acts)
    for r in rows:
        r.nummer = numbers.get(r.id)
    return rows


def pass_numbers(db: Session, acts: list[Aktivitet]) -> dict[int, int]:
    """D4: each done pass's number: the n-th done, not cancelled pass of its kind on its areas.

    A pass over several areas gets the highest count among them (the third harrowing of 3a is
    "3. kørsel" even when 3b has only had two). Cancelled passes get no number.
    """
    live = [a for a in acts if not a.annulleret]
    if not live:
        return {}
    area_rows = db.execute(
        select(AktivitetOmraade.aktivitet_id, AktivitetOmraade.omraade_id).where(
            AktivitetOmraade.aktivitet_id.in_([a.id for a in live])
        )
    ).all()
    areas = defaultdict(list)
    for aid, oid in area_rows:
        areas[aid].append(oid)
    seen: dict[tuple[str, int], int] = defaultdict(int)
    out = {}
    for a in sorted(live, key=lambda a: (a.dato, a.id)):
        counts = []
        for oid in areas[a.id]:
            seen[(a.type, oid)] += 1
            counts.append(seen[(a.type, oid)])
        out[a.id] = max(counts, default=1)
    return out


def delete_planned(db: Session, activity_id: int) -> Aktivitet:
    a = db.get(Aktivitet, activity_id)
    if a is None or a.slettet is not None:
        raise PlanError("Den planlagte opgave findes ikke.")
    if a.status != "planlagt":
        raise PlanError("Kun planlagte opgaver kan slettes her.")
    a.slettet = datetime.now().astimezone()
    db.flush()
    return a


# --- splitting and joining ---


def _crop_of(db: Session, area_id: int) -> striber.CropInput | None:
    c = db.scalar(select(Afgroedevalg).where(Afgroedevalg.omraade_id == area_id))
    if c is None:
        return None
    return striber.CropInput(c.hovedafgroede_kode, c.sort, c.efterafgroede, c.raekkeafstand_cm)


def preview_split(db: Session, saeson: int, area_id: int, lines: list) -> list[tuple[str, object]]:
    (area,) = _areas(db, saeson, [area_id])
    try:
        pieces = omraader.split_geometries([omraader.to_shape(area.geometri)], lines)
    except omraader.PartitionError as e:
        raise PlanError(str(e)) from e
    return omraader.name_pieces(area.navn, pieces, lines[0])


def split_area(db: Session, saeson: int, area_id: int, lines: list) -> list[Dyrkningsomraade]:
    """Split one cultivation area with drawn lines (until it is sown). The pieces keep its crop."""
    named = preview_split(db, saeson, area_id, lines)
    area = db.get(Dyrkningsomraade, area_id)
    if _sown(db, [area.id]):
        raise PlanError(LOCKED.format(area.navn))
    version_id, order, crop = area.mark_version_id, area.sortering, _crop_of(db, area.id)
    taken = {
        n
        for n in db.scalars(
            select(Dyrkningsomraade.navn).where(Dyrkningsomraade.mark_version_id == version_id)
        )
    }
    created = []
    for i, (name, geom) in enumerate(named):
        while name in taken:
            name += "'"
        taken.add(name)
        piece = Dyrkningsomraade(
            mark_version_id=version_id,
            navn=name[:50],
            geometri=omraader.ewkt(geom),
            sortering=order * 100 + i,
            forgaenger_id=area.id,
        )
        db.add(piece)
        created.append(piece)
    db.flush()
    _retire(db, [area], created)
    if crop:
        for piece in created:
            striber.set_crop(db, piece, crop)
    return created


def merge_areas(db: Session, saeson: int, area_ids: list[int]) -> Dyrkningsomraade:
    """Join neighbouring areas of one field into one area (until sown), with the crop of the
    largest."""
    areas = _areas(db, saeson, area_ids)
    if len(areas) < 2:
        raise PlanError("Vælg mindst to områder.")
    if len({a.mark_version_id for a in areas}) > 1:
        raise PlanError('Områderne ligger i forskellige marker. Brug "Saml til én mark".')
    sown = _sown(db, [a.id for a in areas])
    if sown:
        raise PlanError(LOCKED.format(sown))
    merged = unary_union([omraader.to_shape(a.geometri) for a in areas])
    if not isinstance(merged, Polygon) and len(omraader.as_multipolygon(merged).geoms) > 1:
        raise PlanError("Områderne grænser ikke op til hinanden.")
    largest = max(areas, key=lambda a: float(a.areal_ha))
    crop = _crop_of(db, largest.id)
    version_id, name, order = largest.mark_version_id, largest.navn, largest.sortering
    largest.navn = f"{name}~"  # free the name for the joined area
    db.flush()
    joined = Dyrkningsomraade(
        mark_version_id=version_id,
        navn=name,
        geometri=omraader.ewkt(merged),
        sortering=order,
        forgaenger_id=largest.id,
    )
    db.add(joined)
    db.flush()
    _retire(db, areas, [joined])
    for a in areas:  # a retired area keeps its own name in history
        if a.navn == f"{name}~":
            a.navn = name
    db.flush()
    if crop:
        striber.set_crop(db, joined, crop)
    db.refresh(joined)
    return joined


def merge_fields(db: Session, saeson: int, area_ids: list[int]) -> Mark:
    """Join the fields of the chosen areas into one field this season. Every area is kept,
    with its crop and history; the field with the largest chosen area keeps its number."""
    areas = _areas(db, saeson, area_ids)
    versions = {a.mark_version_id: db.get(MarkVersion, a.mark_version_id) for a in areas}
    if len(versions) < 2:
        raise PlanError("Vælg områder i mindst to forskellige marker.")
    keep = versions[max(areas, key=lambda a: float(a.areal_ha)).mark_version_id]
    from markregister import markform  # PO 2026-12-13: the joined field must be one piece

    try:
        joined = markform.one_piece(
            markform.close_gaps(
                unary_union([omraader.to_shape(v.geometri) for v in versions.values()])
            )
        )
    except markform.ShapeError as e:
        raise PlanError("Markerne rører ikke hinanden og kan ikke samles. " + str(e)) from e
    target_mark = db.get(Mark, keep.mark_id)
    taken = set(
        db.scalars(select(Dyrkningsomraade.navn).where(Dyrkningsomraade.mark_version_id == keep.id))
    )
    shapes = [omraader.to_shape(keep.geometri)]
    order = db.scalar(
        select(func.coalesce(func.max(Dyrkningsomraade.sortering), 0)).where(
            Dyrkningsomraade.mark_version_id == keep.id
        )
    )
    for version in versions.values():
        if version.id == keep.id:
            continue
        old_mark_id = version.mark_id
        for a in omraader.parts_of(db, version):
            name = a.navn
            while name in taken:
                name += "'"
            taken.add(name)
            order += 1
            a.navn, a.mark_version_id, a.sortering = name[:50], keep.id, order
        db.flush()
        # field work this season follows its areas to the joined field
        db.execute(
            update(Aktivitet)
            .where(Aktivitet.mark_id == old_mark_id, Aktivitet.saeson == saeson)
            .values(mark_id=target_mark.id)
        )
        shapes.append(omraader.to_shape(version.geometri))
        db.execute(delete(MarkVersion).where(MarkVersion.id == version.id))
        db.flush()
        if not db.scalar(select(MarkVersion.id).where(MarkVersion.mark_id == old_mark_id)):
            db.execute(delete(Mark).where(Mark.id == old_mark_id))
    keep.geometri = omraader.ewkt(joined)
    db.flush()
    db.expire_all()
    return db.get(Mark, target_mark.id)
