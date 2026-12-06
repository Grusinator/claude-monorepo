"""FastAPI app: REST API + WebSocket live updates + static web UI."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import protocol as P
from .geo import Fence, simplify, validate_polygon
from .presets import PRESETS, apply_preset
from .service import EVENT_NAMES, INHIBIT_REASONS, FlockService

log = logging.getLogger("flockfence.app")
STATIC = Path(__file__).parent / "static"


class Hub:
    """Fan-out of live updates to connected browsers (thread-safe publish)."""

    def __init__(self) -> None:
        self.clients: set[WebSocket] = set()
        self.loop: asyncio.AbstractEventLoop | None = None

    def publish(self, msg: dict) -> None:
        if not self.loop or not self.clients:
            return
        data = json.dumps(msg, default=str)
        for ws in list(self.clients):
            asyncio.run_coroutine_threadsafe(self._send(ws, data), self.loop)

    async def _send(self, ws: WebSocket, data: str) -> None:
        try:
            await ws.send_text(data)
        except Exception:
            self.clients.discard(ws)


class DeviceIn(BaseModel):
    id: int = Field(ge=1, le=65535)
    name: str = Field(min_length=1, max_length=40)
    fence_id: int | None = None


class DevicePatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=40)
    fence_id: int | None = None
    clear_fence: bool = False


class FenceIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    vertices: list[tuple[float, float]]


class FencePatch(BaseModel):
    name: str | None = None
    vertices: list[tuple[float, float]] | None = None


class VerticesIn(BaseModel):
    vertices: list[tuple[float, float]]
    tolerance_m: float = 1.0


class AssignIn(BaseModel):
    device_ids: list[int] | None = None  # None = all devices
    dry_run: bool = False  # only report which collars are currently outside the fence


class CommandIn(BaseModel):
    cmd: str
    arg: int = 0


class PresetIn(BaseModel):
    preset: str


class LabGlobalIn(BaseModel):
    speed: float | None = None
    paused: bool | None = None
    loss: float | None = None


class LabScenarioIn(BaseModel):
    id: str


class LabAddIn(BaseModel):
    id: int | None = Field(default=None, ge=1, le=65535)
    name: str | None = None


class LabCollarIn(BaseModel):
    behaviour: str | None = None
    gnss: str | None = None
    radio_loss: float | None = None
    online: bool | None = None
    powered: bool | None = None
    batt_mv: int | None = None
    drain_mv_per_min: float | None = None
    goto: tuple[float, float] | None = None
    teleport: tuple[float, float] | None = None


class ImportIn(BaseModel):
    name: str = "Imported fence"
    text: str  # GeoJSON or KML


def parse_import(text: str) -> list[tuple[float, float]]:
    """GeoJSON (Feature/FeatureCollection/Polygon) or KML <coordinates>. Returns [(lat, lon)]."""
    text = text.strip()
    if text.startswith("{"):
        g = json.loads(text)
        if g.get("type") == "FeatureCollection":
            g = next(f for f in g["features"] if f["geometry"]["type"] in ("Polygon", "LineString"))
        if g.get("type") == "Feature":
            g = g["geometry"]
        if g["type"] == "Polygon":
            ring = g["coordinates"][0]
        elif g["type"] == "LineString":
            ring = g["coordinates"]
        else:
            raise ValueError("need a Polygon or LineString")
        pts = [(c[1], c[0]) for c in ring]
    else:
        m = re.search(r"<coordinates>(.*?)</coordinates>", text, re.S)
        if not m:
            raise ValueError("no GeoJSON or KML coordinates found")
        pts = []
        for tok in m.group(1).split():
            parts = tok.split(",")
            pts.append((float(parts[1]), float(parts[0])))
    if len(pts) > 1 and pts[0] == pts[-1]:
        pts = pts[:-1]
    return pts


def create_app(service: FlockService, admin_token: str = "", bridge: Any = None, sim: Any = None,
               offline_minutes: float | None = None, offline_check_s: float = 300,
               alerts_configured: bool = False) -> FastAPI:
    """bridge: SerialBridge/NullBridge (real base station). sim: Simulator (mock lab), may run alongside."""
    hub = Hub()
    if offline_minutes is None:
        offline_minutes = float(os.environ.get("FLOCK_OFFLINE_MINUTES", "60"))

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        hub.loop = asyncio.get_running_loop()

        async def offline_checker() -> None:
            while True:
                await asyncio.sleep(offline_check_s)
                service.check_offline(offline_minutes)

        task = asyncio.create_task(offline_checker())
        yield
        task.cancel()

    app = FastAPI(title="FlockFence", version="1.0", lifespan=lifespan)
    service.on_update = hub.publish
    service.offline_s = offline_minutes * 60
    db = service.db

    def admin(authorization: str = Header(default="")) -> None:
        if admin_token and authorization != f"Bearer {admin_token}":
            raise HTTPException(401, "admin token required (Settings -> token)")

    def check_fence(vertices: list[tuple[float, float]]) -> None:
        problems = validate_polygon(vertices)
        if problems:
            raise HTTPException(400, "; ".join(problems))

    # ------------------------------------------------------------------ UI
    @app.get("/")
    def index() -> HTMLResponse:
        # cache-bust the assets with their modification time so browsers pick up UI updates
        v = int(max((STATIC / f).stat().st_mtime for f in ("app.js", "style.css")))
        html = (STATIC / "index.html").read_text(encoding="utf-8").replace("__V__", str(v))
        return HTMLResponse(html, headers={"Cache-Control": "no-cache"})

    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    # ------------------------------------------------------------------ status
    @app.get("/api/status")
    def status() -> dict:
        return {
            "server_time": time.time(),
            "bridge": bridge.status() if bridge else {"mode": "none", "connected": False},
            "lab": sim.status() if sim else None,
            "stats": service.stats,
            "alerts": service.alerts.history[:20],
            "auth_required": bool(admin_token),
            "event_names": EVENT_NAMES,
            "state_names": {s.value: s.name for s in P.State},
            "inhibit_reasons": INHIBIT_REASONS,
        }

    @app.get("/api/auth/check", dependencies=[Depends(admin)])
    def auth_check() -> dict:
        return {"ok": True}

    # ------------------------------------------------------------------ devices
    @app.get("/api/devices")
    def devices() -> list[dict]:
        return [service.public_device(d) for d in db.devices()]

    @app.post("/api/devices", dependencies=[Depends(admin)])
    def add_device(d: DeviceIn) -> dict:
        if db.device(d.id):
            raise HTTPException(409, "device id exists")
        db.add_device(d.id, d.name, d.fence_id)
        return service.public_device(db.device(d.id))

    @app.patch("/api/devices/{device_id}", dependencies=[Depends(admin)])
    def patch_device(device_id: int, p: DevicePatch) -> dict:
        if not db.device(device_id):
            raise HTTPException(404)
        fields: dict[str, Any] = {}
        if p.name is not None:
            fields["name"] = p.name
        if p.fence_id is not None:
            if not db.fence(p.fence_id):
                raise HTTPException(404, "fence not found")
            fields["fence_id"] = p.fence_id
        if p.clear_fence:
            fields["fence_id"] = None
        db.update_device(device_id, **fields)
        return service.public_device(db.device(device_id))

    @app.delete("/api/devices/{device_id}", dependencies=[Depends(admin)])
    def delete_device(device_id: int) -> dict:
        db.delete_device(device_id)
        return {"ok": True}

    @app.get("/api/devices/{device_id}/config")
    def get_config(device_id: int) -> dict:
        if not db.device(device_id):
            raise HTTPException(404)
        return db.get_config(device_id).to_dict()

    @app.put("/api/devices/{device_id}/config", dependencies=[Depends(admin)])
    def put_config(device_id: int, body: dict) -> dict:
        if not db.device(device_id):
            raise HTTPException(404)
        cfg = P.CollarConfig.from_dict({**db.get_config(device_id).to_dict(), **body})
        return db.set_config(device_id, cfg).to_dict()

    @app.post("/api/devices/{device_id}/commands", dependencies=[Depends(admin)])
    def command(device_id: int, c: CommandIn) -> dict:
        if not db.device(device_id):
            raise HTTPException(404)
        try:
            cmd = P.Command[c.cmd.upper()]
        except KeyError:
            raise HTTPException(400, f"unknown command, use one of {[x.name for x in P.Command]}")
        cid = db.queue_command(device_id, int(cmd), max(0, min(65535, c.arg)))
        return {"id": cid, "queued": True, "note": "delivered after the collar's next uplink"}

    @app.get("/api/devices/{device_id}/track")
    def track(device_id: int, hours: float = 24) -> list[dict]:
        return db.track(device_id, time.time() - hours * 3600)

    # ------------------------------------------------------------------ fences
    def fence_view(f: dict) -> dict:
        fz = Fence(f["vertices"])
        return {**f, "area_m2": round(fz.area_m2()), "perimeter_m": round(fz.perimeter_m()),
                "devices": [d["id"] for d in db.devices() if d["fence_id"] == f["id"]]}

    @app.get("/api/fences")
    def fences() -> list[dict]:
        return [fence_view(f) for f in db.fences()]

    @app.post("/api/fences", dependencies=[Depends(admin)])
    def add_fence(f: FenceIn) -> dict:
        check_fence(f.vertices)
        fid = db.add_fence(f.name, f.vertices)
        hub.publish({"type": "fences"})
        return fence_view(db.fence(fid))

    @app.put("/api/fences/{fence_id}", dependencies=[Depends(admin)])
    def put_fence(fence_id: int, f: FencePatch) -> dict:
        if not db.fence(fence_id):
            raise HTTPException(404)
        if f.vertices is not None:
            check_fence(f.vertices)
        db.update_fence(fence_id, f.name, f.vertices)
        hub.publish({"type": "fences"})
        return fence_view(db.fence(fence_id))

    @app.delete("/api/fences/{fence_id}", dependencies=[Depends(admin)])
    def delete_fence(fence_id: int) -> dict:
        db.delete_fence(fence_id)
        hub.publish({"type": "fences"})
        return {"ok": True}

    @app.post("/api/fences/{fence_id}/assign", dependencies=[Depends(admin)])
    def assign(fence_id: int, a: AssignIn) -> dict:
        if not db.fence(fence_id):
            raise HTTPException(404)
        ids = a.device_ids if a.device_ids is not None else [d["id"] for d in db.devices()]
        fz = Fence(db.fence(fence_id)["vertices"])
        outside = []
        for i in ids:
            st = (db.device(i) or {}).get("status") or {}
            if (st.get("lat") or st.get("lon")) and fz.signed_distance(st["lat"], st["lon"]) < 0:
                outside.append({"id": i, "name": db.device(i)["name"],
                                "dist_m": round(fz.signed_distance(st["lat"], st["lon"]), 1)})
        if a.dry_run:
            return {"would_assign": ids, "outside": outside}
        for i in ids:
            db.update_device(i, fence_id=fence_id)
        hub.publish({"type": "fences"})
        return {"assigned": ids, "outside": outside}

    @app.post("/api/fences/validate")
    def validate(v: VerticesIn) -> dict:
        problems = validate_polygon(v.vertices)
        out: dict[str, Any] = {"ok": not problems, "problems": problems}
        if len(v.vertices) >= 3:
            f = Fence(v.vertices)
            out.update(area_m2=round(f.area_m2()), perimeter_m=round(f.perimeter_m()))
        return out

    @app.post("/api/fences/simplify")
    def simplify_route(v: VerticesIn) -> dict:
        return {"vertices": simplify(v.vertices, v.tolerance_m)}

    @app.post("/api/fences/import", dependencies=[Depends(admin)])
    def import_fence(i: ImportIn) -> dict:
        try:
            verts = parse_import(i.text)
        except Exception as e:
            raise HTTPException(400, f"could not parse: {e}")
        if len(verts) > P.MAX_FENCE_VERTICES:
            verts = simplify(verts, 0.5)
        check_fence(verts)
        fid = db.add_fence(i.name, verts)
        hub.publish({"type": "fences"})
        return fence_view(db.fence(fid))

    @app.get("/api/fences/{fence_id}/geojson")
    def export_geojson(fence_id: int) -> JSONResponse:
        f = db.fence(fence_id)
        if not f:
            raise HTTPException(404)
        ring = [[lon, lat] for lat, lon in f["vertices"]]
        ring.append(ring[0])
        return JSONResponse({"type": "Feature", "properties": {"name": f["name"], "version": f["version"]},
                             "geometry": {"type": "Polygon", "coordinates": [ring]}})

    # ------------------------------------------------------------------ events
    @app.get("/api/events")
    def events(limit: int = 200, device_id: int | None = None) -> list[dict]:
        rows = db.events(min(limit, 2000), device_id)
        for r in rows:
            r["name"] = EVENT_NAMES.get(r["code"], str(r["code"]))
        return rows

    @app.post("/api/events/{event_id}/ack", dependencies=[Depends(admin)])
    def ack(event_id: int) -> dict:
        db.ack_event(event_id)
        return {"ok": True}

    # ------------------------------------------------------------------ presets
    @app.get("/api/presets")
    def presets() -> dict:
        return {k: {"title": v["title"], "desc": v["desc"], "values": v["values"]} for k, v in PRESETS.items()}

    @app.post("/api/devices/{device_id}/preset", dependencies=[Depends(admin)])
    def set_preset(device_id: int, body: PresetIn) -> dict:
        """device_id 0 = all collars."""
        if body.preset not in PRESETS:
            raise HTTPException(400, f"unknown preset, use one of {list(PRESETS)}")
        if device_id and not db.device(device_id):
            raise HTTPException(404)
        ids = [d["id"] for d in db.devices()] if device_id == 0 else [device_id]
        for i in ids:
            db.set_config(i, apply_preset(db.get_config(i), body.preset))
        for i in ids:
            hub.publish({"type": "device", "device": service.public_device(db.device(i))})
        return {"applied": body.preset, "devices": ids}

    # ------------------------------------------------------------------ first-run setup checklist
    @app.get("/api/setup")
    def setup() -> dict:
        devs = db.devices()
        fences = db.fences()
        virtual = set(sim.collars) if sim else set()
        heard = [d for d in devs if d["last_seen"]]
        base_ok = bool(bridge and bridge.status().get("connected"))
        missing = [f"{d['name']} #{d['id']}" for d in devs if not d["last_seen"]]
        steps = [
            {"id": "base", "title": "Base station connected", "ok": base_ok,
             "hint": "Plug the base station into the server and set FLOCK_SERIAL_PORT (docs/06, docs/08)."
                     + (" The Lab is running, so virtual collars work without it." if sim else "")},
            {"id": "fence", "title": "At least one fence drawn", "ok": bool(fences),
             "hint": "Fences tab: draw on the map, walk the line, or import (docs/09)."},
            {"id": "collars", "title": "Collars registered", "ok": bool(devs),
             "hint": "Run tools/provision.py for each collar before flashing it (docs/07)."},
            {"id": "assigned", "title": "Every collar has a fence",
             "ok": bool(devs) and all(d["fence_id"] for d in devs),
             "hint": "Fences tab: 'Assign to all', or choose per collar."},
            {"id": "heard", "title": "Every collar has reported", "ok": bool(devs) and not missing,
             "hint": ("Never heard: " + ", ".join(missing)) if missing else "All collars have been heard."},
            {"id": "synced", "title": "Fences and settings synced",
             "ok": bool(devs) and not any(any(service.pending_summary(d).values()) for d in devs),
             "hint": "Collars marked with an hourglass are waiting for their next report."},
            {"id": "alerts", "title": "Phone alerts configured", "ok": alerts_configured,
             "hint": "Set FLOCK_NTFY_URL in server/.env and subscribe in the ntfy app (docs/08)."},
            {"id": "token", "title": "Admin token set", "ok": bool(admin_token),
             "hint": "FLOCK_ADMIN_TOKEN in server/.env protects all changes."},
        ]
        return {"steps": steps, "done": sum(s_["ok"] for s_ in steps), "total": len(steps),
                "virtual_collars": sorted(virtual), "heard": len(heard)}

    # ------------------------------------------------------------------ mock lab
    def need_sim():
        if not sim:
            raise HTTPException(404, "lab not running: start the server with --simulate")
        return sim

    @app.get("/api/lab")
    def lab_view() -> dict:
        return need_sim().view()

    @app.post("/api/lab/global", dependencies=[Depends(admin)])
    def lab_global(g: LabGlobalIn) -> dict:
        need_sim().set_global(g.speed, g.paused, g.loss)
        return sim.view()

    @app.post("/api/lab/scenario", dependencies=[Depends(admin)])
    def lab_scenario(sc: LabScenarioIn) -> dict:
        try:
            need_sim().run_scenario(sc.id)
        except KeyError:
            raise HTTPException(400, "unknown scenario")
        return sim.view()

    @app.post("/api/lab/collars", dependencies=[Depends(admin)])
    def lab_add(body: LabAddIn) -> dict:
        s_ = need_sim()
        dev_id = body.id or max([d["id"] for d in db.devices()] + [100]) + 1
        if dev_id in s_.collars:
            raise HTTPException(409, "already a virtual collar")
        if not db.device(dev_id):
            fences = db.fences()
            db.add_device(dev_id, body.name or f"Virtual {dev_id}", fences[0]["id"] if fences else None)
        s_.add_collar(dev_id)
        return s_.view()

    @app.delete("/api/lab/collars/{device_id}", dependencies=[Depends(admin)])
    def lab_remove(device_id: int, forget: bool = False) -> dict:
        need_sim().remove_collar(device_id)
        if forget:
            db.delete_device(device_id)
        return sim.view()

    @app.post("/api/lab/collars/{device_id}", dependencies=[Depends(admin)])
    def lab_set(device_id: int, body: LabCollarIn) -> dict:
        s_ = need_sim()
        if device_id not in s_.collars:
            raise HTTPException(404, "not a virtual collar")
        try:
            s_.set_collar(device_id, **body.model_dump())
        except ValueError as e:
            raise HTTPException(400, str(e))
        return s_.view()

    # ------------------------------------------------------------------ live
    @app.websocket("/ws")
    async def ws(websocket: WebSocket) -> None:
        await websocket.accept()
        hub.clients.add(websocket)
        try:
            while True:
                await websocket.receive_text()
        except WebSocketDisconnect:
            hub.clients.discard(websocket)

    return app
