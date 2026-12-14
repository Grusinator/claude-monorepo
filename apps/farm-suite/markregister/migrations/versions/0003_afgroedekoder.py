"""Crop codes: more groups and the columns from SGAV's list.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-02
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD = ("korn", "baelgsaed", "olie", "graes", "groentsager", "efterafgroede", "brak", "andet")
NEW = (
    "korn",
    "baelgsaed",
    "olie",
    "graes",
    "groentsager",
    "kartofler",
    "roer",
    "efterafgroede",
    "brak",
    "frugt_baer",
    "skov",
    "natur",
    "andet",
)
COLUMNS = (
    ("sektion", sa.String(100)),
    ("kategori", sa.String(100)),
    ("omdrift", sa.Boolean()),
    ("grundbetaling", sa.Boolean()),
    ("landbrugsareal", sa.Boolean()),
    ("kilde", sa.String(50)),
)


def _groups(groups) -> str:
    return "gruppe IN (" + ", ".join(f"'{g}'" for g in groups) + ")"


def upgrade() -> None:
    op.drop_constraint("afgroede_gruppe_kendt", "afgroede", type_="check")
    op.create_check_constraint("afgroede_gruppe_kendt", "afgroede", _groups(NEW))
    for name, type_ in COLUMNS:
        op.add_column("afgroede", sa.Column(name, type_))


def downgrade() -> None:
    for name, _ in COLUMNS:
        op.drop_column("afgroede", name)
    op.execute("UPDATE afgroede SET gruppe = 'andet' WHERE " + "NOT " + _groups(OLD))
    op.drop_constraint("afgroede_gruppe_kendt", "afgroede", type_="check")
    op.create_check_constraint("afgroede_gruppe_kendt", "afgroede", _groups(OLD))
