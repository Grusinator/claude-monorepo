"""Facts about each field from SGAV's open maps (V1, V2, V3 lavbund, V10).

For a season's fields: the soil map (JB number per area, 2024), peaty lowland (2024), the N limits
of the 2027 regulation (kg N per ha in 1 ha cells, with the coastal catchment), the N retention
between root zone and coast (UMR 2027, % per area), and the crops
reported on the land in the ten years before. Each layer is fetched once for all the fields' box
and laid on each field. A JB set by hand (after a soil analysis) is kept when fetched again.
"""

from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal

from shapely.ops import unary_union
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from markregister import omraader
from markregister.adapters import sgav
from markregister.models import Mark, MarkFakta, MarkVersion

YEARS_BACK = 10
SOIL_SOURCE = "SGAV Jordbundskort 2024"
JB_NAMES = {
    1: "Grovsandet jord",
    2: "Finsandet jord",
    3: "Grovsandet jord, lerblandet",
    4: "Finsandet jord, lerblandet",
    5: "Sandblandet lerjord",
    6: "Lerjord",
    7: "Svær lerjord",
    8: "Meget svær lerjord",
    9: "Siltjord",
    10: "Humusjord",
    11: "Speciel jordtype",
    12: "Kalkjord",
}


class FactsError(RuntimeError):
    pass


def _shares(shape, features, key) -> dict:
    """Area per value of key over the field, in m²."""
    out: dict = defaultdict(float)
    for props, geom in features:
        a = shape.intersection(geom).area if shape.intersects(geom) else 0.0
        if a > 0:
            out[props.get(key)] += a
    return out


def _weighted(shape, features, key) -> float | None:
    """The area-weighted mean of a number over the field."""
    total, covered = 0.0, 0.0
    for props, geom in features:
        a = shape.intersection(geom).area if shape.intersects(geom) else 0.0
        if a > 0 and props.get(key) is not None:
            total += float(props[key]) * a
            covered += a
    return round(total / covered, 1) if covered else None


def facts_for(shape, soil, peat, limits, history_by_year, retention=()) -> dict:
    area = shape.area
    soil_area = _shares(shape, soil, "JB_kode")
    names = {p.get("JB_kode"): p.get("Jordtype") for p, _ in soil}
    jordbund = [
        {
            "jb": int(jb),
            "jordtype": names.get(jb) or JB_NAMES.get(int(jb)),
            "pct": round(a / area * 100, 1),
        }
        for jb, a in sorted(soil_area.items(), key=lambda kv: -kv[1])
        if jb is not None
    ]
    peat_geoms = [g for _, g in peat if shape.intersects(g)]
    lavbund = unary_union(peat_geoms).intersection(shape).area / area * 100 if peat_geoms else 0.0
    quota, covered, catch = 0.0, 0.0, defaultdict(float)
    for props, geom in limits:
        a = shape.intersection(geom).area if shape.intersects(geom) else 0.0
        if a > 0 and props.get("Udledgr") is not None:
            quota += float(props["Udledgr"]) * a / 10_000
            covered += a
            catch[props.get("KystvandNa")] += a
    history = []
    for year in sorted(history_by_year, reverse=True):
        crops: dict = defaultdict(float)
        names_year = {}
        for f in history_by_year[year]:
            if f.afgkode is not None and shape.intersects(f.geometry):
                crops[f.afgkode] += shape.intersection(f.geometry).area
                names_year[f.afgkode] = f.afgroede
        if crops:
            code, a = max(crops.items(), key=lambda kv: kv[1])
            history.append(
                {
                    "aar": year,
                    "kode": int(code),
                    "afgroede": names_year.get(code),
                    "pct": round(a / area * 100),
                }
            )
    return {
        "jordbund": jordbund or None,
        "dominerende_jb": jordbund[0]["jb"] if jordbund else None,
        "lavbund_pct": round(lavbund, 1),
        "udledgr_kg_ha": round(quota / (covered / 10_000), 1) if covered else None,
        "kvote_kg": round(quota, 1) if covered else None,
        "kystvand": max(catch, key=catch.get) if catch else None,
        "retention_pct": _weighted(shape, retention, "RetTot"),
        "historik": history,
    }


