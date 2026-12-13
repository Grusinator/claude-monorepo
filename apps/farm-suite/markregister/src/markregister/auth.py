"""Login with password + TOTP, database sessions, CSRF and lockout.

Flow: POST /login checks the password and creates a short *pending* session (cookie
`__Host-login`) that only gives access to /login/2fa. A correct TOTP or recovery code
replaces it with a new full session (cookie `__Host-session`), so the session id changes
at login. Everything except PUBLIC_PATHS and /static requires a full session.
"""

import hmac
import ipaddress
import json
import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated

from cryptography.fernet import InvalidToken
from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from markregister import bedrifter, display, security
from markregister.config import get_settings
from markregister.db import get_session, use_farm
from markregister.models import AuditLog, Bruger, BrugerSession, Gendannelseskode, LoginFejl
from markregister.users import normalise_email

logger = logging.getLogger(__name__)

SESSION_COOKIE = "__Host-session"
LOGIN_COOKIE = "__Host-login"
CSRF_COOKIE = "__Host-csrf"

PUBLIC_PATHS = {
    "/health",
    "/login",
    "/login/2fa",
    "/manifest.webmanifest",
    "/sw.js",
    "/offline",
}
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
HOME = "/idag"  # where a logged-in user starts: what is due (it sends a farm without fields on)

USER_FAILURE_LIMIT = 5
IP_FAILURE_LIMIT = 20  # several people may share the farm's IP
FAILURE_WINDOW = timedelta(minutes=15)
LOCK_STEPS = (timedelta(minutes=1), timedelta(minutes=5), timedelta(minutes=30))
LEVEL_RESET_AFTER = timedelta(hours=24)
TOUCH_EVERY = timedelta(minutes=1)

GENERIC_ERROR = "Forkert e-mail, kodeord eller kode."
LOCKED_ERROR = "For mange forkerte forsøg. Vent lidt, og prøv igen."

templates = Jinja2Templates(directory=Path(__file__).parent / "web" / "templates")
router = APIRouter()
DbDep = Annotated[Session, Depends(get_session)]


def now() -> datetime:
    """Current time. Tests replace this to move the clock."""
    return datetime.now(UTC)


# --- helpers ---


def client_ip(request: Request) -> str | None:
    """The peer address, or None if it is not an IP (as in the test client)."""
    host = request.client.host if request.client else None
    try:
        return str(ipaddress.ip_address(host)) if host else None
    except ValueError:
        return None


def user_agent(request: Request) -> str | None:
    ua = request.headers.get("user-agent")
    return ua[:500] if ua else None


def audit(
    db: Session,
    request: Request,
    handling: str,
    bruger_id: int | None = None,
    efter: dict | None = None,
    foer: dict | None = None,
) -> None:
    db.add(
        AuditLog(
            handling=handling,
            bruger_id=bruger_id,
            foer=foer,
            efter=efter,
            ip=client_ip(request),
            user_agent=user_agent(request),
        )
    )


def set_cookie(response: Response, name: str, value: str, max_age: int) -> None:
    response.set_cookie(
        name, value, max_age=max_age, path="/", secure=True, httponly=True, samesite="lax"
    )


def clear_cookie(response: Response, name: str) -> None:
    response.delete_cookie(name, path="/", secure=True, httponly=True, samesite="lax")


def wants_html(request: Request) -> bool:
    return not request.url.path.startswith("/api") and "text/html" in request.headers.get(
        "accept", ""
    )


def same(a: str | None, b: str | None) -> bool:
    return bool(a and b) and hmac.compare_digest(a, b)


# --- lockout ---


def user_key(email: str) -> str:
    return f"bruger:{normalise_email(email)}"


def ip_key(request: Request) -> str:
    return f"ip:{client_ip(request)}"


def is_locked(db: Session, key: str, t: datetime) -> bool:
    row = db.get(LoginFejl, key)
    return bool(row and row.laast_til and row.laast_til > t)


