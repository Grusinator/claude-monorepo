"""Sales and prices (V17): buyers, prices per crop over time, the price to plan with.

When the farm has no price of its own for a crop, Danmarks Statistik's sales prices (LPRIS11,
conventional or organic, the mean of the newest 12 months) stand in and are marked as such.

A price is kr per tonne for a crop on a day: free sale (a quote or what was paid), a contract or an
offer, from a buyer or not. The price to plan with for a crop is the newest contract price, else the
mean of the free prices of the last 12 months; V18 uses it for the gross margin.
"""

import statistics
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from markregister import afgroedeprofiler
from markregister.adapters import dst
from markregister.models import (
    PRICE_FORMS,
    Afgroede,
    Aftager,
    Bedrift,
    Salgspris,
    StatistikPris,
)

FORM_LABELS = {"frit": "Frit salg", "kontrakt": "Kontrakt", "tilbud": "Tilbud"}


class PriceError(ValueError):
    pass


def add_buyer(db: Session, navn: str, note: str | None) -> Aftager:
    navn = " ".join((navn or "").split())[:200]
    if not navn:
        raise PriceError("Skriv aftagerens navn.")
    if db.scalar(select(Aftager).where(Aftager.navn == navn)):
        raise PriceError(f"{navn} findes allerede.")
    buyer = Aftager(navn=navn, note=note)
    db.add(buyer)
    db.flush()
    return buyer


def add_price(
    db: Session,
    kode: int,
    dato: date,
    kr_pr_t: Decimal,
    form: str,
    aftager_id: int | None,
    kvalitet: str | None,
    note: str | None,
    bruger_id: int | None,
) -> Salgspris:
    if db.get(Afgroede, kode) is None:
        raise PriceError("Vælg en afgrøde.")
    if form not in PRICE_FORMS:
        raise PriceError("Vælg frit salg, kontrakt eller tilbud.")
    if kr_pr_t <= 0 or kr_pr_t > 100000:
        raise PriceError("Prisen skal være kr. pr. ton (større end 0).")
    if aftager_id is not None and db.get(Aftager, aftager_id) is None:
        raise PriceError("Vælg en aftager fra listen.")
    price = Salgspris(
        afgroede_kode=kode,
        dato=dato,
        kr_pr_t=kr_pr_t.quantize(Decimal("0.01")),
        form=form,
        aftager_id=aftager_id,
        kvalitet=kvalitet,
        note=note,
        registreret_af=bruger_id,
    )
    db.add(price)
    db.flush()
    return price


def delete_price(db: Session, price_id: int) -> None:
    price = db.get(Salgspris, price_id)
    if price is None:
        raise PriceError("Prisen findes ikke.")
    db.delete(price)
    db.flush()


def history(db: Session, limit: int = 100) -> list[tuple]:
    """(price, crop name, buyer name or None), newest first."""
    return list(
        db.execute(
            select(Salgspris, Afgroede.navn, Aftager.navn)
            .join(Afgroede, Afgroede.kode == Salgspris.afgroede_kode)
            .outerjoin(Aftager, Aftager.id == Salgspris.aftager_id)
            .order_by(Salgspris.dato.desc(), Salgspris.id.desc())
            .limit(limit)
        ).tuples()
    )


@dataclass
class PlanPrice:
    afgroede_kode: int
    afgroede: str
    kr_pr_t: Decimal
    grundlag: str  # how it was found
    antal: int
    offentlig: bool = False  # a public average, not the farm's own price
    antaget: bool = False  # P10: an assumed price (afgroedeprofiler), no price known


# Danmarks Statistik's products -> our crop codes (SGAV)
PUBLIC_PRODUCTS = {
    "Hvede": (2, 6, 11, 13),
    "Rug": (14, 15, 55),
    "Byg": (1, 10, 70),
    "Havre": (3, 57, 72),
    "Triticale": (16, 56),
    "Majs til modenhed": (5,),
    "Raps": (21, 22),
    "Foderærter": (30,),
    "Hestebønner": (31,),
}
PRODUCT_OF_CODE = {k: p for p, codes in PUBLIC_PRODUCTS.items() for k in codes}
FORM_NAMES = {"konv": "konventionel", "oeko": "økologisk"}


