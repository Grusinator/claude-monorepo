"""Datafordeler (datafordeler.dk): orthophoto tiles and cadastral parcels (B1).

The API key is a secret of the farm's Datafordeler account. It stays on the server:
browsers get tiles through our own `/kort/luftfoto/...` route, never the key.
Nothing here logs a URL with the key in it.
"""

import logging
import re
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING

import httpx

if TYPE_CHECKING:
    from shapely.geometry.base import BaseGeometry

# httpx logs every request URL at INFO, and our URLs carry the key.
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger(__name__)

# GeoDanmark spring orthophoto in Web Mercator tiles (the same grid as OpenStreetMap).
ORTHOPHOTO_URL = "https://wmts.datafordeler.dk/GeoDanmarkOrto/orto_foraar_webm/1.0.0/WMTS"
ORTHOPHOTO_PARAMS = {
    "service": "WMTS",
    "request": "GetTile",
    "version": "1.0.0",
    "layer": "orto_foraar_webm",
    "style": "default",
    "format": "image/jpeg",
    "tileMatrixSet": "DFD_GoogleMapsCompatible",
}
MAX_ZOOM = 21
# A new key is not known everywhere at once: Datafordeler then answers 401 now and then.
RETRY_STATUS = {401, 429, 500, 502, 503, 504}
ATTEMPTS = 3


@dataclass
class Tile:
    content: bytes
    media_type: str


class DatafordelerError(Exception):
    """Datafordeler did not deliver. The message never contains the key."""


_client: httpx.Client | None = None


def client() -> httpx.Client:
    global _client
    if _client is None:
        _client = httpx.Client(timeout=15, headers={"User-Agent": "markregister"})
    return _client


def orthophoto_tile(z: int, x: int, y: int, api_key: str, http: httpx.Client | None = None) -> Tile:
    if not (0 <= z <= MAX_ZOOM and 0 <= x < 2**z and 0 <= y < 2**z):
        raise ValueError("Ugyldigt kortfelt.")
    params = {
        **ORTHOPHOTO_PARAMS,
        "tileMatrix": str(z),
        "tileRow": str(y),
        "tileCol": str(x),
        "apikey": api_key,
    }
    http = http or client()
    status = None
    for attempt in range(ATTEMPTS):
        try:
            r = http.get(ORTHOPHOTO_URL, params=params)
        except httpx.HTTPError as e:
            status = type(e).__name__
        else:
            status = r.status_code
            ctype = r.headers.get("content-type", "")
            if r.status_code == 200 and ctype.startswith("image/"):
                return Tile(r.content, ctype.split(";")[0])
            if r.status_code not in RETRY_STATUS:
                break
        if attempt < ATTEMPTS - 1:
            time.sleep(0.2 * (attempt + 1))
    log.warning("Luftfoto %s/%s/%s: Datafordeler svarede %s", z, x, y, status)
    raise DatafordelerError(f"Datafordeler svarede {status}.")


# --- Hillshade (U9a): the terrain model's shaded relief as Web Mercator tiles, via WMS ---
HILLSHADE_URL = "https://wms.datafordeler.dk/DHMNedboer/dhm/1.0.0/WMS"
HILLSHADE_LAYER = "dhm_terraen_skyggekort"
MERCATOR_HALF = 20037508.342789244


def hillshade_tile(z: int, x: int, y: int, api_key: str, http: httpx.Client | None = None) -> Tile:
    if not (0 <= z <= MAX_ZOOM and 0 <= x < 2**z and 0 <= y < 2**z):
        raise ValueError("Ugyldigt kortfelt.")
    size = 2 * MERCATOR_HALF / 2**z
    minx, maxy = -MERCATOR_HALF + x * size, MERCATOR_HALF - y * size
    params = {
        "service": "WMS", "version": "1.3.0", "request": "GetMap", "layers": HILLSHADE_LAYER,
        "styles": "", "crs": "EPSG:3857", "bbox": f"{minx},{maxy - size},{minx + size},{maxy}",
        "width": "256", "height": "256", "format": "image/png", "transparent": "true",
        "apikey": api_key,
    }  # fmt: skip
    http = http or client()
    status = None
    for attempt in range(ATTEMPTS):
        try:
            r = http.get(HILLSHADE_URL, params=params)
        except httpx.HTTPError as e:
            status = type(e).__name__
        else:
            status = r.status_code
            ctype = r.headers.get("content-type", "")
            if r.status_code == 200 and ctype.startswith("image/"):
                return Tile(r.content, ctype.split(";")[0])
            if r.status_code not in RETRY_STATUS:
                break
        if attempt < ATTEMPTS - 1:
            time.sleep(0.2 * (attempt + 1))
    log.warning("Skyggekort %s/%s/%s: Datafordeler svarede %s", z, x, y, status)
    raise DatafordelerError(f"Datafordeler svarede {status}.")


# --- Cadastral parcels (jordstykker), Matriklen2 (B1) ---

