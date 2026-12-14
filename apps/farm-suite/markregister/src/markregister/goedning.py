"""Fertiliser and manure: types (with standard types to start from), stock, and amounts.

Stock = purchases, own production and counts (lagerpost) minus what done field work has used.
Planned work is shown as planned use, not taken from the stock. Amounts in a pass can be given
per ha, in total or as kg N per ha; they are turned into a dose per ha of the product.
"""

from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from markregister import antagelser, inputs
from markregister.display import number
from markregister.models import (
    STOCK_KINDS,
    Aktivitet,
    AktivitetInput,
    AktivitetOmraade,
    BlandingDel,
    Input,
    Lagerpost,
    MarkVersion,
)

# Weight of one unit in kg (m³ of slurry is counted as one tonne).
TO_KG = {"kg": Decimal(1), "t": Decimal(1000), "m3": Decimal(1000)}
KIND_LABELS = {
    "koeb": "Køb",
    "produceret": "Egen produktion",
    "optaelling": "Optælling",
    "andet": "Andet",
}
AMOUNT_KINDS = ("pr_ha", "i_alt", "kg_n", "froe_m2")
# Types on the fertiliser page (lime and other products: midler.py).
PAGE_TYPES = ("goedning", "husdyrgoedning")

# Standard types to start from. Typical contents only: correct them from the invoice or the
# manure analysis. Commercial fertiliser in % N-P-K-S; manure in kg per t, with a suggested
# N utilisation (check the current fertiliser rules, "gødskningsbekendtgørelsen").
PRESETS = [
    {"navn": "NS 27-4", "type": "goedning", "enhed": "kg", "n": 27, "p": 0, "k": 0, "s": 4},
    {"navn": "NPK 21-3-10", "type": "goedning", "enhed": "kg", "n": 21, "p": 3, "k": 10, "s": 0},
    {"navn": "NPK 23-3-7", "type": "goedning", "enhed": "kg", "n": 23, "p": 3, "k": 7, "s": 0},
    {"navn": "NPK 16-4-12", "type": "goedning", "enhed": "kg", "n": 16, "p": 4, "k": 12, "s": 0},
    {"navn": "NPK 14-3-15", "type": "goedning", "enhed": "kg", "n": 14, "p": 3, "k": 15, "s": 0},
    {
        "navn": "Kalkammonsalpeter 27",
        "type": "goedning",
        "enhed": "kg",
        "n": 27,
        "p": 0,
        "k": 0,
        "s": 0,
    },
    {
        "navn": "Ammoniumsulfat 21-0-0-24",
        "type": "goedning",
        "enhed": "kg",
        "n": 21,
        "p": 0,
        "k": 0,
        "s": 24,
    },
    {"navn": "Urea 46", "type": "goedning", "enhed": "kg", "n": 46, "p": 0, "k": 0, "s": 0},
    {"navn": "Kali 50", "type": "goedning", "enhed": "kg", "n": 0, "p": 0, "k": 50, "s": 0},
    {
        "navn": "Tripelsuperfosfat 0-20-0",
        "type": "goedning",
        "enhed": "kg",
        "n": 0,
        "p": 20,
        "k": 0,
        "s": 0,
    },
    {"navn": "PK 0-4-21", "type": "goedning", "enhed": "kg", "n": 0, "p": 4, "k": 21, "s": 0},
    {
        "navn": "Kvæggylle",
        "type": "husdyrgoedning",
        "enhed": "t",
        "n": 5.0,
        "p": 0.8,
        "k": 4.0,
        "s": 0.5,
        "art": "kvaeggylle",
    },
    {
        "navn": "Svinegylle",
        "type": "husdyrgoedning",
        "enhed": "t",
        "n": 5.0,
        "p": 1.0,
        "k": 2.5,
        "s": 0.4,
        "art": "svinegylle",
    },
    {
        "navn": "Afgasset gylle",
        "type": "husdyrgoedning",
        "enhed": "t",
        "n": 4.5,
        "p": 0.8,
        "k": 3.0,
        "s": 0.4,
        "art": "afgasset",
    },
    {
        "navn": "Dybstrøelse, kvæg",
        "type": "husdyrgoedning",
        "enhed": "t",
        "n": 6.5,
        "p": 1.2,
        "k": 7.0,
        "s": 0.8,
        "art": "dybstroelse",
    },
    {
        "navn": "Fast møg",
        "type": "husdyrgoedning",
        "enhed": "t",
        "n": 6.0,
        "p": 1.5,
        "k": 4.0,
        "s": 0.8,
        "art": "anden",
    },
    {
        "navn": "Hønsegødning, tørret",
        "type": "husdyrgoedning",
        "enhed": "t",
        "n": 25,
        "p": 10,
        "k": 20,
        "s": 3,
        "art": "fjerkrae",
    },
]


