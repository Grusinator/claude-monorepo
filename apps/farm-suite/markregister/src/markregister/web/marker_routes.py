"""Pages for fields: list per year (T1.6) and import from file (T1.2)."""

import json
from typing import Annotated

from fastapi import APIRouter, Body, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from markregister import auth, delarealer, display, marker
from markregister.adapters import geofil
from markregister.config import get_settings
from markregister.db import get_session
from markregister.models import Mark, MarkVersion

router = APIRouter()
DbDep = Annotated[Session, Depends(get_session)]


@router.get("/marker", response_class=HTMLResponse)
def field_list(
    request: Request,
    db: DbDep,
    aar: int | None = None,
    kopieret: int | None = None,
    fandtes: int | None = None,
):
    years = marker.years_with_fields(db)
    default = marker.default_year()
    year = aar or (default if default in years or not years else years[0])
    rows = marker.fields_for_year(db, year)
    total = sum(r.areal_ha for r in rows)
    # Offer to copy into the year after this one (or into this year from the year before).
    previous = max((y for y in years if y < year), default=None)
    return auth.page(
        request,
        "marker_liste.html",
        {
            "aar": year,
            "years": sorted(set(years) | {year, year + 1}, reverse=True),
            "rows": rows,
            "total": total,
            "next_year": year + 1,
            "next_exists": (year + 1) in years,
            "previous": previous,
            "kopieret": kopieret,
            "fandtes": fandtes,
        },
    )


@router.get("/api/marker")
def fields_geojson(db: DbDep, aar: int) -> JSONResponse:
    """The year's fields as GeoJSON (WGS 84), for maps and other modules."""
    rows = db.execute(
        select(
            Mark.id,
            Mark.marknr,
            Mark.navn,
            MarkVersion.areal_ha,
            func.ST_AsGeoJSON(func.ST_Transform(MarkVersion.geometri, 4326), 7),
        )
        .join(MarkVersion)
        .where(MarkVersion.aar == aar, Mark.aktiv.is_(True))
    ).all()
    features = [
        {
            "type": "Feature",
            "id": r[0],
            "geometry": json.loads(r[4]),
            "properties": {"marknr": r[1], "navn": r[2], "areal_ha": float(r[3]), "aar": aar},
        }
        for r in rows
    ]
    return JSONResponse(
        {"type": "FeatureCollection", "features": features}, media_type="application/geo+json"
    )


# --- import ---


def _upload_page(request: Request, error: str | None = None, status: int = 200):
    return auth.page(
        request, "marker_import.html", {"error": error, "aar": marker.default_year()}, status
    )


@router.get("/marker/import", response_class=HTMLResponse)
def import_form(request: Request):
    return _upload_page(request)


@router.post("/marker/import")
async def import_upload(
    request: Request, db: DbDep, fil: Annotated[UploadFile, File()], aar: Annotated[int, Form()]
):
    data = await fil.read(geofil.MAX_UPLOAD_BYTES + 1)
    try:
        parsed = geofil.read(fil.filename or "upload", data)
    except geofil.GeoFileError as e:
        return _upload_page(request, str(e), 400)
    imp = marker.start_import(db, request.state.user.id, parsed)
    auth.audit(
        db,
        request,
        "mark_import_upload",
        request.state.user.id,
        {"fil": imp.filnavn, "antal": len(imp.features)},
    )
    db.commit()
    return RedirectResponse(f"/marker/import/{imp.id}?aar={aar}", status_code=303)


def _choices(imp, marknr_felt, navn_felt):
    if marknr_felt is None:
        marknr_felt = marker.guess_field(imp.felter, marker.MARKNR_CANDIDATES)
    if navn_felt is None:
        navn_felt = marker.guess_field(imp.felter, marker.NAVN_CANDIDATES)
    return marknr_felt or None, navn_felt or None


