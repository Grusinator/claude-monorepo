"""T0.8: security headers, host check and PWA files (the parts that live in the app)."""

import json

import pytest

from markregister.config import Settings, get_settings
from markregister.web.headers import security_headers
from tests.helpers import login

SECURITY_HEADERS = security_headers(get_settings().map_image_hosts())


@pytest.mark.parametrize("path", ["/health", "/login", "/static/app.css", "/manifest.webmanifest"])
def test_security_headers_on_public_responses(client, path):
    r = client.get(path)
    for name, value in SECURITY_HEADERS.items():
        assert r.headers.get(name) == value, name


def test_security_headers_on_redirects_errors_and_logged_in_pages(client, user):
    assert client.get("/", headers={"accept": "text/html"}).headers["x-frame-options"] == "DENY"
    assert client.get("/api/mig").headers["content-security-policy"].startswith("default-src")
    login(client, user)
    r = client.get("/sessioner")
    assert r.status_code == 200
    assert "frame-ancestors 'none'" in r.headers["content-security-policy"]
    assert r.headers["strict-transport-security"] == "max-age=31536000"


def test_csp_allows_no_inline_scripts(client):
    csp = client.get("/login").headers["content-security-policy"]
    assert "'unsafe-inline'" not in csp and "'unsafe-eval'" not in csp


def test_unknown_host_is_400(client):
    assert client.get("/health", headers={"host": "evil.example.com"}).status_code == 400


def test_lan_host_is_added_to_allowed_hosts():
    s = Settings(allowed_hosts="localhost", lan_host="192.168.32.8")
    assert s.host_names() == ["localhost", "192.168.32.8"]


def test_manifest_makes_the_app_installable(client):
    r = client.get("/manifest.webmanifest")
    assert r.headers["content-type"].startswith("application/manifest+json")
    m = json.loads(r.text)
    assert m["display"] == "standalone" and m["start_url"] == "/"
    sizes = {i["sizes"] for i in m["icons"]}
    assert {"192x192", "512x512"} <= sizes
    for icon in m["icons"]:
        assert client.get(icon["src"]).headers["content-type"] == "image/png"


def test_service_worker_is_public_uncached_and_root_scoped(client):
    r = client.get("/sw.js")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/javascript")
    assert r.headers["cache-control"] == "no-cache"


def test_offline_page_is_public(client):
    r = client.get("/offline")
    assert r.status_code == 200 and "Ingen forbindelse" in r.text


def test_pages_link_manifest_and_register_service_worker(client):
    html = client.get("/login").text
    assert 'rel="manifest"' in html and "app.js" in html
    assert "serviceWorker.register" in client.get("/static/app.js").text


def test_templates_have_no_inline_scripts_or_event_handlers():
    """The CSP blocks inline JavaScript, so it would silently not work. Use app.js instead."""
    import re
    from pathlib import Path

    templates = Path(__file__).resolve().parents[1] / "src" / "markregister" / "web" / "templates"
    for t in templates.glob("*.html"):
        html = t.read_text(encoding="utf-8")
        assert not re.search(r"\son[a-z]+\s*=", html), f"inline event handler in {t.name}"
        assert not re.search(r"<script(?![^>]*\bsrc=)", html), f"inline <script> in {t.name}"


def test_scripts_and_styles_are_revalidated_every_time(client):
    for path in ("/static/app.css", "/static/app.js", "/sw.js"):
        r = client.get(path)
        assert r.status_code == 200 and r.headers["cache-control"] == "no-cache", path
