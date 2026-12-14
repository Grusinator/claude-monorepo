"""P10 part 5: the planning steps approved per season, with a fingerprint of the steps they
built on, so a later change shows the step as "skal tjekkes igen"

Revision ID: 0046
Revises: 0045
Create Date: 2026-12-10
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0046"
down_revision: str | None = "0045"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ACTIVE = "nullif(current_setting('app.bedrift_id', true), '')::int"
OPEN = "current_setting('app.bedrift_id', true) IS NULL OR current_setting('app.bedrift_id', true) = ''"


def upgrade() -> None:
    op.create_table(
        "plan_trin",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("bedrift_id", sa.Integer(), sa.ForeignKey("bedrift.id"), nullable=False,
                  server_default=sa.text("aktuel_bedrift()"), index=True),
        sa.Column("saeson", sa.Integer(), nullable=False),
        sa.Column("trin", sa.Integer(), nullable=False),
        sa.Column("aftryk", JSONB(), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("godkendt", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("bruger_id", sa.Integer(), sa.ForeignKey("bruger.id", ondelete="SET NULL"), nullable=True),
        sa.UniqueConstraint("bedrift_id", "saeson", "trin", name="plan_trin_en_pr_saeson"),
        sa.CheckConstraint("trin BETWEEN 1 AND 5", name="plan_trin_trin"),
    )  # fmt: skip
    op.execute(
        "ALTER TABLE plan_trin ENABLE ROW LEVEL SECURITY; "
        "ALTER TABLE plan_trin FORCE ROW LEVEL SECURITY"
    )
    op.execute(f"CREATE POLICY plan_trin_egen ON plan_trin USING ({OPEN} OR bedrift_id = {ACTIVE})")


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS plan_trin_egen ON plan_trin")
    op.drop_table("plan_trin")