MATRIKEL_URL = "https://wfs.datafordeler.dk/MATRIKLEN2/MatGaeldendeOgForeloebigWFS/1.0.0/WFS"
NS = {
    "wfs": "http://www.opengis.net/wfs/2.0",
    "gml": "http://www.opengis.net/gml/3.2",
    "mat": "http://data.gov.dk/schemas/matrikel/1",
}


@dataclass
class Parcel:
    ejerlavskode: int
    matrikelnummer: str
    bfe_nr: int | None
    kommunekode: str | None
    geometry: "BaseGeometry"


def _ring(pos_list: str) -> list[tuple[float, float]]:
    n = [float(v) for v in pos_list.split()]
    return list(zip(n[0::2], n[1::2], strict=True))


def _polygons(geom_el) -> list:
    from shapely.geometry import Polygon

    polys = []
    for p in geom_el.iter(f"{{{NS['gml']}}}Polygon"):
        ext = p.find("gml:exterior//gml:posList", NS)
        if ext is None:
            continue
        holes = [_ring(h.text) for h in p.findall("gml:interior//gml:posList", NS)]
        polys.append(Polygon(_ring(ext.text), holes))
    return polys


def parse_parcels(gml: bytes | str) -> list[Parcel]:
    """Parcels from a WFS 2.0 GML answer in EPSG:25832 (axis order easting, northing)."""
    from xml.etree import ElementTree

    from shapely.geometry import MultiPolygon

    root = ElementTree.fromstring(gml.encode() if isinstance(gml, str) else gml)
    if root.tag.endswith("ExceptionReport"):
        raise DatafordelerError("Datafordeler afviste forespørgslen.")
    parcels = []
    for el in root.iter(f"{{{NS['mat']}}}Jordstykke_Gaeldende"):

        def text(tag: str, el=el) -> str | None:
            found = el.find(f"mat:{tag}", NS)
            return found.text.strip() if found is not None and found.text else None

        geom_el = el.find("mat:geometri", NS)
        polys = _polygons(geom_el) if geom_el is not None else []
        if not polys or not text("ejerlavskode") or not text("matrikelnummer"):
            continue
        bfe = text("samletFastEjendomLokalId")
        parcels.append(
            Parcel(
                ejerlavskode=int(text("ejerlavskode")),
                matrikelnummer=text("matrikelnummer"),
                bfe_nr=int(bfe) if bfe and bfe.isdigit() else None,
                kommunekode=text("kommunekode"),
                geometry=MultiPolygon(polys),
            )
        )
    return parcels


def _matrikel(api_key: str, http: httpx.Client | None, **params) -> list[Parcel]:
    http = http or client()
    query = {
        "service": "WFS",
        "version": "2.0.0",
        "request": "GetFeature",
        "typeNames": "mat:Jordstykke_Gaeldende",
        "srsName": "urn:ogc:def:crs:EPSG::25832",
        **params,
        "apikey": api_key,
    }
    status = None
    for attempt in range(ATTEMPTS):
        try:
            r = http.get(MATRIKEL_URL, params=query, timeout=60)
        except httpx.HTTPError as e:
            status = type(e).__name__
        else:
            status = r.status_code
            if r.status_code == 200:
                return parse_parcels(r.content)
            if r.status_code not in RETRY_STATUS:
                break
        if attempt < ATTEMPTS - 1:
            time.sleep(0.5 * (attempt + 1))
    log.warning("Matrikler: Datafordeler svarede %s", status)
    raise DatafordelerError(f"Datafordeler svarede {status}.")


def parcels_in_bbox(
    bounds: tuple[float, float, float, float], api_key: str, http: httpx.Client | None = None
) -> list[Parcel]:
    """Parcels touching a box (minx, miny, maxx, maxy) in EPSG:25832."""
    minx, miny, maxx, maxy = bounds
    if (maxx - minx) * (maxy - miny) > 25_000_000:  # 5 x 5 km
        raise ValueError("Området er for stort til at hente matrikler på én gang.")
    bbox = f"{minx},{miny},{maxx},{maxy},urn:ogc:def:crs:EPSG::25832"
    return _matrikel(api_key, http, bbox=bbox)


def parcel_by_number(
    ejerlavskode: int, matrikelnummer: str, api_key: str, http: httpx.Client | None = None
) -> list[Parcel]:
    if not re.fullmatch(r"[0-9]{1,5}[a-zæøå]{0,3}", matrikelnummer or ""):
        raise ValueError("Et matrikelnummer er fx 23c.")
    flt = f"ejerlavskode={int(ejerlavskode)} AND matrikelnummer='{matrikelnummer}'"
    return _matrikel(api_key, http, CQL_FILTER=flt)


# --- Addresses, DAR (GraphQL) ---

DAR_URL = "https://graphql.datafordeler.dk/DAR/v3"


@dataclass
class Address:
    id: str  # DAR husnummer id
    betegnelse: str  # e.g. "Vestergade 1, 8800 Viborg"
    adgangspunkt: str | None = None


