"""Facts receiver. Runs on the Pi; Python standard library only.

POST /facts  - body: one JSON object (schema 1, see FACTS.md), max MAX_BODY bytes.
               201 on success; 400 on bad JSON/schema/MAC; 413 if too large.
GET  /health - 200 "ok".

With a BootService (see boot.py) the same server also answers the PXE clients:

GET  /boot?mac=<mac>                          - iPXE script: discovery, install or local disk
GET  /autoinstall/<mac>/{user,meta,vendor}-data - only while that host is being installed
POST /installed/<mac>/<generation>            - 204, or 409 if no such install is running
"""

from __future__ import annotations

import json
import os
import re
import tempfile
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import parse_qs, urlsplit

if TYPE_CHECKING:
    from homelab_discovery.boot import BootService

MAX_BODY = 1024 * 1024
SCHEMA = 1

_MAC_PATTERNS = (
    re.compile(r"[0-9a-f]{2}(:[0-9a-f]{2}){5}"),
    re.compile(r"[0-9a-f]{2}(-[0-9a-f]{2}){5}"),
    re.compile(r"[0-9a-f]{4}(\.[0-9a-f]{4}){2}"),
    re.compile(r"[0-9a-f]{12}"),
)


class FactsError(Exception):
    """Rejected facts; `status` is the HTTP status to answer with."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


def normalise_mac(value: str) -> str:
    """Return the MAC as lower case with colons; raise ValueError if it is not a MAC."""
    if not isinstance(value, str):
        raise ValueError(f"not a MAC address: {value!r}")
    text = value.strip().lower()
    if not any(p.fullmatch(text) for p in _MAC_PATTERNS):
        raise ValueError(f"not a MAC address: {value!r}")
    digits = re.sub(r"[:.\-]", "", text)
    return ":".join(digits[i : i + 2] for i in range(0, 12, 2))


def parse_facts(body: bytes) -> dict:
    """Validate a facts body and return it with the MAC normalised; raise FactsError."""
    if len(body) > MAX_BODY:
        raise FactsError(413, f"body larger than {MAX_BODY} bytes")
    try:
        facts = json.loads(body)
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise FactsError(400, f"invalid JSON: {e}") from e
    if not isinstance(facts, dict):
        raise FactsError(400, "facts must be a JSON object")
    if facts.get("schema") != SCHEMA:
        raise FactsError(400, f"unsupported schema {facts.get('schema')!r}, expected {SCHEMA}")
    try:
        facts["mac"] = normalise_mac(facts.get("mac"))
    except ValueError as e:
        raise FactsError(400, str(e)) from e
    return facts


def store_facts(body: bytes, facts_dir: Path, now: datetime) -> Path:
    """Validate the body and store it as <facts_dir>/<mac-with-dashes>.json."""
    facts = parse_facts(body)
    facts["received_at"] = now.isoformat()
    facts_dir.mkdir(parents=True, exist_ok=True)
    path = facts_dir / (facts["mac"].replace(":", "-") + ".json")
    # Write to a temporary file first so a half-written report is never left behind.
    fd, tmp = tempfile.mkstemp(dir=facts_dir, prefix=".incoming-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(facts, f, indent=2, sort_keys=True)
            f.write("\n")
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    return path


def make_server(
    facts_dir: Path,
    host: str = "0.0.0.0",
    port: int = 8081,
    boot: BootService | None = None,
) -> ThreadingHTTPServer:
    """Create (not start) the HTTP server; with `boot`, also serve the PXE endpoints."""

    class Handler(BaseHTTPRequestHandler):
        server_version = "homelab-discovery"

        def _answer(self, status: int, text: str) -> None:
            data = text.encode() if status == 200 else (text + "\n").encode()
            self.send_response(status)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self) -> None:  # noqa: N802 - name required by BaseHTTPRequestHandler
            url = urlsplit(self.path)
            parts = [p for p in url.path.split("/") if p]
            if url.path == "/health":
                self._answer(200, "ok")
            elif boot is not None and url.path == "/boot":
                mac = parse_qs(url.query).get("mac", [""])[0]
                try:
                    script = boot.boot_script(mac, datetime.now(UTC))
                except ValueError as e:
                    self._answer(400, str(e))
                    return
                self.log_message("boot %s -> %s", mac, script.splitlines()[1])
                self._answer(200, script)
            elif boot is not None and len(parts) == 3 and parts[0] == "autoinstall":
                self._autoinstall(parts[1], parts[2])
            else:
                self._answer(404, "not found")

        def _autoinstall(self, mac: str, name: str) -> None:
            try:
                if name == "user-data":
                    text = boot.user_data(mac)
                elif name == "meta-data":
                    text = boot.meta_data(mac)
                elif name == "vendor-data":
                    text = "" if boot.user_data(mac) is not None else None
                else:
                    text = None
            except ValueError as e:
                self._answer(400, str(e))
                return
            if text is None:
                self._answer(404, "no install running for this machine")
            else:
                self._answer(200, text)

        def do_POST(self) -> None:  # noqa: N802
            parts = [p for p in urlsplit(self.path).path.split("/") if p]
            if boot is not None and len(parts) == 3 and parts[0] == "installed":
                self._installed(parts[1], parts[2])
                return
            if self.path != "/facts":
                self._answer(404, "not found")
                return
            try:
                length = int(self.headers.get("Content-Length", ""))
            except ValueError:
                self._answer(411, "Content-Length required")
                return
            if length < 0 or length > MAX_BODY:
                self.close_connection = True
                self._answer(413, f"body larger than {MAX_BODY} bytes")
                return
            body = self.rfile.read(length)
            try:
                path = store_facts(body, facts_dir, datetime.now(UTC))
            except FactsError as e:
                self._answer(e.status, str(e))
                return
            self.log_message("stored %s", path.name)
            self._answer(201, path.name)

        def _installed(self, mac: str, generation: str) -> None:
            try:
                ok = boot.installed(mac, int(generation), datetime.now(UTC))
            except ValueError as e:
                self._answer(400, str(e))
                return
            if not ok:
                self._answer(409, "no install of that generation is running")
                return
            self.log_message("installed %s generation %s", mac, generation)
            self.send_response(204)
            self.end_headers()

    return ThreadingHTTPServer((host, port), Handler)
