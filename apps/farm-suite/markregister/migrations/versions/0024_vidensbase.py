"""knowledge base (V11): sources (with licence) and trial yields, shared by all farms

Revision ID: 0024
Revises: 0023
Create Date: 2026-12-05
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0024"
down_revision: str | None = "0023"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "videns_kilde",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("noegle", sa.String(60), nullable=False, unique=True),
        sa.Column("navn", sa.String(300), nullable=False),
        sa.Column("url", sa.String(500), nullable=True),
        sa.Column("licens", sa.String(60), nullable=True),
        sa.Column("kommerciel_brug", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column(
            "hentet", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column("note", sa.Text(), nullable=True),
    )
    op.create_table(
        "forsoeg_udbytte",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "kilde_id",
            sa.Integer(),
            sa.ForeignKey("videns_kilde.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("ekstern_id", sa.String(60), nullable=False),
        sa.Column("afgroede_kode", sa.Integer(), sa.ForeignKey("afgroede.kode"), nullable=True),
        sa.Column("afgroede_tekst", sa.String(120), nullable=False),
        sa.Column("sort", sa.String(120), nullable=True),
        sa.Column("aar", sa.Integer(), nullable=False),
        sa.Column("sted", sa.String(120), nullable=True),
        sa.Column("dyrkningsform", sa.String(10), nullable=True),
        sa.Column("udbytte_t_ha", sa.Numeric(7, 2), nullable=False),
        sa.Column("vand_pct", sa.Numeric(5, 1), nullable=True),
        sa.Column("jord", sa.String(200), nullable=True),
        sa.UniqueConstraint("kilde_id", "ekstern_id", name="forsoeg_udbytte_en_gang"),
    )
    op.create_index(op.f("ix_forsoeg_udbytte_afgroede_kode"), "forsoeg_udbytte", ["afgroede_kode"])


def downgrade() -> None:
    op.drop_index(op.f("ix_forsoeg_udbytte_afgroede_kode"), table_name="forsoeg_udbytte")
    op.drop_table("forsoeg_udbytte")
    op.drop_table("videns_kilde")
