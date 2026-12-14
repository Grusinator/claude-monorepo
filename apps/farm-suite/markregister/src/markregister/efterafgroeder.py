"""Catch crops after the harvest (P13): can one be sown in time
and stand until it may be destroyed?

The dates are the 2026/27 rules for catch crops (Landbrugsstyrelsen, "Vejledning om regler for
pligtige efterafgrøder og husdyrefterafgrøder og dyrkningsrelaterede tiltag", August 2026, and its
page on catch crops): crucifers, honeywort, phacelia's kin (klinte, hjulkrone, morgenfrue), rye,
spring barley and oats sown by 20 August; other cereals, chicory and grass by 1 August; undersown
crops grow in the main crop; destroyed at the earliest on 20 October (undersown in maize 1 March).
From 2027 catch crops are a means against the emission quota (UMR), not a requirement, and the
2027 rules for them are not final: so the plan only warns (PO 2026-12-13). The harvest is the crop
template's harvest window; next year's sowing is its template's first sowing day.
"""

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister import skabeloner
from markregister.models import Afgroede, BlandingDel, Input

UNDERSOWN = "udlaeg"
DESTROY = date(2000, 10, 20)  # day and month only (the year is ignored)
SOURCE = (
    "Regler for efterafgrøder 2026/27 (Landbrugsstyrelsen); "
    "reglerne for 2027 under UMR er ikke endelige."
)
# Words in a catch crop's name, and its last sowing day (2026/27). Checked in this order.
KINDS: tuple[tuple[tuple[str, ...], date | str], ...] = (
    (("udlæg",), UNDERSOWN),
    (("sennep", "ræddike", "raps", "rybs", "kål", "korsblomst", "honningurt", "klinte",
      "hjulkrone", "morgenfrue", "rug", "vårbyg", "havre"), date(2000, 8, 20)),
    (("byg", "hvede", "triticale", "korn", "cikorie", "græs", "rajgræs"), date(2000, 8, 1)),
)  # fmt: skip


def _kind(name: str) -> date | str | None:
    low = name.lower()
    for words, last in KINDS:
        if any(w in low for w in words):
            return last
    return None


def deadline(name: str, db: Session | None = None) -> date | str | None:
    """The last sowing day of a catch crop by its name, UNDERSOWN, or None when unknown. A mixture
    of the farm's own takes the earliest last day of its parts."""
    name = (name or "").strip()
    if not name:
        return None
    if db is not None:
        mix = db.scalar(select(Input).where(Input.type == "froe", Input.navn == name,
                                            Input.arkiveret.is_(False)))  # fmt: skip
        if mix is not None:
            parts = db.scalars(select(Input).join(BlandingDel, BlandingDel.del_id == Input.id)
                               .where(BlandingDel.blanding_id == mix.id)).all()  # fmt: skip
            if parts:
                days = [d for d in (_part_kind(db, p) for p in parts) if isinstance(d, date)]
                return min(days) if days else None
    return _kind(name)


def _part_kind(db: Session, item: Input) -> date | str | None:
    crop = db.get(Afgroede, item.afgroede_kode) if item.afgroede_kode else None
    return _kind(item.navn) or (_kind(crop.navn) if crop else None)


def _dm(d: tuple[int, int] | date) -> str:
    return f"{d.day}/{d.month}" if isinstance(d, date) else f"{d[0]}/{d[1]}"


def _cached(cache: dict | None, key, make):
    if cache is None:
        return make()
    if key not in cache:
        cache[key] = make()
    return cache[key]


def _template(db: Session, kode: int, cache: dict | None = None):
    def make():
        found = skabeloner.for_crop(db, kode)
        return found[0] if found else None

    return _cached(cache, ("skabelon", kode), make)


def _crop_name(db: Session, kode: int) -> str:
    crop = db.get(Afgroede, kode)
    return crop.navn if crop else str(kode)


