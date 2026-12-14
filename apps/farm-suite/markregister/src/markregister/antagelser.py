"""Assumptions the field plan's models use, in one place (shown and edited on Viden → "Antagelser").

The constants below are the standards: reasonable round figures chosen to get the models working,
not measured or official values. A farm can change each number (V25, table `antagelse`) when it
knows better (a consultant, SEGES, its own accounts): code that has a database session reads the
farm's values with `of(db)`, which returns the standards with the farm's changes on top. The crop
coefficient curves, the season and which crops a catch crop follows are fixed here.
"""

import copy
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from markregister.models import MANURE_KINDS as _KIND_KEYS
from markregister.models import Antagelse

# --- nitrogen leaching from the root zone (V14) ---
# kg N per ha per year under a spring cereal at the norm, a normal winter, no catch crop
LEACH_BASE = {
    "uvandet_grovsand": 80,
    "uvandet_finsand": 70,
    "vandet_sand": 80,
    "sandblandet_ler": 50,
    "ler": 40,
    "humus": 60,
}
LEACH_BASE_UNKNOWN = 65  # soil type unknown
# times the base, per crop group (a winter crop takes up N in the autumn, grass covers all year)
LEACH_CROP = {
    "korn": 1.0,
    "olie": 0.85,
    "baelgsaed": 1.2,  # N-rich residues
    "kartofler": 1.3,
    "roer": 0.7,
    "graes": 0.4,
    "brak": 0.35,
    "natur": 0.2,
    "skov": 0.2,
    "groentsager": 1.3,
    "andet": 1.0,
}
LEACH_WINTER_CEREAL = 0.85  # winter cereals instead of korn's 1.0
LEACH_MAIZE = 1.3
# P14: kg N/ha a catch crop takes off the root-zone leaching (Aarhus University, DCA rapport 174,
# 2020, "Virkemidler til reduktion af kvælstofbelastningen": catch crops without legumes, farms
# under 80 kg N/ha in manure; over 80: sand 45, clay 24)
CATCH_CROP_EFFECT = {"sand": 32, "ler": 12}
CATCH_CROP_EFFECT_HIGH = {"sand": 45, "ler": 24}  # P15: farms over MANURE_HIGH_KG_N_HA (DCA 174)
MANURE_HIGH_KG_N_HA = 80  # total N in manure per ha of the farm's fields (DCA 174)
# P15: the share of manure N that counts in the N budget, per kind: the legal requirement in
# "Vejledning om gødsknings- og harmoniregler 2026/2027", Oversigt 5.6. Digested biomass has the
# requirement the biogas plant states on the receipt; 75 is an assumption until it is entered.
MANURE_KINDS = {
    "svinegylle": "Svinegylle",
    "kvaeggylle": "Kvæggylle",
    "fjerkraegylle": "Fjerkrægylle",
    "pelsdyrgylle": "Gylle fra kødædende pelsdyr",
    "dybstroelse": "Dybstrøelse (kvæg og svin)",
    "fjerkrae": "Dybstrøelse og anden gødning fra fjerkræ",
    "kvaeg_direkte": "Kvæggødning afsat direkte på mark",
    "svin_direkte": "Svinegødning afsat direkte på mark",
    "fjerkrae_direkte": "Fjerkrægødning afsat direkte på mark",
    "anden_direkte": "Anden husdyrgødning afsat direkte på mark",
    "heste": "Hestegødning",
    "ajle": "Ajle og væskefraktion",
    "fiber": "Fiberfraktion",
    "afgasset": "Afgasset biomasse",
    "biokul": "Biokul af husdyrgødning",
    "anden": "Anden husdyrgødning (fx fast møg, får, geder)",
}
assert tuple(MANURE_KINDS) == _KIND_KEYS
MANURE_UTILISATION = {
    "svinegylle": 80,
    "kvaeggylle": 75,
    "fjerkraegylle": 80,
    "pelsdyrgylle": 75,
    "dybstroelse": 50,
    "fjerkrae": 70,
    "kvaeg_direkte": 50,
    "svin_direkte": 50,
    "fjerkrae_direkte": 70,
    "anden_direkte": 55,
    "heste": 55,
    "ajle": 85,
    "fiber": 55,
    "afgasset": 75,
    "biokul": 0,
    "anden": 55,
}
# the harvest may end after the last sowing day: uptake 17-23 instead of 37-51 kg N/ha (DCA 174)
CATCH_CROP_LATE_FACTOR = 0.45
# next year's winter crop is sown before it may be destroyed: an intercrop, about half (DCA 174)
CATCH_CROP_EARLY_DESTROY_FACTOR = 0.5
CATCH_CROP_GROUPS = {"korn", "baelgsaed", "olie", "kartofler"}  # crops it can follow
N_SURPLUS_SHARE = 0.3  # of each kg N above the norm, this much leaches extra
N_DEFICIT_SHARE = 0.15  # and of each kg below the norm, this much less
RAIN_EXPONENT = 0.8  # leaching ~ (winter rain / normal) ^ this
RETENTION_PCT = 60.0  # when the SGAV map has no retention for the field

