import os

# Tests need a secret key for TOTP encryption; set it before the app reads its settings.
os.environ.setdefault("MARKREGISTER_SECRET_KEY", "dGVzdC1rZXktb25seS1mb3ItdGVzdHMtMTIzNDU2Nzg=")
# The test client calls itself "testserver".
os.environ.setdefault("MARKREGISTER_ALLOWED_HOSTS", "localhost,127.0.0.1,testserver")
# P17: no morning job in tests (the tests run the irrigation plan themselves)
os.environ.setdefault("MARKREGISTER_VANDINGSPLAN_AUTO", "false")

import pytest  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402

from markregister.db import make_engine  # noqa: E402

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
    # Data a test committed last run (e.g. irrigation passes) can stop old check constraints from
    # coming back on the way down: empty the tables first, when they exist.
    with engine.begin() as c:
        if c.execute(text("SELECT to_regclass('aktivitet')")).scalar() is not None:
            c.execute(text(f"TRUNCATE {AUTH_TABLES} RESTART IDENTITY CASCADE"))
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")
    return engine


@pytest.fixture
def db(migrated_engine):
    """A session inside a transaction that is rolled back after the test.

    Starts from empty tables: web tests (app_db) commit their data, which would
    otherwise leak into the next test.
    """
    from sqlalchemy.orm import Session

    with migrated_engine.begin() as c:
        c.execute(text(f"TRUNCATE {AUTH_TABLES} RESTART IDENTITY CASCADE"))
    conn = migrated_engine.connect()
    trans = conn.begin()
    session = Session(bind=conn, join_transaction_mode="create_savepoint")
    try:
        yield session
    finally:
        session.close()
        trans.rollback()
        conn.close()


AUTH_TABLES = (
    "bruger, bruger_session, gendannelseskode, login_fejl, audit_log, "
    "mark_import, aktivitet, input, afgroedevalg, dyrkningsomraade, mark_version, mark, "
    "faellesskema_mark, jordstykke, bedrift, maskine, spor, statistik_udbytte, aftager, salgspris, "
    "statistik_pris, scenarie, vanding, vejr_doegn, afgroede, antagelse"
)


@pytest.fixture(scope="session")
def app_engine(migrated_engine):
    """The engine the app uses in tests: as the app role, like in production, so row-level
    security keeps the farms apart (the test's own setup and checks use migrated_engine)."""
    from markregister.config import get_settings

    eng = make_engine(TEST_DB_URL, app_role=get_settings().db_app_role)
    yield eng
    eng.dispose()


@pytest.fixture
def app_db(migrated_engine, app_engine):
    """The app wired to the test database, with users, sessions and audit emptied."""
    from markregister.db import get_engine
    from markregister.main import app

    with migrated_engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {AUTH_TABLES} RESTART IDENTITY CASCADE"))
    app.dependency_overrides[get_engine] = lambda: app_engine
    yield migrated_engine
    app.dependency_overrides.clear()


@pytest.fixture
def client(app_db):
    from fastapi.testclient import TestClient

    from markregister.main import app

    # https, so the client sends the Secure cookies back like a browser would.
    return TestClient(app, base_url="https://testserver", follow_redirects=False)


@pytest.fixture
def make_user(app_db):
    from types import SimpleNamespace

    from sqlalchemy.orm import Session

    from markregister import users

    def _make(navn="Anna", email="anna@example.com", password="Rug og havre 2027!"):
        with Session(app_db) as db:
            tf = users.create_user(db, navn, email, password)
            db.commit()
            uid = users.get_user(db, email).id
        return SimpleNamespace(
            id=uid,
            navn=navn,
            email=email,
            password=password,
            secret=tf.totp_secret,
            codes=tf.recovery_codes,
        )

    return _make


@pytest.fixture
def user(make_user):
    return make_user()


@pytest.fixture
def no_assumed_figures(monkeypatch):
    """P10: the assumed prices and curves (afgroedeprofiler) switched off, for tests written about
    how the plan behaves when a crop has no price or yield figures."""
    from markregister import afgroedeprofiler

    monkeypatch.setattr(afgroedeprofiler, "BY_CODE", {})
