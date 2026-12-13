"""The farm's overview (fields per season on a map) and the field-year editor (markår)."""

import json
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from sqlalchemy.orm import Session

from markregister import (
    auth,
    display,
    ejendom,
    hydranter,
    jordproever,
    kortfarver,
    kortlag,
    markaar,
    marker,
)
from markregister.adapters import datafordeler
from markregister.config import get_settings
from markregister.db import get_session
from markregister.web import aar_valg

router = APIRouter()
DbDep = Annotated[Session, Depends(get_session)]


def _map_ctx(db: Session) -> dict:
    return {
        "layers": json.dumps(get_settings().map_layers()),
        "view": json.dumps(ejendom.map_view(db)),
        "colours": json.dumps({g: c for g, (_, c) in display.CROP_GROUPS.items()}),
    }


@router.get("/bedrift", response_class=HTMLResponse)
def overview(request: Request, db: DbDep, aar: int | None = None, besked: str | None = None):
    years = markaar.seasons(db)
    year = aar if aar in years else aar_valg.pick(request, years, years[0] if years else None)
    rows = marker.fields_for_year(db, year) if year else []
    return auth.page(
        request,
        "bedrift.html",
        {
            "aar": year,
            "years": years,
            "antal": len(rows),
            "rows": rows,
            "group_colours": {g: c for g, (_, c) in display.CROP_GROUPS.items()},
            "areal": sum(r.areal_ha for r in rows),
            "message": besked,
            "jordproever": json.dumps(jordproever.points_geojson(db)),
            "hydranter": json.dumps(hydranter.geojson(db)),
            "farv_valg": kortfarver.CHOICES,
            "lag": json.dumps(_layers(), ensure_ascii=False),
            **_map_ctx(db),
        },
    )


def _layers() -> list[dict]:
    """The overview map's layers, switched on and off (U9a); all off to begin with."""
    out = []
    if get_settings().datafordeler_api_key:
        out.append(
            {"key": "skygge", "navn": "Hældning (skyggekort)", "fliser": "/kort/skygge/{z}/{x}/{y}"}
        )
        out.append(
            {
                "key": "lavninger",
                "navn": "Lavninger (bluespots)",
                "url": "/api/kort/lag/lavninger",
                "billede": True,
            }
        )
    out += [
        {"key": "retention", "navn": "Kvælstofretention", "url": "/api/kort/lag/retention"},
        {"key": "udledning", "navn": "Udledningsgrænser 2027", "url": "/api/kort/lag/udledning"},
        {"key": "spor", "navn": "Kørte spor", "url": "/api/kort/lag/spor"},
        {"key": "live", "navn": "Live position", "url": "/api/kort/live"},
    ]
    return out


@router.get("/api/kort/lag/{navn}")
def map_layer(db: DbDep, navn: str, saeson: int | None = None):
    if navn == "spor":
        return kortlag.tracks(db, saeson or date.today().year)
    if navn == "lavninger":
        try:
            return kortlag.hollows(db) or {"bounds": None}
        except kortlag.LayerError as e:
            raise HTTPException(status_code=502, detail=str(e)) from e
    if navn not in kortlag.REGULATION:
        raise HTTPException(status_code=404, detail="Ukendt lag.")
    try:
        return kortlag.regulation(db, navn)
    except kortlag.LayerError as e:
        raise HTTPException(status_code=502, detail=str(e)) from e


@router.get("/kort/lavninger.png")
def hollows_picture(db: DbDep):
    try:
        png = kortlag.hollows_png(db)
    except kortlag.LayerError as e:
        raise HTTPException(status_code=502, detail=str(e)) from e
    if png is None:
        raise HTTPException(status_code=404, detail="Ingen marker.")
    return Response(png, media_type="image/png", headers={"Cache-Control": "private, max-age=3600"})


@router.get("/api/kort/live")
def live_positions(db: DbDep):
    return {"positioner": kortlag.live(db)}


@router.get("/api/kort/farver")
def map_colours(db: DbDep, saeson: int, efter: str):
    """U9a: the fields' colours and legend for "Farv efter" on the overview map."""
    try:
        return kortfarver.colour_by(db, saeson, efter)
    except kortfarver.ColourError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e


