"""The knowledge base (V11): field trials and other sources, every number with source and licence.

First source: the organic variety trials of Landsforsøgene 1992-2024 (project OrganicYieldsUP),
a SQLite file on Zenodo (CC BY-NC 4.0: not for commercial use; see decisions/004). The import
reads its harvest_variety_view and is repeatable: a row already there (same source, same harvest
id) is updated, not doubled.
"""

import sqlite3
import statistics
import tempfile
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

import httpx
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from markregister.models import Afgroede, ForsoegUdbytte, VidensKilde

ZENODO_RECORD = "15704182"
ZENODO = {
    "noegle": "zenodo-15704182",
    "navn": (
        "Cereal and Legume variety trials – Landsforsøgene Økologisk (OrganicYieldsUP), 1992–2024"
    ),
    "url": "https://doi.org/10.5281/zenodo.15704182",
    "licens": "CC BY-NC 4.0",
    "kommerciel_brug": False,
    "note": (
        "Økologiske sortsforsøg. Ikke-kommerciel licens: må ikke indgå i et solgt produkt "
        "uden aftale."
    ),
}
# the trials' crop names -> our crop codes (SGAV)
CROPS = {
    "Spring barley": 1,
    "Winter wheat": 11,
    "Oats": 3,
    "Spring wheat": 2,
    "Faba bean": 31,
    "Field pea": 30,
    "Triticale": 16,
    "Winter rye": 14,
    "Winter spelt": 9,
    "Spring triticale": 56,
    "Winter barley": 10,
    "Spring spelt": 8,
    "Narrow-leaved lupin": 32,
}


class KnowledgeError(RuntimeError):
    pass


def source(db: Session, spec: dict) -> VidensKilde:
    stmt = insert(VidensKilde).values(**spec)
    db.execute(
        stmt.on_conflict_do_update(
            index_elements=["noegle"],
            set_={k: stmt.excluded[k] for k in spec if k != "noegle"} | {"hentet": func.now()},
        )
    )
    db.flush()
    return db.scalar(select(VidensKilde).where(VidensKilde.noegle == spec["noegle"]))


def import_trials_sqlite(db: Session, path: Path) -> int:
    """Read the OrganicYieldsUP SQLite and store its yields. Returns the rows stored."""
    known = set(db.scalars(select(Afgroede.kode)))
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        rows = con.execute(
            "SELECT pk_harvest_id, crop_species, variety_name, year, Town, organic_management, "
            "yield_biomass, residue_moisture, soil_description FROM harvest_variety_view "
            "WHERE yield_biomass IS NOT NULL AND year IS NOT NULL"
        ).fetchall()
    except sqlite3.DatabaseError as e:
        raise KnowledgeError(f"Filen er ikke forsøgsdatabasen ({e}).") from e
    finally:
        con.close()
    src = source(db, ZENODO)
    values = []
    for hid, crop, variety, year, town, _organic, yld, moist, soil in rows:
        code = CROPS.get(crop)
        values.append(
            {
                "kilde_id": src.id,
                "ekstern_id": str(hid),
                "afgroede_kode": code if code in known else None,
                "afgroede_tekst": crop,
                "sort": variety,
                "aar": int(year),
                "sted": town,
                "dyrkningsform": "oeko",  # all trials in this source are organic
                "udbytte_t_ha": Decimal(str(round(float(yld), 2))),
                "vand_pct": Decimal(str(round(float(moist), 1))) if moist is not None else None,
                "jord": (soil or None) and str(soil)[:200],
            }
        )
    for i in range(0, len(values), 1000):
        stmt = insert(ForsoegUdbytte).values(values[i : i + 1000])
        db.execute(
            stmt.on_conflict_do_update(
                constraint="forsoeg_udbytte_en_gang",
                set_={
                    k: stmt.excluded[k] for k in values[0] if k not in ("kilde_id", "ekstern_id")
                },
            )
        )
    db.flush()
    return len(values)


def import_zenodo(db: Session, http: httpx.Client | None = None) -> int:
    """Download the trials from Zenodo (about 7 MB) and import them."""
    http = http or httpx.Client(
        timeout=300, headers={"User-Agent": "markregister"}, follow_redirects=True
    )
    meta = http.get(f"https://zenodo.org/api/records/{ZENODO_RECORD}")
    if meta.status_code != 200:
        raise KnowledgeError(f"Zenodo svarer {meta.status_code}. Prøv igen senere.")
    files = [f for f in meta.json().get("files", []) if f["key"].endswith(".sqlite")]
    if not files:
        raise KnowledgeError("Zenodo-posten har ingen SQLite-fil.")
    data = http.get(files[0]["links"]["self"])
    if data.status_code != 200 or not data.content.startswith(b"SQLite format 3"):
        raise KnowledgeError(f"Filen kunne ikke hentes (svar {data.status_code}).")
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "trials.sqlite"
        path.write_bytes(data.content)
        return import_trials_sqlite(db, path)


@dataclass
class CropKnowledge:
    afgroede_kode: int | None
    afgroede: str
    antal: int
    fra_aar: int
    til_aar: int
    middel_t_ha: float
    spredning_t_ha: float  # standard deviation
    bedste_sorter: list  # [(variety, mean t/ha, n)] with at least 3 trials
    kilder: list  # [(name, licence)]


def per_crop(db: Session) -> list[CropKnowledge]:
    rows = db.execute(
        select(
            ForsoegUdbytte.afgroede_kode,
            ForsoegUdbytte.afgroede_tekst,
            ForsoegUdbytte.sort,
            ForsoegUdbytte.aar,
            ForsoegUdbytte.udbytte_t_ha,
            VidensKilde.navn,
            VidensKilde.licens,
        ).join(VidensKilde, VidensKilde.id == ForsoegUdbytte.kilde_id)
    ).all()
    names = dict(db.execute(select(Afgroede.kode, Afgroede.navn)).all())
    groups: dict = {}
    for code, text, variety, year, yld, src, lic in rows:
        groups.setdefault((code, text), []).append((variety, year, float(yld), src, lic))
    out = []
    for (code, text), items in groups.items():
        ys = [y for _, _, y, _, _ in items]
        by_variety: dict = {}
        for v, _, y, _, _ in items:
            if v:
                by_variety.setdefault(v, []).append(y)
        best = sorted(
            (
                (v, round(statistics.mean(x), 2), len(x))
                for v, x in by_variety.items()
                if len(x) >= 3
            ),
            key=lambda t: -t[1],
        )[:5]
        out.append(
            CropKnowledge(
                code,
                names.get(code, text),
                len(items),
                min(i[1] for i in items),
                max(i[1] for i in items),
                round(statistics.mean(ys), 2),
                round(statistics.pstdev(ys), 2),
                best,
                sorted({(i[3], i[4]) for i in items}),
            )
        )
    return sorted(out, key=lambda c: -c.antal)