def register_failure(db: Session, key: str, limit: int, t: datetime) -> None:
    row = db.get(LoginFejl, key, with_for_update=True)
    if row is None:
        row = LoginFejl(noegle=key, antal=0, foerste=t, sidste=t, niveau=0)
        db.add(row)
    if row.niveau and t - row.sidste > LEVEL_RESET_AFTER:
        row.niveau = 0
    if t - row.foerste > FAILURE_WINDOW:
        row.antal, row.foerste = 0, t
    row.antal += 1
    row.sidste = t
    if row.antal >= limit:
        row.laast_til = t + LOCK_STEPS[min(row.niveau, len(LOCK_STEPS) - 1)]
        row.niveau += 1
        row.antal, row.foerste = 0, t


def clear_failures(db: Session, key: str) -> None:
    db.execute(delete(LoginFejl).where(LoginFejl.noegle == key))


def locked(db: Session, request: Request, email: str, t: datetime) -> bool:
    return is_locked(db, user_key(email), t) or is_locked(db, ip_key(request), t)


def fail(
    db: Session, request: Request, email: str, t: datetime, user: Bruger | None, step: str
) -> None:
    register_failure(db, user_key(email), USER_FAILURE_LIMIT, t)
    register_failure(db, ip_key(request), IP_FAILURE_LIMIT, t)
    audit(db, request, "login_fejl", user.id if user else None, {"trin": step})
    db.commit()


# --- sessions ---


def create_session(db: Session, request: Request, user: Bruger, mfa_ok: bool, t: datetime) -> str:
    s = get_settings()
    token = security.new_token()
    lifetime = (
        timedelta(days=s.session_max_days) if mfa_ok else timedelta(minutes=s.login_pending_minutes)
    )
    db.add(
        BrugerSession(
            token_hash=security.token_hash(token),
            bruger_id=user.id,
            mfa_ok=mfa_ok,
            csrf_token=security.new_token(),
            oprettet=t,
            sidst_brugt=t,
            udloeber=t + lifetime,
            ip=client_ip(request) if mfa_ok else None,
            user_agent=user_agent(request),
        )
    )
    return token


def load_session(
    db: Session, token: str | None, mfa_ok: bool, t: datetime
) -> tuple[BrugerSession, Bruger] | None:
    if not token:
        return None
    sess = db.scalar(
        select(BrugerSession).where(
            BrugerSession.token_hash == security.token_hash(token), BrugerSession.mfa_ok == mfa_ok
        )
    )
    if sess is None:
        return None
    idle = timedelta(days=get_settings().session_idle_days)
    if t >= sess.udloeber or (mfa_ok and t - sess.sidst_brugt > idle):
        db.delete(sess)
        db.commit()
        return None
    user = db.get(Bruger, sess.bruger_id)
    if user is None or not user.aktiv:
        return None
    if mfa_ok and t - sess.sidst_brugt > TOUCH_EVERY:
        sess.sidst_brugt = t
        db.commit()
    return sess, user


# --- the guard on every route ---


async def require_user(request: Request, db: DbDep) -> Bruger | None:
    path = request.url.path
    if path in PUBLIC_PATHS or path.startswith("/invitation/"):  # the link of an invitation (F3)
        return None
    found = load_session(db, request.cookies.get(SESSION_COOKIE), True, now())
    if found is None:
        if wants_html(request):
            raise HTTPException(status_code=303, headers={"Location": "/login"})
        raise HTTPException(status_code=401, detail="Ikke logget ind")
    sess, user = found
    if request.method not in SAFE_METHODS:
        sent = request.headers.get("x-csrf-token")
        ctype = request.headers.get("content-type", "")
        if not sent and ("form" in ctype):
            sent = (await request.form()).get("csrf_token")
        if not same(sent, sess.csrf_token):
            raise HTTPException(status_code=403, detail="Ugyldigt CSRF-token")
    # the farm this request works in: from here on the database shows only that farm's data
    try:
        farm, farms = bedrifter.choose(db, user.id, sess)
    except bedrifter.NoFarm as e:
        raise HTTPException(status_code=403, detail=str(e)) from e
    if farm is not None:
        use_farm(db, farm.bedrift_id, user.id)
        # a consultant reads; only logging out and switching farm are allowed to post
        if (
            farm.rolle == "konsulent"
            and request.method not in SAFE_METHODS
            and path not in ("/logout", "/bedrift/skift")
        ):
            raise HTTPException(status_code=403, detail="Du har kun læseadgang til bedriften.")
    request.state.user = user
    request.state.session = sess
    request.state.csrf = sess.csrf_token
    request.state.farm = farm
    request.state.farms = farms
    # the menu's year picker (U5): years with fields and this season; the choice is in a cookie
    from markregister import marker
    from markregister.web import aar_valg

    with_fields = marker.years_with_fields(db)
    request.state.years = sorted({*with_fields, marker.default_year()}, reverse=True)
    request.state.markaar = aar_valg.from_cookie(request)
    # the year a photo taken now belongs to (D9), the same as the Notes page opens with
    request.state.foto_aar = aar_valg.pick(
        request, with_fields, with_fields[0] if with_fields else marker.default_year()
    )
    return user