def fetch(db: Session, saeson: int, http=None) -> int:
    """Fetch the maps for the season's fields and store the facts. Returns the number of fields."""
    versions = list(db.scalars(select(MarkVersion).where(MarkVersion.saeson == saeson)))
    if not versions:
        return 0
    shapes = {v.id: omraader.to_shape(v.geometri) for v in versions}
    box = unary_union(list(shapes.values())).bounds
    try:
        soil = sgav.layer_in_bbox(sgav.SOIL_LAYER, box, http)
        peat = sgav.layer_in_bbox(sgav.PEAT_LAYER, box, http)
        limits = sgav.layer_in_bbox(sgav.LIMIT_LAYER, box, http)
    except sgav.SgavError as e:
        raise FactsError(str(e)) from e
    try:
        retention = sgav.layer_in_bbox(sgav.RETENTION_LAYER, box, http)
    except sgav.SgavError:
        retention = []  # the model then assumes a retention (antagelser.RETENTION_PCT)
    history = {}
    for year in range(saeson - 1, max(sgav.FIRST_YEAR, saeson - YEARS_BACK) - 1, -1):
        try:
            history[year] = sgav.fields_in_bbox(box, year, http)
        except (sgav.SgavError, ValueError):
            continue  # a missing year is no reason to stop
    for v in versions:
        facts = facts_for(shapes[v.id], soil, peat, limits, history, retention)
        # read from the database, not the session's copy: a hand-set JB stays
        old = db.execute(
            select(MarkFakta.jb_kilde, MarkFakta.dominerende_jb).where(
                MarkFakta.mark_version_id == v.id
            )
        ).first()
        if old is not None and old.jb_kilde == "manuel":
            facts["dominerende_jb"], facts["jb_kilde"] = old.dominerende_jb, "manuel"
        else:
            facts["jb_kilde"] = SOIL_SOURCE if facts["dominerende_jb"] else None
        values = {
            k: (Decimal(str(val)) if isinstance(val, float) else val) for k, val in facts.items()
        }
        stmt = insert(MarkFakta).values(mark_version_id=v.id, **values)
        db.execute(stmt.on_conflict_do_update(index_elements=["mark_version_id"], set_=values))
    db.flush()
    db.expire_all()  # the rows were written past the session
    return len(versions)


def set_jb(db: Session, version_id: int, jb: int) -> MarkFakta:
    if jb not in JB_NAMES:
        raise FactsError("Vælg et JB-nummer mellem 1 og 12.")
    if db.get(MarkVersion, version_id) is None:
        raise FactsError("Marken findes ikke.")
    stmt = insert(MarkFakta).values(
        mark_version_id=version_id, dominerende_jb=jb, jb_kilde="manuel"
    )
    db.execute(
        stmt.on_conflict_do_update(
            index_elements=["mark_version_id"], set_={"dominerende_jb": jb, "jb_kilde": "manuel"}
        )
    )
    db.flush()
    f = db.get(MarkFakta, version_id)
    db.refresh(f)
    return f


@dataclass
class FieldFacts:
    version_id: int
    marknr: str
    navn: str | None
    areal_ha: float
    f: MarkFakta | None
    mark_id: int | None = None

    @property
    def forfrugt(self) -> dict | None:
        """Last year's crop on the land (the crop before this season's)."""
        return self.f.historik[0] if self.f and self.f.historik else None


def per_field(db: Session, saeson: int) -> list[FieldFacts]:
    rows = db.execute(
        select(MarkVersion, Mark.marknr, Mark.navn)
        .join(Mark, Mark.id == MarkVersion.mark_id)
        .where(MarkVersion.saeson == saeson)
        .order_by(Mark.marknr)
    ).all()
    return [
        FieldFacts(v.id, nr, navn, float(v.areal_ha or 0), db.get(MarkFakta, v.id), v.mark_id)
        for v, nr, navn in rows
    ]
