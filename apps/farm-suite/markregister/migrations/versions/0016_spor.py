"""GPS tracks: spor, spor_punkt, aktivitet_spor (a pass's surface worked out from a track)

Points are never changed (a correction is a new track). A link from done work to its track is
frozen like the rest of done work.

Revision ID: 0016
Revises: 0015
Create Date: 2026-12-04
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from geoalchemy2 import Geometry

revision: str = "0016"
down_revision: str | None = "0015"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "spor",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("klient_uuid", sa.String(64), nullable=False, unique=True),
        sa.Column("kilde", sa.String(20), nullable=False),
        sa.Column("enhed", sa.String(100), nullable=True),
        sa.Column(
            "aktivitet_id",
            sa.Integer(),
            sa.ForeignKey("aktivitet.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("start", sa.DateTime(timezone=True), nullable=True),
        sa.Column("slut", sa.DateTime(timezone=True), nullable=True),
        sa.Column("afsluttet", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "linje", Geometry("MULTILINESTRING", srid=25832, spatial_index=False), nullable=True
        ),
        sa.Column(
            "registreret_af",
            sa.Integer(),
            sa.ForeignKey("bruger.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "oprettet", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.CheckConstraint(
            "kilde IN ('app', 'gpx', 'aog_fil', 'aog_live')", name="spor_kilde_kendt"
        ),
    )
    op.create_index(op.f("ix_spor_aktivitet_id"), "spor", ["aktivitet_id"])
    op.create_table(
        "spor_punkt",
        sa.Column(
            "spor_id", sa.Integer(), sa.ForeignKey("spor.id", ondelete="CASCADE"), primary_key=True
        ),
        sa.Column("nr", sa.Integer(), primary_key=True),
        sa.Column("tid", sa.DateTime(timezone=True), nullable=False),
        sa.Column("punkt", Geometry("POINT", srid=25832, spatial_index=False), nullable=False),
        sa.Column("hastighed_kmt", sa.Numeric(5, 1), nullable=True),
        sa.Column("retning", sa.Numeric(5, 1), nullable=True),
        sa.Column("noejagtighed_m", sa.Numeric(7, 1), nullable=True),
        sa.Column("fix", sa.String(20), nullable=True),
        sa.Column("redskab_nede", sa.Boolean(), nullable=True),
        sa.Column("sektioner", sa.Integer(), nullable=True),
        sa.Column("pto_omdr", sa.Integer(), nullable=True),
    )
    op.create_table(
        "aktivitet_spor",
        sa.Column("aktivitet_id", sa.Integer(), sa.ForeignKey("aktivitet.id"), primary_key=True),
        sa.Column("spor_id", sa.Integer(), sa.ForeignKey("spor.id"), nullable=False),
        sa.Column("arbejdsbredde_m", sa.Numeric(5, 2), nullable=False),
        sa.Column("km", sa.Numeric(8, 2), nullable=True),
        sa.Column("koerselstid_s", sa.Integer(), nullable=True),
        sa.Column("arbejdstid_s", sa.Integer(), nullable=True),
        sa.Column("punkter_brugt", sa.Integer(), nullable=True),
    )
    op.create_index(op.f("ix_aktivitet_spor_spor_id"), "aktivitet_spor", ["spor_id"])
    op.execute("""
CREATE FUNCTION spor_punkt_laast() RETURNS trigger AS $$
BEGIN
  RAISE EXCEPTION 'GPS-punkter ændres ikke (optag et nyt spor i stedet)';
END $$ LANGUAGE plpgsql;
CREATE TRIGGER spor_punkt_laast BEFORE UPDATE ON spor_punkt
  FOR EACH ROW EXECUTE FUNCTION spor_punkt_laast();

CREATE FUNCTION aktivitet_spor_laast() RETURNS trigger AS $$
BEGIN
  IF (SELECT status FROM aktivitet WHERE id = OLD.aktivitet_id) = 'udfoert' THEN
    RAISE EXCEPTION 'Udført markarbejde rettes ved en ny version, ikke ved at ændre det gamle';
  END IF;
  IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
  RETURN NEW;
END $$ LANGUAGE plpgsql;
CREATE TRIGGER aktivitet_spor_laast BEFORE UPDATE OR DELETE ON aktivitet_spor
  FOR EACH ROW EXECUTE FUNCTION aktivitet_spor_laast();
""")


def downgrade() -> None:
    op.execute("DROP TRIGGER aktivitet_spor_laast ON aktivitet_spor")
    op.execute("DROP FUNCTION aktivitet_spor_laast()")
    op.execute("DROP TRIGGER spor_punkt_laast ON spor_punkt")
    op.execute("DROP FUNCTION spor_punkt_laast()")
    op.drop_index(op.f("ix_aktivitet_spor_spor_id"), table_name="aktivitet_spor")
    op.drop_table("aktivitet_spor")
    op.drop_table("spor_punkt")
    op.drop_index(op.f("ix_spor_aktivitet_id"), table_name="spor")
    op.drop_table("spor")
