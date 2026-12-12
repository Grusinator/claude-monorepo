"""Danmarks Statistik's StatBank API (open, no key): average yields per crop, area and year.

HST77 has 2006-2024, HST88 2025 on; both give "Gennemsnitsudbytte (hkg pr. hektar)".
"""

import csv
import io

import httpx

API = "https://api.statbank.dk/v1"
TABLES = ("HST77", "HST88")
MEASURE = "Gennemsnitsudbytte"


class DstError(RuntimeError):
    pass


def client() -> httpx.Client:
    return httpx.Client(timeout=90, headers={"User-Agent": "markregister"})


def areas(http: httpx.Client | None = None) -> list[str]:
    """The areas the yields are given for ("Hele landet", regions, parts of the country)."""
    http = http or client()
    r = http.post(f"{API}/tableinfo", json={"table": TABLES[0], "lang": "da"})
    if r.status_code != 200:
        raise DstError(f"Danmarks Statistik svarer {r.status_code}")
    var = next(v for v in r.json()["variables"] if _is_area(v))
    return [x["text"] for x in var["values"]]


def _is_area(variable: dict) -> bool:
    """The area variable is called OMRÅDE in HST77 and LANDSDEL in HST88: known by its values."""
    return any(x["text"] == "Hele landet" for x in variable["values"])


def yields(area: str, http: httpx.Client | None = None) -> list[tuple[str, str, int, float]]:
    """(table, crop, year, hkg per ha) for every crop and year in the area."""
    http = http or client()
    out = []
    for table in TABLES:
        info = http.post(f"{API}/tableinfo", json={"table": table, "lang": "da"})
        if info.status_code != 200:
            raise DstError(f"Danmarks Statistik svarer {info.status_code}")
        variables = info.json()["variables"]
        sel = []
        for v in variables:
            texts = {x["text"]: x["id"] for x in v["values"]}
            if _is_area(v):
                if area not in texts:
                    raise DstError(f"Området '{area}' findes ikke i {table}.")
                sel.append({"code": v["id"], "values": [texts[area]]})
            elif any(t.startswith(MEASURE) for t in texts):
                sel.append(
                    {
                        "code": v["id"],
                        "values": [i for t, i in texts.items() if t.startswith(MEASURE)],
                    }
                )
            else:
                sel.append({"code": v["id"], "values": ["*"]})
        r = http.post(
            f"{API}/data", json={"table": table, "format": "CSV", "lang": "da", "variables": sel}
        )
        if r.status_code != 200:
            raise DstError(f"Danmarks Statistik svarer {r.status_code}")
        reader = csv.reader(io.StringIO(r.content.decode("utf-8-sig")), delimiter=";")
        head = next(reader)
        crop_i = next(i for i, h in enumerate(head) if h.upper().startswith("AFGR"))
        year_i = next(i for i, h in enumerate(head) if h.upper() == "TID")
        for row in reader:
            value = row[-1].strip().replace(",", ".")
            if not value or value in ("..", "-"):
                continue
            out.append((table, row[crop_i], int(row[year_i][:4]), float(value)))
    return out


PRICE_TABLE = "LPRIS11"  # monthly sales prices, conventional and organic, 2025 on
FORMS = {"konventionel": "konv", "økologisk": "oeko"}


def crop_prices(http: httpx.Client | None = None) -> list[tuple[str, str, str, float]]:
    """(product, form konv/oeko, month YYYY-MM, kr per 100 kg) for the crops in LPRIS11."""
    http = http or client()
    info = http.post(f"{API}/tableinfo", json={"table": PRICE_TABLE, "lang": "da"})
    if info.status_code != 200:
        raise DstError(f"Danmarks Statistik svarer {info.status_code}")
    sel = []
    for v in info.json()["variables"]:
        if v["id"] == "PRODUKT":
            ids = [x["id"] for x in v["values"] if _product(x["text"])]
            sel.append({"code": v["id"], "values": ids})
        elif v["id"] == "ENHED":
            sel.append({"code": v["id"], "values": ["320"]})  # current prices
        else:
            sel.append({"code": v["id"], "values": ["*"]})
    r = http.post(
        f"{API}/data",
        json={"table": PRICE_TABLE, "format": "CSV", "lang": "da", "variables": sel},
    )
    if r.status_code != 200:
        raise DstError(f"Danmarks Statistik svarer {r.status_code}")
    reader = csv.reader(io.StringIO(r.content.decode("utf-8-sig")), delimiter=";")
    head = [h.upper() for h in next(reader)]
    prod_i, time_i = head.index("PRODUKT"), head.index("TID")
    out = []
    for row in reader:
        value = row[-1].strip().replace(",", ".")
        parsed = _product(row[prod_i])
        if not parsed or not value or value in ("..", "-"):
            continue
        month = row[time_i]  # 2026M09
        out.append((*parsed, f"{month[:4]}-{month[5:7]}", float(value)))
    return out


def _product(text: str) -> tuple[str, str] | None:
    """'Hvede, konventionel' -> ('Hvede', 'konv'); crops only, not the combined series."""
    name, _, form = text.rpartition(", ")
    if form not in FORMS or "(" in name or "notering" in name or "slagtede" in name:
        return None
    if name.split(",")[0] in ("Slagtesvin", "Slagtesøer", "Mælk", "Ungtyre", "Oksekød"):
        return None
    return name, FORMS[form]
