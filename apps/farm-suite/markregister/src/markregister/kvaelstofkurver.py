"""Nitrogen response curves (P10 part 2): fit a curve to measured points and keep it for a crop.

The points are (kg N/ha, t/ha) from field trials (Landsforsøgene, SEGES) or the farm's own strips.
Three models can be fitted, all by least squares with numpy:

- quadratic with a plateau (the standard): a parabola up to its top, flat after it;
- Mitscherlich: ymax - (ymax - y0) x e^(-N/k), rising quickly and levelling off;
- a plain parabola, which falls again after its top (known to put the optimum too high).

Each model is linear in its two yield parameters once the third (the top or k) is fixed, so the
fit tries that third parameter on a fine grid and solves the rest exactly. A saved curve replaces
the assumed one (afgroedeprofiler) for that crop and farming form until it is reset.
"""

from dataclasses import dataclass

import numpy as np
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from markregister import afgroedeprofiler as P
from markregister.models import Kvaelstofkurve

MIN_POINTS = 3


class KurveError(ValueError):
    pass


@dataclass
class Fit:
    kurve: P.Kurve
    r2: float


def parse_points(text: str) -> list[tuple[float, float]]:
    """One point a line, "kg N; t/ha" (separated by ; tab or space, decimal comma allowed)."""
    out = []
    for i, line in enumerate((text or "").splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        parts = line.replace(";", " ").replace("\t", " ").split()
        try:
            n, y = (float(p.replace(",", ".")) for p in parts)
        except ValueError as e:
            raise KurveError(f"Kan ikke læse linje {i}: skriv kg N og t/ha, fx 120; 5,4.") from e
        if not (0 <= n <= 600 and 0 <= y <= 100):
            raise KurveError(f"Linje {i}: kg N skal være 0-600 og udbyttet 0-100 t/ha.")
        out.append((n, y))
    return out


def _shape(model: str, n: np.ndarray, third: float) -> np.ndarray:
    """The yield's share of the gain at each n, for a fixed top or k."""
    if model == "mitscherlich":
        return 1 - np.exp(-n / third)
    x = n / third
    if model == "kvadratisk_plateau":
        x = np.minimum(x, 1.0)
    return 2 * x - x * x


def fit(points: list[tuple[float, float]], model: str) -> Fit:
    if model not in P.MODELS:
        raise KurveError("Ukendt model.")
    if len(points) < MIN_POINTS:
        raise KurveError(f"Der skal mindst {MIN_POINTS} punkter til.")
    n = np.array([p[0] for p in points], dtype=float)
    y = np.array([p[1] for p in points], dtype=float)
    if len(set(n)) < MIN_POINTS:
        raise KurveError(f"Der skal mindst {MIN_POINTS} forskellige kvælstofmængder til.")
    top = float(n.max())
    grid = np.linspace(max(top * 0.05, 5), top * 3 if model == "mitscherlich" else top * 1.6, 600)
    best = None
    for third in grid:
        a = np.column_stack([np.ones_like(n), _shape(model, n, third)])
        (y0, gain), *_ = np.linalg.lstsq(a, y, rcond=None)
        sse = float(np.sum((a @ np.array([y0, gain]) - y) ** 2))
        if best is None or sse < best[0]:
            best = (sse, float(y0), float(gain), float(third))
    sse, y0, gain, third = best
    sst = float(np.sum((y - y.mean()) ** 2))
    r2 = 1 - sse / sst if sst > 0 else 1.0
    if gain <= 0:  # no response: a flat line at the mean
        return Fit(P.Kurve(round(float(y.mean()), 3), round(float(y.mean()), 3), 0, model), r2)
    return Fit(P.Kurve(round(y0, 3), round(y0 + gain, 3), round(third, 1), model), r2)


def saved(db: Session, key: str, form: str) -> Kvaelstofkurve | None:
    return db.scalar(
        select(Kvaelstofkurve).where(Kvaelstofkurve.profil == key, Kvaelstofkurve.form == form)
    )


def curve_for(db: Session, kode: int | None, form: str) -> P.Kurve | None:
    """The farm's own curve for the crop, else the assumed one; None for a crop without profile."""
    profile = P.for_code(kode)
    if profile is None:
        return None
    own = saved(db, profile.key, form)
    if own is None:
        return profile.kurve(form)
    return P.Kurve(float(own.y0), float(own.ymax), float(own.n_param), own.model)


def save(db: Session, key: str, form: str, f: Fit, points, note: str | None) -> Kvaelstofkurve:
    if key not in P.PROFILES or form not in ("oeko", "konv"):
        raise KurveError("Ukendt afgrøde eller dyrkningsform.")
    row = saved(db, key, form) or Kvaelstofkurve(profil=key, form=form)
    row.model, row.y0, row.ymax, row.n_param = (
        f.kurve.model,
        f.kurve.y0,
        f.kurve.ymax,
        f.kurve.n_plateau,
    )
    row.r2, row.punkter, row.note = round(f.r2, 4), [list(p) for p in points], (note or None)
    db.add(row)
    db.flush()
    return row


def reset(db: Session, key: str, form: str) -> None:
    db.execute(
        delete(Kvaelstofkurve).where(Kvaelstofkurve.profil == key, Kvaelstofkurve.form == form)
    )


def svg(kurve: P.Kurve, points=(), marks=(), width=560, height=300) -> str:
    """The curve (and points, and marked N amounts as (label, kg N)) as an SVG for a page."""
    nmax = max([250.0, *(p[0] for p in points), *(m[1] for m in marks)]) * 1.1
    ns = np.linspace(0, nmax, 120)
    ys = [kurve.udbytte(float(v)) for v in ns]
    ymax = max([*ys, *(p[1] for p in points), 0.1]) * 1.15
    left, bottom, top, right = 44, 30, 12, 12

    def px(n, y):
        return (left + n / nmax * (width - left - right),
                height - bottom - y / ymax * (height - bottom - top))  # fmt: skip

    path = " ".join(f"{'M' if i == 0 else 'L'}{x:.1f},{y:.1f}" for i, (x, y) in
                    enumerate(px(float(n), v) for n, v in zip(ns, ys, strict=True)))  # fmt: skip
    out = [f'<svg viewBox="0 0 {width} {height}" class="nkurve" role="img" '
           f'aria-label="Kvælstofkurve: udbytte mod kg N/ha">']  # fmt: skip
    x0, y0 = px(0, 0)
    out.append(f'<line x1="{x0}" y1="{y0}" x2="{width - right}" y2="{y0}" class="akse"/>')
    out.append(f'<line x1="{x0}" y1="{y0}" x2="{x0}" y2="{top}" class="akse"/>')
    for t in range(0, int(nmax) + 1, 50):
        x, _ = px(t, 0)
        out.append(f'<text x="{x:.0f}" y="{height - 10}" class="aksetal">{t}</text>')
    step = max(1, round(ymax / 5))
    for t in range(0, int(ymax) + 1, step):
        _, y = px(0, t)
        out.append(
            f'<text x="{left - 6}" y="{y + 4:.0f}" class="aksetal" text-anchor="end">{t}</text>'
        )
    out.append(f'<path d="{path}" class="kurve"/>')
    for n, y in points:
        cx, cy = px(n, y)
        out.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="4" class="punkt"><title>{n:g} kg N: '
                   f'{y:g} t/ha</title></circle>')  # fmt: skip
    for i, (label, n) in enumerate(marks):
        x, y = px(n, kurve.udbytte(n))
        y -= 14 * i  # marks at the same N keep their labels apart
        out.append(f'<line x1="{x:.1f}" y1="{y0}" x2="{x:.1f}" y2="{y:.1f}" class="maerke"/>')
        out.append(f'<text x="{x + 3:.1f}" y="{y - 6:.1f}" class="maerketekst">{label}</text>')
    end = 'class="aksetal" text-anchor="end"'
    out.append(f'<text x="{width - right}" y="{height - bottom - 6}" {end}>kg N/ha</text>')
    out.append("</svg>")
    return "".join(out)
