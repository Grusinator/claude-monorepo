"""Convert SGAV's PDF "Oversigt over afgrødekoder til Fællesskema <år>" to the app's CSV.

Run once a year when SGAV publishes a new list (pypdf is only needed here, not by the app):

    uv run --no-project --with pypdf python -I scripts/afgroedekoder_fra_pdf.py <pdf> \
        src/markregister/data/afgroedekoder-<år>.csv

Rows in the PDF: code, name, basic payment (ja/nej), farmland (ja/nej), category no., category,
rotation (ja/nej), grouped under section headings. Long names wrap onto several lines.
"""

import csv
import re
import sys

from pypdf import PdfReader

ROW = re.compile(r"^(\d+) (.+?) (ja|nej) (ja|nej) (\d+) (.+?) (ja|nej)$")

# SGAV section -> the app's crop group (used for colours and rotation rules).
SECTION_GROUP = {
    "Vårsæd til modenhed": "korn",
    "Vintersæd til modenhed": "korn",
    "Helsæd, vår": "korn",
    "Helsæd, vinter": "korn",
    "Oliefrø og Bælgsæd": "olie",  # pulses are picked out by name below
    "Hør og Hamp": "andet",
    "Frøgræs": "graes",
    "Kartofler": "kartofler",
    "Rodfrugter til fabrik": "roer",
    "Græs, permanent": "graes",
    "Græsmarksplanter, omdrift": "graes",
    "Kløver og lucerne i renbestand": "graes",
    "Andre foderafgrøder": "andet",
    "Grøntsager, friland": "groentsager",
    "Udyrkede arealer, vildtagre o.l.": "brak",
    "Arealer med tilsagn under miljøordningerne": "natur",
    "Særlige afgrødekoder i forbindelse med tilsagn eller miljøtiltag": "natur",
    "Medicinplanter": "andet",
    "Havefrø": "andet",
    "Småplanteproduktion og planteskoleplanter": "andet",
    "Frugt og bær": "frugt_baer",
    "Trækulturer": "skov",
    "Energiafgrøder og anden særlig produktion": "andet",
    "Øvrige afgrøder": "andet",
}
PULSES = re.compile(r"ært|bønne|lupin|linse|kikært|bælgsæd|soja", re.IGNORECASE)
HEADER = "Afgrødekode Afgrøde Grundbetaling"

FIELDS = [
    "kode",
    "navn",
    "gruppe",
    "sektion",
    "kategori",
    "omdrift",
    "grundbetaling",
    "landbrugsareal",
]


def group_for(section: str, name: str) -> str:
    group = SECTION_GROUP[section]
    if section == "Oliefrø og Bælgsæd" and PULSES.search(name):
        return "baelgsaed"
    if section == "Andre foderafgrøder":
        if "roe" in name.lower():
            return "roer"
        if "majs" in name.lower():
            return "korn"
    return group


def parse(text: str) -> list[dict]:
    rows, section, buffer = [], None, ""
    for raw in text.splitlines():
        line = " ".join(raw.split())
        if not line or line.startswith(HEADER):
            continue
        if not buffer and not line[0].isdigit():
            if line not in SECTION_GROUP:
                raise ValueError(f"Unknown section heading: {line!r}")
            section = line
            continue
        buffer = f"{buffer} {line}".strip()
        m = ROW.match(buffer)
        if m:
            kode, navn, grund, landbrug, _kat_nr, kategori, omdrift = m.groups()
            rows.append(
                {
                    "kode": int(kode),
                    "navn": navn,
                    "gruppe": group_for(section, navn),
                    "sektion": section,
                    "kategori": kategori,
                    "omdrift": omdrift,
                    "grundbetaling": grund,
                    "landbrugsareal": landbrug,
                }
            )
            buffer = ""
    if buffer:
        raise ValueError(f"Unfinished row at the end: {buffer!r}")
    # SGAV's own list can contain a code twice (2026: 319). Keep the first, and say so.
    unique: dict[int, dict] = {}
    for r in rows:
        if r["kode"] in unique:
            print(
                f"Warning: code {r['kode']} appears twice; keeping {unique[r['kode']]['navn']!r}, "
                f"skipping {r['navn']!r}",
                file=sys.stderr,
            )
            continue
        unique[r["kode"]] = r
    return list(unique.values())


def main() -> None:
    pdf, out = sys.argv[1], sys.argv[2]
    text = "\n".join(page.extract_text() for page in PdfReader(pdf).pages)
    rows = parse(text)
    with open(out, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, delimiter=";")
        w.writeheader()
        w.writerows(sorted(rows, key=lambda r: r["kode"]))
    print(f"{len(rows)} crop codes -> {out}")


if __name__ == "__main__":
    main()
