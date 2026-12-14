"""The input catalogue (T3.1): seed, fertiliser, lime, plant protection products and other."""

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister.models import (
    INPUT_TYPES,
    INPUT_UNITS,
    MANURE_KINDS,
    AktivitetInput,
    Input,
    Lagerpost,
)

TYPE_LABELS = {
    "froe": "Frø/udsæd",
    "goedning": "Handelsgødning",
    "husdyrgoedning": "Husdyrgødning",
    "kalk": "Kalk",
    "middel": "Plantebeskyttelse",
    "andet": "Andet",
}
DEFAULT_UNIT = {
    "froe": "kg",
    "goedning": "kg",
    "husdyrgoedning": "t",
    "kalk": "t",
    "middel": "l",
    "andet": "kg",
}
FERTILISERS = ("goedning", "husdyrgoedning")


class InputError(ValueError):
    pass


# P15: the kind of manure from words in its name, when none is chosen (first match wins)
_KIND_WORDS = (
    ("afgasset", "afgasset"),
    ("biogas", "afgasset"),
    ("biokul", "biokul"),
    ("ajle", "ajle"),
    ("væskefraktion", "ajle"),
    ("fiber", "fiber"),
    ("dybstrøelse", "dybstroelse"),
    ("høns", "fjerkrae"),
    ("fjerkræ", "fjerkrae"),
    ("kylling", "fjerkrae"),
    ("hest", "heste"),
    ("pelsdyr", "pelsdyrgylle"),
    ("mink", "pelsdyrgylle"),
    ("svinegylle", "svinegylle"),
    ("kvæggylle", "kvaeggylle"),
    ("svin", "svinegylle"),
    ("so", "svinegylle"),
    ("kvæg", "kvaeggylle"),
    ("ko", "kvaeggylle"),
)


def guess_kind(navn: str) -> str:
    """'Kvæggylle' -> kvaeggylle; anything not recognised is "anden" (fx fast møg)."""
    words = navn.lower().replace(",", " ").split()
    low = navn.lower()
    for word, kind in _KIND_WORDS:
        if (len(word) > 2 and word in low) or word in words:
            return kind
    return "anden"


@dataclass
class InputForm:
    type: str
    navn: str
    enhed: str
    reg_nr: str | None = None
    n_pct: float | None = None
    p_pct: float | None = None
    k_pct: float | None = None
    s_pct: float | None = None
    udnyttelse_pct: float | None = None
    husdyr_art: str | None = None


def _pct(value: str | None, label: str) -> float | None:
    v = (value or "").strip().replace(",", ".")
    if not v:
        return None
    try:
        f = float(v)
    except ValueError as e:
        raise InputError(f"{label} skal være et tal.") from e
    if not 0 <= f <= 100:
        raise InputError(f"{label} skal være mellem 0 og 100 %.")
    return f


def parse_form(
    type_: str,
    navn: str,
    enhed: str,
    reg_nr: str = "",
    n: str = "",
    p: str = "",
    k: str = "",
    s: str = "",
    udnyttelse: str = "",
    husdyr_art: str = "",
) -> InputForm:
    """Content as % of the weight. For manure the page asks for kg per t and divides by 10."""
    if type_ not in INPUT_TYPES:
        raise InputError("Vælg en type.")
    navn = " ".join((navn or "").split())
    if not navn:
        raise InputError("Skriv et navn.")
    if len(navn) > 200:
        raise InputError("Navnet må højst være 200 tegn.")
    enhed = enhed or DEFAULT_UNIT[type_]
    if enhed not in INPUT_UNITS:
        raise InputError("Vælg en enhed.")
    reg = " ".join((reg_nr or "").split()) or None
    if type_ == "middel" and not reg:
        raise InputError("Et plantebeskyttelsesmiddel skal have et registreringsnummer.")
    form = InputForm(type_, navn, enhed, reg)
    if type_ in FERTILISERS:
        form.n_pct, form.p_pct, form.k_pct = _pct(n, "N"), _pct(p, "P"), _pct(k, "K")
        form.s_pct = _pct(s, "S")
    if type_ == "husdyrgoedning":
        form.udnyttelse_pct = _pct(udnyttelse, "Udnyttelse")
        form.husdyr_art = (husdyr_art or "").strip() or guess_kind(navn)
        if form.husdyr_art not in MANURE_KINDS:
            raise InputError("Vælg husdyrgødningens art.")
    return form


def create(db: Session, form: InputForm) -> Input:
    clash = db.scalar(
        select(Input.id).where(
            Input.type == form.type, Input.navn == form.navn, Input.arkiveret.is_(False)
        )
    )
    if clash:
        raise InputError(f"{form.navn} findes allerede i kataloget.")
    item = Input(
        type=form.type,
        navn=form.navn,
        enhed=form.enhed,
        reg_nr=form.reg_nr,
        n_pct=form.n_pct,
        p_pct=form.p_pct,
        k_pct=form.k_pct,
        s_pct=form.s_pct,
        udnyttelse_pct=form.udnyttelse_pct,
        husdyr_art=form.husdyr_art,
        arkiveret=False,
    )
    db.add(item)
    db.flush()
    return item


def in_use(db: Session, input_id: int) -> bool:
    """Used in field work or with stock movements: then it is archived, not deleted."""
    used = db.scalar(select(AktivitetInput.id).where(AktivitetInput.input_id == input_id).limit(1))
    stocked = db.scalar(select(Lagerpost.id).where(Lagerpost.input_id == input_id).limit(1))
    return used is not None or stocked is not None


def remove(db: Session, item: Input) -> str:
    """Delete an unused input; archive one that has been used (history keeps it)."""
    if in_use(db, item.id):
        item.arkiveret = True
        db.flush()
        return "arkiveret"
    db.delete(item)
    db.flush()
    return "slettet"


def active(db: Session, types: tuple[str, ...] | None = None) -> list[Input]:
    q = select(Input).where(Input.arkiveret.is_(False)).order_by(Input.type, Input.navn)
    if types:
        q = q.where(Input.type.in_(types))
    return list(db.scalars(q))


def used_ids(db: Session) -> set[int]:
    """The inputs the farm uses: in field work or with stock movements."""
    return set(db.scalars(select(AktivitetInput.input_id))) | set(
        db.scalars(select(Lagerpost.input_id))
    )


def grouped(items: list[Input], used: set[int]) -> list[tuple[str, list[Input]]]:
    """For a list to choose from (U6): those in use first."""
    return [
        ("I brug", [i for i in items if i.id in used]),
        ("Øvrige", [i for i in items if i.id not in used]),
    ]
