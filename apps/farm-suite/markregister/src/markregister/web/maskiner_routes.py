"""The machines page: tractors and implements, with their usual working settings."""

from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from markregister import antagelser, auth, maskiner
from markregister.db import get_session
from markregister.display import number

router = APIRouter()
DbDep = Annotated[Session, Depends(get_session)]
Text = Annotated[str, Form()]


def _page(
    request, db, edit=None, error=None, status=200, message=None, values=None, new=False,
    standard_error=None,
):  # fmt: skip
    there = maskiner.owned_standard(db)
    return auth.page(
        request,
        "maskiner.html",
        {
            "machines": maskiner.active(db),
            "kinds": maskiner.KIND_LABELS,
            "summary": maskiner.summary,
            "eff": antagelser.of(db).FIELD_EFFICIENCY,
            "capacity": maskiner.capacity_ha_t,
            "proposed": maskiner.proposed,
            "cost_ha": maskiner.cost_kr_ha,
            "standard": {k: s for k, s in maskiner.STANDARD.items() if k not in there},
            "standard_error": standard_error,
            "edit": edit,
            "v": values or _shown(edit),
            "error": error,
            "message": message,
            # the form is a pop-up (U1): open when editing, adding (?ny=1) or after an error
            "open_dialog": "standard-form"
            if standard_error
            else ("maskine-form" if (edit or error or new) else None),
        },
        status,
    )


def _shown(m) -> dict:
    """A machine's values as the form shows them (Danish decimal comma, empty for none)."""
    if m is None:
        return {"navn": "", "kategori": "", "arbejdsbredde_m": "", "dybde_cm": "",
                "vender_jord": None, "hastighed_kmt": "", "note": "",
                "pris_kr_time": "", "kapacitet_ha_t": "", "diesel_l_t": "",
                "maskinstation_kr_ha": "", "effekt_kw": "", "vand_m3_t": ""}  # fmt: skip
    d = maskiner.as_dict(m)
    for k in ("arbejdsbredde_m", "hastighed_kmt", "dybde_cm", "kapacitet_ha_t", "diesel_l_t",
              "effekt_kw", "vand_m3_t"):  # fmt: skip
        d[k] = number(d[k]) if d[k] is not None else ""
    for k in ("pris_kr_time", "maskinstation_kr_ha"):
        d[k] = int(d[k]) if d[k] is not None else ""
    return d


@router.get("/maskiner", response_class=HTMLResponse)
def page(
    request: Request,
    db: DbDep,
    ret: int | None = None,
    ny: int | None = None,
    besked: str | None = None,
):
    edit = None
    if ret is not None:
        try:
            edit = maskiner.get(db, ret)
        except maskiner.MachineError as e:
            raise HTTPException(status_code=404) from e
    return _page(request, db, edit, message=besked, new=bool(ny))


def _form(navn, kategori, bredde, dybde, vender_jord, hastighed, note, pris, kap, diesel, ms,
          effekt="", vand=""):  # fmt: skip
    return maskiner.parse_form(
        navn, kategori, bredde, dybde, vender_jord, hastighed, note, pris, kap, diesel, ms,
        effekt, vand,
    )  # fmt: skip


def _raw(
    navn, kategori, bredde, dybde, vender_jord, hastighed, note, pris, kap, diesel, ms,
    effekt="", vand="",
) -> dict:  # fmt: skip
    """What the user typed, to show again with an error."""
    return {
        "navn": navn,
        "kategori": kategori,
        "arbejdsbredde_m": bredde,
        "dybde_cm": dybde,
        "vender_jord": {"ja": True, "nej": False}.get(vender_jord),
        "hastighed_kmt": hastighed,
        "note": note,
        "pris_kr_time": pris,
        "kapacitet_ha_t": kap,
        "diesel_l_t": diesel,
        "maskinstation_kr_ha": ms,
        "effekt_kw": effekt,
        "vand_m3_t": vand,
    }


@router.post("/maskiner", response_class=HTMLResponse)
def create(
    request: Request,
    db: DbDep,
    navn: Text = "",
    kategori: Text = "",
    bredde: Text = "",
    dybde: Text = "",
    vender_jord: Text = "",
    hastighed: Text = "",
    note: Text = "",
    pris: Text = "",
    kapacitet: Text = "",
    diesel: Text = "",
    maskinstation: Text = "",
    effekt: Text = "",
    vand: Text = "",
):
    args = (navn, kategori, bredde, dybde, vender_jord, hastighed, note, pris, kapacitet, diesel,
            maskinstation, effekt, vand)  # fmt: skip
    try:
        m = maskiner.create(db, _form(*args))
    except maskiner.MachineError as e:
        db.rollback()
        return _page(request, db, error=str(e), status=422, values=_raw(*args))
    auth.audit(db, request, "maskine_oprettet", request.state.user.id, maskiner.as_dict(m))
    db.commit()
    return RedirectResponse(f"/maskiner?besked={m.navn} er tilføjet.", status_code=303)


@router.post("/maskiner/standard", response_class=HTMLResponse)
def add_standard(request: Request, db: DbDep, valg: Annotated[list[str] | None, Form()] = None):
    try:
        made = maskiner.add_standard(db, valg or [])
    except maskiner.MachineError as e:
        db.rollback()
        return _page(request, db, standard_error=str(e), status=422)
    auth.audit(
        db,
        request,
        "maskiner_tilfoejet",
        request.state.user.id,
        {"maskiner": [maskiner.as_dict(m) for m in made]},
    )
    db.commit()
    n = len(made)
    return RedirectResponse(
        f"/maskiner?besked={n} {'maskine' if n == 1 else 'maskiner'} er tilføjet.", status_code=303
    )


@router.post("/maskiner/{machine_id}", response_class=HTMLResponse)
def update(
    request: Request,
    db: DbDep,
    machine_id: int,
    navn: Text = "",
    kategori: Text = "",
    bredde: Text = "",
    dybde: Text = "",
    vender_jord: Text = "",
    hastighed: Text = "",
    note: Text = "",
    pris: Text = "",
    kapacitet: Text = "",
    diesel: Text = "",
    maskinstation: Text = "",
    effekt: Text = "",
    vand: Text = "",
):
    args = (navn, kategori, bredde, dybde, vender_jord, hastighed, note, pris, kapacitet, diesel,
            maskinstation, effekt, vand)  # fmt: skip
    try:
        before, after = maskiner.update(db, machine_id, _form(*args))
    except maskiner.MachineError as e:
        db.rollback()
        try:
            edit = maskiner.get(db, machine_id)
        except maskiner.MachineError as missing:
            raise HTTPException(status_code=404) from missing
        return _page(request, db, edit, error=str(e), status=422, values=_raw(*args))
    auth.audit(db, request, "maskine_rettet", request.state.user.id, after, before)
    db.commit()
    return RedirectResponse(f"/maskiner?besked={after['navn']} er rettet.", status_code=303)


@router.post("/maskiner/{machine_id}/fjern")
def remove(request: Request, db: DbDep, machine_id: int):
    try:
        m = maskiner.get(db, machine_id)
        name = m.navn
        result = maskiner.remove(db, machine_id)
    except maskiner.MachineError as e:
        raise HTTPException(status_code=404) from e
    auth.audit(
        db,
        request,
        "maskine_fjernet",
        request.state.user.id,
        {"maskine_id": machine_id, "navn": name, "resultat": result},
    )
    db.commit()
    note = " Den er brugt på kørsler og er derfor skjult." if result == "skjult" else ""
    return RedirectResponse(f"/maskiner?besked={name} er fjernet.{note}", status_code=303)
