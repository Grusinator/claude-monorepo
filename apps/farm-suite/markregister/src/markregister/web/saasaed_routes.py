"""The seed page: seed types (crop, variety, TKV, germination) and stock."""

from datetime import date
from decimal import InvalidOperation
from typing import Annotated

from fastapi import APIRouter, Body, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from sqlalchemy.orm import Session

from markregister import auth, goedning, inputs, saasaed
from markregister.db import get_session
from markregister.models import Input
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


@router.get("/saasaed")
def page(saeson: int | None = None):
    """The page is part of Lager now (U1)."""
    return RedirectResponse(
        "/lager" + (f"?saeson={saeson}" if saeson else "") + "#saasaed", status_code=303
    )


def _create(request: Request, db: Session, form: saasaed.SeedForm) -> Input:
    item = saasaed.create(db, form)
    auth.audit(
        db,
        request,
        "input_oprettet",
        request.state.user.id,
        {
            "input_id": item.id,
            "type": "froe",
            "navn": item.navn,
            "indhold": saasaed.content_text(item),
        },
    )
    db.commit()
    return item


@router.post("/api/saasaed")
def create_from_sowing(request: Request, db: DbDep, body: Annotated[dict, Body()]):
    """New seed from the sowing form (U7). It need not be in stock."""
    others = body.get("andre")
    try:
        form = saasaed.parse_form(
            db,
            *(str(body.get(k) or "") for k in ("navn", "afgroede", "sort", "tkv", "spireevne")),
            andre=[str(a) for a in others] if isinstance(others, list) else [],
            efterafgroede=bool(body.get("efterafgroede")),
        )
        item = _create(request, db, form)
    except saasaed.SeedError as e:
        db.rollback()
        return JSONResponse({"detail": str(e)}, status_code=422)
    return {
        "id": item.id,
        "navn": item.navn,
        "koder": saasaed.codes(item),
        "sort": item.sort,
        "tkv": float(item.tkv_g) if item.tkv_g else None,
        "efterafgroede": item.er_efterafgroede,
    }


@router.post("/saasaed/typer", response_class=HTMLResponse)
def create_type(
    request: Request,
    db: DbDep,
    navn: Text = "",
    afgroede: Text = "",
    sort: Text = "",
    tkv: Text = "",
    spireevne: Text = "",
    andre: Annotated[list[str] | None, Form()] = None,
    efterafgroede: Text = "",
):
    try:
        form = saasaed.parse_form(
            db, navn, afgroede, sort, tkv, spireevne, andre or [], efterafgroede == "1"
        )
        item = _create(request, db, form)
    except saasaed.SeedError as e:
        db.rollback()
        return _page(request, db, error=str(e), status=422, dialog="ny-saasaed")
    return RedirectResponse(f"/lager?besked={item.navn} er tilføjet.#saasaed", status_code=303)


@router.post("/saasaed/typer/{input_id}/fjern")
def remove_type(request: Request, db: DbDep, input_id: int):
    item = db.get(Input, input_id)
    if item is None or item.type != "froe":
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
    return RedirectResponse(f"/lager?besked={item.navn} er fjernet.{note}#saasaed", status_code=303)


@router.post("/saasaed/lager", response_class=HTMLResponse)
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
            raise goedning.FertiliserError("Udfyld såsæd, dato og mængde (et tal).") from e
        if item is None or item.type != "froe":
            raise goedning.FertiliserError("Vælg en såsæd fra listen.")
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
        return _page(request, db, error=str(e), status=422, dialog="lager-saasaed")
    auth.audit(
        db,
        request,
        "lager_registreret",
        request.state.user.id,
        {"lagerpost": post.id, "input": item.navn, "art": post.art, "maengde": str(post.maengde)},
    )
    db.commit()
    return RedirectResponse(
        f"/lager?besked={item.navn}: lageret er opdateret.#saasaed", status_code=303
    )


@router.post("/saasaed/lager/{post_id}/slet")
def delete_movement(request: Request, db: DbDep, post_id: int):
    from markregister.models import Lagerpost

    post = db.get(Lagerpost, post_id)
    if post is None or db.get(Input, post.input_id).type != "froe":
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
    return RedirectResponse("/lager?besked=Lagerposten er slettet.#saasaed", status_code=303)
