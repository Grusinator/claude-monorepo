"""machine cost (V17): kr per hour for a pass with the implement, tractor and diesel included

Revision ID: 0031
Revises: 0030
Create Date: 2026-12-05
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0031"
down_revision: str | None = "0030"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("maskine", sa.Column("pris_kr_time", sa.Numeric(7, 0), nullable=True))
    op.create_check_constraint(
        "maskine_pris", "maskine", "pris_kr_time IS NULL OR pris_kr_time BETWEEN 0 AND 100000"
    )


def downgrade() -> None:
    op.drop_constraint("maskine_pris", "maskine", type_="check")
    op.drop_column("maskine", "pris_kr_time")