class FertiliserError(ValueError):
    pass


def _q(d: Decimal, places: str = "0.001") -> Decimal:
    return d.quantize(Decimal(places), rounding=ROUND_HALF_UP)


def per_unit(item: Input) -> dict[str, Decimal]:
    """kg N, P, K and S in one unit of the input (one kg, one t or one m³)."""
    factor = TO_KG.get(item.enhed)
    if factor is None:
        return {}
    return {
        k: _q(factor * Decimal(str(getattr(item, f"{k}_pct") or 0)) / 100, "0.0001")
        for k in ("n", "p", "k", "s")
    }


def kind_label(kind: str | None) -> str:
    """'Svinegylle'; the short form, without the examples in brackets."""
    return antagelser.MANURE_KINDS.get(kind or "anden", "").split(" (")[0]


def utilisation(item: Input, a: antagelser.Values | None = None) -> Decimal:
    """% of the manure's N that counts (P15): the type's own value, else the requirement for its
    kind in the farm's assumptions."""
    if item.udnyttelse_pct is not None:
        return Decimal(str(item.udnyttelse_pct))
    a = a or antagelser.DEFAULT
    return Decimal(str(a.MANURE_UTILISATION[item.husdyr_art or "anden"]))


def content_text(item: Input, a: antagelser.Values | None = None) -> str:
    """'N 27 · S 4 %' for commercial fertiliser, '5 kg N · 0,8 kg P … pr. t' for manure, with
    its kind (unless the name says it) and the utilisation."""
    if item.type == "husdyrgoedning":
        u = per_unit(item)
        parts = [f"{number(u[k])} kg {k.upper()}" for k in ("n", "p", "k", "s") if u.get(k)]
        bits = [" · ".join(parts) + f" pr. {item.enhed.replace('m3', 'm³')}"] if parts else []
        kind = kind_label(item.husdyr_art).lower()
        if kind and kind not in item.navn.lower():
            bits.append(kind)
        own = item.udnyttelse_pct is not None
        bits.append(f"udnyttelse {number(utilisation(item, a))} %" + ("" if own else " (krav)"))
        return " · ".join(bits)
    parts = [
        f"{k.upper()} {number(getattr(item, f'{k}_pct'))}"
        for k in ("n", "p", "k", "s")
        if getattr(item, f"{k}_pct")
    ]
    return " · ".join(parts) + " %" if parts else ""


def form_values(type_: str, n: str, p: str, k: str, s: str) -> tuple[str, str, str, str]:
    """The page asks for manure in kg per t: stored as % of the weight (kg per t / 10)."""
    if type_ != "husdyrgoedning":
        return n, p, k, s

    def pct(v: str) -> str:
        v = (v or "").strip().replace(",", ".")
        if not v:
            return ""
        try:
            return str(Decimal(v) / 10)
        except ArithmeticError as e:
            raise FertiliserError("Indholdet skal være tal (kg pr. t).") from e

    return pct(n), pct(p), pct(k), pct(s)


# --- stock ---


@dataclass
class StockRow:
    input: Input
    indhold: str
    tilgaaet: Decimal  # purchases, own production and counts
    brugt: Decimal  # done field work, all seasons
    beholdning: Decimal
    planlagt: Decimal  # planned field work
    rest: Decimal  # stock after the planned work
    spredt_saeson: Decimal  # done field work in the chosen season


def mixtures(db: Session) -> dict[int, list[tuple[int, Decimal]]]:
    """P14: mixture id -> [(part id, share of the weight 0–1)]. A mixture is a proxy on the
    stock: nothing is mixed before it is used."""
    out: dict[int, list[tuple[int, Decimal]]] = {}
    for bid, pid, w in db.execute(select(BlandingDel.blanding_id, BlandingDel.del_id,
                                         BlandingDel.vaegt_pct)):  # fmt: skip
        out.setdefault(bid, []).append((pid, Decimal(str(w or 0)) / 100))
    return out


def expand(amounts: dict[int, Decimal], mixes: dict) -> dict[int, Decimal]:
    """Amounts of mixtures moved to their parts by weight (P14)."""
    out: dict[int, Decimal] = {}
    for iid, amount in amounts.items():
        for pid, share in mixes.get(iid, [(iid, Decimal(1))]):
            out[pid] = out.get(pid, Decimal(0)) + amount * share
    return {i: _q(a) for i, a in out.items()}


