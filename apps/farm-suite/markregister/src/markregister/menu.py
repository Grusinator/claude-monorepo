"""The menu (U8): groups in the top bar, and the pages of the open group as tabs below it.

A new page gets a tab here, or an address in `under` when it belongs to a page that has one;
tests/test_menu.py fails for a page without a place. The season shown follows along in the links.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Tab:
    navn: str
    sti: str
    aar: str | None = None  # the name of the year in the address, when the page has one
    under: tuple[str, ...] = ()  # other addresses that belong here, with everything below them
    kun_denne: bool = False  # the addresses below `sti` belong to other tabs
    kun_ejer: bool = False

    def href(self, year: int | None, years: list[int]) -> str:
        if self.sti == "/bedrift/markaar":
            return f"{self.sti}/{year if year in years else 'ny'}"
        return f"{self.sti}?{self.aar}={year}" if self.aar and year else self.sti

    def match(self, path: str) -> int:
        """How much of the address this tab covers; 0 when it is not the tab's page."""
        if self.kun_denne and path == self.sti:
            return len(path)
        own = () if self.kun_denne else (self.sti,)
        hits = [len(p) for p in (*own, *self.under) if path == p or path.startswith(p + "/")]
        return max(hits, default=0)


@dataclass(frozen=True)
class Group:
    navn: str
    sti: str
    faner: tuple[Tab, ...] = ()
    mere: tuple[Tab, ...] = ()  # P10: pages without a tab, shown as one line of links below


GROUPS = (
    Group("I dag", "/idag"),
    Group(
        "Marker",
        "/bedrift",
        (
            Tab("Kort og markliste", "/bedrift", "aar", ("/marker",), kun_denne=True),
            Tab("Markdata", "/bedrift/markdata", "saeson"),
            Tab("Jordprøver", "/bedrift/jordproever", "saeson"),
            Tab("Terræn", "/bedrift/terraen", "saeson"),
            Tab("Satellit", "/bedrift/satellit", "saeson"),
        ),
    ),
    Group(
        "Plan",
        "/plan/trin",
        (
            # P10 (PO 2026-12-10): fewer tabs; the other pages are reached from the steps
            Tab("Oversigt", "/plan/trin", "saeson", ("/bedrift/markaar", "/bedrift/tegn")),
            Tab("Kort", "/plan", "aar", kun_denne=True),
            Tab(
                "Planlægningsbord",
                "/plan/bord",
                "saeson",
                (
                    "/bedrift/markplan",
                    "/bedrift/kvaelstof",
                    "/plan/saedskifte",
                    "/bedrift/saedskifte",
                ),
            ),
            Tab(
                "Sæsonplan",
                "/plan/saeson",
                "saeson",
                ("/plan/kopier", "/plan/skabelon", "/bedrift/aarshjul"),
            ),
            Tab("Skabeloner", "/plan/skabeloner"),
            Tab("Behov", "/plan/behov", "aar", ("/bedrift/udskrift",)),
        ),
        (
            Tab("Markår", "/bedrift/markaar"),
            Tab("Tegn og ret", "/bedrift/tegn", "saeson"),
            Tab("Markplan", "/bedrift/markplan", "saeson"),
            Tab("Kvælstof", "/bedrift/kvaelstof", "saeson"),
            Tab("Sædskifte", "/plan/saedskifte", "saeson"),
            Tab("Årshjul", "/bedrift/aarshjul", "saeson"),
            Tab("Udskrift", "/bedrift/udskrift", "saeson"),
        ),
    ),
    Group(
        "Drift",
        "/drift",
        (
            Tab("Kør", "/drift", "aar"),
            Tab("Notater", "/notater", "aar", ("/kamera",)),
            Tab("Vejr", "/bedrift/vejr", "saeson"),
            Tab("Vanding", "/bedrift/vanding", "saeson"),
        ),
    ),
    Group(
        "Lager",
        "/lager",
        (
            Tab("Såsæd, gødning og midler", "/lager"),
            Tab("Varekatalog", "/inputs"),
            Tab("Maskiner", "/maskiner"),
        ),
    ),
    Group(
        "Økonomi",
        "/overblik",
        (
            Tab("Sæsonopgørelse", "/overblik", "saeson"),
            Tab("Udbytte", "/bedrift/udbytte", "saeson"),
            Tab("Dækningsbidrag", "/bedrift/daekningsbidrag", "saeson"),
            Tab("Scenarier", "/bedrift/scenarier", "saeson", ("/bedrift/optimering",)),
            Tab("Priser", "/priser"),
            Tab("Tilskud", "/bedrift/tilskud", "saeson"),
            Tab("Fællesskema", "/bedrift/indberetning", "saeson"),
        ),
    ),
)
USER = Group(  # shown with the user's name
    "Bruger",
    "/sessioner",
    (
        Tab("Mine enheder", "/sessioner"),
        Tab("Brugere", "/bedrift/brugere", kun_ejer=True),
        Tab(
            "Bedrift",
            "/bedrift/oplysninger",
            under=("/bedrift/ejendom", "/bedrift/faellesskema", "/bedrift/marker"),
        ),
        Tab("Viden", "/viden"),
        Tab("Antagelser", "/viden/antagelser"),
        Tab("Kvælstofkurver", "/viden/kvaelstofkurver"),
    ),
)


def find(path: str) -> tuple[Group | None, Tab | None]:
    """The group and tab an address belongs to."""
    for g in GROUPS:
        if not g.faner and (path == g.sti or path.startswith(g.sti + "/")):
            return g, None
    hits = [(t.match(path), g, t) for g in (*GROUPS, USER) for t in g.faner]
    best = max(hits, key=lambda h: h[0])
    return (best[1], best[2]) if best[0] else (None, None)


def placed(path: str) -> bool:
    return find(path)[0] is not None


def build(path: str, year: int | None, years: list[int], owner: bool) -> dict:
    """What base.html shows: the groups, and the tabs of the group the page is in."""
    group, tab = find(path)
    return {
        "grupper": [{"navn": g.navn, "href": g.sti, "valgt": g is group} for g in GROUPS],
        "gruppe": group.navn if group else None,
        "bruger": group is USER,
        "faner": [
            {"navn": t.navn, "href": t.href(year, years), "valgt": t is tab}
            for t in (group.faner if group else ())
            if owner or not t.kun_ejer
        ],
        "mere": [
            {
                "navn": t.navn,
                "href": t.href(year, years),
                "valgt": path == t.sti or path.startswith(t.sti + "/"),
            }
            for t in (group.mere if group else ())
        ],  # fmt: skip
    }
