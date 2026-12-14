"""passes (aktivitet) get their own surface; details per kind of work in their own tables;
cultivation areas are retired instead of deleted

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-03
"""

from collections.abc import Sequence

import geoalchemy2
import sqlalchemy as sa
from alembic import op

revision: str = "0012"
down_revision: str | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

FROZEN = (
    "saeson", "type", "status", "dato", "maskine", "note", "geometri", "flade_kilde",
    "klient_uuid", "oprettet", "slettet", "erstatter_id", "rettelse_grund",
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


DETAILS = ("jordbearbejdning", "saaning", "goedning", "sproejtning", "hoest")


def upgrade() -> None:
    # 1. cultivation areas: retired (nedlagt) instead of deleted
    op.alter_column("dyrkningsomraade", "mark_version_id", nullable=True)
    op.add_column(
        "dyrkningsomraade", sa.Column("nedlagt", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column("dyrkningsomraade", sa.Column("nedlagt_version_id", sa.Integer(), nullable=True))
    op.add_column("dyrkningsomraade", sa.Column("forgaenger_id", sa.Integer(), nullable=True))
    op.create_foreign_key(
        None, "dyrkningsomraade", "mark_version", ["nedlagt_version_id"], ["id"], ondelete="CASCADE"
    )
    op.create_foreign_key(
        None, "dyrkningsomraade", "dyrkningsomraade", ["forgaenger_id"], ["id"], ondelete="SET NULL"
    )
    op.create_index(
        op.f("ix_dyrkningsomraade_nedlagt_version_id"), "dyrkningsomraade", ["nedlagt_version_id"]
    )
    op.create_index(
        op.f("ix_dyrkningsomraade_forgaenger_id"), "dyrkningsomraade", ["forgaenger_id"]
    )
    op.create_check_constraint(
        "dyrkningsomraade_nedlagt",
        "dyrkningsomraade",
        "(mark_version_id IS NULL) = (nedlagt IS NOT NULL)",
    )

    # 2. the pass's own surface, filled from its areas (before the lock covers it)
    op.add_column(
        "aktivitet",
        sa.Column(
            "geometri",
            geoalchemy2.types.Geometry("MULTIPOLYGON", srid=25832, spatial_index=False),
            nullable=True,
        ),
    )
    op.add_column(
        "aktivitet",
        sa.Column("flade_kilde", sa.String(20), server_default="omraader", nullable=False),
    )
    op.execute(
        """
        UPDATE aktivitet a SET geometri = (
          SELECT ST_Multi(ST_CollectionExtract(ST_Union(d.geometri), 3))
          FROM aktivitet_omraade ao JOIN dyrkningsomraade d ON d.id = ao.omraade_id
          WHERE ao.aktivitet_id = a.id)
        """
    )
    op.alter_column("aktivitet", "geometri", nullable=False)
    op.create_check_constraint(
        "aktivitet_flade_kilde_kendt", "aktivitet", "flade_kilde IN ('omraader', 'tegnet', 'spor')"
    )

    # 3. details per kind of work
    op.create_table(
        "aktivitet_jordbearbejdning",
        sa.Column(
            "aktivitet_id",
            sa.Integer(),
            sa.ForeignKey("aktivitet.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("redskab", sa.String(100), nullable=False),
        sa.Column("dybde_cm", sa.Integer(), nullable=True),
        sa.Column("vender_jord", sa.Boolean(), nullable=True),
        sa.CheckConstraint(
            "dybde_cm IS NULL OR dybde_cm BETWEEN 0 AND 100", name="jordbearbejdning_dybde"
        ),
    )
    op.create_table(
        "aktivitet_saaning",
        sa.Column(
            "aktivitet_id",
            sa.Integer(),
            sa.ForeignKey("aktivitet.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("afgroede_kode", sa.Integer(), sa.ForeignKey("afgroede.kode"), nullable=True),
        sa.Column("sort", sa.String(100), nullable=True),
        sa.Column("udsaed_maengde", sa.Numeric(10, 2), nullable=True),
        sa.Column("udsaed_enhed", sa.String(20), nullable=True),
        sa.Column("parti", sa.String(100), nullable=True),
        sa.Column("raekkeafstand_cm", sa.Integer(), nullable=True),
    )
    op.create_table(
        "aktivitet_goedning",
        sa.Column(
            "aktivitet_id",
            sa.Integer(),
            sa.ForeignKey("aktivitet.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("n_kg_ha", sa.Numeric(8, 2), nullable=False),
        sa.Column("p_kg_ha", sa.Numeric(8, 2), nullable=False),
        sa.Column("k_kg_ha", sa.Numeric(8, 2), nullable=False),
    )
    op.create_table(
        "aktivitet_sproejtning",
        sa.Column(
            "aktivitet_id",
            sa.Integer(),
            sa.ForeignKey("aktivitet.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("formaal", sa.String(200), nullable=True),
        sa.Column("vand_l_ha", sa.Numeric(8, 1), nullable=True),
    )
    op.create_table(
        "aktivitet_hoest",
        sa.Column(
            "aktivitet_id",
            sa.Integer(),
            sa.ForeignKey("aktivitet.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("maengde_t", sa.Numeric(10, 2), nullable=True),
        sa.Column("vand_pct", sa.Numeric(4, 1), nullable=True),
        sa.Column("metode", sa.String(10), nullable=False),
        sa.CheckConstraint("metode IN ('skoen', 'laes', 'vejet')", name="hoest_metode_kendt"),
    )
    op.execute(
        "INSERT INTO aktivitet_jordbearbejdning (aktivitet_id, redskab, dybde_cm, vender_jord) "
        "SELECT id, coalesce(redskab, 'ukendt'), dybde_cm, vender_jord FROM aktivitet WHERE type = 'jordbearbejdning'"
    )
    op.execute(
        "INSERT INTO aktivitet_saaning (aktivitet_id, sort, udsaed_maengde, udsaed_enhed, parti, raekkeafstand_cm) "
        "SELECT id, sort, udsaed_maengde, udsaed_enhed, parti, raekkeafstand_cm FROM aktivitet WHERE type = 'saaning'"
    )
    op.execute(
        """
        INSERT INTO aktivitet_goedning (aktivitet_id, n_kg_ha, p_kg_ha, k_kg_ha)
        SELECT a.id,
          coalesce(sum(ai.dosis_pr_ha * coalesce(i.n_pct, 0) / 100 * CASE i.enhed WHEN 't' THEN 1000 ELSE 1 END), 0),
          coalesce(sum(ai.dosis_pr_ha * coalesce(i.p_pct, 0) / 100 * CASE i.enhed WHEN 't' THEN 1000 ELSE 1 END), 0),
          coalesce(sum(ai.dosis_pr_ha * coalesce(i.k_pct, 0) / 100 * CASE i.enhed WHEN 't' THEN 1000 ELSE 1 END), 0)
        FROM aktivitet a
        LEFT JOIN aktivitet_input ai ON ai.aktivitet_id = a.id
        LEFT JOIN input i ON i.id = ai.input_id AND i.enhed IN ('kg', 't')
        WHERE a.type = 'goedskning' GROUP BY a.id
        """
    )
    op.execute(
        "INSERT INTO aktivitet_sproejtning (aktivitet_id) SELECT id FROM aktivitet WHERE type = 'sproejtning'"
    )
    op.execute(
        "INSERT INTO aktivitet_hoest (aktivitet_id, metode) SELECT id, 'skoen' FROM aktivitet WHERE type = 'hoest'"
    )

    # 4. the lock: new list of frozen columns, and details are frozen like areas and inputs
    op.execute("DROP TRIGGER aktivitet_udfoert_laast ON aktivitet")
    op.execute("DROP FUNCTION aktivitet_udfoert_laast()")
    op.drop_constraint("aktivitet_dybde", "aktivitet", type_="check")
    for col in (
        "redskab",
        "dybde_cm",
        "vender_jord",
        "sort",
        "udsaed_maengde",
        "udsaed_enhed",
        "parti",
        "raekkeafstand_cm",
    ):
        op.drop_column("aktivitet", col)
    op.execute(_frozen_trigger(FROZEN))
    for d in DETAILS:
        op.execute(
            f"CREATE TRIGGER aktivitet_{d}_laast BEFORE UPDATE OR DELETE ON aktivitet_{d} "
            "FOR EACH ROW EXECUTE FUNCTION aktivitet_del_laast()"
        )


def downgrade() -> None:
    for d in DETAILS:
        op.execute(f"DROP TRIGGER aktivitet_{d}_laast ON aktivitet_{d}")
    op.execute("DROP TRIGGER aktivitet_udfoert_laast ON aktivitet")
    op.execute("DROP FUNCTION aktivitet_udfoert_laast()")
    op.add_column("aktivitet", sa.Column("redskab", sa.String(100), nullable=True))
    op.add_column("aktivitet", sa.Column("dybde_cm", sa.Integer(), nullable=True))
    op.add_column("aktivitet", sa.Column("vender_jord", sa.Boolean(), nullable=True))
    op.add_column("aktivitet", sa.Column("sort", sa.String(100), nullable=True))
    op.add_column("aktivitet", sa.Column("udsaed_maengde", sa.Numeric(10, 2), nullable=True))
    op.add_column("aktivitet", sa.Column("udsaed_enhed", sa.String(20), nullable=True))
    op.add_column("aktivitet", sa.Column("parti", sa.String(100), nullable=True))
    op.add_column("aktivitet", sa.Column("raekkeafstand_cm", sa.Integer(), nullable=True))
    op.create_check_constraint(
        "aktivitet_dybde", "aktivitet", "dybde_cm IS NULL OR dybde_cm BETWEEN 0 AND 100"
    )
    op.execute(
        "UPDATE aktivitet a SET redskab = j.redskab, dybde_cm = j.dybde_cm, vender_jord = j.vender_jord "
        "FROM aktivitet_jordbearbejdning j WHERE j.aktivitet_id = a.id"
    )
    op.execute(
        "UPDATE aktivitet a SET sort = s.sort, udsaed_maengde = s.udsaed_maengde, udsaed_enhed = s.udsaed_enhed, "
        "parti = s.parti, raekkeafstand_cm = s.raekkeafstand_cm FROM aktivitet_saaning s WHERE s.aktivitet_id = a.id"
    )
    for d in ("hoest", "sproejtning", "goedning", "saaning", "jordbearbejdning"):
        op.drop_table(f"aktivitet_{d}")
    op.drop_constraint("aktivitet_flade_kilde_kendt", "aktivitet", type_="check")
    op.drop_column("aktivitet", "flade_kilde")
    op.drop_column("aktivitet", "geometri")
    old = (
        "saeson", "type", "status", "dato", "maskine", "note", "redskab", "dybde_cm", "vender_jord",
        "sort", "udsaed_maengde", "udsaed_enhed", "parti", "raekkeafstand_cm",
        "klient_uuid", "oprettet", "slettet", "erstatter_id", "rettelse_grund",
    )  # fmt: skip
    op.execute(_frozen_trigger(old))
    op.execute("DELETE FROM dyrkningsomraade WHERE mark_version_id IS NULL")
    op.drop_constraint("dyrkningsomraade_nedlagt", "dyrkningsomraade", type_="check")
    op.drop_index(op.f("ix_dyrkningsomraade_forgaenger_id"), table_name="dyrkningsomraade")
    op.drop_index(op.f("ix_dyrkningsomraade_nedlagt_version_id"), table_name="dyrkningsomraade")
    op.drop_column("dyrkningsomraade", "forgaenger_id")
    op.drop_column("dyrkningsomraade", "nedlagt_version_id")
    op.drop_column("dyrkningsomraade", "nedlagt")
    op.alter_column("dyrkningsomraade", "mark_version_id", nullable=False)
