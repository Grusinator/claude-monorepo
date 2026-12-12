"""the rest of a pass that was only partly done (D6): a planned pass that points to the done one

Revision ID: 0034
Revises: 0033
Create Date: 2026-12-05
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0034"
down_revision: str | None = "0033"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "aktivitet",
        sa.Column("rest_af_id", sa.Integer(), sa.ForeignKey("aktivitet.id"), nullable=True),
    )
    op.create_index("ix_aktivitet_rest_af_id", "aktivitet", ["rest_af_id"])


def downgrade() -> None:
    op.drop_index("ix_aktivitet_rest_af_id", table_name="aktivitet")
    op.drop_column("aktivitet", "rest_af_id")
