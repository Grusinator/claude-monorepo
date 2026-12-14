"""several farms: each user belongs to farms, and the database keeps every farm's data apart

Row-level security (RLS) does the separation, so no query can forget it:
- the web app works as the role `markregister_app` (not a superuser, so RLS applies to it);
- each request sets the active farm with set_config('app.bedrift_id', ...);
- tables with the farm's data have bedrift_id (default: the active farm) and a policy; tables under a
  field or a pass are visible only through their parent (EXISTS on the parent, whose policy applies).
With no active farm set (migrations, the command line, a fresh install), every row is visible.

Revision ID: 0017
Revises: 0016
Create Date: 2026-12-04
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0017"
down_revision: str | None = "0016"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

APP_ROLE = "markregister_app"
# tables that get their own bedrift_id (filled from the field for passes, else the first farm)
OWN = ("aktivitet", "input", "maskine", "spor", "lagerpost", "mark_import")
DIRECT = ("mark", "jordstykke", *OWN)  # policy on bedrift_id
# child table -> condition that its parent is visible (the parent's policy applies inside EXISTS)
CHILD = {
    "mark_version": "EXISTS (SELECT 1 FROM mark p WHERE p.id = mark_version.mark_id)",
    "dyrkningsomraade": "EXISTS (SELECT 1 FROM mark_version p WHERE p.id = "
    "COALESCE(dyrkningsomraade.mark_version_id, dyrkningsomraade.nedlagt_version_id))",
    "afgroedevalg": "EXISTS (SELECT 1 FROM dyrkningsomraade p WHERE p.id = afgroedevalg.omraade_id)",
    "spor_punkt": "EXISTS (SELECT 1 FROM spor p WHERE p.id = spor_punkt.spor_id)",
    **{
        t: f"EXISTS (SELECT 1 FROM aktivitet p WHERE p.id = {t}.aktivitet_id)"
        for t in (
            "aktivitet_omraade", "aktivitet_input", "aktivitet_spor", "aktivitet_goedning",
            "aktivitet_hoest", "aktivitet_jordbearbejdning", "aktivitet_saaning", "aktivitet_sproejtning",
        )
    },
}  # fmt: skip
ACTIVE = "nullif(current_setting('app.bedrift_id', true), '')::int"
OPEN = "current_setting('app.bedrift_id', true) IS NULL OR current_setting('app.bedrift_id', true) = ''"

OLD_FROZEN = (
    "saeson", "type", "status", "dato", "maskine", "note", "geometri", "flade_kilde",
    "klient_uuid", "oprettet", "slettet", "erstatter_id", "rettelse_grund", "redskab_id",
)  # fmt: skip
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
    # --- the role the web app works as ---
    op.execute(f"""
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{APP_ROLE}') THEN
    CREATE ROLE {APP_ROLE} NOLOGIN NOSUPERUSER NOBYPASSRLS;
  END IF;
END $$;
GRANT {APP_ROLE} TO CURRENT_USER;
GRANT USAGE ON SCHEMA public TO {APP_ROLE};
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {APP_ROLE};
GRANT USAGE, SELECT, UPDATE ON ALL SEQUENCES IN SCHEMA public TO {APP_ROLE};
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {APP_ROLE};
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT, UPDATE ON SEQUENCES TO {APP_ROLE};
""")
    # the active farm; with none set (command line, tests, a fresh install) the first farm, which is
    # made if there is none yet (as markregister.marker.default_farm does)
    op.execute(f"""
CREATE FUNCTION aktuel_bedrift() RETURNS integer LANGUAGE plpgsql VOLATILE AS $$
DECLARE farm integer := {ACTIVE};
BEGIN
  IF farm IS NULL THEN
    SELECT min(id) INTO farm FROM bedrift;
  END IF;
  IF farm IS NULL THEN
    INSERT INTO bedrift (navn) VALUES ('Min bedrift') RETURNING id INTO farm;
  END IF;
  RETURN farm;
END $$;
""")

    # --- who belongs to which farm ---
    op.create_table(
        "bruger_bedrift",
        sa.Column(
            "bruger_id",
            sa.Integer(),
            sa.ForeignKey("bruger.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "bedrift_id",
            sa.Integer(),
            sa.ForeignKey("bedrift.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("rolle", sa.String(20), nullable=False, server_default="ejer"),
        sa.Column(
            "oprettet", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.CheckConstraint(
            "rolle IN ('ejer', 'medarbejder', 'konsulent')", name="bruger_bedrift_rolle_kendt"
        ),
    )
    op.create_index(op.f("ix_bruger_bedrift_bedrift_id"), "bruger_bedrift", ["bedrift_id"])
    op.add_column(
        "bruger_session",
        sa.Column(
            "bedrift_id",
            sa.Integer(),
            sa.ForeignKey("bedrift.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "audit_log",
        sa.Column("bedrift_id", sa.Integer(), nullable=True, server_default=sa.text(ACTIVE)),
    )
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON bruger_bedrift TO {APP_ROLE}")

    # --- existing data belongs to the existing farm (one is made if there is data but no farm) ---
    op.execute("""
INSERT INTO bedrift (navn)
SELECT 'Min bedrift' WHERE NOT EXISTS (SELECT 1 FROM bedrift)
  AND (EXISTS (SELECT 1 FROM aktivitet) OR EXISTS (SELECT 1 FROM input) OR EXISTS (SELECT 1 FROM maskine))
