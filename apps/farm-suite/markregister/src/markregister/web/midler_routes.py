"""The page "Andre midler": lime, compost, soil improvers and the like, with stock."""

from datetime import date
from decimal import InvalidOperation
from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from markregister import auth, goedning, inputs, midler
from markregister.db import get_session
from markregister.models import Input, Lagerpost
from markregister.web.goedning_routes import danish_number

router = APIRouter()
DbDep = Annotated[Session, Depends(get_session)]
Text = Annotated[str, Form()]


def _page(request, db, saeson=None, error=None, status=200, message=None, dialog=None):
    """The stock page (U1) with this kind's pop-up open again on an error."""
    from markregister.web import lager_routes

    return lager_routes.render(
        request, db, saeson=saeson, error=error, dialog=dialog, status=status, message=message
    )


@router.get("/midler")
def page(saeson: int | None = None):
    """The page is part of Lager now (U1)."""
    return RedirectResponse(
        "/lager" + (f"?saeson={saeson}" if saeson else "") + "#midler", status_code=303
    )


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
        return _page(request, db, error=str(e), status=422, dialog="ny-midler")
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
    return RedirectResponse(f"/lager?besked={item.navn} er tilføjet.#midler", status_code=303)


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
    return RedirectResponse(f"/lager?besked={item.navn} er fjernet.{note}#midler", status_code=303)


@router.post("/midler/lager", response_class=HTMLResponse)
def add_movement(
    request: Request,
    db: DbDep,
    input_id: Text = "",
    art: Text = "koeb",
    dato: Text = "",
    maengde: Text = "",
    note: Text = "",
    pris: Text = "",
):
    try:
        try:
            day = date.fromisoformat(dato)
            amount = danish_number(maengde)
            price = danish_number(pris) if pris.strip() else None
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
            price,
        )
    except goedning.FertiliserError as e:
        db.rollback()
        return _page(request, db, error=str(e), status=422, dialog="lager-midler")
    auth.audit(
        db,
        request,
        "lager_registreret",
        request.state.user.id,
        {"lagerpost": post.id, "input": item.navn, "art": post.art, "maengde": str(post.maengde)},
    )
    db.commit()
    return RedirectResponse(
        f"/lager?besked={item.navn}: lageret er opdateret.#midler", status_code=303
    )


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
    return RedirectResponse("/lager?besked=Lagerposten er slettet.#midler", status_code=303)
