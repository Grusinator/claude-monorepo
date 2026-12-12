"""The economically optimal N amount per field (V13, first part).

Since the 2016 agricultural package the norms are the economically optimal amount at the norm
committee's prices (DCA, Normudvalget). So the norm is the anchor: the optimum moves away from it
when the farm's own price ratio (kr per kg N / kr per kg grain) differs from the one behind the
norm. SEGES' 58 spring barley trials (2012-2021, cereal preceding crop) put the shift at about
5 kg N/ha per unit of price ratio; a quadratic response curve with that slope gives the yield lost
by giving the norm instead of the optimum: c × Δ², c = 1 / (2 × shift).

Only cereals have a curve; the other crops keep the norm. Both numbers are assumptions the farm
can change (/viden/antagelser). From 2027 the emission quota may bind below the optimum.
"""

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

CURVE_GROUPS = {"korn"}  # crop groups with a fitted response


@dataclass
class Optimum:
    kg_ha: Decimal  # the economic optimum
    prisforhold: Decimal  # kr per kg N / kr per kg crop
    afvigelse_kg_ha: Decimal  # optimum - norm
    tab_kr_ha: Decimal  # lost by giving the norm instead of the optimum
    forklaring: list[str]


def _d(x) -> Decimal:
    return x if isinstance(x, Decimal) else Decimal(str(x))


def optimum(
    norm_kg_ha, gruppe: str | None, crop_kr_t, n_kr_kg, norm_ratio, shift
) -> Optimum | None:
    """None when the crop has no curve, or a price or norm is missing."""
    if norm_kg_ha is None or gruppe not in CURVE_GROUPS or not crop_kr_t or not n_kr_kg:
        return None
    norm, shift, ref = _d(norm_kg_ha), _d(shift), _d(norm_ratio)
    if shift <= 0 or norm <= 0:
        return None
    kr_kg = _d(crop_kr_t) / 1000
    ratio = (_d(n_kr_kg) / kr_kg).quantize(Decimal("0.1"), ROUND_HALF_UP)
    best = norm + shift * (ref - ratio)
    best = min(max(best, Decimal(0)), norm * Decimal("1.5"))  # outside the trials' range
    best = best.quantize(Decimal(1), ROUND_HALF_UP)
    delta = best - norm
    c = 1 / (2 * shift)  # kg crop per (kg N)^2
    # profit difference of the quadratic between the optimum and the norm
    loss = (c * delta * delta * kr_kg).quantize(Decimal(1), ROUND_HALF_UP)
    why = [
        f"Prisforhold {ratio} = {_d(n_kr_kg)} kr/kg N ÷ {kr_kg.quantize(Decimal('0.01'))} kr/kg "
        f"afgrøde (normen svarer til ca. {ref}).",
        f"Optimum = norm {norm.quantize(Decimal(1))} + {shift} × ({ref} − {ratio}) "
        f"= {best} kg N/ha.",
    ]
    if best in (Decimal(0), (norm * Decimal("1.5")).quantize(Decimal(1), ROUND_HALF_UP)):
        why.append("Begrænset til 0–150 % af normen: uden for forsøgenes område.")
    return Optimum(best, ratio, delta, loss, why)
