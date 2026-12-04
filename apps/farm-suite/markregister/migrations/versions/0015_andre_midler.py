"""other products (lime, compost, soil improvers): concentration, weight per unit, description

Revision ID: 0015
Revises: 0014
Create Date: 2026-12-04
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0015"
down_revision: str | None = "0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("input", sa.Column("koncentration_pct", sa.Numeric(5, 2), nullable=True))
    op.add_column("input", sa.Column("koncentration_af", sa.String(100), nullable=True))
    op.add_column("input", sa.Column("vaegt_kg_pr_enhed", sa.Numeric(10, 3), nullable=True))
    op.add_column("input", sa.Column("beskrivelse", sa.Text(), nullable=True))


def downgrade() -> None:
    for col in ("beskrivelse", "vaegt_kg_pr_enhed", "koncentration_af", "koncentration_pct"):
        op.drop_column("input", col)
