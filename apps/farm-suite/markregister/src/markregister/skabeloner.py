"""Templates (S2): the work steps of a crop, to plan a whole season on many areas at once.

A step has a kind of work, a period (day and month, in the harvest year or the year before) and
maybe a machine, a product with its dose and a note. The standards below come with the app and are
copied to be changed; the farm's own are in the database. Using a template is two steps: `propose`
gives the steps with dates for a season and what the user should know first, and `apply` turns the
chosen (and maybe changed) ones into ordinary planned passes. These do not point back to the
template, so a later change of it never touches the plan.

The periods of the standards are estimates without a source.
"""

import re
from dataclasses import dataclass, field, replace
from datetime import date
from decimal import Decimal, InvalidOperation

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from markregister import afgroedeprofiler, aktiviteter, inputs, maskiner, plan, saasaed, saesonplan
from markregister.models import (
    MACHINE_KINDS,
    Afgroede,
    Aktivitet,
    AktivitetOmraade,
    Bedrift,
    Dyrkningsomraade,
    Input,
    Mark,
    MarkVersion,
    Maskine,
    Skabelon,
    SkabelonTrin,
)

FORMS = {"oekologisk": "Økologisk", "konventionel": "Konventionel"}
TILLAGE_KINDS = aktiviteter.TILLAGE_LABELS  # P10
MAX_STEPS = 40


class TemplateError(ValueError):
    pass


@dataclass(frozen=True)
class Step:
    type: str
    fra: tuple[int, int]  # day, month
    til: tuple[int, int]
    aar_foer: bool = False  # starts the year before the harvest
    maskintype: str | None = None  # a kind of machine: the farm's own is found when used
    maskine_id: int | None = None
    input_id: int | None = None
    dosis_pr_ha: Decimal | None = None
    note: str | None = None
    art: str | None = None  # tillage: its kind (P10)


@dataclass(frozen=True)
class Template:
    noegle: str  # the standard's key, or the id of the farm's own
    navn: str
    afgroede_kode: int
    dyrkningsform: str
    trin: tuple[Step, ...]
    koder: tuple[int, ...] = ()  # other codes of the same crop
    note: str | None = None
    standard: bool = False
    regenerativ: bool = False  # P10: shown when the farm grows regeneratively

    def fits(self, kode: int | None) -> bool:
        return kode is not None and (kode == self.afgroede_kode or kode in self.koder)


def _day(text: str) -> tuple[int, int]:
    d, m = text.split("/")
    return int(d), int(m)


def _s(type_, fra, til, kind=None, note=None, foer=False, art=None) -> Step:
    if type_ == "jordbearbejdning" and art is None:
        art = aktiviteter.ART_OF_KIND.get(kind)
    return Step(type_, _day(fra), _day(til), foer, kind, note=note, art=art)


def _pair(key, name, code, koder, oeko, konv) -> dict[str, Template]:
    return {
        f"{key}-{form}": Template(
            f"{key}-{form}", f"{name}, {FORMS[form].lower()}", code, form, tuple(steps), koder,
            standard=True,
        )
        for form, steps in (("oekologisk", oeko), ("konventionel", konv))
    }  # fmt: skip


def _profile_pair(key, oeko, konv=None) -> dict[str, Template]:
    """A template pair for a crop profile (afgroedeprofiler): its name and codes."""
    p = afgroedeprofiler.PROFILES[key]
    return _pair(key, p.navn, p.koder[0], p.koder[1:], oeko, konv if konv is not None else oeko)


def _regenerative(key, name, code, koder, steps, note) -> dict[str, Template]:
    k = f"{key}-regenerativ"
    return {k: Template(k, f"{name}, regenerativ (økologisk)", code, "oekologisk", tuple(steps),
                        koder, note, standard=True, regenerativ=True)}  # fmt: skip


PLOUGH, HARROW, DRILL, TINE = "plov", "harve", "saamaskine", "strigle"
SPREAD, SPRAY, WATER, COMBINE = "goedningsspreder", "sproejte", "vandingsmaskine", "mejetaersker"
TILL, SOW, FERT, WEED = "jordbearbejdning", "saaning", "goedskning", "ukrudtsharvning"

