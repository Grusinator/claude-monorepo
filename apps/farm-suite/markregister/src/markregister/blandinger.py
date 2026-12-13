"""Seed mixtures (P13): intercrops and catch-crop mixtures made from the farm's own seed.

A mixture is a seed (input of type "froe") with seeds per m² and parts in `blanding_del`, each
another seed with its share of the seeds. Each part's kg per ha is
seeds per m² × share × TKV (g) / 100 / germination; the mixture's TKV is the sum of
share × TKV / germination, so the usual kg per ha = seeds per m² × TKV / 100 holds for the whole.
An intercrop gets a crop code from the fællesskema (suggested from its parts); a catch-crop
mixture has none, as catch crops have no crop code.
"""

from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from markregister import goedning
from markregister.models import Afgroede, BlandingDel, Input

TYPES = {"samdyrkning": "Samdyrkning", "efterafgroede": "Efterafgrøde"}
PARTS_SHOWN = 6  # rows in the form
HUNDRED = Decimal(100)


class BlendError(ValueError):
    pass


@dataclass
class BlendForm:
    navn: str
    type: str
    froe_pr_m2: Decimal
    afgroede_kode: int | None  # chosen by hand; None = the suggestion
    dele: list[tuple[Input, Decimal]]


@dataclass
class Part:
    input: Input
    andel_pct: Decimal
    kg_ha: Decimal | None = None
    vaegt_pct: Decimal | None = None
    kr_ha: Decimal | None = None
    vaegt_noejagtig: Decimal | None = None  # unrounded, stored on the part (P14)


@dataclass
class Mix:
    dele: list[Part]
    kg_ha: Decimal | None
    kr_ha: Decimal | None
    tkv_g: Decimal | None
    forslag_kode: int | None
    mangler: list[str] = field(default_factory=list)


def _number(text: str | None, label: str) -> Decimal:
    try:
        return Decimal((text or "").strip().replace(",", "."))
    except InvalidOperation as e:
        raise BlendError(f"{label} skal være et tal.") from e


def _is_blend(db: Session, item: Input) -> bool:
    return (
        db.scalar(select(BlandingDel.id).where(BlandingDel.blanding_id == item.id).limit(1))
        is not None
    )


def parse_form(
    db: Session, navn: str, type_: str, froe_pr_m2: str, afgroede: str, dele: list[tuple[str, str]]
) -> BlendForm:
    navn = " ".join((navn or "").split())
    if not navn:
        raise BlendError("Giv blandingen et navn.")
    if len(navn) > 200:
        raise BlendError("Navnet må højst være 200 tegn.")
    if type_ not in TYPES:
        raise BlendError("Vælg om det er en efterafgrøde eller samdyrkning.")
    m2 = _number(froe_pr_m2, "Frø pr. m²")
    if not 1 <= m2 <= 5000:
        raise BlendError("Frø pr. m² skal være mellem 1 og 5000.")
    code = None
    if (afgroede or "").strip():
        crop = db.get(Afgroede, int(afgroede)) if afgroede.strip().isdigit() else None
        if crop is None:
            raise BlendError("Vælg en afgrødekode fra listen.")
        code = crop.kode
    parts: list[tuple[Input, Decimal]] = []
    for input_id, share in dele:
        if not (input_id or "").strip() and not (share or "").strip():
            continue
        item = db.get(Input, int(input_id)) if (input_id or "").strip().isdigit() else None
        if item is None or item.type != "froe" or item.arkiveret or _is_blend(db, item):
            raise BlendError("Vælg såsæd fra lageret som komponent.")
        try:
            pct = Decimal((share or "").strip().replace(",", "."))
        except InvalidOperation:
            pct = Decimal(-1)
        if not 0 < pct <= 100:
            raise BlendError("Andelen skal være et tal mellem 0 og 100.")
        if any(p.id == item.id for p, _ in parts):
            raise BlendError(f"{item.navn} er med to gange.")
        parts.append((item, pct))
    if len(parts) < 2:
        raise BlendError("En blanding skal have mindst to komponenter.")
    total = sum((p for _, p in parts), Decimal(0))
    if abs(total - HUNDRED) > Decimal("0.5"):
        raise BlendError(f"Andelene skal give 100 % (nu {total.normalize():f} %).")
    return BlendForm(navn, type_, m2, code, parts)


def _suggest(db: Session, parts: list[Part], type_: str) -> int | None:
    """The fællesskema code of an intercrop from its parts' crop groups (and legume weight)."""
    if type_ != "samdyrkning":
        return None
    crops = [
        db.get(Afgroede, p.input.afgroede_kode) if p.input.afgroede_kode else None for p in parts
    ]
    if any(c is None for c in crops):
        return None
    groups = {c.gruppe for c in crops}
    if groups == {"korn"}:
        return 17 if any("vinter" in c.navn.lower() for c in crops) else 4
    if groups == {"korn", "baelgsaed"}:
        if any(p.vaegt_pct is None for p in parts):
            return None
        legumes = sum((p.vaegt_pct for p, c in zip(parts, crops, strict=True)
                       if c.gruppe == "baelgsaed"), Decimal(0))  # fmt: skip
        return 18 if legumes >= 50 else 7
    return {frozenset({"baelgsaed"}): 54, frozenset({"olie"}): 182}.get(frozenset(groups))


