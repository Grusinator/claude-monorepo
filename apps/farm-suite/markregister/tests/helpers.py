import re
from datetime import datetime

import pyotp
from sqlalchemy import text

CSRF_RE = re.compile(r'name="csrf_token" value="([^"]+)"')


def csrf_from(resp) -> str:
    return CSRF_RE.search(resp.text).group(1)


def code_for(secret: str, at: datetime | None = None) -> str:
    return pyotp.TOTP(secret).at(at or datetime.now())


def allow_code_reuse(engine, user) -> None:
    """Forget the last used TOTP step, so a test can log in twice within 30 seconds."""
    with engine.begin() as conn:
        conn.execute(text("UPDATE bruger SET totp_sidste_trin = 0 WHERE id = :i"), {"i": user.id})


def submit_password(client, email: str, password: str):
    page = client.get("/login")
    return client.post(
        "/login", data={"email": email, "kodeord": password, "csrf_token": csrf_from(page)}
    )


def submit_code(client, code: str):
    page = client.get("/login/2fa")
    return client.post("/login/2fa", data={"kode": code, "csrf_token": csrf_from(page)})


def login(client, user, code: str | None = None):
    r = submit_password(client, user.email, user.password)
    assert r.status_code == 303, r.text
    return submit_code(client, code or code_for(user.secret))


def logged_in(client) -> bool:
    return client.get("/api/mig").status_code == 200


def area_of(db, version) -> int:
    """The first dyrkningsområde of a markgrænse (field version): the plan's unit since
    PO 2026-12-13 (a new field has one area)."""
    from sqlalchemy import select

    from markregister.models import Dyrkningsomraade

    return db.scalar(
        select(Dyrkningsomraade.id)
        .where(Dyrkningsomraade.mark_version_id == version.id)
        .order_by(Dyrkningsomraade.id)
    )
