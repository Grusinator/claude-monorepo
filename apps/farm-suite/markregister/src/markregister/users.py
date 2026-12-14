"""Creating and managing users (used by the CLI and by tests)."""

from dataclasses import dataclass

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from markregister import security
from markregister.models import Bruger, BrugerSession, Gendannelseskode


class UserError(ValueError):
    pass


@dataclass
class NewTwoFactor:
    totp_secret: str
    provisioning_uri: str
    recovery_codes: list[str]


def normalise_email(email: str) -> str:
    return email.strip().lower()


def _issue_two_factor(db: Session, user: Bruger) -> NewTwoFactor:
    secret = security.new_totp_secret()
    codes = security.new_recovery_codes()
    user.totp_secret_krypteret = security.encrypt(secret)
    user.totp_sidste_trin = 0
    db.execute(delete(Gendannelseskode).where(Gendannelseskode.bruger_id == user.id))
    db.add_all(
        Gendannelseskode(bruger_id=user.id, kode_hmac=security.recovery_code_hmac(c)) for c in codes
    )
    return NewTwoFactor(secret, security.provisioning_uri(secret, user.email), codes)


def create_user(db: Session, navn: str, email: str, password: str) -> NewTwoFactor:
    email = normalise_email(email)
    if "@" not in email:
        raise UserError("Ugyldig e-mail.")
    if problem := security.password_problem(password):
        raise UserError(problem)
    if db.scalar(select(Bruger).where(Bruger.email == email)):
        raise UserError("Der findes allerede en bruger med den e-mail.")
    user = Bruger(
        navn=navn.strip(),
        email=email,
        kodeord_hash=security.hash_password(password),
        totp_secret_krypteret="",
        totp_sidste_trin=0,
        aktiv=True,
    )
    db.add(user)
    db.flush()
    return _issue_two_factor(db, user)


def get_user(db: Session, email: str) -> Bruger:
    user = db.scalar(select(Bruger).where(Bruger.email == normalise_email(email)))
    if user is None:
        raise UserError("Ingen bruger med den e-mail.")
    return user


def set_active(db: Session, email: str, active: bool) -> Bruger:
    user = get_user(db, email)
    user.aktiv = active
    if not active:
        db.execute(delete(BrugerSession).where(BrugerSession.bruger_id == user.id))
    return user


def reset_two_factor(db: Session, email: str) -> NewTwoFactor:
    """New TOTP secret and recovery codes; every session of the user is logged out."""
    user = get_user(db, email)
    db.execute(delete(BrugerSession).where(BrugerSession.bruger_id == user.id))
    return _issue_two_factor(db, user)


def set_password(db: Session, email: str, password: str) -> None:
    if problem := security.password_problem(password):
        raise UserError(problem)
    user = get_user(db, email)
    user.kodeord_hash = security.hash_password(password)
    db.execute(delete(BrugerSession).where(BrugerSession.bruger_id == user.id))
