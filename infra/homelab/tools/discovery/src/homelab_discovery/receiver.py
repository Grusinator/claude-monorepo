"""Facts receiver. Runs on the Pi; Python standard library only.

POST /facts  - body: one JSON object (schema 1, see FACTS.md), max MAX_BODY bytes.
               201 on success; 400 on bad JSON/schema/MAC; 413 if too large.
GET  /health - 200 "ok".
"""

from __future__ import annotations

from datetime import datetime
from http.server import ThreadingHTTPServer
from pathlib import Path

MAX_BODY = 1024 * 1024


class FactsError(Exception):
    """Rejected facts; `status` is the HTTP status to answer with."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


def normalise_mac(value: str) -> str:
    """Return the MAC as lower case with colons; raise ValueError if it is not a MAC."""
    raise NotImplementedError


def store_facts(body: bytes, facts_dir: Path, now: datetime) -> Path:
    """Validate the body and store it as <facts_dir>/<mac-with-dashes>.json."""
    raise NotImplementedError


def make_server(facts_dir: Path, host: str = "0.0.0.0", port: int = 8081) -> ThreadingHTTPServer:
    """Create (not start) the HTTP server."""
    raise NotImplementedError
