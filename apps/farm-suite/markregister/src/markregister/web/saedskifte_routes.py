"""Crop rotation (V20): each field's sequence of crops and the rules it breaks."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from markregister import auth, display, marker, saedskifte
from markregister.db import get_session
from markregister.web import aar_valg

router = APIRouter()
DbDep = Annotated[Session, Depends(get_session)]


@router.get("/bedrift/saedskifte", response_class=HTMLResponse)
@router.get("/plan/saedskifte", response_class=HTMLResponse)
def page(request: Request, db: DbDep, saeson: int | None = None):
    years = marker.years_with_fields(db)
    year = saeson or aar_valg.pick(request, years, years[0] if years else marker.default_year())
    rows = saedskifte.per_field(db, year)
    cols, matrix = saedskifte.matrix(db, year)
    return auth.page(
        request,
        "saedskifte.html",
        {
            "saeson": year,
            "rows": rows,
            "kilde": saedskifte.SOURCE,
            "pauser": saedskifte.PAUSES,
            "cols": cols,
            "matrix": matrix,
            "groups": display.CROP_GROUPS,
        },
    )
