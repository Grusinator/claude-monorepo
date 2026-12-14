"""Mixtures as a proxy on the stock (P14, PO 2026-12-13): each part's share of the weight, set when
the mixture is saved, so using the mixture draws its parts from the stock.

Revision ID: 0053
Revises: 0052
Create Date: 2026-12-13
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0053"
down_revision: str | None = "0052"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("blanding_del", sa.Column("vaegt_pct", sa.Numeric(6, 3), nullable=True))


def downgrade() -> None:
    op.drop_column("blanding_del", "vaegt_pct")
