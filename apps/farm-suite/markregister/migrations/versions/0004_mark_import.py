"""Uploaded field files waiting for confirmation.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-02
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "mark_import",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column(
            "bruger_id", sa.Integer, sa.ForeignKey("bruger.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column(
            "oprettet", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column("filnavn", sa.String(255), nullable=False),
        sa.Column("koordinatsystem", sa.String(200), nullable=False),
        sa.Column("felter", JSONB, nullable=False),
        sa.Column("features", JSONB, nullable=False),
    )
    op.create_index("ix_mark_import_bruger_id", "mark_import", ["bruger_id"])


def downgrade() -> None:
    op.drop_table("mark_import")
