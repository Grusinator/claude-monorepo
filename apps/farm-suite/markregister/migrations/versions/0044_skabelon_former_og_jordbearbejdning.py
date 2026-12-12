"""P10 part 3: regenerative templates and the kind of tillage

Revision ID: 0044
Revises: 0043
Create Date: 2026-12-10
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0044"
down_revision: str | None = "0043"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

KINDS = "('ploejning', 'harvning', 'stubbearbejdning', 'grubning', 'fraesning', 'direkte')"


def upgrade() -> None:
    op.add_column(
        "skabelon",
        sa.Column("regenerativ", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )
    op.add_column("skabelon_trin", sa.Column("art", sa.String(20), nullable=True))
    op.create_check_constraint(
        "skabelon_trin_art_kendt", "skabelon_trin", f"art IS NULL OR art IN {KINDS}"
    )
    # done tillage is protected by a trigger against UPDATE; a new nullable column is no update
    op.add_column("aktivitet_jordbearbejdning", sa.Column("art", sa.String(20), nullable=True))
    op.create_check_constraint(
        "jordbearbejdning_art_kendt", "aktivitet_jordbearbejdning", f"art IS NULL OR art IN {KINDS}"
    )


def downgrade() -> None:
    op.drop_constraint("jordbearbejdning_art_kendt", "aktivitet_jordbearbejdning")
    op.drop_column("aktivitet_jordbearbejdning", "art")
    op.drop_constraint("skabelon_trin_art_kendt", "skabelon_trin")
    op.drop_column("skabelon_trin", "art")
    op.drop_column("skabelon", "regenerativ")
