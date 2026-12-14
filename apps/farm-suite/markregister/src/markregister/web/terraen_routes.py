"""Terrain per field (V3): the page under Marker and working it out from DHM."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister import auth, marker, terraen
from markregister.db import get_session
from markregister.models import MarkVersion
from markregister.web import aar_valg

router = APIRouter()
DbDep = Annotated[Session, Depends(get_session)]


def _year(request, db, saeson):
    years = marker.years_with_fields(db)
    return saeson or aar_valg.pick(request, years, years[0] if years else marker.default_year())


@router.get("/bedrift/terraen", response_class=HTMLResponse)
def page(
    request: Request,
    db: DbDep,
    saeson: int | None = None,
    besked: str | None = None,
    fejl: str | None = None,
):
    year = _year(request, db, saeson)
    rows = terraen.per_field(db, year)
    return auth.page(
        request,
        "terraen.html",
        {
            "saeson": year,
            "rows": rows,
            "hollow_m": terraen.HOLLOW_M,
            "message": besked,
            "error": fejl,
        },
    )


@router.post("/bedrift/terraen/beregn")
def work_out(request: Request, db: DbDep, saeson: int | None = None):
    year = _year(request, db, saeson)
    done, failed = 0, []
    for v in db.scalars(select(MarkVersion).where(MarkVersion.saeson == year)):
        try:
            terraen.for_field(db, v)
            done += 1
        except terraen.TerrainError as e:
            failed.append(str(e))
    auth.audit(
        db, request, "terraen_beregnet", request.state.user.id, {"saeson": year, "marker": done}
    )
    db.commit()
    if failed and not done:
        return RedirectResponse(f"/bedrift/terraen?saeson={year}&fejl={failed[0]}", status_code=303)
    note = f" {len(failed)} kunne ikke beregnes." if failed else ""
    return RedirectResponse(
        f"/bedrift/terraen?saeson={year}&besked=Terrænet er beregnet for {done} marker.{note}",
        status_code=303,
    )
