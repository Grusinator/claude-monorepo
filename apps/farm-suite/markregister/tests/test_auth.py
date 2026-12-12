"""T0.4: login with personal users, password + mandatory 2FA."""

import logging
import statistics
import time
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from markregister import auth, cli, security, users
from markregister.main import app
from markregister.models import AuditLog, BrugerSession
from tests.helpers import (
    allow_code_reuse,
    code_for,
    csrf_from,
    logged_in,
    login,
    submit_code,
    submit_password,
)


class Clock:
    """Replaces auth.now so tests can move time forward."""

    def __init__(self, monkeypatch):
        self.t = datetime.now(UTC)
        monkeypatch.setattr(auth, "now", lambda: self.t)

    def advance(self, **kw):
        self.t += timedelta(**kw)


@pytest.fixture
def clock(monkeypatch):
    return Clock(monkeypatch)


# --- access control ---


@pytest.mark.parametrize("path", ["/", "/sessioner"])
def test_pages_redirect_to_login_without_session(client, path):
    r = client.get(path, headers={"accept": "text/html"})
    assert r.status_code == 303
    assert r.headers["location"] == "/login"


def test_api_returns_401_without_session(client):
    assert client.get("/api/mig").status_code == 401
    assert client.post("/logout").status_code == 401


def test_public_paths_need_no_login(client):
    assert client.get("/health").status_code == 200
    assert client.get("/login").status_code == 200
    assert client.get("/static/app.css").status_code == 200


def test_api_docs_are_not_public(client):
    for path in ("/docs", "/openapi.json", "/redoc"):
        assert client.get(path).status_code == 404


# --- two factors ---


def test_correct_password_without_code_gives_no_session(client, user):
    r = submit_password(client, user.email, user.password)
    assert r.status_code == 303 and r.headers["location"] == "/login/2fa"
    assert auth.SESSION_COOKIE not in client.cookies
    assert not logged_in(client)


def test_password_and_totp_logs_in(client, user):
    r = login(client, user)
    assert r.status_code == 303 and r.headers["location"] == "/idag"
    assert client.get("/api/mig").json()["email"] == user.email


def test_wrong_totp_is_refused(client, user):
    submit_password(client, user.email, user.password)
    good = code_for(user.secret)
    wrong = f"{(int(good) + 1) % 1_000_000:06d}"
    assert submit_code(client, wrong).status_code == 401
    assert not logged_in(client)


def test_totp_code_cannot_be_reused(client, user):
    code = code_for(user.secret)
    assert login(client, user, code).status_code == 303
    other = TestClient(app, base_url="https://testserver", follow_redirects=False)
    submit_password(other, user.email, user.password)
    assert submit_code(other, code).status_code == 401
    assert not logged_in(other)


def test_recovery_code_works_exactly_once(client, user):
    code = user.codes[0]
    assert login(client, user, code).status_code == 303
    other = TestClient(app, base_url="https://testserver", follow_redirects=False)
    submit_password(other, user.email, user.password)
    assert submit_code(other, code).status_code == 401
    assert submit_code(other, user.codes[1].upper()).status_code == 303  # case-insensitive


# --- lockout ---


def _wrong_password(client, user, n):
    for _ in range(n):
        assert submit_password(client, user.email, "forkert kodeord!!").status_code == 401


def test_lockout_escalates_1_5_30_minutes(client, user, clock):
    _wrong_password(client, user, 5)
    # Locked: even the right password gives 429.
    assert submit_password(client, user.email, user.password).status_code == 429
    clock.advance(seconds=61)
    assert submit_password(client, user.email, user.password).status_code == 303

    _wrong_password(client, user, 5)
    clock.advance(minutes=4)
    assert submit_password(client, user.email, user.password).status_code == 429
    clock.advance(minutes=1, seconds=1)
    assert submit_password(client, user.email, user.password).status_code == 303

    _wrong_password(client, user, 5)
    clock.advance(minutes=29)
    assert submit_password(client, user.email, user.password).status_code == 429
    clock.advance(minutes=1, seconds=1)
    assert submit_password(client, user.email, user.password).status_code == 303


def test_correct_code_during_lockout_gives_429(client, user):
    submit_password(client, user.email, user.password)
    good = code_for(user.secret)
    wrong = f"{(int(good) + 1) % 1_000_000:06d}"
    for _ in range(5):
        assert submit_code(client, wrong).status_code == 401
    assert submit_code(client, good).status_code == 429
    assert not logged_in(client)


