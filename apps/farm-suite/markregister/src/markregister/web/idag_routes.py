"""The front page "I dag" (D6): what is due now, what was left over, and the latest done work.

Planned passes that are overdue or due within the next two weeks, each with a link to drive it
(Drift) or to register it as done by hand (the Plan form, already filled in). A pass planned for the
rest of a partly driven pass shows how much is left. The latest done passes have "Gentag", which
opens a new pass on the same areas with the same work and doses.
"""

from datetime import date, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister import auth, marker, plan, vandingsplan
from markregister.db import get_session
from markregister.models import Aktivitet
from markregister.web import aar_valg

router = APIRouter()
DbDep = Annotated[Session, Depends(get_session)]

AHEAD_DAYS = 14
LATEST = 5


def _rests(db: Session, ids: list[int]) -> set[int]:
    if not ids:
        return set()
    return set(
        db.scalars(
            select(Aktivitet.id).where(Aktivitet.id.in_(ids), Aktivitet.rest_af_id.is_not(None))
        )
    )


@router.get("/idag", response_class=HTMLResponse)
def page(request: Request, db: DbDep, aar: int | None = None):
    years = marker.years_with_fields(db)
    if not years:
        return RedirectResponse("/bedrift", status_code=303)  # no fields yet: start there
    today = date.today()
    year = aar or aar_valg.pick(request, years, today.year if today.year in years else years[0])
    planned = plan.planned(db, year)
    horizon = today + timedelta(days=AHEAD_DAYS)
    # a pass with a period (S2) is overdue after its last day, and due from its first
    overdue = [r for r in planned if (r.dato_til or r.dato) < today]
    soon = [r for r in planned if r.dato <= horizon and (r.dato_til or r.dato) >= today]
    later = len(planned) - len(overdue) - len(soon)
    latest = [r for r in plan.done(db, year) if not r.annulleret][:LATEST]
    return auth.page(
        request,
        "idag.html",
        {
            "aar": year,
            "today": today,
            "overdue": overdue,
            "soon": soon,
            "later": later,
            "rests": _rests(db, [r.id for r in overdue + soon]),
            "latest": latest,
            "ahead": AHEAD_DAYS,
            "vandingsplan": vandingsplan.moved(db, year, today),  # P17
        },
    )
