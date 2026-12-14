"""Manure has a kind (P15, PO 2026-12-14): its utilisation is the requirement for the kind in
Antagelser unless the type has its own.

Revision ID: 0054
Revises: 0053
Create Date: 2026-12-14
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0054"
down_revision: str | None = "0053"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

KINDS = (
    "svinegylle", "kvaeggylle", "fjerkraegylle", "pelsdyrgylle", "dybstroelse", "fjerkrae",
    "kvaeg_direkte", "svin_direkte", "fjerkrae_direkte", "anden_direkte", "heste", "ajle",
    "fiber", "afgasset", "biokul", "anden",
)  # fmt: skip


def upgrade() -> None:
    op.add_column("input", sa.Column("husdyr_art", sa.String(30), nullable=True))
    listed = ", ".join(f"'{k}'" for k in KINDS)
    op.create_check_constraint("input_husdyr_art_kendt", "input", f"husdyr_art IN ({listed})")
    op.create_check_constraint(
        "input_husdyr_art_kun_husdyr", "input", "husdyr_art IS NULL OR type = 'husdyrgoedning'"
    )


def downgrade() -> None:
    op.drop_constraint("input_husdyr_art_kun_husdyr", "input")
    op.drop_constraint("input_husdyr_art_kendt", "input")
    op.drop_column("input", "husdyr_art")
