import os

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from markregister.db import make_engine

TEST_DB_URL = os.environ.get(
    "MARKREGISTER_TEST_DATABASE_URL",
    "postgresql+psycopg://markregister:markregister@127.0.0.1:5433/markregister_test",
)


def _ensure_database(url: str) -> None:
    """Create the test database on the server if it does not exist yet."""
    u = make_url(url)
    admin = create_engine(
        u.set(database="postgres"),
        isolation_level="AUTOCOMMIT",
        connect_args={"connect_timeout": 3},
    )
    try:
        with admin.connect() as conn:
            exists = conn.execute(
                text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": u.database}
            ).scalar()
            if not exists:
                conn.execute(text(f'CREATE DATABASE "{u.database}"'))
    except Exception as e:  # pragma: no cover - depends on environment
        pytest.fail(
            f"Test database unreachable ({e.__class__.__name__}). "
            "Start it with: docker compose up -d markregister-db"
        )
    finally:
        admin.dispose()


@pytest.fixture(scope="session")
def engine():
    _ensure_database(TEST_DB_URL)
    eng = make_engine(TEST_DB_URL)
    yield eng
    eng.dispose()
