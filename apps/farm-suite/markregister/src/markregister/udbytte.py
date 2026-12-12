"""Yields (V6): per field and year, from the harvest registered here and from older years typed in,
compared with Danmarks Statistik's average for the crop, area and year.

t per ha is as harvested; when the water content is known it is also given at 15 % water (the usual
basis for grain), so years and fields compare fairly.
"""

from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from markregister.adapters import dst
from markregister.models import (
    Afgroede,
    Afgroedevalg,
    Aktivitet,
    AktivitetHoest,
    AktivitetOmraade,
    Bedrift,
    Mark,
    StatistikUdbytte,
    Udbytte,
)

# Danmarks Statistik's crops -> our crop codes (SGAV). HST77 (2006-2024) and HST88 (2025-) name some
# crops differently ("Havre, blandsæd og andet korn" / "Havre", "Ærter" / "Markærter").
DST_CROPS = {
    "Vinterhvede": (11, 13),
    "Vårhvede": (2, 6, 71),
    "Rug": (14, 15, 55),
    "Triticale": (16, 56),
    "Vinterbyg": (10,),
    "Vårbyg": (1, 70),
    "Havre, blandsæd og andet korn": (3, 8, 9, 57, 72),
    "Havre": (3, 57, 72),
    "Vinterraps": (22,),
    "Vårraps": (21,),
    "Ærter": (30,),
    "Markærter": (30,),
    "Hestebønner": (31,),
}
CROPS_OF_CODE: dict[int, list[str]] = {}
for _name, _codes in DST_CROPS.items():
    for _k in _codes:
        CROPS_OF_CODE.setdefault(_k, []).append(_name)
WHOLE_COUNTRY = "Hele landet"


class YieldError(ValueError):
    pass


def at_15(t_ha: Decimal, vand: Decimal | None) -> Decimal | None:
    """t per ha at 15 % water, from t per ha as harvested at a known water %."""
    if vand is None:
        return None
    return (t_ha * (100 - vand) / 85).quantize(Decimal("0.01"))


@dataclass
class Row:
    mark_id: int
    marknr: str
    aar: int
    afgroede_kode: int
    afgroede: str
    t_ha: Decimal
    t_ha_15: Decimal | None
    kilde: str  # "høst" (registered here) or "indtastet"
    statistik_t_ha: Decimal | None
    indeks: int | None  # 100 = the statistics' average


def _harvests(db: Session) -> list[tuple]:
    """(mark_id, season, crop code, t, ha, water %) per done harvest pass (newest versions)."""
    q = (
        select(
            Aktivitet.mark_id,
            Aktivitet.saeson,
            Afgroedevalg.hovedafgroede_kode,
            AktivitetHoest.maengde_t,
            func.sum(AktivitetOmraade.areal_ha),
            AktivitetHoest.vand_pct,
        )
        .join(AktivitetHoest, AktivitetHoest.aktivitet_id == Aktivitet.id)
        .join(AktivitetOmraade, AktivitetOmraade.aktivitet_id == Aktivitet.id)
        .join(Afgroedevalg, Afgroedevalg.omraade_id == AktivitetOmraade.omraade_id)
        .where(
            Aktivitet.type == "hoest",
            Aktivitet.status == "udfoert",
            Aktivitet.erstattet.is_(None),
            Aktivitet.annulleret.is_(None),
            Aktivitet.slettet.is_(None),
            AktivitetHoest.maengde_t.is_not(None),
        )
        .group_by(
            Aktivitet.id,
            Aktivitet.mark_id,
            Aktivitet.saeson,
            Afgroedevalg.hovedafgroede_kode,
            AktivitetHoest.maengde_t,
            AktivitetHoest.vand_pct,
        )
    )
    return list(db.execute(q).all())


def statistics(db: Session, area: str) -> dict[tuple[str, int], Decimal]:
    rows = db.execute(
        select(StatistikUdbytte.afgroede, StatistikUdbytte.aar, StatistikUdbytte.hkg_ha).where(
            StatistikUdbytte.omraade == area
        )
    ).all()
    return {(c, y): Decimal(str(v)) / 10 for c, y, v in rows}  # hkg -> t


