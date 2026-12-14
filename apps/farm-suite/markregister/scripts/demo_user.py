"""A temporary demo user in the app's database, for screenshots and end-to-end tests."""

import secrets
from contextlib import contextmanager
from types import SimpleNamespace

from sqlalchemy import delete, text
from sqlalchemy.orm import Session

from markregister import users
from markregister.db import get_engine
from markregister.models import Bruger

EMAIL = "demo@markregister.lan"


def _remove(db: Session) -> None:
    db.execute(delete(Bruger).where(Bruger.email == EMAIL))
    db.execute(text("DELETE FROM login_fejl WHERE noegle = :k"), {"k": f"bruger:{EMAIL}"})


@contextmanager
def demo_user(navn: str = "Demo Bruger"):
    """Create the demo user (random password) and always delete it again afterwards."""
    password = "Demo " + secrets.token_urlsafe(12)
    engine = get_engine()
    with Session(engine) as db:
        _remove(db)
        tf = users.create_user(db, navn, EMAIL, password)
        db.commit()
    try:
        yield SimpleNamespace(
            email=EMAIL, password=password, secret=tf.totp_secret, codes=tf.recovery_codes
        )
    finally:
        with Session(engine) as db:
            _remove(db)
            db.commit()
