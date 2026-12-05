"""The knowledge base (V11): what it knows per crop, with sources and licences."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister import auth, viden
from markregister.db import get_session
from markregister.models import VidensKilde

router = APIRouter()
DbDep = Annotated[Session, Depends(get_session)]


@router.get("/viden", response_class=HTMLResponse)
def page(request: Request, db: DbDep):
    return auth.page(
        request,
        "viden.html",
        {
            "crops": viden.per_crop(db),
            "sources": list(db.scalars(select(VidensKilde).order_by(VidensKilde.navn))),
        },
    )
