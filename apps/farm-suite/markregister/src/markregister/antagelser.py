"""Assumptions the field plan's models use, in one place (shown on Viden → "Antagelser").

These are reasonable round figures chosen to get the model working, not measured or official
values. Each has a note on what it stands for, so it can be checked and replaced one at a time
when better figures come (a consultant, SEGES, the farm's own accounts). Change a number here
and every page that uses it follows.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Assumption:
    navn: str
    vaerdi: object
    enhed: str
    note: str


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
CATCH_CROP_FACTOR = 0.65  # a catch crop after harvest takes about a third off
CATCH_CROP_GROUPS = {"korn", "baelgsaed", "olie", "kartofler"}  # crops it can follow
N_SURPLUS_SHARE = 0.3  # of each kg N above the norm, this much leaches extra
N_DEFICIT_SHARE = 0.15  # and of each kg below the norm, this much less
RAIN_EXPONENT = 0.8  # leaching ~ (winter rain / normal) ^ this
RETENTION_PCT = 60.0  # when the SGAV map has no retention for the field

# --- economy (V18, markplan) ---
N_KR_PER_KG = 12  # bought N (NS 27-4 at about 3.200 kr/t)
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
CATCH_CROP_KR_HA = 600  # seed and sowing
IRRIGATION_KR_PER_MM_HA = 10  # energy, labour, wear
IRRIGATION_MM = 100  # a normal season on sand


def listing() -> list[tuple[str, list[Assumption]]]:
    """The assumptions grouped for the page."""
    return [
        (
            "Udvaskning fra rodzonen",
            [
                Assumption(
                    f"Grundudvaskning, {k.replace('_', ' ')}",
                    v,
                    "kg N/ha/år",
                    "Under vårsæd ved normen, normal vinter, uden efterafgrøde.",
                )
                for k, v in LEACH_BASE.items()
            ]
            + [
                Assumption(f"Afgrødefaktor, {k}", v, "×", "Ganges på grundudvaskningen.")
                for k, v in LEACH_CROP.items()
            ]
            + [
                Assumption("Vintersæd", LEACH_WINTER_CEREAL, "×", "I stedet for korns 1,0."),
                Assumption("Majs", LEACH_MAIZE, "×", "Sen etablering, lidt dække om efteråret."),
                Assumption(
                    "Efterafgrøde", CATCH_CROP_FACTOR, "×", "Efter korn, raps, bælgsæd, kartofler."
                ),
                Assumption(
                    "N over normen", N_SURPLUS_SHARE, "kg pr. kg", "Udvaskes ekstra pr. kg."
                ),
                Assumption("N under normen", N_DEFICIT_SHARE, "kg pr. kg", "Mindre pr. kg under."),
                Assumption("Vinternedbør", RAIN_EXPONENT, "eksponent", "(nedbør/normal)^e."),
                Assumption("Retention uden kort", RETENTION_PCT, "%", "Når kortet mangler."),
            ],
        ),
        (
            "Økonomi",
            [
                Assumption("Kvælstofpris", N_KR_PER_KG, "kr/kg N", "Handelsgødning, fx NS 27-4."),
                Assumption("Efterafgrøde", CATCH_CROP_KR_HA, "kr/ha", "Frø og såning."),
                Assumption(
                    "Vanding", IRRIGATION_KR_PER_MM_HA, "kr/mm/ha", "Energi, arbejde og slid."
                ),
                Assumption(
                    "Vandmængde", IRRIGATION_MM, "mm", "Standard, når der ikke er skrevet andet."
                ),
            ]
            + [
                Assumption(f"Direkte omkostninger, {k}", v, "kr/ha", "Uden N og maskiner.")
                for k, v in DIRECT_COSTS.items()
            ],
        ),
    ]
