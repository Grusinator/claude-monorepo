"""Seed mixtures (P13, PO 2026-12-13): a mixture is a seed (input of type froe) with seeds per m²
and parts, each another seed with its share of the seeds.

Revision ID: 0052
Revises: 0051
Create Date: 2026-12-13
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0052"
down_revision: str | None = "0051"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OPEN = "current_setting('app.bedrift_id', true) IS NULL OR current_setting('app.bedrift_id', true) = ''"


def upgrade() -> None:
    op.add_column("input", sa.Column("froe_pr_m2", sa.Numeric(7, 1), nullable=True))
    op.create_table(
        "blanding_del",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("blanding_id", sa.Integer(), sa.ForeignKey("input.id", ondelete="CASCADE"), nullable=False),
        sa.Column("del_id", sa.Integer(), sa.ForeignKey("input.id"), nullable=False),
        sa.Column("andel_pct", sa.Numeric(5, 2), nullable=False),
        sa.UniqueConstraint("blanding_id", "del_id", name="blanding_del_en_gang"),
        sa.CheckConstraint("andel_pct > 0 AND andel_pct <= 100", name="blanding_del_andel"),
    )  # fmt: skip
    op.create_index(op.f("ix_blanding_del_blanding_id"), "blanding_del", ["blanding_id"])
    op.execute(
        "ALTER TABLE blanding_del ENABLE ROW LEVEL SECURITY; "
        "ALTER TABLE blanding_del FORCE ROW LEVEL SECURITY"
    )
    op.execute(
        f"CREATE POLICY blanding_del_egen ON blanding_del USING ({OPEN} OR "
        "EXISTS (SELECT 1 FROM input i WHERE i.id = blanding_del.blanding_id))"
    )


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS blanding_del_egen ON blanding_del")
    op.drop_index(op.f("ix_blanding_del_blanding_id"), table_name="blanding_del")
    op.drop_table("blanding_del")
    op.drop_column("input", "froe_pr_m2")
