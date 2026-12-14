"""The year wheel as swimlanes (S3): the season's work along time, a lane per field or machine.

The time runs from August before the harvest year to October in it, so late harvests are on it too.
A pass is a mark from its first to its last day. Marks that overlap are put under each other. In
the field view a band shows when the crop stands, from its sowing to its harvest; when one of them
is not planned the date is a guess (by the crop's name and group), and the band says so.
Positions are in percent of the whole time.
"""

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from markregister import antagelser, display, maskiner, saesonplan
from markregister.models import (
    Aktivitet,
    AktivitetInput,
    AktivitetOmraade,
    AktivitetSpor,
    Input,
    Maskine,
)
from markregister.models import (
    Mark as Field,
)
from markregister.plan import PLAN_TYPES

# Kind of work -> letter and colour group. Four groups: more colours cannot be told apart safely.
KINDS = {
    "jordbearbejdning": ("J", "jord"),
    "valsning": ("T", "jord"),
    "saaning": ("S", "jord"),
    "goedskning": ("G", "goedning"),
    "kalkning": ("K", "goedning"),
    "ukrudtsharvning": ("U", "pleje"),
    "radrensning": ("R", "pleje"),
    "sproejtning": ("P", "pleje"),
    "vanding": ("V", "pleje"),
    "slaet": ("L", "hoest"),
    "hoest": ("H", "hoest"),
    "andet": ("A", "andet"),
}
GROUPS = {
    "jord": "Jord og såning",
    "goedning": "Gødning og kalk",
    "pleje": "Ukrudt, sprøjtning og vanding",
    "hoest": "Høst",
    "andet": "Andet",
}
MONTHS = ("jan", "feb", "mar", "apr", "maj", "jun", "jul", "aug", "sep", "okt", "nov", "dec")
MIN_DAYS = 12  # a mark is drawn at least this wide (app.css), so it takes this much room
DAY = timedelta(days=1)


@dataclass
class Month:
    navn: str
    aar: int
    left: float
    width: float


@dataclass
class Mark:
    id: int
    kort: str
    gruppe: str
    udfoert: bool
    left: float
    width: float
    bane: int
    tekst: str
    href: str


@dataclass
class Band:
    navn: str
    efterafgroede: bool
    skoen: bool
    left: float
    width: float
    bane: int
    tekst: str


@dataclass
class Row:
    titel: str
    undertekst: str
    maerker: list[Mark] = field(default_factory=list)
    baand: list[Band] = field(default_factory=list)

    @property
    def baner(self) -> int:
        return max((m.bane + 1 for m in self.maerker), default=0)

    @property
    def baandbaner(self) -> int:
        return max((b.bane + 1 for b in self.baand), default=0)


@dataclass
class Chart:
    maaneder: list[Month]
    raekker: list[Row] = field(default_factory=list)
    typer: list[tuple[str, str, str]] = field(default_factory=list)  # letter, work, group
    udenfor: int = 0  # passes that lie outside the time shown
    ubrugte: list[str] = field(default_factory=list)  # machines without work
    idag: float | None = None


class _Time:
    def __init__(self, saeson: int):
        self.start, self.end = date(saeson - 1, 8, 1), date(saeson, 10, 31)
        self.days = (self.end - self.start).days + 1

    def place(self, first: date, last: date) -> tuple[float, float] | None:
        """Left and width of a stretch of days, or None when it is outside."""
        first, last = max(first, self.start), min(last, self.end)
        if last < first:
            return None
        left = (first - self.start).days / self.days * 100
        return round(left, 3), round(((last - first).days + 1) / self.days * 100, 3)


def _lane(ends: list[date], first: date, last: date, room: int = 1) -> int:
    """The first lane that is free on `first`; takes it until `last` (at least `room` days)."""
    last = max(last, first + (room - 1) * DAY)
    for i, end in enumerate(ends):
        if end < first:
            ends[i] = last
            return i
    ends.append(last)
    return len(ends) - 1


