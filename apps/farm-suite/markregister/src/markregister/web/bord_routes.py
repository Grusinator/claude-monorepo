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

from markregister import (
    afgroedeprofiler,
    antagelser,
    auth,
    blandinger,
    bord,
    efterafgroeder,
    marker,
    markplan,
    plan,
    proces,
    saasaed,
    striber,
    vanding,
    vandingsbehov,
    vandingsplan,
    vejr,
)
from markregister.db import get_session
from markregister.markplan import Choice
from markregister.models import Input
from markregister.web import aar_valg

router = APIRouter()
DbDep = Annotated[Session, Depends(get_session)]


def _locks(form, areas) -> dict:
    """The lock per area (P10). P16: can it be irrigated is set on Markgrænser, and the water
    follows the weather (vandingsbehov), so neither is on the board."""
    return {a: {"ja": True, "nej": False}.get(form.get(f"laas_{a}") or "")
            for a in areas if f"laas_{a}" in form}  # fmt: skip


def catch_options(db, extra=()) -> list[tuple[str, list[str]]]:
    """P16: the catch crops to pick from, grouped: the farm's catch-crop mixtures, its other
    catch-crop seed, the common ones; and any name already on the board."""
    mixes = blandinger.blend_ids(db)
    _, own = saasaed.for_crop_picker(db)
    ids = dict(db.execute(select(Input.navn, Input.id).where(Input.type == "froe")).all())
    blends = [n for n in own if ids.get(n) in mixes]
    seed = [n for n in own if n not in blends]
    common = [n for n in striber.CATCH_CROP_SUGGESTIONS if n not in own]
    known = set(own) | set(common)
    other = [n for n in dict.fromkeys(extra) if n and n not in known]
    groups = [("Blandinger", blends), ("Egen frø", seed), ("Almindelige", common),
              ("Andre", other)]  # fmt: skip
    return [(g, names) for g, names in groups if names]


def _form_state(form, ids) -> tuple[dict, dict, dict]:
    """The board's changes, chosen kg N and texts (variety, catch crop) per area from the form."""
    changes, n, texts = {}, {}, {}
    for m in ids:
        text = form.get(f"kode_{m}")
        kode = int(text) if text and text.isdigit() else None
        catch = " ".join((form.get(f"efter_{m}") or "").split())[:100]
        sort = " ".join((form.get(f"sort_{m}") or "").split())[:100]
        changes[m] = Choice(kode, bool(form.get(f"vandes_{m}")), bool(catch))
        texts[m] = bord.Text(sort, catch)
        try:
            given, shown = Decimal(form.get(f"n_{m}") or ""), Decimal(form.get(f"n0_{m}") or "-1")
        except InvalidOperation:
            continue
        if given != shown or form.get(f"nsat_{m}"):
            n[m] = max(Decimal(0), min(given, Decimal(600)))
    return changes, n, texts


