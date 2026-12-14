"""The irrigation plan (P17, PO 2026-12-14): planned irrigation passes it made, the date it last
gave each, and its last move, so a recomputation only moves its own passes and "I dag" can say so.

Revision ID: 0056
Revises: 0055
Create Date: 2026-12-14
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0056"
down_revision: str | None = "0055"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("aktivitet", sa.Column("vandingsplan_dato", sa.Date(), nullable=True))
    op.add_column("aktivitet", sa.Column("vandingsplan_fra", sa.Date(), nullable=True))
    op.add_column(
        "aktivitet", sa.Column("vandingsplan_flyttet", sa.DateTime(timezone=True), nullable=True)
    )


def downgrade() -> None:
    op.drop_column("aktivitet", "vandingsplan_flyttet")
    op.drop_column("aktivitet", "vandingsplan_fra")
    op.drop_column("aktivitet", "vandingsplan_dato")
