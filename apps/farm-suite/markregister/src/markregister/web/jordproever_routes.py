"""Soil samples (V4): the page under Marker, import of the lab's file, manual entry."""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from markregister import auth, ejendom, jordproever, marker
from markregister.config import get_settings
from markregister.db import get_session
from markregister.web import aar_valg

router = APIRouter()
DbDep = Annotated[Session, Depends(get_session)]
Text = Annotated[str, Form()]
MAX_BYTES = 2_000_000


def _page(request, db, saeson=None, error=None, status=200, message=None):
    import json

    years = marker.years_with_fields(db)
    year = saeson or aar_valg.pick(request, years, years[0] if years else marker.default_year())
    return auth.page(
        request,
        "jordproever.html",
        {
            "saeson": year,
            "rows": jordproever.per_field(db, year),
            "unplaced": jordproever.unplaced(db),
            "labels": jordproever.LABELS,
            "old_after": jordproever.OLD_AFTER_YEARS,
            "today": date.today().isoformat(),
            "points": json.dumps(jordproever.points_geojson(db)),
            "layers": json.dumps(get_settings().map_layers()),
            "view": json.dumps(ejendom.map_view(db)),
            "error": error,
            "message": message,
        },
        status,
    )


@router.get("/bedrift/jordproever", response_class=HTMLResponse)
def page(request: Request, db: DbDep, saeson: int | None = None, besked: str | None = None):
    return _page(request, db, saeson, message=besked)


@router.post("/bedrift/jordproever/import", response_class=HTMLResponse)
async def import_file(request: Request, db: DbDep, fil: Annotated[UploadFile, File()]):
    data = await fil.read(MAX_BYTES + 1)
    try:
        if len(data) > MAX_BYTES:
            raise jordproever.SoilError("Filen er for stor (højst 2 MB).")
        samples = jordproever.parse_csv(data)
        stored, without = jordproever.import_samples(
            db, samples, fil.filename or "jordproever.csv", request.state.user.id
        )
    except jordproever.SoilError as e:
        db.rollback()
        return _page(request, db, error=str(e), status=422)
    auth.audit(
        db, request, "jordproever_importeret", request.state.user.id,
        {"fil": fil.filename, "antal": stored, "uden_mark": without},
    )  # fmt: skip
    db.commit()
    note = f" {without} ligger ikke i en mark; vælg marken herunder." if without else ""
    return RedirectResponse(
        f"/bedrift/jordproever?besked={stored} prøver er indlæst.{note}", status_code=303
    )


@router.post("/bedrift/jordproever", response_class=HTMLResponse)
def add(
    request: Request,
    db: DbDep,
    mark_id: Text = "",
    dato: Text = "",
    rt: Text = "",
    pt: Text = "",
    kt: Text = "",
    mgt: Text = "",
    humus_pct: Text = "",
    note: Text = "",
):
    try:
        try:
            day = date.fromisoformat(dato) if dato else None
            field_id = int(mark_id)
        except ValueError as e:
            raise jordproever.SoilError("Vælg en mark og en gyldig dato.") from e
        row = jordproever.add_manual(
            db, field_id, day, {"rt": rt, "pt": pt, "kt": kt, "mgt": mgt, "humus_pct": humus_pct},
            " ".join(note.split())[:500] or None, request.state.user.id,
        )  # fmt: skip
    except jordproever.SoilError as e:
        db.rollback()
        return _page(request, db, error=str(e), status=422)
    auth.audit(db, request, "jordproeve_oprettet", request.state.user.id, {"jordproeve": row.id})
    db.commit()
    return RedirectResponse("/bedrift/jordproever?besked=Prøven er gemt.", status_code=303)


@router.post("/bedrift/jordproever/{sample_id}/mark")
def place(request: Request, db: DbDep, sample_id: int, mark_id: Text = ""):
    """Put a sample that lies outside the fields (or has no point) on a field."""
    from markregister.models import Jordproeve, Mark

    row = db.get(Jordproeve, sample_id)
    try:
        field = db.get(Mark, int(mark_id))
    except ValueError:
        field = None
    if row is None or field is None:
        raise HTTPException(status_code=404)
    row.mark_id = field.id
    auth.audit(
        db,
        request,
        "jordproeve_placeret",
        request.state.user.id,
        {"jordproeve": row.id, "mark": field.marknr},
    )
    db.commit()
    return RedirectResponse(
        "/bedrift/jordproever?besked=Prøven er lagt på marken.", status_code=303
    )


@router.post("/bedrift/jordproever/{sample_id}/slet")
def remove(request: Request, db: DbDep, sample_id: int):
    try:
        jordproever.delete(db, sample_id)
    except jordproever.SoilError as e:
        raise HTTPException(status_code=404) from e
    auth.audit(
        db, request, "jordproeve_slettet", request.state.user.id, None, {"jordproeve": sample_id}
    )
    db.commit()
    return RedirectResponse("/bedrift/jordproever?besked=Prøven er slettet.", status_code=303)
