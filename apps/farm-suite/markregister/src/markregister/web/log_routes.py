"""Pages for the field log (T4.1, T4.6) and the input catalogue (T3.1)."""

import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister import aktiviteter, auth, display, inputs, marker, striber
from markregister.aktiviteter import ActivityError, ActivityForm, InputLine
from markregister.db import get_session
from markregister.models import (
    Aktivitet,
    AktivitetInput,
    AktivitetOmraade,
    Bruger,
    Dyrkningsomraade,
    Input,
    Mark,
    MarkVersion,
)

router = APIRouter()
DbDep = Annotated[Session, Depends(get_session)]
INPUT_ROWS = 3


# --- input catalogue ---


def _inputs_page(request, db, error=None, status=200, message=None):
    return auth.page(
        request,
        "inputs.html",
        {
            "items": inputs.active(db),
            "type_labels": inputs.TYPE_LABELS,
            "default_unit": inputs.DEFAULT_UNIT,
            "error": error,
            "message": message,
        },
        status,
    )


@router.get("/inputs", response_class=HTMLResponse)
def input_list(request: Request, db: DbDep, besked: str | None = None):
    return _inputs_page(request, db, message=besked)


@router.post("/inputs", response_class=HTMLResponse)
def input_create(
    request: Request,
    db: DbDep,
    type: Annotated[str, Form()] = "",
    navn: Annotated[str, Form()] = "",
    enhed: Annotated[str, Form()] = "",
    reg_nr: Annotated[str, Form()] = "",
    n: Annotated[str, Form()] = "",
    p: Annotated[str, Form()] = "",
    k: Annotated[str, Form()] = "",
):
    try:
        item = inputs.create(db, inputs.parse_form(type, navn, enhed, reg_nr, n, p, k))
    except inputs.InputError as e:
        db.rollback()
        return _inputs_page(request, db, str(e), 422)
    auth.audit(
        db,
        request,
        "input_oprettet",
        request.state.user.id,
        {"input_id": item.id, "type": item.type, "navn": item.navn},
    )
    db.commit()
    return RedirectResponse(f"/inputs?besked={item.navn} er tilføjet.", status_code=303)


@router.post("/inputs/{input_id}/fjern")
def input_remove(input_id: int, request: Request, db: DbDep):
    item = db.get(Input, input_id)
    if item is None:
        raise HTTPException(status_code=404)
    what = inputs.remove(db, item)
    auth.audit(db, request, f"input_{what}", request.state.user.id, {"input_id": input_id})
    db.commit()
    note = (
        " Det er brugt i loggen, så det er arkiveret og står stadig i historikken."
        if what == "arkiveret"
        else ""
    )
    return RedirectResponse(f"/inputs?besked={item.navn} er fjernet.{note}", status_code=303)


# --- the log ---


@router.get("/log", response_class=HTMLResponse)
def log_list(request: Request, db: DbDep, saeson: int | None = None):
    year = saeson or marker.default_year()
    rows = db.execute(
        select(Aktivitet, Mark.marknr, Bruger.navn)
        .join(Mark, Aktivitet.mark_id == Mark.id)
        .outerjoin(Bruger, Aktivitet.udfoert_af == Bruger.id)
        .where(
            Aktivitet.saeson == year,
            Aktivitet.slettet.is_(None),
            Aktivitet.erstattet.is_(None),  # only the newest version of a correction
            Aktivitet.annulleret.is_(None),
        )
        .order_by(Aktivitet.dato.desc(), Aktivitet.id.desc())
    ).all()
    ids = [r[0].id for r in rows]
    strips: dict[int, list[tuple[str, float]]] = {}
    for aid, navn, ha in db.execute(
        select(AktivitetOmraade.aktivitet_id, Dyrkningsomraade.navn, AktivitetOmraade.areal_ha)
        .join(Dyrkningsomraade)
        .where(AktivitetOmraade.aktivitet_id.in_(ids))
        .order_by(Dyrkningsomraade.sortering)
    ):
        strips.setdefault(aid, []).append((navn, float(ha)))
    used: dict[int, list[tuple[str, float, float, str]]] = {}
    for aid, navn, dose, total, unit in db.execute(
        select(
            AktivitetInput.aktivitet_id,
            Input.navn,
            AktivitetInput.dosis_pr_ha,
            AktivitetInput.maengde,
            Input.enhed,
        )
        .join(Input)
        .where(AktivitetInput.aktivitet_id.in_(ids))
    ):
        used.setdefault(aid, []).append((navn, float(dose), float(total), unit))
    return auth.page(
        request,
        "log_liste.html",
        {
            "saeson": year,
            "rows": rows,
            "strips": strips,
            "used": used,
            "details": {r[0].id: aktiviteter.detail_dict(db, r[0]) for r in rows},
            "labels": aktiviteter.TYPE_LABELS,
        },
    )


def _field_choices(db: Session, saeson: int):
    return db.execute(
        select(Mark.id, Mark.marknr, Mark.navn)
        .join(MarkVersion)
        .where(MarkVersion.saeson == saeson, Mark.aktiv.is_(True))
    ).all()


