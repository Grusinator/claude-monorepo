"""Weather (V5): the page under Marker, fetching from DMI, and the forecast for Drift."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from markregister import auth, marker, vejr
from markregister.db import get_session
from markregister.models import Bedrift
from markregister.web import aar_valg

router = APIRouter()
DbDep = Annotated[Session, Depends(get_session)]


def _farm(db: Session) -> Bedrift:
    return marker.default_farm(db)  # the active farm (row-level security)


@router.get("/bedrift/vejr", response_class=HTMLResponse)
def page(
    request: Request,
    db: DbDep,
    saeson: int | None = None,
    besked: str | None = None,
    fejl: str | None = None,
):
    years = marker.years_with_fields(db)
    year = saeson or aar_valg.pick(request, years, years[0] if years else marker.default_year())
    farm = _farm(db)
    return auth.page(request, "vejr.html", {
        "saeson": year,
        "farm": farm,
        "season": vejr.season(db, farm, year),
        "message": besked,
        "error": fejl,
    })  # fmt: skip


@router.post("/bedrift/vejr/hent")
def fetch(request: Request, db: DbDep):
    farm = _farm(db)
    try:
        n = vejr.refresh(db, farm)
    except vejr.WeatherError as e:
        db.rollback()
        return RedirectResponse(f"/bedrift/vejr?fejl={e}", status_code=303)
    auth.audit(db, request, "vejr_hentet", request.state.user.id, {"vaerdier": n})
    db.commit()
    return RedirectResponse(f"/bedrift/vejr?besked={n} vejrværdier er hentet.", status_code=303)


@router.get("/api/vejr/prognose")
def forecast(db: DbDep):
    days = vejr.forecast(db)
    if days is None:
        return {"dage": []}
    return {
        "dage": [
            {"dato": d.dato.isoformat(), "min": d.temp_min, "max": d.temp_max, "mm": d.nedboer_mm}
            for d in days
        ]
    }