def _findings(db, kode, navn, naeste, cache) -> list[tuple[str, str]]:
    """(kind, message): kind "umulig" (cannot be sown in time), "sen" (only after an early
    harvest) or "mellem" (next year's winter crop comes first)."""
    navn = (navn or "").strip()
    if not navn or kode is None:
        return []
    out = []
    last = _cached(cache, ("frist", navn), lambda: deadline(navn, db))
    t = _template(db, kode, cache)
    harvest = next((s for s in t.trin if s.type == "hoest"), None) if t else None
    if isinstance(last, date) and harvest is not None:
        start = date(2000, harvest.fra[1], harvest.fra[0])
        end = date(2000, harvest.til[1], harvest.til[0])
        window = f"{_crop_name(db, kode)} høstes {_dm(harvest.fra)}–{_dm(harvest.til)}"
        if start > last:
            out.append(("umulig", f"Kan ikke nås: {window}, og {navn} skal være sået senest "
                                  f"{_dm(last)}."))  # fmt: skip
        elif end > last:
            out.append(("sen", f"Kun ved tidlig høst: {window}, og {navn} skal være sået senest "
                               f"{_dm(last)}."))  # fmt: skip
    for nxt in dict.fromkeys(naeste):
        tn = _template(db, nxt, cache)
        sow = next((s for s in tn.trin if s.type == "saaning" and s.aar_foer), None) if tn else None
        if sow is not None and date(2000, sow.fra[1], sow.fra[0]) < DESTROY:
            text = (f"Næste års {_crop_name(db, nxt)} sås fra {_dm(sow.fra)}, men efterafgrøden "
                    f"må tidligst destrueres {_dm(DESTROY)}.")  # fmt: skip
            out.append(("mellem", text))
    return out


def check(
    db: Session, kode: int | None, navn: str, naeste: list[int] | tuple = (),
    cache: dict | None = None,
) -> list[str]:  # fmt: skip
    """What stands in the way of the catch crop `navn` after the main crop `kode`, and before
    next year's crops `naeste` on the same markgrænse. Empty when nothing is known against it."""
    return [m for _, m in _findings(db, kode, navn, naeste, cache)]


def timing(
    db: Session, kode: int | None, navn: str, naeste: list[int] | tuple = (),
    cache: dict | None = None, a=None,
) -> tuple[float, str]:  # fmt: skip
    """P14: the share of the catch crop's effect that counts (1 when nothing is known against
    it), and why. Cannot be sown in time: 0. Only after an early harvest: the late factor. Next
    year's winter crop first: an intercrop, the early-destroy factor."""
    from markregister import antagelser

    a = a or antagelser.DEFAULT
    factor, why = 1.0, []
    for kind, _ in _findings(db, kode, navn, naeste, cache):
        if kind == "umulig":
            return 0.0, "kan ikke sås efter høst"
        if kind == "sen":
            factor *= float(a.CATCH_CROP_LATE_FACTOR)
            why.append("kun ved tidlig høst")
        if kind == "mellem" and "mellemafgrøde" not in why:
            factor *= float(a.CATCH_CROP_EARLY_DESTROY_FACTOR)
            why.append("mellemafgrøde før vintersæd")
    return round(factor, 4), ", ".join(why)


def next_crops(db: Session, saeson: int) -> dict[int, list[int]]:
    """markgrænse id -> the crops planned on it the season after `saeson`."""
    from markregister.models import Afgroedevalg, Dyrkningsomraade, MarkVersion

    nxt: dict[int, list[int]] = {}
    for mark_id, kode in db.execute(
        select(MarkVersion.mark_id, Afgroedevalg.hovedafgroede_kode)
        .join(Dyrkningsomraade, Dyrkningsomraade.mark_version_id == MarkVersion.id)
        .join(Afgroedevalg, Afgroedevalg.omraade_id == Dyrkningsomraade.id)
        .where(MarkVersion.saeson == saeson + 1, Afgroedevalg.hovedafgroede_kode.is_not(None))
    ).all():
        nxt.setdefault(mark_id, []).append(kode)
    return nxt


def for_board(
    db: Session, saeson: int, items: list[tuple[int, int, int | None, str]]
) -> dict[int, list[str]]:
    """Warnings per dyrkningsområde: items are (area id, markgrænse id, crop code, catch crop)."""
    nxt, cache = next_crops(db, saeson), {}
    out = {}
    for area_id, mark_id, kode, navn in items:
        found = check(db, kode, navn, nxt.get(mark_id, ()), cache)
        if found:
            out[area_id] = found
    return out
