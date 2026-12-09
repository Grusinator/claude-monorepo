"""U9a: colour the overview map's fields by a chosen field (PO 2026-12-09).

Numbers on a fixed scale from white to blue, so the same blue means the same everywhere and every
year; categories with fixed colours. A field without a value gets no colour and "ingen data".
The figures come from the pages that own them (Kvælstof, Vanding, Markdata, the passes)."""

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister import display, kvaelstof, markfakta, vanding
from markregister.models import Afgroede, Aktivitet, MarkVersion

CHOICES = {  # the map's "Farv efter"; afgrøde is drawn by the map itself, as before
    "afgroede": "Afgrøde",
    "forfrugt": "Forfrugt",
    "status": "Status i sæsonen",
    "kvaelstof": "Kvælstof",
    "vanding": "Vandingsbehov",
    "retention": "Kvælstofretention",
    "jb": "Jordtype (JB)",
}
WHITE, BLUE = (255, 255, 255), (8, 69, 148)
NO_DATA = {"farve": None, "tekst": "ingen data"}
STATUS = {  # in order of precedence: what the map shows when a field has several
    "forsinket": "#c0392b",
    "høstet": "#d4a017",
    "gødet": "#2e7d32",
    "sået": "#9ccc65",
    "planlagt": "#90a4ae",
}
DONE_AS = {"hoest": "høstet", "slaet": "høstet", "goedskning": "gødet", "saaning": "sået"}


class ColourError(ValueError):
    pass


def blue(t: float) -> str:
    """White (0) to blue (1); outside the scale is clipped."""
    t = min(max(float(t), 0.0), 1.0)
    return "#" + "".join(f"{round(w + t * (b - w)):02x}" for w, b in zip(WHITE, BLUE, strict=True))


def _numbers(values: dict[int, float | None], lo, hi, unit, fmt) -> dict:
    marks = {
        str(m): NO_DATA if v is None else {"farve": blue((v - lo) / (hi - lo)), "tekst": fmt(v)}
        for m, v in values.items()
    }
    steps = [lo + (hi - lo) * i / 4 for i in range(5)]
    scale = [
        {"farve": blue(i / 4), "tekst": f"{s:g}".replace(".", ",")} for i, s in enumerate(steps)
    ]
    return {"type": "tal", "enhed": unit, "lo": lo, "hi": hi, "skala": scale, "marker": marks}


def _categories(values: dict[int, tuple[str, str, str] | None]) -> dict:
    """values: mark -> (text, colour, legend text)."""
    marks, legend = {}, {}
    for m, v in values.items():
        if v is None:
            marks[str(m)] = NO_DATA
            continue
        text, colour, label = v
        marks[str(m)] = {"farve": colour, "tekst": text}
        legend[label] = colour
    scale = [{"farve": c, "tekst": t} for t, c in legend.items()]
    return {"type": "kategori", "enhed": None, "skala": scale, "marker": marks}


def _marks(db: Session, saeson: int) -> dict[int, int]:
    """version id -> mark id for the season."""
    rows = db.execute(
        select(MarkVersion.id, MarkVersion.mark_id).where(MarkVersion.saeson == saeson)
    )
    return dict(rows.all())


def _status(db: Session, saeson: int, marks, today: date) -> dict:
    rank = list(STATUS)
    best: dict[int, str] = {}
    passes = db.scalars(
        select(Aktivitet).where(
            Aktivitet.saeson == saeson,
            Aktivitet.annulleret.is_(None),
            Aktivitet.erstattet.is_(None),
        )
    )
    for a in passes:
        if a.status == "planlagt":
            s = "forsinket" if (a.dato_til or a.dato) < today else "planlagt"
        else:
            s = DONE_AS.get(a.type)
        if s and (a.mark_id not in best or rank.index(s) < rank.index(best[a.mark_id])):
            best[a.mark_id] = s
    out = {m: (best[m], STATUS[best[m]], best[m]) if m in best else None for m in marks}
    result = _categories(out)
    result["skala"] = [{"farve": c, "tekst": t} for t, c in reversed(STATUS.items())]
    return result


def colour_by(db: Session, saeson: int, efter: str, today: date | None = None) -> dict:
    if efter not in CHOICES or efter == "afgroede":
        raise ColourError(f"Kan ikke farve efter '{efter}'.")
    today = today or date.today()
    marks = _marks(db, saeson)
    all_marks = sorted(set(marks.values()))
    if efter == "status":
        out = _status(db, saeson, all_marks, today)
    elif efter == "kvaelstof":
        n = {marks[f.version_id]: float(f.tilfoert_kg_ha) for f in kvaelstof.per_field(db, saeson)}
        out = _numbers(n, 0, 250, "kg N/ha", lambda v: f"{v:.0f} kg N/ha")
    elif efter == "vanding":
        w = {f.mark_id: f.underskud_mm for f in vanding.balance(db, saeson, today=today).marker}
        out = _numbers(w, 0, 100, "mm", lambda v: f"{v:.0f} mm underskud")
    else:
        facts = markfakta.per_field(db, saeson)
        if efter == "retention":
            vals = {
                f.mark_id: float(f.f.retention_pct)
                if f.f and f.f.retention_pct is not None
                else None
                for f in facts
            }
            out = _numbers(vals, 0, 100, "%", lambda v: f"{v:.0f} %")
        elif efter == "jb":
            vals = {f.mark_id: f.f.dominerende_jb if f.f else None for f in facts}
            out = _numbers(vals, 1, 12, "JB", lambda v: f"JB {v:.0f}")
        else:  # forfrugt
            groups = dict(db.execute(select(Afgroede.kode, Afgroede.gruppe)).all())
            vals = {}
            for f in facts:
                p = f.forfrugt
                if not p:
                    vals[f.mark_id] = None
                    continue
                g = groups.get(p.get("kode"))
                colour = display.group_colour(g) or "#cccccc"
                vals[f.mark_id] = (
                    p.get("afgroede") or str(p.get("kode")),
                    colour,
                    display.group_label(g),
                )
            out = _categories(vals)
    for m in all_marks:  # every field of the season is on the map
        out["marker"].setdefault(str(m), NO_DATA)
    return {"efter": efter, "navn": CHOICES[efter], **out}
