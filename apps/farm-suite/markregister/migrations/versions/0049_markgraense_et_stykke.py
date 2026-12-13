"""A markgrænse is one connected piece (PO 2026-12-13): the database refuses a field version
whose boundary has more than one polygon, whichever code path writes it. Pieces less than 1 m
apart are joined by the app (markform.clean) before they are stored.

Revision ID: 0049
Revises: 0048
Create Date: 2026-12-13
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0049"
down_revision: str | None = "0048"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_check_constraint(
        "mark_version_et_stykke", "mark_version", "ST_NumGeometries(geometri) = 1"
    )


def downgrade() -> None:
    op.drop_constraint("mark_version_et_stykke", "mark_version", type_="check")
