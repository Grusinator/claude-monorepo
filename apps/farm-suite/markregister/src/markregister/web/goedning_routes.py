"""The fertiliser page: types (commercial fertiliser and manure) and stock."""

from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from markregister import auth, goedning, inputs
from markregister.db import get_session
from markregister.models import Input

router = APIRouter()


def danish_number(text: str) -> Decimal:
    """'1.500', '1.500,5', '1500,5' and '1500.5' as numbers.

    A dot followed by groups of three digits separates thousands.
    """
    import re

    t = (text or "").strip().replace(" ", "")
    if "," in t:
        t = t.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"-?\d{1,3}(\.\d{3})+", t):
        t = t.replace(".", "")
    return Decimal(t)


DbDep = Annotated[Session, Depends(get_session)]


def _page(request, db, saeson=None, error=None, status=200, message=None, dialog=None):
    """The stock page (U1) with this kind's pop-up open again on an error."""
    from markregister.web import lager_routes

    return lager_routes.render(
        request, db, saeson=saeson, error=error, dialog=dialog, status=status, message=message
    )


@router.get("/goedning")
def page(saeson: int | None = None):
    """The page is part of Lager now (U1)."""
    return RedirectResponse(
        "/lager" + (f"?saeson={saeson}" if saeson else "") + "#goedning", status_code=303
    )


@router.post("/goedning/typer", response_class=HTMLResponse)
def create_type(
    request: Request,
    db: DbDep,
    type: Annotated[str, Form()] = "goedning",
    navn: Annotated[str, Form()] = "",
    enhed: Annotated[str, Form()] = "",
    n: Annotated[str, Form()] = "",
    p: Annotated[str, Form()] = "",
    k: Annotated[str, Form()] = "",
    s: Annotated[str, Form()] = "",
    udnyttelse: Annotated[str, Form()] = "",
    husdyr_art: Annotated[str, Form()] = "",
):
    try:
        if type not in goedning.PAGE_TYPES:
            raise inputs.InputError("Vælg handelsgødning eller husdyrgødning.")
        n, p, k, s = goedning.form_values(type, n, p, k, s)
        art = husdyr_art if type == "husdyrgoedning" else ""
        item = inputs.create(
            db, inputs.parse_form(type, navn, enhed, "", n, p, k, s, udnyttelse, husdyr_art=art)
        )
    except (inputs.InputError, goedning.FertiliserError) as e:
        db.rollback()
        return _page(request, db, error=str(e), status=422, dialog="ny-goedning")
    auth.audit(
        db,
        request,
        "input_oprettet",
        request.state.user.id,
        {
            "input_id": item.id,
            "type": item.type,
            "navn": item.navn,
            "indhold": goedning.content_text(item),
        },
    )
    db.commit()
    return RedirectResponse(f"/lager?besked={item.navn} er tilføjet.#goedning", status_code=303)


@router.post("/goedning/typer/{input_id}/fjern")
def remove_type(request: Request, db: DbDep, input_id: int):
    item = db.get(Input, input_id)
    if item is None or item.type not in goedning.PAGE_TYPES:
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
        " Den er brugt eller har lagerposter og er derfor arkiveret."
        if result == "arkiveret"
        else ""
    )
    return RedirectResponse(
        f"/lager?besked={item.navn} er fjernet.{note}#goedning", status_code=303
    )


@router.post("/goedning/lager", response_class=HTMLResponse)
def add_movement(
    request: Request,
    db: DbDep,
    input_id: Annotated[str, Form()] = "",
    art: Annotated[str, Form()] = "koeb",
    dato: Annotated[str, Form()] = "",
    maengde: Annotated[str, Form()] = "",
    note: Annotated[str, Form()] = "",
    pris: Annotated[str, Form()] = "",
):
    try:
        try:
            day = date.fromisoformat(dato)
            amount = danish_number(maengde)
            price = danish_number(pris) if pris.strip() else None
            item_id = int(input_id)
        except (ValueError, InvalidOperation) as e:
            raise goedning.FertiliserError("Udfyld gødning, dato og mængde (et tal).") from e
        post = goedning.register(
            db,
            item_id,
            day,
            art,
            amount,
            " ".join(note.split())[:500] or None,
            request.state.user.id,
            price,
        )
    except goedning.FertiliserError as e:
        db.rollback()
        return _page(request, db, error=str(e), status=422, dialog="lager-goedning")
    item = db.get(Input, post.input_id)
    auth.audit(
        db,
        request,
        "lager_registreret",
        request.state.user.id,
        {"lagerpost": post.id, "input": item.navn, "art": post.art, "maengde": str(post.maengde)},
    )
    db.commit()
    label = goedning.KIND_LABELS[post.art].lower()
    return RedirectResponse(
        f"/lager?besked={item.navn}: {label} er registreret.#goedning", status_code=303
    )


@router.post("/goedning/lager/{post_id}/slet")
def delete_movement(request: Request, db: DbDep, post_id: int):
    try:
        post = goedning.delete_movement(db, post_id)
    except goedning.FertiliserError as e:
        raise HTTPException(status_code=404) from e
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
    return RedirectResponse("/lager?besked=Lagerposten er slettet.#goedning", status_code=303)
