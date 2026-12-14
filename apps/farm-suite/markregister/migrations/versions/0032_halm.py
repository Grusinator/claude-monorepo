"""harvest as an estimate (D5): straw in bales, tonnes and how it was measured

Revision ID: 0032
Revises: 0031
Create Date: 2026-12-05
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0032"
down_revision: str | None = "0031"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("aktivitet_hoest", sa.Column("halm_baller", sa.Integer(), nullable=True))
    op.add_column("aktivitet_hoest", sa.Column("halm_t_balle", sa.Numeric(6, 3), nullable=True))
    op.add_column("aktivitet_hoest", sa.Column("halm_t", sa.Numeric(10, 2), nullable=True))
    op.add_column("aktivitet_hoest", sa.Column("halm_metode", sa.String(10), nullable=True))
    op.create_check_constraint(
        "hoest_halm_metode_kendt",
        "aktivitet_hoest",
        "halm_metode IS NULL OR halm_metode IN ('skoen', 'laes', 'vejet')",
    )


def downgrade() -> None:
    op.drop_constraint("hoest_halm_metode_kendt", "aktivitet_hoest", type_="check")
    for c in ("halm_metode", "halm_t", "halm_t_balle", "halm_baller"):
        op.drop_column("aktivitet_hoest", c)
