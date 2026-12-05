"""SGAV (Landbrugsstyrelsen) open map server: the fields every farm reported in its single
application.

Layer `Marker:Marker_<year>` (2008 onwards): field number, area, CVR, crop code, field block,
geometry in EPSG:25832. Open data, no key. See decisions/003-datakilder.md.
"""

import json
import re
from dataclasses import dataclass
from datetime import date

import httpx
from shapely.geometry import shape
from shapely.geometry.base import BaseGeometry

WFS_URL = "https://geodata.fvm.dk/geoserver/wfs"
FIRST_YEAR = 2008
CVR_RE = re.compile(r"^\d{8}$")


class SgavError(Exception):
    pass


@dataclass
class ReportedField:
    aar: int
    marknr: str
    cvr: str | None
    journalnr: str | None
    afgkode: int | None
    afgroede: str | None
    imk_areal: float | None
    gb_anmeldt: float | None
    markblok: str | None
    geometry: BaseGeometry


def _decode(content: bytes) -> dict:
    # The server says ISO-8859-1 for JSON (æ, ø, å as single bytes).
    try:
        text = content.decode("utf-8")
    except UnicodeDecodeError:
        text = content.decode("cp1252")
    return json.loads(text)


def parse(year: int, data: dict) -> list[ReportedField]:
    fields = []
    for f in data.get("features", []):
        p = f.get("properties") or {}
        if not f.get("geometry"):
            continue
        code = p.get("Afgkode")
        fields.append(
            ReportedField(
                aar=year,
                marknr=str(p.get("Marknr") or "").strip(),
                cvr=(str(p["CVR"]).strip() or None) if p.get("CVR") else None,
                journalnr=p.get("Journalnr"),
                afgkode=int(code) if code is not None else None,
                afgroede=p.get("Afgroede"),
                imk_areal=p.get("IMK_areal"),
                gb_anmeldt=p.get("GBanmeldt"),
                markblok=p.get("Markblok"),
                geometry=shape(f["geometry"]),
            )
        )
    return fields


def _get(http: httpx.Client, year: int, **params) -> list[ReportedField]:
    try:
        r = http.get(
            WFS_URL,
            params={
                "service": "WFS",
                "version": "2.0.0",
                "request": "GetFeature",
                "typeNames": f"Marker:Marker_{year}",
                "outputFormat": "application/json",
                "srsName": "urn:ogc:def:crs:EPSG::25832",
                **params,
            },
        )
    except httpx.HTTPError as e:
        raise SgavError(f"Landbrugsstyrelsens kortserver svarer ikke ({type(e).__name__}).") from e
    if r.status_code != 200 or "json" not in r.headers.get("content-type", ""):
        raise SgavError(f"Ingen markdata for {year} (svar {r.status_code}).")
    return parse(year, _decode(r.content))


def client() -> httpx.Client:
    return httpx.Client(timeout=60, headers={"User-Agent": "markregister"})


def fields_by_cvr(cvr: str, year: int, http: httpx.Client | None = None) -> list[ReportedField]:
    if not CVR_RE.match(cvr or ""):
        raise ValueError("Et CVR-nummer er 8 cifre.")
    return _get(http or client(), year, CQL_FILTER=f"CVR='{cvr}'")


def fields_at_point(
    x: float, y: float, year: int, http: httpx.Client | None = None
) -> list[ReportedField]:
    """Reported fields covering a point (EPSG:25832): how a farmer finds their own CVR."""
    bbox = f"{x - 1},{y - 1},{x + 1},{y + 1},urn:ogc:def:crs:EPSG::25832"
    return _get(http or client(), year, bbox=bbox, count="20")


def fields_in_bbox(
    bounds: tuple[float, float, float, float], year: int, http: httpx.Client | None = None
) -> list[ReportedField]:
    """Every reported field touching a box (EPSG:25832), whoever reported it."""
    minx, miny, maxx, maxy = bounds
    if (maxx - minx) * (maxy - miny) > 25_000_000:  # 5 x 5 km
        raise ValueError("Området er for stort til at hente marker på én gang.")
    bbox = f"{minx},{miny},{maxx},{maxy},urn:ogc:def:crs:EPSG::25832"
    return _get(http or client(), year, bbox=bbox, count="2000")


def latest_year(today: date | None = None) -> int:
    """The newest year with published fields: the current year from summer, else last year."""
    today = today or date.today()
    return today.year if today.month >= 7 else today.year - 1


SOIL_LAYER = "Jordbunds_og_terraenforhold:Jordbundskort_2024"
PEAT_LAYER = "Jordbunds_og_terraenforhold:Toerverig_lavbund_2024"
RETENTION_LAYER = "Udledningsbaseret_mark_regulering:Kvaelstofretention_UMR_2027"  # RetTot, %
LIMIT_LAYER = (
    "Udledningsbaseret_mark_regulering:Udledningsgraenser_til_Udledningsbaseret_Markregulering_2027"
)


def layer_in_bbox(
    layer: str, bounds: tuple[float, float, float, float], http: httpx.Client | None = None
) -> list[tuple[dict, BaseGeometry]]:
    """Any layer's features touching a box (EPSG:25832): (properties, geometry)."""
    minx, miny, maxx, maxy = bounds
    http = http or client()
    try:
        r = http.get(
            WFS_URL,
            params={
                "service": "WFS",
                "version": "2.0.0",
                "request": "GetFeature",
                "typeNames": layer,
                "outputFormat": "application/json",
                "srsName": "urn:ogc:def:crs:EPSG::25832",
                "bbox": f"{minx},{miny},{maxx},{maxy},urn:ogc:def:crs:EPSG::25832",
                "count": "5000",
            },
        )
    except httpx.HTTPError as e:
        raise SgavError(f"Landbrugsstyrelsens kortserver svarer ikke ({type(e).__name__}).") from e
    if r.status_code != 200 or "json" not in r.headers.get("content-type", ""):
        raise SgavError(f"Kortlaget kunne ikke hentes (svar {r.status_code}).")
    return [
        (f.get("properties") or {}, shape(f["geometry"]))
        for f in _decode(r.content).get("features", [])
        if f.get("geometry")
    ]
