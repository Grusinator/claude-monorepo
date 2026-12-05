"""The knowledge base (V11): importing the organic variety trials, and what it knows per crop."""

import sqlite3

import httpx
import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from markregister import afgroeder, viden
from markregister.models import ForsoegUdbytte, VidensKilde
from tests.helpers import login

COLUMNS = (
    "pk_harvest_id",
    "crop_species",
    "variety_name",
    "year",
    "Town",
    "organic_management",
    "yield_biomass",
    "residue_moisture",
    "soil_description",
)


def trials_file(path, rows) -> None:
    """A SQLite with the source's harvest_variety_view (a table is enough here)."""
    con = sqlite3.connect(path)
    con.execute(f"CREATE TABLE harvest_variety_view ({', '.join(COLUMNS)})")
    con.executemany(
        f"INSERT INTO harvest_variety_view VALUES ({', '.join('?' * len(COLUMNS))})", rows
    )
    con.commit()
    con.close()


ROWS = [
    (1, "Spring barley", "Laureate", 2020, "Jyndevad", "yes", 4.0, 15.0, "JB 1"),
    (2, "Spring barley", "Laureate", 2021, "Jyndevad", "yes", 5.0, 15.0, "JB 1"),
    (3, "Spring barley", "Laureate", 2022, "Foulum", "yes", 6.0, 15.0, "JB 4"),
    (4, "Spring barley", "Evergreen", 2022, "Foulum", "yes", 3.0, 15.0, "JB 4"),
    (5, "Faba bean", "Fuego", 2018, "Foulum", "yes", 3.5, 15.0, None),
    (6, "Mystery crop", "X", 2019, None, "yes", 1.0, None, None),
]


@pytest.fixture
def crops(db):
    afgroeder.import_file(db, None)
    return db


def test_import_is_repeatable_and_sums_up_per_crop(crops, tmp_path):
    db = crops
    f = tmp_path / "trials.sqlite"
    trials_file(f, ROWS)
    assert viden.import_trials_sqlite(db, f) == 6
    assert viden.import_trials_sqlite(db, f) == 6  # again: updated, not doubled
    assert db.scalar(select(func.count()).select_from(ForsoegUdbytte)) == 6
    src = db.scalar(select(VidensKilde))
    assert (src.licens, src.kommerciel_brug) == ("CC BY-NC 4.0", False)
    barley = next(c for c in viden.per_crop(db) if c.afgroede_kode == 1)
    assert (barley.antal, barley.fra_aar, barley.til_aar, barley.middel_t_ha) == (
        4,
        2020,
        2022,
        4.5,
    )
    assert barley.bedste_sorter == [("Laureate", 5.0, 3)]  # Evergreen has only one trial
    assert barley.spredning_t_ha == pytest.approx(1.12, abs=0.01)
    other = next(c for c in viden.per_crop(db) if c.afgroede == "Mystery crop")
    assert other.afgroede_kode is None  # unknown crops are kept under their own name
    with pytest.raises(viden.KnowledgeError, match="ikke forsøgsdatabasen"):
        empty = tmp_path / "empty.sqlite"
        sqlite3.connect(empty).close()
        viden.import_trials_sqlite(db, empty)


def test_download_from_zenodo(crops, tmp_path):
    f = tmp_path / "trials.sqlite"
    trials_file(f, ROWS[:2])
    content = f.read_bytes()

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith(f"/records/{viden.ZENODO_RECORD}"):
            link = "https://zenodo.org/api/records/x/files/trials.sqlite/content"
            return httpx.Response(
                200, json={"files": [{"key": "trials.sqlite", "links": {"self": link}}]}
            )
        return httpx.Response(200, content=content)

    http = httpx.Client(transport=httpx.MockTransport(handler))
    assert viden.import_zenodo(crops, http) == 2


def test_knowledge_page(client, user, app_db, tmp_path):
    with Session(app_db) as db:
        afgroeder.import_file(db, None)
        f = tmp_path / "trials.sqlite"
        trials_file(f, ROWS)
        viden.import_trials_sqlite(db, f)
        db.commit()
    login(client, user)
    page = client.get("/viden").text
    assert "Vårbyg" in page and "Laureate 5 t/ha (3)" in page and "ikke til kommerciel brug" in page
