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
