"""Pages for the field log (T4.1, T4.6) and the input catalogue (T3.1)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from markregister import auth, inputs
from markregister.db import get_session
from markregister.models import (
    Input,
)

router = APIRouter()
DbDep = Annotated[Session, Depends(get_session)]
INPUT_ROWS = 3


# --- input catalogue ---


def _inputs_page(request, db, error=None, status=200, message=None):
    return auth.page(
        request,
        "inputs.html",
        {
            "items": inputs.active(db),
            "type_labels": inputs.TYPE_LABELS,
            "default_unit": inputs.DEFAULT_UNIT,
            "error": error,
            "message": message,
        },
        status,
    )


@router.get("/inputs", response_class=HTMLResponse)
def input_list(request: Request, db: DbDep, besked: str | None = None):
    return _inputs_page(request, db, message=besked)


@router.post("/inputs", response_class=HTMLResponse)
def input_create(
    request: Request,
    db: DbDep,
    type: Annotated[str, Form()] = "",
    navn: Annotated[str, Form()] = "",
    enhed: Annotated[str, Form()] = "",
    reg_nr: Annotated[str, Form()] = "",
    n: Annotated[str, Form()] = "",
    p: Annotated[str, Form()] = "",
    k: Annotated[str, Form()] = "",
):
    try:
        item = inputs.create(db, inputs.parse_form(type, navn, enhed, reg_nr, n, p, k))
    except inputs.InputError as e:
        db.rollback()
        return _inputs_page(request, db, str(e), 422)
    auth.audit(
        db,
        request,
        "input_oprettet",
        request.state.user.id,
        {"input_id": item.id, "type": item.type, "navn": item.navn},
    )
    db.commit()
    return RedirectResponse(f"/inputs?besked={item.navn} er tilføjet.", status_code=303)


@router.post("/inputs/{input_id}/fjern")
def input_remove(input_id: int, request: Request, db: DbDep):
    item = db.get(Input, input_id)
    if item is None:
        raise HTTPException(status_code=404)
    what = inputs.remove(db, item)
    auth.audit(db, request, f"input_{what}", request.state.user.id, {"input_id": input_id})
    db.commit()
    note = (
        " Det er brugt i loggen, så det er arkiveret og står stadig i historikken."
        if what == "arkiveret"
        else ""
    )
    return RedirectResponse(f"/inputs?besked={item.navn} er fjernet.{note}", status_code=303)


# --- the log ---


@router.get("/log")
def old_log(saeson: int | None = None):
    """The Log tab is gone (U4): done work is in Drift's log."""
    return RedirectResponse(
        "/drift" + (f"?aar={saeson}" if saeson else "") + "#driftslog", status_code=303
    )


@router.get("/log/ny")
def old_log_form(saeson: int | None = None):
    """The old registration form is gone (U4): Plan registers work as done, Drift with a track."""
    return RedirectResponse("/plan" + (f"?aar={saeson}" if saeson else ""), status_code=303)