@router.get("/marker/import/{import_id}", response_class=HTMLResponse)
def import_preview(
    request: Request,
    db: DbDep,
    import_id: int,
    aar: Annotated[int | None, Query()] = None,
    marknr_felt: Annotated[str | None, Query()] = None,
    navn_felt: Annotated[str | None, Query()] = None,
):
    imp = marker.get_import(db, import_id, request.state.user.id)
    if imp is None:
        return _upload_page(request, "Importen findes ikke længere. Upload filen igen.", 404)
    year = aar or marker.default_year()
    marknr_felt, navn_felt = _choices(imp, marknr_felt, navn_felt)
    rows = marker.preview(db, imp, year, marknr_felt, navn_felt)
    return auth.page(
        request,
        "marker_import_preview.html",
        {
            "imp": imp,
            "aar": year,
            "marknr_felt": marknr_felt,
            "navn_felt": navn_felt,
            "rows": rows,
            "ok": [r for r in rows if r.importable],
            "conflicts": [r for r in rows if r.importable and r.exists],
            "total": sum(r.areal_ha or 0 for r in rows if r.importable),
        },
    )


@router.post("/marker/import/{import_id}", response_class=HTMLResponse)
def import_confirm(
    request: Request,
    db: DbDep,
    import_id: int,
    aar: Annotated[int, Form()],
    marknr_felt: Annotated[str, Form()] = "",
    navn_felt: Annotated[str, Form()] = "",
    ved_konflikt: Annotated[str, Form()] = marker.SKIP,
):
    imp = marker.get_import(db, import_id, request.state.user.id)
    if imp is None:
        return _upload_page(request, "Importen findes ikke længere. Upload filen igen.", 404)
    if ved_konflikt not in (marker.OVERWRITE, marker.SKIP):
        ved_konflikt = marker.SKIP
    filename = imp.filnavn
    summary = marker.confirm(db, imp, aar, marknr_felt or None, navn_felt or None, ved_konflikt)
    auth.audit(
        db,
        request,
        "mark_import",
        request.state.user.id,
        {
            "fil": filename,
            "aar": aar,
            "oprettet": summary.created,
            "opdateret": summary.updated,
            "sprunget_over": len(summary.skipped),
        },
    )
    db.commit()
    return auth.page(
        request,
        "marker_import_resultat.html",
        {"summary": summary, "aar": aar, "filnavn": filename},
    )


# --- map (T1.4) ---


@router.get("/kort", response_class=HTMLResponse)
def map_page(request: Request, db: DbDep, aar: int | None = None):
    years = marker.years_with_fields(db)
    year = aar or marker.default_year()
    settings = get_settings()
    return auth.page(
        request,
        "kort.html",
        {
            "aar": year,
            "years": sorted(set(years) | {year}, reverse=True),
            "layers": json.dumps(settings.map_layers()),
            "har_ortofoto": bool(settings.dataforsyningen_token),
            "colours": json.dumps({g: c for g, (_, c) in display.CROP_GROUPS.items()}),
            "groups": {
                g: v
                for g, v in display.CROP_GROUPS.items()
                if g
                in (
                    "korn",
                    "baelgsaed",
                    "olie",
                    "graes",
                    "groentsager",
                    "kartofler",
                    "roer",
                    "brak",
                    "andet",
                )
            },
        },
    )


def _geometry(payload: dict) -> object:
    try:
        return marker.from_wgs84(payload.get("geometry") or {})
    except marker.FieldError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e


@router.post("/api/marker", status_code=201)
def create_field(request: Request, db: DbDep, payload: Annotated[dict, Body()]):
    """Create a field drawn on the map. 409 with the overlaps if it overlaps others by > 1 %."""
    try:
        aar = int(payload.get("aar"))
    except (TypeError, ValueError) as e:
        raise HTTPException(status_code=422, detail="Angiv år.") from e
    geom = _geometry(payload)
    try:
        version = marker.create_field(
            db,
            aar,
            str(payload.get("marknr") or ""),
            payload.get("navn"),
            geom,
            confirm_overlap=bool(payload.get("bekraeft_overlap")),
        )
    except marker.OverlapWarning as w:
        return JSONResponse(
            status_code=409,
            content={
                "detail": "Marken overlapper andre marker.",
                "overlap": [o.__dict__ for o in w.overlaps],
            },
        )
    except marker.FieldError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    db.refresh(version)
    auth.audit(
        db,
        request,
        "mark_oprettet",
        request.state.user.id,
        {"mark_id": version.mark_id, "aar": aar, "areal_ha": float(version.areal_ha)},
    )
    db.commit()
    return {"mark_id": version.mark_id, "aar": aar, "areal_ha": float(version.areal_ha)}