def _dar(query: str, variables: dict, api_key: str, http: httpx.Client | None) -> dict:
    http = http or client()
    status = None
    for attempt in range(ATTEMPTS):
        try:
            r = http.post(
                DAR_URL, params={"apiKey": api_key}, json={"query": query, "variables": variables}
            )
        except httpx.HTTPError as e:
            status = type(e).__name__
        else:
            status = r.status_code
            if r.status_code == 200:
                data = r.json()
                if data.get("errors"):
                    log.warning("DAR: %s", data["errors"][0].get("message", "")[:200])
                    raise DatafordelerError("Adresseregistret afviste søgningen.")
                return data["data"]
            if r.status_code not in RETRY_STATUS:
                break
        if attempt < ATTEMPTS - 1:
            time.sleep(0.3 * (attempt + 1))
    log.warning("Adresser: Datafordeler svarede %s", status)
    raise DatafordelerError(f"Datafordeler svarede {status}.")


def _now() -> str:
    from datetime import UTC, datetime

    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


HUSNUMMER_QUERY = """
query($t: DafDateTime!, $where: DAR_HusnummerFilterInput, $first: Int) {
  DAR_Husnummer(first: $first, virkningstid: $t, registreringstid: $t, where: $where) {
    nodes { id_lokalId adgangsadressebetegnelse adgangspunkt }
  }
}"""
PUNKT_QUERY = """
query($t: DafDateTime!, $id: String!) {
  DAR_Adressepunkt(first: 1, virkningstid: $t, registreringstid: $t,
                   where: { id_lokalId: { eq: $id } }) {
    nodes { position { wkt } }
  }
}"""


def _husnumre(prefix: str, first: int, api_key: str, http) -> list[Address]:
    where = {"adgangsadressebetegnelse": {"startsWith": prefix}}
    data = _dar(HUSNUMMER_QUERY, {"t": _now(), "where": where, "first": first}, api_key, http)
    return [
        Address(n["id_lokalId"], n["adgangsadressebetegnelse"], n.get("adgangspunkt"))
        for n in (data.get("DAR_Husnummer") or {}).get("nodes", [])
    ]


def search_addresses(text: str, api_key: str, http: httpx.Client | None = None) -> list[Address]:
    """Addresses for what someone types: "Vestergade 1, 8800 Viborg" or "vestergade 1 viborg".

    DAR can only search from the start of the address, so "street number" is searched,
    and any words after it (postcode, town) filter the result.
    """
    text = " ".join((text or "").replace(",", ", ").split()).replace(" ,", ",")
    if len(text) < 3:
        return []
    text = text[0].upper() + text[1:]
    m = re.match(r"^(.*?\d+[A-Za-zÆØÅæøå]?)(?![\wÆØÅæøå]),?\s*(.*)$", text)
    if not m:  # no house number yet: street names only
        return _husnumre(text, 10, api_key, http)
    street, rest = m.group(1).strip(), m.group(2).lower().split()
    found = _husnumre(f"{street},", 100 if rest else 10, api_key, http)
    if rest:
        found = [a for a in found if all(w.strip(",") in a.betegnelse.lower() for w in rest)]
    return found[:10]


def address_by_id(
    address_id: str, api_key: str, http: httpx.Client | None = None
) -> tuple[Address, tuple[float, float]] | None:
    """The address and its point (EPSG:25832 x, y), looked up again on the server."""
    if not re.fullmatch(r"[0-9a-f-]{36}", address_id or ""):
        raise ValueError("Ukendt adresse.")
    where = {"id_lokalId": {"eq": address_id}}
    data = _dar(HUSNUMMER_QUERY, {"t": _now(), "where": where, "first": 1}, api_key, http)
    nodes = (data.get("DAR_Husnummer") or {}).get("nodes", [])
    if not nodes or not nodes[0].get("adgangspunkt"):
        return None
    n = nodes[0]
    a = Address(n["id_lokalId"], n["adgangsadressebetegnelse"], n["adgangspunkt"])
    data = _dar(PUNKT_QUERY, {"t": _now(), "id": a.adgangspunkt}, api_key, http)
    points = (data.get("DAR_Adressepunkt") or {}).get("nodes", [])
    wkt = (points[0].get("position") or {}).get("wkt", "") if points else ""
    m = re.match(r"POINT \(([\d.]+) ([\d.]+)\)", wkt)
    if not m:
        return None
    return a, (float(m.group(1)), float(m.group(2)))


def parcels_at_point(
    x: float, y: float, api_key: str, http: httpx.Client | None = None
) -> list[Parcel]:
    """The parcel(s) containing a point (EPSG:25832)."""
    from shapely.geometry import Point

    found = parcels_in_bbox((x - 1, y - 1, x + 1, y + 1), api_key, http)
    point = Point(x, y)
    return [p for p in found if p.geometry.buffer(0.5).contains(point)]


def parcels_by_bfe(bfe: list[int], api_key: str, http: httpx.Client | None = None) -> list[Parcel]:
    """Every parcel of these properties (BFE numbers): the whole property from one parcel."""
    ids = sorted({int(b) for b in bfe})[:20]
    if not ids:
        return []
    flt = " OR ".join(f"samletFastEjendomLokalId={b}" for b in ids)
    return _matrikel(api_key, http, CQL_FILTER=flt)