STANDARD: dict[str, Template] = {
    **_pair(
        "vaarbyg", "Vårbyg", 1, (),
        [
            _s(FERT, "1/3", "31/3", SPREAD),
            _s(TILL, "5/3", "5/4", PLOUGH, "Pløjning"),
            _s(TILL, "20/3", "15/4", HARROW, "Såbed"),
            _s(SOW, "25/3", "20/4", DRILL),
            _s(WEED, "1/4", "25/4", TINE, "Blindstrigling"),
            _s(WEED, "1/5", "25/5", TINE),
            _s("vanding", "20/5", "30/6", WATER),
            _s("hoest", "1/8", "25/8", COMBINE),
        ],
        [
            _s(TILL, "5/3", "5/4", PLOUGH, "Pløjning"),
            _s(TILL, "20/3", "15/4", HARROW, "Såbed"),
            _s(SOW, "25/3", "20/4", DRILL),
            _s(FERT, "25/3", "20/4", SPREAD),
            _s("sproejtning", "1/5", "31/5", SPRAY, "Mod ukrudt"),
            _s("vanding", "20/5", "30/6", WATER),
            _s("sproejtning", "1/6", "20/6", SPRAY, "Mod svamp"),
            _s("hoest", "1/8", "25/8", COMBINE),
        ],
    ),
    **_pair(
        "vinterhvede", "Vinterhvede", 11, (13,),
        [
            _s(TILL, "10/9", "5/10", PLOUGH, "Pløjning", foer=True),
            _s(TILL, "15/9", "8/10", HARROW, "Såbed", foer=True),
            _s(SOW, "25/9", "10/10", DRILL, foer=True),
            _s(WEED, "15/3", "15/4", TINE),
            _s(FERT, "15/3", "20/4", SPREAD),
            _s(WEED, "16/4", "5/5", TINE),
            _s("vanding", "15/5", "30/6", WATER),
            _s("hoest", "5/8", "31/8", COMBINE),
        ],
        [
            _s(TILL, "5/9", "25/9", PLOUGH, "Pløjning", foer=True),
            _s(TILL, "10/9", "28/9", HARROW, "Såbed", foer=True),
            _s(SOW, "12/9", "30/9", DRILL, foer=True),
            _s("sproejtning", "1/10", "31/10", SPRAY, "Mod ukrudt", foer=True),
            _s(FERT, "1/3", "31/3", SPREAD, "1. gang"),
            _s(FERT, "10/4", "30/4", SPREAD, "2. gang"),
            _s("sproejtning", "10/5", "10/6", SPRAY, "Mod svamp"),
            _s("vanding", "15/5", "30/6", WATER),
            _s("hoest", "5/8", "31/8", COMBINE),
        ],
    ),
    **_pair(
        "hestebonner", "Hestebønner", 31, (),
        [
            _s(TILL, "1/3", "31/3", PLOUGH, "Pløjning"),
            _s(TILL, "10/3", "5/4", HARROW, "Såbed"),
            _s(SOW, "10/3", "10/4", DRILL),
            _s(WEED, "1/4", "20/4", TINE, "Blindstrigling"),
            _s(WEED, "25/4", "20/5", TINE),
            _s("vanding", "1/6", "15/7", WATER),
            _s("hoest", "25/8", "20/9", COMBINE),
        ],
        [
            _s(TILL, "1/3", "31/3", PLOUGH, "Pløjning"),
            _s(TILL, "10/3", "5/4", HARROW, "Såbed"),
            _s(SOW, "10/3", "10/4", DRILL),
            _s("sproejtning", "15/3", "15/4", SPRAY, "Mod ukrudt, før fremspiring"),
            _s("vanding", "1/6", "15/7", WATER),
            _s("sproejtning", "10/6", "5/7", SPRAY, "Mod svamp"),
            _s("hoest", "25/8", "20/9", COMBINE),
        ],
    ),
    **_pair(
        "majs", "Majs", 5, (19, 216, 218),
        [
            _s(FERT, "1/4", "25/4", SPREAD),
            _s(TILL, "5/4", "28/4", PLOUGH, "Pløjning"),
            _s(TILL, "18/4", "8/5", HARROW, "Såbed"),
            _s(SOW, "22/4", "12/5", DRILL),
            _s(WEED, "28/4", "18/5", TINE, "Blindstrigling"),
            _s(WEED, "19/5", "31/5", TINE),
            _s("radrensning", "1/6", "15/6", "radrenser", "1. gang"),
            _s("radrensning", "16/6", "30/6", "radrenser", "2. gang"),
            _s("vanding", "1/7", "15/8", WATER),
            _s("hoest", "1/10", "31/10", COMBINE),
        ],
        [
            _s(TILL, "1/4", "25/4", PLOUGH, "Pløjning"),
            _s(TILL, "15/4", "5/5", HARROW, "Såbed"),
            _s(FERT, "15/4", "5/5", SPREAD),
            _s(SOW, "20/4", "10/5", DRILL),
            _s("sproejtning", "10/5", "25/5", SPRAY, "Mod ukrudt, 1. gang"),
            _s("sproejtning", "26/5", "10/6", SPRAY, "Mod ukrudt, 2. gang"),
            _s("sproejtning", "11/6", "25/6", SPRAY, "Mod ukrudt, 3. gang"),
            _s("vanding", "1/7", "15/8", WATER),
            _s("hoest", "1/10", "31/10", COMBINE),
        ],
    ),
}  # fmt: skip