# --- economy (V18, markplan) ---
N_KR_PER_KG = 12  # bought N (NS 27-4 at about 3.200 kr/t)
DIESEL_KR_PER_L = 11  # P10: farm diesel without VAT, about
MAX_CROP_SHARE_PCT = 34  # P10: the optimiser keeps each crop to at most this share of the area
# V13: the norm is the optimum at about this price ratio (kr/kg N / kr/kg grain); an estimate
NORM_PRICE_RATIO = 6.0
N_RESPONSE_SHIFT = 5.0  # kg N/ha the cereal optimum moves per unit of price ratio (SEGES)
# seed, P, K, lime, other direct costs, kr per ha, without N and machines
DIRECT_COSTS = {
    "korn": 2200,
    "olie": 2600,
    "baelgsaed": 2000,
    "kartofler": 18000,
    "roer": 8000,
    "graes": 900,
    "brak": 300,
    "natur": 0,
    "skov": 0,
    "groentsager": 15000,
    "andet": 1500,
}
CATCH_CROP_KR_HA = 600  # seed and sowing, when the seed's price is not known
CATCH_CROP_SOW_KR_HA = 300  # P14: sowing alone (DCA 174: machines 125-325 kr/ha)
# P16: irrigation = electricity (mm x 10 m3 x kWh/m3 x kr/kWh) + the irrigator's hours, or this
# per mm when it has no price. Landbrugsavisen (2022 season): 25 mm on 1 ha cost 251 kr at
# 0.50 kr/kWh and 326 kr at 1.20 kr/kWh, i.e. about 0.43 kWh/m3 and 7.9 kr/mm/ha besides power.
IRRIGATION_KR_PER_MM_HA = 8  # labour and wear, without electricity
IRRIGATION_KWH_PER_M3 = 0.43  # pump and irrigator, when the machine has no kW and m3/h
ELECTRICITY_KR_PER_KWH = 1.5  # farm electricity with grid tariff, without VAT (assumed, 2026)
IRRIGATION_MM = 100  # a normal season on sand: only when DMI's history is not fetched
IRRIGATION_DOSE_MM = 30  # P16: water given each time the threshold is reached
IRRIGATION_YEARS = 10  # P16: the norm is the mean of this many past seasons (DMI grid)
IRRIGATION_M3_PER_HOUR = 40  # P17: the irrigator's water when it has no m3/h of its own
IRRIGATION_HOURS_PER_DAY = 20  # P17: hours a day the irrigator runs (moving it takes the rest)
# --- harvest (D5): the water % an amount is converted to, per crop group (only those sold dry)
STANDARD_WATER = {"korn": 15, "baelgsaed": 15, "olie": 9}

FIELD_EFFICIENCY = 0.75  # share of the time in the field spent working (turns, filling, stops)


