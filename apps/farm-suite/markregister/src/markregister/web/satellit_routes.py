"""Satellite data per field (V7): fetching from Copernicus in the background, the field's satellite
page (map, days, graphs, saved points) and the data behind it."""

import json
import logging
from datetime import date
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from markregister import auth, marker, satellit
from markregister.config import get_settings
from markregister.db import get_engine, get_session, use_farm
from markregister.models import Bedrift, Mark, MarkVersion

router = APIRouter()
DbDep = Annotated[Session, Depends(get_session)]
log = logging.getLogger(__name__)


def _fetch(engine: Engine, farm_id: int, user_id: int, adapter) -> None:
    """The run itself, after the answer has gone: its own session in the user's farm."""
    with Session(engine, expire_on_commit=False) as db:
        use_farm(db, farm_id, user_id)
        try:
            r = satellit.refresh(db, db.get(Bedrift, farm_id), adapter=adapter)
            db.commit()
            log.info("satellite: %s pictures, %s errors", r.billeder, len(r.fejl))
        except Exception:
            db.rollback()
            log.exception("satellite fetch failed")


@router.post("/bedrift/satellit/hent")
def fetch(
    request: Request,
    db: DbDep,
    background: BackgroundTasks,
    engine: Annotated[Engine, Depends(get_engine)],
    saeson: int | None = None,
):
    back = f"/bedrift/markdata?saeson={saeson}" if saeson else "/bedrift/markdata?"
    try:
        adapter = satellit.make_adapter(get_settings())
    except satellit.NotConfigured as e:
        return RedirectResponse(f"{back}&fejl={e}", status_code=303)
    if satellit.running(db):
        return RedirectResponse(f"{back}&besked=Satellitdata hentes allerede.", status_code=303)
    farm = marker.default_farm(db)
    user_id = request.state.user.id
    auth.audit(db, request, "satellit_hentes", user_id, {})
    db.commit()
    background.add_task(_fetch, engine, farm.id, user_id, adapter)
    return RedirectResponse(
        f"{back}&besked=Satellitdata hentes i baggrunden. Første gang tager det op til en halv "
        "time; status står her.",
        status_code=303,
    )


def _mark(db: Session, mark_id: int) -> Mark:
    mark = db.get(Mark, mark_id)
    if mark is None:
        raise HTTPException(status_code=404, detail="Marken findes ikke.")
    return mark


def _season(db: Session, mark_id: int, saeson: int | None) -> int:
    if saeson:
        return saeson
    years = db.scalars(
        select(MarkVersion.saeson)
        .where(MarkVersion.mark_id == mark_id)
        .order_by(MarkVersion.saeson.desc())
    ).all()
    today = date.today().year
    return next((y for y in years if y <= today), years[0] if years else today)


def _indeks(indeks: str) -> str:
    return indeks if indeks in satellit.INDICES else "ndvi"


def _lag(indeks: str) -> str:
    """A layer on the map: an index or a colour picture (V7b)."""
    return indeks if indeks in satellit.COLOURS else _indeks(indeks)


def _lag_valg() -> list[tuple[str, str]]:
    return [(k, i.navn) for k, i in satellit.INDICES.items()] + [
        (k, c[0]) for k, c in satellit.COLOURS.items()
    ]


# --- the whole farm (V7b); before the field routes, whose {mark_id} would take "bedrift" ---------


@router.get("/bedrift/satellit", response_class=HTMLResponse)
def farm_page(request: Request, db: DbDep, saeson: int | None = None, lag: str = "ndvi"):
    year = saeson or date.today().year
    fields = satellit.farm_outlines(db, year)
    names = {m.id: m for m in db.scalars(select(Mark).where(Mark.id.in_([i for i, _ in fields])))}
    outlines = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "geometry": marker.to_wgs84_geojson(g),
                "properties": {
                    "navn": f"{names[i].marknr} {names[i].navn or ''}".strip(),
                    "url": f"/marker/{i}/satellit?saeson={year}",
                },
            }
            for i, g in fields
        ],
    }
    return auth.page(request, "bedrift_satellit.html", {
        "saeson": year,
        "lag": _lag(lag),
        "lag_valg": _lag_valg(),
        "marker": [(names[i], f"/marker/{i}/satellit?saeson={year}") for i, _ in fields],
        "layers": json.dumps(get_settings().map_layers()),
        "outline": json.dumps(outlines),
        "attribution": satellit.ATTRIBUTION.format(year=year),
        "sidste": satellit.last_run(db),
    })  # fmt: skip


@router.get("/api/satellit/bedrift/dage")
def farm_days(db: DbDep, saeson: int | None = None, indeks: str = "ndvi"):
    return satellit.farm_days(db, saeson or date.today().year, _lag(indeks))


