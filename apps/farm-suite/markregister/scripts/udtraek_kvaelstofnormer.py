# ruff: noqa: E501  (a one-off extraction script: long paths and the source line read better unwrapped)
"""Turn the text of Bilag 1, Tabel 1 of gødskningsbekendtgørelsen (Lovtidende) into a CSV (V9).

The text comes from the official PDF (pypdf's extract_text, installed separately: it is not a
dependency of the app). One row per crop code: forfrugtsværdi, whether the preceding crop's value is
deducted, (yield, norm) for each soil column, yield corrections and phosphorus. Rows whose text
breaks over lines are skipped and listed, so they can be checked or added by hand.

    python scripts/udtraek_kvaelstofnormer.py goedskning.txt src/markregister/data/kvaelstofnormer_2026_27.csv
"""

import csv
import re
import sys

COLUMNS = ["uvandet_grovsand", "uvandet_finsand", "vandet_sand", "sandblandet_ler", "ler", "humus"]
ROW = re.compile(r"^(\d+)(\D.*?)(?:\d+(?:\+\d+)*)?\s+(-?\d+)\s+(Ja|Nej)\s+(.+)$")


def number(t: str) -> str:
    return t.replace(".", "").replace(",", ".")


def parse(text: str):
    start = text.index("Bilag 1, Tabel 1: Normer til landbrugsafgrøder")
    end = text.index("Noter til Bilag 1, Tabel 1.")
    rows, skipped = [], []
    for line in text[start:end].splitlines():
        m = ROW.match(line.strip())
        if not m:
            continue
        kode, navn, forfrugt, indregn, rest = m.groups()
        tokens = rest.split()
        values, alts = [], {}  # alts: index in values -> the yield in parentheses after it
        for t in tokens:
            if t.startswith("("):
                alts[len(values) - 1] = number(t.strip("()"))
            else:
                values.append(number(t))
        if len(values) == 15:  # (yield, norm) x 6, two corrections, phosphorus
            yields, norms = values[0:12:2], values[1:12:2]
        elif len(values) == 9:  # no yields given
            yields, norms = [""] * 6, values[:6]
        elif len(values) == 6 and all(v == "0" for v in values[:3]):  # e.g. legume mixes: all 0
            yields, norms = [""] * 6, ["0"] * 6
            values = ["0"] * 6 + values[-3:]
        else:
            skipped.append(line.strip())
            continue
        rows.append({
            "kode": kode, "navn": navn.strip().rstrip(",").strip(), "forfrugtsvaerdi": forfrugt,
            "indregn_forfrugt": indregn == "Ja",
            **{f"norm_{c}": n for c, n in zip(COLUMNS, norms, strict=True)},
            **{f"udbytte_{c}": y for c, y in zip(COLUMNS, yields, strict=True)},
            # the yield norm "in parentheses": when the preceding crop is not cereal (note 2)
            **{f"udbytte_ikke_korn_{c}": alts.get(2 * i, "") for i, c in enumerate(COLUMNS)},
            "korr_salg": values[-3], "korr_opfodring": values[-2], "fosfor": values[-1],
        })  # fmt: skip
    return rows, skipped


if __name__ == "__main__":
    rows, skipped = parse(open(sys.argv[1], encoding="utf-8").read())
    with open(sys.argv[2], "w", encoding="utf-8", newline="") as f:
        f.write("# Gødskningsbekendtgørelsen 2026/27 (BEK nr. 654 af 8. juli 2026), Bilag 1, Tabel 1. "
                "Kilde: https://www.lovtidende.dk/api/pdf/256982\n")  # fmt: skip
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"{len(rows)} afgrøder; {len(skipped)} linjer sprunget over:")
    for s in skipped:
        print("  ", s)
