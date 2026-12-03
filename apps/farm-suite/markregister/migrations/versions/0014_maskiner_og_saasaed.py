"""machines (tractors and implements), the implement of a pass, seed details on inputs

Revision ID: 0014
Revises: 0013
Create Date: 2026-12-03
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0014"
down_revision: str | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

KINDS = (
    "traktor", "plov", "grubber", "harve", "tallerkenharve", "rotorharve", "fraeser", "tromle",
    "strigle", "radrenser", "saamaskine", "goedningsspreder", "gyllevogn", "sproejte",
    "mejetaersker", "presser", "andet",
)  # fmt: skip
OLD_FROZEN = (
    "saeson", "type", "status", "dato", "maskine", "note", "geometri", "flade_kilde",
    "klient_uuid", "oprettet", "slettet", "erstatter_id", "rettelse_grund",
)  # fmt: skip
FROZEN = (*OLD_FROZEN, "redskab_id")
USERS = ("udfoert_af", "registreret_af")


def _frozen_trigger(frozen: tuple[str, ...]) -> str:
    return f"""
CREATE FUNCTION aktivitet_udfoert_laast() RETURNS trigger AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN
    IF OLD.status = 'udfoert' THEN
      RAISE EXCEPTION 'Udført markarbejde kan ikke slettes (annullér det i stedet)';
    END IF;
    RETURN OLD;
  END IF;
  IF OLD.status = 'udfoert' AND (
       {" OR ".join(f"NEW.{c} IS DISTINCT FROM OLD.{c}" for c in frozen)}
       OR {" OR ".join(f"(NEW.{c} IS DISTINCT FROM OLD.{c} AND NEW.{c} IS NOT NULL)" for c in USERS)}
       OR (OLD.erstattet IS NOT NULL AND NEW.erstattet IS DISTINCT FROM OLD.erstattet)
       OR (OLD.annulleret IS NOT NULL AND (NEW.annulleret IS DISTINCT FROM OLD.annulleret
           OR NEW.annulleret_grund IS DISTINCT FROM OLD.annulleret_grund
           OR (NEW.annulleret_af IS DISTINCT FROM OLD.annulleret_af AND NEW.annulleret_af IS NOT NULL)))
       OR (OLD.annulleret IS NULL AND NEW.annulleret IS NULL
           AND NEW.annulleret_af IS DISTINCT FROM OLD.annulleret_af)) THEN
    RAISE EXCEPTION 'Udført markarbejde rettes ved en ny version, ikke ved at ændre det gamle';
  END IF;
  RETURN NEW;
END $$ LANGUAGE plpgsql;
CREATE TRIGGER aktivitet_udfoert_laast BEFORE UPDATE OR DELETE ON aktivitet
  FOR EACH ROW EXECUTE FUNCTION aktivitet_udfoert_laast();
"""


def upgrade() -> None:
    op.create_table(
        "maskine",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("navn", sa.String(100), nullable=False),
        sa.Column("kategori", sa.String(30), nullable=False),
        sa.Column("arbejdsbredde_m", sa.Numeric(5, 2), nullable=True),
        sa.Column("dybde_cm", sa.Integer(), nullable=True),
        sa.Column("vender_jord", sa.Boolean(), nullable=True),
        sa.Column("hastighed_kmt", sa.Numeric(4, 1), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("aktiv", sa.Boolean(), nullable=False),
        sa.Column(
            "oprettet", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.CheckConstraint(
            "kategori IN (" + ", ".join(f"'{k}'" for k in KINDS) + ")",
            name="maskine_kategori_kendt",
        ),
        sa.CheckConstraint("dybde_cm IS NULL OR dybde_cm BETWEEN 0 AND 100", name="maskine_dybde"),
    )
    op.add_column("aktivitet", sa.Column("redskab_id", sa.Integer(), nullable=True))
    op.create_foreign_key(None, "aktivitet", "maskine", ["redskab_id"], ["id"])
    op.create_index(op.f("ix_aktivitet_redskab_id"), "aktivitet", ["redskab_id"])
    op.add_column("input", sa.Column("afgroede_kode", sa.Integer(), nullable=True))
    op.add_column("input", sa.Column("sort", sa.String(100), nullable=True))
    op.add_column("input", sa.Column("tkv_g", sa.Numeric(6, 1), nullable=True))
    op.add_column("input", sa.Column("spireevne_pct", sa.Numeric(4, 1), nullable=True))
    op.create_foreign_key(None, "input", "afgroede", ["afgroede_kode"], ["kode"])
    op.execute("DROP TRIGGER aktivitet_udfoert_laast ON aktivitet")
    op.execute("DROP FUNCTION aktivitet_udfoert_laast()")
    op.execute(_frozen_trigger(FROZEN))


def downgrade() -> None:
    op.execute("DROP TRIGGER aktivitet_udfoert_laast ON aktivitet")
    op.execute("DROP FUNCTION aktivitet_udfoert_laast()")
    op.execute(_frozen_trigger(OLD_FROZEN))
    for col in ("spireevne_pct", "tkv_g", "sort", "afgroede_kode"):
        op.drop_column("input", col)
    op.drop_index(op.f("ix_aktivitet_redskab_id"), table_name="aktivitet")
    op.drop_column("aktivitet", "redskab_id")
    op.drop_table("maskine")
