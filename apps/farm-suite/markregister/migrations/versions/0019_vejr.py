"""weather (V5): daily values per DMI station (shared by all farms), and each farm's stations

Revision ID: 0019
Revises: 0018
Create Date: 2026-12-05
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0019"
down_revision: str | None = "0018"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "vejr_doegn",
        sa.Column("station_id", sa.String(10), primary_key=True),
        sa.Column("dato", sa.Date(), primary_key=True),
        sa.Column("parameter", sa.String(40), primary_key=True),
        sa.Column("vaerdi", sa.Numeric(8, 2), nullable=False),
        sa.Column(
            "hentet", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
    )
    op.add_column("bedrift", sa.Column("vejr_station_nedboer", sa.String(10), nullable=True))
    op.add_column("bedrift", sa.Column("vejr_station_temp", sa.String(10), nullable=True))


def downgrade() -> None:
    op.drop_column("bedrift", "vejr_station_temp")
    op.drop_column("bedrift", "vejr_station_nedboer")
    op.drop_table("vejr_doegn")
