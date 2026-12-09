"""Templates (S2): the list, the form for the farm's own, and using one on chosen areas."""

import re
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session
from starlette.datastructures import FormData

from markregister import auth, display, inputs, maskiner, plan, saesonplan, skabeloner, striber
from markregister.db import get_session
from markregister.models import Afgroede

router = APIRouter()
DbDep = Annotated[Session, Depends(get_session)]


async def _form(request: Request) -> FormData:
    return await request.form()


FormDep = Annotated[FormData, Depends(_form)]
STEP_FIELDS = ("type", "fra", "til", "aar", "redskab", "input_id", "dosis", "note")


def _text(form: FormData, name: str) -> str:
    v = form.get(name)
    return v if isinstance(v, str) else ""


def _choices(db: Session) -> dict:
    """What a step can choose between: the farm's machines, kinds of machine, and products."""
    items = inputs.active(db)
    used = inputs.used_ids(db)
    return {
        "types": plan.PLAN_TYPES,
        "tillage_kinds": skabeloner.TILLAGE_KINDS,
        "machines": maskiner.active(db),
        "kinds": maskiner.KIND_LABELS,
        "products": {
            t: sorted((i for i in items if i.type in allowed), key=lambda i: i.id not in used)
            for t, allowed in plan.NEEDS_INPUT.items()
        },
    }


def _tool(s: skabeloner.Step) -> str:
    return f"id:{s.maskine_id}" if s.maskine_id else f"slags:{s.maskintype}" if s.maskintype else ""


def _num(d) -> str:
    return f"{d.normalize():f}".replace(".", ",") if d is not None else ""


# --- the farm's templates ---


@router.get("/plan/skabeloner", response_class=HTMLResponse)
def list_page(request: Request, db: DbDep, besked: str | None = None):
    own = skabeloner.own(db)
    codes = {t.afgroede_kode for t in own}
    return auth.page(
        request,
        "skabeloner.html",
        {
            "own": own,
            "standard": list(skabeloner.STANDARD.values()),
            "crops": {k: c.navn for k in codes if (c := db.get(Afgroede, k))},
            "forms": skabeloner.FORMS,
            "types": plan.PLAN_TYPES,
            "tillage_kinds": skabeloner.TILLAGE_KINDS,
            "message": besked,
        },
    )


def _edit_page(request, db, values: dict, rows: list[dict], template_id=None, error=None):
    used, groups = striber.crops_for_picker(db)
    return auth.page(
        request,
        "skabelon_form.html",
        {
            **_choices(db),
            "id": template_id,
            "v": values,
            "rows": rows,
            "forms": skabeloner.FORMS,
            "used_crops": used,
            "crop_groups": groups,
            "group_labels": {g: label for g, (label, _) in display.CROP_GROUPS.items()},
            "error": error,
        },
        status=422 if error else 200,
    )


@router.get("/plan/skabeloner/ny", response_class=HTMLResponse)
def new_page(request: Request, db: DbDep):
    return _edit_page(request, db, {"dyrkningsform": "konventionel"}, [{}])


def _id(key: str) -> int:
    if not re.fullmatch(r"\d{1,9}", key):
        raise HTTPException(status_code=404)  # a standard is copied, not changed
    return int(key)


@router.get("/plan/skabeloner/{key}", response_class=HTMLResponse)
def edit_page(request: Request, db: DbDep, key: str):
    template_id = _id(key)
    try:
        t = skabeloner.get(db, key)
    except skabeloner.TemplateError as e:
        raise HTTPException(status_code=404) from e
    rows = [
        {
            "type": s.type,
            "fra": "{}/{}".format(*s.fra),
            "til": "{}/{}".format(*s.til),
            "aar": "foer" if s.aar_foer else "hoest",
            "redskab": _tool(s),
            "input_id": str(s.input_id or ""),
            "dosis": _num(s.dosis_pr_ha),
            "note": s.note or "",
            "art": s.art or "",
        }
        for s in t.trin
    ]
    values = {
        "navn": t.navn,
        "afgroede": str(t.afgroede_kode),
        "dyrkningsform": t.dyrkningsform,
        "regenerativ": t.regenerativ,
        "note": t.note or "",
    }
    return _edit_page(request, db, values, rows, template_id)


