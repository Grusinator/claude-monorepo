"""Sales and prices (V17): buyers and prices per crop."""

from datetime import date
from decimal import InvalidOperation
from typing import Annotated

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from markregister import auth, display, priser, striber
from markregister.db import get_session
from markregister.web.goedning_routes import danish_number

router = APIRouter()
DbDep = Annotated[Session, Depends(get_session)]
Text = Annotated[str, Form()]


def _page(request, db, error=None, status=200, message=None):
    used, groups = striber.crops_for_picker(db)
    return auth.page(
        request,
        "priser.html",
        {
            "prices": priser.history(db),
            "plan_prices": sorted(priser.plan_prices(db).values(), key=lambda p: p.afgroede),
            "public": {f: priser.public_prices(db, f) for f in priser.FORM_NAMES},
            "buyers": priser.buyers(db),
            "forms": priser.FORM_LABELS,
            "used_crops": used,
            "crop_groups": groups,
            "group_labels": {g: label for g, (label, _) in display.CROP_GROUPS.items()},
            "today": date.today().isoformat(),
            "error": error,
            "message": message,
        },
        status,
    )


@router.get("/priser", response_class=HTMLResponse)
def page(request: Request, db: DbDep, besked: str | None = None):
    return _page(request, db, message=besked)


def _text(t: str, n: int) -> str | None:
    return " ".join((t or "").split())[:n] or None


@router.post("/priser", response_class=HTMLResponse)
def add_price(
    request: Request,
    db: DbDep,
    afgroede: Text = "",
    dato: Text = "",
    kr_pr_t: Text = "",
    form: Text = "frit",
    aftager_id: Text = "",
    kvalitet: Text = "",
    note: Text = "",
):
    try:
        try:
            kode, day, kr = int(afgroede), date.fromisoformat(dato), danish_number(kr_pr_t)
            buyer = int(aftager_id) if aftager_id else None
        except (ValueError, InvalidOperation) as e:
            raise priser.PriceError("Udfyld afgrøde, dato og pris pr. ton (et tal).") from e
        price = priser.add_price(
            db, kode, day, kr, form, buyer, _text(kvalitet, 200), _text(note, 500),
            request.state.user.id,
        )  # fmt: skip
    except priser.PriceError as e:
        db.rollback()
        return _page(request, db, error=str(e), status=422)
    auth.audit(
        db, request, "pris_gemt", request.state.user.id,
        {"salgspris": price.id, "afgroede": price.afgroede_kode, "kr_pr_t": str(price.kr_pr_t)},
    )  # fmt: skip
    db.commit()
    return RedirectResponse("/priser?besked=Prisen er gemt.", status_code=303)


@router.post("/priser/aftager", response_class=HTMLResponse)
def add_buyer(request: Request, db: DbDep, navn: Text = "", note: Text = ""):
    try:
        buyer = priser.add_buyer(db, navn, _text(note, 500))
    except priser.PriceError as e:
        db.rollback()
        return _page(request, db, error=str(e), status=422)
    auth.audit(db, request, "aftager_oprettet", request.state.user.id, {"aftager": buyer.navn})
    db.commit()
    return RedirectResponse(f"/priser?besked={buyer.navn} er oprettet.", status_code=303)


@router.post("/priser/{price_id}/slet", response_class=HTMLResponse)
def delete_price(request: Request, db: DbDep, price_id: int):
    try:
        priser.delete_price(db, price_id)
    except priser.PriceError as e:
        db.rollback()
        return _page(request, db, error=str(e), status=404)
    auth.audit(db, request, "pris_slettet", request.state.user.id, {"salgspris": price_id})
    db.commit()
    return RedirectResponse("/priser?besked=Prisen er slettet.", status_code=303)


@router.post("/priser/offentlige", response_class=HTMLResponse)
def fetch_public(request: Request, db: DbDep):
    try:
        n = priser.fetch_public(db)
    except priser.PriceError as e:
        db.rollback()
        return _page(request, db, error=f"Danmarks Statistik svarede ikke: {e}", status=502)
    auth.audit(db, request, "priser_hentet", request.state.user.id, {"tal": n})
    db.commit()
    return RedirectResponse(
        f"/priser?besked={n} månedspriser fra Danmarks Statistik er hentet.", status_code=303
    )