""")
    op.execute(
        "INSERT INTO bruger_bedrift (bruger_id, bedrift_id, rolle) "
        "SELECT b.id, f.id, 'ejer' FROM bruger b CROSS JOIN bedrift f"
    )
    for t in OWN:
        op.add_column(t, sa.Column("bedrift_id", sa.Integer(), nullable=True))
    op.execute(
        "UPDATE aktivitet a SET bedrift_id = m.bedrift_id FROM mark m WHERE m.id = a.mark_id"
    )
    for t in OWN:
        op.execute(
            f"UPDATE {t} SET bedrift_id = (SELECT min(id) FROM bedrift) WHERE bedrift_id IS NULL"
        )
        op.alter_column(t, "bedrift_id", nullable=False, server_default=sa.text("aktuel_bedrift()"))
        op.create_foreign_key(None, t, "bedrift", ["bedrift_id"], ["id"])
        op.create_index(op.f(f"ix_{t}_bedrift_id"), t, ["bedrift_id"])
    # ids from a phone (offline sync, GPS tracks) are unique per farm: a farm cannot collide with,
    # or find out about, another farm's ids
    op.drop_constraint("aktivitet_klient_uuid_key", "aktivitet", type_="unique")
    op.create_unique_constraint(
        "aktivitet_klient_uuid_bedrift", "aktivitet", ["bedrift_id", "klient_uuid"]
    )
    op.drop_constraint("spor_klient_uuid_key", "spor", type_="unique")
    op.create_unique_constraint("spor_klient_uuid_bedrift", "spor", ["bedrift_id", "klient_uuid"])
    # a done pass cannot move to another farm
    op.execute("DROP TRIGGER aktivitet_udfoert_laast ON aktivitet")
    op.execute("DROP FUNCTION aktivitet_udfoert_laast()")
    op.execute(_frozen_trigger((*OLD_FROZEN, "bedrift_id")))

    # --- the policies ---
    op.execute(
        "ALTER TABLE bedrift ENABLE ROW LEVEL SECURITY; ALTER TABLE bedrift FORCE ROW LEVEL SECURITY"
    )
    # a farm is visible when it is the active one, or one the request's user belongs to (to switch)
    op.execute(f"""
CREATE POLICY bedrift_egen ON bedrift USING ({OPEN} OR id = {ACTIVE} OR EXISTS (
  SELECT 1 FROM bruger_bedrift bb WHERE bb.bedrift_id = bedrift.id
  AND bb.bruger_id = nullif(current_setting('app.bruger_id', true), '')::int)) WITH CHECK (true)
""")
    for t in DIRECT:
        op.execute(
            f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY; ALTER TABLE {t} FORCE ROW LEVEL SECURITY"
        )
        op.execute(f"CREATE POLICY {t}_egen ON {t} USING ({OPEN} OR bedrift_id = {ACTIVE})")
    for t, parent in CHILD.items():
        op.execute(
            f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY; ALTER TABLE {t} FORCE ROW LEVEL SECURITY"
        )
        op.execute(f"CREATE POLICY {t}_egen ON {t} USING ({OPEN} OR {parent})")


def downgrade() -> None:
    for t in ("bedrift", *DIRECT, *CHILD):
        op.execute(f"DROP POLICY IF EXISTS {t}_egen ON {t}")
        op.execute(
            f"ALTER TABLE {t} NO FORCE ROW LEVEL SECURITY; ALTER TABLE {t} DISABLE ROW LEVEL SECURITY"
        )
    op.execute("DROP TRIGGER aktivitet_udfoert_laast ON aktivitet")
    op.execute("DROP FUNCTION aktivitet_udfoert_laast()")
    op.execute(_frozen_trigger(OLD_FROZEN))
    op.drop_constraint("spor_klient_uuid_bedrift", "spor", type_="unique")
    op.create_unique_constraint("spor_klient_uuid_key", "spor", ["klient_uuid"])
    op.drop_constraint("aktivitet_klient_uuid_bedrift", "aktivitet", type_="unique")
    op.create_unique_constraint("aktivitet_klient_uuid_key", "aktivitet", ["klient_uuid"])
    for t in OWN:
        op.drop_index(op.f(f"ix_{t}_bedrift_id"), table_name=t)
        op.drop_column(t, "bedrift_id")
    op.drop_column("audit_log", "bedrift_id")
    op.drop_column("bruger_session", "bedrift_id")
    op.drop_index(op.f("ix_bruger_bedrift_bedrift_id"), table_name="bruger_bedrift")
    op.drop_table("bruger_bedrift")
    op.execute("DROP FUNCTION aktuel_bedrift()")
    # the role is shared by the databases on the server (tests, demo): its grants here go, the role stays
    op.execute(f"""
DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{APP_ROLE}') THEN
    REVOKE ALL ON ALL TABLES IN SCHEMA public FROM {APP_ROLE};
    REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM {APP_ROLE};
    ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON TABLES FROM {APP_ROLE};
    ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON SEQUENCES FROM {APP_ROLE};
    REVOKE USAGE ON SCHEMA public FROM {APP_ROLE};
  END IF;
END $$;
""")
