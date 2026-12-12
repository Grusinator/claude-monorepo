"""Scenarios (V19): copy the plan's crops, change them, compare with the plan."""

from typing import Annotated

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister import auth, display, marker, markplan, scenarier, striber
from markregister.db import get_session
from markregister.models import Scenarie
from markregister.web import aar_valg

router = APIRouter()
DbDep = Annotated[Session, Depends(get_session)]
Text = Annotated[str, Form()]


def _year(request, db, saeson):
    years = marker.years_with_fields(db)
    return saeson or aar_valg.pick(request, years, years[0] if years else marker.default_year())


def _list(request, db, year, error=None, status=200, message=None):
    plan = scenarier.evaluate(db, year, markplan.plan_choices(db, year), "Planen")
    found = list(db.scalars(select(Scenarie).where(Scenarie.saeson == year).order_by(Scenarie.id)))
    results = [
        (s, scenarier.evaluate(db, year, scenarier.choices_of(db, s.id), s.navn)) for s in found
    ]
    return auth.page(
        request,
        "scenarier.html",
        {"saeson": year, "plan": plan, "results": results, "error": error, "message": message},
        status,
    )


@router.get("/bedrift/scenarier", response_class=HTMLResponse)
def page(request: Request, db: DbDep, saeson: int | None = None, besked: str | None = None):
    return _list(request, db, _year(request, db, saeson), message=besked)


@router.post("/bedrift/scenarier", response_class=HTMLResponse)
def create(request: Request, db: DbDep, saeson: Text = "", navn: Text = ""):
    year = int(saeson) if saeson.isdigit() else _year(request, db, None)
    try:
        s = scenarier.create(db, year, navn)
    except scenarier.ScenarioError as e:
        db.rollback()
        return _list(request, db, year, error=str(e), status=422)
    auth.audit(db, request, "scenarie_oprettet", request.state.user.id, {"scenarie": s.id})
    db.commit()
    return RedirectResponse(f"/bedrift/scenarier/{s.id}", status_code=303)


def _edit(request, db, s, error=None, status=200, message=None):
    used, groups = striber.crops_for_picker(db)
    return auth.page(
        request,
        "scenarie.html",
        {
            "s": s,
            "result": scenarier.evaluate(db, s.saeson, scenarier.choices_of(db, s.id), s.navn),
            "plan": markplan.plan_choices(db, s.saeson),
            "used_crops": used,
            "crop_groups": groups,
            "group_labels": {g: label for g, (label, _) in display.CROP_GROUPS.items()},
            "error": error,
            "message": message,
        },
        status,
    )


@router.get("/bedrift/scenarier/{scenarie_id}", response_class=HTMLResponse)
def edit(request: Request, db: DbDep, scenarie_id: int, besked: str | None = None):
    s = db.get(Scenarie, scenarie_id)
    if s is None:
        return RedirectResponse("/bedrift/scenarier", status_code=303)
    return _edit(request, db, s, message=besked)


@router.post("/bedrift/scenarier/{scenarie_id}", response_class=HTMLResponse)
async def save(request: Request, db: DbDep, scenarie_id: int):
    s = db.get(Scenarie, scenarie_id)
    if s is None:
        return RedirectResponse("/bedrift/scenarier", status_code=303)
    form = await request.form()
    choices = {}
    try:
        for key, value in form.items():
            if key.startswith("mark_"):
                mark_id = int(key[5:])
                choices[mark_id] = markplan.Choice(
                    int(value) if value else None,
                    bool(form.get(f"vandes_{mark_id}")),
                    bool(form.get(f"efter_{mark_id}")),
                )
        scenarier.set_choices(db, s.id, choices)
    except (ValueError, scenarier.ScenarioError) as e:
        db.rollback()
        msg = str(e) if isinstance(e, scenarier.ScenarioError) else "Vælg afgrøder fra listen."
        return _edit(request, db, s, error=msg, status=422)
    auth.audit(db, request, "scenarie_gemt", request.state.user.id, {"scenarie": s.id})
    db.commit()
    return RedirectResponse(f"/bedrift/scenarier/{s.id}?besked=Scenariet er gemt.", status_code=303)


@router.post("/bedrift/scenarier/{scenarie_id}/til-planen", response_class=HTMLResponse)
def apply_to_plan(request: Request, db: DbDep, scenarie_id: int):
    s = db.get(Scenarie, scenarie_id)
    if s is None:
        return RedirectResponse("/bedrift/scenarier", status_code=303)
    changed, kept = scenarier.apply_to_plan(db, scenarie_id)
    auth.audit(
        db, request, "scenarie_til_planen", request.state.user.id,
        {"scenarie": s.id, "aendret": changed, "beholdt": kept},
    )  # fmt: skip
    db.commit()
    msg = (
        f"{len(changed)} mark(er) er overført til planen."
        if changed
        else "Planen var allerede ens."
    )
    if kept:
        msg += " Beholdt: " + "; ".join(kept)
    return RedirectResponse(f"/bedrift/markplan?saeson={s.saeson}&besked={msg}", status_code=303)


@router.post("/bedrift/scenarier/{scenarie_id}/slet", response_class=HTMLResponse)
def delete(request: Request, db: DbDep, scenarie_id: int):
    s = db.get(Scenarie, scenarie_id)
    year = s.saeson if s else None
    if s is not None:
        scenarier.delete(db, scenarie_id)
        auth.audit(
            db, request, "scenarie_slettet", request.state.user.id, {"scenarie": scenarie_id}
        )
        db.commit()
    return RedirectResponse(
        f"/bedrift/scenarier?saeson={year or ''}&besked=Scenariet er slettet.", status_code=303
    )


def _ceiling(text: str | None):
    from decimal import Decimal, InvalidOperation

    try:
        value = Decimal((text or "").replace(".", "").replace(",", "."))
    except InvalidOperation:
        return None
    return value if value >= 0 else None


@router.get("/bedrift/optimering", response_class=HTMLResponse)
def optimise(request: Request, db: DbDep, saeson: int | None = None, loft: str | None = None):
    from markregister import optimering

    year = _year(request, db, saeson)
    plan = scenarier.evaluate(db, year, markplan.plan_choices(db, year), "Planen")
    s = optimering.suggest(db, year, _ceiling(loft) if loft else None)
    return auth.page(
        request,
        "optimering.html",
        {"saeson": year, "plan": plan, "s": s, "plan_choices": markplan.plan_choices(db, year)},
    )


@router.post("/bedrift/optimering", response_class=HTMLResponse)
def save_suggestion(
    request: Request, db: DbDep, saeson: Text = "", loft: Text = "", navn: Text = ""
):
    from markregister import optimering

    year = int(saeson) if saeson.isdigit() else _year(request, db, None)
    s = optimering.suggest(db, year, _ceiling(loft))
    try:
        sc = optimering.save_as_scenario(
            db, year, s, navn or f"Forslag, udledning højst {loft} kg N"
        )
    except scenarier.ScenarioError as e:
        db.rollback()
        return _list(request, db, year, error=str(e), status=422)
    auth.audit(db, request, "scenarie_oprettet", request.state.user.id, {"scenarie": sc.id})
    db.commit()
    return RedirectResponse(f"/bedrift/scenarier/{sc.id}", status_code=303)
