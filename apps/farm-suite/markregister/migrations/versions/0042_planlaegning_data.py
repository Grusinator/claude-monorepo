"""P10 part 1: the farm's farming forms, a field's lock for the optimiser, machines' effective
capacity, diesel and contractor price

Revision ID: 0042
Revises: 0041
Create Date: 2026-12-10
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0042"
down_revision: str | None = "0041"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "bedrift",
        sa.Column("dyrkningsformer", postgresql.ARRAY(sa.String(20)),
                  server_default=sa.text("'{konventionel}'"), nullable=False),
    )  # fmt: skip
    op.add_column("mark_version", sa.Column("laast", sa.Boolean(), nullable=True))
    op.add_column("maskine", sa.Column("kapacitet_ha_t", sa.Numeric(6, 2), nullable=True))
    op.add_column("maskine", sa.Column("diesel_l_t", sa.Numeric(5, 1), nullable=True))
    op.add_column("maskine", sa.Column("maskinstation_kr_ha", sa.Numeric(7, 0), nullable=True))
    op.create_check_constraint(
        "maskine_kapacitet",
        "maskine",
        "kapacitet_ha_t IS NULL OR kapacitet_ha_t BETWEEN 0.01 AND 100",
    )
    op.create_check_constraint(
        "maskine_diesel", "maskine", "diesel_l_t IS NULL OR diesel_l_t BETWEEN 0 AND 200"
    )
    op.create_check_constraint(
        "maskine_maskinstation",
        "maskine",
        "maskinstation_kr_ha IS NULL OR maskinstation_kr_ha BETWEEN 0 AND 100000",
    )
    op.create_check_constraint(
        "bedrift_dyrkningsformer_kendte",
        "bedrift",
        "dyrkningsformer <@ ARRAY['oekologisk','konventionel','regenerativ']::varchar[]",
    )


def downgrade() -> None:
    op.drop_constraint("bedrift_dyrkningsformer_kendte", "bedrift")
    op.drop_constraint("maskine_maskinstation", "maskine")
    op.drop_constraint("maskine_diesel", "maskine")
    op.drop_constraint("maskine_kapacitet", "maskine")
    op.drop_column("maskine", "maskinstation_kr_ha")
    op.drop_column("maskine", "diesel_l_t")
    op.drop_column("maskine", "kapacitet_ha_t")
    op.drop_column("mark_version", "laast")
    op.drop_column("bedrift", "dyrkningsformer")
