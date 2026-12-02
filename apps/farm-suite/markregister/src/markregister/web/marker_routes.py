"""Pages for fields: list per year (T1.6) and import from file (T1.2)."""

import json
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from markregister import auth, marker
from markregister.adapters import geofil
from markregister.db import get_session
from markregister.models import Mark, MarkVersion

router = APIRouter()
DbDep = Annotated[Session, Depends(get_session)]


@router.get("/marker", response_class=HTMLResponse)
def field_list(request: Request, db: DbDep, aar: int | None = None):
    years = marker.years_with_fields(db)
    year = aar or (
        marker.default_year() if marker.default_year() in years or not years else years[0]
    )
    rows = marker.fields_for_year(db, year)
    total = sum(r.areal_ha for r in rows)
    return auth.page(
        request,
        "marker_liste.html",
        {
            "aar": year,
            "years": sorted(set(years) | {year}, reverse=True),
            "rows": rows,
            "total": total,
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
