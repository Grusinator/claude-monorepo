from collections.abc import Iterator
from functools import lru_cache
from typing import Annotated

from fastapi import Depends
from sqlalchemy import Engine, create_engine, event, text
from sqlalchemy.orm import Session, sessionmaker

from markregister.config import get_settings


def make_engine(url: str, connect_timeout_s: int = 3, app_role: str | None = None) -> Engine:
    """An engine. With app_role, every connection works as that role (SET ROLE), so the database's
    row-level security applies (the login role is a superuser in Docker, which skips it)."""
    engine = create_engine(
        url,
        pool_pre_ping=True,
        connect_args={"connect_timeout": connect_timeout_s},
    )
    if app_role:

        @event.listens_for(engine, "connect")
        def _as_app_role(dbapi_connection, _record) -> None:
            with dbapi_connection.cursor() as cur:
                cur.execute(f'SET ROLE "{app_role}"')
            dbapi_connection.commit()  # a rollback must not undo it

    return engine


@lru_cache
def get_engine() -> Engine:
    s = get_settings()
    return make_engine(s.database_url, s.db_connect_timeout_s, s.db_app_role or None)


@event.listens_for(Session, "after_begin")
def _active_farm(session: Session, _transaction, connection) -> None:
    """Each transaction works in the active farm (set by use_farm), also after a commit."""
    farm = session.info.get("bedrift_id")
    if farm is not None:
        connection.execute(_SET, {"b": str(farm), "u": str(session.info.get("bruger_id") or "")})


_SET = text("SELECT set_config('app.bedrift_id', :b, true), set_config('app.bruger_id', :u, true)")


def use_farm(db: Session, farm_id: int, bruger_id: int | None = None) -> None:
    """From now on, this session sees and writes only this farm's data (and sees the names of
    the other farms the user belongs to, to switch)."""
    db.info["bedrift_id"] = farm_id
    db.info["bruger_id"] = bruger_id
    db.info.pop("antagelser", None)  # the farm's assumptions (V25) are read again
    if db.in_transaction():
        db.execute(_SET, {"b": str(farm_id), "u": str(bruger_id or "")})


def get_session(engine: Annotated[Engine, Depends(get_engine)]) -> Iterator[Session]:
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as session:
        yield session


def db_is_up(engine: Engine) -> bool:
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False
