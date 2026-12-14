"""prices (V17): the price of a purchase on stock, buyers and sales prices per crop

Revision ID: 0025
Revises: 0024
Create Date: 2026-12-05
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0025"
down_revision: str | None = "0024"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ACTIVE = "nullif(current_setting('app.bedrift_id', true), '')::int"
OPEN = "current_setting('app.bedrift_id', true) IS NULL OR current_setting('app.bedrift_id', true) = ''"


def _farm() -> sa.Column:
    return sa.Column(
        "bedrift_id", sa.Integer(), sa.ForeignKey("bedrift.id"), nullable=False,
        server_default=sa.text("aktuel_bedrift()"),
    )  # fmt: skip


def _own(table: str) -> None:
    op.create_index(op.f(f"ix_{table}_bedrift_id"), table, ["bedrift_id"])
    op.execute(
        f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY; ALTER TABLE {table} FORCE ROW LEVEL SECURITY"
    )
    op.execute(f"CREATE POLICY {table}_egen ON {table} USING ({OPEN} OR bedrift_id = {ACTIVE})")


def upgrade() -> None:
    op.add_column("lagerpost", sa.Column("pris_kr", sa.Numeric(12, 2), nullable=True))
    op.create_check_constraint("lagerpost_pris", "lagerpost", "pris_kr IS NULL OR pris_kr >= 0")
    op.create_table(
        "aftager",
        sa.Column("id", sa.Integer(), primary_key=True),
        _farm(),
        sa.Column("navn", sa.String(200), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("oprettet", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.UniqueConstraint("bedrift_id", "navn", name="aftager_navn_en_gang"),
    )  # fmt: skip
    _own("aftager")
    op.create_table(
        "salgspris",
        sa.Column("id", sa.Integer(), primary_key=True),
        _farm(),
        sa.Column("afgroede_kode", sa.Integer(), sa.ForeignKey("afgroede.kode"), nullable=False),
        sa.Column("aftager_id", sa.Integer(), sa.ForeignKey("aftager.id", ondelete="SET NULL"), nullable=True),
        sa.Column("dato", sa.Date(), nullable=False),
        sa.Column("kr_pr_t", sa.Numeric(10, 2), nullable=False),
        sa.Column("form", sa.String(20), nullable=False, server_default="frit"),
        sa.Column("kvalitet", sa.String(200), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column(
            "registreret_af", sa.Integer(), sa.ForeignKey("bruger.id", ondelete="SET NULL"), nullable=True
        ),
        sa.Column("oprettet", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("kr_pr_t > 0", name="salgspris_positiv"),
        sa.CheckConstraint("form IN ('frit', 'kontrakt', 'tilbud')", name="salgspris_form_kendt"),
    )  # fmt: skip
    _own("salgspris")
    op.create_index(op.f("ix_salgspris_afgroede_kode"), "salgspris", ["afgroede_kode"])


def downgrade() -> None:
    for t in ("salgspris", "aftager"):
        op.execute(f"DROP POLICY IF EXISTS {t}_egen ON {t}")
        op.drop_table(t)
    op.drop_constraint("lagerpost_pris", "lagerpost")
    op.drop_column("lagerpost", "pris_kr")
