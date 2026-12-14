"""P10 part 2: the page where a crop's nitrogen response is fitted to measured points."""

from decimal import Decimal
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from markupsafe import Markup
from sqlalchemy.orm import Session

from markregister import afgroedeprofiler as P
from markregister import antagelser, auth, kvaelstofkurver, priser
from markregister.db import get_session

router = APIRouter()
DbDep = Annotated[Session, Depends(get_session)]
FORMS = {"oeko": "Økologisk", "konv": "Konventionel"}


def _page(request, db, key, form, *, points="", model=None, preview=None, note="",
          error=None, message=None, status=200):  # fmt: skip
    profile = P.PROFILES.get(key) or P.PROFILES["vinterhvede"]
    own = kvaelstofkurver.saved(db, profile.key, form)
    current = kvaelstofkurver.curve_for(db, profile.koder[0], form)
    shown = preview.kurve if preview else current
    price = priser.price_for(db, profile.koder[0], priser.plan_prices(db), form,
                             public=priser.public_prices(db, form))  # fmt: skip
    n_kr = Decimal(str(antagelser.of(db).N_KR_PER_KG))
    opt = shown.optimum(price.kr_pr_t, n_kr) if price else None
    pts = (
        kvaelstofkurver.parse_points(points)
        if preview
        else [tuple(p) for p in (own.punkter if own else [])]
    )
    marks = [("optimum", opt)] if opt else []
    if not points and own:
        points = "\n".join(f"{n:g}; {str(y).replace('.', ',')}" for n, y in own.punkter)
    return auth.page(request, "kvaelstofkurver.html", {
        "profiles": P.PROFILES, "profile": profile, "form": form, "forms": FORMS,
        "models": P.MODELS, "model": model or (own.model if own else current.model),
        "own": own, "curve": shown, "preview": preview, "points": points,
        "note": note or (own.note if own else ""),
        "chart": Markup(kvaelstofkurver.svg(shown, pts, marks)),
        "price": price, "n_kr": n_kr, "optimum": opt,
        "error": error, "message": message,
    }, status)  # fmt: skip


@router.get("/viden/kvaelstofkurver", response_class=HTMLResponse)
def page(request: Request, db: DbDep, afgroede: str = "vinterhvede", form: str | None = None,
         besked: str | None = None):  # fmt: skip
    form = form if form in FORMS else priser.farm_form(db)
    return _page(request, db, afgroede, form, message=besked)


@router.post("/viden/kvaelstofkurver", response_class=HTMLResponse)
def post(
    request: Request,
    db: DbDep,
    afgroede: Annotated[str, Form()],
    form: Annotated[str, Form()],
    handling: Annotated[str, Form()],
    model: Annotated[str, Form()] = "kvadratisk_plateau",
    punkter: Annotated[str, Form()] = "",
    note: Annotated[str, Form()] = "",
):
    form = form if form in FORMS else "oeko"
    back = f"/viden/kvaelstofkurver?afgroede={quote(afgroede)}&form={form}"
    if handling == "nulstil":
        kvaelstofkurver.reset(db, afgroede, form)
        auth.audit(db, request, "kvaelstofkurve_nulstillet", request.state.user.id,
                   {"afgroede": afgroede, "form": form})  # fmt: skip
        db.commit()
        return RedirectResponse(back + "&besked=" + quote("Den antagne kurve bruges igen."), 303)
    try:
        pts = kvaelstofkurver.parse_points(punkter)
        fit = kvaelstofkurver.fit(pts, model)
        if handling == "gem":
            kvaelstofkurver.save(db, afgroede, form, fit, pts, note.strip()[:300])
            what = {"afgroede": afgroede, "form": form, "model": model, "r2": fit.r2}
            auth.audit(db, request, "kvaelstofkurve_gemt", request.state.user.id, what)
            db.commit()
            return RedirectResponse(back + "&besked=" + quote("Kurven er gemt for afgrøden."), 303)
    except kvaelstofkurver.KurveError as e:
        db.rollback()
        return _page(request, db, afgroede, form, points=punkter, model=model, note=note,
                     error=str(e), status=422)  # fmt: skip
    return _page(request, db, afgroede, form, points=punkter, model=model, preview=fit, note=note)
