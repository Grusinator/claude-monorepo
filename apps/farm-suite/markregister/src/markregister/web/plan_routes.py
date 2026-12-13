"""The planning page: crops, planned field work with dates, splitting and joining, on the map."""

import json
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Body, Depends, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister import (
    aktiviteter,
    auth,
    behov,
    display,
    ejendom,
    goedning,
    inputs,
    marker,
    maskiner,
    midler,
    omraader,
    plan,
    proces,
    saasaed,
    saesonplan,
    striber,
)
from markregister.config import get_settings
from markregister.db import get_session
from markregister.models import AktivitetOmraade
from markregister.web import aar_valg

router = APIRouter()
# The menu "Kørsel": one form each. "Andet" holds the rest.
WORK_TYPES = [
    ("jordbearbejdning", "Jordbearbejdning"),
    ("goedskning", "Gødning"),
    ("kalkning", "Kalk og andre midler"),
    ("saaning", "Såning"),
    ("hoest", "Høst"),
    ("andet", "Andet"),
]
OTHER_TYPES = [
    ("ukrudtsharvning", "Ukrudtsharvning"),
    ("radrensning", "Radrensning"),
    ("valsning", "Tromling"),
    ("slaet", "Slæt"),
    ("vanding", "Vanding"),
    ("andet", "Andet"),
]
DbDep = Annotated[Session, Depends(get_session)]


def _error(message: str, status: int = 422) -> JSONResponse:
    return JSONResponse({"detail": message}, status_code=status)


def _ids(body: dict, key: str = "omraader") -> list[int]:
    try:
        return [int(i) for i in body.get(key) or []]
    except (TypeError, ValueError) as e:
        raise plan.PlanError("Ugyldigt valg af områder.") from e


@router.get("/plan/behov", response_class=HTMLResponse)
def behov_page(request: Request, db: DbDep, aar: int | None = None, saeson: int | None = None):
    """P8: what the season's planned work needs, per input and per crop and variety."""
    years = marker.years_with_fields(db)
    if not years:
        return RedirectResponse("/bedrift", status_code=303)
    wanted = aar if aar is not None else saeson
    year = wanted if wanted in years else aar_valg.pick(request, years, years[0])
    return auth.page(
        request,
        "behov.html",
        {
            "aar": year,
            "years": years,
            "groups": behov.per_input(db, year),
            "seed": behov.per_crop(db, year),
        },
    )


@router.get("/plan", response_class=HTMLResponse)
def plan_page(
    request: Request,
    db: DbDep,
    aar: int | None = None,
    saeson: int | None = None,
    kopieret: int | None = None,
    planlagt: int | None = None,
    besked: str | None = None,
):
    """Markplan (P11): the map, each area's crop and passes, and the work planned and done."""
    years = marker.years_with_fields(db)
    if not years:
        return RedirectResponse("/bedrift", status_code=303)
    wanted = aar if aar is not None else saeson
    year = wanted if wanted in years else aar_valg.pick(request, years, years[0])
    used, groups = striber.crops_for_picker(db)
    own_seed, own_catch = saasaed.for_crop_picker(db)
    areas = saesonplan.areas(db, year)
    return auth.page(
        request,
        "plan.html",
        {
            "aar": year,
            "areas": areas,
            "groups": display.CROP_GROUPS,
            "kopieret": kopieret,
            "planlagt": planlagt,
            "message": besked,
            # PO 2026-12-13: what the Oversigt page did that is worth keeping
            "mangler": proces.missing(db, year)[4],
            "tpl_fields": proces.template_choices(db, year),
            "fertilisers": _fertilisers(db),
            "years": years,
            "rows": plan.planned(db, year),
            "done": plan.done(db, year),
            "types": plan.PLAN_TYPES,
            "work_types": WORK_TYPES,
            "other_types": OTHER_TYPES,
            "needs_input": plan.NEEDS_INPUT,
            "tools": aktiviteter.TILLAGE_TOOLS,
            "machines": {
                **{t: maskiner.for_work(db, t) for t in maskiner.FOR_WORK},
                "andet": maskiner.active(db),
            },
            "input_groups": inputs.grouped(inputs.active(db), inputs.used_ids(db)),
            "crop_names": {c.kode: c.navn for crops in groups.values() for c in crops},
            "stock": {
                r.input.id: r.beholdning
                for r in goedning.stock(db, None, (*goedning.PAGE_TYPES, *midler.TYPES, "froe"))
            },
            "used_crops": used,
            "crop_groups": groups,
            "group_labels": {g: label for g, (label, _) in display.CROP_GROUPS.items()},
            "own_seed": own_seed,
            "catch_crops": list(dict.fromkeys([*own_catch, *striber.CATCH_CROP_SUGGESTIONS])),
            "seed_codes": saasaed.codes,
            "layers": json.dumps(get_settings().map_layers()),
            "view": json.dumps(ejendom.map_view(db)),
            "colours": json.dumps({g: c for g, (_, c) in display.CROP_GROUPS.items()}),
            "legend": {
                g: v
                for g, v in display.CROP_GROUPS.items()
                if g
                in (
                    "korn",
                    "baelgsaed",
                    "olie",
                    "graes",
                    "groentsager",
                    "kartofler",
                    "roer",
                    "brak",
                    "andet",
                )
            },
        },
    )


