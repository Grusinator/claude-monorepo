"""seasons and cultivation areas (P1, P2)

Renames year to season (harvest year) and sub-area (delareal) to cultivation area (dyrkningsomraade),
and adds dyrket. Only renames: ids and data are kept.

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-02
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# (kind, table, old, new). Applied in order on upgrade, in reverse on downgrade.
RENAMES = [
    ("column", "mark_version", "aar", "saeson"),
    (
        "constraint",
        "mark_version",
        "mark_version_mark_id_aar_key",
        "mark_version_mark_id_saeson_key",
    ),
    ("constraint", "mark_version", "mark_version_aar_rimeligt", "mark_version_saeson_rimeligt"),
    ("table", None, "delareal", "dyrkningsomraade"),
    ("constraint", "dyrkningsomraade", "delareal_pkey", "dyrkningsomraade_pkey"),
    (
        "constraint",
        "dyrkningsomraade",
        "delareal_mark_version_id_navn_key",
        "dyrkningsomraade_mark_version_id_navn_key",
    ),
    (
        "constraint",
        "dyrkningsomraade",
        "delareal_geometri_gyldig",
        "dyrkningsomraade_geometri_gyldig",
    ),
    (
        "constraint",
        "dyrkningsomraade",
        "delareal_mark_version_id_fkey",
        "dyrkningsomraade_mark_version_id_fkey",
    ),
    ("index", None, "ix_delareal_geometri", "ix_dyrkningsomraade_geometri"),
    ("sequence", None, "delareal_id_seq", "dyrkningsomraade_id_seq"),
    ("column", "afgroedevalg", "delareal_id", "omraade_id"),
    ("constraint", "afgroedevalg", "afgroedevalg_delareal_id_key", "afgroedevalg_omraade_id_key"),
    ("constraint", "afgroedevalg", "afgroedevalg_delareal_id_fkey", "afgroedevalg_omraade_id_fkey"),
    ("column", "aktivitet", "aar", "saeson"),
    ("index", None, "ix_aktivitet_aar", "ix_aktivitet_saeson"),
    ("table", None, "aktivitet_delareal", "aktivitet_omraade"),
    ("column", "aktivitet_omraade", "delareal_id", "omraade_id"),
    ("constraint", "aktivitet_omraade", "aktivitet_delareal_pkey", "aktivitet_omraade_pkey"),
    (
        "constraint",
        "aktivitet_omraade",
        "aktivitet_delareal_aktivitet_id_fkey",
        "aktivitet_omraade_aktivitet_id_fkey",
    ),
    (
        "constraint",
        "aktivitet_omraade",
        "aktivitet_delareal_delareal_id_fkey",
        "aktivitet_omraade_omraade_id_fkey",
    ),
    ("index", None, "ix_aktivitet_delareal_delareal_id", "ix_aktivitet_omraade_omraade_id"),
]


def _rename(kind: str, table: str | None, old: str, new: str) -> None:
    if kind == "column":
        op.alter_column(table, old, new_column_name=new)
    elif kind == "table":
        op.rename_table(old, new)
    elif kind == "constraint":
        op.execute(f'ALTER TABLE "{table}" RENAME CONSTRAINT "{old}" TO "{new}"')
    elif kind == "index":
        op.execute(f'ALTER INDEX "{old}" RENAME TO "{new}"')
    elif kind == "sequence":
        op.execute(f'ALTER SEQUENCE "{old}" RENAME TO "{new}"')


def upgrade() -> None:
    for kind, table, old, new in RENAMES:
        # Tables are renamed before their constraints, so constraints use the new table name.
        _rename(kind, table, old, new)
    op.add_column(
        "dyrkningsomraade",
        sa.Column("dyrket", sa.Boolean(), server_default="true", nullable=False),
    )


def downgrade() -> None:
    op.drop_column("dyrkningsomraade", "dyrket")
    # Reverse order: a table's constraints are renamed back while the table still has its new name.
    for kind, table, old, new in reversed(RENAMES):
        _rename(kind, table, new, old)