@router.get("/bedrift/markaar/ny", response_class=HTMLResponse)
def new_year(request: Request, db: DbDep):
    choices = markaar.new_year_choices(db)
    return auth.page(
        request,
        "markaar_ny.html",
        {
            "choices": choices,
            "sources": markaar.source_years(),
            "seasons": sorted(markaar.seasons(db), reverse=True),
        },
    )


@router.get("/bedrift/markaar/ny/start")
def new_year_start(aar: int, kilde: int | None = None):
    target = f"/bedrift/markaar/{aar}" + (f"?kilde={kilde}" if kilde else "")
    return RedirectResponse(target, status_code=303)


@router.get("/bedrift/markaar/{aar}", response_class=HTMLResponse)
def editor(request: Request, db: DbDep, aar: int, kilde: int | None = None):
    sources = markaar.source_years()
    if not sources[-1] <= aar <= sources[0] + 1:  # back to 2008, and next year
        return RedirectResponse("/bedrift", status_code=303)
    source = kilde if kilde in sources else markaar.default_source(aar)
    farm = marker.default_farm(db)
    return auth.page(
        request,
        "markaar.html",
        {
            "aar": aar,
            "kilde": source,
            "sources": sources,
            "exists": aar in markaar.seasons(db),
            "cvr": farm.cvr or "",
            **_map_ctx(db),
        },
    )


@router.get("/api/markaar/{aar}/kandidater")
def candidates(
    db: DbDep,
    aar: int,
    kilde: int,
    bbox: Annotated[str | None, Query(max_length=100)] = None,
    cvr: Annotated[str | None, Query(max_length=12)] = None,
):
    if kilde not in markaar.source_years():
        return JSONResponse({"detail": "Ukendt år."}, status_code=422)
    try:
        if cvr:
            geo = markaar.candidates_for_cvr(db, aar, kilde, cvr)
        else:
            try:
                w, s, e, n = (float(v) for v in (bbox or "").split(","))
            except ValueError:
                return JSONResponse({"detail": "Angiv bbox=vest,syd,øst,nord."}, status_code=422)
            geo = markaar.candidates_in_box(db, aar, kilde, (w, s, e, n))
    except markaar.FieldYearError as e:
        db.rollback()
        return JSONResponse({"detail": str(e)}, status_code=422)
    db.commit()  # the cache of reported fields
    return geo


@router.post("/api/markaar/{aar}/gem")
def save(request: Request, db: DbDep, aar: int, body: Annotated[dict, Body()]):
    try:
        add = [int(i) for i in body.get("tilfoej", [])]
        remove = [int(i) for i in body.get("fjern", [])]
    except (TypeError, ValueError):
        return JSONResponse({"detail": "Ugyldigt valg."}, status_code=422)
    result = markaar.save(db, aar, add, remove)
    if result.tilfoejet or result.fjernet:
        auth.audit(
            db,
            request,
            "markaar_gemt",
            request.state.user.id,
            {"aar": aar, "tilfoejet": result.tilfoejet, "fjernet": result.fjernet},
        )
    db.commit()
    return {
        "tilfoejet": result.tilfoejet,
        "fjernet": result.fjernet,
        "sprunget_over": result.sprunget_over,
        "fejl": result.fejl,
        "advarsler": result.advarsler,
    }


@router.get("/api/adresser/{address_id}")
def address_point(address_id: str):
    """Where an address is (WGS84), to move the map there. Nothing is saved."""
    key = get_settings().datafordeler_api_key
    if not key:
        return JSONResponse(
            {"detail": "Der er ingen API-nøgle til Datafordeleren."}, status_code=502
        )
    try:
        found = datafordeler.address_by_id(address_id, key)
    except ValueError as e:
        return JSONResponse({"detail": str(e)}, status_code=422)
    except datafordeler.DatafordelerError:
        return JSONResponse({"detail": "Adressen kunne ikke hentes."}, status_code=502)
    if found is None:
        return JSONResponse({"detail": "Adressen findes ikke."}, status_code=404)
    a, (x, y) = found
    from pyproj import Transformer

    lon, lat = Transformer.from_crs(25832, 4326, always_xy=True).transform(x, y)
    return {"betegnelse": a.betegnelse, "lat": lat, "lon": lon}