@router.post("/api/plan/{aar}/afgroede")
def set_crop(request: Request, db: DbDep, aar: int, body: Annotated[dict, Body()]):
    try:
        crop = striber.parse_crop_form(
            str(body.get("kode") or ""), body.get("sort") or "", body.get("efterafgroede") or "", ""
        )
        names = plan.set_crop(db, aar, _ids(body), crop)
    except (plan.PlanError, striber.StripError) as e:
        db.rollback()
        return _error(str(e))
    auth.audit(
        db,
        request,
        "plan_afgroede",
        request.state.user.id,
        {"saeson": aar, "omraader": names, "kode": crop.kode, "sort": crop.sort},
    )
    db.commit()
    return {"omraader": names}


NUMBERS = {
    "dybde_cm": ("Dybde", True),
    "udsaed_maengde": ("Udsæd", False),
    "raekkeafstand_cm": ("Rækkeafstand", True),
    "vand_l_ha": ("Vandmængde", False),
    "maengde_t": ("Mængde", False),
    "maengde_t_ha": ("Mængde pr. ha", False),
    "halm_baller": ("Antal baller", True),
    "halm_t_balle": ("t pr. balle", False),
    "halm_t": ("Halm i alt", False),
    "vand_pct": ("Vand %", False),
}


def _detaljer(body: dict) -> dict:
    """Details of the kind of work from a form: numbers parsed, empty values left out."""
    raw = dict(body.get("detaljer") or {})
    for key in ("redskab", "dybde_cm"):  # the older flat fields
        if body.get(key) not in (None, ""):
            raw.setdefault(key, body[key])
    out = {}
    for key, value in raw.items():
        if key not in {f for fields in aktiviteter.DETAIL_FIELDS.values() for f in fields}:
            continue
        if value in (None, ""):
            continue
        if key in NUMBERS:
            label, integer = NUMBERS[key]
            try:
                value = aktiviteter.number(str(value), label, integer=integer)
            except aktiviteter.ActivityError as e:
                raise plan.PlanError(str(e)) from e
        elif key == "afgroede_kode":
            try:
                value = int(value)
            except ValueError as e:
                raise plan.PlanError("Vælg en afgrøde fra listen.") from e
        elif key == "vender_jord":
            value = value in (True, "ja", "true", "on", 1, "1")
        else:
            value = str(value)
        out[key] = value
    return out


def _flade(body: dict):
    """The drawn part ("dele": the chosen pieces as GeoJSON in WGS84), or None for the whole."""
    pieces = body.get("dele") or []
    if not pieces:
        return None
    from shapely.ops import unary_union

    try:
        return unary_union([marker.from_wgs84(g) for g in pieces])
    except (marker.FieldError, ValueError, TypeError, KeyError) as e:
        raise plan.PlanError("Det tegnede stykke kunne ikke læses.") from e


def _work(body: dict) -> plan.PlannedWork:
    try:
        day = date.fromisoformat(str(body.get("dato") or ""))
    except ValueError as e:
        raise plan.PlanError("Vælg en dato.") from e
    try:
        end = date.fromisoformat(str(body["dato_til"])) if body.get("dato_til") else None
    except ValueError as e:
        raise plan.PlanError("Den sidste dag er ikke en dato.") from e
    try:
        dose = (
            Decimal(str(body["dosis"]).replace(",", "."))
            if body.get("dosis") not in (None, "")
            else None
        )
        input_id = int(body["input_id"]) if body.get("input_id") not in (None, "") else None
    except (InvalidOperation, ValueError) as e:
        raise plan.PlanError("Dosis og dybde skal være tal.") from e
    try:
        tool = int(body["redskab_id"]) if body.get("redskab_id") not in (None, "") else None
    except (TypeError, ValueError) as e:
        raise plan.PlanError("Vælg en maskine fra listen.") from e
    details = _detaljer(body)
    note = " ".join(str(body.get("note") or "").split())[:500] or None
    kind = str(body.get("maengde_type") or "pr_ha")
    if kind not in goedning.AMOUNT_KINDS:
        raise plan.PlanError("Vælg om mængden er pr. ha, i alt eller kg N pr. ha.")
    return plan.PlannedWork(
        maengde_type=kind,
        maengde=dose if kind != "pr_ha" else None,
        type=str(body.get("type") or ""),
        dato=day,
        dato_til=end,
        input_id=input_id,
        redskab_id=tool,
        dosis_pr_ha=dose if kind == "pr_ha" else None,
        note=note,
        detaljer=details,
        flade=_flade(body),
        status=str(body.get("status") or "planlagt"),
    )