# P10: the other crop profiles. Periods are common Danish practice, estimated without a source
# per crop; the knowledge bank (docs/viden/afgroeder.md) has what is known. Organic templates
# fight weeds with the tine weeder and the row hoe, conventional ones spray.
STUBBLE, DISC, MILL, HOE, MOWER = "grubber", "tallerkenharve", "fraeser", "radrenser", "andet"


def _winter_cereal(sow=("15/9", "10/10"), harvest=("1/8", "31/8")):
    oeko = [
        _s(TILL, "5/9", "5/10", PLOUGH, "Pløjning", foer=True),
        _s(TILL, "10/9", "8/10", HARROW, "Såbed", foer=True),
        _s(SOW, *sow, DRILL, foer=True),
        _s(WEED, "15/3", "15/4", TINE),
        _s(FERT, "15/3", "20/4", SPREAD, "Husdyrgødning"),
        _s(WEED, "16/4", "5/5", TINE),
        _s("vanding", "15/5", "30/6", WATER),
        _s("hoest", *harvest, COMBINE),
    ]
    konv = [
        _s(TILL, "1/9", "25/9", PLOUGH, "Pløjning", foer=True),
        _s(TILL, "5/9", "28/9", HARROW, "Såbed", foer=True),
        _s(SOW, *sow, DRILL, foer=True),
        _s("sproejtning", "1/10", "31/10", SPRAY, "Mod ukrudt", foer=True),
        _s(FERT, "1/3", "31/3", SPREAD, "1. gang"),
        _s(FERT, "10/4", "30/4", SPREAD, "2. gang"),
        _s("sproejtning", "10/5", "10/6", SPRAY, "Mod svamp"),
        _s("vanding", "15/5", "30/6", WATER),
        _s("hoest", *harvest, COMBINE),
    ]
    return oeko, konv


def _spring_cereal(sow=("25/3", "20/4"), harvest=("5/8", "31/8")):
    oeko = [
        _s(FERT, "1/3", "31/3", SPREAD, "Husdyrgødning"),
        _s(TILL, "5/3", "5/4", PLOUGH, "Pløjning"),
        _s(TILL, "20/3", "15/4", HARROW, "Såbed"),
        _s(SOW, *sow, DRILL),
        _s(WEED, "1/4", "30/4", TINE, "Blindstrigling"),
        _s(WEED, "1/5", "31/5", TINE),
        _s("vanding", "20/5", "30/6", WATER),
        _s("hoest", *harvest, COMBINE),
    ]
    konv = [
        _s(TILL, "5/3", "5/4", PLOUGH, "Pløjning"),
        _s(TILL, "20/3", "15/4", HARROW, "Såbed"),
        _s(SOW, *sow, DRILL),
        _s(FERT, "25/3", "25/4", SPREAD),
        _s("sproejtning", "1/5", "31/5", SPRAY, "Mod ukrudt"),
        _s("vanding", "20/5", "30/6", WATER),
        _s("sproejtning", "1/6", "20/6", SPRAY, "Mod svamp"),
        _s("hoest", *harvest, COMBINE),
    ]
    return oeko, konv


def _pulse(sow=("15/3", "15/4"), harvest=("10/8", "15/9"), note=None):
    """Peas, lupin, lentils: no nitrogen; organic with the tine weeder."""
    oeko = [
        _s(TILL, "1/3", "31/3", PLOUGH, "Pløjning"),
        _s(TILL, "10/3", "10/4", HARROW, "Såbed"),
        _s(SOW, *sow, DRILL, note),
        _s(WEED, "1/4", "25/4", TINE, "Blindstrigling"),
        _s(WEED, "26/4", "25/5", TINE),
        _s("vanding", "1/6", "15/7", WATER),
        _s("hoest", *harvest, COMBINE),
    ]
    konv = [
        _s(TILL, "1/3", "31/3", PLOUGH, "Pløjning"),
        _s(TILL, "10/3", "10/4", HARROW, "Såbed"),
        _s(SOW, *sow, DRILL, note),
        _s("sproejtning", "15/3", "30/4", SPRAY, "Mod ukrudt, før fremspiring"),
        _s("vanding", "1/6", "15/7", WATER),
        _s("sproejtning", "1/6", "5/7", SPRAY, "Mod svamp og skadedyr"),
        _s("hoest", *harvest, COMBINE),
    ]
    return oeko, konv


