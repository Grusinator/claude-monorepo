"""Database models: the core of the field register.

Coordinates are stored in EPSG:25832 (ETRS89 / UTM 32N), the Danish standard, so areas in m²
are correct. Areas in hectares are computed by the database from the geometry.
"""

import uuid
from datetime import date, datetime
from decimal import Decimal

from geoalchemy2 import Geometry, Raster
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Computed,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, INET, JSONB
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
    __table_args__ = (
        CheckConstraint(
            "dyrkningsformer <@ ARRAY['oekologisk','konventionel','regenerativ']::varchar[]",
            name="bedrift_dyrkningsformer_kendte",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    navn: Mapped[str] = mapped_column(String(200))
    cvr: Mapped[str | None] = mapped_column(String(8))
    # The farm's address (DAR), and its point: maps open here, and candidates are found around it.
    adresse: Mapped[str | None] = mapped_column(String(300))
    adresse_id: Mapped[str | None] = mapped_column(String(40))
    punkt = mapped_column(Geometry("POINT", srid=SRID, spatial_index=False), nullable=True)
    # the DMI stations for its weather (V5): rain from the nearest rain gauge, temperature from the
    # nearest full weather station
    vejr_station_nedboer: Mapped[str | None] = mapped_column(String(10))
    vejr_station_temp: Mapped[str | None] = mapped_column(String(10))
    # the area of Danmarks Statistik's yields to compare with (V6); none: the whole country
    statistik_omraade: Mapped[str | None] = mapped_column(String(100))
    # P10: how the farm grows its crops (oekologisk, konventionel, regenerativ): prices and the
    # templates offered follow it
    dyrkningsformer: Mapped[list[str]] = mapped_column(
        ARRAY(String(20)), server_default=text("'{konventionel}'")
    )


FARMING_FORMS = ("oekologisk", "konventionel", "regenerativ")


class Mark(Base):
    """A field's stable identity across years."""

    __tablename__ = "mark"
    __table_args__ = (UniqueConstraint("bedrift_id", "marknr"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    bedrift_id: Mapped[int] = mapped_column(ForeignKey("bedrift.id"))
    marknr: Mapped[str] = mapped_column(String(20))
    navn: Mapped[str | None] = mapped_column(String(200))
    aktiv: Mapped[bool] = mapped_column(default=True)
    kan_vandes: Mapped[bool] = mapped_column(server_default=text("false"))  # water and equipment

    versioner: Mapped[list["MarkVersion"]] = relationship(back_populates="mark")


class MarkVersion(Base):
    """The field's outer boundary in a given season (harvest year)."""

    __tablename__ = "mark_version"
    __table_args__ = (
        UniqueConstraint("mark_id", "saeson"),
        CheckConstraint("ST_IsValid(geometri)", name="mark_version_geometri_gyldig"),
        CheckConstraint("saeson BETWEEN 1990 AND 2100", name="mark_version_saeson_rimeligt"),
        CheckConstraint(
            "vanding_mm IS NULL OR vanding_mm BETWEEN 0 AND 500", name="mark_version_vanding_mm"
        ),
        CheckConstraint(
            "planlagt_n_kg_ha IS NULL OR planlagt_n_kg_ha BETWEEN 0 AND 600",
            name="mark_version_planlagt_n",
        ),
        Index("ix_mark_version_geometri", "geometri", postgresql_using="gist"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    mark_id: Mapped[int] = mapped_column(ForeignKey("mark.id", ondelete="CASCADE"))
    saeson: Mapped[int] = mapped_column(Integer)
    geometri = mapped_column(
        Geometry("MULTIPOLYGON", srid=SRID, spatial_index=False), nullable=False
    )
    areal_ha: Mapped[float] = mapped_column(Numeric(10, 4), Computed(AREA_HA, persisted=True))
    markblok: Mapped[str | None] = mapped_column(String(20))
    # the plan for the season's field as a whole (markplan): irrigation, a catch crop after harvest
    vandes: Mapped[bool] = mapped_column(server_default=text("false"))
    vanding_mm: Mapped[int | None] = mapped_column(Integer)
    efterafgroede: Mapped[bool] = mapped_column(server_default=text("false"))
    # P10: kept out of the optimiser's suggestions; empty = locked when the crop is perennial
    laast: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    planlagt_n_kg_ha: Mapped[Decimal | None] = mapped_column(Numeric(5, 0))  # P10: the board's kg N

    mark: Mapped[Mark] = relationship(back_populates="versioner")
    omraader: Mapped[list["Dyrkningsomraade"]] = relationship(
        back_populates="mark_version",
        order_by="Dyrkningsomraade.sortering",
        foreign_keys="Dyrkningsomraade.mark_version_id",
    )


class Dyrkningsomraade(Base):
    """A cultivation area (dyrkningsområde): part of a field boundary (markgrænse) that has one
    crop mix in one season. The areas lie inside the boundary without overlapping; land they do
    not cover is not cultivated that season (PO 2026-12-13).
    Areas that are not cultivated (buffer strip, track, fallow) have dyrket = False.
    """

    __tablename__ = "dyrkningsomraade"
    __table_args__ = (
        UniqueConstraint("mark_version_id", "navn"),
        CheckConstraint("ST_IsValid(geometri)", name="dyrkningsomraade_geometri_gyldig"),
        CheckConstraint(
            "(mark_version_id IS NULL) = (nedlagt IS NOT NULL)", name="dyrkningsomraade_nedlagt"
        ),
        CheckConstraint(
            "planlagt_n_kg_ha IS NULL OR planlagt_n_kg_ha BETWEEN 0 AND 600",
            name="dyrkningsomraade_planlagt_n",
        ),
        Index("ix_dyrkningsomraade_geometri", "geometri", postgresql_using="gist"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    # Empty when the area has been split or joined away (nedlagt): it then belongs to no field
    # version, so no listing finds it, but field work registered on it still points to it.
    mark_version_id: Mapped[int | None] = mapped_column(
        ForeignKey("mark_version.id", ondelete="CASCADE")
    )
    navn: Mapped[str] = mapped_column(String(50))
    indberetningsnr: Mapped[str | None] = mapped_column(String(20))  # fællesskema, e.g. 5-0c
    geometri = mapped_column(
        Geometry("MULTIPOLYGON", srid=SRID, spatial_index=False), nullable=False
    )
    areal_ha: Mapped[float] = mapped_column(Numeric(10, 4), Computed(AREA_HA, persisted=True))
    sortering: Mapped[int] = mapped_column(Integer, default=0)
    dyrket: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    # The crop plan per area (PO 2026-12-13, migration 0051): irrigated, catch crop, kg N, lock
    vandes: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    efterafgroede: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false")
    )
    planlagt_n_kg_ha: Mapped[Decimal | None] = mapped_column(Numeric(5, 0))
    laast: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    nedlagt: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    nedlagt_version_id: Mapped[int | None] = mapped_column(
        ForeignKey("mark_version.id", ondelete="CASCADE"), index=True
    )
    forgaenger_id: Mapped[int | None] = mapped_column(
        ForeignKey("dyrkningsomraade.id", ondelete="SET NULL"), index=True
    )

    mark_version: Mapped[MarkVersion] = relationship(
        back_populates="omraader", foreign_keys=[mark_version_id]
    )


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
    omraade_id: Mapped[int] = mapped_column(
        ForeignKey("dyrkningsomraade.id", ondelete="CASCADE"), unique=True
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
    # the farm the user works in (chosen when the user belongs to several)
    bedrift_id: Mapped[int | None] = mapped_column(ForeignKey("bedrift.id", ondelete="SET NULL"))


ROLES = ("ejer", "medarbejder", "konsulent")


class BrugerBedrift(Base):
    """A user's membership of a farm, with a role: ejer, medarbejder, or konsulent (read only)."""

    __tablename__ = "bruger_bedrift"
    __table_args__ = (
        CheckConstraint(
            "rolle IN ('ejer', 'medarbejder', 'konsulent')", name="bruger_bedrift_rolle_kendt"
        ),
    )

    bruger_id: Mapped[int] = mapped_column(
        ForeignKey("bruger.id", ondelete="CASCADE"), primary_key=True
    )
    bedrift_id: Mapped[int] = mapped_column(
        ForeignKey("bedrift.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    rolle: Mapped[str] = mapped_column(String(20), server_default="ejer")
    oprettet: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Invitation(Base):
    """An invitation to a farm (F3): only a hash of the link's token is stored."""

    __tablename__ = "invitation"
    __table_args__ = (
        CheckConstraint(
            "rolle IN ('ejer', 'medarbejder', 'konsulent')", name="invitation_rolle_kendt"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    bedrift_id: Mapped[int] = mapped_column(ForeignKey("bedrift.id", ondelete="CASCADE"))
    email: Mapped[str] = mapped_column(String(254))
    rolle: Mapped[str] = mapped_column(String(20))
    udloeber: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    brugt: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    oprettet_af: Mapped[int | None] = mapped_column(ForeignKey("bruger.id", ondelete="SET NULL"))
    oprettet: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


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
    bedrift_id: Mapped[int | None] = mapped_column(
        Integer, server_default=text("nullif(current_setting('app.bedrift_id', true), '')::int")
    )


# --- Field import (T1.2) ---


class MarkImport(Base):
    """An uploaded field file waiting for the user to check it and confirm."""

    __tablename__ = "mark_import"

    id: Mapped[int] = mapped_column(primary_key=True)
    # the farm it belongs to: the active farm by default (migration 0017, row-level security)
    bedrift_id: Mapped[int] = mapped_column(
        ForeignKey("bedrift.id"), index=True, server_default=text("aktuel_bedrift()")
    )
    bruger_id: Mapped[int] = mapped_column(ForeignKey("bruger.id", ondelete="CASCADE"), index=True)
    oprettet: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    filnavn: Mapped[str] = mapped_column(String(255))
    koordinatsystem: Mapped[str] = mapped_column(String(200))
    felter: Mapped[list] = mapped_column(JSONB)
    # [{"index", "properties", "wkt" (EPSG:25832) or null, "warnings", "error"}]
    features: Mapped[list] = mapped_column(JSONB)


# --- Inputs and field work (M3: T3.1, T4.1, T4.6) ---

INPUT_TYPES = ("froe", "goedning", "husdyrgoedning", "kalk", "middel", "andet")
# P15 (migration 0054): kinds of manure; labels and utilisation in antagelser.MANURE_KINDS
MANURE_KINDS = (
    "svinegylle", "kvaeggylle", "fjerkraegylle", "pelsdyrgylle", "dybstroelse", "fjerkrae",
    "kvaeg_direkte", "svin_direkte", "fjerkrae_direkte", "anden_direkte", "heste", "ajle",
    "fiber", "afgasset", "biokul", "anden",
)  # fmt: skip
INPUT_UNITS = ("kg", "t", "l", "m3", "stk")
ACTIVITY_TYPES = (
    "jordbearbejdning",
    "saaning",
    "goedskning",
    "kalkning",
    "radrensning",
    "ukrudtsharvning",
    "valsning",
    "sproejtning",
    "slaet",
    "hoest",
    "vanding",
    "andet",
)
ACTIVITY_STATUS = ("planlagt", "udfoert")
FLADE_KILDER = ("omraader", "tegnet", "spor")
STOCK_KINDS = ("koeb", "produceret", "optaelling", "andet")
MACHINE_KINDS = (
    "traktor", "plov", "grubber", "harve", "tallerkenharve", "rotorharve", "fraeser", "tromle",
    "strigle", "radrenser", "saamaskine", "goedningsspreder", "gyllevogn", "sproejte",
    "vandingsmaskine", "mejetaersker", "presser", "andet",
)  # fmt: skip
HARVEST_METHODS = ("skoen", "laes", "vejet")
# P10: tillage named by its kind (ploughing, harrowing …), not only "jordbearbejdning"
TILLAGE_KINDS = ("ploejning", "harvning", "stubbearbejdning", "grubning", "fraesning", "direkte")


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN (" + ", ".join(f"'{v}'" for v in values) + ")"


class Input(Base):
    """Something put on a field: seed, fertiliser, lime, plant protection product or other."""

    __tablename__ = "input"
    __table_args__ = (
        CheckConstraint(_in("type", INPUT_TYPES), name="input_type_kendt"),
        CheckConstraint(_in("enhed", INPUT_UNITS), name="input_enhed_kendt"),
        CheckConstraint("type <> 'middel' OR reg_nr IS NOT NULL", name="input_middel_har_regnr"),
        CheckConstraint(_in("husdyr_art", MANURE_KINDS), name="input_husdyr_art_kendt"),
        CheckConstraint(
            "husdyr_art IS NULL OR type = 'husdyrgoedning'", name="input_husdyr_art_kun_husdyr"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    # the farm it belongs to: the active farm by default (migration 0017, row-level security)
    bedrift_id: Mapped[int] = mapped_column(
        ForeignKey("bedrift.id"), index=True, server_default=text("aktuel_bedrift()")
    )
    type: Mapped[str] = mapped_column(String(20))
    navn: Mapped[str] = mapped_column(String(200))
    reg_nr: Mapped[str | None] = mapped_column(String(50))
    enhed: Mapped[str] = mapped_column(String(10))
    # Content in % of the weight (kg per 100 kg). Manure in t or m³: 0.50 % = 5 kg per t.
    n_pct: Mapped[float | None] = mapped_column(Numeric(5, 2))
    p_pct: Mapped[float | None] = mapped_column(Numeric(5, 2))
    k_pct: Mapped[float | None] = mapped_column(Numeric(5, 2))
    s_pct: Mapped[float | None] = mapped_column(Numeric(5, 2))
    # Manure: the share of its N that counts as effect (the legal minimum or the farm's own)
    udnyttelse_pct: Mapped[float | None] = mapped_column(Numeric(5, 1))
    # Manure: its kind (P15); without an own udnyttelse_pct the kind's requirement counts
    husdyr_art: Mapped[str | None] = mapped_column(String(30))
    # Seed: what it is, thousand-grain weight (g) and germination (%)
    afgroede_kode: Mapped[int | None] = mapped_column(ForeignKey("afgroede.kode"))
    sort: Mapped[str | None] = mapped_column(String(100))
    tkv_g: Mapped[float | None] = mapped_column(Numeric(6, 1))
    spireevne_pct: Mapped[float | None] = mapped_column(Numeric(4, 1))
    # Other crop codes the seed can be sown as, and seed for catch crops/undersowing (U7)
    andre_koder: Mapped[list[int]] = mapped_column(
        ARRAY(Integer), default=list, server_default="{}"
    )
    er_efterafgroede: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false")
    )
    # A mixture (P13): its seeds per m²; its parts are in blanding_del
    froe_pr_m2: Mapped[float | None] = mapped_column(Numeric(7, 1))
    # Other products (lime, compost, soil improvers): content in % of what, weight of one unit
    koncentration_pct: Mapped[float | None] = mapped_column(Numeric(5, 2))
    koncentration_af: Mapped[str | None] = mapped_column(String(100))
    vaegt_kg_pr_enhed: Mapped[float | None] = mapped_column(Numeric(10, 3))
    beskrivelse: Mapped[str | None] = mapped_column(Text)
    arkiveret: Mapped[bool] = mapped_column(Boolean, default=False)
    oprettet: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Maskine(Base):
    """A tractor or implement on the farm, with what a pass with it usually is like."""

    __tablename__ = "maskine"
    __table_args__ = (
        CheckConstraint(_in("kategori", MACHINE_KINDS), name="maskine_kategori_kendt"),
        CheckConstraint("dybde_cm IS NULL OR dybde_cm BETWEEN 0 AND 100", name="maskine_dybde"),
        CheckConstraint(
            "pris_kr_time IS NULL OR pris_kr_time BETWEEN 0 AND 100000", name="maskine_pris"
        ),
        CheckConstraint(
            "kapacitet_ha_t IS NULL OR kapacitet_ha_t BETWEEN 0.01 AND 100",
            name="maskine_kapacitet",
        ),
        CheckConstraint(
            "diesel_l_t IS NULL OR diesel_l_t BETWEEN 0 AND 200", name="maskine_diesel"
        ),
        CheckConstraint(
            "maskinstation_kr_ha IS NULL OR maskinstation_kr_ha BETWEEN 0 AND 100000",
            name="maskine_maskinstation",
        ),
        CheckConstraint("effekt_kw IS NULL OR effekt_kw BETWEEN 0 AND 2000", name="maskine_effekt"),
        CheckConstraint("vand_m3_t IS NULL OR vand_m3_t BETWEEN 0.1 AND 2000", name="maskine_vand"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    # the farm it belongs to: the active farm by default (migration 0017, row-level security)
    bedrift_id: Mapped[int] = mapped_column(
        ForeignKey("bedrift.id"), index=True, server_default=text("aktuel_bedrift()")
    )
    navn: Mapped[str] = mapped_column(String(100))
    kategori: Mapped[str] = mapped_column(String(30))
    arbejdsbredde_m: Mapped[float | None] = mapped_column(Numeric(5, 2))
    dybde_cm: Mapped[int | None] = mapped_column(Integer)  # usual working depth
    vender_jord: Mapped[bool | None] = mapped_column(Boolean)
    hastighed_kmt: Mapped[float | None] = mapped_column(Numeric(4, 1))  # usual driving speed
    # kr per hour for a pass with it: tractor, diesel, wear (and own time, if the farm counts it)
    pris_kr_time: Mapped[float | None] = mapped_column(Numeric(7, 0))
    # P10: what it really does an hour (turns and filling included), its diesel, and the
    # contractor's price per ha when the work is bought (then no own cost or diesel)
    kapacitet_ha_t: Mapped[float | None] = mapped_column(Numeric(6, 2))
    diesel_l_t: Mapped[float | None] = mapped_column(Numeric(5, 1))
    maskinstation_kr_ha: Mapped[float | None] = mapped_column(Numeric(7, 0))
    # P16: an irrigator's (or pump's) electric power and the water it gives an hour
    effekt_kw: Mapped[float | None] = mapped_column(Numeric(6, 1))
    vand_m3_t: Mapped[float | None] = mapped_column(Numeric(6, 1))
    note: Mapped[str | None] = mapped_column(Text)
    standard: Mapped[str | None] = mapped_column(String(40))  # added from maskiner.STANDARD (S1)
    aktiv: Mapped[bool] = mapped_column(Boolean, default=True)
    oprettet: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class BlandingDel(Base):
    """A part of a seed mixture (P13): another seed and its share of the seeds."""

    __tablename__ = "blanding_del"
    __table_args__ = (
        UniqueConstraint("blanding_id", "del_id", name="blanding_del_en_gang"),
        CheckConstraint("andel_pct > 0 AND andel_pct <= 100", name="blanding_del_andel"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    blanding_id: Mapped[int] = mapped_column(ForeignKey("input.id", ondelete="CASCADE"), index=True)
    del_id: Mapped[int] = mapped_column(ForeignKey("input.id"))
    andel_pct: Mapped[float] = mapped_column(Numeric(5, 2))
    # P14: its share of the weight, set when the mixture is saved (using it draws the parts)
    vaegt_pct: Mapped[float | None] = mapped_column(Numeric(6, 3))


class Lagerpost(Base):
    """Stock of an input: purchases and own production in, counts as corrections.

    What is on stock = the sum of these minus what done field work has used (aktivitet_input).
    A count is stored as the difference to what the stock was then.
    """

    __tablename__ = "lagerpost"
    __table_args__ = (
        CheckConstraint(_in("art", STOCK_KINDS), name="lagerpost_art_kendt"),
        CheckConstraint("pris_kr IS NULL OR pris_kr >= 0", name="lagerpost_pris"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    # the farm it belongs to: the active farm by default (migration 0017, row-level security)
    bedrift_id: Mapped[int] = mapped_column(
        ForeignKey("bedrift.id"), index=True, server_default=text("aktuel_bedrift()")
    )
    input_id: Mapped[int] = mapped_column(ForeignKey("input.id"), index=True)
    dato: Mapped[date] = mapped_column(Date)
    art: Mapped[str] = mapped_column(String(20))
    maengde: Mapped[float] = mapped_column(Numeric(12, 3))  # + in, - out, in the input's unit
    pris_kr: Mapped[float | None] = mapped_column(Numeric(12, 2))  # what the purchase cost (V17)
    note: Mapped[str | None] = mapped_column(Text)
    registreret_af: Mapped[int | None] = mapped_column(ForeignKey("bruger.id", ondelete="SET NULL"))
    oprettet: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Aktivitet(Base):
    """A pass in the field (kørsel) on one field: when, where (its own surface), status, who.

    What is specific to the kind of work is in a detail table (AktivitetJordbearbejdning …)."""

    __tablename__ = "aktivitet"
    __table_args__ = (
        CheckConstraint(_in("type", ACTIVITY_TYPES), name="aktivitet_type_kendt"),
        CheckConstraint(_in("status", ACTIVITY_STATUS), name="aktivitet_status_kendt"),
        CheckConstraint(_in("flade_kilde", FLADE_KILDER), name="aktivitet_flade_kilde_kendt"),
        UniqueConstraint("bedrift_id", "klient_uuid", name="aktivitet_klient_uuid_bedrift"),
        CheckConstraint(
            "dato_til IS NULL OR (status = 'planlagt' AND dato_til >= dato)",
            name="aktivitet_periode",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    # the farm it belongs to: the active farm by default (migration 0017, row-level security)
    bedrift_id: Mapped[int] = mapped_column(
        ForeignKey("bedrift.id"), index=True, server_default=text("aktuel_bedrift()")
    )
    saeson: Mapped[int] = mapped_column(Integer, index=True)
    mark_id: Mapped[int] = mapped_column(ForeignKey("mark.id"), index=True)
    type: Mapped[str] = mapped_column(String(30))
    status: Mapped[str] = mapped_column(String(10), default="udfoert")
    dato: Mapped[date] = mapped_column(Date)
    # planned work may have a period (S2): from dato to dato_til
    dato_til: Mapped[date | None] = mapped_column(Date)
    maskine: Mapped[str | None] = mapped_column(String(100))
    note: Mapped[str | None] = mapped_column(Text)
    # The surface worked: a copy of the chosen areas, a drawn part of them, or (later) a GPS
    # track. The link to areas (AktivitetOmraade) is derived from it when registered.
    geometri = mapped_column(
        Geometry("MULTIPOLYGON", srid=SRID, spatial_index=False), nullable=False
    )
    flade_kilde: Mapped[str] = mapped_column(String(20), default="omraader")
    redskab_id: Mapped[int | None] = mapped_column(ForeignKey("maskine.id"), index=True)
    # What is specific to each kind of work lives in its own table (below), joined 1:1.
    # Who, when, and soft delete (soft delete is for planned work only)
    udfoert_af: Mapped[int | None] = mapped_column(ForeignKey("bruger.id", ondelete="SET NULL"))
    registreret_af: Mapped[int | None] = mapped_column(ForeignKey("bruger.id", ondelete="SET NULL"))
    # Done work is never overwritten: a correction is a new row that replaces this one,
    # and a cancellation keeps the row with a reason. The database enforces it (migration 0011).
    erstatter_id: Mapped[int | None] = mapped_column(ForeignKey("aktivitet.id"), index=True)
    # P17: made by the irrigation plan: the date it last gave (empty: not the plan's), and its
    # last move (the date before, and when)
    vandingsplan_dato: Mapped[date | None] = mapped_column(Date)
    vandingsplan_fra: Mapped[date | None] = mapped_column(Date)
    vandingsplan_flyttet: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # A planned pass for what was left when a pass was only partly done (D6)
    rest_af_id: Mapped[int | None] = mapped_column(ForeignKey("aktivitet.id"), index=True)
    erstattet: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    rettelse_grund: Mapped[str | None] = mapped_column(Text)
    annulleret: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    annulleret_grund: Mapped[str | None] = mapped_column(Text)
    annulleret_af: Mapped[int | None] = mapped_column(ForeignKey("bruger.id", ondelete="SET NULL"))
    klient_uuid: Mapped[str | None] = mapped_column(String(36))  # unique per farm
    oprettet: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    aendret: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    slettet: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AktivitetOmraade(Base):
    """Which strips the work covered, and how much of each (ha)."""

    __tablename__ = "aktivitet_omraade"

    aktivitet_id: Mapped[int] = mapped_column(
        ForeignKey("aktivitet.id", ondelete="CASCADE"), primary_key=True
    )
    omraade_id: Mapped[int] = mapped_column(
        ForeignKey("dyrkningsomraade.id"), primary_key=True, index=True
    )
    areal_ha: Mapped[float] = mapped_column(Numeric(10, 4))


class AktivitetInput(Base):
    __tablename__ = "aktivitet_input"

    id: Mapped[int] = mapped_column(primary_key=True)
    aktivitet_id: Mapped[int] = mapped_column(
        ForeignKey("aktivitet.id", ondelete="CASCADE"), index=True
    )
    input_id: Mapped[int] = mapped_column(ForeignKey("input.id"), index=True)
    maengde: Mapped[float] = mapped_column(Numeric(12, 3))  # in the input's unit, total
    dosis_pr_ha: Mapped[float] = mapped_column(Numeric(12, 3))


# --- Property and public field data (B6, B1) ---


class FaellesskemaMark(Base):
    """A field as reported in the single application, copied from SGAV's open data (B6).

    A cache: fetched per CVR and year, kept so the app works without the source.
    Importing turns these into Mark / MarkVersion / Dyrkningsomraade.
    """

    __tablename__ = "faellesskema_mark"
    __table_args__ = (
        UniqueConstraint("cvr", "aar", "marknr"),
        CheckConstraint("ST_IsValid(geometri)", name="faellesskema_mark_geometri_gyldig"),
        Index("ix_faellesskema_mark_geometri", "geometri", postgresql_using="gist"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    cvr: Mapped[str] = mapped_column(String(8), index=True)
    aar: Mapped[int] = mapped_column(Integer)
    marknr: Mapped[str] = mapped_column(String(20))
    journalnr: Mapped[str | None] = mapped_column(String(30))
    # No FK: older years use codes that are not in this year's list.
    afgkode: Mapped[int | None] = mapped_column(Integer)
    afgroede: Mapped[str | None] = mapped_column(String(200))
    imk_areal: Mapped[float | None] = mapped_column(Numeric(10, 2))
    gb_anmeldt: Mapped[float | None] = mapped_column(Numeric(10, 2))
    markblok: Mapped[str | None] = mapped_column(String(20))
    geometri = mapped_column(
        Geometry("MULTIPOLYGON", srid=SRID, spatial_index=False), nullable=False
    )
    areal_ha: Mapped[float] = mapped_column(Numeric(10, 4), Computed(AREA_HA, persisted=True))
    hentet: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Jordstykke(Base):
    """A cadastral parcel near the farm's fields, copied from Datafordeler (B1).

    valgt = part of the farm's property. Parcels fetched but not chosen are kept as candidates.
    """

    __tablename__ = "jordstykke"
    __table_args__ = (
        UniqueConstraint("bedrift_id", "ejerlavskode", "matrikelnummer"),
        CheckConstraint("ST_IsValid(geometri)", name="jordstykke_geometri_gyldig"),
        Index("ix_jordstykke_geometri", "geometri", postgresql_using="gist"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    bedrift_id: Mapped[int] = mapped_column(ForeignKey("bedrift.id"), index=True)
    ejerlavskode: Mapped[int] = mapped_column(Integer)
    matrikelnummer: Mapped[str] = mapped_column(String(20))
    bfe_nr: Mapped[int | None] = mapped_column(BigInteger)
    kommunekode: Mapped[str | None] = mapped_column(String(4))
    geometri = mapped_column(
        Geometry("MULTIPOLYGON", srid=SRID, spatial_index=False), nullable=False
    )
    areal_ha: Mapped[float] = mapped_column(Numeric(10, 4), Computed(AREA_HA, persisted=True))
    valgt: Mapped[bool] = mapped_column(Boolean, default=False)
    kilde: Mapped[str] = mapped_column(String(50), default="datafordeler")
    hentet: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


# --- details per kind of field work (1:1 with aktivitet) ---


class AktivitetJordbearbejdning(Base):
    __tablename__ = "aktivitet_jordbearbejdning"
    __table_args__ = (
        CheckConstraint(
            "dybde_cm IS NULL OR dybde_cm BETWEEN 0 AND 100", name="jordbearbejdning_dybde"
        ),
        CheckConstraint(
            "art IS NULL OR " + _in("art", TILLAGE_KINDS), name="jordbearbejdning_art_kendt"
        ),
    )

    aktivitet_id: Mapped[int] = mapped_column(
        ForeignKey("aktivitet.id", ondelete="CASCADE"), primary_key=True
    )
    redskab: Mapped[str] = mapped_column(String(100))
    dybde_cm: Mapped[int | None] = mapped_column(Integer)
    vender_jord: Mapped[bool | None] = mapped_column(Boolean)
    art: Mapped[str | None] = mapped_column(String(20))  # P10: TILLAGE_KINDS


class AktivitetSaaning(Base):
    __tablename__ = "aktivitet_saaning"

    aktivitet_id: Mapped[int] = mapped_column(
        ForeignKey("aktivitet.id", ondelete="CASCADE"), primary_key=True
    )
    afgroede_kode: Mapped[int | None] = mapped_column(ForeignKey("afgroede.kode"))
    sort: Mapped[str | None] = mapped_column(String(100))
    udsaed_maengde: Mapped[float | None] = mapped_column(Numeric(10, 2))
    udsaed_enhed: Mapped[str | None] = mapped_column(String(20))
    parti: Mapped[str | None] = mapped_column(String(100))
    raekkeafstand_cm: Mapped[int | None] = mapped_column(Integer)


class AktivitetGoedning(Base):
    """Nutrients per ha, worked out from the inputs when registered (kept as they were then)."""

    __tablename__ = "aktivitet_goedning"

    aktivitet_id: Mapped[int] = mapped_column(
        ForeignKey("aktivitet.id", ondelete="CASCADE"), primary_key=True
    )
    n_kg_ha: Mapped[float] = mapped_column(Numeric(8, 2), default=0)
    p_kg_ha: Mapped[float] = mapped_column(Numeric(8, 2), default=0)
    k_kg_ha: Mapped[float] = mapped_column(Numeric(8, 2), default=0)


class AktivitetSproejtning(Base):
    __tablename__ = "aktivitet_sproejtning"

    aktivitet_id: Mapped[int] = mapped_column(
        ForeignKey("aktivitet.id", ondelete="CASCADE"), primary_key=True
    )
    formaal: Mapped[str | None] = mapped_column(String(200))  # weeds, pest or disease
    vand_l_ha: Mapped[float | None] = mapped_column(Numeric(8, 1))


class AktivitetHoest(Base):
    __tablename__ = "aktivitet_hoest"
    __table_args__ = (
        CheckConstraint(_in("metode", HARVEST_METHODS), name="hoest_metode_kendt"),
        CheckConstraint(_in("halm_metode", HARVEST_METHODS), name="hoest_halm_metode_kendt"),
    )

    aktivitet_id: Mapped[int] = mapped_column(
        ForeignKey("aktivitet.id", ondelete="CASCADE"), primary_key=True
    )
    maengde_t: Mapped[float | None] = mapped_column(Numeric(10, 2))
    vand_pct: Mapped[float | None] = mapped_column(Numeric(4, 1))
    metode: Mapped[str] = mapped_column(String(10), default="skoen")
    # straw (D5): bales x tonnes per bale, or tonnes in all; the method kept for a later weighing
    halm_baller: Mapped[int | None] = mapped_column(Integer)
    halm_t_balle: Mapped[float | None] = mapped_column(Numeric(6, 3))
    halm_t: Mapped[float | None] = mapped_column(Numeric(10, 2))
    halm_metode: Mapped[str | None] = mapped_column(String(10))


class Jordproeve(Base):
    """A soil sample (V4): where (a point, or only the field), when, and the lab's figures:
    Rt (reaction figure, about pH + 0.5), Pt, Kt, Mgt (phosphorus, potassium, magnesium figures)
    and humus %."""

    __tablename__ = "jordproeve"
    __table_args__ = (
        CheckConstraint("kilde IN ('fil', 'manuel')", name="jordproeve_kilde_kendt"),
        CheckConstraint("rt IS NULL OR rt BETWEEN 3 AND 10", name="jordproeve_rt"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    bedrift_id: Mapped[int] = mapped_column(
        ForeignKey("bedrift.id"), index=True, server_default=text("aktuel_bedrift()")
    )
    mark_id: Mapped[int | None] = mapped_column(ForeignKey("mark.id"), index=True)
    proeve_nr: Mapped[str | None] = mapped_column(String(50))
    dato: Mapped[date | None] = mapped_column(Date)
    punkt = mapped_column(Geometry("POINT", srid=SRID, spatial_index=False), nullable=True)
    rt: Mapped[float | None] = mapped_column(Numeric(4, 1))
    pt: Mapped[float | None] = mapped_column(Numeric(5, 1))
    kt: Mapped[float | None] = mapped_column(Numeric(5, 1))
    mgt: Mapped[float | None] = mapped_column(Numeric(5, 1))
    humus_pct: Mapped[float | None] = mapped_column(Numeric(4, 1))
    kilde: Mapped[str] = mapped_column(String(20), server_default="manuel")
    filnavn: Mapped[str | None] = mapped_column(String(200))
    note: Mapped[str | None] = mapped_column(Text)
    registreret_af: Mapped[int | None] = mapped_column(ForeignKey("bruger.id", ondelete="SET NULL"))
    oprettet: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class VejrDoegn(Base):
    """One daily value from a DMI station (V5): shared by all farms, one row per parameter."""

    __tablename__ = "vejr_doegn"

    station_id: Mapped[str] = mapped_column(String(10), primary_key=True)
    dato: Mapped[date] = mapped_column(Date, primary_key=True)
    parameter: Mapped[str] = mapped_column(String(40), primary_key=True)
    vaerdi: Mapped[float] = mapped_column(Numeric(8, 2))
    hentet: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Udbytte(Base):
    """A yield typed in for a field and year (V6): years before harvests were registered here."""

    __tablename__ = "udbytte"
    __table_args__ = (
        UniqueConstraint("mark_id", "aar", "afgroede_kode", name="udbytte_en_pr_aar"),
        CheckConstraint("t_ha > 0 AND t_ha < 200", name="udbytte_t_ha"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    bedrift_id: Mapped[int] = mapped_column(
        ForeignKey("bedrift.id"), index=True, server_default=text("aktuel_bedrift()")
    )
    mark_id: Mapped[int] = mapped_column(ForeignKey("mark.id"))
    aar: Mapped[int] = mapped_column(Integer)
    afgroede_kode: Mapped[int] = mapped_column(ForeignKey("afgroede.kode"))
    t_ha: Mapped[float] = mapped_column(Numeric(6, 2))
    vand_pct: Mapped[float | None] = mapped_column(Numeric(4, 1))
    metode: Mapped[str] = mapped_column(String(10), server_default="skoen")
    note: Mapped[str | None] = mapped_column(Text)
    registreret_af: Mapped[int | None] = mapped_column(ForeignKey("bruger.id", ondelete="SET NULL"))
    oprettet: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class StatistikUdbytte(Base):
    """National or regional average yield (Danmarks Statistik), shared by all farms."""

    __tablename__ = "statistik_udbytte"

    kilde: Mapped[str] = mapped_column(String(20), primary_key=True)
    omraade: Mapped[str] = mapped_column(String(100), primary_key=True)
    afgroede: Mapped[str] = mapped_column(String(100), primary_key=True)
    aar: Mapped[int] = mapped_column(Integer, primary_key=True)
    hkg_ha: Mapped[float] = mapped_column(Numeric(6, 1))
    hentet: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class MarkTerraen(Base):
    """Terrain of a field in a season (V3), worked out from Danmarks Højdemodel."""

    __tablename__ = "mark_terraen"

    mark_version_id: Mapped[int] = mapped_column(
        ForeignKey("mark_version.id", ondelete="CASCADE"), primary_key=True
    )
    celle_m: Mapped[float] = mapped_column(Numeric(4, 1))
    hoejde_middel: Mapped[float | None] = mapped_column(Numeric(6, 2))
    hoejde_min: Mapped[float | None] = mapped_column(Numeric(6, 2))
    hoejde_max: Mapped[float | None] = mapped_column(Numeric(6, 2))
    haeldning_middel_pct: Mapped[float | None] = mapped_column(Numeric(5, 1))
    haeldning_max_pct: Mapped[float | None] = mapped_column(Numeric(5, 1))
    lavning_pct: Mapped[float | None] = mapped_column(Numeric(5, 1))
    lavning_ha: Mapped[float | None] = mapped_column(Numeric(8, 2))
    lavning_dybde_m: Mapped[float | None] = mapped_column(Numeric(5, 2))
    beregnet: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class MarkFakta(Base):
    """Facts about a field in a season from SGAV's open maps (V1, V2, V10): soil (JB), peaty
    lowland, the N limit of the 2027 regulation, and the crops reported there in earlier years."""

    __tablename__ = "mark_fakta"

    mark_version_id: Mapped[int] = mapped_column(
        ForeignKey("mark_version.id", ondelete="CASCADE"), primary_key=True
    )
    jordbund: Mapped[list | None] = mapped_column(JSONB)
    dominerende_jb: Mapped[int | None] = mapped_column(Integer)
    jb_kilde: Mapped[str | None] = mapped_column(String(60))
    lavbund_pct: Mapped[float | None] = mapped_column(Numeric(5, 1))
    udledgr_kg_ha: Mapped[float | None] = mapped_column(Numeric(6, 1))
    retention_pct: Mapped[float | None] = mapped_column(
        Numeric(5, 1)
    )  # N retained before the coast
    kvote_kg: Mapped[float | None] = mapped_column(Numeric(10, 1))
    kystvand: Mapped[str | None] = mapped_column(String(120))
    historik: Mapped[list | None] = mapped_column(JSONB)
    hentet: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class VidensKilde(Base):
    """A source in the knowledge base (V11): trials, statistics, reports, with their licence."""

    __tablename__ = "videns_kilde"

    id: Mapped[int] = mapped_column(primary_key=True)
    noegle: Mapped[str] = mapped_column(String(60), unique=True)
    navn: Mapped[str] = mapped_column(String(300))
    url: Mapped[str | None] = mapped_column(String(500))
    licens: Mapped[str | None] = mapped_column(String(60))
    kommerciel_brug: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    hentet: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    note: Mapped[str | None] = mapped_column(Text)


class ForsoegUdbytte(Base):
    """One yield from a field trial (V11): crop, variety, year, place, organic or not, t per ha."""

    __tablename__ = "forsoeg_udbytte"
    __table_args__ = (UniqueConstraint("kilde_id", "ekstern_id", name="forsoeg_udbytte_en_gang"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    kilde_id: Mapped[int] = mapped_column(ForeignKey("videns_kilde.id", ondelete="CASCADE"))
    ekstern_id: Mapped[str] = mapped_column(String(60))
    afgroede_kode: Mapped[int | None] = mapped_column(ForeignKey("afgroede.kode"), index=True)
    afgroede_tekst: Mapped[str] = mapped_column(String(120))
    sort: Mapped[str | None] = mapped_column(String(120))
    aar: Mapped[int] = mapped_column(Integer)
    sted: Mapped[str | None] = mapped_column(String(120))
    dyrkningsform: Mapped[str | None] = mapped_column(String(10))  # oeko / konv
    udbytte_t_ha: Mapped[float] = mapped_column(Numeric(7, 2))
    vand_pct: Mapped[float | None] = mapped_column(Numeric(5, 1))
    jord: Mapped[str | None] = mapped_column(String(200))


PRICE_FORMS = ("frit", "kontrakt", "tilbud")


class Scenarie(Base):
    """A scenario (V19): a choice of crop per field for a season, compared with the plan."""

    __tablename__ = "scenarie"

    id: Mapped[int] = mapped_column(primary_key=True)
    bedrift_id: Mapped[int] = mapped_column(
        ForeignKey("bedrift.id"), index=True, server_default=text("aktuel_bedrift()")
    )
    saeson: Mapped[int] = mapped_column(Integer)
    navn: Mapped[str] = mapped_column(String(200))
    note: Mapped[str | None] = mapped_column(Text)
    oprettet: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ScenarieMark(Base):
    __tablename__ = "scenarie_mark"

    scenarie_id: Mapped[int] = mapped_column(
        ForeignKey("scenarie.id", ondelete="CASCADE"), primary_key=True
    )
    # one row per dyrkningsområde (migration 0051); mark_id is the area's markgrænse
    omraade_id: Mapped[int] = mapped_column(
        ForeignKey("dyrkningsomraade.id", ondelete="CASCADE"), primary_key=True
    )
    mark_id: Mapped[int] = mapped_column(ForeignKey("mark.id", ondelete="CASCADE"))
    afgroede_kode: Mapped[int | None] = mapped_column(ForeignKey("afgroede.kode"))
    vandes: Mapped[bool] = mapped_column(server_default=text("false"))
    efterafgroede: Mapped[bool] = mapped_column(server_default=text("false"))


class Skabelon(Base):
    """The farm's own template (S2): a crop's work steps. The standards are in skabeloner.py."""

    __tablename__ = "skabelon"
    __table_args__ = (
        CheckConstraint(
            _in("dyrkningsform", ("oekologisk", "konventionel")),
            name="skabelon_dyrkningsform_kendt",
        ),
        UniqueConstraint("bedrift_id", "navn", name="skabelon_et_navn"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    bedrift_id: Mapped[int] = mapped_column(
        ForeignKey("bedrift.id"), index=True, server_default=text("aktuel_bedrift()")
    )
    navn: Mapped[str] = mapped_column(String(100))
    afgroede_kode: Mapped[int] = mapped_column(ForeignKey("afgroede.kode"))
    dyrkningsform: Mapped[str] = mapped_column(String(20))
    regenerativ: Mapped[bool] = mapped_column(Boolean, server_default=text("false"), default=False)
    note: Mapped[str | None] = mapped_column(String(500))
    oprettet: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SkabelonTrin(Base):
    __tablename__ = "skabelon_trin"
    __table_args__ = (
        CheckConstraint(_in("type", ACTIVITY_TYPES), name="skabelon_trin_type_kendt"),
        CheckConstraint(
            "art IS NULL OR " + _in("art", TILLAGE_KINDS), name="skabelon_trin_art_kendt"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    skabelon_id: Mapped[int] = mapped_column(
        ForeignKey("skabelon.id", ondelete="CASCADE"), index=True
    )
    type: Mapped[str] = mapped_column(String(30))
    fra_dag: Mapped[int] = mapped_column(Integer)
    fra_maaned: Mapped[int] = mapped_column(Integer)
    til_dag: Mapped[int] = mapped_column(Integer)
    til_maaned: Mapped[int] = mapped_column(Integer)
    aar_foer: Mapped[bool] = mapped_column(Boolean, default=False)  # the year before the harvest
    maskintype: Mapped[str | None] = mapped_column(String(30))
    maskine_id: Mapped[int | None] = mapped_column(ForeignKey("maskine.id", ondelete="SET NULL"))
    input_id: Mapped[int | None] = mapped_column(ForeignKey("input.id", ondelete="SET NULL"))
    dosis_pr_ha: Mapped[Decimal | None] = mapped_column(Numeric(12, 3))
    note: Mapped[str | None] = mapped_column(String(200))
    art: Mapped[str | None] = mapped_column(String(20))  # P10: the kind of tillage


class StatistikPris(Base):
    """Danmarks Statistik's monthly sales price for a crop (V18), shared by all farms."""

    __tablename__ = "statistik_pris"

    kilde: Mapped[str] = mapped_column(String(20), primary_key=True)
    produkt: Mapped[str] = mapped_column(String(100), primary_key=True)
    dyrkningsform: Mapped[str] = mapped_column(String(10), primary_key=True)  # konv / oeko
    maaned: Mapped[date] = mapped_column(Date, primary_key=True)  # the first of the month
    kr_pr_t: Mapped[float] = mapped_column(Numeric(10, 2))
    hentet: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Aftager(Base):
    """A buyer of the farm's crops (V17): a mill, a feed company, a neighbour."""

    __tablename__ = "aftager"
    __table_args__ = (UniqueConstraint("bedrift_id", "navn", name="aftager_navn_en_gang"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    bedrift_id: Mapped[int] = mapped_column(
        ForeignKey("bedrift.id"), index=True, server_default=text("aktuel_bedrift()")
    )
    navn: Mapped[str] = mapped_column(String(200))
    note: Mapped[str | None] = mapped_column(Text)
    oprettet: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Salgspris(Base):
    """A price for a crop on a day (V17): free sale, a contract or an offer, from a buyer or not."""

    __tablename__ = "salgspris"
    __table_args__ = (
        CheckConstraint("kr_pr_t > 0", name="salgspris_positiv"),
        CheckConstraint(_in("form", PRICE_FORMS), name="salgspris_form_kendt"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    bedrift_id: Mapped[int] = mapped_column(
        ForeignKey("bedrift.id"), index=True, server_default=text("aktuel_bedrift()")
    )
    afgroede_kode: Mapped[int] = mapped_column(ForeignKey("afgroede.kode"), index=True)
    aftager_id: Mapped[int | None] = mapped_column(ForeignKey("aftager.id", ondelete="SET NULL"))
    dato: Mapped[date] = mapped_column(Date)
    kr_pr_t: Mapped[float] = mapped_column(Numeric(10, 2))
    form: Mapped[str] = mapped_column(String(20), server_default="frit")
    kvalitet: Mapped[str | None] = mapped_column(String(200))
    note: Mapped[str | None] = mapped_column(Text)
    registreret_af: Mapped[int | None] = mapped_column(ForeignKey("bruger.id", ondelete="SET NULL"))
    oprettet: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


SPOR_KILDER = ("app", "gpx", "aog_fil", "aog_live")


class Spor(Base):
    """A GPS track: one recording (the phone in the cab, a file, later AgOpenGPS). The points are
    the source; the line and a pass's covered surface are worked out from them."""

    __tablename__ = "spor"
    __table_args__ = (
        CheckConstraint(_in("kilde", SPOR_KILDER), name="spor_kilde_kendt"),
        UniqueConstraint("bedrift_id", "klient_uuid", name="spor_klient_uuid_bedrift"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    # the farm it belongs to: the active farm by default (migration 0017, row-level security)
    bedrift_id: Mapped[int] = mapped_column(
        ForeignKey("bedrift.id"), index=True, server_default=text("aktuel_bedrift()")
    )
    klient_uuid: Mapped[str] = mapped_column(String(64))  # unique per farm
    kilde: Mapped[str] = mapped_column(String(20), default="app")
    enhed: Mapped[str | None] = mapped_column(String(100))
    # the planned pass it was started from (a hint; the link that counts is aktivitet_spor)
    aktivitet_id: Mapped[int | None] = mapped_column(
        ForeignKey("aktivitet.id", ondelete="SET NULL"), index=True
    )
    start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    slut: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    afsluttet: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    linje = mapped_column(Geometry("MULTILINESTRING", srid=SRID, spatial_index=False))
    registreret_af: Mapped[int | None] = mapped_column(ForeignKey("bruger.id", ondelete="SET NULL"))
    oprettet: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SporPunkt(Base):
    """One GPS position. Sensor fields are empty from a phone (unknown) and filled by the
    technical setup (RTK fix, lift arms down, sections, PTO)."""

    __tablename__ = "spor_punkt"

    spor_id: Mapped[int] = mapped_column(
        ForeignKey("spor.id", ondelete="CASCADE"), primary_key=True
    )
    nr: Mapped[int] = mapped_column(Integer, primary_key=True)  # the device's order
    tid: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    punkt = mapped_column(Geometry("POINT", srid=SRID, spatial_index=False), nullable=False)
    hastighed_kmt: Mapped[float | None] = mapped_column(Numeric(5, 1))
    retning: Mapped[float | None] = mapped_column(Numeric(5, 1))
    noejagtighed_m: Mapped[float | None] = mapped_column(Numeric(7, 1))
    fix: Mapped[str | None] = mapped_column(String(20))  # gps, dgps, rtk_float, rtk_fixed
    redskab_nede: Mapped[bool | None] = mapped_column(Boolean)
    sektioner: Mapped[int | None] = mapped_column(Integer)  # bitmask, section 1 = bit 0
    pto_omdr: Mapped[int | None] = mapped_column(Integer)


class AktivitetSpor(Base):
    """A pass whose surface was worked out from a track: with what width, and what came of it."""

    __tablename__ = "aktivitet_spor"

    aktivitet_id: Mapped[int] = mapped_column(ForeignKey("aktivitet.id"), primary_key=True)
    spor_id: Mapped[int] = mapped_column(ForeignKey("spor.id"), index=True)
    arbejdsbredde_m: Mapped[float] = mapped_column(Numeric(5, 2))
    km: Mapped[float | None] = mapped_column(Numeric(8, 2))
    koerselstid_s: Mapped[int | None] = mapped_column(Integer)
    arbejdstid_s: Mapped[int | None] = mapped_column(Integer)
    punkter_brugt: Mapped[int | None] = mapped_column(Integer)


DETAIL_MODELS = {
    "jordbearbejdning": AktivitetJordbearbejdning,
    "saaning": AktivitetSaaning,
    "goedskning": AktivitetGoedning,
    "sproejtning": AktivitetSproejtning,
    "hoest": AktivitetHoest,
}


class Vanding(Base):
    """An irrigation given to a field (V24): counted in the water balance and the plan's cost."""

    __tablename__ = "vanding"
    __table_args__ = (CheckConstraint("mm > 0 AND mm <= 200", name="vanding_mm_rimelig"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    bedrift_id: Mapped[int] = mapped_column(
        ForeignKey("bedrift.id"), index=True, server_default=text("aktuel_bedrift()")
    )
    mark_id: Mapped[int] = mapped_column(ForeignKey("mark.id", ondelete="CASCADE"), index=True)
    dato: Mapped[date] = mapped_column(Date)
    mm: Mapped[Decimal] = mapped_column(Numeric(5, 1))
    note: Mapped[str | None] = mapped_column(String(200))
    oprettet: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Antagelse(Base):
    """A model assumption the farm has changed (V25); others are antagelser.py's standards."""

    __tablename__ = "antagelse"
    __table_args__ = (UniqueConstraint("bedrift_id", "noegle", name="antagelse_en_pr_noegle"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    bedrift_id: Mapped[int] = mapped_column(
        ForeignKey("bedrift.id"), index=True, server_default=text("aktuel_bedrift()")
    )
    noegle: Mapped[str] = mapped_column(String(60))
    vaerdi: Mapped[Decimal] = mapped_column(Numeric(12, 3))
    begrundelse: Mapped[str | None] = mapped_column(String(300))
    aendret_af: Mapped[int | None] = mapped_column(ForeignKey("bruger.id", ondelete="SET NULL"))
    aendret: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


NOTE_TOPICS = ("ukrudt", "sygdom", "skadedyr", "vand", "andet")


class Notat(Base):
    """A note from a field walk (D7): text, the date, maybe a topic, a point and photos (D9).

    The point decides the area: a point inside an area of the season links the note to it and its
    field; a point outside every field is kept without an area. `klient_uuid` is the phone's own id
    for a note from the camera: sent twice, it is still one note.
    """

    __tablename__ = "notat"
    __table_args__ = (
        CheckConstraint(_in("emne", NOTE_TOPICS), name="notat_emne_kendt"),
        UniqueConstraint("bedrift_id", "klient_uuid", name="notat_sendt_en_gang"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    bedrift_id: Mapped[int] = mapped_column(
        ForeignKey("bedrift.id"), index=True, server_default=text("aktuel_bedrift()")
    )
    saeson: Mapped[int] = mapped_column(Integer, index=True)
    dato: Mapped[date] = mapped_column(Date)
    tekst: Mapped[str] = mapped_column(Text)
    punkt = mapped_column(Geometry("POINT", srid=SRID, spatial_index=False), nullable=True)
    mark_id: Mapped[int | None] = mapped_column(
        ForeignKey("mark.id", ondelete="SET NULL"), index=True
    )
    omraade_id: Mapped[int | None] = mapped_column(
        ForeignKey("dyrkningsomraade.id", ondelete="SET NULL")
    )
    emne: Mapped[str | None] = mapped_column(String(20))
    klient_uuid: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    oprettet_af: Mapped[int | None] = mapped_column(ForeignKey("bruger.id", ondelete="SET NULL"))
    oprettet: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    fotos: Mapped[list["NotatFoto"]] = relationship(
        order_by="NotatFoto.id", cascade="all, delete-orphan", passive_deletes=True
    )
    artsbud: Mapped[list["NotatArtsbud"]] = relationship(
        order_by="NotatArtsbud.nr", cascade="all, delete-orphan", passive_deletes=True
    )

    @property
    def foto(self) -> bytes | None:
        return self.fotos[0].billede if self.fotos else None


class NotatFoto(Base):
    """A photo of a note, scaled down (at most 2000 px) as JPEG without EXIF, so no position or
    camera data leaves with it."""

    __tablename__ = "notat_foto"
    __table_args__ = (UniqueConstraint("notat_id", "klient_uuid", name="notat_foto_sendt_en_gang"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    notat_id: Mapped[int] = mapped_column(ForeignKey("notat.id", ondelete="CASCADE"), index=True)
    klient_uuid: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    billede: Mapped[bytes] = mapped_column(LargeBinary)


class NotatArtsbud(Base):
    """Pl@ntNet's best guesses for a note's photos (D10), best first. Asking again replaces them."""

    __tablename__ = "notat_artsbud"
    __table_args__ = (UniqueConstraint("notat_id", "nr", name="notat_artsbud_nr"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    notat_id: Mapped[int] = mapped_column(ForeignKey("notat.id", ondelete="CASCADE"), index=True)
    nr: Mapped[int] = mapped_column(Integer)
    latin: Mapped[str] = mapped_column(String(200))
    dansk: Mapped[str | None] = mapped_column(String(200))
    procent: Mapped[int] = mapped_column(Integer)
    hentet: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Kvaelstofkurve(Base):
    """The farm's own nitrogen response for a crop profile and farming form (P10), fitted to
    measured points (kvaelstofkurver.py); it replaces the assumed curve until reset."""

    __tablename__ = "kvaelstofkurve"
    __table_args__ = (
        UniqueConstraint("bedrift_id", "profil", "form", name="kvaelstofkurve_en_pr_afgroede"),
        CheckConstraint("form IN ('oeko', 'konv')", name="kvaelstofkurve_form"),
        CheckConstraint(
            "model IN ('kvadratisk_plateau', 'mitscherlich', 'parabel')",
            name="kvaelstofkurve_model",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    bedrift_id: Mapped[int] = mapped_column(
        ForeignKey("bedrift.id"), index=True, server_default=text("aktuel_bedrift()")
    )
    profil: Mapped[str] = mapped_column(String(40))
    form: Mapped[str] = mapped_column(String(4))
    model: Mapped[str] = mapped_column(String(30))
    y0: Mapped[Decimal] = mapped_column(Numeric(8, 3))
    ymax: Mapped[Decimal] = mapped_column(Numeric(8, 3))
    n_param: Mapped[Decimal] = mapped_column(Numeric(7, 1))
    r2: Mapped[Decimal | None] = mapped_column(Numeric(6, 4))
    punkter: Mapped[list] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    note: Mapped[str | None] = mapped_column(String(300))
    aendret: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class SatellitBillede(Base):
    """One day of satellite data for a cluster of nearby fields (V7): a PostGIS raster on a fixed
    10 m grid in EPSG:25832, one band per index (Sentinel-2: NDVI, NDRE, NDMI; Sentinel-1: VH and VV
    in dB). Clouds and everything outside the fields are "no data". `klynge` is a hash of the
    cluster's fields and boundaries: a changed boundary is a new cluster, fetched again."""

    __tablename__ = "satellit_billede"
    __table_args__ = (
        CheckConstraint("kilde IN ('s2', 's1', 'rgb')", name="satellit_billede_kilde"),
        UniqueConstraint(
            "bedrift_id", "saeson", "kilde", "klynge", "dato", name="satellit_billede_en_gang"
        ),
        Index("ix_satellit_billede_mark_ids", "mark_ids", postgresql_using="gin"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    bedrift_id: Mapped[int] = mapped_column(
        ForeignKey("bedrift.id"), index=True, server_default=text("aktuel_bedrift()")
    )
    saeson: Mapped[int] = mapped_column(Integer)
    kilde: Mapped[str] = mapped_column(String(3))  # s2, s1, rgb (V7b)
    dato: Mapped[date] = mapped_column(Date)
    klynge: Mapped[str] = mapped_column(String(64))
    mark_ids: Mapped[list[int]] = mapped_column(ARRAY(Integer))
    raster = mapped_column(Raster(spatial_index=False), nullable=False)


class SatellitPunkt(Base):
    """A point on a field the user keeps, to follow its time series (V7)."""

    __tablename__ = "satellit_punkt"

    id: Mapped[int] = mapped_column(primary_key=True)
    bedrift_id: Mapped[int] = mapped_column(
        ForeignKey("bedrift.id"), index=True, server_default=text("aktuel_bedrift()")
    )
    mark_id: Mapped[int] = mapped_column(ForeignKey("mark.id", ondelete="CASCADE"), index=True)
    navn: Mapped[str] = mapped_column(String(60))
    punkt = mapped_column(Geometry("POINT", srid=SRID, spatial_index=False), nullable=False)
    oprettet: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SatellitKoersel(Base):
    """A fetch from Copernicus (V7). `hentet` says how far each cluster and source was fetched
    ("saeson:kilde:klynge" -> ISO date), so the next run asks only for what is new."""

    __tablename__ = "satellit_koersel"

    id: Mapped[int] = mapped_column(primary_key=True)
    bedrift_id: Mapped[int] = mapped_column(
        ForeignKey("bedrift.id"), index=True, server_default=text("aktuel_bedrift()")
    )
    start: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    slut: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    billeder: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    fejl: Mapped[str | None] = mapped_column(Text)
    credits: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    hentet: Mapped[dict] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))


class PlanTrin(Base):
    """A planning step approved for a season (P10 part 5), with a fingerprint of that step and the
    earlier ones (proces.py): when one of them changes, the step must be checked again."""

    __tablename__ = "plan_trin"
    __table_args__ = (
        UniqueConstraint("bedrift_id", "saeson", "trin", name="plan_trin_en_pr_saeson"),
        CheckConstraint("trin BETWEEN 1 AND 5", name="plan_trin_trin"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    bedrift_id: Mapped[int] = mapped_column(
        ForeignKey("bedrift.id"), index=True, server_default=text("aktuel_bedrift()")
    )
    saeson: Mapped[int] = mapped_column(Integer)
    trin: Mapped[int] = mapped_column(Integer)
    aftryk: Mapped[dict] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    godkendt: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    bruger_id: Mapped[int | None] = mapped_column(ForeignKey("bruger.id", ondelete="SET NULL"))


class Markblok(Base):
    """A field block from Landbrugsstyrelsen (markblok): land bounded by fixed features (roads,
    hedges, ditches) that fields lie in. Fetched per year around the farm's fields
    (markblokke.py)."""

    __tablename__ = "markblok"
    __table_args__ = (
        UniqueConstraint("bedrift_id", "aar", "markbloknr", name="markblok_en_pr_aar"),
        Index("ix_markblok_geometri", "geometri", postgresql_using="gist"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    bedrift_id: Mapped[int] = mapped_column(
        ForeignKey("bedrift.id"), index=True, server_default=text("aktuel_bedrift()")
    )
    aar: Mapped[int] = mapped_column(Integer)
    markbloknr: Mapped[str] = mapped_column(String(20))
    type: Mapped[str | None] = mapped_column(String(40))
    gb_areal_ha: Mapped[Decimal | None] = mapped_column(Numeric(10, 4))
    geometri = mapped_column(
        Geometry("MULTIPOLYGON", srid=SRID, spatial_index=False), nullable=False
    )
    hentet: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Hydrant(Base):
    """A water hydrant for irrigation, placed by hand on the map (PO 2026-12-13)."""

    __tablename__ = "hydrant"

    id: Mapped[int] = mapped_column(primary_key=True)
    bedrift_id: Mapped[int] = mapped_column(
        ForeignKey("bedrift.id"), index=True, server_default=text("aktuel_bedrift()")
    )
    navn: Mapped[str] = mapped_column(String(60))
    note: Mapped[str | None] = mapped_column(String(500))
    punkt = mapped_column(Geometry("POINT", srid=SRID, spatial_index=False), nullable=False)
    oprettet: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
