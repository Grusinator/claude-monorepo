"""Facts receiver. Runs on the Pi; Python standard library only.

POST /facts  - body: one JSON object (schema 1, see FACTS.md), max MAX_BODY bytes.
               201 on success; 400 on bad JSON/schema/MAC; 413 if too large.
GET  /health - 200 "ok".
"""

from __future__ import annotations

import json
import os
import re
import tempfile
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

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


def make_server(facts_dir: Path, host: str = "0.0.0.0", port: int = 8081) -> ThreadingHTTPServer:
    """Create (not start) the HTTP server."""

    class Handler(BaseHTTPRequestHandler):
        server_version = "homelab-discovery"

        def _answer(self, status: int, text: str) -> None:
            data = (text + "\n").encode() if status != 200 else text.encode()
            self.send_response(status)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self) -> None:  # noqa: N802 - name required by BaseHTTPRequestHandler
            if self.path == "/health":
                self._answer(200, "ok")
            else:
                self._answer(404, "not found")

        def do_POST(self) -> None:  # noqa: N802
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

    return ThreadingHTTPServer((host, port), Handler)
