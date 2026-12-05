"""scenarios (V19): a choice of crop per field for a season, compared with the plan

Revision ID: 0027
Revises: 0026
Create Date: 2026-12-05
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0027"
down_revision: str | None = "0026"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ACTIVE = "nullif(current_setting('app.bedrift_id', true), '')::int"
OPEN = "current_setting('app.bedrift_id', true) IS NULL OR current_setting('app.bedrift_id', true) = ''"


def _rls(table: str, using: str) -> None:
    op.execute(
        f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY; ALTER TABLE {table} FORCE ROW LEVEL SECURITY"
    )
    op.execute(f"CREATE POLICY {table}_egen ON {table} USING ({OPEN} OR {using})")


def upgrade() -> None:
    op.create_table(
        "scenarie",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "bedrift_id", sa.Integer(), sa.ForeignKey("bedrift.id"), nullable=False,
            server_default=sa.text("aktuel_bedrift()"),
        ),
        sa.Column("saeson", sa.Integer(), nullable=False),
        sa.Column("navn", sa.String(200), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("oprettet", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )  # fmt: skip
    op.create_index(op.f("ix_scenarie_bedrift_id"), "scenarie", ["bedrift_id"])
    _rls("scenarie", f"bedrift_id = {ACTIVE}")
    op.create_table(
        "scenarie_mark",
        sa.Column(
            "scenarie_id", sa.Integer(), sa.ForeignKey("scenarie.id", ondelete="CASCADE"), primary_key=True
        ),
        sa.Column("mark_id", sa.Integer(), sa.ForeignKey("mark.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("afgroede_kode", sa.Integer(), sa.ForeignKey("afgroede.kode"), nullable=True),
    )  # fmt: skip
    _rls(
        "scenarie_mark",
        "EXISTS (SELECT 1 FROM scenarie p WHERE p.id = scenarie_mark.scenarie_id)",
    )


def downgrade() -> None:
    for t in ("scenarie_mark", "scenarie"):
        op.execute(f"DROP POLICY IF EXISTS {t}_egen ON {t}")
        op.drop_table(t)
