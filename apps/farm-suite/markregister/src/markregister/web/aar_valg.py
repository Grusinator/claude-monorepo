"""The field year (markår) chosen in the menu (U5): one choice, remembered in a cookie, used by
every page that shows a season. A year in the address (?aar=, ?saeson=) wins, for links."""

from typing import Annotated

from fastapi import APIRouter, Form, Request
from fastapi.responses import RedirectResponse

from markregister import auth

COOKIE = "__Host-markaar"
router = APIRouter()


def from_cookie(request: Request) -> int | None:
    try:
        v = int(request.cookies.get(COOKIE, ""))
    except ValueError:
        return None
    return v if 2000 <= v <= 2100 else None


def pick(request: Request, years: list[int], fallback: int | None) -> int | None:
    """The chosen year when the page has it (or has no years yet), else the page's own default."""
    chosen = from_cookie(request)
    if chosen is not None and (not years or chosen in years):
        return chosen
    return fallback


@router.post("/markaar")
def choose(
    request: Request,
    aar: Annotated[int, Form()],
    tilbage: Annotated[str, Form()] = "/bedrift",
):
    """Remember the year and go back to the page (without a year in its address)."""
    back = tilbage if tilbage.startswith("/") and not tilbage.startswith("//") else "/bedrift"
    resp = RedirectResponse(back, status_code=303)
    if 2000 <= aar <= 2100:
        auth.set_cookie(resp, COOKIE, str(aar), max_age=365 * 86400)
    return resp
