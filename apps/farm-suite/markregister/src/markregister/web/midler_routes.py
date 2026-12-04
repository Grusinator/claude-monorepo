"""The page "Andre midler": lime, compost, soil improvers and the like, with stock."""

from datetime import date
from decimal import InvalidOperation
from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from markregister import auth, goedning, inputs, marker, midler
from markregister.db import get_session
from markregister.models import Input, Lagerpost
from markregister.web import aar_valg
from markregister.web.goedning_routes import danish_number

router = APIRouter()
DbDep = Annotated[Session, Depends(get_session)]
Text = Annotated[str, Form()]


def _page(request, db, saeson=None, error=None, status=200, message=None):
    years = marker.years_with_fields(db)
    year = saeson or aar_valg.pick(request, years, years[0] if years else marker.default_year())
    return auth.page(
        request,
        "midler.html",
        {
            "saeson": year,
            "years": sorted(set(years) | {year}, reverse=True),
            "rows": goedning.stock(db, year, midler.TYPES),
            "movements": goedning.movements(db, types=midler.TYPES),
            "kinds": goedning.KIND_LABELS,
            "types": midler.TYPE_LABELS,
            "units": midler.UNIT_LABELS,
            "today": date.today().isoformat(),
            "content": midler.content_text,
            "error": error,
            "message": message,
        },
        status,
    )


@router.get("/midler", response_class=HTMLResponse)
def page(request: Request, db: DbDep, saeson: int | None = None, besked: str | None = None):
    return _page(request, db, saeson, message=besked)


@router.post("/midler/typer", response_class=HTMLResponse)
def create_type(
    request: Request,
    db: DbDep,
    type: Text = "kalk",
    navn: Text = "",
    enhed: Text = "",
    koncentration: Text = "",
    af: Text = "",
    vaegt: Text = "",
    beskrivelse: Text = "",
):
    try:
        form = midler.parse_form(type, navn, enhed, koncentration, af, vaegt, beskrivelse)
        item = midler.create(db, form)
    except midler.ProductError as e:
        db.rollback()
        return _page(request, db, error=str(e), status=422)
    auth.audit(
        db,
        request,
        "input_oprettet",
        request.state.user.id,
        {
            "input_id": item.id,
            "type": item.type,
            "navn": item.navn,
            "indhold": midler.content_text(item),
        },
    )
    db.commit()
    return RedirectResponse(f"/midler?besked={item.navn} er tilføjet.", status_code=303)


@router.post("/midler/typer/{input_id}/fjern")
def remove_type(request: Request, db: DbDep, input_id: int):
    item = db.get(Input, input_id)
    if item is None or item.type not in midler.TYPES:
        raise HTTPException(status_code=404)
    result = inputs.remove(db, item)
    auth.audit(
        db,
        request,
        "input_fjernet",
        request.state.user.id,
        {"input_id": input_id, "resultat": result},
    )
    db.commit()
    note = (
        " Det er brugt eller har lagerposter og er derfor arkiveret."
        if result == "arkiveret"
        else ""
    )
    return RedirectResponse(f"/midler?besked={item.navn} er fjernet.{note}", status_code=303)


@router.post("/midler/lager", response_class=HTMLResponse)
def add_movement(
    request: Request,
    db: DbDep,
    input_id: Text = "",
    art: Text = "koeb",
    dato: Text = "",
    maengde: Text = "",
    note: Text = "",
):
    try:
        try:
            day = date.fromisoformat(dato)
            amount = danish_number(maengde)
            item = db.get(Input, int(input_id))
        except (ValueError, InvalidOperation) as e:
            raise goedning.FertiliserError("Udfyld middel, dato og mængde (et tal).") from e
        if item is None or item.type not in midler.TYPES:
            raise goedning.FertiliserError("Vælg et middel fra listen.")
        post = goedning.register(
            db,
            item.id,
            day,
            art,
            amount,
            " ".join(note.split())[:500] or None,
            request.state.user.id,
        )
    except goedning.FertiliserError as e:
        db.rollback()
        return _page(request, db, error=str(e), status=422)
    auth.audit(
        db,
        request,
        "lager_registreret",
        request.state.user.id,
        {"lagerpost": post.id, "input": item.navn, "art": post.art, "maengde": str(post.maengde)},
    )
    db.commit()
    return RedirectResponse(f"/midler?besked={item.navn}: lageret er opdateret.", status_code=303)


@router.post("/midler/lager/{post_id}/slet")
def delete_movement(request: Request, db: DbDep, post_id: int):
    post = db.get(Lagerpost, post_id)
    if post is None or db.get(Input, post.input_id).type not in midler.TYPES:
        raise HTTPException(status_code=404)
    goedning.delete_movement(db, post_id)
    auth.audit(
        db,
        request,
        "lager_slettet",
        request.state.user.id,
        None,
        {
            "lagerpost": post_id,
            "input_id": post.input_id,
            "art": post.art,
            "maengde": str(post.maengde),
        },
    )
    db.commit()
    return RedirectResponse("/midler?besked=Lagerposten er slettet.", status_code=303)
