"""Area subsidies (V8): which schemes a plan meets or nearly meets, with kroner and what is missing.

Rates and rules are versioned per application year (RATES) with the source they come from. A plan
year without its own rates uses the newest earlier year, and the page warns about it. The rules are
a simplified reading of the fact sheets and orders: they help plan, they do not replace the
fællesskema's own checks.
"""

from dataclasses import dataclass, field
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister.models import Afgroede

SGAV_RATES_2026 = (
    "https://www.sgav.dk/alle-nyheder/nyheder/2026/nov/se-tilskudssatserne-for-grundbetaling-"
    "bio-ordninger-og-stivelseskartofler-i-ansoegningsaaret-2026"
)


@dataclass(frozen=True)
class Rates:
    aar: int
    kilde: str  # where the rates are published
    kilde_tekst: str
    endelige: bool  # final rates (paid out), not the expected ones
    kr_ha: dict  # scheme -> kr/ha
    regler: dict  # scheme -> (text, url)


RATES = {
    2026: Rates(
        2026,
        SGAV_RATES_2026,
        "SGAV: endelige satser for ansøgningsåret 2026 (6.11.2026), 7,4755 kr./EUR",
        True,
        {
            "grundbetaling": Decimal("1577.41"),
            "stivelseskartofler": Decimal("216.57"),
            "oeko_basis": Decimal("1693.28"),
            "oeko_omlaegning": Decimal("1982.03"),
            "oeko_kvaelstof": Decimal("717.50"),
            "oeko_frugt": Decimal("4415.03"),
            "miljoegraes": Decimal("1881.43"),
            "varieret": Decimal("771.40"),
            "ekstensivering": Decimal("1828.73"),
            "ekstensivering_tillaeg": Decimal("1956.64"),
        },
        {
            "grundbetaling": (
                "BEK nr. 1363 af 25.11.2025 (grundbetaling 2026)",
                "https://www.lovtidende.dk/api/pdf/253748",
            ),
            "varieret": (
                "Faktaark varieret planteproduktion 2026 (SGAV, januar 2026)",
                "https://lbst.dk/tilskud-selvbetjening/tilskudsguiden",
            ),
            "oeko": (
                "Faktaark økologisk arealstøtte 2026 (SGAV, januar 2026)",
                "https://lbst.dk/tilskud-selvbetjening/tilskudsguiden",
            ),
            "ekstensivering": (
                "Faktaark midlertidig ekstensivering 2026 (SGAV, januar 2026)",
                "https://lbst.dk/tilskud-selvbetjening/tilskudsguiden",
            ),
        },
    ),
}

MIN_FARM_HA = Decimal("2.00")  # grundbetaling § 10
MIN_FIELD_HA = Decimal("0.30")  # grundbetaling § 11
MIN_SCHEME_HA = Decimal("0.30")  # the bio-schemes: at least 0.30 ha in all
NO_CATEGORY = "(afgrøden har ingen kategori)"
FALLOW = {310, 324, 342}  # brak, slåning; blomsterbrak; bestøverbrak
STARCH_POTATO = 151
# varieret planteproduktion: crops for food and protein feed, never grass, maize, rape or cereals.
# A simplified list from the fact sheet; SGAV's crop table is the full answer.
VARIED_GROUPS = {"baelgsaed", "kartofler", "roer", "groentsager"}
VARIED_EXTRA = {124, 215}  # spinach seed, pea whole-crop
VARIED_NOT = {281}  # swedes count as rape
GLM10_PCT = Decimal(4)  # non-productive share of the arable area
GLM10_EXEMPT_HA = Decimal(10)  # farms with less arable land are exempt

MET, NEAR, NO, UNKNOWN = "opfyldt", "næsten", "ikke opfyldt", "kan ikke vurderes"


@dataclass
class Field:
    mark_id: int
    marknr: str
    areal_ha: Decimal
    kode: int | None
    afgroede: str | None = None
    gruppe: str | None = None
    kategori: str | None = None
    omdrift: bool = False
    grundbetaling: bool = False


