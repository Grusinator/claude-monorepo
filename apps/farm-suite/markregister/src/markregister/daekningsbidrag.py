"""Gross margin per field (V18): expected yield x price - seed, fertiliser, lime and products.

    DB = yield (V12) x the price to plan with (V17) - the season's passes' inputs x their unit price
         - the passes' machine hours x the implement's price per hour (V17, maskiner.pass_costs)

The inputs are the passes on the field, planned and done (dose per ha x the area worked), each at
the weighted price of its purchases on stock. What is missing (no yield estimate, no price, an
input bought without a price, an implement without a price per hour) is listed, so a figure is
never better than its parts. Passes without an implement cost nothing here. Subsidies (V8) are
added for the farm as a whole on the page, not per field. The range comes from the yield's range.
"""

from dataclasses import dataclass, field
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from markregister import antagelser, goedning, kvaelstof, marker, maskiner, priser, udbyttemodel
from markregister.models import (
    Aktivitet,
    AktivitetInput,
    AktivitetOmraade,
    Input,
    Mark,
    MarkVersion,
)


@dataclass
class Cost:
    navn: str
    maengde: Decimal  # in the input's unit, on the field
    enhed: str
    kr: Decimal | None  # None: no price on stock


@dataclass
class FieldMargin:
    marknr: str
    navn: str | None
    areal_ha: Decimal
    afgroede: str | None
    udbytte_t_ha: float | None
    pris_kr_t: Decimal | None
    pris_grundlag: str | None
    indtaegt_kr: Decimal | None
    omkostninger: list = field(default_factory=list)
    omkostning_kr: Decimal = Decimal(0)
    db_kr: Decimal | None = None
    db_lav_kr: Decimal | None = None
    db_hoej_kr: Decimal | None = None
    mangler: list = field(default_factory=list)
    pris_offentlig: bool = False

    @property
    def db_kr_ha(self) -> Decimal | None:
        if self.db_kr is None or not self.areal_ha:
            return None
        return (self.db_kr / self.areal_ha).quantize(Decimal("1"))


def _inputs(db: Session, mark_id: int, saeson: int) -> list[tuple[Input, Decimal]]:
    """(input, amount on the field) for the season's passes, planned and done."""
    rows = db.execute(
        select(
            AktivitetInput.input_id, AktivitetInput.dosis_pr_ha, func.sum(AktivitetOmraade.areal_ha)
        )
        .join(Aktivitet, Aktivitet.id == AktivitetInput.aktivitet_id)
        .join(AktivitetOmraade, AktivitetOmraade.aktivitet_id == Aktivitet.id)
        .where(
            Aktivitet.mark_id == mark_id,
            Aktivitet.saeson == saeson,
            Aktivitet.slettet.is_(None),
            Aktivitet.erstattet.is_(None),
            Aktivitet.annulleret.is_(None),
            AktivitetInput.dosis_pr_ha.is_not(None),
        )
        .group_by(AktivitetInput.id, AktivitetInput.input_id, AktivitetInput.dosis_pr_ha)
    ).all()
    total: dict[int, Decimal] = {}
    for input_id, dose, ha in rows:
        total[input_id] = total.get(input_id, Decimal(0)) + Decimal(str(dose)) * Decimal(str(ha))
    return [(db.get(Input, i), amount) for i, amount in total.items()]


def _kr(x: Decimal) -> Decimal:
    return x.quantize(Decimal("1"))


def per_field(db: Session, saeson: int) -> list[FieldMargin]:
    farm = marker.default_farm(db)
    prices = priser.plan_prices(db)
    form = priser.farm_form(db)
    public = priser.public_prices(db, form)
    unit_prices: dict[int, Decimal | None] = {}
    efficiency = antagelser.of(db).FIELD_EFFICIENCY
    out = []
    for v, nr, navn in db.execute(
        select(MarkVersion, Mark.marknr, Mark.navn)
        .join(Mark, Mark.id == MarkVersion.mark_id)
        .where(MarkVersion.saeson == saeson)
        .order_by(Mark.marknr)
    ).all():
        ha = Decimal(str(v.areal_ha or 0))
        crop = kvaelstof._main_crop(db, v.id)
        fm = FieldMargin(nr, navn, ha, kvaelstof.crop_name(db, crop), None, None, None, None)
        if crop is None:
            fm.mangler.append("ingen afgrøde planlagt")
            out.append(fm)
            continue
        est = udbyttemodel.estimate(db, farm, v, saeson, crop)
        price = priser.price_for(db, crop, prices, form, public=public)
        if est.forventet_t_ha is None:
            fm.mangler.append(f"udbytte ({est.note})")
        else:
            fm.udbytte_t_ha = est.forventet_t_ha
        if price is None:
            fm.mangler.append("pris for afgrøden (Salg og priser)")
        else:
            fm.pris_kr_t, fm.pris_grundlag = price.kr_pr_t, price.grundlag
            fm.pris_offentlig = price.offentlig
        for item, amount in _inputs(db, v.mark_id, saeson):
            if item.id not in unit_prices:
                unit_prices[item.id] = goedning.unit_price(db, item.id)
            unit = unit_prices[item.id]
            kr = _kr(amount * unit) if unit is not None else None
            fm.omkostninger.append(Cost(item.navn, amount.quantize(Decimal("0.1")), item.enhed, kr))
            if kr is None:
                fm.mangler.append(f"købspris for {item.navn} (Lager)")
            else:
                fm.omkostning_kr += kr
        for pc in maskiner.pass_costs(db, v.mark_id, saeson, efficiency):
            hours = pc.timer if pc.timer is not None else Decimal(0)
            source = "spor" if pc.fra_spor else f"{pc.areal_ha.quantize(Decimal('0.01'))} ha"
            fm.omkostninger.append(Cost(f"{pc.maskine} ({source})", hours, "timer", pc.kr))
            if pc.mangler:
                fm.mangler.append(f"{pc.mangler} (Maskiner)")
            else:
                fm.omkostning_kr += pc.kr
        if fm.udbytte_t_ha is not None and fm.pris_kr_t is not None:

            def margin(t_ha, fm=fm, ha=ha):
                return _kr(Decimal(str(t_ha)) * fm.pris_kr_t * ha) - fm.omkostning_kr

            fm.indtaegt_kr = _kr(Decimal(str(est.forventet_t_ha)) * fm.pris_kr_t * ha)
            fm.db_kr = fm.indtaegt_kr - fm.omkostning_kr
            fm.db_lav_kr, fm.db_hoej_kr = margin(est.lav_t_ha), margin(est.hoej_t_ha)
        out.append(fm)
    return out
