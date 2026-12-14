"""Crop rotation rules (V20): each field's sequence of crops checked against a table of rules.

The sequence is the field's crop history (Markdata, SGAV's reported fields) with the planned crops
on top (the plan wins for its own years). Every rule has a reason and a severity; the score starts
at 100, a serious finding costs 30, a warning 10, and a break crop before a cereal gives 5 back.
The pauses are the usual advice in Danish arable farming (disease and pest breaks); they are
guidance, not law, and are kept here as a table so they can be checked and changed in one place.
"""

from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister import kvaelstof
from markregister.models import Afgroede, Mark, MarkFakta, MarkVersion

SOURCE = "Almindelig planteavlsrådgivning (sædskiftepauser mod sygdomme og skadedyr); vejledende."

# family: (crop codes, minimum years between two crops of the family, reason)
PAUSES = {
    "korsblomstrede": ({21, 22, 281}, 4, "kålbrok og knoldbægersvamp opformeres"),
    "ærter": ({30, 215}, 5, "ærtesyge (rodråd) bliver i jorden i mange år"),
    "bælgsæd": ({25, 26, 27, 30, 31, 32, 215}, 4, "rodsygdomme i bælgsæd"),
    "kartofler": ({151, 152}, 4, "kartoffelcystenematoder"),
    "roer": ({160, 280}, 4, "roecystenematoder"),
    "havre": ({3, 57, 72}, 4, "havrecystenematoder"),
}
WHEAT = {2, 6, 11, 13}
OATS = PAUSES["havre"][0]
SERIOUS, WARNING = "alvorlig", "advarsel"
POINTS = {SERIOUS: 30, WARNING: 10}
BREAK_GROUPS = {"baelgsaed", "olie", "graes", "kartofler", "roer", "brak"}


@dataclass
class Finding:
    alvor: str
    tekst: str


@dataclass
class Rotation:
    mark_id: int
    marknr: str
    navn: str | None
    folge: list  # [(year, code, name, planned)] oldest first, ending with the season
    fund: list = field(default_factory=list)
    score: int | None = None
    kilde: str = SOURCE


def _is_winter(name: str) -> bool:
    return name.lower().startswith("vinter")


def check(seq: list[tuple], groups: dict[int, str]) -> tuple[list[Finding], int | None]:
    """Findings for the last crop of the sequence [(year, code, name, ...)], and the score."""
    if not seq or seq[-1][1] is None:
        return [], None
    year, code, name = seq[-1][:3]
    earlier = [(y, c, n) for y, c, n, *_ in seq[:-1] if c is not None]
    found: list[Finding] = []
    for family, (codes, pause, why) in PAUSES.items():
        if code not in codes:
            continue
        last = max((y for y, c, _ in earlier if c in codes), default=None)
        if last is not None and year - last < pause:
            found.append(
                Finding(
                    SERIOUS,
                    f"{name} kun {year - last} år efter {family} ({last}); "
                    f"mindst {pause} års pause anbefales: {why}.",
                )
            )
    prev = next((t for t in reversed(earlier) if t[0] == year - 1), None)
    cereal = groups.get(code) == "korn"
    if prev and code in WHEAT and groups.get(prev[1]) == "korn" and prev[1] not in OATS:
        found.append(
            Finding(WARNING, f"Hvede efter {prev[2]}: goldfodsyge giver typisk lavere udbytte.")
        )
    run = 0
    for y in range(year, year - 10, -1):
        crop = code if y == year else next((c for yy, c, _ in earlier if yy == y), None)
        if crop is None or groups.get(crop) != "korn":
            break
        run += 1
    if cereal and run >= 4:
        found.append(
            Finding(
                WARNING,
                f"{run}. år med korn i træk: græsukrudt og fodsyge bygger sig op uden sprøjtning.",
            )
        )
    winters = 0
    for y in range(year, year - 10, -1):
        n = name if y == year else next((nn for yy, _, nn in earlier if yy == y), None)
        if n is None or not _is_winter(n):
            break
        winters += 1
    if winters >= 3:
        found.append(
            Finding(
                WARNING,
                f"{winters}. vinterafgrøde i træk: vindaks og agerrævehale opformeres; "
                "en vårafgrøde bryder det.",
            )
        )
    score = 100 - sum(POINTS[f.alvor] for f in found)
    if cereal and prev and groups.get(prev[1]) in BREAK_GROUPS:
        score += 5
    return found, max(0, min(100, score))


