"""Pl@ntNet (D10): which plant is on a note's photos. Free up to 500 identifications a day.

Only the photos go: scaled-down JPEGs without EXIF (no position, no camera), no names or text.
The key goes in the query string, so the URL is never logged or put in an error message."""

import logging
from dataclasses import dataclass

import httpx

URL = "https://my-api.plantnet.org/v2/identify/all"
MAX_PHOTOS = 5
GUESSES = 3
TIMEOUT_S = 30

log = logging.getLogger(__name__)


class PlantNetError(RuntimeError):
    pass


@dataclass
class Guess:
    latin: str
    dansk: str | None
    procent: int


def parse(body: dict) -> list[Guess]:
    out = []
    for r in body.get("results", [])[:GUESSES]:
        sp = r.get("species") or {}
        names = sp.get("commonNames") or []
        out.append(
            Guess(sp.get("scientificNameWithoutAuthor", "?"), names[0] if names else None,
                  round(float(r.get("score", 0)) * 100))
        )  # fmt: skip
    return out


def identify(
    photos: list[bytes], api_key: str, http: httpx.Client | None = None
) -> tuple[list[Guess], int | None]:
    """The best guesses and how many identifications are left today."""
    photos = photos[:MAX_PHOTOS]
    files = [("images", (f"foto{i}.jpg", p, "image/jpeg")) for i, p in enumerate(photos, 1)]
    files += [("organs", (None, "auto")) for _ in photos]
    http = http or httpx.Client(timeout=TIMEOUT_S, headers={"User-Agent": "markregister"})
    try:
        r = http.post(
            URL, params={"api-key": api_key, "lang": "da", "nb-results": GUESSES}, files=files
        )
    except httpx.HTTPError as e:
        log.warning("Pl@ntNet: %s", type(e).__name__)
        raise PlantNetError("Pl@ntNet svarer ikke lige nu. Prøv igen senere.") from None
    if r.status_code == 404:
        raise PlantNetError("Pl@ntNet kendte ingen art på billederne. Prøv et tættere foto.")
    if r.status_code == 429:
        raise PlantNetError("Dagens 500 opslag hos Pl@ntNet er brugt. Prøv igen i morgen.")
    if r.status_code in (401, 403):
        log.warning("Pl@ntNet: %s", r.status_code)
        raise PlantNetError("Pl@ntNet afviste nøglen. Tjek MARKREGISTER_PLANTNET_API_KEY.")
    if r.status_code != 200:
        log.warning("Pl@ntNet: %s", r.status_code)
        raise PlantNetError("Pl@ntNet svarer ikke lige nu. Prøv igen senere.")
    body = r.json()
    return parse(body), body.get("remainingIdentificationRequests")