def _used(db: Session, status: str, saeson: int | None = None) -> dict[int, Decimal]:
    q = (
        select(AktivitetInput.input_id, func.sum(AktivitetInput.maengde))
        .join(Aktivitet, Aktivitet.id == AktivitetInput.aktivitet_id)
        .where(
            Aktivitet.status == status,
            Aktivitet.slettet.is_(None),
            Aktivitet.erstattet.is_(None),
            Aktivitet.annulleret.is_(None),
        )
        .group_by(AktivitetInput.input_id)
    )
    if saeson is not None:
        q = q.where(Aktivitet.saeson == saeson)
    return expand({i: Decimal(str(t)) for i, t in db.execute(q)}, mixtures(db))


def stock(db: Session, saeson: int | None = None, types=inputs.FERTILISERS) -> list[StockRow]:
    mixes = mixtures(db)
    items = [i for i in inputs.active(db, types) if i.id not in mixes]  # P14: no stock of their own
    ins = {
        i: Decimal(str(t))
        for i, t in db.execute(
            select(Lagerpost.input_id, func.sum(Lagerpost.maengde)).group_by(Lagerpost.input_id)
        )
    }
    done, planned = _used(db, "udfoert"), _used(db, "planlagt")
    spread = _used(db, "udfoert", saeson) if saeson else {}
    a = antagelser.of(db)
    rows = []
    for item in items:
        held = ins.get(item.id, Decimal(0)) - done.get(item.id, Decimal(0))
        plan = planned.get(item.id, Decimal(0))
        rows.append(
            StockRow(
                input=item,
                indhold=content_text(item, a),
                tilgaaet=ins.get(item.id, Decimal(0)),
                brugt=done.get(item.id, Decimal(0)),
                beholdning=held,
                planlagt=plan,
                rest=held - plan,
                spredt_saeson=spread.get(item.id, Decimal(0)),
            )
        )
    return rows


@dataclass
class ToBuy:
    input: Input
    maengde: Decimal  # missing for the planned work
    kr: (
        Decimal | None
    )  # at the weighted price of earlier purchases; None: never bought with a price


def shopping_list(db: Session, rows: list[StockRow]) -> list[ToBuy]:
    """What the planned work needs beyond the stock (V17), with an estimated price."""
    out = []
    for r in rows:
        if r.rest < 0:
            unit = unit_price(db, r.input.id)
            kr = (-r.rest * unit).quantize(Decimal("1")) if unit is not None else None
            out.append(ToBuy(r.input, -r.rest, kr))
    return out


def on_stock(db: Session, input_id: int) -> Decimal:
    """What is held; for a mixture (P14) how much can be mixed from its parts, in whole kg."""
    parts = mixtures(db).get(input_id)
    if parts is not None:
        held = [on_stock(db, pid) / share for pid, share in parts if share > 0]
        return max(Decimal(0), min(held, default=Decimal(0))).quantize(Decimal(1), "ROUND_FLOOR")
    ins = db.scalar(select(func.sum(Lagerpost.maengde)).where(Lagerpost.input_id == input_id))
    return Decimal(str(ins or 0)) - _used(db, "udfoert").get(input_id, Decimal(0))


def register(
    db: Session,
    input_id: int,
    dato: date,
    art: str,
    maengde: Decimal,
    note: str | None,
    bruger_id: int | None,
    pris_kr: Decimal | None = None,
) -> Lagerpost:
    """A purchase, own production or other movement; a count is stored as the difference.
    A purchase can carry what it cost in total (V17)."""
    item = db.get(Input, input_id)
    if item is None or item.arkiveret:
        raise FertiliserError("Vælg en type fra listen.")
    if input_id in mixtures(db):
        raise FertiliserError(f"{item.navn} har intet lager: den blandes, når den bruges. "
                              "Registrér komponenterne.")  # fmt: skip
    if art not in STOCK_KINDS:
        raise FertiliserError("Vælg hvad det er (køb, egen produktion, optælling).")
    if art in ("koeb", "produceret") and maengde <= 0:
        raise FertiliserError("Mængden skal være større end 0.")
    if pris_kr is not None and (pris_kr < 0 or art != "koeb"):
        raise FertiliserError("En pris kan kun stå på et køb og kan ikke være negativ.")
    if art == "optaelling":
        if maengde < 0:
            raise FertiliserError("En optælling kan ikke være negativ.")
        counted = maengde
        maengde = counted - on_stock(db, input_id)
        note = f"Optalt {number(counted, 3)} {item.enhed}" + (f". {note}" if note else "")
    post = Lagerpost(
        input_id=input_id,
        dato=dato,
        art=art,
        maengde=_q(maengde),
        note=note,
        registreret_af=bruger_id,
        pris_kr=pris_kr.quantize(Decimal("0.01")) if pris_kr is not None else None,
    )
    db.add(post)
    db.flush()
    return post


