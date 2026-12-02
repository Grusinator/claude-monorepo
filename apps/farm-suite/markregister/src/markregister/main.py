from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import Engine

from markregister import __version__, auth
from markregister.db import db_is_up, get_engine

WEB = Path(__file__).parent / "web"

# Every route requires a logged-in user, except auth.PUBLIC_PATHS and /static.
# The OpenAPI docs are off until they can sit behind login (T7.1).
app = FastAPI(
    title="Markregister",
    version=__version__,
    dependencies=[Depends(auth.require_user)],
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)
app.mount("/static", StaticFiles(directory=WEB / "static"), name="static")
app.include_router(auth.router)

EngineDep = Annotated[Engine, Depends(get_engine)]


@app.get("/health")
def health(engine: EngineDep) -> JSONResponse:
    if db_is_up(engine):
        return JSONResponse({"status": "ok", "db": "ok"})
    return JSONResponse({"status": "degraded", "db": "error"}, status_code=503)


@app.get("/", response_class=HTMLResponse)
def index(request: Request) -> HTMLResponse:
    return auth.page(request, "index.html", {})
