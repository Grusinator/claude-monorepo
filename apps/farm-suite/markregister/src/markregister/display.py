"""Formatting for people: Danish local time and readable device names."""

from datetime import datetime
from zoneinfo import ZoneInfo

DK = ZoneInfo("Europe/Copenhagen")


def local_time(t: datetime | None) -> str:
    return t.astimezone(DK).strftime("%d-%m-%Y %H:%M") if t else ""


def device_name(user_agent: str | None) -> str:
    """A short name like 'Edge på Windows'. Good enough to recognise a device."""
    ua = user_agent or ""
    if "Edg/" in ua:
        browser = "Edge"
    elif "Firefox/" in ua:
        browser = "Firefox"
    elif "Chrome/" in ua or "CriOS/" in ua:
        browser = "Chrome"
    elif "Safari/" in ua:
        browser = "Safari"
    else:
        browser = "Ukendt browser"
    for marker, os_name in (
        ("iPhone", "iPhone"),
        ("iPad", "iPad"),
        ("Android", "Android"),
        ("Windows", "Windows"),
        ("Mac OS X", "Mac"),
        ("Linux", "Linux"),
    ):
        if marker in ua:
            return f"{browser} på {os_name}"
    return browser


def hectares(value: float | None) -> str:
    """Danish style with two decimals: 12,35."""
    if value is None:
        return "–"
    return f"{value:,.2f}".replace(",", " ").replace(".", ",").replace(" ", ".")


def period(p) -> str:
    """When a pass is planned: 01.04.2027, or with a last day (S2) 01.04–20.04.2027."""
    end = p.dato_til
    if not end or end == p.dato:
        return p.dato.strftime("%d.%m.%Y")
    start = "%d.%m" if end.year == p.dato.year else "%d.%m.%Y"
    return f"{p.dato.strftime(start)}–{end.strftime('%d.%m.%Y')}"


# Crop groups: Danish label and map colour.
CROP_GROUPS = {
    "korn": ("Korn", "#e2b54a"),
    "baelgsaed": ("Bælgsæd", "#8e6bbf"),
    "olie": ("Oliefrø", "#f2e14c"),
    "graes": ("Græs og kløver", "#6fbf73"),
    "groentsager": ("Grøntsager", "#e07a5f"),
    "kartofler": ("Kartofler", "#c49a6c"),
    "roer": ("Roer", "#b5527a"),
    "efterafgroede": ("Efterafgrøder", "#9ccc65"),
    "brak": ("Brak", "#bdbdbd"),
    "frugt_baer": ("Frugt og bær", "#d9534f"),
    "skov": ("Skov", "#2e7d32"),
    "natur": ("Natur og miljø", "#81c784"),
    "andet": ("Andet", "#90a4ae"),
}


def group_label(group: str | None) -> str:
    return CROP_GROUPS.get(group or "", ("", ""))[0]


def group_colour(group: str | None) -> str | None:
    return CROP_GROUPS[group][1] if group in CROP_GROUPS else None


def number(value, max_decimals: int = 2) -> str:
    """Danish number without needless decimals: 220, 1.980, 0,5, 2,25."""
    if value is None:
        return "–"
    text = f"{float(value):,.{max_decimals}f}"
    if "." in text:  # never strip the zeros of a whole number (1230 with 0 decimals)
        text = text.rstrip("0").rstrip(".")
    return text.replace(",", " ").replace(".", ",").replace(" ", ".")