@router.post("/api/plan/{aar}/arbejde")
def plan_work(request: Request, db: DbDep, aar: int, body: Annotated[dict, Body()]):
    try:
        work = _work(body)
        created = plan.plan_work(db, aar, _ids(body), work, request.state.user.id)
    except plan.PlanError as e:
        db.rollback()
        return _error(str(e))
    auth.audit(
        db,
        request,
        "plan_arbejde",
        request.state.user.id,
        {
            "saeson": aar,
            "type": work.type,
            "status": work.status,
            "dato": work.dato.isoformat(),
            "kun_en_del": work.flade is not None,
            "aktiviteter": [a.id for a in created],
        },
    )
    db.commit()
    return {"antal": len(created)}


@router.post("/api/plan/arbejde/{activity_id}/slet")
def delete_work(request: Request, db: DbDep, activity_id: int):
    try:
        a = plan.delete_planned(db, activity_id)
    except plan.PlanError as e:
        db.rollback()
        return _error(str(e))
    auth.audit(
        db, request, "plan_slettet", request.state.user.id, {"aktivitet": a.id, "type": a.type}
    )
    db.commit()
    return {"slettet": a.id}


@router.post("/api/plan/{aar}/del")
def split(request: Request, db: DbDep, aar: int, body: Annotated[dict, Body()]):
    try:
        area_id = int(body.get("omraade"))
        lines = [marker.line_from_wgs84(g) for g in body.get("linjer") or []]
        if body.get("gem"):
            created = plan.split_area(db, aar, area_id, lines)
            named = [(p.navn, omraader.to_shape(p.geometri)) for p in created]
        else:
            named = plan.preview_split(db, aar, area_id, lines)
    except (TypeError, ValueError) as e:  # PlanError and FieldError are ValueErrors
        db.rollback()
        return _error(str(e) or "Ugyldig deling.")
    if body.get("gem"):
        auth.audit(
            db,
            request,
            "plan_delt",
            request.state.user.id,
            {"saeson": aar, "omraade": area_id, "nye": [n for n, _ in named]},
        )
        db.commit()
    return {
        "gemt": bool(body.get("gem")),
        "omraader": [
            {
                "navn": n,
                "areal_ha": round(g.area / 10_000, 2),
                "geometry": marker.to_wgs84_geojson(g),
            }
            for n, g in named
        ],
    }


@router.post("/api/plan/{aar}/saml-omraader")
def merge_areas(request: Request, db: DbDep, aar: int, body: Annotated[dict, Body()]):
    try:
        kept = plan.merge_areas(db, aar, _ids(body))
    except plan.PlanError as e:
        db.rollback()
        return _error(str(e))
    auth.audit(
        db, request, "plan_samlet", request.state.user.id, {"saeson": aar, "omraade": kept.navn}
    )
    db.commit()
    return {"omraade": kept.navn}


@router.post("/api/plan/{aar}/saml-marker")
def merge_fields(request: Request, db: DbDep, aar: int, body: Annotated[dict, Body()]):
    try:
        mark = plan.merge_fields(db, aar, _ids(body))
    except plan.PlanError as e:
        db.rollback()
        return _error(str(e))
    auth.audit(
        db,
        request,
        "plan_marker_samlet",
        request.state.user.id,
        {"saeson": aar, "mark": mark.marknr},
    )
    db.commit()
    return {"mark": mark.marknr}


# --- planned work: edit and carry out; done work: correct (new version) and cancel ---


