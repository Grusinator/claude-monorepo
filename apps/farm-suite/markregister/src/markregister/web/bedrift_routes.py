"""Farm pages: name and CVR, fields from the single application (B6), cadastral parcels (B1)."""

import json
from typing import Annotated

from fastapi import APIRouter, Body, Depends, Form, HTTPException, Query, Request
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
        "bedrift_oplysninger.html",
        {
            "farm": farm,
            "years": ejendom.cached_years(db, farm.cvr) if farm.cvr else [],
            "parcels": len(chosen),
            "parcels_ha": sum(float(p.areal_ha) for p in chosen),
            "layers": json.dumps(get_settings().map_layers()),
            "view": json.dumps(ejendom.map_view(db)),
            "form_labels": FORM_LABELS,
            "error": error,
            "message": message,
        },
        status,
    )


FORM_LABELS = {
    "oekologisk": "Økologisk",
    "konventionel": "Konventionel",
    "regenerativ": "Regenerativ",
}


@router.post("/bedrift/dyrkningsform", response_class=HTMLResponse)
def farming_forms(request: Request, db: DbDep, form: Annotated[list[str] | None, Form()] = None):
    """P10: how the farm grows its crops; prices and templates follow it."""
    chosen = [f for f in FORM_LABELS if f in (form or [])]
    if not chosen or ("oekologisk" in chosen and "konventionel" in chosen):
        return _farm_page(
            request, db, "Vælg økologisk eller konventionel (og evt. regenerativ).", 422
        )
    farm = marker.default_farm(db)
    before = list(farm.dyrkningsformer or [])
    farm.dyrkningsformer = chosen
    auth.audit(db, request, "bedrift_dyrkningsform", request.state.user.id,
               {"dyrkningsformer": chosen}, {"dyrkningsformer": before})  # fmt: skip
    db.commit()
    return RedirectResponse("/bedrift/oplysninger?besked=Dyrkningsformen er gemt.", 303)


@router.get("/bedrift/oplysninger", response_class=HTMLResponse)
def farm_page(request: Request, db: DbDep, besked: str | None = None):
    return _farm_page(request, db, message=besked)


@router.post("/bedrift/oplysninger", response_class=HTMLResponse)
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
    return RedirectResponse("/bedrift/oplysninger?besked=Gemt.", status_code=303)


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
            "/bedrift/oplysninger?besked=Skriv bedriftens CVR-nummer først.", status_code=303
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
            "farm_has_address": marker.default_farm(db).punkt is not None,
            "layers": json.dumps(get_settings().map_layers()),
            "view": json.dumps(ejendom.map_view(db)),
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


# --- address ---


@router.get("/api/adresser")
def address_search(q: Annotated[str, Query(max_length=100)] = ""):
    try:
        found = ejendom.search_addresses(q, get_settings().datafordeler_api_key)
    except ejendom.PropertyError as e:
        return JSONResponse({"detail": str(e)}, status_code=502)
    return {"adresser": [{"id": a.id, "betegnelse": a.betegnelse} for a in found]}


@router.post("/bedrift/adresse", response_class=HTMLResponse)
def address_save(request: Request, db: DbDep, adresse_id: Annotated[str, Form()] = ""):
    try:
        before, after = ejendom.set_address(db, get_settings().datafordeler_api_key, adresse_id)
    except ejendom.PropertyError as e:
        db.rollback()
        return _farm_page(request, db, str(e), 422)
    auth.audit(db, request, "bedrift_aendret", request.state.user.id, after, before)
    db.commit()
    return RedirectResponse(
        f"/bedrift/oplysninger?besked=Adressen er gemt: {after['adresse']}.", status_code=303
    )


# --- property from the address, and tapping parcels on the map ---


@router.post("/bedrift/ejendom/fra-adresse", response_class=HTMLResponse)
def property_from_address(request: Request, db: DbDep):
    try:
        new, total = ejendom.property_from_address(db, get_settings().datafordeler_api_key)
    except ejendom.PropertyError as e:
        db.rollback()
        return _property_page(request, db, str(e), 422)
    auth.audit(
        db, request, "matrikler_hentet", request.state.user.id, {"fra_adresse": total, "nye": new}
    )
    db.commit()
    msg = f"Ejendommen på adressen har {total} jordstykker. De er valgt."
    return RedirectResponse(f"/bedrift/ejendom?besked={msg}", status_code=303)


