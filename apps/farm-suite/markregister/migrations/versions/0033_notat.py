"""notes from a field walk (D7): text, date, point, area and a scaled-down photo

Revision ID: 0033
Revises: 0032
Create Date: 2026-12-05
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from geoalchemy2 import Geometry

revision: str = "0033"
down_revision: str | None = "0032"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ACTIVE = "nullif(current_setting('app.bedrift_id', true), '')::int"
OPEN = "current_setting('app.bedrift_id', true) IS NULL OR current_setting('app.bedrift_id', true) = ''"


def upgrade() -> None:
    op.create_table(
        "notat",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "bedrift_id", sa.Integer(), sa.ForeignKey("bedrift.id"), nullable=False,
            server_default=sa.text("aktuel_bedrift()"),
        ),
        sa.Column("saeson", sa.Integer(), nullable=False),
        sa.Column("dato", sa.Date(), nullable=False),
        sa.Column("tekst", sa.Text(), nullable=False),
        sa.Column("punkt", Geometry("POINT", srid=25832, spatial_index=False), nullable=True),
        sa.Column("mark_id", sa.Integer(), sa.ForeignKey("mark.id", ondelete="SET NULL"), nullable=True),
        sa.Column(
            "omraade_id", sa.Integer(), sa.ForeignKey("dyrkningsomraade.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("foto", sa.LargeBinary(), nullable=True),
        sa.Column("oprettet_af", sa.Integer(), sa.ForeignKey("bruger.id", ondelete="SET NULL"), nullable=True),
        sa.Column("oprettet", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )  # fmt: skip
    op.create_index(op.f("ix_notat_bedrift_id"), "notat", ["bedrift_id"])
    op.create_index(op.f("ix_notat_saeson"), "notat", ["saeson"])
    op.create_index(op.f("ix_notat_mark_id"), "notat", ["mark_id"])
    op.execute(
        "ALTER TABLE notat ENABLE ROW LEVEL SECURITY; ALTER TABLE notat FORCE ROW LEVEL SECURITY"
    )
    op.execute(f"CREATE POLICY notat_egen ON notat USING ({OPEN} OR bedrift_id = {ACTIVE})")


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS notat_egen ON notat")
    op.drop_table("notat")
