"""P10 part 4: the planning board page. The draft travels in the form; nothing is saved until
"Gem i planen"."""

from decimal import Decimal, InvalidOperation
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from markupsafe import Markup
from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister import afgroedeprofiler, antagelser, auth, bord, marker, markplan, plan
from markregister.db import get_session
from markregister.markplan import Choice
from markregister.models import MarkVersion
from markregister.web import aar_valg

router = APIRouter()
DbDep = Annotated[Session, Depends(get_session)]
N_MAX = 300


def _facts(form, ids) -> dict:
    """Can be irrigated, mm and the lock per field (P10: moved here from Markplan)."""
    out = {}
    for m in ids:
        text = (form.get(f"mm_{m}") or "").strip()
        if text and not text.isdigit():
            raise plan.PlanError("Vandmængden skal være et helt antal mm.")
        lock = {"ja": True, "nej": False}.get(form.get(f"laas_{m}") or "")
        out[m] = bord.Fact(bool(form.get(f"kan_{m}")), int(text) if text else None, lock)
    return out


def _form_state(form, ids) -> tuple[dict, dict]:
    """The board's changes and chosen kg N from the form."""
    changes, n = {}, {}
    for m in ids:
        text = form.get(f"kode_{m}")
        kode = int(text) if text and text.isdigit() else None
        changes[m] = Choice(kode, bool(form.get(f"vandes_{m}")), bool(form.get(f"efter_{m}")))
        try:
            given, shown = Decimal(form.get(f"n_{m}") or ""), Decimal(form.get(f"n0_{m}") or "-1")
        except InvalidOperation:
            continue
        if given != shown or form.get(f"nsat_{m}"):
            n[m] = max(Decimal(0), min(given, Decimal(600)))
    return changes, n


def _page(request, db, year, changes=None, n=None, suggestions=None, message=None, error=None,
          status=200, notes=()):  # fmt: skip
    ctx = markplan.Context(db, year)
    board = bord.compute(db, year, changes or {}, n or {}, ctx)
    choices = {r.mark_id: r.valg for r in board.rows}
    names = ctx.names
    crops = {p.koder[0]: names.get(p.koder[0], p.navn) for p in afgroedeprofiler.PROFILES.values()}
    for r in board.rows:
        for k in (r.valg.kode, r.plan.afgroede_kode):
            if k is not None:
                crops.setdefault(k, names.get(k, str(k)))
    panels = {}
    for r in board.rows:
        p = bord.curve_panel(db, year, r.mark_id, r.kladde.n_kg_ha, r.valg.kode, ctx)
        if p is not None:
            p.svg = Markup(p.svg)
            panels[r.mark_id] = p
    mm = dict(db.execute(select(MarkVersion.mark_id, MarkVersion.vanding_mm)
                         .where(MarkVersion.saeson == year)).all())  # fmt: skip
    return auth.page(request, "bord.html", {
        "saeson": year, "board": board, "crops": dict(sorted(crops.items(), key=lambda c: c[1])),
        "panels": panels, "work": bord.work(db, year, choices), "suggestions": suggestions,
        "n_max": N_MAX, "message": message, "error": error,
        "n_sat": set((n or {}).keys()), "notes": notes, "mm": mm,
        "standard_mm": antagelser.of(db).IRRIGATION_MM,
    }, status)  # fmt: skip


@router.get("/plan/bord", response_class=HTMLResponse)
def page(request: Request, db: DbDep, saeson: int | None = None, besked: str | None = None):
    years = marker.years_with_fields(db)
    year = saeson or aar_valg.pick(request, years, years[0] if years else marker.default_year())
    return _page(request, db, year, message=besked)


@router.post("/plan/bord", response_class=HTMLResponse)
async def post(request: Request, db: DbDep):
    form = await request.form()
    try:
        year = int(form.get("saeson", ""))
    except ValueError:
        return RedirectResponse("/plan/bord", status_code=303)
    ids = [v.mark_id for v, _ in markplan.Context(db, year).fields]
    changes, n = _form_state(form, ids)
    try:  # the facts count at once (not committed unless saved)
        facts_done = bord.apply_facts(db, year, _facts(form, ids))
    except plan.PlanError as e:
        db.rollback()
        return _page(request, db, year, changes, n, error=str(e), status=422)
    action = form.get("handling") or "regn"
    suggestions, notes = None, []
    if action == "byt":
        try:
            a, b = int(form.get("byt_a") or 0), int(form.get("byt_b") or 0)
        except ValueError:
            a = b = 0
        if a in changes and b in changes and a != b:
            changes = bord.swap(changes, a, b)
    elif action.startswith("tag:") or action == "foreslaa":
        draft = bord.draft(db, year, changes)
        try:
            suggestions = bord.suggestions(db, year, draft, notes=notes)
        except bord.NoSolution as e:
            return _page(request, db, year, changes, n, error=str(e))
        if action.startswith("tag:"):
            take = next((c for c in suggestions if str(c.mark_id) == action[4:]), None)
            if take is not None:
                changes[take.mark_id] = take.til
                suggestions = [c for c in suggestions if c is not take]
    elif action == "gem":
        try:
            done = bord.save(db, year, changes, n)
            done += [f for f in facts_done if f not in done]
        except plan.PlanError as e:
            db.rollback()
            return _page(request, db, year, changes, n, error=str(e), status=422)
        auth.audit(db, request, "planlaegningsbord_gemt", request.state.user.id,
                   {"saeson": year, "marker": done})  # fmt: skip
        db.commit()
        msg = f"Gemt i planen: {', '.join(done)}." if done else "Ingen ændringer at gemme."
        return RedirectResponse(f"/plan/bord?saeson={year}&besked={quote(msg)}", 303)
    return _page(request, db, year, changes, n, suggestions, notes=notes)