# --- irrigation need (V24, vanding.py): a daily water balance of the root zone ---
# plant-available water per dm of root zone, mm, by soil column (kvaelstof.column)
AWC_MM_PER_DM = {
    "uvandet_grovsand": 10,
    "uvandet_finsand": 14,
    "sandblandet_ler": 18,
    "ler": 18,
    "humus": 25,
}
AWC_UNKNOWN = 14
# effective root depth, dm, by crop profile (kept the same all season, which is generous in May)
ROOT_DM = {
    "vaarsaed": 6,
    "vintersaed": 8,
    "raps": 8,
    "baelgsaed": 6,
    "graes": 5,
    "kartofler": 5,
    "majs": 7,
    "roer": 8,
    "andet": 5,
}
# crop coefficient on Makkink's reference evaporation: (month, day, Kc), straight lines between,
# the first value before and the last value after
KC = {
    "vaarsaed": ((4, 1, 0.2), (5, 15, 0.5), (6, 10, 1.0), (7, 20, 1.0), (8, 10, 0.3)),
    "vintersaed": ((3, 15, 0.6), (4, 20, 1.0), (7, 10, 1.0), (8, 1, 0.3)),
    "raps": ((3, 15, 0.7), (4, 10, 1.0), (6, 30, 1.0), (7, 20, 0.3)),
    "baelgsaed": ((4, 10, 0.2), (5, 25, 0.5), (6, 15, 1.0), (7, 31, 1.0), (8, 20, 0.3)),
    "graes": ((4, 1, 0.9), (4, 20, 1.0), (9, 30, 1.0)),
    "kartofler": ((5, 1, 0.2), (6, 15, 1.0), (8, 31, 1.0), (9, 20, 0.3)),
    "majs": ((5, 1, 0.2), (6, 20, 0.5), (7, 20, 1.0), (9, 20, 1.0), (10, 10, 0.3)),
    "roer": ((4, 15, 0.2), (6, 20, 1.0), (10, 15, 1.0)),
    "andet": ((4, 1, 0.8), (9, 30, 0.8)),
}
IRRIGATION_THRESHOLD = 0.5  # irrigate when half of the plant-available water is used
WATER_SEASON = ((4, 1), (9, 30))  # the balance starts at field capacity on the first day
FORECAST_ET_DAYS = 7  # evaporation ahead = the mean of the last days


class AssumptionError(ValueError):
    pass


@dataclass(frozen=True)
class Item:
    """One number a farm can change: `key` is NAME or NAME.entry for a table."""

    key: str
    gruppe: str
    navn: str
    enhed: str
    note: str
    lo: float
    hi: float
    heltal: bool = False


LEACH, ECON, WATER = "Udvaskning fra rodzonen", "Økonomi", "Vandbalance og vanding"
HARVEST = "Høst"
MANURE = "Husdyrgødning"


def _label(k: str) -> str:
    return k.replace("_", " ")


