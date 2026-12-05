"""Notes from a field walk (D7): a page to write one (text, photo, position) and the list."""

from datetime import date
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from sqlalchemy.orm import Session

from markregister import auth, marker, notater
from markregister.db import get_session
from markregister.models import Notat
from markregister.web import aar_valg

router = APIRouter()
DbDep = Annotated[Session, Depends(get_session)]


def _year(request: Request, db: Session, aar: int | None) -> int:
    years = marker.years_with_fields(db)
    return aar or aar_valg.pick(request, years, years[0] if years else marker.default_year())


def _num(text: str) -> float | None:
    text = (text or "").strip().replace(",", ".")
    return float(text) if text else None


@router.get("/notater", response_class=HTMLResponse)
def page(
    request: Request,
    db: DbDep,
    aar: int | None = None,
    mark: int | None = None,
    besked: str | None = None,
    fejl: str | None = None,
    lat: float | None = None,
    lon: float | None = None,
):
    year = _year(request, db, aar)
    sted = None  # "Notat her" from the map (O2): the tapped point instead of the phone's position
    if lat is not None and lon is not None:
        try:
            found = notater.area_at(db, year, notater.point_from_wgs84(lat, lon))
        except notater.NoteError:
            lat = lon = None
        else:
            sted = (found.navn or f"Mark {found.marknr}") if found else "uden for markerne"

    return auth.page(request, "notater.html", {
        "aar": year,
        "notes": notater.notes(db, year, mark),
        "mark": mark,
        "today": date.today(),
        "message": besked,
        "error": fejl,
        "lat": lat,
        "lon": lon,
        "sted": sted,
    })  # fmt: skip


@router.post("/notater")
async def create(
    request: Request,
    db: DbDep,
    aar: Annotated[int, Form()],
    tekst: Annotated[str, Form()] = "",
    dato: Annotated[date | None, Form()] = None,
    lat: Annotated[str, Form()] = "",
    lon: Annotated[str, Form()] = "",
    foto: Annotated[UploadFile | None, File()] = None,
):
    data = await foto.read(notater.MAX_PHOTO_BYTES + 1) if foto and foto.filename else None
    try:
        note = notater.add(
            db, aar, tekst, dato, _num(lat), _num(lon), data or None, request.state.user.id
        )
    except (notater.NoteError, ValueError) as e:
        db.rollback()
        return RedirectResponse(f"/notater?aar={aar}&fejl={quote(str(e))}", 303)
    auth.audit(db, request, "notat_oprettet", request.state.user.id, {"notat": note.id})
    db.commit()
    where = "uden område"
    if note.mark_id:
        where = next((n.sted for n in notater.notes(db, aar) if n.id == note.id), where)
    return RedirectResponse(
        f"/notater?aar={aar}&besked={quote('Notatet er gemt (' + where + ').')}", 303
    )


@router.post("/notater/{note_id}/slet")
def remove(request: Request, db: DbDep, note_id: int, aar: Annotated[int, Form()]):
    try:
        notater.delete(db, note_id)
    except notater.NoteError as e:
        raise HTTPException(404, str(e)) from e
    auth.audit(db, request, "notat_slettet", request.state.user.id, {"notat": note_id})
    db.commit()
    return RedirectResponse(f"/notater?aar={aar}&besked={quote('Notatet er slettet.')}", 303)


@router.get("/notater/{note_id}/foto")
def photo(db: DbDep, note_id: int) -> Response:
    note = db.get(Notat, note_id)
    if note is None or note.foto is None:
        raise HTTPException(404, "Intet foto.")
    return Response(
        note.foto, media_type="image/jpeg", headers={"cache-control": "private, max-age=86400"}
    )


@router.get("/api/notater")
def notes_geojson(db: DbDep, saeson: int) -> JSONResponse:
    return JSONResponse(notater.geojson(db, saeson))


@router.get("/api/her")
def here(db: DbDep, saeson: int, lat: float, lon: float) -> JSONResponse:
    """D8: the season's area at the phone's position, for "Her" in the planning page."""
    try:
        found = notater.area_at(db, saeson, notater.point_from_wgs84(lat, lon))
    except notater.NoteError as e:
        return JSONResponse({"fejl": str(e)}, status_code=422)
    if found is None:
        return JSONResponse({"fejl": "Du står ikke i nogen af sæsonens marker."}, status_code=404)
    return JSONResponse(
        {
            "omraade_id": found.omraade_id,
            "mark_id": found.mark_id,
            "marknr": found.marknr,
            "navn": found.navn or f"Mark {found.marknr}",
        }
    )
