"""The irrigation plan (P17, PO 2026-12-14): a planned irrigation pass, with a date, for each
expected irrigation of each irrigated dyrkningsområde, queued on the one irrigator.

How many: the norm's number of irrigations (vandingsbehov.norm), rounded.
When:
  - with DMI's history, the k'th irrigation is the median day of the k'th irrigation in the norm's
    past seasons (vandingsbehov.expected_days); without it, they are spread evenly over the crop
    template's irrigation window;
  - while the season runs, the field's balance with DMI's forecast (vanding.balance) gives the
    next one: the day the threshold is reached. The remaining ones move as much. When the
    forecast shows no need within vanding.HORIZON days, they wait until after it.
Done irrigation (passes and Vanding's registrations) counts, and so do passes the user planned or
moved: the plan only moves, adds and removes its own (`Aktivitet.vandingsplan_dato` is the date it
last gave; a pass whose date differs was moved by hand and is the user's).
The queue: one irrigation takes mm x 10 x ha / m3 an hour hours, at most IRRIGATION_HOURS_PER_DAY a
day; irrigations that would overlap are put after each other in the order of their dates.
"""

import logging
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister import antagelser as A
from markregister import markplan, plan, saesonplan, skabeloner, vanding, vandingsbehov, vejr
from markregister.models import (
    Aktivitet,
    AktivitetOmraade,
    Dyrkningsomraade,
    Mark,
    MarkVersion,
    Vanding,
)

log = logging.getLogger(__name__)
WINDOW = ("15/5", "31/7")  # when the crop's template has no irrigation step
MOVED_DAYS = 7  # "I dag" tells of moves this recent


@dataclass
class Item:
    """One irrigation of one area."""

    omraade_id: int
    titel: str
    ha: float
    mm: float
    oensket: date  # the day the plan wants it
    timer: float = 0.0
    dato: date | None = None  # after the queue
    dato_til: date | None = None
    fast: bool = False  # the user's own: it stays where it is


@dataclass
class Result:
    oprettet: int = 0
    flyttet: int = 0
    fjernet: int = 0
    vandinger: list[Item] = field(default_factory=list)


def _window(db: Session, kode: int | None, saeson: int) -> tuple[date, date]:
    for t in skabeloner.for_crop(db, kode) if kode is not None else []:
        for s in t.trin:
            if s.type == "vanding":
                return skabeloner.period(s, saeson)
    a, b = (skabeloner._day(x) for x in WINDOW)
    return date(saeson, a[1], a[0]), date(saeson, b[1], b[0])


def spread(n: int, first: date, last: date) -> list[date]:
    """n days spread evenly over a window (the middle of each n'th of it)."""
    span = (last - first).days
    return [first + timedelta(days=int(span * (k + 0.5) / n)) for k in range(n)]


def _irrigation_passes(db: Session, saeson: int) -> dict[int, list[Aktivitet]]:
    """area id -> the season's live irrigation passes on it (planned and done)."""
    out: dict[int, list[Aktivitet]] = defaultdict(list)
    rows = db.execute(
        saesonplan._live(
            select(AktivitetOmraade.omraade_id, Aktivitet)
            .join(Aktivitet, Aktivitet.id == AktivitetOmraade.aktivitet_id)
            .where(Aktivitet.saeson == saeson, Aktivitet.type == "vanding")
        ).order_by(Aktivitet.dato, Aktivitet.id)
    ).all()
    for area_id, a in rows:
        if a not in out[area_id]:
            out[area_id].append(a)
    return out


def own(a: Aktivitet) -> bool:
    """The plan's own pass: planned, and still on the date the plan gave it."""
    return a.status == "planlagt" and a.vandingsplan_dato is not None and (
        a.dato == a.vandingsplan_dato)  # fmt: skip


def _registered(db: Session, saeson: int) -> dict[int, set[date]]:
    """markgrænse id -> days with irrigation registered on Vanding (V24)."""
    out: dict[int, set[date]] = defaultdict(set)
    for v in db.scalars(
        select(Vanding).where(Vanding.dato.between(date(saeson, 1, 1), date(saeson, 12, 31)))
    ):
        out[v.mark_id].add(v.dato)
    return out


def _hours(item: Item, m3_per_hour: float) -> float:
    return item.mm * vandingsbehov.M3_PER_MM_HA * item.ha / m3_per_hour if m3_per_hour else 0.0


def queue(items: list[Item], hours_a_day: float) -> list[Item]:
    """Put the irrigations on the one irrigator: the user's own stay where they are and take
    their hours first; the plan's go in the order of their wished day, each on the first days
    with hours left."""
    used: dict[date, float] = defaultdict(float)

    def take(start: date, hours: float, fixed: bool) -> tuple[date, date]:
        d, first, left = start, None, hours
        while left > 1e-6:
            # the user's own stays where it is, even when that overbooks the day
            part = min(left, hours_a_day if fixed else max(hours_a_day - used[d], 0.0))
            if part > 1e-6:
                used[d] += part
                left -= part
                first = first or d
            if left > 1e-6:
                d += timedelta(days=1)
        return first or start, d

    for it in sorted((i for i in items if i.fast), key=lambda i: i.oensket):
        it.dato, last = take(it.oensket, it.timer, True)
        it.dato_til = last if last > it.dato else None
    for it in sorted((i for i in items if not i.fast), key=lambda i: (i.oensket, i.titel)):
        it.dato, last = take(it.oensket, it.timer, False)
        it.dato_til = last if last > it.dato else None
    return items


