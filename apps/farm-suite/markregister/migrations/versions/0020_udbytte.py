"""yields (V6): older yields typed in per field and year, and the national statistics to compare with

Revision ID: 0020
Revises: 0019
Create Date: 2026-12-05
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0020"
down_revision: str | None = "0019"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ACTIVE = "nullif(current_setting('app.bedrift_id', true), '')::int"
OPEN = "current_setting('app.bedrift_id', true) IS NULL OR current_setting('app.bedrift_id', true) = ''"


def upgrade() -> None:
    op.create_table(
        "udbytte",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("bedrift_id", sa.Integer(), sa.ForeignKey("bedrift.id"), nullable=False,
                  server_default=sa.text("aktuel_bedrift()")),
        sa.Column("mark_id", sa.Integer(), sa.ForeignKey("mark.id"), nullable=False),
        sa.Column("aar", sa.Integer(), nullable=False),
        sa.Column("afgroede_kode", sa.Integer(), sa.ForeignKey("afgroede.kode"), nullable=False),
        sa.Column("t_ha", sa.Numeric(6, 2), nullable=False),
        sa.Column("vand_pct", sa.Numeric(4, 1), nullable=True),
        sa.Column("metode", sa.String(10), nullable=False, server_default="skoen"),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("registreret_af", sa.Integer(), sa.ForeignKey("bruger.id", ondelete="SET NULL"), nullable=True),
        sa.Column("oprettet", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.UniqueConstraint("mark_id", "aar", "afgroede_kode", name="udbytte_en_pr_aar"),
        sa.CheckConstraint("t_ha > 0 AND t_ha < 200", name="udbytte_t_ha"),
    )  # fmt: skip
    op.create_index(op.f("ix_udbytte_bedrift_id"), "udbytte", ["bedrift_id"])
    op.execute(
        "ALTER TABLE udbytte ENABLE ROW LEVEL SECURITY; ALTER TABLE udbytte FORCE ROW LEVEL SECURITY"
    )
    op.execute(f"CREATE POLICY udbytte_egen ON udbytte USING ({OPEN} OR bedrift_id = {ACTIVE})")
    op.create_table(
        "statistik_udbytte",
        sa.Column("kilde", sa.String(20), primary_key=True),  # e.g. DST HST77
        sa.Column("omraade", sa.String(100), primary_key=True),
        sa.Column("afgroede", sa.String(100), primary_key=True),
        sa.Column("aar", sa.Integer(), primary_key=True),
        sa.Column("hkg_ha", sa.Numeric(6, 1), nullable=False),
        sa.Column(
            "hentet", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
    )
    op.add_column("bedrift", sa.Column("statistik_omraade", sa.String(100), nullable=True))


def downgrade() -> None:
    op.drop_column("bedrift", "statistik_omraade")
    op.drop_table("statistik_udbytte")
    op.execute("DROP POLICY IF EXISTS udbytte_egen ON udbytte")
    op.drop_index(op.f("ix_udbytte_bedrift_id"), table_name="udbytte")
    op.drop_table("udbytte")
