"""Notes from a field walk (D7): a page to write one (text, photo, position) and the list; and the
camera (D9): its page, which also opens without a connection, and where the phone sends notes."""

from datetime import date
from typing import Annotated
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from markregister import auth, marker, notater
from markregister.adapters import plantnet
from markregister.config import get_settings
from markregister.db import get_session
from markregister.models import Notat, NotatFoto
from markregister.web import aar_valg

router = APIRouter()
DbDep = Annotated[Session, Depends(get_session)]


def _year(request: Request, db: Session, aar: int | None) -> int:
    years = marker.years_with_fields(db)
    return aar or aar_valg.pick(request, years, years[0] if years else marker.default_year())


def _jpeg(data: bytes | None) -> Response:
    if data is None:
        raise HTTPException(404, "Intet foto.")
    return Response(
        data, media_type="image/jpeg", headers={"cache-control": "private, max-age=86400"}
    )


def _uuid(name: str | None) -> UUID:
    try:
        return UUID(name or "")
    except ValueError as e:
        raise notater.NoteError("Billedet mangler sit id.") from e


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
        "topics": notater.TOPICS,
        "today": date.today(),
        "message": besked,
        "error": fejl,
        "lat": lat,
        "lon": lon,
        "sted": sted,
        "plantnet": bool(get_settings().plantnet_api_key),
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
    emne: Annotated[str, Form()] = "",
):
    data = await foto.read(notater.MAX_PHOTO_BYTES + 1) if foto and foto.filename else None
    try:
        note = notater.add(
            db, aar, tekst, dato, _num(lat), _num(lon), data or None, request.state.user.id, emne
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


@router.post("/notater/{note_id}/ret")
def change(
    request: Request,
    db: DbDep,
    note_id: int,
    aar: Annotated[int, Form()],
    tekst: Annotated[str, Form()] = "",
    emne: Annotated[str, Form()] = "",
):
    if db.get(Notat, note_id) is None:
        raise HTTPException(404, "Notatet findes ikke.")
    try:
        before, after = notater.change(db, note_id, tekst, emne)
    except notater.NoteError as e:
        db.rollback()
        return RedirectResponse(f"/notater?aar={aar}&fejl={quote(str(e))}", 303)
    auth.audit(
        db, request, "notat_rettet", request.state.user.id, {"notat": note_id, **after}, before
    )
    db.commit()
    return RedirectResponse(f"/notater?aar={aar}&besked={quote('Notatet er rettet.')}", 303)


@router.post("/notater/{note_id}/slet")
def remove(request: Request, db: DbDep, note_id: int, aar: Annotated[int, Form()]):
    try:
        notater.delete(db, note_id)
    except notater.NoteError as e:
        raise HTTPException(404, str(e)) from e
    auth.audit(db, request, "notat_slettet", request.state.user.id, {"notat": note_id})
    db.commit()
    return RedirectResponse(f"/notater?aar={aar}&besked={quote('Notatet er slettet.')}", 303)


@router.post("/notater/{note_id}/plante")
def ask_plant(request: Request, db: DbDep, note_id: int, aar: Annotated[int, Form()]):
    """D10: ask Pl@ntNet which plant is on the note's photos."""
    key = get_settings().plantnet_api_key
    if not key:
        raise HTTPException(404, "Plantegenkendelse er ikke sat op.")
    try:
        left = notater.ask_plant(db, note_id, key)
    except (notater.NoteError, plantnet.PlantNetError) as e:
        db.rollback()
        return RedirectResponse(f"/notater?aar={aar}&fejl={quote(str(e))}#notat-{note_id}", 303)
    auth.audit(db, request, "notat_plante", request.state.user.id, {"notat": note_id})
    db.commit()
    msg = "Pl@ntNet har svaret." + (f" {left} opslag tilbage i dag." if left is not None else "")
    return RedirectResponse(f"/notater?aar={aar}&besked={quote(msg)}#notat-{note_id}", 303)


@router.get("/notater/{note_id}/foto")
def photo(db: DbDep, note_id: int) -> Response:
    """The note's first photo (the map's popup)."""
    note = db.get(Notat, note_id)
    return _jpeg(note.foto if note else None)


@router.get("/notater/foto/{photo_id}")
def one_photo(db: DbDep, photo_id: int) -> Response:
    found = db.get(NotatFoto, photo_id)
    return _jpeg(found.billede if found else None)


# --- the camera ---


@router.get("/kamera", response_class=HTMLResponse)
def camera(request: Request):
    """Holds no farm data: the service worker keeps a copy for use without a connection."""
    return auth.page(
        request, "kamera.html", {"topics": notater.TOPICS, "max_photos": notater.MAX_PHOTOS}
    )


@router.post("/api/notater")
async def receive(
    request: Request,
    db: DbDep,
    klient_uuid: Annotated[UUID, Form()],
    bedrift_id: Annotated[int, Form()],
    aar: Annotated[int, Form(ge=2000, le=2100)],
    dato: Annotated[date, Form()],
    lat: Annotated[float | None, Form()] = None,
    lon: Annotated[float | None, Form()] = None,
    tekst: Annotated[str, Form()] = "",
    emne: Annotated[str, Form()] = "",
    fotos: Annotated[list[UploadFile] | None, File()] = None,
) -> JSONResponse:
    """A note from the phone's queue. The photos' file names are the phone's ids for them."""
    farm = request.state.farm
    if farm is None or farm.bedrift_id != bedrift_id:
        raise HTTPException(409, "Billedet er taget på en anden bedrift.")
    fotos = fotos or []
    if len(fotos) > notater.MAX_PHOTOS:
        raise HTTPException(422, f"Et notat kan have højst {notater.MAX_PHOTOS} billeder.")
    try:
        photos = [(_uuid(f.filename), await f.read(notater.MAX_PHOTO_BYTES + 1)) for f in fotos]
        user_id = request.state.user.id
        note, new = notater.receive(
            db, klient_uuid, photos, aar, dato, lat, lon, tekst, emne, user_id
        )
    except notater.NoteError as e:
        db.rollback()
        raise HTTPException(422, str(e)) from e
    except IntegrityError as e:  # the same note from two open pages at once
        db.rollback()
        raise HTTPException(503, "Prøv igen.") from e
    note_id = note.id
    if new:
        auth.audit(db, request, "notat_oprettet", user_id, {"notat": note_id})
    db.commit()
    place = next((n.sted for n in notater.notes(db, note.saeson) if n.id == note_id), "")
    return JSONResponse({"id": note_id, "sted": place})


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
