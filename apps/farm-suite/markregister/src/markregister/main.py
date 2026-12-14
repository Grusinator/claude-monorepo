import threading
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import Engine
from starlette.middleware.trustedhost import TrustedHostMiddleware

from markregister import __version__, auth, vandingsplan
from markregister.config import get_settings
from markregister.db import db_is_up, get_engine
from markregister.web import (
    aar_valg,
    aarshjul_routes,
    bedrift_routes,
    blanding_routes,
    bord_routes,
    daekningsbidrag_routes,
    drift_routes,
    goedning_routes,
    hydrant_routes,
    idag_routes,
    indberetning_routes,
    invitation_routes,
    jordproever_routes,
    kvaelstof_routes,
    kvaelstofkurver_routes,
    lager_routes,
    log_routes,
    markaar_routes,
    marker_routes,
    markfakta_routes,
    markplan_routes,
    maskiner_routes,
    midler_routes,
    notat_routes,
    overblik_routes,
    plan_routes,
    priser_routes,
    saasaed_routes,
    saedskifte_routes,
    saesonplan_routes,
    satellit_routes,
    scenarier_routes,
    skabelon_routes,
    terraen_routes,
    tilskud_routes,
    udbytte_routes,
    udskrift_routes,
    vanding_routes,
    vejr_routes,
    viden_routes,
)
from markregister.web.headers import SecurityHeadersMiddleware

WEB = Path(__file__).parent / "web"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """P17: the irrigation plan is recomputed every morning in the season (a thread, as the
    app runs as one process)."""
    stop = threading.Event()
    if get_settings().vandingsplan_auto:
        threading.Thread(
            target=vandingsplan.morning_job, args=(stop,), daemon=True, name="vandingsplan"
        ).start()
    yield
    stop.set()


# Every route requires a logged-in user, except auth.PUBLIC_PATHS and /static.
# The OpenAPI docs are off until they can sit behind login (T7.1).
app = FastAPI(
    title="Markregister",
    version=__version__,
    dependencies=[Depends(auth.require_user)],
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
    lifespan=lifespan,
)
app.add_middleware(SecurityHeadersMiddleware, image_hosts=get_settings().map_image_hosts())
# Unknown Host headers get 400 (protects against DNS rebinding and host header tricks).
app.add_middleware(TrustedHostMiddleware, allowed_hosts=get_settings().host_names())
app.mount("/static", StaticFiles(directory=WEB / "static"), name="static")
app.include_router(auth.router)
app.include_router(marker_routes.router)
app.include_router(log_routes.router)
app.include_router(markaar_routes.router)
app.include_router(plan_routes.router)
app.include_router(saesonplan_routes.router)
app.include_router(skabelon_routes.router)
app.include_router(drift_routes.router)
app.include_router(aar_valg.router)
app.include_router(goedning_routes.router)
app.include_router(maskiner_routes.router)
app.include_router(saasaed_routes.router)
app.include_router(jordproever_routes.router)
app.include_router(lager_routes.router)
app.include_router(vejr_routes.router)
app.include_router(satellit_routes.router)
app.include_router(udbytte_routes.router)
app.include_router(viden_routes.router)
app.include_router(saedskifte_routes.router)
app.include_router(priser_routes.router)
app.include_router(daekningsbidrag_routes.router)
app.include_router(scenarier_routes.router)
app.include_router(aarshjul_routes.router)
app.include_router(markplan_routes.router)
app.include_router(vanding_routes.router)
app.include_router(tilskud_routes.router)
app.include_router(terraen_routes.router)
app.include_router(invitation_routes.router)
app.include_router(kvaelstof_routes.router)
app.include_router(indberetning_routes.router)
app.include_router(overblik_routes.router)
app.include_router(idag_routes.router)
app.include_router(notat_routes.router)
app.include_router(udskrift_routes.router)
app.include_router(markfakta_routes.router)
app.include_router(midler_routes.router)
app.include_router(bedrift_routes.router)
app.include_router(hydrant_routes.router)
app.include_router(blanding_routes.router)
app.include_router(kvaelstofkurver_routes.router)
app.include_router(bord_routes.router)

EngineDep = Annotated[Engine, Depends(get_engine)]


@app.get("/health")
def health(engine: EngineDep) -> JSONResponse:
    if db_is_up(engine):
        return JSONResponse({"status": "ok", "db": "ok"})
    return JSONResponse({"status": "degraded", "db": "error"}, status_code=503)


@app.get("/", response_class=HTMLResponse)
def index(request: Request) -> RedirectResponse:
    """The front page is "I dag" (D6); /login and the guard handle the logged-out."""
    return RedirectResponse(auth.HOME, status_code=303)


# --- PWA: installable on the home screen, with an offline page ---


@app.get("/manifest.webmanifest")
def manifest() -> FileResponse:
    return FileResponse(
        WEB / "pwa" / "manifest.webmanifest", media_type="application/manifest+json"
    )


@app.get("/sw.js")
def service_worker() -> FileResponse:
    # Served from the root so it may control every page. Never cached, so updates arrive.
    return FileResponse(
        WEB / "pwa" / "sw.js",
        media_type="text/javascript",
        headers={"Cache-Control": "no-cache"},
    )


@app.get("/offline", response_class=HTMLResponse)
def offline(request: Request) -> HTMLResponse:
    return auth.page(request, "offline.html", {})