def history(db: Session, farm: Bedrift) -> list[Row]:
    area = farm.statistik_omraade or WHOLE_COUNTRY
    stats = statistics(db, area)
    names = dict(db.execute(select(Afgroede.kode, Afgroede.navn)).all())
    marks = dict(db.execute(select(Mark.id, Mark.marknr)).all())
    rows: dict[tuple, Row] = {}

    def add(mark_id, aar, kode, t_ha, vand, kilde):
        t_ha = Decimal(str(t_ha)).quantize(Decimal("0.01"))
        vand = Decimal(str(vand)) if vand is not None else None
        stat = next(
            (stats[(n, aar)] for n in CROPS_OF_CODE.get(kode, []) if (n, aar) in stats), None
        )
        t15 = at_15(t_ha, vand)
        compare = t15 if t15 is not None else t_ha
        rows[(mark_id, aar, kode)] = Row(
            mark_id,
            marks.get(mark_id, "?"),
            aar,
            kode,
            names.get(kode, str(kode)),
            t_ha,
            t15,
            kilde,
            stat,
            int(round(compare / stat * 100)) if stat else None,
        )

    for u in db.scalars(select(Udbytte)):
        add(u.mark_id, u.aar, u.afgroede_kode, u.t_ha, u.vand_pct, "indtastet")
    for mark_id, season, kode, t, ha, vand in _harvests(db):
        if ha:
            add(mark_id, season, kode, Decimal(str(t)) / Decimal(str(ha)), vand, "høst")  # wins
    return sorted(rows.values(), key=lambda r: (r.marknr, -r.aar))


def add(
    db: Session,
    mark_id: int,
    aar: int,
    kode: int,
    t_ha: Decimal,
    vand: Decimal | None,
    metode: str,
    note: str | None,
    bruger_id: int | None,
) -> Udbytte:
    if db.get(Mark, mark_id) is None:
        raise YieldError("Vælg en mark.")
    if db.get(Afgroede, kode) is None:
        raise YieldError("Vælg en afgrøde.")
    if not 1990 <= aar <= 2100:
        raise YieldError("Året skal være et årstal.")
    if not 0 < t_ha < 200:
        raise YieldError("Udbyttet skal være mellem 0 og 200 t/ha.")
    if vand is not None and not 0 <= vand < 100:
        raise YieldError("Vand % skal være mellem 0 og 100.")
    stmt = insert(Udbytte).values(
        mark_id=mark_id,
        aar=aar,
        afgroede_kode=kode,
        t_ha=t_ha,
        vand_pct=vand,
        metode=metode,
        note=note,
        registreret_af=bruger_id,
    )
    db.execute(
        stmt.on_conflict_do_update(
            constraint="udbytte_en_pr_aar",
            set_={"t_ha": t_ha, "vand_pct": vand, "metode": metode, "note": note},
        )
    )
    db.flush()
    return db.scalar(
        select(Udbytte).where(
            Udbytte.mark_id == mark_id, Udbytte.aar == aar, Udbytte.afgroede_kode == kode
        )
    )


def fetch_statistics(db: Session, area: str, http=None) -> int:
    try:
        data = dst.yields(area, http=http)
    except dst.DstError as e:
        raise YieldError(str(e)) from e
    rows = [
        {"kilde": t, "omraade": area, "afgroede": c, "aar": y, "hkg_ha": Decimal(str(v))}
        for t, c, y, v in data
    ]
    if rows:
        stmt = insert(StatistikUdbytte).values(rows)
        db.execute(
            stmt.on_conflict_do_update(
                index_elements=["kilde", "omraade", "afgroede", "aar"],
                set_={"hkg_ha": stmt.excluded.hkg_ha, "hentet": func.now()},
            )
        )
    db.flush()
    return len(rows)
