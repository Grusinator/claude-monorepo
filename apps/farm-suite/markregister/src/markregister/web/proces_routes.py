"""P10 part 5: "Plan {år}", the five planning steps on one page."""

from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister import auth, goedning, inputs, marker, plan, proces
from markregister.db import get_session
from markregister.models import Afgroede
from markregister.web import aar_valg

router = APIRouter()
DbDep = Annotated[Session, Depends(get_session)]


def _fertilisers(db):
    return [i for i in inputs.active(db, plan.NEEDS_INPUT["goedskning"])
            if goedning.per_unit(i).get("n")]  # fmt: skip


@router.get("/plan/trin", response_class=HTMLResponse)
def page(request: Request, db: DbDep, saeson: int | None = None, besked: str | None = None):
    years = marker.years_with_fields(db)
    year = saeson or aar_valg.pick(request, years, years[0] if years else marker.default_year())
    return auth.page(request, "plan_trin.html", {
        "saeson": year, "steps": proces.steps(db, year), "message": besked,
        "fields": proces.template_choices(db, year), "fertilisers": _fertilisers(db),
        "names": dict(db.execute(select(Afgroede.kode, Afgroede.navn)).all()),
    })  # fmt: skip


@router.post("/plan/trin", response_class=HTMLResponse)
async def post(request: Request, db: DbDep):
    form = await request.form()
    try:
        year = int(form.get("saeson", ""))
    except ValueError:
        return RedirectResponse("/plan/trin", status_code=303)
    action = form.get("handling") or ""
    user = request.state.user.id
    if action.startswith("godkend:") and action[8:].isdigit() and int(action[8:]) in proces.NAMES:
        nr = int(action[8:])
        proces.approve(db, year, nr, user)
        auth.audit(db, request, "plan_trin_godkendt", user, {"saeson": year, "trin": nr})
        db.commit()
        msg = f"Trin {nr}, {proces.NAMES[nr].lower()}, er godkendt."
    elif action == "lav":
        chosen = {v.mark_id: form.get(f"skabelon_{v.mark_id}") or ""
                  for v, _, _ in proces.template_choices(db, year)}  # fmt: skip
        text = form.get("goedning") or ""
        made = proces.make_field_plan(db, year, chosen, int(text) if text.isdigit() else None, user)
        auth.audit(db, request, "markplan_fra_skabeloner", user,
                   {"saeson": year, "koersler": made.koersler, "marker": made.marker})  # fmt: skip
        db.commit()
        msg = f"{made.koersler} kørsler lavet fra skabelonerne."
        if made.mangler:
            more = len(made.mangler) - 5
            msg += (
                " Udeladt: "
                + " ".join(made.mangler[:5])
                + (f" (og {more} mere)" if more > 0 else "")
            )
    else:
        return RedirectResponse(f"/plan/trin?saeson={year}", status_code=303)
    return RedirectResponse(f"/plan/trin?saeson={year}&besked={quote(msg)}", status_code=303)
