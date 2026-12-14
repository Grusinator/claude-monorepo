"""Several photos per note, a topic, and the phone's id so a note sent twice is one note (D9)

The one photo a note could have moves to the new table.

Revision ID: 0038
Revises: 0037
Create Date: 2026-12-08
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0038"
down_revision: str | None = "0037"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OPEN = "current_setting('app.bedrift_id', true) IS NULL OR current_setting('app.bedrift_id', true) = ''"
TOPICS = "emne IN ('ukrudt', 'sygdom', 'skadedyr', 'vand', 'andet')"


def upgrade() -> None:
    op.add_column("notat", sa.Column("emne", sa.String(20), nullable=True))
    op.add_column("notat", sa.Column("klient_uuid", sa.Uuid(), nullable=True))
    op.create_check_constraint("notat_emne_kendt", "notat", TOPICS)
    op.create_unique_constraint("notat_sendt_en_gang", "notat", ["bedrift_id", "klient_uuid"])
    op.create_table(
        "notat_foto",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("notat_id", sa.Integer(), sa.ForeignKey("notat.id", ondelete="CASCADE"), nullable=False),
        sa.Column("klient_uuid", sa.Uuid(), nullable=True),
        sa.Column("billede", sa.LargeBinary(), nullable=False),
        sa.UniqueConstraint("notat_id", "klient_uuid", name="notat_foto_sendt_en_gang"),
    )  # fmt: skip
    op.create_index(op.f("ix_notat_foto_notat_id"), "notat_foto", ["notat_id"])
    op.execute(
        "INSERT INTO notat_foto (notat_id, billede) "
        "SELECT id, foto FROM notat WHERE foto IS NOT NULL ORDER BY id"
    )
    op.drop_column("notat", "foto")
    op.execute(
        "ALTER TABLE notat_foto ENABLE ROW LEVEL SECURITY; "
        "ALTER TABLE notat_foto FORCE ROW LEVEL SECURITY"
    )
    op.execute(
        f"CREATE POLICY notat_foto_egen ON notat_foto USING ({OPEN} OR "
        "EXISTS (SELECT 1 FROM notat n WHERE n.id = notat_foto.notat_id))"
    )


def downgrade() -> None:
    """Keeps only the first photo of each note: the old table has room for one."""
    op.add_column("notat", sa.Column("foto", sa.LargeBinary(), nullable=True))
    op.execute(
        "UPDATE notat SET foto = (SELECT billede FROM notat_foto f WHERE f.notat_id = notat.id "
        "ORDER BY f.id LIMIT 1)"
    )
    op.execute("DROP POLICY IF EXISTS notat_foto_egen ON notat_foto")
    op.drop_table("notat_foto")
    op.drop_constraint("notat_sendt_en_gang", "notat", type_="unique")
    op.drop_constraint("notat_emne_kendt", "notat", type_="check")
    op.drop_column("notat", "klient_uuid")
    op.drop_column("notat", "emne")
