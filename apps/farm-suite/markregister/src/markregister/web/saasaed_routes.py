"""The seed page: seed types (crop, variety, TKV, germination) and stock."""

from datetime import date
from decimal import InvalidOperation
from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from markregister import auth, goedning, inputs, marker, saasaed, striber
from markregister.db import get_session
from markregister.models import Input
from markregister.web import aar_valg
from markregister.web.goedning_routes import danish_number

router = APIRouter()
DbDep = Annotated[Session, Depends(get_session)]
Text = Annotated[str, Form()]


def _page(request, db, saeson=None, error=None, status=200, message=None):
    years = marker.years_with_fields(db)
    year = saeson or aar_valg.pick(request, years, years[0] if years else marker.default_year())
    used, groups = striber.crops_for_picker(db)
    from markregister import display

    return auth.page(
        request,
        "saasaed.html",
        {
            "saeson": year,
            "years": sorted(set(years) | {year}, reverse=True),
            "rows": goedning.stock(db, year, saasaed.SEED),
            "movements": goedning.movements(db, types=saasaed.SEED),
            "kinds": {**goedning.KIND_LABELS, "produceret": "Egen udsæd"},
            "today": date.today().isoformat(),
            "content": saasaed.content_text,
            "used_crops": used,
            "crop_groups": groups,
            "group_labels": {g: label for g, (label, _) in display.CROP_GROUPS.items()},
            "error": error,
            "message": message,
        },
        status,
    )


@router.get("/saasaed", response_class=HTMLResponse)
def page(request: Request, db: DbDep, saeson: int | None = None, besked: str | None = None):
    return _page(request, db, saeson, message=besked)


@router.post("/saasaed/typer", response_class=HTMLResponse)
def create_type(
    request: Request,
    db: DbDep,
    navn: Text = "",
    afgroede: Text = "",
    sort: Text = "",
    tkv: Text = "",
    spireevne: Text = "",
):
    try:
        item = saasaed.create(db, saasaed.parse_form(db, navn, afgroede, sort, tkv, spireevne))
    except saasaed.SeedError as e:
        db.rollback()
        return _page(request, db, error=str(e), status=422)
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
    return RedirectResponse(f"/saasaed?besked={item.navn} er tilføjet.", status_code=303)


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
    return RedirectResponse(f"/saasaed?besked={item.navn} er fjernet.{note}", status_code=303)


@router.post("/saasaed/lager", response_class=HTMLResponse)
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
    return RedirectResponse(f"/saasaed?besked={item.navn}: lageret er opdateret.", status_code=303)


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
    return RedirectResponse("/saasaed?besked=Lagerposten er slettet.", status_code=303)
