"""public crop prices (V18): Danmarks Statistik's monthly sales prices, shared by all farms

Revision ID: 0026
Revises: 0025
Create Date: 2026-12-05
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0026"
down_revision: str | None = "0025"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "statistik_pris",
        sa.Column("kilde", sa.String(20), primary_key=True),
        sa.Column("produkt", sa.String(100), primary_key=True),
        sa.Column("dyrkningsform", sa.String(10), primary_key=True),
        sa.Column("maaned", sa.Date(), primary_key=True),
        sa.Column("kr_pr_t", sa.Numeric(10, 2), nullable=False),
        sa.Column("hentet", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )  # fmt: skip


def downgrade() -> None:
    op.drop_table("statistik_pris")
