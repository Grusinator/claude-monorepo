"""facts about each field from SGAV (V1, V2, V3 lavbund, V10): soil, peat, N limit, crop history

Revision ID: 0023
Revises: 0022
Create Date: 2026-12-05
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0023"
down_revision: str | None = "0022"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OPEN = "current_setting('app.bedrift_id', true) IS NULL OR current_setting('app.bedrift_id', true) = ''"


def upgrade() -> None:
    op.create_table(
        "mark_fakta",
        sa.Column(
            "mark_version_id",
            sa.Integer(),
            sa.ForeignKey("mark_version.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("jordbund", JSONB(), nullable=True),  # [{jb, jordtype, pct}]
        sa.Column("dominerende_jb", sa.Integer(), nullable=True),
        sa.Column("jb_kilde", sa.String(60), nullable=True),
        sa.Column("lavbund_pct", sa.Numeric(5, 1), nullable=True),
        sa.Column("udledgr_kg_ha", sa.Numeric(6, 1), nullable=True),
        sa.Column("kvote_kg", sa.Numeric(10, 1), nullable=True),
        sa.Column("kystvand", sa.String(120), nullable=True),
        sa.Column("historik", JSONB(), nullable=True),  # [{aar, kode, afgroede, pct}]
        sa.Column(
            "hentet", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
    )
    op.execute(
        "ALTER TABLE mark_fakta ENABLE ROW LEVEL SECURITY; ALTER TABLE mark_fakta FORCE ROW LEVEL SECURITY"
    )
    op.execute(
        f"CREATE POLICY mark_fakta_egen ON mark_fakta USING ({OPEN} OR "
        "EXISTS (SELECT 1 FROM mark_version p WHERE p.id = mark_fakta.mark_version_id))"
    )


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS mark_fakta_egen ON mark_fakta")
    op.drop_table("mark_fakta")
