"""P10 part 4: the kg N per ha chosen for a field on the planning board

Revision ID: 0045
Revises: 0044
Create Date: 2026-12-10
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0045"
down_revision: str | None = "0044"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("mark_version", sa.Column("planlagt_n_kg_ha", sa.Numeric(5, 0), nullable=True))
    op.create_check_constraint(
        "mark_version_planlagt_n", "mark_version",
        "planlagt_n_kg_ha IS NULL OR planlagt_n_kg_ha BETWEEN 0 AND 600",
    )  # fmt: skip


def downgrade() -> None:
    op.drop_constraint("mark_version_planlagt_n", "mark_version")
    op.drop_column("mark_version", "planlagt_n_kg_ha")