def per_field(db: Session, saeson: int, crops: dict[int, int] | None = None) -> list[Rotation]:
    """The season's fields; `crops` (field id -> crop) replaces the plan's crops for the season,
    for a scenario (V19)."""
    names = dict(db.execute(select(Afgroede.kode, Afgroede.navn)).all())
    groups = dict(db.execute(select(Afgroede.kode, Afgroede.gruppe)).all())
    versions = db.execute(
        select(MarkVersion, Mark.marknr, Mark.navn)
        .join(Mark, Mark.id == MarkVersion.mark_id)
        .where(MarkVersion.saeson <= saeson)
    ).all()
    planned: dict[int, dict[int, int]] = {}
    current = {}
    for v, nr, navn in versions:
        crop = kvaelstof._main_crop(db, v.id)
        if crop is not None:
            planned.setdefault(v.mark_id, {})[v.saeson] = crop
        if v.saeson == saeson:
            current[v.mark_id] = (v, nr, navn)
    for mark_id, crop in (crops or {}).items():
        planned.setdefault(mark_id, {})[saeson] = crop
    out = []
    for mark_id, (v, nr, navn) in sorted(current.items(), key=lambda kv: kv[1][1]):
        years: dict[int, tuple] = {}
        facts = db.get(MarkFakta, v.id)
        for h in facts.historik if facts and facts.historik else []:
            if h["aar"] < saeson:
                years[h["aar"]] = (h["kode"], h["afgroede"], False)
        for y, c in planned.get(mark_id, {}).items():
            years[y] = (c, names.get(c, str(c)), True)
        seq = [(y, *years[y]) for y in sorted(years) if y > saeson - 8]
        if not seq or seq[-1][0] != saeson:
            seq.append((saeson, None, "ingen afgrøde planlagt", True))
        found, score = check(seq, groups)
        out.append(Rotation(mark_id, nr, navn, seq, found, score))
    return out


# --- P7: the rotation matrix, one row per area of the season ---

YEARS = 5  # columns: the season and the four before it


@dataclass
class Cell:
    navn: str  # crop (and variety)
    gruppe: str | None
    kilde: str  # "plan" (an area that season) or "Markdata" (the field's reported crop)


@dataclass
class MatrixRow:
    omraade_id: int
    mark_id: int
    marknr: str
    navn: str  # the area's name, e.g. "3b"
    areal_ha: float
    celler: dict  # year -> Cell | None


def matrix(db: Session, saeson: int, years: int = YEARS) -> tuple[list[int], list[MatrixRow]]:
    """The season's areas as rows and the last `years` seasons as columns. A cell is the crop of the
    area that season overlapping it most; with no area that season, the field's reported crop from
    Markdata (SGAV) for that year."""
    from sqlalchemy import func
    from sqlalchemy.orm import aliased

    from markregister.models import Afgroedevalg, Dyrkningsomraade

    cols = list(range(saeson - years + 1, saeson + 1))
    names = dict(db.execute(select(Afgroede.kode, Afgroede.navn)).all())
    groups = dict(db.execute(select(Afgroede.kode, Afgroede.gruppe)).all())
    cur = db.execute(
        select(Dyrkningsomraade, MarkVersion, Mark.marknr)
        .join(MarkVersion, MarkVersion.id == Dyrkningsomraade.mark_version_id)
        .join(Mark, Mark.id == MarkVersion.mark_id)
        .where(MarkVersion.saeson == saeson)
        .order_by(Mark.marknr, Dyrkningsomraade.navn)
    ).all()
    if not cur:
        return cols, []
    old, ov = aliased(Dyrkningsomraade), aliased(MarkVersion)
    now = aliased(Dyrkningsomraade)
    overlap = func.ST_Area(func.ST_Intersection(now.geometri, old.geometri))
    pairs = db.execute(
        select(now.id, ov.saeson, Afgroedevalg.hovedafgroede_kode, Afgroedevalg.sort, overlap)
        .join(MarkVersion, MarkVersion.id == now.mark_version_id)
        .join(old, func.ST_Intersects(now.geometri, old.geometri))
        .join(ov, ov.id == old.mark_version_id)
        .outerjoin(Afgroedevalg, Afgroedevalg.omraade_id == old.id)
        .where(MarkVersion.saeson == saeson, ov.saeson.between(cols[0], saeson))
    ).all()
    best: dict[tuple[int, int], tuple[float, int | None, str | None]] = {}
    for area_id, year, code, sort, m2 in pairs:
        if m2 is None or m2 < 1:  # touching edges only
            continue
        key = (area_id, year)
        if key not in best or m2 > best[key][0]:
            best[key] = (m2, code, sort)
    rows = []
    for area, version, marknr in cur:
        facts = db.get(MarkFakta, version.id)
        reported = {h["aar"]: h for h in (facts.historik if facts and facts.historik else [])}
        cells: dict[int, Cell | None] = {}
        for y in cols:
            hit = best.get((area.id, y))
            if hit and hit[1] is not None:
                _, code, sort = hit
                label = names.get(code, str(code)) + (f" ({sort})" if sort else "")
                cells[y] = Cell(label, groups.get(code), "plan")
            elif y in reported and y < saeson:
                h = reported[y]
                cells[y] = Cell(h["afgroede"], groups.get(h["kode"]), "Markdata")
            else:
                cells[y] = None
        rows.append(
            MatrixRow(area.id, version.mark_id, marknr, area.navn, float(area.areal_ha or 0), cells)
        )
    return cols, rows
