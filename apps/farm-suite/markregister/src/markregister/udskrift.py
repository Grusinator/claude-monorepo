"""The field plan for the tractor (O5): one printed page per field with a map of its areas,
what grows on them and the planned passes.

The map is an SVG drawn on the server from the areas' geometry (ST_AsSVG, metres in UTM 32N), so
it prints without tiles or scripts.
"""

from dataclasses import dataclass, field
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from markregister import display, plan
from markregister.indberetning import _natural, ha2
from markregister.models import (
    Afgroede,
    Afgroedevalg,
    Dyrkningsomraade,
    Mark,
    MarkVersion,
)


@dataclass
class MapArea:
    navn: str
    sti: str  # SVG path data
    x: float  # label position
    y: float
    farve: str
    areal_ha: Decimal
    afgroede: str | None
    sort: str | None
    efterafgroede: str | None
    dyrket: bool


@dataclass
class FieldSheet:
    mark_id: int
    marknr: str
    navn: str | None
    areal_ha: Decimal
    viewbox: str
    skrift: float  # label font size in map units
    streg: float  # outline width in map units
    omraader: list = field(default_factory=list)
    koersler: list = field(default_factory=list)  # plan.PlanRow, by date


def sheets(db: Session, saeson: int) -> list[FieldSheet]:
    versions = db.execute(
        select(
            MarkVersion.id,
            Mark.id,
            Mark.marknr,
            Mark.navn,
            MarkVersion.areal_ha,
            func.ST_XMin(MarkVersion.geometri),
            func.ST_YMin(MarkVersion.geometri),
            func.ST_XMax(MarkVersion.geometri),
            func.ST_YMax(MarkVersion.geometri),
        )
        .join(Mark, Mark.id == MarkVersion.mark_id)
        .where(MarkVersion.saeson == saeson, Mark.aktiv.is_(True))
    ).all()
    out: dict[int, FieldSheet] = {}
    for vid, mid, nr, navn, ha, x0, y0, x1, y1 in versions:
        w, h = max(x1 - x0, 1), max(y1 - y0, 1)
        pad = max(w, h) * 0.03
        size = max(w, h)
        out[vid] = FieldSheet(
            mid,
            nr,
            navn,
            ha2(ha),
            f"{x0 - pad:.1f} {-y1 - pad:.1f} {w + 2 * pad:.1f} {h + 2 * pad:.1f}",
            round(size / 28, 1),
            round(size / 400, 2),
        )
    point = func.ST_PointOnSurface(Dyrkningsomraade.geometri)
    rows = db.execute(
        select(
            Dyrkningsomraade.mark_version_id,
            Dyrkningsomraade.navn,
            func.ST_AsSVG(Dyrkningsomraade.geometri, 0, 1),
            func.ST_X(point),
            func.ST_Y(point),
            Dyrkningsomraade.areal_ha,
            Dyrkningsomraade.dyrket,
            Afgroede.navn,
            Afgroede.gruppe,
            Afgroedevalg.sort,
            Afgroedevalg.efterafgroede,
        )
        .join(MarkVersion, MarkVersion.id == Dyrkningsomraade.mark_version_id)
        .outerjoin(Afgroedevalg, Afgroedevalg.omraade_id == Dyrkningsomraade.id)
        .outerjoin(Afgroede, Afgroede.kode == Afgroedevalg.hovedafgroede_kode)
        .where(MarkVersion.saeson == saeson)
        .order_by(Dyrkningsomraade.sortering, Dyrkningsomraade.navn)
    ).all()
    for vid, navn, path, x, y, ha, dyrket, crop, group, sort, catch in rows:
        if vid in out:
            out[vid].omraader.append(
                MapArea(
                    navn,
                    path,
                    round(x, 1),
                    round(-y, 1),
                    display.group_colour(group) or "#eeeeee",
                    ha2(ha),
                    crop,
                    sort,
                    catch,
                    bool(dyrket),
                )
            )
    by_mark: dict[int, FieldSheet] = {s.mark_id: s for s in out.values()}
    for r in plan.planned(db, saeson):
        if r.mark_id in by_mark:
            by_mark[r.mark_id].koersler.append(r)
    return sorted(out.values(), key=lambda s: _natural(s.marknr))
