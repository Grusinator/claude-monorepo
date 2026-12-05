"""Sales and prices (V17): buyers, prices per crop over time, the price to plan with.

A price is kr per tonne for a crop on a day: free sale (a quote or what was paid), a contract or an
offer, from a buyer or not. The price to plan with for a crop is the newest contract price, else the
mean of the free prices of the last 12 months; V18 uses it for the gross margin.
"""

import statistics
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister.models import PRICE_FORMS, Afgroede, Aftager, Salgspris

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
