"""Pages for fields: list per year (T1.6) and import from file (T1.2)."""

import json
from typing import Annotated

from fastapi import APIRouter, Body, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from markregister import (
    auth,
    display,
    ejendom,
    inddeling,
    markblokke,
    marker,
    markform,
    markgraenser,
    omraader,
    plan,
)
from markregister.adapters import datafordeler, geofil, sgav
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
def areas_page(request: Request, db: DbDep, saeson: int | None = None):
    """Dyrkningsområder: split, join, delete, draw and rename the season's areas."""
    return _map_page(request, db, saeson, "omraader")


@router.get("/bedrift/markgraenser", response_class=HTMLResponse)
def boundaries_page(request: Request, db: DbDep, saeson: int | None = None):
    """Markgrænser: the farm's physical fields, drawn, from a field block, or from a year."""
    return _map_page(request, db, saeson, "graenser")


def _map_page(request: Request, db: Session, saeson: int | None, tilstand: str):
    years = marker.years_with_fields(db)
    year = saeson or aar_valg.pick(request, [], marker.default_year())
    settings = get_settings()
    return auth.page(
        request,
        "kort.html",
        {
            "tilstand": tilstand,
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


def _division(fn):
    """Run a change to markgrænser or dyrkningsområder; its errors as 409/422."""
    try:
        return fn()
    except (
        inddeling.DivisionError,
        markgraenser.BoundaryError,
        omraader.PartitionError,
        plan.PlanError,
    ) as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    except (marker.FieldError, markblokke.BlockError) as e:
        raise HTTPException(status_code=422, detail=str(e)) from e


def _done(db, request, action: str, info: dict, **extra):
    auth.audit(db, request, action, request.state.user.id, info)
    db.commit()
    return {"gemt": True, **extra}


def _ids(payload: dict) -> list[int]:
    try:
        return [int(i) for i in payload.get("omraader") or []]
    except (TypeError, ValueError) as e:
        raise HTTPException(status_code=422, detail="Ugyldigt valg af områder.") from e


def _lines(payload: dict) -> list:
    return _division(lambda: [marker.line_from_wgs84(g) for g in payload.get("linjer") or []])


def _split_answer(db, request, saeson, named, save, info):
    if save:
        auth.audit(
            db,
            request,
            "omraader_delt",
            request.state.user.id,
            {**info, "saeson": saeson, "omraader": [n for n, _ in named]},
        )
        db.commit()
    return {"gemt": save, "omraader": _parts_response(named)}


# --- dyrkningsområder (PO 2026-12-13) ---


@router.post("/api/omraader", status_code=201)
def new_area(request: Request, db: DbDep, payload: Annotated[dict, Body()]):
    saeson = _year(payload)
    geom = _geometry(payload)
    area = _division(lambda: inddeling.new_area(db, saeson, geom, payload.get("navn")))
    return _done(
        db,
        request,
        "omraade_tegnet",
        {"omraade_id": area.id, "saeson": saeson},
        navn=area.navn,
        areal_ha=float(area.areal_ha),
    )


@router.post("/api/markgraenser/del")
def split_boundary(request: Request, db: DbDep, payload: Annotated[dict, Body()]):
    saeson = _year(payload)
    lines = _lines(payload)
    save = bool(payload.get("gem"))
    try:
        mark_id = int(payload.get("mark"))
    except (TypeError, ValueError) as e:
        raise HTTPException(status_code=422, detail="Vælg en markgrænse.") from e
    r = _division(lambda: markgraenser.split(db, saeson, mark_id, lines, save))
    if save:
        auth.audit(
            db,
            request,
            "markgraense_delt",
            request.state.user.id,
            {"mark_id": mark_id, "saeson": saeson, "marker": [n for n, _ in r.graenser]},
        )
        db.commit()
    return {
        "gemt": save,
        "graenser": _parts_response(r.graenser),
        "koersler_kopieret": r.koersler_kopieret,
    }


@router.post("/api/markgraenser/saml")
def join_boundaries(request: Request, db: DbDep, payload: Annotated[dict, Body()]):
    saeson = _year(payload)
    try:
        ids = [int(i) for i in payload.get("marker") or []]
    except (TypeError, ValueError) as e:
        raise HTTPException(status_code=422, detail="Ugyldigt valg af markgrænser.") from e
    r = _division(lambda: markgraenser.join(db, saeson, ids))
    ((nr, shape),) = r.graenser
    return _done(
        db,
        request,
        "markgraenser_samlet",
        {"marker": ids, "saeson": saeson},
        marknr=nr,
        areal_ha=round(shape.area / 10_000, 2),
        koersler_kopieret=r.koersler_kopieret,
    )


@router.post("/api/marker/{mark_id}/omraade", status_code=201)
def fill_boundary(mark_id: int, request: Request, db: DbDep, payload: Annotated[dict, Body()]):
    saeson = _year(payload)
    area = _division(lambda: inddeling.fill_boundary(db, saeson, mark_id, payload.get("navn")))
    return _done(
        db,
        request,
        "omraade_fra_markgraense",
        {"omraade_id": area.id, "mark_id": mark_id, "saeson": saeson},
        navn=area.navn,
        areal_ha=float(area.areal_ha),
    )


@router.put("/api/omraader/{omraade_id}/geometri")
def reshape_area(omraade_id: int, request: Request, db: DbDep, payload: Annotated[dict, Body()]):
    saeson = _year(payload)
    geom = _geometry(payload)
    area = _division(lambda: inddeling.reshape(db, saeson, omraade_id, geom))
    return _done(
        db,
        request,
        "omraade_rettet",
        {"omraade_id": omraade_id, "saeson": saeson},
        navn=area.navn,
        areal_ha=float(area.areal_ha),
    )


@router.post("/api/omraader/del")
def split_areas(request: Request, db: DbDep, payload: Annotated[dict, Body()]):
    """Preview (default) or save (`gem: true`) a cut of the chosen areas along drawn lines."""
    saeson, ids, lines, save = (
        _year(payload),
        _ids(payload),
        _lines(payload),
        bool(payload.get("gem")),
    )
    named = _division(lambda: inddeling.split(db, saeson, ids, lines, save))
    return _split_answer(db, request, saeson, named, save, {"omraade_ids": ids})


@router.post("/api/omraader/saml")
def join_areas(request: Request, db: DbDep, payload: Annotated[dict, Body()]):
    saeson, ids = _year(payload), _ids(payload)
    joined = _division(lambda: inddeling.join(db, saeson, ids))
    return _done(
        db,
        request,
        "omraader_samlet",
        {"omraade_ids": ids, "saeson": saeson},
        navn=joined.navn,
        areal_ha=float(joined.areal_ha),
    )


@router.post("/api/omraader/slet")
def delete_areas(request: Request, db: DbDep, payload: Annotated[dict, Body()]):
    saeson, ids = _year(payload), _ids(payload)
    notes = _division(lambda: inddeling.delete_areas(db, saeson, ids))
    return _done(
        db, request, "omraader_slettet", {"omraade_ids": ids, "saeson": saeson}, advarsler=notes
    )


@router.put("/api/omraader/{omraade_id}/navn")
def rename_area(omraade_id: int, request: Request, db: DbDep, payload: Annotated[dict, Body()]):
    saeson = _year(payload)
    area = _division(
        lambda: inddeling.rename(
            db, saeson, omraade_id, payload.get("navn"), payload.get("indberetningsnr")
        )
    )
    return _done(
        db,
        request,
        "omraade_omdoebt",
        {"omraade_id": omraade_id, "navn": area.navn},
        navn=area.navn,
        indberetningsnr=area.indberetningsnr,
    )


# the whole-field strip tools (T1.9), kept for the field page and other callers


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


# --- markgrænser (PO 2026-12-13) ---


@router.get("/api/markgraenser")
def boundaries(db: DbDep, saeson: int) -> JSONResponse:
    return JSONResponse(markgraenser.geojson(db, saeson), media_type="application/geo+json")


@router.post("/api/marker/{mark_id}/fra-aar")
def boundary_from_year(mark_id: int, request: Request, db: DbDep, payload: Annotated[dict, Body()]):
    saeson = _year(payload)
    try:
        fra = int(payload.get("fra"))
    except (TypeError, ValueError) as e:
        raise HTTPException(status_code=422, detail="Vælg året.") from e
    old_ha, notes = _division(lambda: markgraenser.take_from_year(db, saeson, mark_id, fra))
    return _done(
        db,
        request,
        "markgraense_fra_aar",
        {"mark_id": mark_id, "saeson": saeson, "fra": fra},
        areal_ha_foer=old_ha,
        advarsler=notes,
    )


@router.post("/api/marker/{mark_id}/fjern")
def remove_boundary(mark_id: int, request: Request, db: DbDep, payload: Annotated[dict, Body()]):
    saeson = _year(payload)
    notes = _division(lambda: markgraenser.remove(db, saeson, mark_id))
    return _done(
        db, request, "markgraense_fjernet", {"mark_id": mark_id, "saeson": saeson}, advarsler=notes
    )


@router.get("/api/markblokke")
def blocks(db: DbDep, saeson: int) -> JSONResponse:
    try:
        data = markblokke.geojson(db, saeson)
        db.commit()  # the first time they are fetched and kept
    except (markblokke.BlockError, sgav.SgavError) as e:
        db.rollback()
        return JSONResponse({"type": "FeatureCollection", "features": [], "fejl": str(e)})
    return JSONResponse(data, media_type="application/geo+json")


@router.post("/api/markblokke/hent")
def refresh_blocks(request: Request, db: DbDep, payload: Annotated[dict, Body()]):
    saeson = _year(payload)
    try:
        n = markblokke.fetch(db, saeson)
    except (markblokke.BlockError, sgav.SgavError) as e:
        db.rollback()
        raise HTTPException(status_code=502, detail=str(e)) from e
    return _done(db, request, "markblokke_hentet", {"saeson": saeson, "antal": n}, antal=n)


@router.post("/api/markblokke/{block_id}/mark", status_code=201)
def boundary_from_block(
    block_id: int, request: Request, db: DbDep, payload: Annotated[dict, Body()]
):
    saeson = _year(payload)
    version, note = _division(
        lambda: markgraenser.from_block(
            db, saeson, block_id, str(payload.get("marknr") or ""), payload.get("navn")
        )
    )
    return _done(
        db,
        request,
        "markgraense_oprettet",
        {"mark_id": version.mark_id, "saeson": saeson, "markblok": block_id},
        mark_id=version.mark_id,
        areal_ha=float(version.areal_ha),
        besked=note,
    )


@router.put("/api/marker/{mark_id}/navn")
def rename_field(mark_id: int, request: Request, db: DbDep, payload: Annotated[dict, Body()]):
    """Marknr (as in the single application) and an alias of one's own."""
    try:
        mark = markform.rename(db, mark_id, payload.get("marknr"), payload.get("navn"))
    except markform.ShapeError as e:
        db.rollback()
        raise HTTPException(status_code=409, detail=str(e)) from e
    auth.audit(db, request, "mark_omdoebt", request.state.user.id,
               {"mark_id": mark_id, "marknr": mark.marknr, "navn": mark.navn})  # fmt: skip
    db.commit()
    return {"marknr": mark.marknr, "navn": mark.navn}


@router.put("/api/marker/{mark_id}/vanding")
def set_irrigable(mark_id: int, request: Request, db: DbDep, payload: Annotated[dict, Body()]):
    """P16: can the markgrænse be irrigated (moved here from Afgrødeplan)."""
    kan = payload.get("kan_vandes") is True
    try:
        mark = markgraenser.set_irrigable(db, mark_id, kan, _year(payload))
    except markgraenser.IrrigationError as e:
        db.rollback()
        raise HTTPException(status_code=409, detail=str(e)) from e
    auth.audit(db, request, "mark_vanding", request.state.user.id,
               {"mark_id": mark_id, "kan_vandes": kan})  # fmt: skip
    db.commit()
    return {"kan_vandes": mark.kan_vandes}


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
    videre: Annotated[str, Form()] = "",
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
    if videre == "omraader":  # from "Opret nyt markår": on to the season's areas
        return RedirectResponse(f"/bedrift/tegn?saeson={til}", status_code=303)
    return RedirectResponse(
        f"/marker?saeson={til}&kopieret={len(result.created)}&fandtes={len(result.already_there)}",
        status_code=303,
    )
