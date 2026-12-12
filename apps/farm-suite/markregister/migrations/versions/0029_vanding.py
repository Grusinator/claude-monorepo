"""irrigation given (V24): date and mm per field, for the water balance

Revision ID: 0029
Revises: 0028
Create Date: 2026-12-05
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0029"
down_revision: str | None = "0028"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ACTIVE = "nullif(current_setting('app.bedrift_id', true), '')::int"
OPEN = "current_setting('app.bedrift_id', true) IS NULL OR current_setting('app.bedrift_id', true) = ''"


def upgrade() -> None:
    op.create_table(
        "vanding",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "bedrift_id", sa.Integer(), sa.ForeignKey("bedrift.id"), nullable=False,
            server_default=sa.text("aktuel_bedrift()"),
        ),
        sa.Column("mark_id", sa.Integer(), sa.ForeignKey("mark.id", ondelete="CASCADE"), nullable=False),
        sa.Column("dato", sa.Date(), nullable=False),
        sa.Column("mm", sa.Numeric(5, 1), nullable=False),
        sa.Column("note", sa.String(200), nullable=True),
        sa.Column("oprettet", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("mm > 0 AND mm <= 200", name="vanding_mm_rimelig"),
    )  # fmt: skip
    op.create_index(op.f("ix_vanding_bedrift_id"), "vanding", ["bedrift_id"])
    op.create_index(op.f("ix_vanding_mark_id"), "vanding", ["mark_id"])
    op.execute(
        "ALTER TABLE vanding ENABLE ROW LEVEL SECURITY; ALTER TABLE vanding FORCE ROW LEVEL SECURITY"
    )
    op.execute(f"CREATE POLICY vanding_egen ON vanding USING ({OPEN} OR bedrift_id = {ACTIVE})")


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS vanding_egen ON vanding")
    op.drop_table("vanding")
