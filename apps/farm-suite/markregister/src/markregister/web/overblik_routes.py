"""The season summary (O3): per crop and variety area, harvest, t per ha and passes."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from markregister import auth, marker, overblik
from markregister.db import get_session
from markregister.web import aar_valg

router = APIRouter()
DbDep = Annotated[Session, Depends(get_session)]


@router.get("/overblik", response_class=HTMLResponse)
def page(request: Request, db: DbDep, saeson: int | None = None):
    years = marker.years_with_fields(db)
    year = saeson or aar_valg.pick(request, years, years[0] if years else marker.default_year())
    rows = overblik.season(db, year)
    return auth.page(
        request,
        "overblik.html",
        {
            "saeson": year,
            "rows": rows,
            "areal": sum((r.areal_ha for r in rows), overblik.Decimal(0)),
            "hoestet": sum((r.hoestet_t for r in rows), overblik.Decimal(0)),
        },
    )
