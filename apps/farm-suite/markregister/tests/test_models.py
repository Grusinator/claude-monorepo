import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from shapely import box
from shapely.geometry import MultiPolygon, Polygon
from sqlalchemy import inspect, select
from sqlalchemy.exc import IntegrityError

from markregister.models import (
    Afgroede,
    Afgroedevalg,
    Base,
    Bedrift,
    Dyrkningsomraade,
    Mark,
    MarkVersion,
)
from tests.conftest import alembic_config

CORE_TABLES = {"bedrift", "mark", "mark_version", "dyrkningsomraade", "afgroede", "afgroedevalg"}
# A point in Southern Jutland in EPSG:25832, so test fields sit somewhere realistic.
X0, Y0 = 530_000, 6_120_000


def wkt(geom) -> str:
    return f"SRID=25832;{MultiPolygon([geom]).wkt}"


def a_field(db, marknr="1", saeson=2027, geom=None) -> MarkVersion:
    bedrift = db.scalar(select(Bedrift)) or Bedrift(navn="Testgård")
    db.add(bedrift)
    db.flush()
    mark = Mark(bedrift_id=bedrift.id, marknr=marknr)
    db.add(mark)
    db.flush()
    mv = MarkVersion(
        mark_id=mark.id, saeson=saeson, geometri=wkt(geom or box(X0, Y0, X0 + 100, Y0 + 1000))
    )
    db.add(mv)
    db.flush()
    return mv


def test_upgrade_creates_and_downgrade_removes_core_tables(migrated_engine):
    cfg = alembic_config()
    try:
        command.downgrade(cfg, "base")
        assert CORE_TABLES.isdisjoint(inspect(migrated_engine).get_table_names())
    finally:
        command.upgrade(cfg, "head")
    assert CORE_TABLES <= set(inspect(migrated_engine).get_table_names())


def test_models_match_migrations(migrated_engine):
    """Autogenerate finds nothing to change: models and migrations agree."""
    with migrated_engine.connect() as conn:
        ctx = MigrationContext.configure(
            conn,
            opts={
                "include_object": lambda o, name, type_, r, c: (
                    not (type_ == "table" and name == "spatial_ref_sys")
                    and not (type_ == "index" and name.startswith("idx_"))
                ),
            },
        )
        diff = compare_metadata(ctx, Base.metadata)
    assert diff == []


def test_area_is_computed_by_the_database(db):
    mv = a_field(db)  # 100 m x 1000 m
    db.refresh(mv)
    assert float(mv.areal_ha) == 10.0


def test_one_version_per_field_and_year(db):
    mv = a_field(db)
    db.add(
        MarkVersion(mark_id=mv.mark_id, saeson=2027, geometri=wkt(box(X0, Y0, X0 + 10, Y0 + 10)))
    )
    with pytest.raises(IntegrityError):
        db.flush()


def test_invalid_geometry_is_rejected(db):
    bowtie = Polygon([(X0, Y0), (X0 + 100, Y0 + 100), (X0 + 100, Y0), (X0, Y0 + 100)])
    with pytest.raises(IntegrityError, match="geometri_gyldig"):
        a_field(db, geom=bowtie)


def test_crop_choice_needs_a_known_crop_code(db):
    mv = a_field(db)
    d = Dyrkningsomraade(
        mark_version_id=mv.id, navn="1", geometri=wkt(box(X0, Y0, X0 + 100, Y0 + 1000))
    )
    db.add(d)
    db.flush()
    db.add(Afgroedevalg(omraade_id=d.id, hovedafgroede_kode=999_999))
    with pytest.raises(IntegrityError):
        db.flush()


def test_crop_choice_with_known_crop_is_stored(db):
    mv = a_field(db)
    d = Dyrkningsomraade(
        mark_version_id=mv.id, navn="1", geometri=wkt(box(X0, Y0, X0 + 100, Y0 + 1000))
    )
    db.add_all([d, Afgroede(kode=1, navn="Vårbyg", gruppe="korn")])
    db.flush()
    db.add(Afgroedevalg(omraade_id=d.id, hovedafgroede_kode=1, raekkeafstand_cm=25))
    db.flush()
    db.refresh(d)
    assert float(d.areal_ha) == 10.0
