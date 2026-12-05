"""The year wheel (V22): deadlines and the plan's passes month by month for a plan year.

A plan year runs from August before the harvest year to July. The deadlines are a table with a
source each; a date that the authorities have not published for the year yet is shown as the
previous year's date and marked unconfirmed. From 2027 the emission-based field regulation (UMR)
replaces the catch-crop rules, so the table must be checked when its rules are out.
"""

from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from markregister.aktiviteter import TYPE_LABELS
from markregister.models import Aktivitet

LBST_GKEA = "https://lbst.dk/planter/goedning/indberet-goedningskvote-og-efterafgroeder-gkea"
SGAV_FS = "https://lbst.dk/Media/639129550167775986/F%C3%A6llesskema%202026%20ans%C3%B8gningsperiode_slut.pdf"


@dataclass
class Deadline:
    dato: date
    titel: str
    tekst: str
    kilde: str
    bekraeftet: bool = True


# (month, day, title, text, source, plan years (harvest year) the date is confirmed for)
DEADLINES = [
    (1, 31, "Nedskriv efterafgrøder (GKEA)",
     "Sidste dag for at nedskrive arealet med pligtige efterafgrøder (ikke efter kontrol).",
     LBST_GKEA, {2027}),
    (3, 31, "Rettelser i kvælstofplanlægningen (GKEA)",
     "Frist for rettelser i gødningskvote og kvælstofplanlægning.", LBST_GKEA, {2027}),
    (4, 22, "Fællesskema og markkort",
     "Grundbetaling m.m. med markkort i Tast selv (2026: 22. april; med fradrag "
     "til 18. maj).", SGAV_FS, {2026}),
    (9, 10, "Indberet efterafgrøder og gødningsplanlægning (GKEA)",
     "Efterafgrøder for den nye planperiode og udskudt etablering (fleksible frister).",
     LBST_GKEA, {2026}),
]  # fmt: skip


def deadlines(saeson: int) -> list[Deadline]:
    """The plan year's deadlines (August saeson-1 to July saeson)."""
    out = []
    for month, day, title, text, source, confirmed in DEADLINES:
        year = saeson - 1 if month >= 8 else saeson
        out.append(Deadline(date(year, month, day), title, text, source, saeson in confirmed))
    return sorted(out, key=lambda d: d.dato)


@dataclass
class Month:
    aar: int
    maaned: int
    frister: list = field(default_factory=list)
    koersler: dict = field(default_factory=dict)  # kind label -> (planned, done)


MONTHS = ["januar", "februar", "marts", "april", "maj", "juni", "juli", "august", "september",
          "oktober", "november", "december"]  # fmt: skip


def wheel(db: Session, saeson: int) -> list[Month]:
    months = [Month(saeson - 1 if m >= 8 else saeson, m) for m in (*range(8, 13), *range(1, 8))]
    by = {(m.aar, m.maaned): m for m in months}
    for d in deadlines(saeson):
        if (d.dato.year, d.dato.month) in by:
            by[(d.dato.year, d.dato.month)].frister.append(d)
    rows = db.execute(
        select(
            (y := func.extract("year", Aktivitet.dato)),
            (m := func.extract("month", Aktivitet.dato)),
            Aktivitet.type,
            Aktivitet.status,
            func.count(),
        )
        .where(
            Aktivitet.saeson == saeson,
            Aktivitet.slettet.is_(None),
            Aktivitet.erstattet.is_(None),
            Aktivitet.annulleret.is_(None),
        )
        .group_by(y, m, Aktivitet.type, Aktivitet.status)
    ).all()
    for y, m, kind, status, n in rows:
        month = by.get((int(y), int(m)))
        if month is None:
            continue
        label = TYPE_LABELS.get(kind, kind)
        planned, done = month.koersler.get(label, (0, 0))
        if status == "udfoert":
            done += n
        else:
            planned += n
        month.koersler[label] = (planned, done)
    return months
