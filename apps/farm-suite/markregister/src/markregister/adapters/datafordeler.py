"""Datafordeler (datafordeler.dk): orthophoto tiles, and later cadastral parcels (B1).

The API key is a secret of the farm's Datafordeler account. It stays on the server:
browsers get tiles through our own `/kort/luftfoto/...` route, never the key.
Nothing here logs a URL with the key in it.
"""

import logging
import time
from dataclasses import dataclass

import httpx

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
