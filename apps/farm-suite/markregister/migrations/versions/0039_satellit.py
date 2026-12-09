"""Satellite data per field (V7): PostGIS rasters per cluster of fields and day, saved points, runs

`postgis_raster` comes with the PostGIS image. A cast from bytea (PostGIS' raster WKB) to raster lets
the app send a raster built in Python as plain bytes; no GDAL drivers are needed in the database.

Revision ID: 0039
Revises: 0038
Create Date: 2026-12-09
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from geoalchemy2 import Geometry, Raster
from sqlalchemy.dialects.postgresql import ARRAY, JSONB

revision: str = "0039"
down_revision: str | None = "0038"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ACTIVE = "nullif(current_setting('app.bedrift_id', true), '')::int"
OPEN = "current_setting('app.bedrift_id', true) IS NULL OR current_setting('app.bedrift_id', true) = ''"
TABLES = ("satellit_billede", "satellit_punkt", "satellit_koersel")


def _farm():
    return sa.Column(
        "bedrift_id", sa.Integer(), sa.ForeignKey("bedrift.id"), nullable=False,
        server_default=sa.text("aktuel_bedrift()"), index=True,
    )  # fmt: skip


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS postgis_raster")
    op.execute(
        "DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_cast WHERE castsource = 'bytea'::regtype "
        "AND casttarget = 'raster'::regtype) THEN "
        "CREATE CAST (bytea AS raster) WITH FUNCTION ST_RastFromWKB(bytea); END IF; END $$"
    )
    op.create_table(
        "satellit_billede",
        sa.Column("id", sa.Integer(), primary_key=True),
        _farm(),
        sa.Column("saeson", sa.Integer(), nullable=False),
        sa.Column("kilde", sa.String(2), nullable=False),
        sa.Column("dato", sa.Date(), nullable=False),
        sa.Column("klynge", sa.String(64), nullable=False),
        sa.Column("mark_ids", ARRAY(sa.Integer()), nullable=False),
        sa.Column("raster", Raster(spatial_index=False), nullable=False),
        sa.CheckConstraint("kilde IN ('s2', 's1')", name="satellit_billede_kilde"),
        sa.UniqueConstraint("bedrift_id", "saeson", "kilde", "klynge", "dato", name="satellit_billede_en_gang"),
    )  # fmt: skip
    op.create_index(
        "ix_satellit_billede_mark_ids", "satellit_billede", ["mark_ids"], postgresql_using="gin"
    )
    op.create_table(
        "satellit_punkt",
        sa.Column("id", sa.Integer(), primary_key=True),
        _farm(),
        sa.Column("mark_id", sa.Integer(), sa.ForeignKey("mark.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("navn", sa.String(60), nullable=False),
        sa.Column("punkt", Geometry("POINT", srid=25832, spatial_index=False), nullable=False),
        sa.Column("oprettet", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )  # fmt: skip
    op.create_table(
        "satellit_koersel",
        sa.Column("id", sa.Integer(), primary_key=True),
        _farm(),
        sa.Column("start", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("slut", sa.DateTime(timezone=True), nullable=True),
        sa.Column("billeder", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("fejl", sa.Text(), nullable=True),
        sa.Column("credits", sa.Numeric(10, 2), nullable=True),
        sa.Column("hentet", JSONB(), server_default=sa.text("'{}'::jsonb"), nullable=False),
    )  # fmt: skip
    for t in TABLES:
        op.execute(
            f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY; ALTER TABLE {t} FORCE ROW LEVEL SECURITY"
        )
        op.execute(f"CREATE POLICY {t}_egen ON {t} USING ({OPEN} OR bedrift_id = {ACTIVE})")


def downgrade() -> None:
    for t in reversed(TABLES):
        op.execute(f"DROP POLICY IF EXISTS {t}_egen ON {t}")
        op.drop_table(t)
    op.execute("DROP CAST IF EXISTS (bytea AS raster)")