def work_out(db: Session, form: BlendForm) -> Mix:
    parts = [Part(item, pct) for item, pct in form.dele]
    missing = []
    tkv = Decimal(0)
    for p in parts:
        if p.input.tkv_g is None:
            missing.append(f"{p.input.navn} mangler tusindkornsvægt.")
            continue
        germ = Decimal(str(p.input.spireevne_pct or 100)) / HUNDRED
        per_seed = Decimal(str(p.input.tkv_g)) / germ
        p.kg_ha = (form.froe_pr_m2 * p.andel_pct / HUNDRED * per_seed / HUNDRED).quantize(
            Decimal("0.1")
        )
        tkv += p.andel_pct / HUNDRED * per_seed
        price = goedning.unit_price(db, p.input.id)
        p.kr_ha = (p.kg_ha * price).quantize(Decimal(1)) if price is not None else None
    if missing:
        return Mix(parts, None, None, None, _suggest(db, parts, form.type), missing)
    total = sum((p.kg_ha for p in parts), Decimal(0))
    for p in parts:
        p.vaegt_pct = (p.kg_ha * HUNDRED / total).quantize(Decimal("0.1")) if total else None
        p.vaegt_noejagtig = p.kg_ha * HUNDRED / total if total else None
    prices = [p.kr_ha for p in parts]
    kr = sum(prices, Decimal(0)) if all(x is not None for x in prices) else None
    return Mix(parts, total, kr, tkv.quantize(Decimal("0.1")), _suggest(db, parts, form.type))


def _apply(db: Session, item: Input, form: BlendForm) -> None:
    mix = work_out(db, form)
    if mix.mangler:  # P14: the weight shares draw the parts from the stock
        raise BlendError(f"{mix.mangler[0][:-1]}; ret den under Varekatalog.")
    item.navn = form.navn
    item.froe_pr_m2 = form.froe_pr_m2
    item.er_efterafgroede = form.type == "efterafgroede"
    item.afgroede_kode = None if item.er_efterafgroede else (form.afgroede_kode or mix.forslag_kode)
    if not item.er_efterafgroede and item.afgroede_kode is None:
        raise BlendError("Vælg fællesskemakoden for samdyrkningen.")
    item.tkv_g = mix.tkv_g
    item.spireevne_pct = None
    item.sort = None
    db.execute(delete(BlandingDel).where(BlandingDel.blanding_id == item.id))
    for part in mix.dele:
        weight = part.vaegt_noejagtig.quantize(Decimal("0.001"))
        db.add(BlandingDel(blanding_id=item.id, del_id=part.input.id, andel_pct=part.andel_pct,
                           vaegt_pct=weight))  # fmt: skip
    db.flush()


def _clash(db: Session, navn: str, own_id: int | None = None) -> None:
    q = select(Input.id).where(Input.type == "froe", Input.navn == navn, Input.arkiveret.is_(False))
    if own_id is not None:
        q = q.where(Input.id != own_id)
    if db.scalar(q):
        raise BlendError(f"{navn} findes allerede.")


def create(db: Session, form: BlendForm) -> Input:
    _clash(db, form.navn)
    item = Input(type="froe", enhed="kg", navn=form.navn, arkiveret=False, andre_koder=[])
    db.add(item)
    db.flush()
    _apply(db, item, form)
    return item


def _get(db: Session, item_id: int) -> Input:
    item = db.get(Input, item_id)
    if item is None or item.arkiveret or not _is_blend(db, item):
        raise BlendError("Blandingen findes ikke.")
    return item


def update(db: Session, item_id: int, form: BlendForm) -> Input:
    item = _get(db, item_id)
    _clash(db, form.navn, item.id)
    _apply(db, item, form)
    return item


def remove(db: Session, item_id: int) -> None:
    """Archived like other seed: sowings and stock keep pointing to it."""
    _get(db, item_id).arkiveret = True
    db.flush()


def form_of(db: Session, item: Input) -> BlendForm:
    rows = db.scalars(select(BlandingDel).where(BlandingDel.blanding_id == item.id)
                      .order_by(BlandingDel.andel_pct.desc(), BlandingDel.id)).all()  # fmt: skip
    return BlendForm(
        item.navn,
        "efterafgroede" if item.er_efterafgroede else "samdyrkning",
        Decimal(str(item.froe_pr_m2 or 0)),
        item.afgroede_kode,
        [(db.get(Input, r.del_id), Decimal(str(r.andel_pct))) for r in rows],
    )


def all_(db: Session) -> list[tuple[Input, Mix]]:
    ids = select(BlandingDel.blanding_id)
    items = db.scalars(select(Input).where(Input.id.in_(ids), Input.arkiveret.is_(False))
                       .order_by(Input.navn)).all()  # fmt: skip
    return [(i, work_out(db, form_of(db, i))) for i in items]


def blend_ids(db: Session) -> set[int]:
    return set(db.scalars(select(BlandingDel.blanding_id)))


def intercrops(db: Session) -> list[Input]:
    """Intercrop mixtures for the crop list on Afgrødeplan."""
    return [i for i, _ in all_(db) if not i.er_efterafgroede and i.afgroede_kode]