def wanted(db: Session, saeson: int, today: date | None = None, forecast=None) -> list[Item]:
    """Every irrigation the season's irrigated areas need, before the queue (see the module)."""
    today = today or date.today()
    a = A.of(db)
    ctx = markplan.Context(db, saeson)
    choices = markplan.plan_choices(db, saeson)
    passes = _irrigation_passes(db, saeson)
    registered = _registered(db, saeson)
    balance = {fw.mark_id: fw for fw in vanding.balance(db, saeson, today, forecast).marker}
    machine = ctx.irrigator
    m3h = float(machine.vand_m3_t) if machine and machine.vand_m3_t else float(
        a.IRRIGATION_M3_PER_HOUR)  # fmt: skip
    dose = float(a.IRRIGATION_DOSE_MM)
    out: list[Item] = []
    for o, v, mark in ctx.units:
        choice = choices.get(o.id)
        if choice is None or not choice.vandes or not mark.kan_vandes or choice.kode is None:
            continue
        titel = f"{mark.navn or 'Markgrænse ' + mark.marknr}, område {o.navn}"
        ha = float(o.areal_ha or 0)
        norm = ctx.water_norm(v, choice.kode)
        n = max(int(round(norm.gange)), 0)
        cell, prof, taw = ctx.water_setup(v, choice.kode)
        days = vandingsbehov.expected_days(db, cell or "", prof, taw, saeson, n, a,
                                           ctx.water_cache, today)  # fmt: skip
        if len(days) < n:  # no history (or fewer years with that many): the template's window
            days = spread(n, *_window(db, choice.kode, saeson))
        mine = passes.get(o.id, [])
        done = {p.dato for p in mine if p.status == "udfoert"} | registered.get(mark.id, set())
        users = [p for p in mine if p.status == "planlagt" and not own(p)]
        for p in users:
            out.append(Item(o.id, titel, ha, dose, p.dato, fast=True))
        left = max(n - len(done) - len(users), 0)
        rest = days[n - left :] if left else []
        fw = balance.get(mark.id)
        measured = fw.maalte if fw else []
        running = bool(measured) and (today - measured[-1].dato).days <= 4
        if running:  # the season runs: the balance and the forecast decide the next one
            last = measured[-1].dato
            if fw.dage_til_taerskel is not None:
                nxt = max(last + timedelta(days=fw.dage_til_taerskel), today)
            else:
                nxt = max(last + timedelta(days=vanding.HORIZON + 1), today)
            stop = vanding.window(saeson)[1]
            if not rest and fw.dage_til_taerskel is not None:
                rest = [nxt]  # drier than the norm: one more
            elif rest and (fw.dage_til_taerskel is not None or rest[0] < nxt):
                shift = nxt - rest[0]
                rest = [d + shift for d in rest]
            rest = [max(d, today) for d in rest if d <= stop]
        for d in rest:
            out.append(Item(o.id, titel, ha, dose, d))
    for it in out:
        it.timer = _hours(it, m3h)
    return queue(out, float(a.IRRIGATION_HOURS_PER_DAY))


def sync(db: Session, saeson: int, bruger_id: int | None = None, today: date | None = None,
         forecast=None) -> Result:  # fmt: skip
    """Make Driftsplan's irrigation passes match the plan: the plan's own are moved, added and
    removed; done ones and the user's own are left alone."""
    result = Result()
    items = wanted(db, saeson, today, forecast)
    result.vandinger = items
    passes = _irrigation_passes(db, saeson)
    machine = vandingsbehov.irrigator(db)
    now = datetime.now().astimezone()
    by_area: dict[int, list[Item]] = defaultdict(list)
    for it in items:
        if not it.fast:
            by_area[it.omraade_id].append(it)
    areas = set(by_area) | {i for i, ps in passes.items() if any(own(p) for p in ps)}
    for area_id in sorted(areas):
        mine = [p for p in passes.get(area_id, []) if own(p)]
        want = sorted(by_area.get(area_id, []), key=lambda i: i.dato)
        for p, it in zip(mine, want, strict=False):
            if p.dato != it.dato:
                p.vandingsplan_fra, p.vandingsplan_flyttet = p.dato, now
                result.flyttet += 1
            # one change, so the period check never sees a new first day with the old last one
            p.dato, p.dato_til, p.vandingsplan_dato = it.dato, it.dato_til, it.dato
        for p in mine[len(want) :]:
            plan.delete_planned(db, p.id)
            result.fjernet += 1
        for it in want[len(mine) :]:
            work = plan.PlannedWork(
                "vanding", it.dato, dato_til=it.dato_til,
                redskab_id=machine.id if machine else None,
                note=f"{_mm(it.mm)} mm (vandingsplan)",
            )  # fmt: skip
            for p in plan.plan_work(db, saeson, [area_id], work, bruger_id):
                p.vandingsplan_dato = it.dato
                result.oprettet += 1
    db.flush()
    return result