def _save(request: Request, db: Session, form: FormData, template_id: int | None):
    values = {k: _text(form, k) for k in ("navn", "afgroede", "dyrkningsform", "skabelonnote")}
    values["note"] = values.pop("skabelonnote")
    columns = [[str(v) for v in form.getlist(name)] for name in STEP_FIELDS]
    if len({len(c) for c in columns}) != 1:
        raise HTTPException(status_code=400)
    rows = [dict(zip(STEP_FIELDS, r, strict=True)) for r in zip(*columns, strict=True)]
    arts = [str(v) for v in form.getlist("art")]  # P10: the kind of tillage, per step
    for r, art in zip(rows, arts + [""] * (len(rows) - len(arts)), strict=False):
        r["art"] = art
    values["regenerativ"] = bool(form.get("regenerativ"))
    try:
        parsed = skabeloner.parse_form(
            db, values["navn"], values["afgroede"], values["dyrkningsform"], values["note"], rows,
            regenerativ=values["regenerativ"],
        )  # fmt: skip
        if template_id is None:
            t = skabeloner.create(db, parsed)
        else:
            t = skabeloner.update(db, template_id, parsed)
    except skabeloner.TemplateError as e:
        db.rollback()
        return _edit_page(request, db, values, rows or [{}], template_id, str(e))
    action = "skabelon_oprettet" if template_id is None else "skabelon_rettet"
    auth.audit(
        db,
        request,
        action,
        request.state.user.id,
        {"skabelon": t.id, "navn": t.navn, "trin": len(parsed.trin)},
    )
    name = t.navn
    db.commit()
    return RedirectResponse(f"/plan/skabeloner?besked={name} er gemt.", status_code=303)


@router.post("/plan/skabeloner/ny", response_class=HTMLResponse)
def create(request: Request, db: DbDep, form: FormDep):
    return _save(request, db, form, None)


@router.post("/plan/skabeloner/{key}", response_class=HTMLResponse)
def update(request: Request, db: DbDep, key: str, form: FormDep):
    return _save(request, db, form, _id(key))


@router.post("/plan/skabeloner/{key}/kopier")
def copy(request: Request, db: DbDep, key: str):
    try:
        t = skabeloner.copy(db, key)
    except skabeloner.TemplateError as e:
        raise HTTPException(status_code=404) from e
    template_id = t.id
    auth.audit(
        db,
        request,
        "skabelon_oprettet",
        request.state.user.id,
        {"skabelon": t.id, "navn": t.navn, "kopi_af": key},
    )
    db.commit()
    return RedirectResponse(f"/plan/skabeloner/{template_id}", status_code=303)


@router.post("/plan/skabeloner/{key}/slet")
def delete(request: Request, db: DbDep, key: str):
    try:
        name = skabeloner.delete(db, _id(key))
    except skabeloner.TemplateError as e:
        raise HTTPException(status_code=404) from e
    auth.audit(
        db, request, "skabelon_slettet", request.state.user.id, {"skabelon": key, "navn": name}
    )
    db.commit()
    return RedirectResponse(f"/plan/skabeloner?besked={name} er slettet.", status_code=303)


# --- using a template on areas ---


