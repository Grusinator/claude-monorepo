"""Satellite pictures in colour (V7b): true and false colour per day as their own source, `rgb`

Four 8-bit bands per pixel (blue, green, red, near infrared), 0 = no data.

Revision ID: 0040
Revises: 0039
Create Date: 2026-12-09
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0040"
down_revision: str | None = "0039"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column("satellit_billede", "kilde", type_=sa.String(3), existing_nullable=False)
    op.drop_constraint("satellit_billede_kilde", "satellit_billede", type_="check")
    op.create_check_constraint(
        "satellit_billede_kilde", "satellit_billede", "kilde IN ('s2', 's1', 'rgb')"
    )


def downgrade() -> None:
    op.execute("DELETE FROM satellit_billede WHERE kilde = 'rgb'")
    op.drop_constraint("satellit_billede_kilde", "satellit_billede", type_="check")
    op.create_check_constraint(
        "satellit_billede_kilde", "satellit_billede", "kilde IN ('s2', 's1')"
    )
    op.alter_column("satellit_billede", "kilde", type_=sa.String(2), existing_nullable=False)