def _form_page(request, db, saeson, type_, mark_id, values=None, error=None, status=200):
    fields = sorted(_field_choices(db, saeson), key=lambda r: marker._natural_key(r[1]))
    ctx = {
        "saeson": saeson,
        "type": type_,
        "mark_id": mark_id,
        "fields": fields,
        "labels": aktiviteter.TYPE_LABELS,
        "error": error,
        "values": values or {},
        "today": date.today().isoformat(),
        "tools": aktiviteter.TILLAGE_TOOLS,
        "seed_units": aktiviteter.SEED_UNITS,
        "uuid": str(uuid.uuid4()),
        "input_rows": range(INPUT_ROWS),
    }
    if type_ and mark_id:
        try:
            mark, version = marker.version_of(db, mark_id, saeson)
        except marker.FieldError:
            return _form_page(request, db, saeson, type_, None, values, "Vælg en mark.", 422)
        ctx["mark"] = mark
        ctx["parts"] = db.scalars(
            select(Dyrkningsomraade)
            .where(Dyrkningsomraade.mark_version_id == version.id)
            .order_by(Dyrkningsomraade.sortering)
        ).all()
        wanted = {
            "saaning": ("froe",),
            "goedskning": ("goedning",),
            "kalkning": ("kalk",),
            "sproejtning": ("middel",),
        }.get(type_)
        ctx["catalogue"] = inputs.active(db, wanted) if wanted else inputs.active(db)
        if type_ == "saaning":
            ctx["used_crops"], ctx["crop_groups"] = striber.crops_for_picker(db)
            ctx["group_label"] = display.group_label
    return auth.page(request, "log_ny.html", ctx, status)


@router.get("/log/ny", response_class=HTMLResponse)
def log_new(
    request: Request,
    db: DbDep,
    saeson: int | None = None,
    type: str | None = None,
    mark: int | None = None,
):
    type_ = type if type in aktiviteter.TYPE_LABELS else None
    return _form_page(request, db, saeson or marker.default_year(), type_, mark)


def _activity_from_form(form) -> ActivityForm:
    n = aktiviteter.number
    t = aktiviteter.text
    try:
        dato = date.fromisoformat(form.get("dato", ""))
    except ValueError as e:
        raise ActivityError("Vælg en dato.") from e
    lines = []
    ids, doses, totals = (form.getlist(k) for k in ("input_id", "dosis", "maengde"))
    for i, input_id in enumerate(ids):
        if not input_id:
            continue
        lines.append(
            InputLine(
                int(input_id),
                n(doses[i] if i < len(doses) else "", "Dosis"),
                n(totals[i] if i < len(totals) else "", "Samlet mængde"),
            )
        )
    turns = {"ja": True, "nej": False}.get(form.get("vender_jord", ""))
    crop = form.get("afgroede_kode", "")
    return ActivityForm(
        type=form.get("type", ""),
        mark_id=int(form.get("mark_id") or 0),
        saeson=int(form.get("saeson") or 0),
        dato=dato,
        omraader=[int(x) for x in form.getlist("omraade") if x.isdigit()],
        areal_ha=n(form.get("areal"), "Areal"),
        maskine=t(form.get("maskine"), 100, "Maskine"),
        note=t(form.get("note"), 2000, "Note"),
        redskab=t(form.get("redskab"), 100, "Redskab"),
        dybde_cm=n(form.get("dybde"), "Dybde", integer=True),
        vender_jord=turns,
        afgroede_kode=int(crop) if crop.isdigit() else None,
        sort=t(form.get("sort"), 100, "Sort"),
        udsaed_maengde=n(form.get("udsaed_maengde"), "Udsæd"),
        udsaed_enhed=form.get("udsaed_enhed") or None,
        parti=t(form.get("parti"), 100, "Parti"),
        raekkeafstand_cm=n(form.get("raekkeafstand"), "Rækkeafstand", integer=True),
        inputs=lines,
        klient_uuid=form.get("klient_uuid") or None,
    )


@router.post("/log/ny", response_class=HTMLResponse)
async def log_create(request: Request, db: DbDep):
    form = await request.form()
    saeson = int(form.get("saeson") or marker.default_year())
    type_, mark_id = form.get("type"), int(form.get("mark_id") or 0) or None
    try:
        activity = _activity_from_form(form)
        saved = aktiviteter.save(db, activity, request.state.user.id)
    except (ActivityError, ValueError) as e:
        db.rollback()
        return _form_page(request, db, saeson, type_, mark_id, dict(form), str(e), 422)
    a = saved.aktivitet
    auth.audit(
        db,
        request,
        "aktivitet_oprettet",
        request.state.user.id,
        {
            "aktivitet_id": a.id,
            "type": a.type,
            "mark_id": a.mark_id,
            "dato": a.dato.isoformat(),
            "areal_ha": float(saved.areal_ha),
        },
    )
    db.commit()
    mark = db.get(Mark, a.mark_id)
    return auth.page(
        request,
        "log_gemt.html",
        {
            "a": a,
            "mark": mark,
            "areal": saved.areal_ha,
            "warnings": saved.advarsler,
            "labels": aktiviteter.TYPE_LABELS,
            "saeson": a.saeson,
        },
    )
