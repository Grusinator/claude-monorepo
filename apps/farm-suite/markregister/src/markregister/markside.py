"""The field page's tabs (O1): passes of the season, history across seasons and the boundary.

History per season: what grew on each area (crop, variety, hectares), the harvest per area (a done
harvest pass is shared out by the hectares it covered on each area), yields typed in for older
years, and whether the soil was turned (a done tillage pass with a plough).
"""

from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister import plan, udskrift
from markregister.models import (
    Afgroede,
    Afgroedevalg,
    Aktivitet,
    AktivitetHoest,
    AktivitetJordbearbejdning,
    AktivitetOmraade,
    Dyrkningsomraade,
    MarkVersion,
    Udbytte,
)

TURNING_TOOLS = ("Plov",)
TABS = {"oversigt": "Oversigt", "koersler": "Kørsler", "historik": "Historik", "graense": "Grænse"}


def _q(x, places="0.01") -> Decimal:
    return Decimal(str(x)).quantize(Decimal(places), ROUND_HALF_UP)


@dataclass
class AreaYear:
    navn: str
    areal_ha: Decimal
    afgroede: str | None
    sort: str | None
    hoestet_t: Decimal | None = None

    @property
    def t_ha(self) -> Decimal | None:
        if self.hoestet_t is None or not self.areal_ha:
            return None
        return _q(self.hoestet_t / self.areal_ha, "0.1")


@dataclass
class SeasonHistory:
    saeson: int
    areal_ha: Decimal
    omraader: list = field(default_factory=list)  # AreaYear
    indtastet: list = field(default_factory=list)  # (crop name, t/ha) typed in (V6)
    vendt: bool = False

    @property
    def sammensaetning(self) -> str:
        crops = []
        for a in self.omraader:
            name = a.afgroede or "ingen afgrøde"
            if a.sort:
                name += f" ({a.sort})"
            if name not in crops:
                crops.append(name)
        return ", ".join(crops) or "–"


@dataclass
class History:
    saesoner: list  # SeasonHistory, newest first

    @property
    def vendt_tekst(self) -> str:
        turned = [s.saeson for s in self.saesoner if s.vendt]
        n = len(self.saesoner)
        if not n:
            return "Ingen sæsoner."
        if not turned:
            return f"Ikke pløjet i de {n} registrerede sæsoner."
        return f"Pløjet i {len(turned)} af {n} sæsoner, senest {max(turned)}."


def _live(q):
    return q.where(
        Aktivitet.status == "udfoert",
        Aktivitet.erstattet.is_(None),
        Aktivitet.annulleret.is_(None),
        Aktivitet.slettet.is_(None),
    )


def history(db: Session, mark_id: int) -> History:
    versions = db.execute(
        select(MarkVersion.id, MarkVersion.saeson, MarkVersion.areal_ha)
        .where(MarkVersion.mark_id == mark_id)
        .order_by(MarkVersion.saeson.desc())
    ).all()
    seasons = {s: SeasonHistory(s, _q(ha or 0)) for _, s, ha in versions}
    by_version = {vid: s for vid, s, _ in versions}
    areas: dict[int, AreaYear] = {}
    for oid, vid, navn, ha, crop, sort in db.execute(
        select(
            Dyrkningsomraade.id,
            Dyrkningsomraade.mark_version_id,
            Dyrkningsomraade.navn,
            Dyrkningsomraade.areal_ha,
            Afgroede.navn,
            Afgroedevalg.sort,
        )
        .outerjoin(Afgroedevalg, Afgroedevalg.omraade_id == Dyrkningsomraade.id)
        .outerjoin(Afgroede, Afgroede.kode == Afgroedevalg.hovedafgroede_kode)
        .where(Dyrkningsomraade.mark_version_id.in_(by_version))
        .order_by(Dyrkningsomraade.sortering, Dyrkningsomraade.navn)
    ):
        areas[oid] = AreaYear(navn, _q(ha or 0), crop, sort)
        seasons[by_version[vid]].omraader.append(areas[oid])

    # harvest per area: each pass shared out by the hectares it covered
    parts = db.execute(
        _live(
            select(
                Aktivitet.id,
                AktivitetHoest.maengde_t,
                AktivitetOmraade.omraade_id,
                AktivitetOmraade.areal_ha,
            )
            .join(AktivitetHoest, AktivitetHoest.aktivitet_id == Aktivitet.id)
            .join(AktivitetOmraade, AktivitetOmraade.aktivitet_id == Aktivitet.id)
            .where(Aktivitet.mark_id == mark_id, AktivitetHoest.maengde_t.is_not(None))
        )
    ).all()
    totals: dict[int, Decimal] = {}
    for pid, _, _, ha in parts:
        totals[pid] = totals.get(pid, Decimal(0)) + Decimal(str(ha or 0))
    for pid, t, oid, ha in parts:
        area = areas.get(oid)
        if area is None or not totals[pid]:
            continue
        share = Decimal(str(t)) * Decimal(str(ha or 0)) / totals[pid]
        area.hoestet_t = _q((area.hoestet_t or 0) + share, "0.1")

    for (s,) in db.execute(
        _live(
            select(Aktivitet.saeson)
            .join(
                AktivitetJordbearbejdning,
                AktivitetJordbearbejdning.aktivitet_id == Aktivitet.id,
            )
            .where(
                Aktivitet.mark_id == mark_id,
                AktivitetJordbearbejdning.redskab.in_(TURNING_TOOLS),
            )
        )
    ):
        if s in seasons:
            seasons[s].vendt = True

    names = dict(db.execute(select(Afgroede.kode, Afgroede.navn)).all())
    for u in db.scalars(select(Udbytte).where(Udbytte.mark_id == mark_id)):
        if u.aar not in seasons:
            seasons[u.aar] = SeasonHistory(u.aar, Decimal(0))
        seasons[u.aar].indtastet.append((names.get(u.afgroede_kode, "?"), _q(u.t_ha, "0.1")))
    return History(sorted(seasons.values(), key=lambda s: -s.saeson))


def passes(db: Session, mark_id: int, saeson: int) -> tuple[list, list]:
    """(planned, done) passes on the field in the season."""
    planned = [r for r in plan.planned(db, saeson) if r.mark_id == mark_id]
    done = [r for r in plan.done(db, saeson) if r.mark_id == mark_id]
    return planned, done


def boundary(db: Session, mark_id: int, saeson: int):
    """The field's map sheet (areas drawn as SVG), or None."""
    return next((s for s in udskrift.sheets(db, saeson) if s.mark_id == mark_id), None)
