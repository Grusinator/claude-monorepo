"""soil samples (V4): one row per sample, with point, date and the usual figures

Revision ID: 0018
Revises: 0017
Create Date: 2026-12-05
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from geoalchemy2 import Geometry

revision: str = "0018"
down_revision: str | None = "0017"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ACTIVE = "nullif(current_setting('app.bedrift_id', true), '')::int"
OPEN = "current_setting('app.bedrift_id', true) IS NULL OR current_setting('app.bedrift_id', true) = ''"


def upgrade() -> None:
    op.create_table(
        "jordproeve",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "bedrift_id", sa.Integer(), sa.ForeignKey("bedrift.id"), nullable=False,
            server_default=sa.text("aktuel_bedrift()"),
        ),
        sa.Column("mark_id", sa.Integer(), sa.ForeignKey("mark.id"), nullable=True),
        sa.Column("proeve_nr", sa.String(50), nullable=True),
        sa.Column("dato", sa.Date(), nullable=True),
        sa.Column("punkt", Geometry("POINT", srid=25832, spatial_index=False), nullable=True),
        sa.Column("rt", sa.Numeric(4, 1), nullable=True),
        sa.Column("pt", sa.Numeric(5, 1), nullable=True),
        sa.Column("kt", sa.Numeric(5, 1), nullable=True),
        sa.Column("mgt", sa.Numeric(5, 1), nullable=True),
        sa.Column("humus_pct", sa.Numeric(4, 1), nullable=True),
        sa.Column("kilde", sa.String(20), nullable=False, server_default="manuel"),
        sa.Column("filnavn", sa.String(200), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column(
            "registreret_af", sa.Integer(), sa.ForeignKey("bruger.id", ondelete="SET NULL"), nullable=True
        ),
        sa.Column("oprettet", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("kilde IN ('fil', 'manuel')", name="jordproeve_kilde_kendt"),
        sa.CheckConstraint("rt IS NULL OR rt BETWEEN 3 AND 10", name="jordproeve_rt"),
    )  # fmt: skip
    op.create_index(op.f("ix_jordproeve_bedrift_id"), "jordproeve", ["bedrift_id"])
    op.create_index(op.f("ix_jordproeve_mark_id"), "jordproeve", ["mark_id"])
    op.execute(
        "ALTER TABLE jordproeve ENABLE ROW LEVEL SECURITY; ALTER TABLE jordproeve FORCE ROW LEVEL SECURITY"
    )
    op.execute(
        f"CREATE POLICY jordproeve_egen ON jordproeve USING ({OPEN} OR bedrift_id = {ACTIVE})"
    )


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS jordproeve_egen ON jordproeve")
    op.drop_index(op.f("ix_jordproeve_mark_id"), table_name="jordproeve")
    op.drop_index(op.f("ix_jordproeve_bedrift_id"), table_name="jordproeve")
    op.drop_table("jordproeve")
