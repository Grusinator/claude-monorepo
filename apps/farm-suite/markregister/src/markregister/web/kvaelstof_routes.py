"""Nitrogen per field (V9/V15): norm, preceding crop, quota by norm, planned N, balance."""

from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from markregister import auth, kvaelstof, marker, markfakta
from markregister.db import get_session
from markregister.web import aar_valg

router = APIRouter()
DbDep = Annotated[Session, Depends(get_session)]


@router.get("/bedrift/kvaelstof", response_class=HTMLResponse)
def page(request: Request, db: DbDep, saeson: int | None = None):
    years = marker.years_with_fields(db)
    year = saeson or aar_valg.pick(request, years, years[0] if years else marker.default_year())
    rows = kvaelstof.per_field(db, year)
    facts = {f.version_id: f.f for f in markfakta.per_field(db, year)}
    quota = sum((r.kvote_kg for r in rows if r.kvote_kg is not None), Decimal(0))
    applied = sum((r.tilfoert_kg for r in rows), Decimal(0))
    emission = sum(
        (Decimal(str(f.kvote_kg)) for f in facts.values() if f and f.kvote_kg is not None),
        Decimal(0),
    )
    period, exact = kvaelstof.period_for(year)
    return auth.page(
        request,
        "kvaelstof.html",
        {
            "saeson": year,
            "rows": rows,
            "labels": kvaelstof.COLUMN_LABELS,
            "kvote": quota,
            "tilfoert": applied,
            "udledning": emission,
            "periode": period.replace("_", "/"),
            "eksakt": exact,
            "crop_name": lambda k: kvaelstof.crop_name(db, k),
        },
    )
