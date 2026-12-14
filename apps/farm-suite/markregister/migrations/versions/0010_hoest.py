"""harvest as a kind of field work (planning)

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-03
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD = (
    "jordbearbejdning", "saaning", "goedskning", "kalkning", "radrensning",
    "ukrudtsharvning", "valsning", "sproejtning", "slaet", "andet",
)  # fmt: skip
NEW = (*OLD[:-1], "hoest", "andet")


def _check(values: tuple[str, ...]) -> str:
    return "type IN (" + ", ".join(f"'{v}'" for v in values) + ")"


def upgrade() -> None:
    op.drop_constraint("aktivitet_type_kendt", "aktivitet", type_="check")
    op.create_check_constraint("aktivitet_type_kendt", "aktivitet", _check(NEW))


def downgrade() -> None:
    op.execute("DELETE FROM aktivitet WHERE type = 'hoest'")
    op.drop_constraint("aktivitet_type_kendt", "aktivitet", type_="check")
    op.create_check_constraint("aktivitet_type_kendt", "aktivitet", _check(OLD))
