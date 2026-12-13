"""Hydrants (PO 2026-12-13): the page under Data and its small JSON API."""

import json
from typing import Annotated

from fastapi import APIRouter, Body, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from sqlalchemy.orm import Session

from markregister import auth, ejendom, hydranter, markaar
from markregister.config import get_settings
from markregister.db import get_session
from markregister.web import aar_valg

router = APIRouter()
DbDep = Annotated[Session, Depends(get_session)]


@router.get("/bedrift/hydranter", response_class=HTMLResponse)
def page(request: Request, db: DbDep, besked: str | None = None):
    years = markaar.seasons(db)
    year = aar_valg.pick(request, years, years[0] if years else None)
    return auth.page(
        request,
        "hydranter.html",
        {
            "aar": year,
            "rows": [(h, *hydranter.lon_lat(h)) for h in hydranter.all_(db)],
            "layers": json.dumps(get_settings().map_layers()),
            "view": json.dumps(ejendom.map_view(db)),
            "message": besked,
        },
    )


@router.get("/api/hydranter")
def as_geojson(db: DbDep) -> JSONResponse:
    return JSONResponse(hydranter.geojson(db), media_type="application/geo+json")


def _run(db, request, handling, fn):
    try:
        h = fn()
    except hydranter.HydrantError as e:
        db.rollback()
        raise HTTPException(status_code=422, detail=str(e)) from e
    navn = h if isinstance(h, str) else h.navn
    auth.audit(db, request, handling, request.state.user.id, {"navn": navn})
    db.commit()
    return navn


@router.post("/api/hydranter", status_code=201)
def create(request: Request, db: DbDep, payload: Annotated[dict, Body()]):
    p = payload.get
    navn = _run(db, request, "hydrant_oprettet",
                lambda: hydranter.create(db, p("navn"), p("note"), p("lon"), p("lat")))  # fmt: skip
    return {"navn": navn}


@router.put("/api/hydranter/{hydrant_id}")
def update(hydrant_id: int, request: Request, db: DbDep, payload: Annotated[dict, Body()]):
    navn = _run(db, request, "hydrant_rettet", lambda: hydranter.update(
        db, hydrant_id, payload.get("navn"), payload.get("note"),
        payload.get("lon"), payload.get("lat")))  # fmt: skip
    return {"navn": navn}


@router.delete("/api/hydranter/{hydrant_id}")
def delete(hydrant_id: int, request: Request, db: DbDep):
    navn = _run(db, request, "hydrant_slettet", lambda: hydranter.delete(db, hydrant_id))
    return {"navn": navn}
