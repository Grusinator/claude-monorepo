"""assumptions the farm adjusts (V25): one row per changed value, the rest are the standards

Revision ID: 0030
Revises: 0029
Create Date: 2026-12-05
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0030"
down_revision: str | None = "0029"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ACTIVE = "nullif(current_setting('app.bedrift_id', true), '')::int"
OPEN = "current_setting('app.bedrift_id', true) IS NULL OR current_setting('app.bedrift_id', true) = ''"


def upgrade() -> None:
    op.create_table(
        "antagelse",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "bedrift_id", sa.Integer(), sa.ForeignKey("bedrift.id"), nullable=False,
            server_default=sa.text("aktuel_bedrift()"),
        ),
        sa.Column("noegle", sa.String(60), nullable=False),
        sa.Column("vaerdi", sa.Numeric(12, 3), nullable=False),
        sa.Column("begrundelse", sa.String(300), nullable=True),
        sa.Column("aendret_af", sa.Integer(), sa.ForeignKey("bruger.id", ondelete="SET NULL"), nullable=True),
        sa.Column("aendret", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.UniqueConstraint("bedrift_id", "noegle", name="antagelse_en_pr_noegle"),
    )  # fmt: skip
    op.create_index(op.f("ix_antagelse_bedrift_id"), "antagelse", ["bedrift_id"])
    op.execute(
        "ALTER TABLE antagelse ENABLE ROW LEVEL SECURITY; ALTER TABLE antagelse FORCE ROW LEVEL SECURITY"
    )
    op.execute(f"CREATE POLICY antagelse_egen ON antagelse USING ({OPEN} OR bedrift_id = {ACTIVE})")


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS antagelse_egen ON antagelse")
    op.drop_table("antagelse")
