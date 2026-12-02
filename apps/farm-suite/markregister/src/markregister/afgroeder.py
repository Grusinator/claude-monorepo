"""Import of crop codes from CSV (the format made by scripts/afgroedekoder_fra_pdf.py)."""

import csv
import io
from dataclasses import dataclass
from importlib import resources
from pathlib import Path

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from markregister.models import CROP_GROUPS, Afgroede

BUNDLED = "afgroedekoder-2026.csv"
BUNDLED_SOURCE = "SGAV 2026"
REQUIRED = ("kode", "navn", "gruppe")
YES_NO = {"ja": True, "nej": False, "": None}


class CropImportError(ValueError):
    """A problem in the file, with the line number it was found on."""


@dataclass
class ImportResult:
    rows: int
    created: int
    updated: int


def bundled_csv() -> str:
    return resources.files("markregister.data").joinpath(BUNDLED).read_text(encoding="utf-8")


def parse(text: str, kilde: str | None = None) -> list[dict]:
    """Validate every line first; raise with all problems, so nothing is half imported."""
    reader = csv.DictReader(io.StringIO(text.lstrip("﻿")), delimiter=";")
    missing = [c for c in REQUIRED if c not in (reader.fieldnames or [])]
    if missing:
        raise CropImportError(f"Linje 1: mangler kolonne(r): {', '.join(missing)}")
    rows, problems, seen = [], [], {}
    for line_no, r in enumerate(reader, start=2):
        kode_txt, navn, gruppe = (r.get(c, "").strip() for c in REQUIRED)
        if not kode_txt.isdigit():
            problems.append(f"Linje {line_no}: kode mangler eller er ikke et tal ({kode_txt!r})")
            continue
        kode = int(kode_txt)
        if not navn:
            problems.append(f"Linje {line_no}: kode {kode} mangler navn")
        if gruppe not in CROP_GROUPS:
            problems.append(f"Linje {line_no}: ukendt gruppe {gruppe!r} for kode {kode}")
        if kode in seen:
            problems.append(f"Linje {line_no}: kode {kode} findes allerede på linje {seen[kode]}")
        seen[kode] = line_no
        flags = {}
        for col in ("omdrift", "grundbetaling", "landbrugsareal"):
            value = (r.get(col) or "").strip().lower()
            if value not in YES_NO:
                problems.append(f"Linje {line_no}: {col} skal være ja/nej, ikke {value!r}")
            flags[col] = YES_NO.get(value)
        rows.append(
            {
                "kode": kode,
                "navn": navn,
                "gruppe": gruppe,
                "sektion": (r.get("sektion") or "").strip() or None,
                "kategori": (r.get("kategori") or "").strip() or None,
                "kilde": kilde,
                **flags,
            }
        )
    if problems:
        raise CropImportError("\n".join(problems))
    return rows


def import_crops(db: Session, text: str, kilde: str | None = None) -> ImportResult:
    """Upsert crop codes by code. Codes not in the file are left alone (they may be in use)."""
    rows = parse(text, kilde)
    existing = set(db.scalars(Afgroede.__table__.select().with_only_columns(Afgroede.kode)))
    if rows:
        stmt = insert(Afgroede).values(rows)
        update = {c: stmt.excluded[c] for c in rows[0] if c != "kode"}
        db.execute(stmt.on_conflict_do_update(index_elements=["kode"], set_=update))
    created = sum(1 for r in rows if r["kode"] not in existing)
    return ImportResult(rows=len(rows), created=created, updated=len(rows) - created)


def import_file(db: Session, path: Path | None) -> ImportResult:
    if path is None:
        return import_crops(db, bundled_csv(), kilde=BUNDLED_SOURCE)
    return import_crops(db, path.read_text(encoding="utf-8"), kilde=path.stem[:50])
