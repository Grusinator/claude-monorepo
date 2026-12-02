"""Farm pages: name and CVR, fields from the single application (B6), cadastral parcels (B1)."""

import json
from typing import Annotated

from fastapi import APIRouter, Depends, Form, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from sqlalchemy.orm import Session

from markregister import auth, ejendom, marker
from markregister.config import get_settings
from markregister.db import get_session

router = APIRouter()
DbDep = Annotated[Session, Depends(get_session)]
DEFAULT_YEARS = 5


def _farm_page(request, db, error=None, status=200, message=None):
    farm = marker.default_farm(db)
    chosen = [p for p in ejendom.parcels(db) if p.valgt]
    return auth.page(
        request,
        "bedrift.html",
        {
            "farm": farm,
            "years": ejendom.cached_years(db, farm.cvr) if farm.cvr else [],
            "parcels": len(chosen),
            "parcels_ha": sum(float(p.areal_ha) for p in chosen),
            "layers": json.dumps(get_settings().map_layers()),
            "error": error,
            "message": message,
        },
        status,
    )


@router.get("/bedrift", response_class=HTMLResponse)
def farm_page(request: Request, db: DbDep, besked: str | None = None):
    return _farm_page(request, db, message=besked)


@router.post("/bedrift", response_class=HTMLResponse)
def farm_save(
    request: Request,
    db: DbDep,
    navn: Annotated[str, Form()] = "",
    cvr: Annotated[str, Form()] = "",
):
    try:
        before, after = ejendom.set_farm(db, navn, cvr)
    except ejendom.PropertyError as e:
        db.rollback()
        return _farm_page(request, db, str(e), 422)
    auth.audit(db, request, "bedrift_aendret", request.state.user.id, after, before)
    db.commit()
    return RedirectResponse("/bedrift?besked=Gemt.", status_code=303)


@router.get("/api/cvr-opslag")
def cvr_lookup(lat: Annotated[float, Query()], lon: Annotated[float, Query()]):
    if not (54 <= lat <= 58 and 7 <= lon <= 16):
        return JSONResponse({"detail": "Punktet ligger ikke i Danmark."}, status_code=422)
    try:
        found = ejendom.cvr_at(lon, lat)
    except ejendom.PropertyError as e:
        return JSONResponse({"detail": str(e)}, status_code=502)
    return {
        "fundet": [
            {"cvr": c.cvr, "aar": c.aar, "marker": c.marker, "afgroeder": c.afgroeder}
            for c in found
        ]
    }


# --- fields from the single application (B6) ---


def _years_from(values: list[str]) -> list[int]:
    allowed = set(ejendom.available_years())
    return sorted({int(v) for v in values if v.isdigit() and int(v) in allowed}, reverse=True)


@router.get("/bedrift/faellesskema", response_class=HTMLResponse)
def reported_page(
    request: Request,
    db: DbDep,
    vis: Annotated[list[str] | None, Query()] = None,
    besked: str | None = None,
):
    farm = marker.default_farm(db)
    cached = ejendom.cached_years(db, farm.cvr) if farm.cvr else []
    shown = [y for y in _years_from(vis or []) if y in {c.aar for c in cached}]
    preview = ejendom.preview_import(db, farm.cvr, shown) if shown else None
    return auth.page(
        request,
        "bedrift_faellesskema.html",
        {
            "farm": farm,
            "available": ejendom.available_years(),
            "default_years": ejendom.available_years()[:DEFAULT_YEARS],
            "cached": cached,
            "shown": shown,
            "preview": preview,
            "message": besked,
        },
    )


@router.post("/bedrift/faellesskema/hent")
def reported_fetch(request: Request, db: DbDep, aar: Annotated[list[str] | None, Form()] = None):
    farm = marker.default_farm(db)
    years = _years_from(aar or [])
    if not farm.cvr:
        return RedirectResponse(
            "/bedrift?besked=Skriv bedriftens CVR-nummer først.", status_code=303
        )
    if not years:
        return RedirectResponse("/bedrift/faellesskema?besked=Vælg mindst ét år.", status_code=303)
    result = ejendom.fetch_reported(db, farm.cvr, years)
    auth.audit(
        db, request, "faellesskema_hentet", request.state.user.id, {"cvr": farm.cvr, "aar": result}
    )
    db.commit()
    ok = [f"{y}: {n} marker" for y, n in result.items() if isinstance(n, int)]
    bad = [f"{y}: {n}" for y, n in result.items() if not isinstance(n, int)]
    msg = "Hentet " + ", ".join(ok) + "." if ok else ""
    if bad:
        msg += " Ikke hentet: " + "; ".join(bad)
    return RedirectResponse(f"/bedrift/faellesskema?besked={msg.strip()}", status_code=303)