@router.post("/api/jordstykker/klik")
def parcel_tap(request: Request, db: DbDep, body: Annotated[dict, Body()]):
    try:
        lat, lon = float(body["lat"]), float(body["lon"])
    except (KeyError, TypeError, ValueError):
        return JSONResponse({"detail": "Angiv lat og lon."}, status_code=422)
    if not (54 <= lat <= 58 and 7 <= lon <= 16):
        return JSONResponse({"detail": "Punktet ligger ikke i Danmark."}, status_code=422)
    try:
        row, on = ejendom.toggle_parcel_at(db, get_settings().datafordeler_api_key, lon, lat)
    except ejendom.PropertyError as e:
        db.rollback()
        return JSONResponse({"detail": str(e)}, status_code=422)
    label = f"{row.matrikelnummer} ({row.ejerlavskode})"
    auth.audit(
        db,
        request,
        "ejendom_aendret",
        request.state.user.id,
        {"tilfoejet": [label] if on else [], "fjernet": [] if on else [label]},
    )
    db.commit()
    return {
        "id": row.id,
        "valgt": on,
        "matrikelnummer": row.matrikelnummer,
        "ejerlavskode": row.ejerlavskode,
    }


# --- fields per season, chosen on a map from candidates ---


@router.get("/bedrift/marker", response_class=HTMLResponse)
def candidate_page(request: Request, db: DbDep, aar: int | None = None):
    years = ejendom.available_years()
    year = aar if aar in years else years[0]
    farm = marker.default_farm(db)
    return auth.page(
        request,
        "bedrift_marker.html",
        {
            "farm": farm,
            "aar": year,
            "years": years,
            "layers": json.dumps(get_settings().map_layers()),
            "view": json.dumps(ejendom.map_view(db)),
        },
    )


@router.get("/api/kandidatmarker")
def candidates(db: DbDep, aar: int):
    if aar not in ejendom.available_years():
        return JSONResponse({"detail": "Ukendt år."}, status_code=422)
    try:
        geo = ejendom.candidate_fields(db, aar)
    except ejendom.PropertyError as e:
        db.rollback()
        return JSONResponse({"detail": str(e)}, status_code=422)
    db.commit()  # the cache of reported fields
    return geo


@router.post("/api/kandidatmarker/{reported_id}/tilfoej")
def candidate_add(request: Request, db: DbDep, reported_id: int):
    try:
        s = ejendom.add_reported(db, reported_id)
    except ejendom.PropertyError as e:
        db.rollback()
        return JSONResponse({"detail": str(e)}, status_code=422)
    row = s.rows[0]
    auth.audit(
        db,
        request,
        "faellesskema_importeret",
        request.state.user.id,
        {"aar": [row.aar], "marker": row.dele, "mark": row.marknr, "status": row.status},
    )
    db.commit()
    return {
        "mark": row.marknr,
        "dele": row.dele,
        "aar": row.aar,
        "status": row.status,
        "advarsler": s.advarsler,
    }


@router.post("/bedrift/skift")
def switch_farm(request: Request, db: DbDep, bedrift_id: Annotated[str, Form()] = ""):
    """Work in another of the user's farms (the session remembers it)."""
    from markregister import bedrifter

    try:
        m = bedrifter.switch(db, request.state.user.id, request.state.session, int(bedrift_id))
    except (bedrifter.NoFarm, ValueError) as e:
        raise HTTPException(status_code=403, detail="Du er ikke tilknyttet den bedrift.") from e
    db.commit()
    from markregister.db import use_farm

    use_farm(
        db, m.bedrift_id, request.state.user.id
    )  # the audit line belongs to the farm switched to
    auth.audit(db, request, "bedrift_skiftet", request.state.user.id, {"bedrift_id": m.bedrift_id})
    db.commit()
    return RedirectResponse("/bedrift", status_code=303)
