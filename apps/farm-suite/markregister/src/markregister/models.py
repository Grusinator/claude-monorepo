"""Database models: the core of the field register.

Coordinates are stored in EPSG:25832 (ETRS89 / UTM 32N), the Danish standard, so areas in m²
are correct. Areas in hectares are computed by the database from the geometry.
"""

from geoalchemy2 import Geometry
from sqlalchemy import (
    CheckConstraint,
    Computed,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

SRID = 25832
AREA_HA = "round((ST_Area(geometri) / 10000.0)::numeric, 4)"
CROP_GROUPS = (
    "korn",
    "baelgsaed",
    "olie",
    "graes",
    "groentsager",
    "efterafgroede",
    "brak",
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


class Afgroedevalg(Base):
    """What grows on a sub-area (its year comes from the sub-area's field version)."""

    __tablename__ = "afgroedevalg"

    id: Mapped[int] = mapped_column(primary_key=True)
    delareal_id: Mapped[int] = mapped_column(
        ForeignKey("delareal.id", ondelete="CASCADE"), unique=True
    )
    hovedafgroede_kode: Mapped[int] = mapped_column(ForeignKey("afgroede.kode"))
    sort: Mapped[str | None] = mapped_column(String(100))
    efterafgroede_kode: Mapped[int | None] = mapped_column(ForeignKey("afgroede.kode"))
    raekkeafstand_cm: Mapped[int | None] = mapped_column(Integer)
