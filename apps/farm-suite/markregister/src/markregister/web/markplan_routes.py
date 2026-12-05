"""The field plan (markplan): every field worked out with the models; irrigation and catch crops."""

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
            "standard_mm": antagelser.IRRIGATION_MM,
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
            )  # fmt: skip
    except markplan.PlanError as e:
        db.rollback()
        return _page(request, db, year, error=str(e), status=422)
    auth.audit(db, request, "markplan_gemt", request.state.user.id, {"saeson": year})
    db.commit()
    return RedirectResponse(
        f"/bedrift/markplan?saeson={year}&besked=Markplanen er gemt.", status_code=303
    )


@router.get("/viden/antagelser", response_class=HTMLResponse)
def assumptions(request: Request):
    return auth.page(request, "antagelser.html", {"groups": antagelser.listing()})