@router.get("/satellit/bedrift/billede/{dato}.png")
def farm_picture(db: DbDep, dato: date, saeson: int | None = None, indeks: str = "ndvi"):
    png = satellit.farm_picture(db, saeson or dato.year, dato, _lag(indeks))
    if png is None:
        raise HTTPException(status_code=404, detail="Intet billede den dag.")
    return Response(png, media_type="image/png", headers={"Cache-Control": "private, max-age=3600"})


@router.get("/marker/{mark_id}/satellit", response_class=HTMLResponse)
def page(
    request: Request,
    db: DbDep,
    mark_id: int,
    saeson: int | None = None,
    indeks: str = "ndvi",
    daekning: int = 50,
    fra: date | None = None,
    til: date | None = None,
    fejl: str | None = None,
):
    mark = _mark(db, mark_id)
    year = _season(db, mark_id, saeson)
    indeks = _indeks(indeks)
    daekning = min(max(daekning, 0), 100)
    geom = satellit.field_geom(db, mark_id, year)
    series = satellit.field_series(db, mark_id, year, indeks) if geom is not None else []
    earlier = {
        y: satellit.field_series(db, mark_id, y, indeks)
        for y in satellit.earlier_seasons(db, mark_id, year, indeks)
    }
    sammenlign = None
    if fra and til:
        m1, m2, n = satellit.compare(db, mark_id, fra, til, indeks)
        sammenlign = {"fra": fra, "til": til, "m1": m1, "m2": m2, "n": n}
    outline = marker.to_wgs84_geojson(geom) if geom is not None else None
    return auth.page(request, "satellit.html", {
        "mark": mark,
        "saeson": year,
        "indeks": indeks,
        "ix": satellit.INDICES[indeks],
        "indices": satellit.INDICES,
        "lag_valg": _lag_valg(),
        "daekning": daekning,
        "har_graense": geom is not None,
        "for_lille": geom is not None and satellit.too_small(db, mark_id, year),
        "serie": list(reversed(series)),
        "graf": satellit.chart(series, year, indeks, daekning / 100, earlier),
        "sammenlign": sammenlign,
        "punkter": satellit.points(db, mark_id),
        "attribution": satellit.ATTRIBUTION.format(year=year),
        "layers": json.dumps(get_settings().map_layers()),
        "outline": json.dumps(outline),
        "points_json": json.dumps(satellit.points(db, mark_id)),
        "sidste": satellit.last_run(db),
        "error": fejl,
    })  # fmt: skip


@router.get("/api/satellit/{mark_id}/dage")
def days(db: DbDep, mark_id: int, saeson: int | None = None, indeks: str = "ndvi"):
    _mark(db, mark_id)
    return satellit.days(db, mark_id, _season(db, mark_id, saeson), _lag(indeks))


@router.get("/api/satellit/{mark_id}/punkt")
def point(db: DbDep, mark_id: int, lat: float, lon: float, indeks: str = "ndvi"):
    _mark(db, mark_id)
    x, y = satellit.from_wgs84(lat, lon)
    s = satellit.point_series(db, mark_id, x, y, _indeks(indeks))
    return {"serie": [{"dato": d.isoformat(), "v": round(v, 4)} for d, v in s]}


@router.get("/satellit/{mark_id}/billede/{dato}.png")
def picture(db: DbDep, mark_id: int, dato: date, indeks: str = "ndvi"):
    _mark(db, mark_id)
    png = satellit.picture(db, mark_id, dato, _lag(indeks))
    if png is None:
        raise HTTPException(status_code=404, detail="Intet billede den dag.")
    return Response(png, media_type="image/png", headers={"Cache-Control": "private, max-age=3600"})


@router.post("/marker/{mark_id}/satellit/punkter")
def add_point(
    request: Request,
    db: DbDep,
    mark_id: int,
    navn: Annotated[str, Form()] = "",
    lat: Annotated[float | None, Form()] = None,
    lon: Annotated[float | None, Form()] = None,
    saeson: int | None = None,
):
    back = f"/marker/{mark_id}/satellit?saeson={_season(db, mark_id, saeson)}"
    if lat is None or lon is None:
        return RedirectResponse(f"{back}&fejl=Klik på kortet først.", status_code=303)
    try:
        p = satellit.add_point(db, mark_id, navn, lat, lon)
    except satellit.SatelliteError as e:
        db.rollback()
        return RedirectResponse(f"{back}&fejl={e}", status_code=303)
    auth.audit(db, request, "satellitpunkt_gemt", request.state.user.id, {"punkt": p.id})
    db.commit()
    return RedirectResponse(back, status_code=303)


@router.post("/marker/{mark_id}/satellit/punkter/{punkt_id}/slet")
def delete_point(
    request: Request, db: DbDep, mark_id: int, punkt_id: int, saeson: int | None = None
):
    satellit.delete_point(db, mark_id, punkt_id)
    auth.audit(db, request, "satellitpunkt_slettet", request.state.user.id, {"punkt": punkt_id})
    db.commit()
    return RedirectResponse(
        f"/marker/{mark_id}/satellit?saeson={_season(db, mark_id, saeson)}", status_code=303
    )