def test_unknown_users_are_locked_too(client):
    """Lockout is keyed on the e-mail typed, so it does not reveal whether it exists."""
    for _ in range(5):
        assert submit_password(client, "findes.ikke@example.com", "x" * 14).status_code == 401
    assert submit_password(client, "findes.ikke@example.com", "x" * 14).status_code == 429


# --- no user enumeration ---


def test_same_message_and_similar_time_for_unknown_user_and_wrong_password(client, user):
    def timed(email, password):
        start = time.perf_counter()
        r = submit_password(client, email, password)
        return r, time.perf_counter() - start

    unknown = [timed(f"ukendt{i}@example.com", "Et forkert kodeord") for i in range(4)]
    wrong = [timed(user.email, "Et forkert kodeord") for _ in range(4)]
    messages = {r.status_code for r, _ in unknown + wrong}
    assert messages == {401}
    assert all(auth.GENERIC_ERROR in r.text for r, _ in unknown + wrong)
    diff = abs(statistics.median(t for _, t in unknown) - statistics.median(t for _, t in wrong))
    assert diff < 0.050, f"timing differs by {diff * 1000:.0f} ms"


# --- CSRF ---


def test_login_without_csrf_token_is_403(client, user):
    client.get("/login")
    r = client.post("/login", data={"email": user.email, "kodeord": user.password})
    assert r.status_code == 403


def test_logged_in_post_without_csrf_token_is_403(client, user):
    login(client, user)
    assert client.post("/logout").status_code == 403
    assert client.post("/logout", data={"csrf_token": "forkert"}).status_code == 403
    assert logged_in(client)
    token = csrf_from(client.get("/sessioner"))
    assert client.post("/logout", headers={"x-csrf-token": token}).status_code == 303
    assert not logged_in(client)


# --- cookies and sessions ---


def test_session_cookie_attributes(client, user):
    r = login(client, user)
    cookie = next(
        c for c in r.headers.get_list("set-cookie") if c.startswith(auth.SESSION_COOKIE + "=")
    )
    lowered = cookie.lower()
    assert "secure" in lowered and "httponly" in lowered and "samesite=lax" in lowered
    assert "path=/" in lowered and "domain=" not in lowered


def test_session_id_changes_at_login(client, user):
    submit_password(client, user.email, user.password)
    pending = client.cookies.get(auth.LOGIN_COOKIE)
    submit_code(client, code_for(user.secret))
    session = client.cookies.get(auth.SESSION_COOKIE)
    assert pending and session and pending != session
    # The pending token is gone and is no use as a session.
    attacker = TestClient(app, base_url="https://testserver", follow_redirects=False)
    attacker.cookies.set(auth.SESSION_COOKIE, pending)
    assert not logged_in(attacker)
    attacker.cookies.set(auth.LOGIN_COOKIE, pending)
    assert attacker.get("/login/2fa").headers["location"] == "/login"


def test_only_a_hash_of_the_session_token_is_stored(client, user, app_db):
    login(client, user)
    token = client.cookies.get(auth.SESSION_COOKIE)
    with Session(app_db) as db:
        hashes = db.scalars(select(BrugerSession.token_hash)).all()
    assert token not in hashes
    assert security.token_hash(token) in hashes


def test_revoking_a_session_logs_that_device_out(client, user, app_db):
    login(client, user)
    phone = TestClient(app, base_url="https://testserver", follow_redirects=False)
    allow_code_reuse(app_db, user)
    login(phone, user)
    phone_hash = security.token_hash(phone.cookies.get(auth.SESSION_COOKIE))
    with Session(app_db) as db:
        phone_id = db.scalar(select(BrugerSession.id).where(BrugerSession.token_hash == phone_hash))
    page = client.get("/sessioner")
    assert page.text.count("/log-ud") == 2
    r = client.post(f"/sessioner/{phone_id}/log-ud", data={"csrf_token": csrf_from(page)})
    assert r.status_code == 303
    assert not logged_in(phone)
    assert logged_in(client)


def test_cannot_revoke_another_users_session(client, user, make_user, app_db):
    other = make_user(navn="Bo", email="bo@example.com")
    bo = TestClient(app, base_url="https://testserver", follow_redirects=False)
    login(bo, other)
    login(client, user)
    with Session(app_db) as db:
        bo_session = db.scalar(select(BrugerSession.id).where(BrugerSession.bruger_id == other.id))
    page = client.get("/sessioner")
    client.post(f"/sessioner/{bo_session}/log-ud", data={"csrf_token": csrf_from(page)})
    assert logged_in(bo)


