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


APP_DIR = __import__("pathlib").Path(__file__).resolve().parents[1]


def alembic_config():
    from alembic.config import Config

    cfg = Config(str(APP_DIR / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", TEST_DB_URL)
    cfg.attributes["configure_logger"] = False
    return cfg


@pytest.fixture(scope="session")
def migrated_engine(engine):
    """Test database rebuilt from scratch with every migration applied."""
    from alembic import command

    cfg = alembic_config()
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")
    return engine


@pytest.fixture
def db(migrated_engine):
    """A session inside a transaction that is rolled back after the test."""
    from sqlalchemy.orm import Session

    conn = migrated_engine.connect()
    trans = conn.begin()
    session = Session(bind=conn, join_transaction_mode="create_savepoint")
    try:
        yield session
    finally:
        session.close()
        trans.rollback()
        conn.close()