def unit_price(db: Session, input_id: int) -> Decimal | None:
    """kr per unit: the purchases with a price, weighted by amount (V17). A mixture (P14): its
    parts' prices weighted by weight; None when a part has none."""
    parts = mixtures(db).get(input_id)
    if parts is not None:
        prices = [(unit_price(db, pid), share) for pid, share in parts]
        if not prices or any(p is None for p, _ in prices):
            return None
        return sum((p * s for p, s in prices), Decimal(0)).quantize(Decimal("0.01"))
    kr, amount = db.execute(
        select(func.sum(Lagerpost.pris_kr), func.sum(Lagerpost.maengde)).where(
            Lagerpost.input_id == input_id,
            Lagerpost.art == "koeb",
            Lagerpost.pris_kr.is_not(None),
        )
    ).one()
    if not kr or not amount:
        return None
    return (Decimal(str(kr)) / Decimal(str(amount))).quantize(Decimal("0.01"))


def movements(
    db: Session, limit: int = 30, types: tuple[str, ...] = PAGE_TYPES
) -> list[tuple[Lagerpost, Input]]:
    return list(
        db.execute(
            select(Lagerpost, Input)
            .join(Input, Input.id == Lagerpost.input_id)
            .where(Input.type.in_(types))
            .order_by(Lagerpost.dato.desc(), Lagerpost.id.desc())
            .limit(limit)
        ).tuples()
    )


def delete_movement(db: Session, post_id: int) -> Lagerpost:
    post = db.get(Lagerpost, post_id)
    if post is None:
        raise FertiliserError("Posten findes ikke.")
    db.delete(post)
    db.flush()
    return post


# --- amounts in a pass ---


def dose_per_ha(item: Input, kind: str, value: Decimal, area_ha: Decimal) -> Decimal:
    """The dose per ha of the product from an amount given per ha, in total, as kg N per ha,
    or (seed) as seeds per m² with the seed's thousand-grain weight."""
    if value is None or value <= 0:
        raise FertiliserError("Mængden skal være større end 0.")
    if kind == "pr_ha":
        return value
    if kind == "i_alt":
        if area_ha <= 0:
            raise FertiliserError("Arealet er 0.")
        return _q(value / area_ha)
    if kind == "kg_n":
        n = per_unit(item).get("n") or Decimal(0)
        if n <= 0:
            raise FertiliserError(
                f"{item.navn} har intet N-indhold. Angiv mængden pr. ha eller i alt."
            )
        return _q(value / n)
    if kind == "froe_m2":
        if not item.tkv_g:
            raise FertiliserError(
                f"{item.navn} har ingen tusindkornsvægt. Angiv den under Såsæd, "
                "eller angiv mængden i kg pr. ha."
            )
        from markregister.saasaed import kg_per_ha

        return _q(kg_per_ha(value, Decimal(str(item.tkv_g))))
    raise FertiliserError("Vælg om mængden er pr. ha, i alt eller kg N pr. ha.")


def manure_n_per_ha(db: Session, saeson: int) -> Decimal:
    """Total N in the season's manure passes (planned and done) per ha of the farm's fields
    (P15): what decides the catch crop's effect (DCA rapport 174: over 80 kg N/ha)."""
    farm_ha = db.scalar(select(func.sum(MarkVersion.areal_ha)).where(MarkVersion.saeson == saeson))
    if not farm_ha:
        return Decimal(0)
    rows = db.execute(
        select(Input, AktivitetInput.dosis_pr_ha, func.sum(AktivitetOmraade.areal_ha))
        .join(AktivitetInput, AktivitetInput.input_id == Input.id)
        .join(Aktivitet, Aktivitet.id == AktivitetInput.aktivitet_id)
        .join(AktivitetOmraade, AktivitetOmraade.aktivitet_id == Aktivitet.id)
        .where(
            Input.type == "husdyrgoedning",
            Aktivitet.saeson == saeson,
            Aktivitet.slettet.is_(None),
            Aktivitet.erstattet.is_(None),
            Aktivitet.annulleret.is_(None),
        )
        .group_by(Input.id, AktivitetInput.id, AktivitetInput.dosis_pr_ha)
    ).all()
    kg = sum(
        (Decimal(str(dose or 0)) * (per_unit(item).get("n") or 0) * Decimal(str(ha))
         for item, dose, ha in rows),
        Decimal(0),
    )  # fmt: skip
    return _q(kg / Decimal(str(farm_ha)), "0.1")
