"""Catch crop as text (not in SGAV's crop code list), and when a crop choice changed.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-02
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("afgroedevalg", sa.Column("efterafgroede", sa.String(100)))
    op.execute(
        "UPDATE afgroedevalg v SET efterafgroede = a.navn FROM afgroede a "
        "WHERE v.efterafgroede_kode = a.kode"
    )
    op.drop_column("afgroedevalg", "efterafgroede_kode")
    op.add_column(
        "afgroedevalg",
        sa.Column("aendret", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )


def downgrade() -> None:
    op.drop_column("afgroedevalg", "aendret")
    op.add_column(
        "afgroedevalg", sa.Column("efterafgroede_kode", sa.Integer, sa.ForeignKey("afgroede.kode"))
    )
    op.drop_column("afgroedevalg", "efterafgroede")
