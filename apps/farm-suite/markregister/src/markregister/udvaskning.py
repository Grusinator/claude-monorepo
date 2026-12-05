"""Nitrogen leaching and emission per field (V14): a simple, open factor model.

    leaching (root zone, kg N/ha) = base(soil) x crop x catch crop x (winter rain / normal)^e
                                    + share x (N applied - N norm)
    emission (to the coast, kg N/ha) = leaching x (1 - retention)

The base, factors and shares are assumptions (antagelser.py); the retention is SGAV's map for the
2027 emission-based regulation (UMR) when the field has it. The emission is what the regulation
counts against the field's limit (Markdata, udledningsgrænse x ha). It is an estimate to plan with,
not SGAV's own calculation; compare with SGAV's planning tool when it matters.
"""

from dataclasses import dataclass, field

from markregister import antagelser as A


@dataclass
class Leaching:
    rodzone_kg_ha: float
    udledning_kg_ha: float
    retention_pct: float
    retention_kilde: str
    forklaring: list = field(default_factory=list)


def leaching(
    column: str | None,
    crop_name: str,
    group: str | None,
    catch_crop: bool,
    n_applied: float | None,
    n_norm: float | None,
    winter_rain: float | None = None,
    winter_normal: float | None = None,
    retention_pct: float | None = None,
    code: int | None = None,
    a: A.Values | None = None,
) -> Leaching:
    a = a or A.DEFAULT  # the farm's assumptions when the caller has them (V25)
    base = a.LEACH_BASE.get(column, a.LEACH_BASE_UNKNOWN) if column else a.LEACH_BASE_UNKNOWN
    why = [
        f"Grundudvaskning {base} kg N/ha ({column.replace('_', ' ') if column else 'jord ukendt'})."
    ]
    crop = a.LEACH_CROP.get(group or "andet", 1.0)
    if group == "korn" and crop_name.lower().startswith("vinter"):
        crop = a.LEACH_WINTER_CEREAL
    if code in (5, 216):  # maize
        crop = a.LEACH_MAIZE
    why.append(f"{crop_name}: × {crop}.")
    value = base * crop
    if catch_crop and group in a.CATCH_CROP_GROUPS:
        value *= a.CATCH_CROP_FACTOR
        why.append(f"Efterafgrøde: × {a.CATCH_CROP_FACTOR}.")
    if winter_rain and winter_normal:
        rain = (winter_rain / winter_normal) ** a.RAIN_EXPONENT
        value *= rain
        why.append(
            f"Vinternedbør {winter_rain:.0f} mm mod normalt {winter_normal:.0f}: × {rain:.2f}."
        )
    if n_applied is not None and n_norm is not None:
        diff = n_applied - n_norm
        extra = diff * (a.N_SURPLUS_SHARE if diff > 0 else a.N_DEFICIT_SHARE)
        if round(extra):
            value += extra
            why.append(f"N {n_applied:.0f} mod normen {n_norm:.0f}: {extra:+.0f} kg.")
    value = max(0.0, value)
    if retention_pct is None:
        ret, source = a.RETENTION_PCT, "antaget"
    else:
        ret, source = float(retention_pct), "SGAV, kvælstofretention UMR 2027"
    emission = value * (1 - ret / 100)
    why.append(f"Retention {ret:.0f} % ({source}): {emission:.1f} kg N/ha når kysten.")
    return Leaching(round(value, 1), round(emission, 1), ret, source, why)