def _months(t: _Time, saeson: int) -> list[Month]:
    out = []
    for n in range(7, 22):
        year, month = saeson - 1 + n // 12, n % 12 + 1
        following = date(year + month // 12, month % 12 + 1, 1)
        left, width = t.place(date(year, month, 1), following - DAY)
        out.append(Month(MONTHS[month - 1], year, left, width))
    return out


def _guess(area: saesonplan.AreaRow, saeson: int) -> tuple[date, date]:
    """When a crop usually stands, for one without a planned sowing or harvest."""
    if area.gruppe in ("graes", "natur", "brak", "skov", "frugt_baer"):
        return date(saeson - 1, 8, 1), date(saeson, 10, 31)
    winter = (area.afgroede or "").lower().startswith("vinter")
    return date(saeson - 1, 9, 20) if winter else date(saeson, 4, 10), date(saeson, 8, 15)


def _bands(
    t: _Time, saeson: int, areas: list[saesonplan.AreaRow], dates: dict[int, dict[str, list[date]]]
) -> list[Band]:
    """The crops of a field; areas with the same crop and dates share a band."""
    found: dict[tuple, list[str]] = {}
    for a in areas:
        if not a.kode:
            continue
        usual_start, usual_end = _guess(a, saeson)
        sown, harvested = dates[a.id]["saaning"], dates[a.id]["hoest"]
        catch = dates[a.id]["efterafgroede"]
        start = min(sown) if sown else usual_start
        end = max(harvested) if harvested else max(usual_end, start + 90 * DAY)
        guess = not (sown and harvested) and a.gruppe not in ("graes", "natur", "brak", "skov")
        found.setdefault((start, end, a.afgroede, False, guess), []).append(a.navn)
        if a.efterafgroede:
            first = min(catch) if catch else end + DAY
            key = (first, t.end, a.efterafgroede, True, not (catch or harvested))
            found.setdefault(key, []).append(a.navn)
    ends: list[date] = []
    out = []
    for (start, end, name, catch, guess), names in sorted(found.items(), key=lambda kv: kv[0][:3]):
        place = t.place(start, end)
        if place is None:
            continue
        where = "" if len(names) == len(areas) else f" ({', '.join(names)})"
        text = f"{name}{where}: {start:%d.%m.%Y}–{end:%d.%m.%Y}"
        if guess:
            text += ", skønnet, fordi såning eller høst ikke er planlagt"
        out.append(Band(name + where, catch, guess, *place, _lane(ends, start, end), text))
    return out


def chart(db: Session, saeson: int, view: str = "marker", today: date | None = None) -> Chart:
    t = _Time(saeson)
    out = Chart(_months(t, saeson))
    now = t.place(today, today) if today else None
    out.idag = now[0] if now else None
    acts = db.execute(
        saesonplan._live(
            select(Aktivitet, Field.marknr, Maskine)
            .join(Field, Field.id == Aktivitet.mark_id)
            .outerjoin(Maskine, Maskine.id == Aktivitet.redskab_id)
            .where(Aktivitet.saeson == saeson)
            .order_by(Aktivitet.dato, Aktivitet.id)
        )
    ).all()
    areas = saesonplan.areas(db, saeson)
    ids = [a.id for a, _, _ in acts]
    hectares: dict[int, Decimal] = defaultdict(Decimal)
    on: dict[int, list[int]] = defaultdict(list)
    for act, area, ha in db.execute(
        select(
            AktivitetOmraade.aktivitet_id, AktivitetOmraade.omraade_id, AktivitetOmraade.areal_ha
        ).where(AktivitetOmraade.aktivitet_id.in_(ids))
    ):
        hectares[act] += Decimal(str(ha))
        on[act].append(area)

    lanes: dict[int | None, list[date]] = defaultdict(list)
    marks: dict[int | None, list[Mark]] = defaultdict(list)
    kinds = set()
    for a, marknr, machine in acts:
        end = a.dato_til or a.dato
        place = t.place(a.dato, end)
        if place is None:
            out.udenfor += 1
            continue
        kinds.add(a.type)
        letter, group = KINDS[a.type]
        done = a.status == "udfoert"
        key = (a.redskab_id if view == "maskiner" else a.mark_id) or None
        marks[key].append(
            Mark(
                a.id,
                ("✓" if done else "") + (marknr if view == "maskiner" else letter),
                group,
                done,
                *place,
                _lane(lanes[key], a.dato, end, MIN_DAYS),
                f"{PLAN_TYPES.get(a.type, a.type)} · Mark {marknr} · "
                f"{display.hectares(float(hectares[a.id]))} ha · {display.period(a)} · "
                f"{machine.navn if machine else 'Ingen maskine'} · "
                f"{'Udført' if done else 'Planlagt'}",
                f"/plan?aar={saeson}&vis={a.id}",
            )
        )
    out.typer = [(*KINDS[k][:1], PLAN_TYPES.get(k, k), KINDS[k][1]) for k in KINDS if k in kinds]

    if view == "maskiner":
        _machine_rows(db, out, acts, marks, hectares)
    else:
        _field_rows(db, out, t, saeson, areas, acts, marks, on)
    return out


def _field_rows(db, out, t, saeson, areas, acts, marks, on) -> None:
    catch_sowings = set(
        db.scalars(
            select(AktivitetInput.aktivitet_id)
            .join(Input, Input.id == AktivitetInput.input_id)
            .where(
                Input.er_efterafgroede, AktivitetInput.aktivitet_id.in_([a.id for a, _, _ in acts])
            )
        )
    )
    dates: dict[int, dict[str, list[date]]] = defaultdict(lambda: defaultdict(list))
    for a, _, _ in acts:
        for area in on[a.id]:
            if a.type == "saaning":
                kind = "efterafgroede" if a.id in catch_sowings else "saaning"
                dates[area][kind].append(a.dato)
            elif a.type == "hoest":
                dates[area]["hoest"].append(a.dato_til or a.dato)
    by_field: dict[int, list[saesonplan.AreaRow]] = {}
    for r in areas:
        by_field.setdefault(r.mark_id, []).append(r)
    for mark_id, parts in by_field.items():
        ha = display.hectares(float(sum(p.areal_ha for p in parts)))
        name = f"{parts[0].marknavn} · " if parts[0].marknavn else ""
        out.raekker.append(
            Row(
                f"Mark {parts[0].marknr}",
                f"{name}{ha} ha",
                marks.get(mark_id, []),
                _bands(t, saeson, parts, dates),
            )
        )


def _machine_rows(db, out, acts, marks, hectares) -> None:
    driven = dict(
        db.execute(
            select(AktivitetSpor.aktivitet_id, func.sum(AktivitetSpor.koerselstid_s))
            .where(AktivitetSpor.aktivitet_id.in_([a.id for a, _, _ in acts]))
            .group_by(AktivitetSpor.aktivitet_id)
        )
        .tuples()
        .all()
    )
    efficiency = antagelser.of(db).FIELD_EFFICIENCY
    machines = {m.id: m for _, _, m in acts if m is not None}
    machines |= {m.id: m for m in maskiner.active(db)}
    order = {k: i for i, k in enumerate(maskiner.KIND_LABELS)}
    for m in sorted(machines.values(), key=lambda m: (order[m.kategori], m.navn.lower())):
        if m.id not in marks:
            if m.aktiv and m.kategori != "traktor":
                out.ubrugte.append(m.navn)
            continue
        shown = {x.id for x in marks[m.id]}
        capacity = maskiner.capacity_ha_t(m, efficiency)
        hours, missing = Decimal(0), False
        for a, _, _ in acts:
            if a.id not in shown:
                continue
            if driven.get(a.id):
                hours += Decimal(driven[a.id]) / 3600
            elif capacity:
                hours += hectares[a.id] / capacity
            else:
                missing = True
        text = f"{display.number(round(hours, 1))} timer"
        if missing:
            text = "Timer: mangler bredde og hastighed"
        out.raekker.append(Row(m.navn, text, marks[m.id]))
    if None in marks:
        out.raekker.append(Row("Uden maskine", "Vælg en maskine på kørslen", marks[None]))