@router.post("/bedrift/faellesskema/importer", response_class=HTMLResponse)
def reported_import(request: Request, db: DbDep, aar: Annotated[list[str] | None, Form()] = None):
    farm = marker.default_farm(db)
    years = _years_from(aar or [])
    if not farm.cvr or not years:
        return RedirectResponse("/bedrift/faellesskema", status_code=303)
    summary = ejendom.import_reported(db, farm.cvr, years)
    auth.audit(
        db,
        request,
        "faellesskema_importeret",
        request.state.user.id,
        {
            "cvr": farm.cvr,
            "aar": years,
            "marker_oprettet": summary.marker_oprettet,
            "saesoner_oprettet": summary.saesoner_oprettet,
            "sprunget_over": summary.sprunget_over,
        },
    )
    db.commit()
    return auth.page(
        request, "bedrift_faellesskema_resultat.html", {"summary": summary, "years": years}
    )


# --- property: cadastral parcels (B1) ---


def _property_page(request, db, error=None, status=200, message=None):
    items = ejendom.parcels(db)
    chosen = [p for p in items if p.valgt]
    near = ejendom.parcels_touching_fields(db)
    return auth.page(
        request,
        "bedrift_ejendom.html",
        {
            "items": items,
            "main": [p for p in items if p.valgt or p.id in near],
            "rest": [p for p in items if not (p.valgt or p.id in near)],
            "chosen_ha": sum(float(p.areal_ha) for p in chosen),
            "chosen": len(chosen),
            "has_key": bool(get_settings().datafordeler_api_key),
            "layers": json.dumps(get_settings().map_layers()),
            # the newest season that has fields, so the map can draw them over the parcels
            "saeson": (marker.years_with_fields(db) or [marker.default_year()])[0],
            "error": error,
            "message": message,
        },
        status,
    )


@router.get("/bedrift/ejendom", response_class=HTMLResponse)
def property_page(request: Request, db: DbDep, besked: str | None = None):
    return _property_page(request, db, message=besked)


@router.post("/bedrift/ejendom/hent", response_class=HTMLResponse)
def property_fetch(request: Request, db: DbDep):
    try:
        new, fetched = ejendom.fetch_parcels(db, get_settings().datafordeler_api_key)
    except ejendom.PropertyError as e:
        db.rollback()
        return _property_page(request, db, str(e), 422)
    auth.audit(
        db, request, "matrikler_hentet", request.state.user.id, {"nye": new, "hentet": fetched}
    )
    db.commit()
    msg = (
        f"{fetched} jordstykker hentet omkring markerne ({new} nye). "
        "Tjek hvilke der hører til ejendommen."
    )
    return RedirectResponse(f"/bedrift/ejendom?besked={msg}", status_code=303)


@router.post("/bedrift/ejendom/valg")
def property_select(request: Request, db: DbDep, valgt: Annotated[list[str] | None, Form()] = None):
    ids = {int(v) for v in (valgt or []) if v.isdigit()}
    added, removed = ejendom.set_selection(db, ids)
    if added or removed:
        auth.audit(
            db,
            request,
            "ejendom_aendret",
            request.state.user.id,
            {"tilfoejet": added, "fjernet": removed},
        )
    db.commit()
    return RedirectResponse("/bedrift/ejendom?besked=Ejendommen er gemt.", status_code=303)


@router.post("/bedrift/ejendom/tilfoej", response_class=HTMLResponse)
def property_add(
    request: Request,
    db: DbDep,
    ejerlavskode: Annotated[str, Form()] = "",
    matrikelnummer: Annotated[str, Form()] = "",
):
    try:
        p = ejendom.add_parcel(
            db, get_settings().datafordeler_api_key, ejerlavskode, matrikelnummer
        )
    except ejendom.PropertyError as e:
        db.rollback()
        return _property_page(request, db, str(e), 422)
    auth.audit(
        db,
        request,
        "ejendom_aendret",
        request.state.user.id,
        {"tilfoejet": [f"{p.matrikelnummer} ({p.ejerlavskode})"], "fjernet": []},
    )
    db.commit()
    msg = f"Matrikel {p.matrikelnummer} er lagt til ejendommen."
    return RedirectResponse(f"/bedrift/ejendom?besked={msg}", status_code=303)


@router.get("/api/jordstykker")
def parcels_geojson(db: DbDep):
    return ejendom.parcels_geojson(db)