def _items() -> list[Item]:
    n = "Under vårsæd ved normen, normal vinter, uden efterafgrøde."
    out = [
        Item(f"LEACH_BASE.{k}", LEACH, f"Grundudvaskning, {_label(k)}", "kg N/ha/år", n, 0, 300)
        for k in LEACH_BASE
    ]
    out += [
        Item("LEACH_BASE_UNKNOWN", LEACH, "Grundudvaskning, jord ukendt", "kg N/ha/år", n, 0, 300)
    ]
    out += [
        Item(
            f"LEACH_CROP.{k}",
            LEACH,
            f"Afgrødefaktor, {k}",
            "×",
            "Ganges på grundudvaskningen.",
            0,
            3,
        )
        for k in LEACH_CROP
    ]
    out += [
        Item("LEACH_WINTER_CEREAL", LEACH, "Vintersæd", "×", "I stedet for korns faktor.", 0, 3),
        Item("LEACH_MAIZE", LEACH, "Majs", "×", "Sen etablering, lidt dække om efteråret.", 0, 3),
        *(
            Item(
                f"CATCH_CROP_EFFECT.{k}",
                LEACH,
                f"Efterafgrøde, {label}",
                "kg N/ha",
                "Trækkes fra udvaskningen. DCA rapport 174 (2020), under 80 kg N/ha i "
                f"husdyrgødning (over: {high}).",
                0,
                100,
            )
            for k, label, high in (("sand", "sandjord", 45), ("ler", "lerjord", 24))
        ),  # fmt: skip
        *(
            Item(
                f"CATCH_CROP_EFFECT_HIGH.{k}",
                LEACH,
                f"Efterafgrøde, {label}, meget husdyrgødning",
                "kg N/ha",
                "Når bedriften har over grænsen i husdyrgødning (DCA rapport 174).",
                0,
                100,
            )
            for k, label in (("sand", "sandjord"), ("ler", "lerjord"))
        ),  # fmt: skip
        Item(
            "MANURE_HIGH_KG_N_HA",
            LEACH,
            "Grænse for meget husdyrgødning",
            "kg N/ha",
            "Total-N i planens husdyrgødning pr. ha af bedriftens marker (DCA rapport 174: 80).",
            0,
            300,
        ),  # fmt: skip
        Item(
            "CATCH_CROP_LATE_FACTOR",
            LEACH,
            "Efterafgrøde efter sen høst",
            "×",
            "Høsten kan slutte efter sidste sådato (DCA 174: optag 17-23 mod 37-51 kg N/ha).",
            0,
            1,
        ),  # fmt: skip
        Item(
            "CATCH_CROP_EARLY_DESTROY_FACTOR",
            LEACH,
            "Efterafgrøde før vintersæd",
            "×",
            "Næste års vinterafgrøde sås før 20/10: en mellemafgrøde, ca. halv effekt (DCA 174).",
            0,
            1,
        ),  # fmt: skip
        Item(
            "N_SURPLUS_SHARE", LEACH, "N over normen", "kg pr. kg", "Udvaskes ekstra pr. kg.", 0, 1
        ),
        Item("N_DEFICIT_SHARE", LEACH, "N under normen", "kg pr. kg", "Mindre pr. kg under.", 0, 1),
        Item("RAIN_EXPONENT", LEACH, "Vinternedbør", "eksponent", "(nedbør/normal)^e.", 0, 3),
        Item(
            "RETENTION_PCT", LEACH, "Retention uden kort", "%", "Når SGAV-kortet mangler.", 0, 100
        ),
        Item("N_KR_PER_KG", ECON, "Kvælstofpris", "kr/kg N", "Handelsgødning, fx NS 27-4.", 0, 100),
        Item(
            "NORM_PRICE_RATIO",
            ECON,
            "Prisforhold bag normen",
            "kr/kg N ÷ kr/kg korn",
            "Skøn: normerne er økonomisk optimum ved Normudvalgets priser.",
            1,
            30,
        ),  # fmt: skip
        Item(
            "N_RESPONSE_SHIFT",
            ECON,
            "N-optimum pr. prisforhold",
            "kg N/ha",
            "Korn: optimum flytter så meget pr. enhed prisforhold (SEGES, 58 forsøg i vårbyg).",
            0,
            30,
        ),  # fmt: skip
        Item("DIESEL_KR_PER_L", ECON, "Dieselpris", "kr/l", "Uden moms.", 0, 50),
        Item(
            "MAX_CROP_SHARE_PCT",
            ECON,
            "Største andel pr. afgrøde i forslag",
            "%",
            "Beregneren foreslår en afgrøde på højst så stor en del af arealet (én mark må altid).",
            10,
            100,
        ),  # fmt: skip
        Item(
            "CATCH_CROP_KR_HA",
            ECON,
            "Efterafgrøde",
            "kr/ha",
            "Frø og såning, når frøets pris ikke kendes.",
            0,
            10000,
        ),  # fmt: skip
        Item(
            "CATCH_CROP_SOW_KR_HA",
            ECON,
            "Såning af efterafgrøde",
            "kr/ha",
            "Med egen såsæd med pris: frøet + dette (DCA 174: maskiner 125-325).",
            0,
            5000,
        ),  # fmt: skip
        Item(
            "IRRIGATION_KR_PER_MM_HA",
            ECON,
            "Vanding, arbejde og slid",
            "kr/mm/ha",
            "Uden strøm. Bruges, når vandingsmaskinen ikke har en timepris"
            " (Landbrugsavisen 2022: ca. 8).",
            0,
            200,
        ),
        Item(
            "IRRIGATION_KWH_PER_M3",
            ECON,
            "Vanding, strøm",
            "kWh/m³",
            "Pumpe og spreder, når vandingsmaskinen ikke har kW og m³/t"
            " (Landbrugsavisen 2022: ca. 0,43).",
            0,
            5,
        ),
        Item(
            "ELECTRICITY_KR_PER_KWH",
            ECON,
            "Elpris",
            "kr/kWh",
            "Med nettarif, uden moms. Antaget for 2026.",
            0,
            20,
        ),
        Item(
            "IRRIGATION_MM",
            WATER,
            "Vandmængde uden vejrhistorik",
            "mm",
            "Kun når DMI's vejr for de seneste år ikke er hentet.",
            0,
            500,
            True,
        ),
        Item(
            "IRRIGATION_DOSE_MM",
            WATER,
            "Vand pr. vanding",
            "mm",
            "Gives hver gang tærsklen nås.",
            5,
            80,
            True,
        ),
        Item(
            "IRRIGATION_YEARS",
            WATER,
            "År i vandingsnormen",
            "år",
            "Normen er gennemsnittet af så mange tidligere sæsoner.",
            1,
            30,
            True,
        ),
        Item(
            "IRRIGATION_M3_PER_HOUR",
            WATER,
            "Vandingsmaskinens vand",
            "m³/time",
            "Når vandingsmaskinen ikke har sit eget tal. Bruges til vandingsplanens kø.",
            1,
            500,
            True,
        ),
        Item(
            "IRRIGATION_HOURS_PER_DAY",
            WATER,
            "Vandingstimer i døgnet",
            "timer",
            "Hvor mange timer vandingsmaskinen kører i døgnet; resten går med at flytte den.",
            1,
            24,
            True,
        ),
    ]
    out += [
        Item(
            "FIELD_EFFICIENCY",
            ECON,
            "Markeffektivitet",
            "andel",
            "Af tiden i marken, hvor redskabet arbejder (vendinger, påfyldning, stop).",
            0.1,
            1,
        )
    ]
    out += [
        Item(
            f"DIRECT_COSTS.{k}",
            ECON,
            f"Direkte omkostninger, {k}",
            "kr/ha",
            "Uden N og maskiner.",
            0,
            100000,
        )
        for k in DIRECT_COSTS
    ]
    out += [
        Item(
            f"AWC_MM_PER_DM.{k}",
            WATER,
            f"Plantetilgængeligt vand, {_label(k)}",
            "mm/dm",
            "Pr. dm rodzone.",
            1,
            60,
        )
        for k in AWC_MM_PER_DM
    ]
    out += [
        Item(
            f"MANURE_UTILISATION.{k}",
            MANURE,
            label,
            "% af N",
            "Afgasset: kravet fra biogasanlæggets gødningskvittering; 75 er antaget."
            if k == "afgasset"
            else "Lovkrav 2026/27, vejledningen om gødsknings- og harmoniregler, Oversigt 5.6.",
            0,
            100,
        )
        for k, label in MANURE_KINDS.items()
    ]
    out += [Item("AWC_UNKNOWN", WATER, "Jordtype ukendt", "mm/dm", "Når JB mangler.", 1, 60)]
    out += [
        Item(f"ROOT_DM.{k}", WATER, f"Roddybde, {k}", "dm", "Hele sæsonen.", 1, 20) for k in ROOT_DM
    ]
    out += [
        Item(
            "IRRIGATION_THRESHOLD",
            WATER,
            "Vandingstærskel",
            "andel",
            "Af det plantetilgængelige vand brugt.",
            0.1,
            0.9,
        ),
        Item(
            "FORECAST_ET_DAYS",
            WATER,
            "Fordampning frem",
            "dage",
            "Gennemsnit af de seneste dage bruges som prognose.",
            1,
            30,
            True,
        ),
    ]
    out += [
        Item(
            f"STANDARD_WATER.{k}",
            HARVEST,
            f"Standardvand, {k}",
            "%",
            "Høstet mængde omregnes til denne vandprocent.",
            0,
            50,
        )
        for k in STANDARD_WATER
    ]
    return out


