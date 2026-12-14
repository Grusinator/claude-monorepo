"""The field plan (markplan) and the assumptions the farm can change (V25)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from markregister import antagelser, auth, goedning, marker, markplan
from markregister.db import get_session
from markregister.web import aar_valg

router = APIRouter()
DbDep = Annotated[Session, Depends(get_session)]


def _page(request, db, year, message=None):
    result = markplan.evaluate(db, year, markplan.plan_choices(db, year), "Planen")
    return auth.page(
        request, "markplan.html", {"saeson": year, "result": result, "message": message}
    )


@router.get("/bedrift/markplan", response_class=HTMLResponse)
def page(request: Request, db: DbDep, saeson: int | None = None, besked: str | None = None):
    """The calculation per dyrkningsområde, to read; the choices are made on Afgrødeplan
    (PO 2026-12-13)."""
    years = marker.years_with_fields(db)
    year = saeson or aar_valg.pick(request, years, years[0] if years else marker.default_year())
    return _page(request, db, year, message=besked)


@router.post("/bedrift/markplan")
def old_save(saeson: int | None = None):
    """The form moved to Afgrødeplan (PO 2026-12-13)."""
    return RedirectResponse("/plan/bord" + (f"?saeson={saeson}" if saeson else ""), 303)


def _manure(db) -> dict | None:
    """P15: the farm's manure in the newest season with fields, and the catch crop's effect it
    gives."""
    years = marker.years_with_fields(db)
    if not years:
        return None
    a = antagelser.of(db)
    kg = goedning.manure_n_per_ha(db, years[0])
    over = kg > a.MANURE_HIGH_KG_N_HA
    table = a.CATCH_CROP_EFFECT_HIGH if over else a.CATCH_CROP_EFFECT
    return {"aar": years[0], "kg": kg, "over": over, "graense": a.MANURE_HIGH_KG_N_HA,
            "sand": table["sand"], "ler": table["ler"]}  # fmt: skip


def _assumptions(request, db, error=None, status=200, message=None, entered=None):
    return auth.page(
        request,
        "antagelser.html",
        {
            "groups": antagelser.listing(db),
            "gylle": _manure(db),
            "error": error,
            "message": message,
            "entered": entered or {},
        },
        status,
    )


@router.get("/viden/antagelser", response_class=HTMLResponse)
def assumptions(request: Request, db: DbDep, besked: str | None = None):
    return _assumptions(request, db, message=besked)


@router.post("/viden/antagelser", response_class=HTMLResponse)
async def save_assumptions(request: Request, db: DbDep):
    """Changed numbers are saved with the reason; a value equal to the standard removes the
    change, and the reset button puts one value back."""
    form = await request.form()
    user_id = request.state.user.id
    key = form.get("nulstil")
    if key:
        before = antagelser.reset(db, key)
        if before is not None:
            auth.audit(db, request, "antagelse_nulstillet", user_id, {key: None}, {key: before})
            db.commit()
        return RedirectResponse(
            "/viden/antagelser?besked=Sat tilbage til standard.", status_code=303
        )
    reason = form.get("begrundelse")
    entered = {i.key: form.get(f"v_{i.key}") for i in antagelser.ITEMS if f"v_{i.key}" in form}
    before, after = {}, {}
    try:
        for k, text in entered.items():
            if text is None or not str(text).strip():
                continue
            done = antagelser.change(db, k, str(text), reason, user_id)
            if done:
                before[k], after[k] = done
    except antagelser.AssumptionError as e:
        db.rollback()
        db.info.pop("antagelser", None)
        return _assumptions(request, db, error=str(e), status=422, entered=entered)
    if not after:
        return RedirectResponse("/viden/antagelser?besked=Ingen ændringer.", status_code=303)
    auth.audit(db, request, "antagelse_aendret", user_id, after | {"begrundelse": reason}, before)
    db.commit()
    n = len(after)
    text = "1 antagelse er ændret." if n == 1 else f"{n} antagelser er ændret."
    return RedirectResponse(f"/viden/antagelser?besked={text}", status_code=303)
