import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from flockfence.db import DB  # noqa: E402
from flockfence.service import FlockService  # noqa: E402

MASTER = bytes(range(32))
# ~200 x 200 m square near 55.62 N
SQUARE = [(55.6200, 11.8500), (55.6200, 11.8532), (55.6218, 11.8532), (55.6218, 11.8500)]


@pytest.fixture
def db(tmp_path):
    return DB(str(tmp_path / "t.db"))


@pytest.fixture
def service(db):
    return FlockService(db, MASTER)