# --- pages ---


def page(request: Request, name: str, ctx: dict, status: int = 200) -> HTMLResponse:
    from markregister import __version__, menu

    if getattr(request.state, "user", None):
        year = ctx.get("aar") or ctx.get("saeson") or request.state.markaar
        farm = request.state.farm
        owner = bool(farm and farm.rolle == "ejer")
        ctx = {"menu": menu.build(request.url.path, year, request.state.years, owner), **ctx}
        if ctx["menu"]["kortpanel"]:
            ctx["kortpanel"] = {
                "aar": year,
                "layers": json.dumps(get_settings().map_layers()),
                "colours": json.dumps({g: c for g, (_, c) in display.CROP_GROUPS.items()}),
            }
    helpers = {
        "afgroedegrupper": json.dumps({g: list(v) for g, v in display.CROP_GROUPS.items()}),
        "local_time": display.local_time,
        "device_name": display.device_name,
        "ha": display.hectares,
        "tal": display.number,
        "periode": display.period,
    }
    return templates.TemplateResponse(
        request, name, {"version": __version__, **helpers, **ctx}, status_code=status
    )


def login_page(
    request: Request, error: str | None = None, status: int = 200, email: str = ""
) -> HTMLResponse:
    token = request.cookies.get(CSRF_COOKIE) or security.new_token()
    resp = page(request, "login.html", {"csrf": token, "error": error, "email": email}, status)
    set_cookie(resp, CSRF_COOKIE, token, max_age=3600)
    return resp


@router.get("/login", response_class=HTMLResponse)
def login_form(request: Request, db: DbDep):
    if load_session(db, request.cookies.get(SESSION_COOKIE), True, now()):
        return RedirectResponse(HOME, status_code=303)
    return login_page(request)


@router.post("/login")
def login_password(
    request: Request,
    db: DbDep,
    email: Annotated[str, Form()] = "",
    kodeord: Annotated[str, Form()] = "",
    csrf_token: Annotated[str, Form()] = "",
):
    if not same(csrf_token, request.cookies.get(CSRF_COOKIE)):
        raise HTTPException(status_code=403, detail="Ugyldigt CSRF-token")
    t = now()
    if locked(db, request, email, t):
        return login_page(request, LOCKED_ERROR, 429, email)
    user = db.scalar(select(Bruger).where(Bruger.email == normalise_email(email)))
    ok = security.verify_password(user.kodeord_hash if user else None, kodeord)
    if not (ok and user and user.aktiv):
        fail(db, request, email, t, user, "kodeord")
        return login_page(request, GENERIC_ERROR, 401, email)
    token = create_session(db, request, user, mfa_ok=False, t=t)
    audit(db, request, "login_kodeord_ok", user.id)
    db.commit()
    resp = RedirectResponse("/login/2fa", status_code=303)
    set_cookie(resp, LOGIN_COOKIE, token, max_age=get_settings().login_pending_minutes * 60)
    return resp


def two_factor_page(
    request: Request, sess: BrugerSession, error: str | None = None, status: int = 200
) -> HTMLResponse:
    return page(request, "login_2fa.html", {"csrf": sess.csrf_token, "error": error}, status)


@router.get("/login/2fa", response_class=HTMLResponse)
def two_factor_form(request: Request, db: DbDep):
    found = load_session(db, request.cookies.get(LOGIN_COOKIE), False, now())
    if found is None:
        return RedirectResponse("/login", status_code=303)
    return two_factor_page(request, found[0])