def _row_crop(sow, harvest, spring_till=("15/3", "20/4"), fert=True, hoe=2, note=None):
    """Spring broad-leaved crops sown in rows (sunflower, quinoa, linseed …)."""
    till = [
        _s(TILL, *spring_till, PLOUGH, "Pløjning"),
        _s(TILL, spring_till[0], sow[1], HARROW, "Såbed"),
    ]
    oeko = [
        *till,
        *([_s(FERT, "1/4", "30/4", SPREAD, "Husdyrgødning")] if fert else []),
        _s(SOW, *sow, DRILL, note),
        _s(WEED, sow[0], sow[1], TINE, "Blindstrigling"),
    ]
    oeko += [
        _s("radrensning", "15/5", "15/6", HOE, "1. gang"),
        _s("radrensning", "16/6", "10/7", HOE, "2. gang"),
    ][:hoe]
    oeko += [_s("hoest", *harvest, COMBINE)]
    konv = [
        *till,
        *([_s(FERT, "1/4", "30/4", SPREAD)] if fert else []),
        _s(SOW, *sow, DRILL, note),
        _s("sproejtning", "10/5", "10/6", SPRAY, "Mod ukrudt"),
        _s("hoest", *harvest, COMBINE),
    ]
    return oeko, konv  # fmt: skip


_rape_oeko = [
    _s(TILL, "25/7", "10/8", STUBBLE, "Stubbearbejdning", foer=True, art="stubbearbejdning"),
    _s(TILL, "1/8", "20/8", HARROW, "Såbed", foer=True),
    _s(SOW, "10/8", "25/8", DRILL, "Rækker til radrensning", foer=True),
    _s("radrensning", "15/9", "15/10", HOE, "Efterår", foer=True),
    _s(FERT, "1/3", "31/3", SPREAD, "Husdyrgødning"),
    _s("radrensning", "20/3", "20/4", HOE, "Forår"),
    _s("hoest", "15/7", "10/8", COMBINE),
]
_rape_konv = [
    _s(TILL, "25/7", "10/8", STUBBLE, "Stubbearbejdning", foer=True, art="stubbearbejdning"),
    _s(TILL, "1/8", "20/8", HARROW, "Såbed", foer=True),
    _s(SOW, "10/8", "25/8", DRILL, foer=True),
    _s("sproejtning", "25/8", "20/9", SPRAY, "Mod ukrudt", foer=True),
    _s(FERT, "1/3", "25/3", SPREAD, "1. gang"),
    _s(FERT, "1/4", "20/4", SPREAD, "2. gang"),
    _s("sproejtning", "15/4", "15/5", SPRAY, "Mod skadedyr"),
    _s("hoest", "15/7", "10/8", COMBINE),
]
_caraway = (  # the harvest year; sown the year before under a cover crop
    [_s(FERT, "15/3", "15/4", SPREAD, "Husdyrgødning"), _s("radrensning", "1/4", "30/4", HOE),
     _s(WEED, "1/4", "25/4", TINE), _s("hoest", "10/7", "5/8", COMBINE, "Udlagt året før")],
    [_s(FERT, "15/3", "15/4", SPREAD), _s("sproejtning", "20/5", "15/6", SPRAY, "Mod svamp"),
     _s("hoest", "10/7", "5/8", COMBINE, "Udlagt året før")],
)  # fmt: skip
_grass_clover = (
    [_s("slaet", "20/5", "10/6", MOWER, "1. slæt"), _s("slaet", "1/7", "25/7", MOWER, "2. slæt"),
     _s("slaet", "20/8", "15/9", MOWER, "3. slæt")],
    [_s(FERT, "15/3", "10/4", SPREAD), _s("slaet", "15/5", "5/6", MOWER, "1. slæt"),
     _s(FERT, "1/6", "15/6", SPREAD, "Efter 1. slæt"),
     _s("slaet", "25/6", "15/7", MOWER, "2. slæt"), _s("slaet", "5/8", "25/8", MOWER, "3. slæt"),
     _s("slaet", "15/9", "10/10", MOWER, "4. slæt")],
)  # fmt: skip
_fallow = [_s("slaet", "1/8", "31/8", MOWER, "Én gang om året; kan også slås i foråret (marts)")]
_willow = (
    [_s("hoest", "1/1", "15/3", "andet", "Hvert 3. år, på frossen jord")],
    [_s("hoest", "1/1", "15/3", "andet", "Hvert 3. år, på frossen jord"),
     _s(FERT, "15/4", "15/5", SPREAD, "Året efter høst")],
)  # fmt: skip

