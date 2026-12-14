"""Templates with a crop's work steps (S2), the period of a planned pass, and planned irrigation

Revision ID: 0037
Revises: 0036
Create Date: 2026-12-07
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0037"
down_revision: str | None = "0036"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ACTIVE = "nullif(current_setting('app.bedrift_id', true), '')::int"
OPEN = "current_setting('app.bedrift_id', true) IS NULL OR current_setting('app.bedrift_id', true) = ''"
OLD = (
    "jordbearbejdning", "saaning", "goedskning", "kalkning", "radrensning", "ukrudtsharvning",
    "valsning", "sproejtning", "slaet", "hoest", "andet",
)  # fmt: skip
NEW = (*OLD, "vanding")


def _in(column: str, values) -> str:
    return f"{column} IN (" + ", ".join(f"'{v}'" for v in values) + ")"


def _types(values) -> None:
    op.drop_constraint("aktivitet_type_kendt", "aktivitet", type_="check")
    op.create_check_constraint("aktivitet_type_kendt", "aktivitet", _in("type", values))


def _rls(table: str, using: str) -> None:
    op.execute(
        f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY; ALTER TABLE {table} FORCE ROW LEVEL SECURITY"
    )
    op.execute(f"CREATE POLICY {table}_egen ON {table} USING ({OPEN} OR {using})")


def upgrade() -> None:
    _types(NEW)
    op.add_column("aktivitet", sa.Column("dato_til", sa.Date(), nullable=True))
    op.create_check_constraint(
        "aktivitet_periode",
        "aktivitet",
        "dato_til IS NULL OR (status = 'planlagt' AND dato_til >= dato)",
    )
    op.create_table(
        "skabelon",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "bedrift_id", sa.Integer(), sa.ForeignKey("bedrift.id"), nullable=False,
            server_default=sa.text("aktuel_bedrift()"),
        ),
        sa.Column("navn", sa.String(100), nullable=False),
        sa.Column("afgroede_kode", sa.Integer(), sa.ForeignKey("afgroede.kode"), nullable=False),
        sa.Column("dyrkningsform", sa.String(20), nullable=False),
        sa.Column("note", sa.String(500), nullable=True),
        sa.Column("oprettet", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            _in("dyrkningsform", ("oekologisk", "konventionel")), name="skabelon_dyrkningsform_kendt"
        ),
        sa.UniqueConstraint("bedrift_id", "navn", name="skabelon_et_navn"),
    )  # fmt: skip
    op.create_index(op.f("ix_skabelon_bedrift_id"), "skabelon", ["bedrift_id"])
    _rls("skabelon", f"bedrift_id = {ACTIVE}")
    op.create_table(
        "skabelon_trin",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "skabelon_id", sa.Integer(), sa.ForeignKey("skabelon.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("type", sa.String(30), nullable=False),
        sa.Column("fra_dag", sa.Integer(), nullable=False),
        sa.Column("fra_maaned", sa.Integer(), nullable=False),
        sa.Column("til_dag", sa.Integer(), nullable=False),
        sa.Column("til_maaned", sa.Integer(), nullable=False),
        sa.Column("aar_foer", sa.Boolean(), nullable=False),
        sa.Column("maskintype", sa.String(30), nullable=True),
        sa.Column("maskine_id", sa.Integer(), sa.ForeignKey("maskine.id", ondelete="SET NULL"), nullable=True),
        sa.Column("input_id", sa.Integer(), sa.ForeignKey("input.id", ondelete="SET NULL"), nullable=True),
        sa.Column("dosis_pr_ha", sa.Numeric(12, 3), nullable=True),
        sa.Column("note", sa.String(200), nullable=True),
        sa.CheckConstraint(_in("type", NEW), name="skabelon_trin_type_kendt"),
    )  # fmt: skip
    op.create_index(op.f("ix_skabelon_trin_skabelon_id"), "skabelon_trin", ["skabelon_id"])
    _rls(
        "skabelon_trin",
        "EXISTS (SELECT 1 FROM skabelon p WHERE p.id = skabelon_trin.skabelon_id)",
    )


def downgrade() -> None:
    for t in ("skabelon_trin", "skabelon"):
        op.execute(f"DROP POLICY IF EXISTS {t}_egen ON {t}")
        op.drop_table(t)
    op.drop_constraint("aktivitet_periode", "aktivitet", type_="check")
    op.drop_column("aktivitet", "dato_til")
    _types(OLD)  # refuses while there is irrigation work: done work cannot be rewritten
