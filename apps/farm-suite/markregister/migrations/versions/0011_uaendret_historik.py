"""done field work is never overwritten; the audit log is append-only

Corrections of done work become new rows (erstatter_id) and the old row is marked as replaced;
cancellations keep the row with a reason. Triggers make the database refuse anything else, so a
bug cannot rewrite history either. Planned work stays freely editable.

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-03
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Columns of done work that may still change: being replaced or cancelled, and following its
# areas when fields are joined (mark_id). Everything else is frozen.
FROZEN = (
    "saeson", "type", "status", "dato", "maskine", "note", "redskab", "dybde_cm", "vender_jord",
    "sort", "udsaed_maengde", "udsaed_enhed", "parti", "raekkeafstand_cm",
    "klient_uuid", "oprettet", "slettet", "erstatter_id", "rettelse_grund",
)  # fmt: skip
# Users: only emptied (a deleted user, ON DELETE SET NULL), never changed to someone else.
USERS = ("udfoert_af", "registreret_af")
AUDIT = ("tidspunkt", "handling", "tabel", "raekke_id", "foer", "efter", "ip", "user_agent")

TRIGGERS = f"""
CREATE FUNCTION aktivitet_udfoert_laast() RETURNS trigger AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN
    IF OLD.status = 'udfoert' THEN
      RAISE EXCEPTION 'Udført markarbejde kan ikke slettes (annullér det i stedet)';
    END IF;
    RETURN OLD;
  END IF;
  IF OLD.status = 'udfoert' AND (
       {" OR ".join(f"NEW.{c} IS DISTINCT FROM OLD.{c}" for c in FROZEN)}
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

CREATE FUNCTION aktivitet_del_laast() RETURNS trigger AS $$
DECLARE s text;
BEGIN
  SELECT status INTO s FROM aktivitet WHERE id = OLD.aktivitet_id;
  IF s = 'udfoert' THEN
    RAISE EXCEPTION 'Områder og input på udført markarbejde kan ikke ændres';
  END IF;
  IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
  RETURN NEW;
END $$ LANGUAGE plpgsql;
CREATE TRIGGER aktivitet_omraade_laast BEFORE UPDATE OR DELETE ON aktivitet_omraade
  FOR EACH ROW EXECUTE FUNCTION aktivitet_del_laast();
CREATE TRIGGER aktivitet_input_laast BEFORE UPDATE OR DELETE ON aktivitet_input
  FOR EACH ROW EXECUTE FUNCTION aktivitet_del_laast();

CREATE FUNCTION audit_log_kun_tilfoej() RETURNS trigger AS $$
BEGIN
  -- the one change allowed: a deleted user is removed from the log (ON DELETE SET NULL)
  IF TG_OP = 'UPDATE' AND NEW.bruger_id IS NULL AND NEW.id = OLD.id
     AND {" AND ".join(f"NEW.{c} IS NOT DISTINCT FROM OLD.{c}" for c in AUDIT)} THEN
    RETURN NEW;
  END IF;
  RAISE EXCEPTION 'Auditloggen kan kun skrives til, ikke ændres';
END $$ LANGUAGE plpgsql;
CREATE TRIGGER audit_log_kun_tilfoej BEFORE UPDATE OR DELETE ON audit_log
  FOR EACH ROW EXECUTE FUNCTION audit_log_kun_tilfoej();
"""


def upgrade() -> None:
    op.add_column("aktivitet", sa.Column("registreret_af", sa.Integer(), nullable=True))
    op.add_column("aktivitet", sa.Column("erstatter_id", sa.Integer(), nullable=True))
    op.add_column("aktivitet", sa.Column("erstattet", sa.DateTime(timezone=True), nullable=True))
    op.add_column("aktivitet", sa.Column("rettelse_grund", sa.Text(), nullable=True))
    op.add_column("aktivitet", sa.Column("annulleret", sa.DateTime(timezone=True), nullable=True))
    op.add_column("aktivitet", sa.Column("annulleret_grund", sa.Text(), nullable=True))
    op.add_column("aktivitet", sa.Column("annulleret_af", sa.Integer(), nullable=True))
    op.create_foreign_key(
        None, "aktivitet", "bruger", ["registreret_af"], ["id"], ondelete="SET NULL"
    )
    op.create_foreign_key(
        None, "aktivitet", "bruger", ["annulleret_af"], ["id"], ondelete="SET NULL"
    )
    op.create_foreign_key(None, "aktivitet", "aktivitet", ["erstatter_id"], ["id"])
    op.create_index(op.f("ix_aktivitet_erstatter_id"), "aktivitet", ["erstatter_id"])
    op.execute("UPDATE aktivitet SET registreret_af = udfoert_af")
    op.execute(TRIGGERS)


def downgrade() -> None:
    op.execute("DROP TRIGGER audit_log_kun_tilfoej ON audit_log")
    op.execute("DROP FUNCTION audit_log_kun_tilfoej()")
    op.execute("DROP TRIGGER aktivitet_input_laast ON aktivitet_input")
    op.execute("DROP TRIGGER aktivitet_omraade_laast ON aktivitet_omraade")
    op.execute("DROP FUNCTION aktivitet_del_laast()")
    op.execute("DROP TRIGGER aktivitet_udfoert_laast ON aktivitet")
    op.execute("DROP FUNCTION aktivitet_udfoert_laast()")
    op.drop_index(op.f("ix_aktivitet_erstatter_id"), table_name="aktivitet")
    for col in (
        "annulleret_af",
        "annulleret_grund",
        "annulleret",
        "rettelse_grund",
        "erstattet",
        "erstatter_id",
        "registreret_af",
    ):
        op.drop_column("aktivitet", col)
