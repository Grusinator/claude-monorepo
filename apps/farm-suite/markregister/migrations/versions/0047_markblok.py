"""Field blocks (markblokke) from Landbrugsstyrelsen's open map server, per farm and year: the
cultivable land before it is divided into fields (PO 2026-12-13)

Revision ID: 0047
Revises: 0046
Create Date: 2026-12-13
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from geoalchemy2 import Geometry

revision: str = "0047"
down_revision: str | None = "0046"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ACTIVE = "nullif(current_setting('app.bedrift_id', true), '')::int"
OPEN = "current_setting('app.bedrift_id', true) IS NULL OR current_setting('app.bedrift_id', true) = ''"


def upgrade() -> None:
    op.create_table(
        "markblok",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("bedrift_id", sa.Integer(), sa.ForeignKey("bedrift.id"), nullable=False,
                  server_default=sa.text("aktuel_bedrift()"), index=True),
        sa.Column("aar", sa.Integer(), nullable=False),
        sa.Column("markbloknr", sa.String(20), nullable=False),
        sa.Column("type", sa.String(40), nullable=True),
        sa.Column("gb_areal_ha", sa.Numeric(10, 4), nullable=True),
        sa.Column("geometri", Geometry("MULTIPOLYGON", srid=25832, spatial_index=False), nullable=False),
        sa.Column("hentet", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.UniqueConstraint("bedrift_id", "aar", "markbloknr", name="markblok_en_pr_aar"),
    )  # fmt: skip
    op.create_index("ix_markblok_geometri", "markblok", ["geometri"], postgresql_using="gist")
    op.execute(
        "ALTER TABLE markblok ENABLE ROW LEVEL SECURITY; ALTER TABLE markblok FORCE ROW LEVEL SECURITY"
    )
    op.execute(f"CREATE POLICY markblok_egen ON markblok USING ({OPEN} OR bedrift_id = {ACTIVE})")


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS markblok_egen ON markblok")
    op.drop_table("markblok")
