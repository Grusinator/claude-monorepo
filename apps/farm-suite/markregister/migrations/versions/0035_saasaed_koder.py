"""Seed with more codes, and seed for catch crops (U7)

Revision ID: 0035
Revises: 0034
Create Date: 2026-12-06
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0035"
down_revision: str | None = "0034"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "input",
        sa.Column(
            "andre_koder", postgresql.ARRAY(sa.Integer()), nullable=False, server_default="{}"
        ),
    )
    op.add_column(
        "input",
        sa.Column("er_efterafgroede", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    op.drop_column("input", "er_efterafgroede")
    op.drop_column("input", "andre_koder")
