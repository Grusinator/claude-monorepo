"""The season plan as a table (P4), choosing areas for a new pass (P5) and copying passes (P6)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Form, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from markregister import auth, display, marker, plan, saasaed, saesonplan, striber
from markregister.db import get_session
from markregister.web import aar_valg
from markregister.web.plan_routes import WORK_TYPES

router = APIRouter()
DbDep = Annotated[Session, Depends(get_session)]


@router.get("/plan/saeson", response_class=HTMLResponse)
def season_page(
    request: Request,
    db: DbDep,
    saeson: int | None = None,
    aar: int | None = None,
    kopieret: int | None = None,
    planlagt: int | None = None,
):
    years = marker.years_with_fields(db)
    if not years:
        return RedirectResponse("/bedrift", status_code=303)
    wanted = saeson if saeson is not None else aar
    year = wanted if wanted in years else aar_valg.pick(request, years, years[0])
    rows = saesonplan.areas(db, year)
    used, groups = striber.crops_for_picker(db)
    own_seed, own_catch = saasaed.for_crop_picker(db)
    return auth.page(
        request,
        "saesonplan.html",
        {
            "aar": year,
            "rows": rows,
            "totals": saesonplan.totals(rows),
            "total_ha": sum(r.areal_ha for r in rows),
            "work_types": WORK_TYPES,
            "used_crops": used,
            "crop_groups": groups,
            "groups": display.CROP_GROUPS,
            "group_labels": {g: label for g, (label, _) in display.CROP_GROUPS.items()},
            "own_seed": own_seed,
            "catch_crops": list(dict.fromkeys([*own_catch, *striber.CATCH_CROP_SUGGESTIONS])),
            "kopieret": kopieret,
            "planlagt": planlagt,
        },
    )


def _copy_page(
    request: Request,
    db: Session,
    year: int,
    targets: list[int],
    source: int | None,
    error: str | None = None,
):
    rows = saesonplan.areas(db, year)
    chosen = [r for r in rows if r.id in set(targets)]
    if not chosen:
        return RedirectResponse(f"/plan/saeson?saeson={year}", status_code=303)
    found = None
    if source is not None:
        try:
            found = saesonplan.candidates(db, year, source, [r.id for r in chosen])
        except plan.PlanError as e:
            error = error or str(e)
    before = saesonplan.areas(db, year - 1)
    return auth.page(
        request,
        "plan_kopier.html",
        {
            "aar": year,
            "chosen": chosen,
            "chosen_ha": sum(r.areal_ha for r in chosen),
            "source": source,
            "found": found,
            "error": error,
            # only areas that have something to copy
            "sources": [
                (year - 1, [(r, len(r.planlagt) + r.udfoert) for r in before]),
                (year, [(r, len(r.planlagt)) for r in rows if r not in chosen]),
            ],
        },
        status=422 if error else 200,
    )


@router.get("/plan/kopier", response_class=HTMLResponse)
def copy_page(
    request: Request,
    db: DbDep,
    aar: int,
    omraade: Annotated[list[int] | None, Query()] = None,
    fra: int | None = None,
):
    return _copy_page(request, db, aar, omraade or [], fra)


@router.post("/plan/kopier", response_class=HTMLResponse)
def copy_passes(
    request: Request,
    db: DbDep,
    aar: Annotated[int, Form()],
    fra: Annotated[int, Form()],
    omraade: Annotated[list[int] | None, Form()] = None,
    koersel: Annotated[list[int] | None, Form()] = None,
):
    try:
        created = saesonplan.copy(db, aar, fra, omraade or [], koersel or [], request.state.user.id)
    except plan.PlanError as e:
        db.rollback()
        return _copy_page(request, db, aar, omraade or [], fra, str(e))
    auth.audit(
        db,
        request,
        "plan_kopieret",
        request.state.user.id,
        {
            "saeson": aar,
            "fra_omraade": fra,
            "til_omraader": omraade,
            "kopier_af": koersel,
            "aktiviteter": [a.id for a in created],
        },
    )
    db.commit()
    return RedirectResponse(f"/plan/saeson?saeson={aar}&kopieret={len(created)}", status_code=303)