def _mm(x: float) -> str:
    return f"{x:g}".replace(".", ",")


def counts(db: Session, saeson: int) -> dict[int, int]:
    """area id -> irrigations in Driftsplan (planned and done)."""
    return {k: len(v) for k, v in _irrigation_passes(db, saeson).items()}


def moved(db: Session, saeson: int, today: date | None = None) -> list[str]:
    """P17: the plan's moves of the last MOVED_DAYS days, as "I dag" tells them."""
    since = datetime.combine((today or date.today()) - timedelta(days=MOVED_DAYS),
                             datetime.min.time()).astimezone()  # fmt: skip
    rows = db.execute(
        saesonplan._live(
            select(Aktivitet, Dyrkningsomraade, Mark)
            .join(AktivitetOmraade, AktivitetOmraade.aktivitet_id == Aktivitet.id)
            .join(Dyrkningsomraade, Dyrkningsomraade.id == AktivitetOmraade.omraade_id)
            .join(MarkVersion, MarkVersion.id == Dyrkningsomraade.mark_version_id)
            .join(Mark, Mark.id == MarkVersion.mark_id)
            .where(
                Aktivitet.saeson == saeson,
                Aktivitet.status == "planlagt",
                Aktivitet.type == "vanding",
                Aktivitet.vandingsplan_flyttet >= since,
            )
        ).order_by(Aktivitet.dato)
    ).all()
    out = []
    for a, o, mark in rows:
        if a.vandingsplan_fra is None or a.vandingsplan_fra == a.dato:
            continue
        out.append(
            f"{mark.navn or 'Markgrænse ' + mark.marknr}, område {o.navn}: vanding flyttet "
            f"fra {_d(a.vandingsplan_fra)} til {_d(a.dato)}."
        )
    return out


def _d(d: date) -> str:
    return f"{d.day}/{d.month}"


def refresh(db: Session, saeson: int, bruger_id: int | None = None, http=None,
            today: date | None = None) -> tuple[int, Result]:  # fmt: skip
    """Fetch DMI's weather for the running season (when it runs) and the forecast, then sync.
    DMI down: the plan is made with the weather there is (the error is logged)."""
    today = today or date.today()
    got = 0
    start, stop = vanding.window(saeson)
    forecast = None
    if start < today <= stop + timedelta(days=1):
        try:
            got = vanding.refresh(db, saeson, http=http, today=today)
        except (vanding.WaterError, vejr.WeatherError) as e:
            log.warning("vandingsplan: DMI's weather was not fetched: %s", e)
        try:
            forecast = vejr.forecast(db, http=http)
        except Exception as e:  # the forecast is a bonus
            log.warning("vandingsplan: no forecast: %s", e)
    return got, sync(db, saeson, bruger_id, today, forecast)


def run_all(db: Session, saeson: int, http=None, today: date | None = None) -> list[str]:
    """P17: refresh every farm's irrigation plan (the morning job and `markregister vandingsplan`).
    One farm's error does not stop the others."""
    from markregister.db import use_farm
    from markregister.models import Bedrift

    lines = []
    for farm_id in db.scalars(select(Bedrift.id).order_by(Bedrift.id)).all():
        use_farm(db, farm_id)
        name = db.get(Bedrift, farm_id).navn
        try:
            got, r = refresh(db, saeson, None, http, today)
            db.commit()
            lines.append(f"{name}: {got} vejrværdier, {r.oprettet} nye, {r.flyttet} flyttet, "
                         f"{r.fjernet} fjernet.")  # fmt: skip
        except Exception as e:
            db.rollback()
            log.exception("vandingsplan failed for farm %s", farm_id)
            lines.append(f"{name}: fejl ({e}).")
    return lines


MORNING_HOUR = 6


def next_run(now: datetime) -> datetime:
    """The next morning at MORNING_HOUR in the irrigation season (1 April to 30 September)."""
    t = now.replace(hour=MORNING_HOUR, minute=0, second=0, microsecond=0)
    if t <= now:
        t += timedelta(days=1)
    while not (4 <= t.month <= 9):
        t = t.replace(year=t.year + (t.month > 9), month=4, day=1)
    return t


def morning_job(stop) -> None:
    """Runs in a thread of the app: every morning in the season, every farm's plan."""
    from markregister.db import get_engine

    while not stop.is_set():
        wait = (next_run(datetime.now()) - datetime.now()).total_seconds()
        if stop.wait(max(wait, 1)):
            return
        try:
            with Session(get_engine()) as db:
                for line in run_all(db, date.today().year):
                    log.info("vandingsplan: %s", line)
        except Exception:
            log.exception("vandingsplan: the morning job failed")