@dataclass
class Scheme:
    key: str
    navn: str
    status: str
    ha: Decimal = Decimal(0)
    kr_ha: Decimal = Decimal(0)
    mangler: list = field(default_factory=list)  # what is missing to meet it
    noter: list = field(default_factory=list)  # conditions the app cannot check
    kilde: tuple | None = None

    @property
    def kr(self) -> Decimal:
        return (self.ha * self.kr_ha).quantize(Decimal(1))


@dataclass
class Overview:
    saeson: int
    rates: Rates
    oekologisk: bool
    ordninger: list
    grundbetaling_ha: Decimal
    omdrift_ha: Decimal

    @property
    def foraeldet(self) -> bool:
        return self.rates.aar != self.saeson

    @property
    def kr_opfyldt(self) -> Decimal:
        return sum((s.kr for s in self.ordninger if s.status == MET), Decimal(0))

    @property
    def kr_naesten(self) -> Decimal:
        return sum((s.kr for s in self.ordninger if s.status == NEAR), Decimal(0))


def rates_for(year: int) -> Rates:
    """The year's own rates, else the newest earlier year (else the oldest we have)."""
    earlier = [y for y in RATES if y <= year]
    return RATES[max(earlier) if earlier else min(RATES)]


def fields(db: Session, plan: list) -> list[Field]:
    """The plan's fields (markplan.FieldPlan) with what the crop table says about each crop."""
    info = {a.kode: a for a in db.scalars(select(Afgroede))}
    out = []
    for fp in plan:
        # per dyrkningsområde (PO 2026-12-13): a reported field has one crop
        f = Field(fp.id, fp.omraade or fp.marknr, Decimal(str(fp.areal_ha or 0)), fp.afgroede_kode)
        a = info.get(f.kode) if f.kode is not None else None
        if a is not None:
            f.afgroede, f.gruppe, f.kategori = a.navn, a.gruppe, a.kategori
            f.omdrift, f.grundbetaling = bool(a.omdrift), bool(a.grundbetaling)
        out.append(f)
    return out


def _ha(x: Decimal) -> str:
    return f"{x:.2f}".replace(".", ",")


def _pct(part: Decimal, whole: Decimal) -> Decimal:
    return (part * 100 / whole) if whole else Decimal(0)


def varied(f: Field) -> bool:
    if f.kode is None or f.kode in VARIED_NOT:
        return False
    return f.gruppe in VARIED_GROUPS or f.kode in VARIED_EXTRA


def _status(problems: list) -> str:
    return MET if not problems else NEAR if len(problems) == 1 else NO


def basic_payment(fs: list[Field], r: Rates) -> tuple[Scheme, list[Field]]:
    s = Scheme("grundbetaling", "Grundbetaling", MET, kr_ha=r.kr_ha["grundbetaling"])
    s.kilde = r.regler.get("grundbetaling")
    ok = []
    for f in fs:
        if f.kode is None:
            s.mangler.append(f"Mark {f.marknr}: ingen afgrøde")
        elif not f.grundbetaling:
            s.noter.append(f"Mark {f.marknr}: {f.afgroede} giver ikke grundbetaling")
        elif f.areal_ha < MIN_FIELD_HA:
            s.mangler.append(f"Mark {f.marknr}: {_ha(f.areal_ha)} ha, under {_ha(MIN_FIELD_HA)} ha")
        else:
            ok.append(f)
    s.ha = sum((f.areal_ha for f in ok), Decimal(0))
    if s.ha < MIN_FARM_HA:
        s.mangler.insert(0, f"I alt {_ha(s.ha)} ha: mindst {_ha(MIN_FARM_HA)} ha kræves")
        s.status = NEAR if s.ha else NO
    elif s.mangler:
        s.status = MET  # the fields that qualify are paid; the rest is listed
    s.noter.append(
        "Aktiv landbruger (§ 9): mindst 40 ha, højst 5.000 EUR i direkte støtte året før, "
        "tilmeldt Register for Gødningsregnskab eller økologisk"
    )
    s.noter.append("Mindst én landbrugsaktivitet, græs slås eller afgræsses 1.6.–25.10.")
    return s, ok


