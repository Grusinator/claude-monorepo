"""Planning a season on the map: crops for cultivation areas, planned field work (tillage,
fertiliser, spraying, harvest) with dates, and splitting or joining areas and fields.

Areas with registered field work are never split, joined or moved: that would rewrite history.
Areas that only have a crop can be: the pieces keep the crop.
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from shapely.geometry import Polygon
from shapely.ops import unary_union
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from markregister import aktiviteter, omraader, striber
from markregister.models import (
    Afgroedevalg,
    Aktivitet,
    AktivitetInput,
    AktivitetOmraade,
    Dyrkningsomraade,
    Input,
    Mark,
    MarkVersion,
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
    "hoest": "Høst",
    "andet": "Andet",
}
NEEDS_INPUT = {"goedskning": ("goedning",), "kalkning": ("kalk",), "sproejtning": ("middel",)}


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


def _has_work(db: Session, area_ids: list[int]) -> bool:
    return bool(
        db.scalar(
            select(AktivitetOmraade.aktivitet_id)
            .join(Aktivitet, Aktivitet.id == AktivitetOmraade.aktivitet_id)
            .where(AktivitetOmraade.omraade_id.in_(area_ids), Aktivitet.slettet.is_(None))
            .limit(1)
        )
    )


def _label(db: Session, area: Dyrkningsomraade) -> str:
    mark = db.scalar(select(Mark).join(MarkVersion).where(MarkVersion.id == area.mark_version_id))
    return area.navn if area.navn.startswith(mark.marknr) else f"{mark.marknr} {area.navn}"


# --- crops ---


def set_crop(db: Session, saeson: int, area_ids: list[int], crop: striber.CropInput) -> list[str]:
    names = []
    for area in _areas(db, saeson, area_ids):
        try:
            striber.set_crop(db, area, crop)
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
    input_id: int | None = None
    dosis_pr_ha: Decimal | None = None
    note: str | None = None


def plan_work(
    db: Session, saeson: int, area_ids: list[int], work: PlannedWork, bruger_id: int | None
) -> list[Aktivitet]:
    """One planned activity per field, covering the chosen areas of that field."""
    if work.type not in PLAN_TYPES:
        raise PlanError("Vælg hvilket arbejde der skal planlægges.")
    allowed = NEEDS_INPUT.get(work.type)
    inputs = []
    if work.input_id:
        item = db.get(Input, work.input_id)
        if item is None or item.arkiveret:
            raise PlanError("Vælg et input fra kataloget.")
        if allowed and item.type not in allowed:
            raise PlanError(f"{item.navn} kan ikke bruges til {PLAN_TYPES[work.type].lower()}.")
        if work.dosis_pr_ha is None or work.dosis_pr_ha <= 0:
            raise PlanError(f"Angiv dosis pr. ha for {item.navn}.")
        inputs = [aktiviteter.InputLine(item.id, dosis_pr_ha=work.dosis_pr_ha)]
    elif allowed:
        raise PlanError(f"Vælg hvad der skal bruges til {PLAN_TYPES[work.type].lower()}.")
    by_mark: dict[int, list[int]] = defaultdict(list)
    for area in _areas(db, saeson, area_ids):
        mark_id = db.scalar(
            select(MarkVersion.mark_id).where(MarkVersion.id == area.mark_version_id)
        )
        by_mark[mark_id].append(area.id)
    created = []
    for mark_id, ids in by_mark.items():
        try:
            saved = aktiviteter.save(
                db,
                aktiviteter.ActivityForm(
                    type=work.type,
                    mark_id=mark_id,
                    saeson=saeson,
                    dato=work.dato,
                    omraader=ids,
                    redskab=work.redskab,
                    dybde_cm=work.dybde_cm,
                    note=work.note,
                    inputs=inputs,
                    status="planlagt",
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
    dato: date
    type: str
    label: str
    omraader: str
    areal_ha: float
    detaljer: str
    redskab: str | None = None
    dybde_cm: int | None = None
    note: str | None = None
    doser: list[dict] | None = None  # [{"input_id", "navn", "enhed", "dosis"}]
    rettet: bool = False
    versioner: int = 1
    annulleret: str | None = None  # the reason, when cancelled


def _row(db: Session, a: Aktivitet) -> PlanRow:
    mark = db.get(Mark, a.mark_id)
    areas = db.execute(
        select(Dyrkningsomraade.navn, AktivitetOmraade.areal_ha)
        .join(AktivitetOmraade, AktivitetOmraade.omraade_id == Dyrkningsomraade.id)
        .where(AktivitetOmraade.aktivitet_id == a.id)
        .order_by(Dyrkningsomraade.navn)
    ).all()
    details, doses = [], []
    if a.redskab:
        details.append(a.redskab + (f", {a.dybde_cm} cm" if a.dybde_cm is not None else ""))
    for input_id, name, dose, unit in db.execute(
        select(Input.id, Input.navn, AktivitetInput.dosis_pr_ha, Input.enhed)
        .join(AktivitetInput, AktivitetInput.input_id == Input.id)
        .where(AktivitetInput.aktivitet_id == a.id)
    ):
        details.append(f"{name} {float(dose):g} {unit}/ha")
        doses.append({"input_id": input_id, "navn": name, "enhed": unit, "dosis": float(dose)})
    if a.note:
        details.append(a.note)
    return PlanRow(
        id=a.id,
        dato=a.dato,
        type=a.type,
        label=PLAN_TYPES.get(a.type, a.type),
        omraader=f"Mark {mark.marknr}: " + ", ".join(n for n, _ in areas),
        areal_ha=float(sum(Decimal(str(h)) for _, h in areas)),
        detaljer=" · ".join(details),
        redskab=a.redskab,
        dybde_cm=a.dybde_cm,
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
    return [_row(db, a) for a in acts]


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
    """Split one cultivation area with drawn lines. The pieces keep its crop."""
    named = preview_split(db, saeson, area_id, lines)
    area = db.get(Dyrkningsomraade, area_id)
    if _has_work(db, [area.id]):
        raise PlanError(f"{area.navn} har markarbejde (planlagt eller udført) og kan ikke deles.")
    version_id, order, crop = area.mark_version_id, area.sortering, _crop_of(db, area.id)
    taken = {
        n
        for n in db.scalars(
            select(Dyrkningsomraade.navn).where(Dyrkningsomraade.mark_version_id == version_id)
        )
    } - {area.navn}
    db.execute(delete(Dyrkningsomraade).where(Dyrkningsomraade.id == area.id))
    db.flush()
    created = []
    for i, (name, geom) in enumerate(named):
        while name in taken:
            name += "'"
        piece = Dyrkningsomraade(
            mark_version_id=version_id,
            navn=name[:50],
            geometri=omraader.ewkt(geom),
            sortering=order * 100 + i,
        )
        db.add(piece)
        created.append(piece)
    db.flush()
    if crop:
        for piece in created:
            striber.set_crop(db, piece, crop)
    return created


def merge_areas(db: Session, saeson: int, area_ids: list[int]) -> Dyrkningsomraade:
    """Join neighbouring areas of one field into one area, with the crop of the largest."""
    areas = _areas(db, saeson, area_ids)
    if len(areas) < 2:
        raise PlanError("Vælg mindst to områder.")
    if len({a.mark_version_id for a in areas}) > 1:
        raise PlanError('Områderne ligger i forskellige marker. Brug "Saml til én mark".')
    if _has_work(db, [a.id for a in areas]):
        raise PlanError(
            "Et af områderne har markarbejde (planlagt eller udført) og kan ikke samles."
        )
    merged = unary_union([omraader.to_shape(a.geometri) for a in areas])
    if not isinstance(merged, Polygon) and len(omraader.as_multipolygon(merged).geoms) > 1:
        raise PlanError("Områderne grænser ikke op til hinanden.")
    keep = max(areas, key=lambda a: float(a.areal_ha))
    db.execute(
        delete(Dyrkningsomraade).where(
            Dyrkningsomraade.id.in_([a.id for a in areas if a.id != keep.id])
        )
    )
    keep.geometri = omraader.ewkt(merged)
    db.flush()
    db.refresh(keep)
    return keep


def merge_fields(db: Session, saeson: int, area_ids: list[int]) -> Mark:
    """Join the fields of the chosen areas into one field this season. Every area is kept,
    with its crop and history; the field with the largest chosen area keeps its number."""
    areas = _areas(db, saeson, area_ids)
    versions = {a.mark_version_id: db.get(MarkVersion, a.mark_version_id) for a in areas}
    if len(versions) < 2:
        raise PlanError("Vælg områder i mindst to forskellige marker.")
    keep = versions[max(areas, key=lambda a: float(a.areal_ha)).mark_version_id]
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
    keep.geometri = omraader.ewkt(unary_union(shapes))
    db.flush()
    db.expire_all()
    return db.get(Mark, target_mark.id)
