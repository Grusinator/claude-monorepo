"""Standard machines (S1): a kind for irrigation machines, and which standard a machine came from

Revision ID: 0036
Revises: 0035
Create Date: 2026-12-07
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0036"
down_revision: str | None = "0035"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD = (
    "traktor", "plov", "grubber", "harve", "tallerkenharve", "rotorharve", "fraeser", "tromle",
    "strigle", "radrenser", "saamaskine", "goedningsspreder", "gyllevogn", "sproejte",
    "mejetaersker", "presser", "andet",
)  # fmt: skip
NEW = (*OLD, "vandingsmaskine")


def _kinds(kinds) -> None:
    op.drop_constraint("maskine_kategori_kendt", "maskine", type_="check")
    op.create_check_constraint(
        "maskine_kategori_kendt",
        "maskine",
        "kategori IN (" + ", ".join(f"'{k}'" for k in kinds) + ")",
    )


def upgrade() -> None:
    _kinds(NEW)
    op.add_column("maskine", sa.Column("standard", sa.String(40), nullable=True))


def downgrade() -> None:
    op.drop_column("maskine", "standard")
    op.execute("UPDATE maskine SET kategori = 'andet' WHERE kategori = 'vandingsmaskine'")
    _kinds(OLD)
