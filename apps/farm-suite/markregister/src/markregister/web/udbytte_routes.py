"""Yields (V6): history per field and year with the statistics, older years typed in."""

from decimal import Decimal, InvalidOperation
from typing import Annotated

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister import auth, marker, striber, udbytte, udbyttemodel
from markregister.db import get_session
from markregister.models import Mark
from markregister.web import aar_valg

router = APIRouter()
DbDep = Annotated[Session, Depends(get_session)]
Text = Annotated[str, Form()]
# Danmarks Statistik's areas for yields (HST77)
AREAS = (
    "Hele landet",
    "Region Hovedstaden",
    "Region Sjælland",
    "Region Syddanmark",
    "Landsdel Fyn",
    "Landsdel Sydjylland",
    "Region Midtjylland",
    "Landsdel Østjylland",
    "Landsdel Vestjylland",
    "Region Nordjylland",
    "Landsdel Bornholm",
)


def _page(request, db, error=None, status=200, message=None, saeson=None):
    farm = marker.default_farm(db)
    years = marker.years_with_fields(db)
    year = saeson or aar_valg.pick(request, years, years[0] if years else marker.default_year())
    used, groups = striber.crops_for_picker(db)
    from markregister import display

    return auth.page(
        request,
        "udbytte.html",
        {
            "rows": udbytte.history(db, farm),
            "saeson": year,
            "estimates": udbyttemodel.per_field(db, farm, year) if year else [],
            "farm": farm,
            "area": farm.statistik_omraade or udbytte.WHOLE_COUNTRY,
            "areas": AREAS,
            "has_stats": bool(
                udbytte.statistics(db, farm.statistik_omraade or udbytte.WHOLE_COUNTRY)
            ),
            "fields": db.execute(
                select(Mark.id, Mark.marknr, Mark.navn).order_by(Mark.marknr)
            ).all(),
            "used_crops": used,
            "crop_groups": groups,
            "group_labels": {g: label for g, (label, _) in display.CROP_GROUPS.items()},
            "error": error,
            "message": message,
        },
        status,
    )


@router.get("/bedrift/udbytte", response_class=HTMLResponse)
def page(request: Request, db: DbDep, besked: str | None = None, saeson: int | None = None):
    return _page(request, db, message=besked, saeson=saeson)


def _dec(text: str, label: str) -> Decimal | None:
    t = (text or "").strip().replace(",", ".")
    if not t:
        return None
    try:
        return Decimal(t)
    except InvalidOperation as e:
        raise udbytte.YieldError(f"{label} skal være et tal.") from e


@router.post("/bedrift/udbytte", response_class=HTMLResponse)
def add(
    request: Request,
    db: DbDep,
    mark_id: Text = "",
    aar: Text = "",
    afgroede: Text = "",
    t_ha: Text = "",
    vand: Text = "",
    metode: Text = "skoen",
    note: Text = "",
):
    try:
        try:
            ids = int(mark_id), int(aar), int(afgroede)
        except ValueError as e:
            raise udbytte.YieldError("Vælg mark, år og afgrøde.") from e
        amount = _dec(t_ha, "Udbyttet")
        if amount is None:
            raise udbytte.YieldError("Skriv udbyttet i t/ha.")
        row = udbytte.add(
            db,
            *ids,
            amount,
            _dec(vand, "Vand %"),
            metode if metode in ("skoen", "laes", "vejet") else "skoen",
            " ".join(note.split())[:500] or None,
            request.state.user.id,
        )
    except udbytte.YieldError as e:
        db.rollback()
        return _page(request, db, error=str(e), status=422)
    auth.audit(
        db,
        request,
        "udbytte_gemt",
        request.state.user.id,
        {"udbytte": row.id, "t_ha": str(row.t_ha)},
    )
    db.commit()
    return RedirectResponse("/bedrift/udbytte?besked=Udbyttet er gemt.", status_code=303)


@router.post("/bedrift/udbytte/statistik", response_class=HTMLResponse)
def fetch_statistics(request: Request, db: DbDep, omraade: Text = "Hele landet"):
    if omraade not in AREAS:
        return _page(request, db, error="Vælg et område fra listen.", status=422)
    farm = marker.default_farm(db)
    try:
        n = udbytte.fetch_statistics(db, omraade)
    except udbytte.YieldError as e:
        db.rollback()
        return _page(request, db, error=f"Danmarks Statistik svarede ikke: {e}", status=502)
    farm.statistik_omraade = omraade
    auth.audit(
        db, request, "statistik_hentet", request.state.user.id, {"omraade": omraade, "tal": n}
    )
    db.commit()
    return RedirectResponse(
        f"/bedrift/udbytte?besked={n} gennemsnitsudbytter for {omraade} er hentet.", status_code=303
    )
