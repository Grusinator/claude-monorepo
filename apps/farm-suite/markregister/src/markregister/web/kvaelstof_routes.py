"""Nitrogen per field (V9/V15): norm, preceding crop, quota by norm, planned N, balance."""

from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister import antagelser, auth, kvaelstof, marker, markfakta, noptimum, priser
from markregister.db import get_session
from markregister.models import Afgroede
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
    a = antagelser.of(db)
    form = priser.farm_form(db)
    own, public = priser.plan_prices(db), priser.public_prices(db, form)
    optima = {}
    for r in rows:
        if r.norm is None or r.norm.norm_kg_ha is None:
            continue
        kode = r.norm.afgroede_kode
        gruppe = db.scalar(select(Afgroede.gruppe).where(Afgroede.kode == kode))
        price = priser.price_for(db, kode, own, form, public=public)
        optima[r.version_id] = noptimum.optimum(
            r.norm.norm_kg_ha - r.norm.forfrugt_kg_ha, gruppe, price.kr_pr_t if price else None,
            a.N_KR_PER_KG, a.NORM_PRICE_RATIO, a.N_RESPONSE_SHIFT,
        )  # fmt: skip
    return auth.page(
        request,
        "kvaelstof.html",
        {
            "saeson": year,
            "rows": rows,
            "optima": optima,
            "labels": kvaelstof.COLUMN_LABELS,
            "kvote": quota,
            "tilfoert": applied,
            "udledning": emission,
            "periode": period.replace("_", "/"),
            "eksakt": exact,
            "crop_name": lambda k: kvaelstof.crop_name(db, k),
        },
    )
