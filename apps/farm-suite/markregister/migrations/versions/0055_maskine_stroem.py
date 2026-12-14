"""An irrigator uses electricity (P16, PO 2026-12-14): its power and the water it gives an hour
give kWh per m3 for the cost of irrigating.

Revision ID: 0055
Revises: 0054
Create Date: 2026-12-14
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0055"
down_revision: str | None = "0054"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("maskine", sa.Column("effekt_kw", sa.Numeric(6, 1), nullable=True))
    op.add_column("maskine", sa.Column("vand_m3_t", sa.Numeric(6, 1), nullable=True))
    op.create_check_constraint(
        "maskine_effekt", "maskine", "effekt_kw IS NULL OR effekt_kw BETWEEN 0 AND 2000"
    )
    op.create_check_constraint(
        "maskine_vand", "maskine", "vand_m3_t IS NULL OR vand_m3_t BETWEEN 0.1 AND 2000"
    )


def downgrade() -> None:
    op.drop_constraint("maskine_vand", "maskine")
    op.drop_constraint("maskine_effekt", "maskine")
    op.drop_column("maskine", "vand_m3_t")
    op.drop_column("maskine", "effekt_kw")
