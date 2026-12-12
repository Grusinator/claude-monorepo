"""T0.8 end to end: the real stack (Caddy + app + DB) in Docker, through the LAN address, in Edge.

Opt-in, because it needs the running stack and a browser:

    docker compose up -d --build --wait
    $env:MARKREGISTER_E2E_URL="https://192.168.32.8"; uv run pytest tests/test_e2e.py

The browser trusts only our local CA (by its public key), not every certificate.
Screenshots go to docs/screenshots/t0.8-*.png.
"""

import base64
import hashlib
import os
import re
import socket
import ssl
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlparse

import httpx
import pyotp
import pytest
from cryptography import x509
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

APP_DIR = Path(__file__).resolve().parents[1]
SHOTS = APP_DIR / "docs" / "screenshots"
URL = os.environ.get("MARKREGISTER_E2E_URL", "").rstrip("/")
HOST = urlparse(URL).hostname

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.skipif(not URL, reason="set MARKREGISTER_E2E_URL to run end-to-end tests"),
]


@pytest.fixture(scope="module")
def ca_file(tmp_path_factory) -> Path:
    """The CA certificate, downloaded over plain http the way a phone would get it."""
    r = httpx.get(f"http://{HOST}/markregister-ca.crt")
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/x-x509-ca-cert"
    path = tmp_path_factory.mktemp("ca") / "root.crt"
    path.write_bytes(r.content)
    return path


def _dotenv(path: Path) -> dict[str, str]:
    values = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            key, _, value = line.partition("=")
            values[key.strip()] = value.strip()
    return values


@pytest.fixture(scope="module")
def demo():
    """A demo user in the running stack's database, encrypted with the stack's own key.

    conftest.py sets a test-only secret key for the unit tests; here we need the app's real
    settings from .env instead, or the app cannot decrypt the demo user's 2FA secret.
    """
    from markregister.config import get_settings
    from markregister.db import get_engine

    env = _dotenv(APP_DIR / ".env")
    saved = {k: os.environ.get(k) for k in ("MARKREGISTER_SECRET_KEY", "MARKREGISTER_DATABASE_URL")}
    for key in saved:
        os.environ[key] = env[key]
    get_settings.cache_clear()
    get_engine.cache_clear()
    sys.path.insert(0, str(APP_DIR / "scripts"))
    from demo_user import demo_user

    try:
        with demo_user() as u:
            yield u
    finally:
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        get_settings.cache_clear()
        get_engine.cache_clear()


def test_https_certificate_verifies_against_the_local_ca(ca_file):
    r = httpx.get(f"{URL}/health", verify=str(ca_file))
    assert r.status_code == 200 and r.json()["db"] == "ok"
    assert "server" not in r.headers  # no version banner


def test_http_redirects_to_https():
    r = httpx.get(f"http://{HOST}/login", follow_redirects=False)
    assert r.status_code == 308
    assert r.headers["location"] == f"https://{HOST}/login"


def test_only_the_proxy_listens_on_the_network():
    out = subprocess.run(
        ["docker", "compose", "ps", "--format", "{{.Service}} {{.Publishers}}"],
        cwd=APP_DIR,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    for line in out.splitlines():
        service = line.split()[0]
        if service == "markregister-proxy":
            assert "0.0.0.0 443 443" in line
        else:
            assert "0.0.0.0" not in line, line  # app and DB: 127.0.0.1 only


def _verified_server_spki(ca_file: Path) -> str:
    """SPKI hash of the server's certificate, after checking that our local CA issued it.

    Edge's --ignore-certificate-errors-spki-list matches the server certificate, not the CA,
    so we verify the chain ourselves first and then pin exactly that certificate.
    """
    ctx = ssl.create_default_context(cafile=str(ca_file))
    ctx.check_hostname = False  # an IP has no SNI; the chain is still verified
    with socket.create_connection((HOST, 443), timeout=5) as raw:
        with ctx.wrap_socket(raw, server_hostname=HOST) as tls:
            der = tls.getpeercert(binary_form=True)
    cert = x509.load_der_x509_certificate(der)
    spki = cert.public_key().public_bytes(Encoding.DER, PublicFormat.SubjectPublicKeyInfo)
    return base64.b64encode(hashlib.sha256(spki).digest()).decode()


def test_login_pwa_and_offline_in_edge(ca_file, demo, tmp_path):
    from playwright.sync_api import sync_playwright

    SHOTS.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        # The SPKI pin is only honoured with a dedicated profile directory.
        ctx = p.chromium.launch_persistent_context(
            str(tmp_path / "profile"),
            channel="msedge",
            args=[f"--ignore-certificate-errors-spki-list={_verified_server_spki(ca_file)}"],
            viewport={"width": 390, "height": 844},
            device_scale_factor=2,
            is_mobile=True,
            has_touch=True,
        )
        page = ctx.new_page()

        # Log in through the LAN address.
        page.goto(f"{URL}/")
        assert page.url == f"{URL}/login"
        page.fill("input[name=email]", demo.email)
        page.fill("input[name=kodeord]", demo.password)
        page.click("button[type=submit]")
        page.wait_for_url(f"{URL}/login/2fa")
        page.fill("input[name=kode]", pyotp.TOTP(demo.secret).now())
        page.click("button[type=submit]")
        page.wait_for_url(re.compile(r"/(idag|bedrift)$"))  # I dag, or Marker without fields
        page.screenshot(path=str(SHOTS / "t0.8-https-forside-mobil.png"), full_page=True)

        # The service worker is active and the app can be installed on the home screen.
        assert page.evaluate("navigator.serviceWorker.ready.then(r => !!r.active)")
        cdp = ctx.new_cdp_session(page)
        page.reload()
        errors = cdp.send("Page.getInstallabilityErrors")["installabilityErrors"]
        assert errors == [], errors

        # Which client address the app recorded for this session.
        page.goto(f"{URL}/sessioner")
        ip_text = page.locator(".card.row span").last.inner_text()
        print("session line:", ip_text)

        # Without network, pages fall back to the offline page.
        ctx.set_offline(True)
        page.goto(f"{URL}/sessioner")
        assert "Ingen forbindelse" in page.content()
        page.screenshot(path=str(SHOTS / "t0.8-offline-mobil.png"), full_page=True)
        ctx.set_offline(False)
        ctx.close()