STANDARD.update({
    **_profile_pair("vaarhvede", *_spring_cereal(("20/3", "15/4"), ("15/8", "10/9"))),
    **_profile_pair("vinterrug", *_winter_cereal(("10/9", "5/10"), ("25/7", "20/8"))),
    **_profile_pair("vaarrug", *_spring_cereal(("20/3", "15/4"), ("10/8", "31/8"))),
    **_profile_pair("vinterbyg", *_winter_cereal(("10/9", "30/9"), ("15/7", "10/8"))),
    **_profile_pair("havre", *_spring_cereal(("20/3", "20/4"), ("10/8", "5/9"))),
    **_profile_pair("triticale", *_winter_cereal(("15/9", "10/10"), ("5/8", "31/8"))),
    **_profile_pair("vinterspelt", *_winter_cereal(("20/9", "15/10"), ("5/8", "31/8"))),
    **_profile_pair("vaarspelt", *_spring_cereal(("25/3", "20/4"), ("15/8", "10/9"))),
    **_profile_pair("aerter", *_pulse(("20/3", "20/4"), ("20/7", "20/8"))),
    **_profile_pair("lupin", *_pulse(("20/3", "15/4"), ("20/8", "20/9"))),
    **_profile_pair("linser", *_pulse(("15/4", "10/5"), ("10/8", "10/9"),
                                      "Gerne med havre som støtteafgrøde")),
    **_profile_pair("vinterraps", _rape_oeko, _rape_konv),
    **_profile_pair("oliehoer", *_row_crop(("10/4", "5/5"), ("20/8", "20/9"), hoe=1)),
    **_profile_pair("solsikke", *_row_crop(("20/4", "10/5"), ("15/9", "15/10"))),
    **_profile_pair("hamp", *_row_crop(("1/5", "20/5"), ("15/8", "15/9"), hoe=0,
                                       note="Tæt såning; hamp skygger selv ukrudtet væk")),
    **_profile_pair("boghvede", *_row_crop(("20/5", "10/6"), ("1/9", "30/9"), ("1/5", "5/6"),
                                           fert=False, hoe=0)),
    **_profile_pair("quinoa", *_row_crop(("10/4", "1/5"), ("1/9", "30/9"))),
    **_profile_pair("kommen", *_caraway),
    **_profile_pair("kloevergraes", *_grass_clover),
    **_profile_pair("brak", _fallow),
    **_profile_pair("pil", *_willow),
    **_regenerative("vinterhvede", "Vinterhvede", 11, (13,), [
        _s(TILL, "10/8", "31/8", DISC, "Let, 5 cm", foer=True, art="stubbearbejdning"),
        _s(SOW, "20/9", "10/10", DRILL, "Direkte i stubben", foer=True),
        _s(WEED, "15/3", "15/4", TINE),
        _s(SOW, "1/4", "25/4", DRILL, "Udlæg af hvidkløver"),
        _s(FERT, "15/3", "20/4", SPREAD, "Husdyrgødning"),
        _s("hoest", "5/8", "31/8", COMBINE),
    ], "Ingen pløjning; kløveren bliver liggende som efterafgrøde."),
    **_regenerative("vaarbyg", "Vårbyg", 1, (), [
        _s(TILL, "1/3", "31/3", MILL, "Fræs efterafgrøden ned, 5 cm"),
        _s(SOW, "25/3", "20/4", DRILL),
        _s(WEED, "1/5", "25/5", TINE),
        _s(SOW, "1/5", "25/5", DRILL, "Udlæg af efterafgrøde"),
        _s("hoest", "1/8", "25/8", COMBINE),
    ], "Overfladisk fræsning i stedet for pløjning, og altid noget grønt på marken."),
})  # fmt: skip


def _on(day: int, month: int, year: int) -> date:
    try:
        return date(year, month, day)
    except ValueError:  # 29 February
        return date(year, month, 28)


def period(s: Step, saeson: int) -> tuple[date, date]:
    """The step's first and last day for a harvest year; it may run over New Year."""
    start = _on(*s.fra, saeson - 1 if s.aar_foer else saeson)
    end = _on(*s.til, start.year)
    return start, end if end >= start else _on(*s.til, start.year + 1)


# --- the farm's own templates ---


def _read(t: Skabelon, steps: list[SkabelonTrin]) -> Template:
    trin = [
        Step(
            s.type,
            (s.fra_dag, s.fra_maaned),
            (s.til_dag, s.til_maaned),
            s.aar_foer,
            s.maskintype,
            s.maskine_id,
            s.input_id,
            s.dosis_pr_ha,
            s.note,
            s.art,
        )
        for s in steps
    ]
    trin.sort(key=lambda s: period(s, 2001))
    return Template(str(t.id), t.navn, t.afgroede_kode, t.dyrkningsform, tuple(trin), note=t.note,
                    regenerativ=bool(t.regenerativ))  # fmt: skip