def _page(request, db, year, changes=None, n=None, suggestions=None, message=None, error=None,
          status=200, notes=(), texts=None):  # fmt: skip
    ctx = markplan.Context(db, year)
    board = bord.compute(db, year, changes or {}, n or {}, ctx, texts)
    choices = {r.id: r.valg for r in board.rows}
    names = ctx.names
    crops = {p.koder[0]: names.get(p.koder[0], p.navn) for p in afgroedeprofiler.PROFILES.values()}
    own_seed, _ = saasaed.for_crop_picker(db)
    mixes = blandinger.intercrops(db)
    for k in [s.afgroede_kode for s in [*own_seed, *mixes]] + [
        k for r in board.rows for k in (r.valg.kode, r.plan.afgroede_kode)
    ]:
        if k is not None:
            crops.setdefault(k, names.get(k, str(k)))
    panels = {}
    for r in board.rows:
        p = bord.curve_panel(db, year, r.id, r.kladde.n_kg_ha, r.valg.kode, ctx)
        if p is not None:
            p.svg = Markup(p.svg)
            panels[r.id] = p
    irrigable = any(r.kladde.kan_vandes for r in board.rows)
    return auth.page(request, "bord.html", {
        "saeson": year, "board": board, "crops": dict(sorted(crops.items(), key=lambda c: c[1])),
        "panels": panels, "work": bord.work(db, year, choices), "suggestions": suggestions,
        "message": message, "error": error,
        "n_sat": set((n or {}).keys()), "notes": notes,
        "a": antagelser.of(db), "irrigator": ctx.irrigator,
        "vandinger": vandingsplan.counts(db, year),  # P17: irrigations in Driftsplan per area
        "vejr_mangler": vandingsbehov.missing_history(db, year) if irrigable else [],
        "catch_options": catch_options(db, [r.tekst.efterafgroede for r in board.rows]),
        "own_seed": own_seed,
        "mixes": mixes,
        "efter_kilde": efterafgroeder.SOURCE,
        "efter_adv": efterafgroeder.for_board(
            db, year, [(r.id, r.mark_id, r.valg.kode, r.tekst.efterafgroede) for r in board.rows]
        ),
        "mangler": (m := proces.missing(db, year))[2] + m[3],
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
    ctx = markplan.Context(db, year)
    ids = [o.id for o, _, _ in ctx.units]
    changes, n, texts = _form_state(form, ids)
    facts_done = bord.apply_locks(db, _locks(form, ids))  # counts at once, kept only if saved
    action = form.get("handling") or "regn"
    suggestions, notes = None, []
    if action == "hent_vejr":  # P16: DMI's past seasons for the irrigation norm
        db.rollback()  # the board's locks are not saved by fetching the weather
        try:
            got = vandingsbehov.fetch_history(db, year)
        except (vejr.WeatherError, vanding.WaterError) as e:
            db.rollback()
            return _page(request, db, year, changes, n, error=str(e), status=502, texts=texts)
        db.commit()  # weather is shared data, kept whether or not the board is saved
        bord.apply_locks(db, _locks(form, ids))
        return _page(request, db, year, changes, n, texts=texts,
                     message=f"Hentet {got} dagsværdier fra DMI til vandingsnormen.")  # fmt: skip
    if action.startswith("tag:") or action == "foreslaa":
        draft = bord.draft(db, year, changes)
        try:
            suggestions = bord.suggestions(db, year, draft, notes=notes, texts=texts)
        except bord.NoSolution as e:
            return _page(request, db, year, changes, n, error=str(e), texts=texts)
        if action.startswith("tag:"):
            take = next((c for c in suggestions if str(c.id) == action[4:]), None)
            if take is not None:
                changes[take.id] = take.til
                if not take.til.efterafgroede:
                    texts[take.id] = texts[take.id]._replace(efterafgroede="")
                elif take.efter_navn:  # P14: the catch crop the optimiser chose
                    texts[take.id] = texts[take.id]._replace(efterafgroede=take.efter_navn)
                elif not texts[take.id].efterafgroede:
                    texts[take.id] = texts[take.id]._replace(efterafgroede="Efterafgrøde")
                suggestions = [c for c in suggestions if c is not take]
    elif action == "gem":
        try:
            done = bord.save(db, year, changes, n, texts)
            done += [f for f in facts_done if f not in done]
        except plan.PlanError as e:
            db.rollback()
            return _page(request, db, year, changes, n, error=str(e), status=422, texts=texts)
        auth.audit(db, request, "planlaegningsbord_gemt", request.state.user.id,
                   {"saeson": year, "omraader": done})  # fmt: skip
        db.commit()
        msg = f"Gemt i planen: {', '.join(done)}." if done else "Ingen ændringer at gemme."
        return RedirectResponse(f"/plan/bord?saeson={year}&besked={quote(msg)}", 303)
    return _page(request, db, year, changes, n, suggestions, notes=notes, texts=texts)
