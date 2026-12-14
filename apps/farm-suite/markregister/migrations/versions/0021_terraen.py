"""terrain per field and season (V3): height, slope and hollows where water gathers, from DHM

Revision ID: 0021
Revises: 0020
Create Date: 2026-12-05
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0021"
down_revision: str | None = "0020"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OPEN = "current_setting('app.bedrift_id', true) IS NULL OR current_setting('app.bedrift_id', true) = ''"


def upgrade() -> None:
    op.create_table(
        "mark_terraen",
        sa.Column(
            "mark_version_id",
            sa.Integer(),
            sa.ForeignKey("mark_version.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("celle_m", sa.Numeric(4, 1), nullable=False),
        sa.Column("hoejde_middel", sa.Numeric(6, 2), nullable=True),
        sa.Column("hoejde_min", sa.Numeric(6, 2), nullable=True),
        sa.Column("hoejde_max", sa.Numeric(6, 2), nullable=True),
        sa.Column("haeldning_middel_pct", sa.Numeric(5, 1), nullable=True),
        sa.Column("haeldning_max_pct", sa.Numeric(5, 1), nullable=True),
        sa.Column("lavning_pct", sa.Numeric(5, 1), nullable=True),
        sa.Column("lavning_ha", sa.Numeric(8, 2), nullable=True),
        sa.Column("lavning_dybde_m", sa.Numeric(5, 2), nullable=True),
        sa.Column(
            "beregnet", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
    )
    op.execute(
        "ALTER TABLE mark_terraen ENABLE ROW LEVEL SECURITY; ALTER TABLE mark_terraen FORCE ROW LEVEL SECURITY"
    )
    op.execute(
        f"CREATE POLICY mark_terraen_egen ON mark_terraen USING ({OPEN} OR "
        "EXISTS (SELECT 1 FROM mark_version p WHERE p.id = mark_terraen.mark_version_id))"
    )


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS mark_terraen_egen ON mark_terraen")
    op.drop_table("mark_terraen")
