from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import Engine

from markregister import __version__
from markregister.db import db_is_up, get_engine

WEB = Path(__file__).parent / "web"

app = FastAPI(title="Markregister", version=__version__)
app.mount("/static", StaticFiles(directory=WEB / "static"), name="static")
templates = Jinja2Templates(directory=WEB / "templates")

EngineDep = Annotated[Engine, Depends(get_engine)]


@app.get("/health")
def health(engine: EngineDep) -> JSONResponse:
    if db_is_up(engine):
        return JSONResponse({"status": "ok", "db": "ok"})
    return JSONResponse({"status": "degraded", "db": "error"}, status_code=503)


@app.get("/", response_class=HTMLResponse)
def index(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(request, "index.html", {"version": __version__})
