"""The crop plan per dyrkningsområde (PO 2026-12-13): irrigation, catch crop, kg N and the lock move
from the markgrænse (mark_version) to each of its areas, and scenarios hold a choice per area.
The markgrænse keeps whether it can be irrigated and the mm; its vandes/efterafgroede become a
summary (any area) kept by the code.

Revision ID: 0051
Revises: 0050
Create Date: 2026-12-13
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0051"
down_revision: str | None = "0050"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "dyrkningsomraade",
        sa.Column("vandes", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "dyrkningsomraade",
        sa.Column("efterafgroede", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "dyrkningsomraade", sa.Column("planlagt_n_kg_ha", sa.Numeric(5, 0), nullable=True)
    )
    op.add_column("dyrkningsomraade", sa.Column("laast", sa.Boolean(), nullable=True))
    op.create_check_constraint(
        "dyrkningsomraade_planlagt_n", "dyrkningsomraade",
        "planlagt_n_kg_ha IS NULL OR planlagt_n_kg_ha BETWEEN 0 AND 600",
    )  # fmt: skip
    op.execute(
        "UPDATE dyrkningsomraade o SET vandes = v.vandes, efterafgroede = v.efterafgroede,"
        " planlagt_n_kg_ha = v.planlagt_n_kg_ha, laast = v.laast"
        " FROM mark_version v WHERE o.mark_version_id = v.id"
    )
    # scenarios: one row per area of the field in the scenario's season
    op.add_column("scenarie_mark", sa.Column(
        "omraade_id", sa.Integer(), sa.ForeignKey("dyrkningsomraade.id", ondelete="CASCADE"), nullable=True))  # fmt: skip
    op.drop_constraint("scenarie_mark_pkey", "scenarie_mark", type_="primary")
    op.execute(
        "INSERT INTO scenarie_mark (scenarie_id, mark_id, omraade_id, afgroede_kode, vandes, efterafgroede)"
        " SELECT sm.scenarie_id, sm.mark_id, o.id, sm.afgroede_kode, sm.vandes, sm.efterafgroede"
        " FROM scenarie_mark sm JOIN scenarie s ON s.id = sm.scenarie_id"
        " JOIN mark_version v ON v.mark_id = sm.mark_id AND v.saeson = s.saeson"
        " JOIN dyrkningsomraade o ON o.mark_version_id = v.id"
        " WHERE sm.omraade_id IS NULL"
    )
    op.execute("DELETE FROM scenarie_mark WHERE omraade_id IS NULL")
    op.alter_column("scenarie_mark", "omraade_id", nullable=False)
    op.create_primary_key("scenarie_mark_pkey", "scenarie_mark", ["scenarie_id", "omraade_id"])


def downgrade() -> None:
    op.drop_constraint("scenarie_mark_pkey", "scenarie_mark", type_="primary")
    op.execute(
        "DELETE FROM scenarie_mark a USING scenarie_mark b WHERE a.scenarie_id = b.scenarie_id"
        " AND a.mark_id = b.mark_id AND a.omraade_id > b.omraade_id"
    )
    op.drop_column("scenarie_mark", "omraade_id")
    op.create_primary_key("scenarie_mark_pkey", "scenarie_mark", ["scenarie_id", "mark_id"])
    op.drop_constraint("dyrkningsomraade_planlagt_n", "dyrkningsomraade", type_="check")
    for c in ("laast", "planlagt_n_kg_ha", "efterafgroede", "vandes"):
        op.drop_column("dyrkningsomraade", c)
