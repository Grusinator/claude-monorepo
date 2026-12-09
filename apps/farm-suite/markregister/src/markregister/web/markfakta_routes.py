"""Facts about each field from SGAV (V1, V2, V10): the page under Marker."""

from typing import Annotated

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from markregister import auth, marker, markfakta, satellit
from markregister.db import get_session
from markregister.web import aar_valg

router = APIRouter()
DbDep = Annotated[Session, Depends(get_session)]


def _year(request, db, saeson):
    years = marker.years_with_fields(db)
    return saeson or aar_valg.pick(request, years, years[0] if years else marker.default_year())


@router.get("/bedrift/markdata", response_class=HTMLResponse)
def page(
    request: Request,
    db: DbDep,
    saeson: int | None = None,
    besked: str | None = None,
    fejl: str | None = None,
):
    year = _year(request, db, saeson)
    rows = markfakta.per_field(db, year)
    quota = sum(float(r.f.kvote_kg) for r in rows if r.f and r.f.kvote_kg is not None)
    area = sum(r.areal_ha for r in rows if r.f and r.f.kvote_kg is not None)
    return auth.page(
        request,
        "markdata.html",
        {
            "saeson": year,
            "rows": rows,
            "jb_names": markfakta.JB_NAMES,
            "kvote_kg": quota,
            "kvote_ha": area,
            "message": besked,
            "error": fejl,
            "satellit": satellit.last_run(db),
            "satellit_koerer": satellit.running(db),
        },
    )


@router.post("/bedrift/markdata/hent")
def fetch(request: Request, db: DbDep, saeson: int | None = None):
    year = _year(request, db, saeson)
    try:
        n = markfakta.fetch(db, year)
    except markfakta.FactsError as e:
        db.rollback()
        return RedirectResponse(f"/bedrift/markdata?saeson={year}&fejl={e}", status_code=303)
    auth.audit(db, request, "markdata_hentet", request.state.user.id, {"saeson": year, "marker": n})
    db.commit()
    return RedirectResponse(
        f"/bedrift/markdata?saeson={year}&besked=Markdata er hentet for {n} marker.",
        status_code=303,
    )


@router.post("/bedrift/markdata/{version_id}/jb")
def set_jb(request: Request, db: DbDep, version_id: int, jb: Annotated[str, Form()] = ""):
    try:
        f = markfakta.set_jb(db, version_id, int(jb or 0))
    except (markfakta.FactsError, ValueError) as e:
        db.rollback()
        return RedirectResponse(f"/bedrift/markdata?fejl={e}", status_code=303)
    auth.audit(
        db,
        request,
        "jordtype_rettet",
        request.state.user.id,
        {"markversion": version_id, "jb": f.dominerende_jb},
    )
    db.commit()
    return RedirectResponse("/bedrift/markdata?besked=Jordtypen er rettet.", status_code=303)
