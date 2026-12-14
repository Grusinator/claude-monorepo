"""Several farms (M10): which farms a user belongs to, and which one a request works in.

The separation itself is in the database (migration 0017, row-level security): once a request has
chosen its farm (db.use_farm), every query sees only that farm's data. This module only decides
which farm that is.

Until farms are created with invitations (F3), a user without a membership is joined to the farm
when the installation has at most one farm (as before: one farm per installation). With several
farms, a user without a membership gets no access.
"""

from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from markregister.models import ROLES, Bedrift, BrugerBedrift, BrugerSession


class NoFarm(PermissionError):
    pass


@dataclass
class Membership:
    bedrift_id: int
    navn: str
    rolle: str


def memberships(db: Session, bruger_id: int) -> list[Membership]:
    rows = db.execute(
        select(Bedrift.id, Bedrift.navn, BrugerBedrift.rolle)
        .join(BrugerBedrift, BrugerBedrift.bedrift_id == Bedrift.id)
        .where(BrugerBedrift.bruger_id == bruger_id)
        .order_by(Bedrift.navn, Bedrift.id)
    ).all()
    return [Membership(i, n, r) for i, n, r in rows]


def join(db: Session, bruger_id: int, bedrift_id: int, rolle: str = "ejer") -> BrugerBedrift:
    if rolle not in ROLES:
        raise ValueError(f"Ukendt rolle: {rolle}")
    row = db.get(BrugerBedrift, (bruger_id, bedrift_id))
    if row is None:
        row = BrugerBedrift(bruger_id=bruger_id, bedrift_id=bedrift_id, rolle=rolle)
        db.add(row)
    else:
        row.rolle = rolle
    db.flush()
    return row


def choose(db: Session, bruger_id: int, sess: BrugerSession) -> tuple[Membership | None, list]:
    """The farm this request works in, and all the user's farms. (None, []) on a fresh
    installation with no farm yet: the first farm is made by the pages that need one."""
    ms = memberships(db, bruger_id)
    if not ms:
        farms = db.scalars(select(Bedrift.id).order_by(Bedrift.id).limit(2)).all()
        if not farms:
            return None, []
        if len(farms) > 1:
            raise NoFarm("Du er ikke tilknyttet en bedrift. Bed bedriftens ejer om en invitation.")
        join(db, bruger_id, farms[0])
        db.commit()
        ms = memberships(db, bruger_id)
    chosen = next((m for m in ms if m.bedrift_id == sess.bedrift_id), ms[0])
    if sess.bedrift_id != chosen.bedrift_id:
        sess.bedrift_id = chosen.bedrift_id
        db.commit()
    return chosen, ms


def switch(db: Session, bruger_id: int, sess: BrugerSession, bedrift_id: int) -> Membership:
    m = next((m for m in memberships(db, bruger_id) if m.bedrift_id == bedrift_id), None)
    if m is None:
        raise NoFarm("Du er ikke tilknyttet den bedrift.")
    sess.bedrift_id = bedrift_id
    db.flush()
    return m


def count(db: Session) -> int:
    return db.scalar(select(func.count()).select_from(Bedrift)) or 0