@router.put("/api/marker/{mark_id}/geometri")
def change_boundary(mark_id: int, request: Request, db: DbDep, payload: Annotated[dict, Body()]):
    try:
        aar = int(payload.get("aar"))
    except (TypeError, ValueError) as e:
        raise HTTPException(status_code=422, detail="Angiv år.") from e
    geom = _geometry(payload)
    try:
        old_ha, warnings = marker.change_boundary(db, mark_id, aar, geom)
    except marker.FieldError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    version = db.scalar(
        select(MarkVersion).where(MarkVersion.mark_id == mark_id, MarkVersion.aar == aar)
    )
    db.refresh(version)
    new_ha = float(version.areal_ha)
    auth.audit(
        db,
        request,
        "mark_graense_aendret",
        request.state.user.id,
        {"mark_id": mark_id, "aar": aar, "areal_ha": new_ha, "advarsler": warnings},
        foer={"mark_id": mark_id, "aar": aar, "areal_ha": old_ha},
    )
    db.commit()
    return {
        "mark_id": mark_id,
        "aar": aar,
        "areal_ha": new_ha,
        "areal_ha_foer": old_ha,
        "advarsler": warnings,
    }


# --- strips (T1.9) ---


@router.get("/api/delarealer")
def parts(db: DbDep, aar: int) -> JSONResponse:
    return JSONResponse(marker.parts_geojson(db, aar), media_type="application/geo+json")


def _year(payload: dict) -> int:
    try:
        return int(payload.get("aar"))
    except (TypeError, ValueError) as e:
        raise HTTPException(status_code=422, detail="Angiv år.") from e


def _parts_response(named) -> list[dict]:
    return [
        {"navn": n, "areal_ha": round(g.area / 10_000, 2), "geometry": marker.to_wgs84_geojson(g)}
        for n, g in named
    ]


@router.post("/api/marker/{mark_id}/del")
def split_field(mark_id: int, request: Request, db: DbDep, payload: Annotated[dict, Body()]):
    """Preview (default) or save (`gem: true`) a split along drawn lines."""
    aar = _year(payload)
    try:
        mark, version = marker.version_of(db, mark_id, aar)
        lines = [marker.line_from_wgs84(g) for g in payload.get("linjer") or []]
        named = delarealer.preview_split(db, version, mark.marknr, lines)
        if payload.get("gem"):
            delarealer.replace_parts(db, version, named)
            auth.audit(
                db,
                request,
                "mark_delt",
                request.state.user.id,
                {"mark_id": mark_id, "aar": aar, "striber": [n for n, _ in named]},
            )
            db.commit()
    except marker.FieldError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    except delarealer.PartitionError as e:
        db.rollback()
        raise HTTPException(status_code=409, detail=str(e)) from e
    return {"gemt": bool(payload.get("gem")), "delarealer": _parts_response(named)}


@router.post("/api/marker/{mark_id}/flet")
def merge_parts(mark_id: int, request: Request, db: DbDep, payload: Annotated[dict, Body()]):
    aar = _year(payload)
    try:
        mark, version = marker.version_of(db, mark_id, aar)
        ids = [int(i) for i in payload.get("delarealer") or []]
        created = delarealer.merge_parts(db, version, mark.marknr, ids)
        result = [(p.navn, delarealer.to_shape(p.geometri)) for p in created]
        auth.audit(
            db,
            request,
            "striber_flettet",
            request.state.user.id,
            {"mark_id": mark_id, "aar": aar, "striber": [n for n, _ in result]},
        )
        db.commit()
    except delarealer.PartitionError as e:  # before ValueError: it is one
        db.rollback()
        raise HTTPException(status_code=409, detail=str(e)) from e
    except (marker.FieldError, ValueError) as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    return {"gemt": True, "delarealer": _parts_response(result)}


# --- field page: strips, names and crops (T1.10, T2.1) ---


