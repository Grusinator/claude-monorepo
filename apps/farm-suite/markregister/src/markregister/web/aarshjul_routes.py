"""The year wheel (V22)."""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from markregister import aarshjul, auth, marker
from markregister.db import get_session
from markregister.web import aar_valg

router = APIRouter()
DbDep = Annotated[Session, Depends(get_session)]


@router.get("/bedrift/aarshjul", response_class=HTMLResponse)
def page(request: Request, db: DbDep, saeson: int | None = None):
    years = marker.years_with_fields(db)
    year = saeson or aar_valg.pick(request, years, years[0] if years else marker.default_year())
    today = date.today()
    return auth.page(
        request,
        "aarshjul.html",
        {
            "saeson": year,
            "months": aarshjul.wheel(db, year),
            "names": aarshjul.MONTHS,
            "now": (today.year, today.month),
            "today": today,
        },
    )
