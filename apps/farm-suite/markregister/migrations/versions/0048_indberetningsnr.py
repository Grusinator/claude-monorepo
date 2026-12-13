"""Markgrænse and dyrkningsområde (PO 2026-12-13): the reported field number (fællesskema, e.g.
5-0c) belongs to the cultivation area, not to the field boundary. Filled from area names that look
like reported numbers.

Revision ID: 0048
Revises: 0047
Create Date: 2026-12-13
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0048"
down_revision: str | None = "0047"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("dyrkningsomraade", sa.Column("indberetningsnr", sa.String(20), nullable=True))
    op.execute(
        "UPDATE dyrkningsomraade SET indberetningsnr = navn "
        "WHERE navn ~ '^[0-9]+-[0-9]+[a-z0-9]*$'"
    )


def downgrade() -> None:
    op.drop_column("dyrkningsomraade", "indberetningsnr")
