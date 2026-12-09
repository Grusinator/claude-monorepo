"""Pl@ntNet's guesses for a note's photos (D10)

Revision ID: 0041
Revises: 0040
Create Date: 2026-12-09
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0041"
down_revision: str | None = "0040"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OPEN = "current_setting('app.bedrift_id', true) IS NULL OR current_setting('app.bedrift_id', true) = ''"


def upgrade() -> None:
    op.create_table(
        "notat_artsbud",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("notat_id", sa.Integer(), sa.ForeignKey("notat.id", ondelete="CASCADE"), nullable=False),
        sa.Column("nr", sa.Integer(), nullable=False),
        sa.Column("latin", sa.String(200), nullable=False),
        sa.Column("dansk", sa.String(200), nullable=True),
        sa.Column("procent", sa.Integer(), nullable=False),
        sa.Column("hentet", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.UniqueConstraint("notat_id", "nr", name="notat_artsbud_nr"),
    )  # fmt: skip
    op.create_index(op.f("ix_notat_artsbud_notat_id"), "notat_artsbud", ["notat_id"])
    op.execute(
        "ALTER TABLE notat_artsbud ENABLE ROW LEVEL SECURITY; "
        "ALTER TABLE notat_artsbud FORCE ROW LEVEL SECURITY"
    )
    op.execute(
        f"CREATE POLICY notat_artsbud_egen ON notat_artsbud USING ({OPEN} OR "
        "EXISTS (SELECT 1 FROM notat n WHERE n.id = notat_artsbud.notat_id))"
    )


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS notat_artsbud_egen ON notat_artsbud")
    op.drop_index(op.f("ix_notat_artsbud_notat_id"), table_name="notat_artsbud")
    op.drop_table("notat_artsbud")