def _use_page(request, db, year, area_ids, key, rows=None, error=None):
    chosen = [r for r in saesonplan.areas(db, year) if r.id in set(area_ids)]
    if not chosen:
        return RedirectResponse(f"/plan/saeson?saeson={year}", status_code=303)
    templates = [*skabeloner.own(db), *skabeloner.STANDARD.values()]
    codes = {r.kode for r in chosen if r.kode}
    fitting = [t for t in templates if any(map(t.fits, codes))]
    template = next((t for t in templates if t.noegle == key), None)
    if key and template is None:
        error = error or "Skabelonen findes ikke længere. Vælg en anden."
    if template and rows is None:
        rows = [
            {
                "type": p.type,
                "fra": p.fra.isoformat(),
                "til": p.til.isoformat(),
                "redskab": p.redskab,
                "input_id": str(p.input_id or ""),
                "dosis": _num(p.dosis),
                "note": p.note or "",
                "valgt": p.valgt,
                "advarsler": p.advarsler,
            }
            for p in skabeloner.propose(db, year, [r.id for r in chosen], key, date.today())
        ]
    other = [r for r in chosen if template and r.kode and not template.fits(r.kode)]
    crop = db.get(Afgroede, template.afgroede_kode) if template else None
    return auth.page(
        request,
        "skabelon_brug.html",
        {
            **_choices(db),
            "aar": year,
            "chosen": chosen,
            "chosen_ha": sum(r.areal_ha for r in chosen),
            "fields": len({r.mark_id for r in chosen}),
            "fitting": fitting,
            "others": [t for t in templates if t not in fitting],
            "template": template,
            "rows": rows,
            "other": other,
            "crop": crop.navn if crop else "",
            "error": error,
        },
        status=422 if error else 200,
    )


@router.get("/plan/skabelon", response_class=HTMLResponse)
def use_page(
    request: Request,
    db: DbDep,
    aar: int,
    omraade: Annotated[list[int] | None, Query()] = None,
    skabelon: str = "",
):
    return _use_page(request, db, aar, omraade or [], skabelon)


def _choice(r: dict) -> skabeloner.Choice:
    label = plan.PLAN_TYPES.get(r["type"], "Arbejdet")
    try:
        start, end = date.fromisoformat(r["fra"]), date.fromisoformat(r["til"] or r["fra"])
    except ValueError as e:
        raise plan.PlanError(f"{label}: Vælg en dato.") from e
    try:
        dose = skabeloner.parse_dose(r["dosis"])
    except skabeloner.TemplateError as e:
        raise plan.PlanError(f"{label}: {e}") from e
    item = int(r["input_id"]) if re.fullmatch(r"\d{1,9}", r["input_id"]) else None
    note = " ".join(r["note"].split())[:200] or None
    return skabeloner.Choice(r["type"], start, end, r["redskab"], item, dose, note)


@router.post("/plan/skabelon", response_class=HTMLResponse)
def use(request: Request, db: DbDep, form: FormDep):
    try:
        year = int(_text(form, "aar"))
        area_ids = [int(str(v)) for v in form.getlist("omraade")]
    except ValueError as e:
        raise HTTPException(status_code=400) from e
    key = _text(form, "skabelon")
    ticked = set(form.getlist("valgt"))
    fields = [f for f in STEP_FIELDS if f != "aar"]
    rows = []
    while f"type_{len(rows)}" in form and len(rows) < skabeloner.MAX_STEPS:
        n = len(rows)
        rows.append({f: _text(form, f"{f}_{n}") for f in fields} | {"valgt": str(n) in ticked})
    try:
        choices = [_choice(r) for r in rows if r["valgt"]]
        made = skabeloner.apply(db, year, area_ids, choices, request.state.user.id)
    except plan.PlanError as e:
        db.rollback()
        return _use_page(request, db, year, area_ids, key, rows, str(e))
    auth.audit(
        db,
        request,
        "skabelon_brugt",
        request.state.user.id,
        {
            "saeson": year,
            "skabelon": key,
            "omraader": area_ids,
            "aktiviteter": [a.id for a in made],
        },
    )
    db.commit()
    return RedirectResponse(f"/plan/saeson?saeson={year}&planlagt={len(made)}", status_code=303)