def varied_crops(fs: list[Field], paid: list[Field], r: Rates) -> Scheme:
    s = Scheme(
        "varieret", "Varieret planteproduktion (bio-ordning)", MET, kr_ha=r.kr_ha["varieret"]
    )
    s.kilde = r.regler.get("varieret")
    arable = [f for f in fs if f.omdrift]
    total = sum((f.areal_ha for f in arable), Decimal(0))
    if not total:
        s.status, s.mangler = NO, ["Intet omdriftsareal på planen"]
        return s
    cats: dict[str, Decimal] = {}
    for f in arable:
        if f.kategori and f.kategori != NO_CATEGORY:
            cats[f.kategori] = cats.get(f.kategori, Decimal(0)) + f.areal_ha
    sizes = sorted(cats.values(), reverse=True)
    need = 2 if total < 20 else 3 if total <= 60 else 4
    problems = []
    if len(cats) < need:
        problems.append(
            f"Mindst {need} afgrødekategorier på {_ha(total)} ha omdrift (har {len(cats)})"
        )
    if total >= 20 and sizes and _pct(sizes[0], total) > 70:
        problems.append(f"Største kategori er {_pct(sizes[0], total):.0f} % (højst 70 %)")
    if total > 60 and len(sizes) > 1 and _pct(sizes[0] + sizes[1], total) > 90:
        problems.append(
            f"De to største kategorier er {_pct(sizes[0] + sizes[1], total):.0f} % (højst 90 %)"
        )
    paid_ids = {f.mark_id for f in paid}
    eligible = [f for f in arable if varied(f) and f.mark_id in paid_ids]
    s.ha = sum((f.areal_ha for f in eligible), Decimal(0))
    least = (total * 5 / 100).quantize(Decimal("0.01"))
    if s.ha < least:
        problems.append(
            f"Tilskudsberettigede afgrøder (bælgsæd, kartofler, roer, grøntsager) på "
            f"{_ha(s.ha)} ha: mindst 5 % = {_ha(least)} ha"
        )
    elif s.ha < MIN_SCHEME_HA:
        problems.append(f"Mindst {_ha(MIN_SCHEME_HA)} ha tilskudsberettigede afgrøder")
    s.status = _status(problems)
    s.mangler = problems
    if not s.ha:
        s.ha = least if least >= MIN_SCHEME_HA else MIN_SCHEME_HA  # what it would pay at least
        s.noter.append(f"Kronebeløbet er for {_ha(s.ha)} ha tilskudsberettigede afgrøder")
    s.noter.append(f"Kategorier på planen: {', '.join(sorted(cats)) or 'ingen'}")
    s.noter.append("Afgrøderne skal stå 15.5.–25.7.; korn, græs, majs og raps giver ikke tilskud")
    return s


def organic(paid: list[Field], oekologisk: bool, r: Rates) -> Scheme:
    s = Scheme(
        "oeko", "Økologisk arealstøtte, basis (bio-ordning)", MET, kr_ha=r.kr_ha["oeko_basis"]
    )
    s.kilde = r.regler.get("oeko")
    s.ha = sum((f.areal_ha for f in paid if f.kode not in FALLOW), Decimal(0))
    if not oekologisk:
        s.status = NO
        s.mangler.append("Planen er konventionel: bedriften skal være certificeret økologisk")
    if s.ha < MIN_SCHEME_HA:
        s.status = NO
        s.mangler.append(f"Mindst {_ha(MIN_SCHEME_HA)} ha med grundbetaling")
    s.noter.append(
        "Højst 107 kg udnyttet N/ha på bedriften; ikke på arealer med midlertidig ekstensivering"
    )
    rr = r.kr_ha
    s.noter.append(
        f"Tillæg oveni: omlægning {rr['oeko_omlaegning']} kr./ha (omlagt 2.1.2024 eller senere), "
        f"reduceret kvælstof {rr['oeko_kvaelstof']} kr./ha (højst 65 kg udnyttet N/ha), "
        f"frugt/bær {rr['oeko_frugt']} kr./ha"
    )
    return s


