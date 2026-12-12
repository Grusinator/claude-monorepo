"""Area subsidies (V8): the schemes a plan or a scenario meets, with kroner and what is missing."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister import auth, marker, markplan, scenarier, tilskud
from markregister.db import get_session
from markregister.models import Scenarie
from markregister.web import aar_valg

router = APIRouter()
DbDep = Annotated[Session, Depends(get_session)]


@router.get("/bedrift/tilskud", response_class=HTMLResponse)
def page(
    request: Request,
    db: DbDep,
    saeson: int | None = None,
    scenarie: int | None = None,
    drift: str = "konv",
):
    years = marker.years_with_fields(db)
    year = saeson or aar_valg.pick(request, years, years[0] if years else marker.default_year())
    found = list(db.scalars(select(Scenarie).where(Scenarie.saeson == year).order_by(Scenarie.id)))
    chosen = next((s for s in found if s.id == scenarie), None)
    if chosen is not None:
        result = scenarier.evaluate(db, year, scenarier.choices_of(db, chosen.id), chosen.navn)
    else:
        result = markplan.evaluate(db, year, markplan.plan_choices(db, year), "Planen")
    oeko = drift == "oeko"
    return auth.page(
        request,
        "tilskud.html",
        {
            "saeson": year,
            "years": years,
            "scenarier": found,
            "valgt": chosen,
            "oeko": oeko,
            "o": tilskud.overview(db, year, result.marker, oeko),
            "MET": tilskud.MET,
            "NEAR": tilskud.NEAR,
        },
    )