def _revision(
    body: dict, db: Session | None = None, activity_id: int | None = None
) -> aktiviteter.Revision:
    work = _work({**body, "type": "x", "status": "planlagt"})  # parsed the same way
    try:
        doses = {
            int(k): Decimal(str(v).replace(",", "."))
            for k, v in (body.get("doser") or {}).items()
            if v not in (None, "")
        }
    except (InvalidOperation, ValueError) as e:
        raise plan.PlanError("En dosis skal være et tal.") from e
    if work.dosis_pr_ha is not None and work.input_id:  # the single-input form
        doses.setdefault(work.input_id, work.dosis_pr_ha)
    rev = aktiviteter.Revision(
        dato=work.dato,
        note=work.note,
        dato_til=work.dato_til if "dato_til" in body else aktiviteter.KEEP,
        doser=doses,
        detaljer=work.detaljer,
        flade=work.flade,
        hele=bool(body.get("hele")),
        # a form with the machine field sends it; empty means no machine
        redskab_id=(work.redskab_id or 0) if "redskab_id" in body else None,
    )
    if work.maengde is not None and work.input_id and db is not None:
        # a total or kg N per ha: turned into a dose with the area the pass will cover
        from markregister.models import Input

        item = db.get(Input, work.input_id)
        if item is None:
            raise plan.PlanError("Vælg et input fra kataloget.")
        try:
            area = aktiviteter.revision_area(db, activity_id, rev)
            rev.doser[item.id] = goedning.dose_per_ha(item, work.maengde_type, work.maengde, area)
        except goedning.FertiliserError as e:
            raise plan.PlanError(str(e)) from e
    return rev


@router.post("/api/plan/{aar}/udsnit")
def slices(db: DbDep, aar: int, body: Annotated[dict, Body()]):
    """A temporary copy of the chosen areas, cut by drawn lines: the pieces to choose from.
    Nothing is saved; the chosen pieces become the pass's surface when it is saved.

    With "flade" (the planned part of a pass), the areas are also cut along its edge, and the
    pieces inside it are marked "planlagt": carrying out starts from the plan, not a new line.
    """
    from shapely.ops import unary_union

    try:
        areas = plan._areas(db, aar, _ids(body))
        lines = [marker.line_from_wgs84(g) for g in body.get("linjer") or []]
        whole = unary_union([omraader.to_shape(a.geometri) for a in areas])
        pieces = omraader.split_geometries([whole], lines) if lines else [whole]
        part = marker.from_wgs84(body["flade"]) if body.get("flade") else None
    except (plan.PlanError, omraader.PartitionError, marker.FieldError, ValueError) as e:
        return _error(str(e) or "Linjen deler ikke områderne.")
    out = []
    for p in pieces:
        if part is None:
            out.append((p, False))
            continue
        for g, inside in ((p.intersection(part), True), (p.difference(part), False)):
            g = omraader.as_multipolygon(g) if not g.is_empty else g
            if not g.is_empty and g.area >= aktiviteter.MIN_OVERLAP_M2:
                out.append((g, inside))
    return {
        "stykker": [
            {
                "geometry": marker.to_wgs84_geojson(g),
                "areal_ha": round(g.area / 10_000, 2),
                "planlagt": inside,
            }
            for g, inside in sorted(out, key=lambda t: (-t[0].centroid.y, t[0].centroid.x))
        ]
    }


def _track(db: Session, activity_id: int) -> dict | None:
    from markregister import spor

    line = spor.line_of(db, activity_id)
    return marker.to_wgs84_geojson(line) if line is not None else None


@router.get("/api/plan/arbejde/{activity_id}")
def work_details(db: DbDep, activity_id: int):
    from markregister.models import Aktivitet

    a = db.get(Aktivitet, activity_id)
    if a is None or a.slettet is not None:
        return _error("Opgaven findes ikke.", 404)
    row = plan._row(db, a)
    return {
        "id": row.id,
        "status": a.status,
        "type": row.type,
        "label": row.label,
        "dato": row.dato.isoformat(),
        "dato_til": row.dato_til.isoformat() if row.dato_til else None,
        "omraader": row.omraader,
        "redskab": row.redskab,
        "dybde_cm": row.dybde_cm,
        "redskab_id": row.redskab_id,
        "felter": row.felter,
        "del_af_omraade": row.del_af_omraade,
        "areal_ha": row.areal_ha,
        "omraade_ids": [
            i
            for (i,) in db.execute(
                select(AktivitetOmraade.omraade_id).where(AktivitetOmraade.aktivitet_id == a.id)
            )
        ],
        "flade": marker.to_wgs84_geojson(omraader.to_shape(a.geometri)),
        "spor": _track(db, a.id),
        "note": row.note,
        "doser": row.doser,
        "versioner": [
            {
                "id": v.id,
                "registreret": v.oprettet.isoformat() if v.oprettet else None,
                "dato": v.dato.isoformat(),
                "grund": v.rettelse_grund,
            }
            for v in aktiviteter.versions(db, a.id)
        ],
    }