def own(db: Session) -> list[Template]:
    steps: dict[int, list[SkabelonTrin]] = {}
    for s in db.scalars(select(SkabelonTrin).order_by(SkabelonTrin.id)):
        steps.setdefault(s.skabelon_id, []).append(s)
    rows = db.scalars(select(Skabelon).order_by(func.lower(Skabelon.navn)))
    return [_read(t, steps.get(t.id, [])) for t in rows]


def _own(db: Session, template_id: int) -> Skabelon:
    t = db.get(Skabelon, template_id)
    if t is None:
        raise TemplateError("Skabelonen findes ikke.")
    return t


def get(db: Session, key: str) -> Template:
    if key in STANDARD:
        return STANDARD[key]
    if not re.fullmatch(r"\d{1,9}", key or ""):
        raise TemplateError("Skabelonen findes ikke.")
    t = _own(db, int(key))
    q = select(SkabelonTrin).where(SkabelonTrin.skabelon_id == t.id).order_by(SkabelonTrin.id)
    return _read(t, list(db.scalars(q)))


def _parse_day(value: str | None) -> tuple[int, int]:
    m = re.fullmatch(r"\s*(\d{1,2})\s*[/.\- ]\s*(\d{1,2})\.?\s*", value or "")
    try:
        day, month = int(m[1]), int(m[2])
        date(2000, month, day)  # a leap year
    except (TypeError, ValueError) as e:
        wrong = f', ikke "{value}"' if value else ""
        raise TemplateError(f"Skriv dag og måned, fx 15/4{wrong}.") from e
    return day, month


def parse_dose(value: str | None) -> Decimal | None:
    v = (value or "").strip().replace(",", ".")
    if not v:
        return None
    try:
        dose = Decimal(v)
    except InvalidOperation as e:
        raise TemplateError("Dosis skal være et tal.") from e
    if not dose.is_finite() or not 0 < dose < 1_000_000:
        raise TemplateError("Dosis skal være større end 0.")
    return dose


def parse_tool(db: Session, value: str | None) -> tuple[str | None, int | None]:
    """A choice of machine: "id:5" (the farm's own) or "slags:plov" (a kind)."""
    kind, _, v = (value or "").partition(":")
    if not kind:
        return None, None
    if kind == "slags" and v in MACHINE_KINDS:
        return v, None
    if kind == "id" and re.fullmatch(r"\d{1,9}", v):
        m = db.get(Maskine, int(v))
        if m is not None and m.aktiv:
            return m.kategori, m.id
    raise TemplateError("Vælg en maskine fra listen.")


def _parse_step(db: Session, r: dict) -> Step:
    type_ = r.get("type")
    if type_ not in plan.PLAN_TYPES:
        raise TemplateError("Vælg hvilket arbejde hvert trin er.")
    label = plan.PLAN_TYPES[type_]
    try:
        fra, til = _parse_day(r.get("fra")), _parse_day(r.get("til"))
        kind, machine_id = parse_tool(db, r.get("redskab"))
        dose = parse_dose(r.get("dosis"))
    except TemplateError as e:
        raise TemplateError(f"{label}: {e}") from e
    item = None
    if re.fullmatch(r"\d{1,9}", str(r.get("input_id") or "")):
        item = db.get(Input, int(r["input_id"]))
        if item is None or item.arkiveret:
            raise TemplateError(f"{label}: Vælg en vare fra listen.")
        if item.type not in plan.MAY_USE_INPUT.get(type_, ()):
            raise TemplateError(f"{item.navn} kan ikke bruges til {label.lower()}.")
    elif dose is not None:
        raise TemplateError(f"{label}: Vælg den vare, dosis gælder.")
    art = None
    if type_ == "jordbearbejdning":
        art = r.get("art") or None
        if art is not None and art not in TILLAGE_KINDS:
            raise TemplateError(f"{label}: Vælg hvilken slags jordbearbejdning det er.")
        if art is None and kind:
            art = aktiviteter.ART_OF_KIND.get(kind)
        if art is None and machine_id:
            art = aktiviteter.ART_OF_KIND.get(db.get(Maskine, machine_id).kategori)
    return Step(
        type_,
        fra,
        til,
        r.get("aar") == "foer",
        kind,
        machine_id,
        item.id if item else None,
        dose,
        " ".join((r.get("note") or "").split())[:200] or None,
        art,
    )