ITEMS = _items()
BY_KEY = {i.key: i for i in ITEMS}
NAMES = sorted({i.key.split(".")[0] for i in ITEMS} | {"CATCH_CROP_GROUPS", "KC", "WATER_SEASON"})


def _number(v: Decimal | float, whole: bool = False):
    """int when whole, so kr and mm stay whole numbers on the pages."""
    if whole or v == int(v):
        return int(v)
    return float(v)


def default(key: str):
    name, _, entry = key.partition(".")
    value = globals()[name]
    return value[entry] if entry else value


class Values:
    """The standards with a farm's changes on top: the same names as the module's constants."""

    def __init__(self, changes: dict[str, Decimal] | None = None):
        for name in NAMES:
            setattr(self, name, copy.deepcopy(globals()[name]))
        self.changed: dict[str, object] = {}
        for key, v in (changes or {}).items():
            item = BY_KEY.get(key)
            if item is None:
                continue  # a key that is no longer used
            value = _number(v, item.heltal)
            name, _, entry = key.partition(".")
            if entry:
                getattr(self, name)[entry] = value
            else:
                setattr(self, name, value)
            self.changed[key] = value

    def get(self, key: str):
        name, _, entry = key.partition(".")
        value = getattr(self, name)
        return value[entry] if entry else value


