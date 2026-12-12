"""The field plan (markplan) and the assumptions the farm can change (V25)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister import antagelser, auth, marker, markplan
from markregister.db import get_session
from markregister.models import MarkVersion
from markregister.web import aar_valg

router = APIRouter()
DbDep = Annotated[Session, Depends(get_session)]


def _page(request, db, year, error=None, status=200, message=None):
    result = markplan.evaluate(db, year, markplan.plan_choices(db, year), "Planen")
    mm = dict(
        db.execute(
            select(MarkVersion.mark_id, MarkVersion.vanding_mm).where(MarkVersion.saeson == year)
        ).all()
    )
    return auth.page(
        request,
        "markplan.html",
        {
            "saeson": year,
            "result": result,
            "mm": mm,
            "standard_mm": antagelser.of(db).IRRIGATION_MM,
            "error": error,
            "message": message,
        },
        status,
    )


@router.get("/bedrift/markplan", response_class=HTMLResponse)
def page(request: Request, db: DbDep, saeson: int | None = None, besked: str | None = None):
    years = marker.years_with_fields(db)
    year = saeson or aar_valg.pick(request, years, years[0] if years else marker.default_year())
    return _page(request, db, year, message=besked)


@router.post("/bedrift/markplan", response_class=HTMLResponse)
async def save(request: Request, db: DbDep):
    form = await request.form()
    try:
        year = int(form.get("saeson", ""))
    except ValueError:
        return RedirectResponse("/bedrift/markplan", status_code=303)
    ids = db.scalars(select(MarkVersion.mark_id).where(MarkVersion.saeson == year)).all()
    try:
        for mark_id in ids:
            text = (form.get(f"mm_{mark_id}") or "").strip()
            try:
                mm = int(text) if text else None
            except ValueError as e:
                raise markplan.PlanError("Vandmængden skal være et helt antal mm.") from e
            markplan.set_field(
                db, year, mark_id,
                vandes=bool(form.get(f"vandes_{mark_id}")), vanding_mm=mm,
                efterafgroede=bool(form.get(f"efter_{mark_id}")),
                kan_vandes=bool(form.get(f"kan_{mark_id}")),
                laast={"ja": True, "nej": False}.get(form.get(f"laas_{mark_id}") or ""),
            )  # fmt: skip
    except markplan.PlanError as e:
        db.rollback()
        return _page(request, db, year, error=str(e), status=422)
    auth.audit(db, request, "markplan_gemt", request.state.user.id, {"saeson": year})
    db.commit()
    return RedirectResponse(
        f"/bedrift/markplan?saeson={year}&besked=Markplanen er gemt.", status_code=303
    )


def _assumptions(request, db, error=None, status=200, message=None, entered=None):
    return auth.page(
        request,
        "antagelser.html",
        {
            "groups": antagelser.listing(db),
            "error": error,
            "message": message,
            "entered": entered or {},
        },
        status,
    )


@router.get("/viden/antagelser", response_class=HTMLResponse)
def assumptions(request: Request, db: DbDep, besked: str | None = None):
    return _assumptions(request, db, message=besked)


@router.post("/viden/antagelser", response_class=HTMLResponse)
async def save_assumptions(request: Request, db: DbDep):
    """Changed numbers are saved with the reason; a value equal to the standard removes the
    change, and the reset button puts one value back."""
    form = await request.form()
    user_id = request.state.user.id
    key = form.get("nulstil")
    if key:
        before = antagelser.reset(db, key)
        if before is not None:
            auth.audit(db, request, "antagelse_nulstillet", user_id, {key: None}, {key: before})
            db.commit()
        return RedirectResponse(
            "/viden/antagelser?besked=Sat tilbage til standard.", status_code=303
        )
    reason = form.get("begrundelse")
    entered = {i.key: form.get(f"v_{i.key}") for i in antagelser.ITEMS if f"v_{i.key}" in form}
    before, after = {}, {}
    try:
        for k, text in entered.items():
            if text is None or not str(text).strip():
                continue
            done = antagelser.change(db, k, str(text), reason, user_id)
            if done:
                before[k], after[k] = done
    except antagelser.AssumptionError as e:
        db.rollback()
        db.info.pop("antagelser", None)
        return _assumptions(request, db, error=str(e), status=422, entered=entered)
    if not after:
        return RedirectResponse("/viden/antagelser?besked=Ingen ændringer.", status_code=303)
    auth.audit(db, request, "antagelse_aendret", user_id, after | {"begrundelse": reason}, before)
    db.commit()
    n = len(after)
    text = "1 antagelse er ændret." if n == 1 else f"{n} antagelser er ændret."
    return RedirectResponse(f"/viden/antagelser?besked={text}", status_code=303)