def extensification(fs: list[Field], paid: list[Field], oekologisk: bool, r: Rates) -> Scheme:
    s = Scheme(
        "ekstensivering",
        "Midlertidig ekstensivering (bio-ordning)",
        MET,
        kr_ha=r.kr_ha["ekstensivering"],
    )
    s.kilde = r.regler.get("ekstensivering")
    paid_ha = sum((f.areal_ha for f in paid), Decimal(0))
    fallow = [f for f in paid if f.kode in FALLOW]
    s.ha = sum((f.areal_ha for f in fallow), Decimal(0))
    problems = []
    if not fallow:
        problems.append("Ingen brak (slåningsbrak, blomsterbrak eller bestøverbrak) på planen")
    elif s.ha < MIN_SCHEME_HA:
        problems.append(f"Mindst {_ha(MIN_SCHEME_HA)} ha brak")
    cap = (paid_ha / 2).quantize(Decimal("0.01"))
    if s.ha > cap:
        s.noter.append(f"Højst 50 % af arealet med grundbetaling: {_ha(cap)} ha betales")
        s.ha = cap
    arable = sum((f.areal_ha for f in fs if f.omdrift), Decimal(0))
    if arable >= GLM10_EXEMPT_HA and fallow and _pct(s.ha, arable) < GLM10_PCT:
        least = (arable * GLM10_PCT / 100).quantize(Decimal("0.01"))
        problems.append(f"GLM 10: mindst 4 % ikke-produktive arealer = {_ha(least)} ha")
    if oekologisk:
        s.noter.append("Arealet kan ikke også få økologisk arealstøtte")
    s.status = _status(problems) if fallow else NO
    s.mangler = problems
    if not fallow:
        s.ha = Decimal(1)
        s.noter.append("Kronebeløbet er for 1 ha brak")
    s.noter.append(
        "Grundbetaling søgt og modtaget på arealet året før; ingen produktion hele året; "
        "slåningsbrak slås 1.4.–25.10. (ikke 1.5.–31.7.), blomsterblanding sås senest 30.4."
    )
    s.noter.append(
        f"Lavbundstillæg {r.kr_ha['ekstensivering_tillaeg']} kr./ha på kulstofrig jord eller "
        "arealer med vådområdepotentiale (kortlag i Fællesskemaet)"
    )
    return s


def starch_potatoes(paid: list[Field], r: Rates) -> Scheme | None:
    fs = [f for f in paid if f.kode == STARCH_POTATO]
    if not fs:
        return None
    s = Scheme(
        "stivelseskartofler",
        "Koblet støtte til stivelseskartofler",
        UNKNOWN,
        sum((f.areal_ha for f in fs), Decimal(0)),
        r.kr_ha["stivelseskartofler"],
    )
    s.kilde = r.regler.get("grundbetaling")
    s.noter.append("Sorten skal stå på bilag 3, og der skal være en dyrkningskontrakt")
    return s


def grass(paid: list[Field], r: Rates) -> Scheme | None:
    fs = [f for f in paid if f.gruppe == "graes"]
    if not fs:
        return None
    s = Scheme(
        "miljoegraes",
        "Miljø- og klimavenligt græs (bio-ordning)",
        UNKNOWN,
        sum((f.areal_ha for f in fs), Decimal(0)),
        r.kr_ha["miljoegraes"],
    )
    s.noter.append(
        "Kun marker i kortlaget 'Miljø- og klimavenligt græs 2026' (kulstofrig lavbund); "
        "græs i omdrift: " + ", ".join(f.marknr for f in fs)
    )
    return s


def overview(db: Session, saeson: int, plan: list, oekologisk: bool = False) -> Overview:
    r = rates_for(saeson)
    fs = fields(db, plan)
    gb, paid = basic_payment(fs, r)
    schemes = [gb]
    if gb.status == NO:
        paid = []
    schemes.append(varied_crops(fs, paid, r))
    schemes.append(organic(paid, oekologisk, r))
    schemes.append(extensification(fs, paid, oekologisk, r))
    schemes += [s for s in (starch_potatoes(paid, r), grass(paid, r)) if s is not None]
    order = {MET: 0, NEAR: 1, UNKNOWN: 2, NO: 3}
    schemes.sort(key=lambda s: order[s.status])
    arable = sum((f.areal_ha for f in fs if f.omdrift), Decimal(0))
    return Overview(saeson, r, oekologisk, schemes, gb.ha, arable)
