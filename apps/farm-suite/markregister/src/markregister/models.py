"""Database models: the core of the field register.

Coordinates are stored in EPSG:25832 (ETRS89 / UTM 32N), the Danish standard, so areas in m²
are correct. Areas in hectares are computed by the database from the geometry.
"""

from datetime import datetime

from geoalchemy2 import Geometry
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Computed,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import INET, JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

SRID = 25832
AREA_HA = "round((ST_Area(geometri) / 10000.0)::numeric, 4)"
# Crop groups: used for colours on the map and for rotation rules.
CROP_GROUPS = (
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


class Base(DeclarativeBase):
    pass


class Bedrift(Base):
    __tablename__ = "bedrift"

    id: Mapped[int] = mapped_column(primary_key=True)
    navn: Mapped[str] = mapped_column(String(200))
    cvr: Mapped[str | None] = mapped_column(String(8))


class Mark(Base):
    """A field's stable identity across years."""

    __tablename__ = "mark"
    __table_args__ = (UniqueConstraint("bedrift_id", "marknr"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    bedrift_id: Mapped[int] = mapped_column(ForeignKey("bedrift.id"))
    marknr: Mapped[str] = mapped_column(String(20))
    navn: Mapped[str | None] = mapped_column(String(200))
    aktiv: Mapped[bool] = mapped_column(default=True)

    versioner: Mapped[list["MarkVersion"]] = relationship(back_populates="mark")


class MarkVersion(Base):
    """The field's outer boundary in a given year."""

    __tablename__ = "mark_version"
    __table_args__ = (
        UniqueConstraint("mark_id", "aar"),
        CheckConstraint("ST_IsValid(geometri)", name="mark_version_geometri_gyldig"),
        CheckConstraint("aar BETWEEN 1990 AND 2100", name="mark_version_aar_rimeligt"),
        Index("ix_mark_version_geometri", "geometri", postgresql_using="gist"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    mark_id: Mapped[int] = mapped_column(ForeignKey("mark.id", ondelete="CASCADE"))
    aar: Mapped[int] = mapped_column(Integer)
    geometri = mapped_column(
        Geometry("MULTIPOLYGON", srid=SRID, spatial_index=False), nullable=False
    )
    areal_ha: Mapped[float] = mapped_column(Numeric(10, 4), Computed(AREA_HA, persisted=True))
    markblok: Mapped[str | None] = mapped_column(String(20))

    mark: Mapped[Mark] = relationship(back_populates="versioner")
    delarealer: Mapped[list["Delareal"]] = relationship(
        back_populates="mark_version", order_by="Delareal.sortering"
    )


class Delareal(Base):
    """A strip or other part of a field in a given year. Every MarkVersion has at least one."""

    __tablename__ = "delareal"
    __table_args__ = (
        UniqueConstraint("mark_version_id", "navn"),
        CheckConstraint("ST_IsValid(geometri)", name="delareal_geometri_gyldig"),
        Index("ix_delareal_geometri", "geometri", postgresql_using="gist"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    mark_version_id: Mapped[int] = mapped_column(ForeignKey("mark_version.id", ondelete="CASCADE"))
    navn: Mapped[str] = mapped_column(String(50))
    geometri = mapped_column(
        Geometry("MULTIPOLYGON", srid=SRID, spatial_index=False), nullable=False
    )
    areal_ha: Mapped[float] = mapped_column(Numeric(10, 4), Computed(AREA_HA, persisted=True))
    sortering: Mapped[int] = mapped_column(Integer, default=0)

    mark_version: Mapped[MarkVersion] = relationship(back_populates="delarealer")


class Afgroede(Base):
    """Crop code from the Danish single application (fællesskema)."""

    __tablename__ = "afgroede"
    __table_args__ = (
        CheckConstraint(
            "gruppe IN (" + ", ".join(f"'{g}'" for g in CROP_GROUPS) + ")",
            name="afgroede_gruppe_kendt",
        ),
    )

    kode: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    navn: Mapped[str] = mapped_column(String(200))
    gruppe: Mapped[str] = mapped_column(String(30))
    # As published by SGAV (see data/afgroedekoder-<year>.csv).
    sektion: Mapped[str | None] = mapped_column(String(100))
    kategori: Mapped[str | None] = mapped_column(String(100))
    omdrift: Mapped[bool | None] = mapped_column(Boolean)
    grundbetaling: Mapped[bool | None] = mapped_column(Boolean)
    landbrugsareal: Mapped[bool | None] = mapped_column(Boolean)
    kilde: Mapped[str | None] = mapped_column(String(50))


class Afgroedevalg(Base):
    """What grows on a sub-area (its year comes from the sub-area's field version)."""

    __tablename__ = "afgroedevalg"

    id: Mapped[int] = mapped_column(primary_key=True)
    delareal_id: Mapped[int] = mapped_column(
        ForeignKey("delareal.id", ondelete="CASCADE"), unique=True
    )
    hovedafgroede_kode: Mapped[int] = mapped_column(ForeignKey("afgroede.kode"))
    sort: Mapped[str | None] = mapped_column(String(100))
    # Catch crops are not in SGAV's crop code list; free text until we have their own list (T2.1).
    efterafgroede: Mapped[str | None] = mapped_column(String(100))
    raekkeafstand_cm: Mapped[int | None] = mapped_column(Integer)
    aendret: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


# --- Users, sessions and audit (T0.4) ---


class Bruger(Base):
    __tablename__ = "bruger"

    id: Mapped[int] = mapped_column(primary_key=True)
    navn: Mapped[str] = mapped_column(String(200))
    email: Mapped[str] = mapped_column(String(320), unique=True)
    kodeord_hash: Mapped[str] = mapped_column(String(200))
    totp_secret_krypteret: Mapped[str] = mapped_column(String(500))
    totp_sidste_trin: Mapped[int] = mapped_column(BigInteger, default=0)
    aktiv: Mapped[bool] = mapped_column(Boolean, default=True)
    oprettet: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Gendannelseskode(Base):
    __tablename__ = "gendannelseskode"

    id: Mapped[int] = mapped_column(primary_key=True)
    bruger_id: Mapped[int] = mapped_column(ForeignKey("bruger.id", ondelete="CASCADE"), index=True)
    kode_hmac: Mapped[str] = mapped_column(String(64))
    brugt: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class BrugerSession(Base):
    """A browser session. Only a hash of the token is stored."""

    __tablename__ = "bruger_session"

    id: Mapped[int] = mapped_column(primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    bruger_id: Mapped[int] = mapped_column(ForeignKey("bruger.id", ondelete="CASCADE"), index=True)
    mfa_ok: Mapped[bool] = mapped_column(Boolean, default=False)
    csrf_token: Mapped[str] = mapped_column(String(64))
    oprettet: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    sidst_brugt: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    udloeber: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ip: Mapped[str | None] = mapped_column(INET)
    user_agent: Mapped[str | None] = mapped_column(String(500))


class LoginFejl(Base):
    """Failed login attempts per key (`bruger:<email>` or `ip:<address>`), for lockout."""

    __tablename__ = "login_fejl"

    noegle: Mapped[str] = mapped_column(String(400), primary_key=True)
    antal: Mapped[int] = mapped_column(Integer, default=0)
    foerste: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    sidste: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    niveau: Mapped[int] = mapped_column(Integer, default=0)
    laast_til: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AuditLog(Base):
    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    tidspunkt: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    bruger_id: Mapped[int | None] = mapped_column(ForeignKey("bruger.id", ondelete="SET NULL"))
    handling: Mapped[str] = mapped_column(String(50), index=True)
    tabel: Mapped[str | None] = mapped_column(String(50))
    raekke_id: Mapped[int | None] = mapped_column(BigInteger)
    foer: Mapped[dict | None] = mapped_column(JSONB)
    efter: Mapped[dict | None] = mapped_column(JSONB)
    ip: Mapped[str | None] = mapped_column(INET)
    user_agent: Mapped[str | None] = mapped_column(String(500))


# --- Field import (T1.2) ---


class MarkImport(Base):
    """An uploaded field file waiting for the user to check it and confirm."""

    __tablename__ = "mark_import"

    id: Mapped[int] = mapped_column(primary_key=True)
    bruger_id: Mapped[int] = mapped_column(ForeignKey("bruger.id", ondelete="CASCADE"), index=True)
    oprettet: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    filnavn: Mapped[str] = mapped_column(String(255))
    koordinatsystem: Mapped[str] = mapped_column(String(200))
    felter: Mapped[list] = mapped_column(JSONB)
    # [{"index", "properties", "wkt" (EPSG:25832) or null, "warnings", "error"}]
    features: Mapped[list] = mapped_column(JSONB)
