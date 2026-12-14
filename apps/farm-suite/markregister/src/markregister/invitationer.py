"""New farms and invitations (F3).

An administrator makes a farm on the command line and invites its owner; an owner invites others
from the page "Brugere". The invitation is a link that works once, for 7 days, for one e-mail
address. A new user chooses name and password and gets 2FA set up; an existing user (same e-mail)
is joined when logged in. Only a hash of the link's token is stored.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister import bedrifter, security, users
from markregister.models import ROLES, Bedrift, Bruger, BrugerBedrift, Invitation

VALID = timedelta(days=7)


class InvitationError(ValueError):
    pass


def _now() -> datetime:
    return datetime.now().astimezone()


def create_farm(db: Session, navn: str, cvr: str | None = None) -> Bedrift:
    navn = " ".join((navn or "").split())
    if not navn:
        raise InvitationError("Skriv bedriftens navn.")
    farm = Bedrift(navn=navn[:200], cvr=(cvr or None))
    db.add(farm)
    db.flush()
    return farm


def invite(
    db: Session, bedrift_id: int, email: str, rolle: str, by: int | None
) -> tuple[Invitation, str]:
    """(invitation, token): the token goes in the link and is not stored."""
    email = users.normalise_email(email)
    if "@" not in email:
        raise InvitationError("Skriv en gyldig e-mail.")
    if rolle not in ROLES:
        raise InvitationError("Vælg ejer, medarbejder eller konsulent.")
    if db.get(Bedrift, bedrift_id) is None:
        raise InvitationError("Bedriften findes ikke.")
    token = security.new_token()
    inv = Invitation(
        token_hash=security.token_hash(token),
        bedrift_id=bedrift_id,
        email=email,
        rolle=rolle,
        udloeber=_now() + VALID,
        oprettet_af=by,
    )
    db.add(inv)
    db.flush()
    return inv, token


def find(db: Session, token: str) -> Invitation:
    inv = db.scalar(
        select(Invitation).where(Invitation.token_hash == security.token_hash(token or ""))
    )
    if inv is None:
        raise InvitationError("Invitationen findes ikke. Bed om et nyt link.")
    if inv.brugt is not None:
        raise InvitationError("Invitationen er allerede brugt. Log ind som normalt.")
    if inv.udloeber < _now():
        raise InvitationError("Invitationen er udløbet. Bed om et nyt link.")
    return inv


@dataclass
class Accepted:
    bruger: Bruger
    two_factor: users.NewTwoFactor | None  # None: an existing user, 2FA already set up


def accept_new(db: Session, token: str, navn: str, password: str) -> Accepted:
    """A new user from the invitation: the e-mail is the invitation's, 2FA is set up now."""
    inv = find(db, token)
    if db.scalar(select(Bruger).where(Bruger.email == inv.email)):
        raise InvitationError(
            "Der findes allerede en bruger med den e-mail. Log ind, og åbn linket igen."
        )
    navn = " ".join((navn or "").split())
    if not navn:
        raise InvitationError("Skriv dit navn.")
    try:
        tf = users.create_user(db, navn, inv.email, password)
    except users.UserError as e:
        raise InvitationError(str(e)) from e
    user = users.get_user(db, inv.email)
    bedrifter.join(db, user.id, inv.bedrift_id, inv.rolle)
    inv.brugt = _now()
    db.flush()
    return Accepted(user, tf)


def accept_existing(db: Session, token: str, user: Bruger) -> Accepted:
    inv = find(db, token)
    if users.normalise_email(user.email) != inv.email:
        raise InvitationError("Invitationen er til en anden e-mail end den, du er logget ind med.")
    bedrifter.join(db, user.id, inv.bedrift_id, inv.rolle)
    inv.brugt = _now()
    db.flush()
    return Accepted(user, None)


def members(db: Session, bedrift_id: int) -> list[tuple[Bruger, str]]:
    return list(
        db.execute(
            select(Bruger, BrugerBedrift.rolle)
            .join(BrugerBedrift, BrugerBedrift.bruger_id == Bruger.id)
            .where(BrugerBedrift.bedrift_id == bedrift_id)
            .order_by(Bruger.navn)
        ).tuples()
    )


def open_invitations(db: Session, bedrift_id: int) -> list[Invitation]:
    return list(
        db.scalars(
            select(Invitation)
            .where(
                Invitation.bedrift_id == bedrift_id,
                Invitation.brugt.is_(None),
                Invitation.udloeber > _now(),
            )
            .order_by(Invitation.oprettet.desc())
        )
    )
