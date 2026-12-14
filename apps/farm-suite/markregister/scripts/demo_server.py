"""The app on 127.0.0.1:8011 against the DEMO database, with SGAV and Datafordeler
(parcels, addresses) replaced by the tests' fakes, so screenshots show anonymised data.
The orthophoto is still real.

    $env:MARKREGISTER_DATABASE_URL=<the demo URL from CLAUDE.md, "Map">
    uv run python scripts/demo_server.py
"""

import sys
from pathlib import Path

import httpx
import uvicorn

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from markregister.adapters import datafordeler, sgav  # noqa: E402
from markregister.config import get_settings  # noqa: E402
from tests import fakes  # noqa: E402
from tests.test_ejendom_kandidater import field_point  # noqa: E402


def main() -> None:
    if not get_settings().database_url.rstrip("/").endswith("_demo"):
        raise SystemExit("MARKREGISTER_DATABASE_URL must point at a *_demo database.")
    fake = fakes.datafordeler(field_point("15-0"))
    real = httpx.HTTPTransport()

    def route(request: httpx.Request) -> httpx.Response:
        if request.url.host.startswith(("graphql.", "wfs.")):
            return fake._transport.handle_request(request)
        return real.handle_request(request)  # orthophoto tiles

    datafordeler.client = lambda: httpx.Client(transport=httpx.MockTransport(route), timeout=30)
    sgav.client = lambda: fakes.sgav()
    sgav.latest_year = lambda today=None: 2026
    uvicorn.run("markregister.main:app", host="127.0.0.1", port=8011)


if __name__ == "__main__":
    main()
