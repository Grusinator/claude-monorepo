"""P10 part 2: the farm's own nitrogen response curves, fitted to measured points

Revision ID: 0043
Revises: 0042
Create Date: 2026-12-10
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0043"
down_revision: str | None = "0042"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ACTIVE = "nullif(current_setting('app.bedrift_id', true), '')::int"
OPEN = "current_setting('app.bedrift_id', true) IS NULL OR current_setting('app.bedrift_id', true) = ''"


def upgrade() -> None:
    op.create_table(
        "kvaelstofkurve",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("bedrift_id", sa.Integer(), sa.ForeignKey("bedrift.id"), nullable=False,
                  server_default=sa.text("aktuel_bedrift()"), index=True),
        sa.Column("profil", sa.String(40), nullable=False),
        sa.Column("form", sa.String(4), nullable=False),
        sa.Column("model", sa.String(30), nullable=False),
        sa.Column("y0", sa.Numeric(8, 3), nullable=False),
        sa.Column("ymax", sa.Numeric(8, 3), nullable=False),
        sa.Column("n_param", sa.Numeric(7, 1), nullable=False),
        sa.Column("r2", sa.Numeric(6, 4), nullable=True),
        sa.Column("punkter", JSONB(), server_default=sa.text("'[]'::jsonb"), nullable=False),
        sa.Column("note", sa.String(300), nullable=True),
        sa.Column("aendret", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.UniqueConstraint("bedrift_id", "profil", "form", name="kvaelstofkurve_en_pr_afgroede"),
        sa.CheckConstraint("form IN ('oeko', 'konv')", name="kvaelstofkurve_form"),
        sa.CheckConstraint(
            "model IN ('kvadratisk_plateau', 'mitscherlich', 'parabel')", name="kvaelstofkurve_model"
        ),
    )  # fmt: skip
    op.execute(
        "ALTER TABLE kvaelstofkurve ENABLE ROW LEVEL SECURITY; "
        "ALTER TABLE kvaelstofkurve FORCE ROW LEVEL SECURITY"
    )
    op.execute(
        f"CREATE POLICY kvaelstofkurve_egen ON kvaelstofkurve USING ({OPEN} OR bedrift_id = {ACTIVE})"
    )


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS kvaelstofkurve_egen ON kvaelstofkurve")
    op.drop_table("kvaelstofkurve")
