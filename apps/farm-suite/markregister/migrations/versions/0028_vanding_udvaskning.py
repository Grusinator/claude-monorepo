"""irrigation and catch crops in the plan and scenarios, nitrogen retention per field (V14, markplan)

Revision ID: 0028
Revises: 0027
Create Date: 2026-12-05
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0028"
down_revision: str | None = "0027"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "mark", sa.Column("kan_vandes", sa.Boolean(), nullable=False, server_default=sa.false())
    )
    op.add_column(
        "mark_version", sa.Column("vandes", sa.Boolean(), nullable=False, server_default=sa.false())
    )
    op.add_column("mark_version", sa.Column("vanding_mm", sa.Integer(), nullable=True))
    op.add_column(
        "mark_version",
        sa.Column("efterafgroede", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_check_constraint(
        "mark_version_vanding_mm",
        "mark_version",
        "vanding_mm IS NULL OR vanding_mm BETWEEN 0 AND 500",
    )
    op.add_column(
        "scenarie_mark",
        sa.Column("vandes", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "scenarie_mark",
        sa.Column("efterafgroede", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column("mark_fakta", sa.Column("retention_pct", sa.Numeric(5, 1), nullable=True))


def downgrade() -> None:
    op.drop_column("mark_fakta", "retention_pct")
    op.drop_column("scenarie_mark", "efterafgroede")
    op.drop_column("scenarie_mark", "vandes")
    op.drop_constraint("mark_version_vanding_mm", "mark_version")
    op.drop_column("mark_version", "efterafgroede")
    op.drop_column("mark_version", "vanding_mm")
    op.drop_column("mark_version", "vandes")
    op.drop_column("mark", "kan_vandes")
