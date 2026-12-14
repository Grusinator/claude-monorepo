"""fertiliser types with sulphur and N utilisation, manure as its own type, stock

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-03
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0013"
down_revision: str | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD = ("froe", "goedning", "kalk", "middel", "andet")
NEW = ("froe", "goedning", "husdyrgoedning", "kalk", "middel", "andet")


def _in(values) -> str:
    return "type IN (" + ", ".join(f"'{v}'" for v in values) + ")"


def upgrade() -> None:
    op.add_column("input", sa.Column("s_pct", sa.Numeric(5, 2), nullable=True))
    op.add_column("input", sa.Column("udnyttelse_pct", sa.Numeric(5, 1), nullable=True))
    op.drop_constraint("input_type_kendt", "input", type_="check")
    op.create_check_constraint("input_type_kendt", "input", _in(NEW))
    op.create_table(
        "lagerpost",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("input_id", sa.Integer(), sa.ForeignKey("input.id"), nullable=False),
        sa.Column("dato", sa.Date(), nullable=False),
        sa.Column("art", sa.String(20), nullable=False),
        sa.Column("maengde", sa.Numeric(12, 3), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column(
            "registreret_af",
            sa.Integer(),
            sa.ForeignKey("bruger.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "oprettet", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.CheckConstraint(
            "art IN ('koeb', 'produceret', 'optaelling', 'andet')", name="lagerpost_art_kendt"
        ),
    )
    op.create_index(op.f("ix_lagerpost_input_id"), "lagerpost", ["input_id"])


def downgrade() -> None:
    op.drop_index(op.f("ix_lagerpost_input_id"), table_name="lagerpost")
    op.drop_table("lagerpost")
    op.execute("UPDATE input SET type = 'goedning' WHERE type = 'husdyrgoedning'")
    op.drop_constraint("input_type_kendt", "input", type_="check")
    op.create_check_constraint("input_type_kendt", "input", _in(OLD))
    op.drop_column("input", "udnyttelse_pct")
    op.drop_column("input", "s_pct")