def test_deactivated_user_is_refused_immediately(client, user, app_db):
    login(client, user)
    with Session(app_db) as db:
        users.set_active(db, user.email, False)
        db.commit()
    assert not logged_in(client)
    assert submit_password(client, user.email, user.password).status_code == 401


def test_session_expires_after_30_idle_days(client, user, clock):
    login(client, user, code_for(user.secret, clock.t))
    clock.advance(days=29)
    assert logged_in(client)
    clock.advance(days=30, minutes=1)
    assert not logged_in(client)


def test_session_expires_after_90_days_even_when_used(client, user, clock):
    login(client, user, code_for(user.secret, clock.t))
    for _ in range(4):
        clock.advance(days=20)
        assert logged_in(client)
    clock.advance(days=11)
    assert not logged_in(client)


# --- passwords ---


@pytest.mark.parametrize(
    "password", ["password123456", "PASSWORD123456", "kort", "elleve tegn", "aaaaaaaaaaaaaa"]
)
def test_weak_passwords_are_refused(password):
    assert security.password_problem(password) is not None


def test_good_password_is_accepted():
    assert security.password_problem("Rug og havre 2027!") is None


def test_password_hash_is_argon2id(user, app_db):
    with Session(app_db) as db:
        stored = db.scalar(text("SELECT kodeord_hash FROM bruger"))
    assert stored.startswith("$argon2id$")
    assert user.password not in stored


def test_totp_secret_is_encrypted_at_rest(user, app_db):
    with Session(app_db) as db:
        stored = db.scalar(text("SELECT totp_secret_krypteret FROM bruger"))
    assert user.secret not in stored
    assert security.decrypt(stored) == user.secret


# --- audit and logs ---


def test_login_events_are_audited_with_the_user(client, user, app_db):
    submit_password(client, user.email, "forkert kodeord!!")
    login(client, user)
    with Session(app_db) as db:
        rows = db.execute(select(AuditLog.handling, AuditLog.bruger_id).order_by(AuditLog.id)).all()
    assert [h for h, _ in rows] == ["login_fejl", "login_kodeord_ok", "login"]
    assert {b for _, b in rows} == {user.id}


def test_no_secrets_in_logs(client, user, caplog, capsys):
    caplog.set_level(logging.DEBUG)
    code = code_for(user.secret)
    login(client, user, code)
    token = client.cookies.get(auth.SESSION_COOKIE)
    output = caplog.text + "".join(capsys.readouterr())
    for secret in (user.password, user.secret, code, token, *user.codes):
        assert secret not in output


# --- command line ---


def test_cli_refuses_password_as_argument(capsys):
    with pytest.raises(SystemExit):
        cli.main(["opret-bruger", "--navn", "A", "--email", "a@example.com", "--kodeord", "x"])


def test_cli_creates_user_with_prompted_password(app_db, monkeypatch, capsys):
    answers = iter(["kort", "Rug og havre 2027!", "Rug og havre 2027!"])
    monkeypatch.setattr(cli.getpass, "getpass", lambda prompt="": next(answers))
    monkeypatch.setattr(cli, "get_engine", lambda: app_db)
    assert cli.main(["opret-bruger", "--navn", "Carl", "--email", "Carl@Example.com"]) == 0
    out = capsys.readouterr().out
    assert "mindst 12 tegn" in out  # the short password was refused first
    assert "Gendannelseskoder" in out
    with Session(app_db) as db:
        assert users.get_user(db, "carl@example.com").navn == "Carl"


def test_wrong_secret_key_refuses_login_without_a_server_error(
    client, user, app_db, monkeypatch, caplog
):
    """If MARKREGISTER_SECRET_KEY changes, 2FA fails cleanly and the log says what to do."""
    from cryptography.fernet import Fernet

    from markregister.config import get_settings

    monkeypatch.setattr(get_settings(), "secret_key", Fernet.generate_key().decode())
    submit_password(client, user.email, user.password)
    r = submit_code(client, code_for(user.secret))
    assert r.status_code == 401
    assert "MARKREGISTER_SECRET_KEY" in caplog.text and "ny-2fa" in caplog.text
    assert user.secret not in caplog.text


def test_the_front_page_is_i_dag(client, user):
    """U2, D6: a logged-in user starts on I dag (which sends a farm without fields to Marker)."""
    login(client, user)
    r = client.get("/", headers={"accept": "text/html"})
    assert r.status_code == 303 and r.headers["location"] == "/idag"
    assert client.get("/login").headers["location"] == "/idag"
    assert client.get("/idag").headers["location"] == "/bedrift"
