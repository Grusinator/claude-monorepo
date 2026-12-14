"""The fællesskema list (O4): per field areas, hectares, crop code and catch crop; CSV too."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, Response
from sqlalchemy.orm import Session

from markregister import auth, indberetning, marker
from markregister.db import get_session
from markregister.web import aar_valg

router = APIRouter()
DbDep = Annotated[Session, Depends(get_session)]


def _year(request: Request, db: Session, saeson: int | None) -> tuple[int, list[int]]:
    years = marker.years_with_fields(db)
    return saeson or aar_valg.pick(
        request, years, years[0] if years else marker.default_year()
    ), years


@router.get("/bedrift/indberetning", response_class=HTMLResponse)
def page(request: Request, db: DbDep, saeson: int | None = None):
    year, years = _year(request, db, saeson)
    fields = indberetning.rows(db, year)
    return auth.page(
        request,
        "indberetning.html",
        {
            "saeson": year,
            "years": years,
            "marker": fields,
            "advarsler": indberetning.warnings(fields),
            "areal": sum((f.areal_ha for f in fields), indberetning.ha2(0)),
        },
    )


@router.get("/bedrift/indberetning.csv")
def download(request: Request, db: DbDep, saeson: int | None = None):
    year, _ = _year(request, db, saeson)
    body = indberetning.as_csv(indberetning.rows(db, year))
    return Response(
        body.encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="faellesskema-{year}.csv"'},
    )
