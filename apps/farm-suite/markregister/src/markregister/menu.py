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
            # P11 (PO 2026-12-12): three tabs; the map is a panel on the pages, not a page
            Tab("Oversigt", "/plan/trin", "saeson", ("/bedrift/markaar", "/bedrift/tegn")),
            Tab(
                "Sæsonplan",  # crops, nitrogen and key figures (was Planlægningsbord)
                "/plan/bord",
                "saeson",
                (
                    "/bedrift/markplan",
                    "/bedrift/kvaelstof",
                    "/plan/saedskifte",
                    "/bedrift/saedskifte",
                    "/bedrift/scenarier",
                    "/bedrift/optimering",
                ),
            ),
            Tab(
                "Markplan",  # the passes of each field (was Kort and the old Sæsonplan)
                "/plan",
                "aar",
                (
                    "/plan/saeson",
                    "/plan/kopier",
                    "/plan/skabelon",
                    "/plan/skabeloner",
                    "/bedrift/aarshjul",
                ),
                kun_denne=True,
            ),
        ),
    ),
    Group(
        "Drift",
        "/drift",
        (
            Tab("Kør", "/drift", "aar"),
            Tab("Behov", "/plan/behov", "aar", ("/bedrift/udskrift",)),
            Tab("Lager", "/lager", under=("/inputs",)),
            Tab("Maskiner", "/maskiner"),
            Tab("Notater", "/notater", "aar", ("/kamera",)),
            Tab("Vejr", "/bedrift/vejr", "saeson"),
            Tab("Vanding", "/bedrift/vanding", "saeson"),
        ),
    ),
    Group(
        "Økonomi",
        "/overblik",
        (
            Tab("Sæsonopgørelse", "/overblik", "saeson"),
            Tab("Udbytte", "/bedrift/udbytte", "saeson"),
            Tab("Dækningsbidrag", "/bedrift/daekningsbidrag", "saeson"),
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

# Pages with one row per field: they get the map as a panel (P11, _kortpanel.html). Their rows
# carry data-marknr. Markplan has its own map with drawing tools.
KORTPANEL = {
    "/plan/bord",
    "/plan/trin",
    "/plan/saedskifte",
    "/bedrift/saedskifte",
    "/bedrift/markplan",
    "/bedrift/kvaelstof",
    "/bedrift/markdata",
    "/bedrift/jordproever",
    "/bedrift/terraen",
    "/bedrift/vanding",
    "/bedrift/udbytte",
    "/bedrift/daekningsbidrag",
}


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
        "kortpanel": path in KORTPANEL and bool(year),
        "faner": [
            {"navn": t.navn, "href": t.href(year, years), "valgt": t is tab}
            for t in (group.faner if group else ())
            if owner or not t.kun_ejer
        ],
    }
