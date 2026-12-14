"""What goes into the fællesskema (O4): per markgrænse its dyrkningsområder, each with its reported
field number (indberetningsnr, else its name), field block, hectares, crop code and catch crop.

A list to copy from when filling in the single application, also as CSV. A cultivated area
without a crop code is a warning: the fællesskema needs one for every cultivated area.
"""

import csv
import io
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from markregister.models import (
    Afgroede,
    Afgroedevalg,
    Dyrkningsomraade,
    Mark,
    Markblok,
    MarkVersion,
)


def ha2(x) -> Decimal:
    return Decimal(str(x or 0)).quantize(Decimal("0.01"), ROUND_HALF_UP)


@dataclass
class Area:
    navn: str
    marknr: str  # the number in the fællesskema
    markblok: str | None
    areal_ha: Decimal
    dyrket: bool
    kode: int | None
    afgroede: str | None
    efterafgroede: str | None

    @property
    def mangler_kode(self) -> bool:
        return self.dyrket and self.kode is None


@dataclass
class FieldRow:
    marknr: str
    navn: str | None
    markblok: str | None
    areal_ha: Decimal
    efterafgroede: bool  # the field's own plan flag (markplan)
    omraader: list = field(default_factory=list)


def rows(db: Session, saeson: int) -> list[FieldRow]:
    versions = db.execute(
        select(MarkVersion, Mark)
        .join(Mark, Mark.id == MarkVersion.mark_id)
        .where(MarkVersion.saeson == saeson, Mark.aktiv.is_(True))
    ).all()
    areas = db.execute(
        select(Dyrkningsomraade, Afgroedevalg, Afgroede)
        .join(MarkVersion, MarkVersion.id == Dyrkningsomraade.mark_version_id)
        .outerjoin(Afgroedevalg, Afgroedevalg.omraade_id == Dyrkningsomraade.id)
        .outerjoin(Afgroede, Afgroede.kode == Afgroedevalg.hovedafgroede_kode)
        .where(MarkVersion.saeson == saeson)
        .order_by(Dyrkningsomraade.sortering, Dyrkningsomraade.navn)
    ).all()
    by_version: dict[int, list[Area]] = {}
    for o, valg, a in areas:
        by_version.setdefault(o.mark_version_id, []).append(
            Area(
                o.navn,
                o.indberetningsnr or o.navn,
                _block(db, saeson, o),
                ha2(o.areal_ha),
                bool(o.dyrket),
                a.kode if a else None,
                a.navn if a else None,
                valg.efterafgroede if valg else None,
            )
        )
    out = []
    for v, m in versions:
        mine = by_version.get(v.id, [])
        for a in mine:
            a.markblok = a.markblok or v.markblok
        out.append(
            FieldRow(
                m.marknr,
                m.navn,
                v.markblok,
                sum((a.areal_ha for a in mine), ha2(0)),
                v.efterafgroede,
                mine,
            )
        )
    return sorted(out, key=lambda r: _natural(r.marknr))


def _block(db: Session, saeson: int, area: Dyrkningsomraade) -> str | None:
    """Landbrugsstyrelsen's field block that holds most of the area (when fetched)."""
    return db.scalar(
        select(Markblok.markbloknr)
        .where(Markblok.aar == saeson, func.ST_Intersects(Markblok.geometri, area.geometri))
        .order_by(func.ST_Area(func.ST_Intersection(Markblok.geometri, area.geometri)).desc())
        .limit(1)
    )


def _natural(s: str):
    head = "".join(c for c in s if c.isdigit())
    return (int(head) if head else 10**9, s)


def warnings(fields: list[FieldRow]) -> list[str]:
    return [
        f"Mark {f.marknr}, {a.navn}: dyrket, men ingen afgrødekode"
        for f in fields
        for a in f.omraader
        if a.mangler_kode
    ]


def as_csv(fields: list[FieldRow]) -> str:
    """Semicolon and decimal comma, so Danish Excel opens it as columns."""
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";", lineterminator="\r\n")
    w.writerow(
        [
            "Marknr",
            "Markblok",
            "Område",
            "Markgrænse",
            "Areal ha",
            "Dyrket",
            "Afgrødekode",
            "Afgrøde",
            "Efterafgrøde",
        ]
    )
    for f in fields:
        for a in f.omraader:
            catch = a.efterafgroede or ("ja" if f.efterafgroede else "")
            w.writerow(
                [
                    a.marknr,
                    a.markblok or "",
                    a.navn,
                    f"{f.marknr} {f.navn or ''}".strip(),
                    f"{a.areal_ha}".replace(".", ","),
                    "ja" if a.dyrket else "nej",
                    a.kode if a.kode is not None else "",
                    a.afgroede or "",
                    catch,
                ]
            )
    return "\ufeff" + buf.getvalue()  # BOM: Excel reads æøå as UTF-8
