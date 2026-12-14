"""The stock page (U1): fertiliser, seed and other products on one page, with pop-up forms.

The forms post to the routes of each kind (goedning_routes, saasaed_routes, midler_routes), which
come back here; on an error the page opens the same pop-up again with the message.
"""

import json
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from markregister import (
    antagelser,
    auth,
    display,
    goedning,
    inputs,
    marker,
    midler,
    saasaed,
    striber,
)
from markregister.db import get_session
from markregister.web import aar_valg

router = APIRouter()
DbDep = Annotated[Session, Depends(get_session)]

KINDS = {
    "goedning": ("Gødning", goedning.PAGE_TYPES, goedning.content_text),
    "saasaed": ("Såsæd", saasaed.SEED, saasaed.content_text),
    "midler": ("Andre midler", midler.TYPES, midler.content_text),
}


def render(
    request: Request,
    db: Session,
    *,
    saeson: int | None = None,
    error: str | None = None,
    dialog: str | None = None,
    status: int = 200,
    message: str | None = None,
):
    years = marker.years_with_fields(db)
    year = saeson or aar_valg.pick(request, years, years[0] if years else marker.default_year())
    used, groups = striber.crops_for_picker(db)
    in_use = inputs.used_ids(db)
    sections = {}
    for key, (title, types, content) in KINDS.items():
        rows = goedning.stock(db, year, types)
        by_use = inputs.grouped([r.input for r in rows], in_use)
        sections[key] = {"title": title, "rows": rows, "content": content, "groups": by_use}
    all_types = tuple(t for _, types, _ in KINDS.values() for t in types)
    to_buy = goedning.shopping_list(db, [r for s in sections.values() for r in s["rows"]])
    return auth.page(
        request,
        "lager.html",
        {
            "saeson": year,
            "sections": sections,
            "to_buy": to_buy,
            "to_buy_kr": sum(b.kr for b in to_buy if b.kr is not None),
            "movements": goedning.movements(db, types=all_types),
            "kinds": goedning.KIND_LABELS,
            "seed_kinds": {**goedning.KIND_LABELS, "produceret": "Egen udsæd"},
            "presets": json.dumps(goedning.PRESETS),
            "preset_list": goedning.PRESETS,
            "manure_kinds": antagelser.MANURE_KINDS,
            "manure_utilisation": antagelser.of(db).MANURE_UTILISATION,
            "product_types": midler.TYPE_LABELS,
            "units": midler.UNIT_LABELS,
            "used_crops": used,
            "crop_groups": groups,
            "crop_names": {c.kode: c.navn for crops in groups.values() for c in crops},
            "group_labels": {g: label for g, (label, _) in display.CROP_GROUPS.items()},
            "today": date.today().isoformat(),
            "error": error,
            "open_dialog": dialog,
            "message": message,
        },
        status,
    )


@router.get("/lager", response_class=HTMLResponse)
def page(request: Request, db: DbDep, saeson: int | None = None, besked: str | None = None):
    return render(request, db, saeson=saeson, message=besked)