def fetch_public(db: Session, http=None) -> int:
    """Fetch Danmarks Statistik's monthly crop prices. Returns the rows stored."""
    try:
        data = dst.crop_prices(http)
    except dst.DstError as e:
        raise PriceError(str(e)) from e
    rows = [
        {
            "kilde": dst.PRICE_TABLE,
            "produkt": p,
            "dyrkningsform": form,
            "maaned": date(int(m[:4]), int(m[5:7]), 1),
            "kr_pr_t": Decimal(str(v)) * 10,  # kr per 100 kg -> per t
        }
        for p, form, m, v in data
    ]
    if rows:
        stmt = insert(StatistikPris).values(rows)
        db.execute(
            stmt.on_conflict_do_update(
                index_elements=["kilde", "produkt", "dyrkningsform", "maaned"],
                set_={"kr_pr_t": stmt.excluded.kr_pr_t, "hentet": func.now()},
            )
        )
    db.flush()
    return len(rows)


def public_prices(db: Session, form: str = "konv") -> dict[str, tuple[Decimal, date, date]]:
    """product -> (mean kr/t of its newest 12 months, first month, last month)."""
    rows = db.execute(
        select(StatistikPris.produkt, StatistikPris.maaned, StatistikPris.kr_pr_t)
        .where(StatistikPris.dyrkningsform == form)
        .order_by(StatistikPris.maaned.desc())
    ).all()
    per: dict[str, list] = {}
    for p, m, kr in rows:
        if len(per.setdefault(p, [])) < 12:
            per[p].append((m, Decimal(str(kr))))
    return {
        p: (statistics.mean(kr for _, kr in xs).quantize(Decimal("1")), xs[-1][0], xs[0][0])
        for p, xs in per.items()
    }


def price_for(
    db: Session, kode: int, own: dict[int, PlanPrice], form: str = "konv", public=None
) -> PlanPrice | None:
    """The farm's own price to plan with, else the public average, else the assumed price
    (P10, afgroedeprofiler); the last two are marked."""
    if kode in own:
        return own[kode]
    product = PRODUCT_OF_CODE.get(kode)
    public = public if public is not None else public_prices(db, form)
    if product is None or product not in public:
        assumed = afgroedeprofiler.assumed_price(kode, form)
        if assumed is None:
            return None
        name = db.scalar(select(Afgroede.navn).where(Afgroede.kode == kode)) or str(kode)
        return PlanPrice(
            kode, name, assumed, f"antaget pris, {FORM_NAMES[form]} (kan rettes med en egen pris)",
            0, True, True,
        )  # fmt: skip
    kr, first, last = public[product]
    name = db.scalar(select(Afgroede.navn).where(Afgroede.kode == kode)) or str(kode)
    span = f"{first.strftime('%m.%Y')}–{last.strftime('%m.%Y')}"
    return PlanPrice(
        kode, name, kr,
        f"Danmarks Statistik {dst.PRICE_TABLE}, {product.lower()} {FORM_NAMES[form]}, snit {span}",
        0, True,
    )  # fmt: skip


def farm_form(db: Session) -> str:
    """'oeko' when the farm grows organically (P10), else 'konv': the prices it plans with."""
    forms = db.scalar(select(Bedrift.dyrkningsformer).order_by(Bedrift.id).limit(1)) or []
    return "oeko" if "oekologisk" in forms else "konv"


def plan_prices(db: Session, today: date | None = None) -> dict[int, PlanPrice]:
    """The price to plan with per crop: the newest contract, else the mean of the year's free
    prices and offers."""
    today = today or date.today()
    out: dict[int, PlanPrice] = {}
    rows = db.execute(
        select(Salgspris, Afgroede.navn)
        .join(Afgroede, Afgroede.kode == Salgspris.afgroede_kode)
        .order_by(Salgspris.dato.desc(), Salgspris.id.desc())
    ).all()
    by_crop: dict[int, list] = {}
    for p, name in rows:
        by_crop.setdefault(p.afgroede_kode, []).append((p, name))
    for kode, items in by_crop.items():
        name = items[0][1]
        contract = next((p for p, _ in items if p.form == "kontrakt"), None)
        if contract:
            out[kode] = PlanPrice(
                kode, name, Decimal(str(contract.kr_pr_t)),
                f"kontrakt {contract.dato.strftime('%d.%m.%Y')}", 1,
            )  # fmt: skip
            continue
        recent = [p for p, _ in items if p.dato >= today - timedelta(days=365)]
        if recent:
            mean = statistics.mean(Decimal(str(p.kr_pr_t)) for p in recent)
            out[kode] = PlanPrice(
                kode, name, mean.quantize(Decimal("1")),
                f"gennemsnit af {len(recent)} pris(er) det seneste år", len(recent),
            )  # fmt: skip
    return out


def buyers(db: Session) -> list[Aftager]:
    return list(db.scalars(select(Aftager).order_by(Aftager.navn)))
