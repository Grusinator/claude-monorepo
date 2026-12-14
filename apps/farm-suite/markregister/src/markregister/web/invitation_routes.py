"""Invitations (F3): the public page behind the link, and the owner's page "Brugere"."""

import io
from typing import Annotated

import qrcode
import qrcode.image.svg
from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from markregister import auth, invitationer, security
from markregister.db import get_session
from markregister.models import Bedrift

router = APIRouter()
DbDep = Annotated[Session, Depends(get_session)]
Text = Annotated[str, Form()]


def link(request: Request, token: str) -> str:
    return str(request.base_url).rstrip("/") + f"/invitation/{token}"


def _qr_svg(uri: str) -> str:
    img = qrcode.make(uri, image_factory=qrcode.image.svg.SvgPathImage, box_size=8, border=2)
    buf = io.BytesIO()
    img.save(buf)
    return buf.getvalue().decode()


def _invitation_page(request, db, token, error=None, status=200, done=None):
    """The link's page. A CSRF cookie protects the form, as on the login page."""
    inv = None
    try:
        inv = invitationer.find(db, token)
    except invitationer.InvitationError as e:
        if done is None:
            error, status = str(e), 410
    logged_in = auth.load_session(db, request.cookies.get(auth.SESSION_COOKIE), True, auth.now())
    csrf = request.cookies.get(auth.CSRF_COOKIE) or security.new_token()
    resp = auth.page(
        request,
        "invitation.html",
        {
            "inv": inv,
            "farm": db.get(Bedrift, inv.bedrift_id) if inv else None,
            "token": token,
            "csrf": csrf,
            "error": error,
            "logged_in": logged_in[1] if logged_in else None,
            "session_csrf": logged_in[0].csrf_token if logged_in else None,
            "done": done,
            "qr": _qr_svg(done.two_factor.provisioning_uri) if done and done.two_factor else None,
        },
        status,
    )
    auth.set_cookie(resp, auth.CSRF_COOKIE, csrf, max_age=3600)
    return resp


@router.get("/invitation/{token}", response_class=HTMLResponse)
def show(request: Request, db: DbDep, token: str):
    return _invitation_page(request, db, token)


@router.post("/invitation/{token}", response_class=HTMLResponse)
def accept(
    request: Request,
    db: DbDep,
    token: str,
    csrf_token: Text = "",
    navn: Text = "",
    kodeord: Text = "",
    kodeord2: Text = "",
):
    if not auth.same(csrf_token, request.cookies.get(auth.CSRF_COOKIE)):
        raise HTTPException(status_code=403, detail="Ugyldigt CSRF-token")
    try:
        if kodeord != kodeord2:
            raise invitationer.InvitationError("De to kodeord er ikke ens.")
        done = invitationer.accept_new(db, token, navn, kodeord)
    except invitationer.InvitationError as e:
        db.rollback()
        return _invitation_page(request, db, token, error=str(e), status=422)
    auth.audit(
        db, request, "invitation_brugt", done.bruger.id, {"bruger": done.bruger.email, "ny": True}
    )
    db.commit()
    return _invitation_page(request, db, token, done=done)


@router.post("/invitation/{token}/tilknyt")
def join_existing(request: Request, db: DbDep, token: str, csrf_token: Text = ""):
    """A logged-in user takes the invitation: the farm is added to the user."""
    found = auth.load_session(db, request.cookies.get(auth.SESSION_COOKIE), True, auth.now())
    if found is None:
        return RedirectResponse("/login", status_code=303)
    sess, user = found
    if not auth.same(csrf_token, sess.csrf_token):
        raise HTTPException(status_code=403, detail="Ugyldigt CSRF-token")
    try:
        invitationer.accept_existing(db, token, user)
    except invitationer.InvitationError as e:
        db.rollback()
        return _invitation_page(request, db, token, error=str(e), status=422)
    auth.audit(db, request, "invitation_brugt", user.id, {"bruger": user.email, "ny": False})
    db.commit()
    return RedirectResponse("/bedrift", status_code=303)


# --- the owner's page ---


def _owner(request: Request):
    farm = request.state.farm
    if farm is None or farm.rolle != "ejer":
        raise HTTPException(
            status_code=403, detail="Kun bedriftens ejer kan se og invitere brugere."
        )
    return farm


def _users_page(request, db, error=None, status=200, new_link=None):
    farm = _owner(request)
    return auth.page(
        request,
        "brugere.html",
        {
            "members": invitationer.members(db, farm.bedrift_id),
            "invitations": invitationer.open_invitations(db, farm.bedrift_id),
            "farm_name": farm.navn,
            "error": error,
            "new_link": new_link,
        },
        status,
    )


@router.get("/bedrift/brugere", response_class=HTMLResponse)
def users_page(request: Request, db: DbDep):
    return _users_page(request, db)


@router.post("/bedrift/brugere", response_class=HTMLResponse)
def invite(request: Request, db: DbDep, email: Text = "", rolle: Text = "medarbejder"):
    farm = _owner(request)
    try:
        inv, token = invitationer.invite(db, farm.bedrift_id, email, rolle, request.state.user.id)
    except invitationer.InvitationError as e:
        db.rollback()
        return _users_page(request, db, error=str(e), status=422)
    auth.audit(
        db,
        request,
        "invitation_oprettet",
        request.state.user.id,
        {"email": inv.email, "rolle": inv.rolle},
    )
    db.commit()
    return _users_page(request, db, new_link=link(request, token))