def parse_form(
    db: Session, navn: str, kode: str, dyrkningsform: str, note: str, rows: list[dict],
    regenerativ: bool = False,
) -> Template:  # fmt: skip
    """A template from the form; rows without a kind of work and dates are left out."""
    navn = " ".join((navn or "").split())
    if not navn or len(navn) > 100:
        raise TemplateError("Giv skabelonen et navn på højst 100 tegn.")
    crop = db.get(Afgroede, int(kode)) if re.fullmatch(r"\d{1,6}", kode or "") else None
    if crop is None:
        raise TemplateError("Vælg en afgrøde fra listen.")
    if dyrkningsform not in FORMS:
        raise TemplateError("Vælg økologisk eller konventionel.")
    used = [r for r in rows if r.get("type") or r.get("fra") or r.get("til")]
    if not used:
        raise TemplateError("En skabelon skal have mindst ét trin.")
    if len(used) > MAX_STEPS:
        raise TemplateError(f"En skabelon kan højst have {MAX_STEPS} trin.")
    note = " ".join((note or "").split())[:500] or None
    steps = tuple(_parse_step(db, r) for r in used)
    return Template("", navn, crop.kode, dyrkningsform, steps, note=note, regenerativ=regenerativ)


def _write(db: Session, t: Skabelon, form: Template) -> Skabelon:
    clash = select(Skabelon.id).where(Skabelon.navn == form.navn)
    if t.id:
        clash = clash.where(Skabelon.id != t.id)
    if db.scalar(clash):
        raise TemplateError(f'Der er allerede en skabelon med navnet "{form.navn}".')
    t.navn, t.afgroede_kode = form.navn, form.afgroede_kode
    t.dyrkningsform, t.note, t.regenerativ = form.dyrkningsform, form.note, form.regenerativ
    db.add(t)
    db.flush()
    for old in db.scalars(select(SkabelonTrin).where(SkabelonTrin.skabelon_id == t.id)):
        db.delete(old)
    db.add_all(
        SkabelonTrin(
            skabelon_id=t.id,
            type=s.type,
            fra_dag=s.fra[0],
            fra_maaned=s.fra[1],
            til_dag=s.til[0],
            til_maaned=s.til[1],
            aar_foer=s.aar_foer,
            maskintype=s.maskintype,
            maskine_id=s.maskine_id,
            input_id=s.input_id,
            dosis_pr_ha=s.dosis_pr_ha,
            note=s.note,
            art=s.art,
        )
        for s in form.trin
    )
    db.flush()
    return t


def create(db: Session, form: Template) -> Skabelon:
    return _write(db, Skabelon(), form)


def update(db: Session, template_id: int, form: Template) -> Skabelon:
    return _write(db, _own(db, template_id), form)


def copy(db: Session, key: str) -> Skabelon:
    t = get(db, key)
    names = set(db.scalars(select(Skabelon.navn)))
    base = t.navn[:85]
    name, n = f"{base} (kopi)", 2
    while name in names:
        name, n = f"{base} (kopi {n})", n + 1
    return create(db, replace(t, navn=name))


def delete(db: Session, template_id: int) -> str:
    t = _own(db, template_id)
    name = t.navn
    db.delete(t)
    db.flush()
    return name


# --- using a template ---


@dataclass
class Choice:
    """A step as it will be planned."""

    type: str
    fra: date
    til: date
    redskab: str = ""  # as parse_tool reads it
    input_id: int | None = None
    dosis: Decimal | None = None
    note: str | None = None
    art: str | None = None  # tillage: its kind (P10)


@dataclass
class Proposal(Choice):
    valgt: bool = True
    advarsler: list[str] = field(default_factory=list)  # not ticked beforehand when it has any


