"""Irrigation need (V24): the water balance per field, DMI's grid, registering irrigation."""

from datetime import date
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister import auth, marker, vanding, vandingsplan, vejr
from markregister.db import get_session
from markregister.models import Mark, MarkVersion
from markregister.web import aar_valg

router = APIRouter()
DbDep = Annotated[Session, Depends(get_session)]


def _back(saeson: int, key: str, text: str) -> RedirectResponse:
    return RedirectResponse(f"/bedrift/vanding?saeson={saeson}&{key}={quote(text)}", 303)


@router.get("/bedrift/vanding", response_class=HTMLResponse)
def page(
    request: Request,
    db: DbDep,
    saeson: int | None = None,
    besked: str | None = None,
    fejl: str | None = None,
):
    years = marker.years_with_fields(db)
    year = saeson or aar_valg.pick(request, years, years[0] if years else marker.default_year())
    today = date.today()
    start, stop = vanding.window(year)
    running = start <= today <= stop
    overview = vanding.balance(db, year, today, vejr.forecast(db) if running else None)
    fields = db.execute(
        select(Mark.id, Mark.marknr, Mark.navn)
        .join(MarkVersion, MarkVersion.mark_id == Mark.id)
        .where(MarkVersion.saeson == year)
        .order_by(Mark.marknr)
    ).all()
    return auth.page(request, "vanding.html", {
        "saeson": year,
        "overview": overview,
        "charts": {f.mark_id: vanding.chart(f, start, stop) for f in overview.marker},
        "fields": fields,
        "running": running,
        "today": today,
        "message": besked,
        "error": fejl,
    })  # fmt: skip


@router.post("/bedrift/vanding/hent")
def fetch(request: Request, db: DbDep, saeson: Annotated[int, Form()]):
    try:
        n = vanding.refresh(db, saeson)
    except (vanding.WaterError, vejr.WeatherError) as e:
        db.rollback()
        return _back(saeson, "fejl", str(e))
    # P17: the irrigation plan follows the new weather
    r = vandingsplan.sync(db, saeson, request.state.user.id, forecast=vejr.forecast(db))
    auth.audit(db, request, "vanding_vejr_hentet", request.state.user.id,
               {"vaerdier": n, "flyttet": r.flyttet, "oprettet": r.oprettet})  # fmt: skip
    db.commit()
    return _back(
        saeson, "besked",
        f"{n} værdier fra DMI er hentet. Vandingsplanen: {r.oprettet} nye, {r.flyttet} flyttet, "
        f"{r.fjernet} fjernet.",
    )  # fmt: skip


@router.post("/bedrift/vanding/registrer")
def register(
    request: Request,
    db: DbDep,
    saeson: Annotated[int, Form()],
    mark_id: Annotated[int, Form()],
    dato: Annotated[date, Form()],
    mm: Annotated[str, Form()],
    note: Annotated[str, Form()] = "",
):
    try:
        row = vanding.add(db, mark_id, dato, mm, note)
    except vanding.WaterError as e:
        db.rollback()
        return _back(saeson, "fejl", str(e))
    auth.audit(db, request, "vanding_registreret", request.state.user.id, {
        "mark_id": mark_id, "dato": dato.isoformat(), "mm": str(row.mm),
    })  # fmt: skip
    db.commit()
    return _back(saeson, "besked", f"{row.mm} mm den {dato.strftime('%d.%m.%Y')} er registreret.")


@router.post("/bedrift/vanding/{vanding_id}/slet")
def remove(request: Request, db: DbDep, vanding_id: int, saeson: Annotated[int, Form()]):
    try:
        row = vanding.delete(db, vanding_id)
    except vanding.WaterError as e:
        db.rollback()
        return _back(saeson, "fejl", str(e))
    auth.audit(db, request, "vanding_slettet", request.state.user.id, {
        "mark_id": row.mark_id, "dato": row.dato.isoformat(), "mm": str(row.mm),
    })  # fmt: skip
    db.commit()
    return _back(saeson, "besked", "Vandingen er slettet.")