@router.post("/api/plan/arbejde/{activity_id}/ret")
def edit_work(request: Request, db: DbDep, activity_id: int, body: Annotated[dict, Body()]):
    from markregister.models import Aktivitet

    try:
        rev = _revision(body, db, activity_id)
        a = db.get(Aktivitet, activity_id)
        if a is not None and a.status == "udfoert":
            new = aktiviteter.correct(
                db, activity_id, rev, body.get("grund"), request.state.user.id
            )
            auth.audit(
                db,
                request,
                "arbejde_rettet",
                request.state.user.id,
                {
                    "aktivitet": new.id,
                    "grund": new.rettelse_grund,
                    **aktiviteter._snapshot(db, new),
                },
                {"aktivitet": activity_id, **aktiviteter._snapshot(db, a)},
            )
            result = {"id": new.id, "ny_version": True}
        else:
            before, after = aktiviteter.edit_planned(db, activity_id, rev)
            auth.audit(
                db,
                request,
                "plan_rettet",
                request.state.user.id,
                {"aktivitet": activity_id, **after},
                {"aktivitet": activity_id, **before},
            )
            result = {"id": activity_id, "ny_version": False}
    except (plan.PlanError, aktiviteter.ActivityError) as e:
        db.rollback()
        return _error(str(e))
    db.commit()
    return result


@router.post("/api/plan/arbejde/{activity_id}/udfoer")
def carry_out(request: Request, db: DbDep, activity_id: int, body: Annotated[dict, Body()]):
    try:
        a = aktiviteter.carry_out(
            db, activity_id, _revision(body, db, activity_id), request.state.user.id
        )
    except (plan.PlanError, aktiviteter.ActivityError) as e:
        db.rollback()
        return _error(str(e))
    auth.audit(
        db,
        request,
        "arbejde_udfoert",
        request.state.user.id,
        {"aktivitet": a.id, **aktiviteter._snapshot(db, a)},
    )
    db.commit()
    return {"id": a.id}


@router.post("/api/plan/arbejde/{activity_id}/annuller")
def cancel(request: Request, db: DbDep, activity_id: int, body: Annotated[dict, Body()]):
    try:
        a = aktiviteter.cancel(db, activity_id, body.get("grund"), request.state.user.id)
    except aktiviteter.ActivityError as e:
        db.rollback()
        return _error(str(e))
    auth.audit(
        db,
        request,
        "arbejde_annulleret",
        request.state.user.id,
        {"aktivitet": a.id, "grund": a.annulleret_grund},
    )
    db.commit()
    return {"id": a.id}


def _fertilisers(db):
    return [i for i in inputs.active(db, plan.NEEDS_INPUT["goedskning"])
            if goedning.per_unit(i).get("n")]  # fmt: skip


@router.get("/plan/trin")
def old_steps(saeson: int | None = None):
    """The Oversigt page is gone (PO 2026-12-13)."""
    return RedirectResponse("/plan/bord" + (f"?saeson={saeson}" if saeson else ""), status_code=303)


@router.post("/plan/fra-skabeloner")
async def from_templates(request: Request, db: DbDep):
    """Make each area's passes from its crop's template (was step 4 on the Oversigt page)."""
    form = await request.form()
    try:
        year = int(form.get("aar", ""))
    except ValueError:
        return RedirectResponse("/plan", status_code=303)
    user = request.state.user.id
    chosen = {o.id: form.get(f"skabelon_{o.id}") or ""
              for o, _, _ in proces.template_choices(db, year)}  # fmt: skip
    text = form.get("goedning") or ""
    made = proces.make_field_plan(db, year, chosen, int(text) if text.isdigit() else None, user)
    auth.audit(db, request, "markplan_fra_skabeloner", user,
               {"saeson": year, "koersler": made.koersler, "marker": made.marker})  # fmt: skip
    db.commit()
    msg = f"{made.koersler} kørsler lavet fra skabelonerne."
    if made.mangler:
        more = len(made.mangler) - 5
        msg += (
            " Udeladt: " + " ".join(made.mangler[:5]) + (f" (og {more} mere)" if more > 0 else "")
        )
    return RedirectResponse(f"/plan?aar={year}&besked={quote(msg)}", status_code=303)
