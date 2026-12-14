"""invitations to a farm (F3): a link that can be used once, before it expires

Revision ID: 0022
Revises: 0021
Create Date: 2026-12-05
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0022"
down_revision: str | None = "0021"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "invitation",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column(
            "bedrift_id",
            sa.Integer(),
            sa.ForeignKey("bedrift.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("email", sa.String(254), nullable=False),
        sa.Column("rolle", sa.String(20), nullable=False),
        sa.Column("udloeber", sa.DateTime(timezone=True), nullable=False),
        sa.Column("brugt", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "oprettet_af",
            sa.Integer(),
            sa.ForeignKey("bruger.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "oprettet", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.CheckConstraint(
            "rolle IN ('ejer', 'medarbejder', 'konsulent')", name="invitation_rolle_kendt"
        ),
    )


def downgrade() -> None:
    op.drop_table("invitation")