DEFAULT = Values()
_CACHE = "antagelser"


def _rows(db: Session) -> list[Antagelse]:
    # the farm's own rows; the owner (command line, tests) sees every farm, so name it
    return list(
        db.scalars(select(Antagelse).where(Antagelse.bedrift_id == func.aktuel_bedrift())).all()
    )


def of(db: Session) -> Values:
    """The farm's values, read once per session (and again after a change)."""
    if _CACHE not in db.info:
        db.info[_CACHE] = Values({r.noegle: r.vaerdi for r in _rows(db)})
    return db.info[_CACHE]


def _parse(item: Item, text: str) -> Decimal:
    t = (text or "").strip().replace(" ", "").replace(",", ".")
    try:
        v = Decimal(t)
    except InvalidOperation as e:
        raise AssumptionError(f"{item.navn}: skriv et tal.") from e
    if not v.is_finite() or not item.lo <= v <= item.hi:
        raise AssumptionError(
            f"{item.navn}: skal være mellem {_number(Decimal(str(item.lo)))} "
            f"og {_number(Decimal(str(item.hi)))} {item.enhed}."
        )
    if item.heltal and v != int(v):
        raise AssumptionError(f"{item.navn}: skal være et helt tal.")
    return v.quantize(Decimal("0.001"))


def change(
    db: Session, key: str, text: str, reason: str | None, user_id: int | None
) -> tuple[object, object] | None:
    """Set a value; the same as the standard removes the change. Returns (before, after)
    when something changed."""
    item = BY_KEY.get(key)
    if item is None:
        raise AssumptionError("Ukendt antagelse.")
    v = _parse(item, text)
    before = of(db).get(key)
    row = next((r for r in _rows(db) if r.noegle == key), None)
    if _number(v, item.heltal) == before and (row is not None or before == default(key)):
        return None
    if Decimal(str(default(key))) == v:
        if row is not None:
            db.delete(row)
    else:
        if row is None:
            row = Antagelse(noegle=key)
            db.add(row)
        row.vaerdi, row.aendret_af, row.aendret = v, user_id, datetime.now(UTC)
        row.begrundelse = (reason or "").strip()[:300] or None
    db.flush()
    db.info.pop(_CACHE, None)
    return before, _number(v, item.heltal)


def reset(db: Session, key: str) -> object | None:
    """Back to the standard; returns the value it had, or None when it was not changed."""
    row = next((r for r in _rows(db) if r.noegle == key), None)
    if row is None:
        return None
    before = of(db).get(key)
    db.delete(row)
    db.flush()
    db.info.pop(_CACHE, None)
    return before


@dataclass
class Row:
    item: Item
    vaerdi: object
    standard: object
    begrundelse: str | None = None
    aendret: datetime | None = None

    @property
    def aendret_fra_standard(self) -> bool:
        return self.vaerdi != self.standard


def listing(db: Session | None = None) -> list[tuple[str, list[Row], list[tuple[str, str, str]]]]:
    """Per group: the numbers (the farm's value, the standard, why it was changed) and the
    fixed assumptions as (name, value, note)."""
    rows = {r.noegle: r for r in _rows(db)} if db is not None else {}
    values = of(db) if db is not None else DEFAULT
    fixed = {
        LEACH: [
            ("Efterafgrøde kan følge", ", ".join(sorted(CATCH_CROP_GROUPS)), "Afgrødegrupper.")
        ],
        ECON: [],
        WATER: [
            (
                f"Afgrødekoefficient, {k}",
                " → ".join(f"{d}/{m}: {c}" for m, d, c in v),
                "Ganges på DMI's referencefordampning (Makkink).",
            )
            for k, v in KC.items()
        ]
        + [("Sæsonstart", "1/4", "Rodzonen antages fyldt (markkapacitet).")],
        MANURE: [],
    }
    out = []
    for group in (LEACH, ECON, WATER, MANURE):
        items = []
        for i in ITEMS:
            if i.gruppe != group:
                continue
            r = rows.get(i.key)
            items.append(
                Row(i, values.get(i.key), default(i.key), r and r.begrundelse, r and r.aendret)
            )
        out.append((group, items, fixed[group]))
    return out
