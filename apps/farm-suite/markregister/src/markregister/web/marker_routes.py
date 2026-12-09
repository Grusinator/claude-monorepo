"""Pages for fields: list per year (T1.6) and import from file (T1.2)."""

import json
from typing import Annotated

from fastapi import APIRouter, Body, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from markregister import auth, display, ejendom, marker, omraader
from markregister.adapters import datafordeler, geofil
from markregister.config import get_settings
from markregister.db import get_session
from markregister.models import Mark, MarkVersion
from markregister.web import aar_valg

router = APIRouter()
DbDep = Annotated[Session, Depends(get_session)]


@router.get("/marker", response_class=HTMLResponse)
def field_list(
    request: Request,
    db: DbDep,
    saeson: int | None = None,
    kopieret: int | None = None,
    fandtes: int | None = None,
):
    years = marker.years_with_fields(db)
    default = marker.default_year()
    year = saeson or aar_valg.pick(
        request, years, default if default in years or not years else years[0]
    )
    rows = marker.fields_for_year(db, year)
    total = sum(r.areal_ha for r in rows)
    # Offer to copy into the year after this one (or into this year from the year before).
    previous = max((y for y in years if y < year), default=None)
    return auth.page(
        request,
        "marker_liste.html",
        {
            "saeson": year,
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
def fields_geojson(db: DbDep, saeson: int) -> JSONResponse:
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
        .where(MarkVersion.saeson == saeson, Mark.aktiv.is_(True))
    ).all()
    features = [
        {
            "type": "Feature",
            "id": r[0],
            "geometry": json.loads(r[4]),
            "properties": {"marknr": r[1], "navn": r[2], "areal_ha": float(r[3]), "saeson": saeson},
        }
        for r in rows
    ]
    return JSONResponse(
        {"type": "FeatureCollection", "features": features}, media_type="application/geo+json"
    )


# --- import ---


def _upload_page(request: Request, error: str | None = None, status: int = 200):
    return auth.page(
        request, "marker_import.html", {"error": error, "saeson": marker.default_year()}, status
    )


@router.get("/marker/import", response_class=HTMLResponse)
def import_form(request: Request):
    return _upload_page(request)


@router.post("/marker/import")
async def import_upload(
    request: Request, db: DbDep, fil: Annotated[UploadFile, File()], saeson: Annotated[int, Form()]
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
    return RedirectResponse(f"/marker/import/{imp.id}?saeson={saeson}", status_code=303)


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
    saeson: Annotated[int | None, Query()] = None,
    marknr_felt: Annotated[str | None, Query()] = None,
    navn_felt: Annotated[str | None, Query()] = None,
):
    imp = marker.get_import(db, import_id, request.state.user.id)
    if imp is None:
        return _upload_page(request, "Importen findes ikke længere. Upload filen igen.", 404)
    year = saeson or marker.default_year()
    marknr_felt, navn_felt = _choices(imp, marknr_felt, navn_felt)
    rows = marker.preview(db, imp, year, marknr_felt, navn_felt)
    return auth.page(
        request,
        "marker_import_preview.html",
        {
            "imp": imp,
            "saeson": year,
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
    saeson: Annotated[int, Form()],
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
    summary = marker.confirm(db, imp, saeson, marknr_felt or None, navn_felt or None, ved_konflikt)
    auth.audit(
        db,
        request,
        "mark_import",
        request.state.user.id,
        {
            "fil": filename,
            "saeson": saeson,
            "oprettet": summary.created,
            "opdateret": summary.updated,
            "sprunget_over": len(summary.skipped),
        },
    )
    db.commit()
    return auth.page(
        request,
        "marker_import_resultat.html",
        {"summary": summary, "saeson": saeson, "filnavn": filename},
    )


# --- map (T1.4) ---


@router.get("/kort/luftfoto/{z}/{x}/{y}")
def orthophoto_tile(z: int, x: int, y: int) -> Response:
    """Orthophoto tile fetched from Datafordeler with the farm's key, which stays on the server."""
    key = get_settings().datafordeler_api_key
    if not key:
        raise HTTPException(status_code=404, detail="Der er ingen API-nøgle til luftfoto.")
    try:
        tile = datafordeler.orthophoto_tile(z, x, y, key)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except datafordeler.DatafordelerError as e:
        raise HTTPException(status_code=502, detail="Luftfoto kunne ikke hentes.") from e
    # Photos change once a year: let the phone keep tiles for a week.
    return Response(
        tile.content,
        media_type=tile.media_type,
        headers={"Cache-Control": "private, max-age=604800"},
    )


@router.get("/kort/skygge/{z}/{x}/{y}")
def hillshade_tile(z: int, x: int, y: int) -> Response:
    """Hillshade tile (U9a) from Datafordeler's terrain model; the key stays on the server."""
    key = get_settings().datafordeler_api_key
    if not key:
        raise HTTPException(status_code=404, detail="Der er ingen API-nøgle til højdemodellen.")
    try:
        tile = datafordeler.hillshade_tile(z, x, y, key)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except datafordeler.DatafordelerError as e:
        raise HTTPException(status_code=502, detail="Skyggekortet kunne ikke hentes.") from e
    return Response(
        tile.content,
        media_type=tile.media_type,
        headers={"Cache-Control": "private, max-age=604800"},
    )


@router.get("/kort")
def old_map_page(saeson: int | None = None):
    """The Kort tab is gone (U3): its drawing tools live under Marker."""
    return RedirectResponse(
        "/bedrift/tegn" + (f"?saeson={saeson}" if saeson else ""), status_code=303
    )


@router.get("/bedrift/tegn", response_class=HTMLResponse)
def map_page(request: Request, db: DbDep, saeson: int | None = None):
    """Draw a new field, adjust a boundary, split and join (under Marker)."""
    years = marker.years_with_fields(db)
    year = saeson or aar_valg.pick(request, [], marker.default_year())
    settings = get_settings()
    return auth.page(
        request,
        "kort.html",
        {
            "saeson": year,
            "years": sorted(set(years) | {year}, reverse=True),
            "layers": json.dumps(settings.map_layers()),
            "har_ortofoto": bool(settings.datafordeler_api_key),
            "view": json.dumps(ejendom.map_view(db)),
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
        saeson = int(payload.get("saeson"))
    except (TypeError, ValueError) as e:
        raise HTTPException(status_code=422, detail="Angiv sæson.") from e
    geom = _geometry(payload)
    try:
        version = marker.create_field(
            db,
            saeson,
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
        {"mark_id": version.mark_id, "saeson": saeson, "areal_ha": float(version.areal_ha)},
    )
    db.commit()
    return {"mark_id": version.mark_id, "saeson": saeson, "areal_ha": float(version.areal_ha)}


@router.put("/api/marker/{mark_id}/geometri")
def change_boundary(mark_id: int, request: Request, db: DbDep, payload: Annotated[dict, Body()]):
    try:
        saeson = int(payload.get("saeson"))
    except (TypeError, ValueError) as e:
        raise HTTPException(status_code=422, detail="Angiv sæson.") from e
    geom = _geometry(payload)
    try:
        old_ha, warnings = marker.change_boundary(db, mark_id, saeson, geom)
    except marker.FieldError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    version = db.scalar(
        select(MarkVersion).where(MarkVersion.mark_id == mark_id, MarkVersion.saeson == saeson)
    )
    db.refresh(version)
    new_ha = float(version.areal_ha)
    auth.audit(
        db,
        request,
        "mark_graense_aendret",
        request.state.user.id,
        {"mark_id": mark_id, "saeson": saeson, "areal_ha": new_ha, "advarsler": warnings},
        foer={"mark_id": mark_id, "saeson": saeson, "areal_ha": old_ha},
    )
    db.commit()
    return {
        "mark_id": mark_id,
        "saeson": saeson,
        "areal_ha": new_ha,
        "areal_ha_foer": old_ha,
        "advarsler": warnings,
    }


# --- strips (T1.9) ---


@router.get("/api/omraader")
def parts(db: DbDep, saeson: int) -> JSONResponse:
    return JSONResponse(marker.parts_geojson(db, saeson), media_type="application/geo+json")


def _year(payload: dict) -> int:
    try:
        return int(payload.get("saeson"))
    except (TypeError, ValueError) as e:
        raise HTTPException(status_code=422, detail="Angiv sæson.") from e


def _parts_response(named) -> list[dict]:
    return [
        {"navn": n, "areal_ha": round(g.area / 10_000, 2), "geometry": marker.to_wgs84_geojson(g)}
        for n, g in named
    ]


@router.post("/api/marker/{mark_id}/del")
def split_field(mark_id: int, request: Request, db: DbDep, payload: Annotated[dict, Body()]):
    """Preview (default) or save (`gem: true`) a split along drawn lines."""
    saeson = _year(payload)
    try:
        mark, version = marker.version_of(db, mark_id, saeson)
        lines = [marker.line_from_wgs84(g) for g in payload.get("linjer") or []]
        named = omraader.preview_split(db, version, mark.marknr, lines)
        if payload.get("gem"):
            omraader.replace_parts(db, version, named)
            auth.audit(
                db,
                request,
                "mark_delt",
                request.state.user.id,
                {"mark_id": mark_id, "saeson": saeson, "striber": [n for n, _ in named]},
            )
            db.commit()
    except marker.FieldError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    except omraader.PartitionError as e:
        db.rollback()
        raise HTTPException(status_code=409, detail=str(e)) from e
    return {"gemt": bool(payload.get("gem")), "omraader": _parts_response(named)}


@router.post("/api/marker/{mark_id}/flet")
def merge_parts(mark_id: int, request: Request, db: DbDep, payload: Annotated[dict, Body()]):
    saeson = _year(payload)
    try:
        mark, version = marker.version_of(db, mark_id, saeson)
        ids = [int(i) for i in payload.get("omraader") or []]
        created = omraader.merge_parts(db, version, mark.marknr, ids)
        result = [(p.navn, omraader.to_shape(p.geometri)) for p in created]
        auth.audit(
            db,
            request,
            "striber_flettet",
            request.state.user.id,
            {"mark_id": mark_id, "saeson": saeson, "striber": [n for n, _ in result]},
        )
        db.commit()
    except omraader.PartitionError as e:  # before ValueError: it is one
        db.rollback()
        raise HTTPException(status_code=409, detail=str(e)) from e
    except (marker.FieldError, ValueError) as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    return {"gemt": True, "omraader": _parts_response(result)}


# --- field page: strips, names and crops (T1.10, T2.1) ---


def _field_page(
    request: Request,
    db: Session,
    mark_id: int,
    saeson: int,
    error: tuple[int, str] | None = None,
    saved: int | None = None,
    status: int = 200,
    tab: str = "oversigt",
):
    from markregister import display, markside, striber
    from markregister.models import Afgroede, Afgroedevalg, Dyrkningsomraade

    try:
        mark, version = marker.version_of(db, mark_id, saeson)
    except marker.FieldError:
        return auth.page(
            request,
            "marker_liste.html",
            {"saeson": saeson, "years": [saeson], "rows": [], "total": 0},
            404,
        )
    parts = db.execute(
        select(Dyrkningsomraade, Afgroedevalg, Afgroede)
        .outerjoin(Afgroedevalg, Afgroedevalg.omraade_id == Dyrkningsomraade.id)
        .outerjoin(Afgroede, Afgroede.kode == Afgroedevalg.hovedafgroede_kode)
        .where(Dyrkningsomraade.mark_version_id == version.id)
        .order_by(Dyrkningsomraade.sortering)
    ).all()
    used, groups = striber.crops_for_picker(db)
    tab = tab if tab in markside.TABS else "oversigt"
    extra = {}
    if tab == "koersler":
        extra["planlagt"], extra["udfoert"] = markside.passes(db, mark.id, saeson)
    elif tab == "historik":
        extra["historik"] = markside.history(db, mark.id)
    elif tab == "graense":
        extra["kort"] = markside.boundary(db, mark.id, saeson)
    return auth.page(
        request,
        "marker_side.html",
        {
            **extra,
            "fane": tab,
            "faner": markside.TABS,
            "mark": mark,
            "mv": version,
            "saeson": saeson,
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
    mark_id: int,
    request: Request,
    db: DbDep,
    saeson: int | None = None,
    gemt: int | None = None,
    fane: str = "oversigt",
):
    year = saeson or marker.default_year()
    return _field_page(request, db, mark_id, year, saved=gemt, tab=fane)


def _part(db, mark_id, part_id):
    from markregister import striber

    try:
        return striber.part_of_field(db, mark_id, part_id)
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@router.post("/marker/{mark_id}/omraade/{part_id}/navn", response_class=HTMLResponse)
def rename_strip(
    mark_id: int, part_id: int, request: Request, db: DbDep, navn: Annotated[str, Form()] = ""
):
    from markregister import striber

    part, version, _ = _part(db, mark_id, part_id)
    try:
        old, new = striber.rename(db, part, navn)
    except striber.StripError as e:
        db.rollback()
        return _field_page(
            request, db, mark_id, version.saeson, error=(part_id, str(e)), status=409
        )
    auth.audit(
        db,
        request,
        "stribe_omdoebt",
        request.state.user.id,
        {"omraade_id": part_id, "navn": new},
        foer={"omraade_id": part_id, "navn": old},
    )
    db.commit()
    return RedirectResponse(
        f"/marker/{mark_id}?saeson={version.saeson}&gemt={part_id}", status_code=303
    )


@router.post("/marker/{mark_id}/omraade/{part_id}/afgroede", response_class=HTMLResponse)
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
        return _field_page(
            request, db, mark_id, version.saeson, error=(part_id, str(e)), status=422
        )
    auth.audit(
        db,
        request,
        "afgroede_valgt",
        request.state.user.id,
        {"omraade_id": part_id, **(after or {})},
        foer={"omraade_id": part_id, **(before or {})},
    )
    db.commit()
    return RedirectResponse(
        f"/marker/{mark_id}?saeson={version.saeson}&gemt={part_id}", status_code=303
    )


# --- next year (T1.5, T1.11) ---


@router.post("/marker/kopier-saeson", response_class=HTMLResponse)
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
        f"/marker?saeson={til}&kopieret={len(result.created)}&fandtes={len(result.already_there)}",
        status_code=303,
    )