def _field_page(
    request: Request,
    db: Session,
    mark_id: int,
    aar: int,
    error: tuple[int, str] | None = None,
    saved: int | None = None,
    status: int = 200,
):
    from markregister import display, striber
    from markregister.models import Afgroede, Afgroedevalg, Delareal

    try:
        mark, version = marker.version_of(db, mark_id, aar)
    except marker.FieldError:
        return auth.page(
            request, "marker_liste.html", {"aar": aar, "years": [aar], "rows": [], "total": 0}, 404
        )
    parts = db.execute(
        select(Delareal, Afgroedevalg, Afgroede)
        .outerjoin(Afgroedevalg, Afgroedevalg.delareal_id == Delareal.id)
        .outerjoin(Afgroede, Afgroede.kode == Afgroedevalg.hovedafgroede_kode)
        .where(Delareal.mark_version_id == version.id)
        .order_by(Delareal.sortering)
    ).all()
    used, groups = striber.crops_for_picker(db)
    return auth.page(
        request,
        "marker_side.html",
        {
            "mark": mark,
            "mv": version,
            "aar": aar,
            "parts": parts,
            "used": used,
            "groups": groups,
            "group_label": display.group_label,
            "group_colour": display.group_colour,
            "suggestions": striber.CATCH_CROP_SUGGESTIONS,
            "error": error,
            "saved": saved,
        },
        status,
    )


@router.get("/marker/{mark_id}", response_class=HTMLResponse)
def field_page(
    mark_id: int, request: Request, db: DbDep, aar: int | None = None, gemt: int | None = None
):
    return _field_page(request, db, mark_id, aar or marker.default_year(), saved=gemt)


def _part(db, mark_id, part_id):
    from markregister import striber

    try:
        return striber.part_of_field(db, mark_id, part_id)
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@router.post("/marker/{mark_id}/delareal/{part_id}/navn", response_class=HTMLResponse)
def rename_strip(
    mark_id: int, part_id: int, request: Request, db: DbDep, navn: Annotated[str, Form()] = ""
):
    from markregister import striber

    part, version, _ = _part(db, mark_id, part_id)
    try:
        old, new = striber.rename(db, part, navn)
    except striber.StripError as e:
        db.rollback()
        return _field_page(request, db, mark_id, version.aar, error=(part_id, str(e)), status=409)
    auth.audit(
        db,
        request,
        "stribe_omdoebt",
        request.state.user.id,
        {"delareal_id": part_id, "navn": new},
        foer={"delareal_id": part_id, "navn": old},
    )
    db.commit()
    return RedirectResponse(f"/marker/{mark_id}?aar={version.aar}&gemt={part_id}", status_code=303)


@router.post("/marker/{mark_id}/delareal/{part_id}/afgroede", response_class=HTMLResponse)
def set_strip_crop(
    mark_id: int,
    part_id: int,
    request: Request,
    db: DbDep,
    kode: Annotated[str, Form()] = "",
    sort: Annotated[str, Form()] = "",
    efterafgroede: Annotated[str, Form()] = "",
    raekkeafstand: Annotated[str, Form()] = "",
):
    from markregister import striber

    part, version, _ = _part(db, mark_id, part_id)
    try:
        before, after = striber.set_crop(
            db, part, striber.parse_crop_form(kode, sort, efterafgroede, raekkeafstand)
        )
    except striber.StripError as e:
        db.rollback()
        return _field_page(request, db, mark_id, version.aar, error=(part_id, str(e)), status=422)
    auth.audit(
        db,
        request,
        "afgroede_valgt",
        request.state.user.id,
        {"delareal_id": part_id, **(after or {})},
        foer={"delareal_id": part_id, **(before or {})},
    )
    db.commit()
    return RedirectResponse(f"/marker/{mark_id}?aar={version.aar}&gemt={part_id}", status_code=303)


# --- next year (T1.5, T1.11) ---


@router.post("/marker/kopier-aar", response_class=HTMLResponse)
def copy_year(
    request: Request,
    db: DbDep,
    fra: Annotated[int, Form()],
    til: Annotated[int, Form()],
    striber: Annotated[str, Form()] = "behold",
):
    try:
        result = marker.copy_year(db, fra, til, keep_strips=striber != "hel")
    except marker.FieldError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    auth.audit(
        db,
        request,
        "aar_kopieret",
        request.state.user.id,
        {
            "fra": fra,
            "til": til,
            "striber": striber,
            "oprettet": result.created,
            "fandtes": result.already_there,
        },
    )
    db.commit()
    return RedirectResponse(
        f"/marker?aar={til}&kopieret={len(result.created)}&fandtes={len(result.already_there)}",
        status_code=303,
    )