def propose(
    db: Session, saeson: int, area_ids: list[int], key: str, today: date,
    kun_vandbare: bool = False,
) -> list[Proposal]:  # fmt: skip
    """The template's steps for these areas in this season. Saves nothing. With `kun_vandbare`
    (P10), irrigation is not ticked when none of the fields can be irrigated."""
    t = get(db, key)
    ids = [a.id for a in plan._areas(db, saeson, area_ids)]
    names = {r.id: r.titel for r in saesonplan.areas(db, saeson)}
    there = db.execute(
        saesonplan._live(
            select(AktivitetOmraade.omraade_id, Aktivitet.type, Aktivitet.dato, Aktivitet.dato_til)
            .join(Aktivitet, Aktivitet.id == AktivitetOmraade.aktivitet_id)
            .where(AktivitetOmraade.omraade_id.in_(ids))
        )
    ).all()
    machines = maskiner.active(db)
    active = {i.id: i for i in inputs.active(db)}
    seeds = [
        i
        for i in active.values()
        if i.type == "froe" and not i.er_efterafgroede and any(map(t.fits, saasaed.codes(i)))
    ]
    out = []
    for s in t.trin:
        start, end = period(s, saeson)
        machine = next((m for m in machines if m.id == s.maskine_id), None) or next(
            (m for m in machines if m.kategori == s.maskintype), None
        )
        item = active.get(s.input_id)
        dose = s.dosis_pr_ha if item else None
        if item is None and s.type == "saaning" and len(seeds) == 1:
            item = seeds[0]
        tool = f"slags:{s.maskintype}" if s.maskintype else ""
        p = Proposal(
            s.type,
            start,
            end,
            f"id:{machine.id}" if machine else tool,
            item.id if item else None,
            dose,
            s.note,
            s.art,
        )
        if s.type == "vanding" and kun_vandbare and not _irrigable(db, saeson, ids):
            p.advarsler.append("Ingen af markerne kan vandes (se Markplan).")
        clash = {
            names[area]
            for area, type_, first, last in there
            if type_ == s.type and first <= end and (last or first) >= start
        }
        if clash:
            p.advarsler.append(
                f"{', '.join(sorted(clash))} har allerede den slags arbejde i perioden."
            )
        if end < today:
            p.advarsler.append("Perioden er overstået.")
        p.valgt = not p.advarsler
        out.append(p)
    return out


def _irrigable(db: Session, saeson: int, area_ids: list[int]) -> list[int]:
    """The areas whose field can be irrigated."""
    if not area_ids:
        return []
    return list(db.scalars(
        select(Dyrkningsomraade.id)
        .join(MarkVersion, MarkVersion.id == Dyrkningsomraade.mark_version_id)
        .join(Mark, Mark.id == MarkVersion.mark_id)
        .where(Dyrkningsomraade.id.in_(area_ids), Mark.kan_vandes)
    ))  # fmt: skip


def for_crop(db: Session, kode: int | None) -> list[Template]:
    """P10: the templates that fit the crop and the farm's farming forms. The first is the
    default: the standard for the form, then the farm's own, then regenerative ones."""
    farm = db.scalar(select(Bedrift).order_by(Bedrift.id))
    forms = set(farm.dyrkningsformer or []) if farm else {"konventionel"}

    def ok(t: Template) -> bool:
        return (t.fits(kode) and t.dyrkningsform in forms
                and (not t.regenerativ or "regenerativ" in forms))  # fmt: skip

    mine = [t for t in own(db) if ok(t)]
    std = [t for t in STANDARD.values() if ok(t)]
    return [t for t in std if not t.regenerativ] + mine + [t for t in std if t.regenerativ]


def apply(
    db: Session, saeson: int, area_ids: list[int], choices: list[Choice], bruger_id: int | None,
    kun_vandbare: bool = False,
) -> list[Aktivitet]:  # fmt: skip
    """Plan the chosen steps: one pass per field and step. All of them, or none. With
    `kun_vandbare`, irrigation is only planned on fields that can be irrigated (P10)."""
    if not choices:
        raise plan.PlanError("Vælg mindst ét trin.")
    made = []
    with db.begin_nested():
        for c in choices:
            try:
                kind, machine_id = parse_tool(db, c.redskab)
                where = area_ids
                if c.type == "vanding" and kun_vandbare:
                    where = _irrigable(db, saeson, area_ids)
                    if not where:
                        continue
                tool = None
                if c.type == "jordbearbejdning" and kind and not machine_id:
                    tool = maskiner.KIND_LABELS[
                        kind
                    ]  # tillage needs a tool, also without a machine
                spraying = c.type == "sproejtning"
                work = plan.PlannedWork(
                    c.type,
                    c.fra,
                    dato_til=c.til,
                    redskab_id=machine_id,
                    input_id=c.input_id,
                    dosis_pr_ha=c.dosis,
                    note=None if spraying else c.note,
                    detaljer={"formaal": c.note} if spraying else {"redskab": tool} if tool else {},
                )
                if c.type == "jordbearbejdning":
                    art = c.art or aktiviteter.ART_OF_KIND.get(kind) if kind else c.art
                    if art:
                        work.detaljer = {**work.detaljer, "art": art}
                made += plan.plan_work(db, saeson, where, work, bruger_id)
            except (plan.PlanError, TemplateError) as e:
                label = plan.PLAN_TYPES.get(c.type, "Arbejdet")
                raise plan.PlanError(f"{label} {c.fra.day}/{c.fra.month}: {e}") from e
    return made