def _check_second_factor(db: Session, user: Bruger, kode: str, t: datetime) -> str | None:
    """Return which factor was used ('totp' or 'gendannelseskode'), or None."""
    if security.looks_like_recovery_code(kode):
        digest = security.recovery_code_hmac(kode)
        row = db.scalar(
            select(Gendannelseskode)
            .where(
                Gendannelseskode.bruger_id == user.id,
                Gendannelseskode.kode_hmac == digest,
                Gendannelseskode.brugt.is_(None),
            )
            .with_for_update()
        )
        if row is None:
            return None
        row.brugt = t
        return "gendannelseskode"
    try:
        secret = security.decrypt(user.totp_secret_krypteret)
    except InvalidToken:
        # The secret was encrypted with another MARKREGISTER_SECRET_KEY. Refuse like a wrong code,
        # and tell the operator (without any secret) how to fix it.
        logger.error(
            "Cannot decrypt the 2FA secret of user id %s: MARKREGISTER_SECRET_KEY differs from "
            "the key it was created with. Restore the old key or run `markregister ny-2fa`.",
            user.id,
        )
        return None
    step = security.verify_totp(secret, kode, user.totp_sidste_trin, t.timestamp())
    if step is None:
        return None
    user.totp_sidste_trin = step
    return "totp"


@router.post("/login/2fa")
def two_factor(
    request: Request,
    db: DbDep,
    kode: Annotated[str, Form()] = "",
    csrf_token: Annotated[str, Form()] = "",
):
    t = now()
    found = load_session(db, request.cookies.get(LOGIN_COOKIE), False, t)
    if found is None:
        return RedirectResponse("/login", status_code=303)
    pending, user = found
    if not same(csrf_token, pending.csrf_token):
        raise HTTPException(status_code=403, detail="Ugyldigt CSRF-token")
    if locked(db, request, user.email, t):
        return two_factor_page(request, pending, LOCKED_ERROR, 429)
    factor = _check_second_factor(db, user, kode, t)
    if factor is None:
        db.rollback()
        fail(db, request, user.email, t, user, "2fa")
        return two_factor_page(request, pending, GENERIC_ERROR, 401)
    db.delete(pending)
    clear_failures(db, user_key(user.email))
    token = create_session(db, request, user, mfa_ok=True, t=t)
    audit(db, request, "login", user.id, {"faktor": factor})
    db.commit()
    resp = RedirectResponse(HOME, status_code=303)
    set_cookie(resp, SESSION_COOKIE, token, max_age=get_settings().session_max_days * 86400)
    clear_cookie(resp, LOGIN_COOKIE)
    return resp


@router.post("/logout")
def logout(request: Request, db: DbDep):
    sess: BrugerSession = request.state.session
    audit(db, request, "logout", sess.bruger_id)
    db.execute(delete(BrugerSession).where(BrugerSession.id == sess.id))
    db.commit()
    resp = RedirectResponse("/login", status_code=303)
    clear_cookie(resp, SESSION_COOKIE)
    return resp


@router.get("/sessioner", response_class=HTMLResponse)
def sessions_page(request: Request, db: DbDep):
    user: Bruger = request.state.user
    rows = db.scalars(
        select(BrugerSession)
        .where(BrugerSession.bruger_id == user.id, BrugerSession.mfa_ok.is_(True))
        .order_by(BrugerSession.sidst_brugt.desc())
    ).all()
    return page(request, "sessioner.html", {"sessions": rows, "current": request.state.session})


@router.post("/sessioner/{session_id}/log-ud")
def revoke_session(session_id: int, request: Request, db: DbDep):
    user: Bruger = request.state.user
    result = db.execute(
        delete(BrugerSession).where(
            BrugerSession.id == session_id, BrugerSession.bruger_id == user.id
        )
    )
    if result.rowcount:
        audit(db, request, "session_logget_ud", user.id, {"session_id": session_id})
    db.commit()
    return RedirectResponse("/sessioner", status_code=303)


@router.get("/api/mig")
def me(request: Request) -> dict:
    user: Bruger = request.state.user
    return {"id": user.id, "navn": user.navn, "email": user.email}
