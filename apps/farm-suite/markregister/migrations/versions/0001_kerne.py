"""Core tables: farm, field, field version, sub-area, crop, crop choice.

Revision ID: 0001
Revises:
Create Date: 2026-12-02
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from geoalchemy2 import Geometry

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

AREA_HA = "round((ST_Area(geometri) / 10000.0)::numeric, 4)"
GROUPS = "'korn', 'baelgsaed', 'olie', 'graes', 'groentsager', 'efterafgroede', 'brak', 'andet'"


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS postgis")

    op.create_table(
        "bedrift",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("navn", sa.String(200), nullable=False),
        sa.Column("cvr", sa.String(8)),
    )
    op.create_table(
        "mark",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("bedrift_id", sa.Integer, sa.ForeignKey("bedrift.id"), nullable=False),
        sa.Column("marknr", sa.String(20), nullable=False),
        sa.Column("navn", sa.String(200)),
        sa.Column("aktiv", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.UniqueConstraint("bedrift_id", "marknr"),
    )
    op.create_table(
        "mark_version",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column(
            "mark_id", sa.Integer, sa.ForeignKey("mark.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("aar", sa.Integer, nullable=False),
        sa.Column(
            "geometri",
            Geometry("MULTIPOLYGON", srid=25832, spatial_index=False),
            nullable=False,
        ),
        sa.Column("areal_ha", sa.Numeric(10, 4), sa.Computed(AREA_HA, persisted=True)),
        sa.Column("markblok", sa.String(20)),
        sa.UniqueConstraint("mark_id", "aar"),
        sa.CheckConstraint("ST_IsValid(geometri)", name="mark_version_geometri_gyldig"),
        sa.CheckConstraint("aar BETWEEN 1990 AND 2100", name="mark_version_aar_rimeligt"),
    )
    op.create_index(
        "ix_mark_version_geometri", "mark_version", ["geometri"], postgresql_using="gist"
    )
    op.create_table(
        "delareal",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column(
            "mark_version_id",
            sa.Integer,
            sa.ForeignKey("mark_version.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("navn", sa.String(50), nullable=False),
        sa.Column(
            "geometri",
            Geometry("MULTIPOLYGON", srid=25832, spatial_index=False),
            nullable=False,
        ),
        sa.Column("areal_ha", sa.Numeric(10, 4), sa.Computed(AREA_HA, persisted=True)),
        sa.Column("sortering", sa.Integer, nullable=False, server_default="0"),
        sa.UniqueConstraint("mark_version_id", "navn"),
        sa.CheckConstraint("ST_IsValid(geometri)", name="delareal_geometri_gyldig"),
    )
    op.create_index("ix_delareal_geometri", "delareal", ["geometri"], postgresql_using="gist")
    op.create_table(
        "afgroede",
        sa.Column("kode", sa.Integer, primary_key=True, autoincrement=False),
        sa.Column("navn", sa.String(200), nullable=False),
        sa.Column("gruppe", sa.String(30), nullable=False),
        sa.CheckConstraint(f"gruppe IN ({GROUPS})", name="afgroede_gruppe_kendt"),
    )
    op.create_table(
        "afgroedevalg",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column(
            "delareal_id",
            sa.Integer,
            sa.ForeignKey("delareal.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column("hovedafgroede_kode", sa.Integer, sa.ForeignKey("afgroede.kode"), nullable=False),
        sa.Column("sort", sa.String(100)),
        sa.Column("efterafgroede_kode", sa.Integer, sa.ForeignKey("afgroede.kode")),
        sa.Column("raekkeafstand_cm", sa.Integer),
    )


def downgrade() -> None:
    for table in ("afgroedevalg", "afgroede", "delareal", "mark_version", "mark", "bedrift"):
        op.drop_table(table)
