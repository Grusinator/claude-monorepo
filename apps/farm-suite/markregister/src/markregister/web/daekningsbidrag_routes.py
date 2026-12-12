"""Gross margin per field (V18)."""

from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from markregister import auth, daekningsbidrag, marker, markplan, tilskud
from markregister.db import get_session
from markregister.web import aar_valg

router = APIRouter()
DbDep = Annotated[Session, Depends(get_session)]


@router.get("/bedrift/daekningsbidrag", response_class=HTMLResponse)
def page(request: Request, db: DbDep, saeson: int | None = None):
    years = marker.years_with_fields(db)
    year = saeson or aar_valg.pick(request, years, years[0] if years else marker.default_year())
    rows = daekningsbidrag.per_field(db, year)
    known = [r for r in rows if r.db_kr is not None]
    plan = markplan.evaluate(db, year, markplan.plan_choices(db, year), "Planen")
    return auth.page(
        request,
        "daekningsbidrag.html",
        {
            "saeson": year,
            "rows": rows,
            "total": sum((r.db_kr for r in known), Decimal(0)) if known else None,
            "total_ha": sum((r.areal_ha for r in known), Decimal(0)),
            "complete": len(known) == len(rows),
            "tilskud": tilskud.overview(db, year, plan.marker),
        },
    )
