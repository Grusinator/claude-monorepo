"""Drift: the page for the field. Start planned work, record the GPS track, save it as done."""

import json
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Body, Depends, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from sqlalchemy.orm import Session

from markregister import (
    aktiviteter,
    auth,
    drift,
    ejendom,
    marker,
    maskiner,
    notater,
    omraader,
    plan,
    spor,
)
from markregister.config import get_settings
from markregister.db import get_session
from markregister.models import Aktivitet
from markregister.web import aar_valg

router = APIRouter()
DbDep = Annotated[Session, Depends(get_session)]


def _error(message: str, status: int = 422) -> JSONResponse:
    return JSONResponse({"detail": message}, status_code=status)


@router.get("/drift", response_class=HTMLResponse)
def page(
    request: Request,
    db: DbDep,
    aar: int | None = None,
    mark: int | None = None,
    arbejde: str | None = None,
):
    years = marker.years_with_fields(db)
    if not years:
        return RedirectResponse("/bedrift", status_code=303)
    year = aar if aar in years else aar_valg.pick(request, years, years[0])
    rows = plan.planned(db, year)
    acts = {r.id: db.get(Aktivitet, r.id) for r in rows}
    widths = {i: drift.default_width(db, a) for i, a in acts.items()}
    # machines that fit each task (all, for kinds of work without a list); the planned one is chosen
    all_machines = maskiner.active(db)
    machines = {
        i: (maskiner.for_work(db, a.type) if a.type in maskiner.FOR_WORK else all_machines)
        for i, a in acts.items()
    }
    # each task's surface, in the page: the map can show it with no network (offline in the field)
    shapes = {i: marker.to_wgs84_geojson(omraader.to_shape(a.geometri)) for i, a in acts.items()}
    done = plan.done(db, year)
    today = [r for r in done if r.dato == date.today() and not r.annulleret]
    # the log of done work (U4): newest first, filtered on field and kind of work
    log = [
        r for r in done if (not mark or r.mark_id == mark) and (not arbejde or r.type == arbejde)
    ]
    fields = sorted({(r.mark_id, r.omraader.split(":")[0]) for r in done}, key=lambda f: f[1])
    kinds = sorted({(r.type, r.label) for r in done}, key=lambda k: k[1])
    return auth.page(
        request,
        "drift.html",
        {
            "aar": year,
            "years": years,
            "rows": rows,
            "widths": widths,
            "machines": machines,
            "planned_machine": {i: a.redskab_id for i, a in acts.items()},
            "shapes": json.dumps(shapes),
            "today_done": today,
            "log": log,
            "log_fields": fields,
            "log_kinds": kinds,
            "log_mark": mark,
            "log_arbejde": arbejde,
            "log_notes": [] if arbejde else notater.notes(db, year, mark),
            "today": date.today(),
            "layers": json.dumps(get_settings().map_layers()),
            "view": json.dumps(ejendom.map_view(db)),
        },
    )


@router.post("/api/spor/{klient_uuid}/punkter")
def add_points(request: Request, db: DbDep, klient_uuid: str, body: Annotated[dict, Body()]):
    """A batch of points from the phone; sent again after a network error, it is stored once."""
    try:
        aid = body.get("aktivitet_id")
        track = spor.add_points(
            db,
            klient_uuid,
            list(body.get("punkter") or []),
            aktivitet_id=int(aid) if aid else None,
            enhed=str(body.get("enhed") or "") or None,
            bruger_id=request.state.user.id,
        )
    except (spor.TrackError, ValueError) as e:
        db.rollback()
        return _error(str(e))
    db.commit()
    return {"spor": track.id}


def _width(body: dict) -> float | None:
    v = str(body.get("bredde") or "").strip().replace(",", ".")
    if not v:
        return None
    try:
        return float(v)
    except ValueError as e:
        raise drift.FieldworkError("Arbejdsbredden skal være et tal.") from e


def _machine(body: dict) -> int | None:
    v = body.get("redskab_id")
    if v in (None, ""):
        return None
    try:
        return int(v)
    except (TypeError, ValueError) as e:
        raise drift.FieldworkError("Vælg en maskine fra listen.") from e


def _numbers(p: drift.Preview) -> dict:
    return {
        "areal_ha": p.areal_ha,
        "udenfor_ha": p.udenfor_ha,
        "planlagt_ha": p.planlagt_ha,
        "bredde": p.bredde_m,
        "km": round(p.runs.km, 2),
        "koerselstid": drift.hours(p.runs.koerselstid_s),
        "arbejdstid": drift.hours(p.runs.arbejdstid_s),
        "punkter": p.runs.used,
    }


@router.post("/api/drift/arbejde/{activity_id}/daekning")
def coverage(db: DbDep, activity_id: int, body: Annotated[dict, Body()]):
    """What the track covered, with the width: shown before it is saved."""
    try:
        p = drift.preview(
            db, activity_id, str(body.get("spor") or ""), _width(body), _machine(body)
        )
    except drift.FieldworkError as e:
        return _error(str(e))
    out = _numbers(p)
    if not p.flade.is_empty:
        out["flade"] = marker.to_wgs84_geojson(p.flade)
    return out


@router.post("/api/drift/arbejde/{activity_id}/udfoer")
def carry_out(request: Request, db: DbDep, activity_id: int, body: Annotated[dict, Body()]):
    try:
        try:
            day = date.fromisoformat(str(body.get("dato") or date.today().isoformat()))
        except ValueError as e:
            raise drift.FieldworkError("Vælg en dato.") from e
        note = " ".join(str(body.get("note") or "").split())[:500] or None
        a, p = drift.carry_out(
            db,
            activity_id,
            str(body.get("spor") or ""),
            _width(body),
            day,
            note,
            request.state.user.id,
            _machine(body),
        )
    except (drift.FieldworkError, spor.TrackError) as e:
        db.rollback()
        return _error(str(e))
    auth.audit(
        db,
        request,
        "arbejde_udfoert",
        request.state.user.id,
        {"aktivitet": a.id, "spor": str(body.get("spor")), **aktiviteter._snapshot(db, a)},
    )
    db.commit()
    return {"id": a.id, **_numbers(p), "rest_ha": p.rest_ha}


@router.post("/api/spor/{klient_uuid}/kasser")
def discard(request: Request, db: DbDep, klient_uuid: str):
    try:
        track = spor.get(db, klient_uuid)
        track_id = track.id
        spor.discard(db, track)
    except spor.TrackError as e:
        db.rollback()
        return _error(str(e))
    auth.audit(db, request, "spor_kasseret", request.state.user.id, {"spor": track_id})
    db.commit()
    return {"ok": True}
