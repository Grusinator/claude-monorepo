"""Hydrants for irrigation, placed by hand on the map (PO 2026-12-13)

Revision ID: 0050
Revises: 0049
Create Date: 2026-12-13
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from geoalchemy2 import Geometry

revision: str = "0050"
down_revision: str | None = "0049"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ACTIVE = "nullif(current_setting('app.bedrift_id', true), '')::int"
OPEN = "current_setting('app.bedrift_id', true) IS NULL OR current_setting('app.bedrift_id', true) = ''"


def upgrade() -> None:
    op.create_table(
        "hydrant",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("bedrift_id", sa.Integer(), sa.ForeignKey("bedrift.id"), nullable=False,
                  server_default=sa.text("aktuel_bedrift()"), index=True),
        sa.Column("navn", sa.String(60), nullable=False),
        sa.Column("note", sa.String(500), nullable=True),
        sa.Column("punkt", Geometry("POINT", srid=25832, spatial_index=False), nullable=False),
        sa.Column("oprettet", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )  # fmt: skip
    op.execute(
        "ALTER TABLE hydrant ENABLE ROW LEVEL SECURITY; ALTER TABLE hydrant FORCE ROW LEVEL SECURITY"
    )
    op.execute(f"CREATE POLICY hydrant_egen ON hydrant USING ({OPEN} OR bedrift_id = {ACTIVE})")


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS hydrant_egen ON hydrant")
    op.drop_table("hydrant")
