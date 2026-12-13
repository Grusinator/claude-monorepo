"""The Blandinger page under Ressourcer (P13): seed mixtures for intercropping and catch crops."""

from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister import auth, blandinger, goedning
from markregister.db import get_session
from markregister.models import Afgroede, Input

router = APIRouter()
DbDep = Annotated[Session, Depends(get_session)]
Text = Annotated[str, Form()]
Many = Annotated[list[str] | None, Form()]


def _page(request, db, *, typed=None, editing=None, error=None, message=None, status=200):
    mixes = blandinger.all_(db)
    mix_ids = blandinger.blend_ids(db)
    q = select(Input).where(Input.type == "froe", Input.arkiveret.is_(False)).order_by(Input.navn)
    seeds = [i for i in db.scalars(q) if i.id not in mix_ids]
    codes = dict(db.execute(select(Afgroede.kode, Afgroede.navn).order_by(Afgroede.navn)).all())
    if typed is None and editing is not None:
        f = blandinger.form_of(db, editing)
        typed = {"navn": f.navn, "type": f.type, "froe_pr_m2": f"{f.froe_pr_m2:f}",
                 "afgroede_kode": str(f.afgroede_kode or ""),
                 "dele": [(str(i.id), f"{p.normalize():f}") for i, p in f.dele]}  # fmt: skip
    typed = typed or {
        "navn": "",
        "type": "samdyrkning",
        "froe_pr_m2": "",
        "afgroede_kode": "",
        "dele": [],
    }
    rows = list(typed["dele"]) + [("", "")] * blandinger.PARTS_SHOWN
    typed["dele"] = rows[: max(blandinger.PARTS_SHOWN, len(typed["dele"]))]
    stock = {i.id: (goedning.on_stock(db, i.id), goedning.unit_price(db, i.id)) for i, _ in mixes}
    return auth.page(request, "blandinger.html", {
        "mixes": mixes, "stock": stock, "seeds": seeds, "codes": codes, "types": blandinger.TYPES,
        "typed": typed, "editing": editing, "error": error, "message": message,
    }, status)  # fmt: skip


@router.get("/blandinger")
def page(request: Request, db: DbDep, ret: int | None = None, besked: str | None = None):
    editing = None
    if ret is not None:
        editing = next((i for i, _ in blandinger.all_(db) if i.id == ret), None)
    return _page(request, db, editing=editing, message=besked)


@router.post("/blandinger")
def save(
    request: Request, db: DbDep, navn: Text = "", type: Text = "", froe_pr_m2: Text = "",
    afgroede_kode: Text = "", del_id: Many = None, andel: Many = None, id: Text = "",
):  # fmt: skip
    ids, shares = del_id or [], andel or []
    dele = list(zip(ids, shares + [""] * (len(ids) - len(shares)), strict=False))
    typed = {"navn": navn, "type": type, "froe_pr_m2": froe_pr_m2, "afgroede_kode": afgroede_kode,
             "dele": dele}  # fmt: skip
    editing = None
    try:
        form = blandinger.parse_form(db, navn, type, froe_pr_m2, afgroede_kode, dele)
        if id.strip().isdigit():
            editing = db.get(Input, int(id))
            item = blandinger.update(db, int(id), form)
            action = "blanding_rettet"
        else:
            item = blandinger.create(db, form)
            action = "blanding_oprettet"
    except blandinger.BlendError as e:
        db.rollback()
        return _page(request, db, typed=typed, editing=editing, error=str(e), status=422)
    auth.audit(db, request, action, request.state.user.id, {"input_id": item.id, "navn": item.navn})
    db.commit()
    return RedirectResponse(f"/blandinger?besked={quote(item.navn + ' er gemt.')}", status_code=303)


@router.post("/blandinger/{item_id}/fjern")
def remove(request: Request, db: DbDep, item_id: int):
    try:
        item = db.get(Input, item_id)
        blandinger.remove(db, item_id)
    except blandinger.BlendError as e:
        raise HTTPException(status_code=404) from e
    auth.audit(db, request, "blanding_fjernet", request.state.user.id, {"input_id": item_id})
    db.commit()
    return RedirectResponse(
        f"/blandinger?besked={quote(item.navn + ' er fjernet.')}", status_code=303
    )
