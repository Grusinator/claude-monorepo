"""What happens on a strip: its name (T1.10) and its crop for the year (T2.1)."""

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister.models import Afgroede, Afgroedevalg, Dyrkningsomraade, Mark, MarkVersion

# Suggestions for catch crops (efterafgrøder) until SGAV's own list is imported.
CATCH_CROP_SUGGESTIONS = (
    "Olieræddike",
    "Gul sennep",
    "Vinterrug",
    "Rug",
    "Vinterbyg",
    "Havre",
    "Græs (udlæg)",
    "Kløvergræs (udlæg)",
    "Honningurt",
    "Cikorie",
    "Vinterraps",
    "Blanding",
)


class StripError(ValueError):
    pass


def part_of_field(
    db: Session, mark_id: int, part_id: int
) -> tuple[Dyrkningsomraade, MarkVersion, Mark]:
    row = db.execute(
        select(Dyrkningsomraade, MarkVersion, Mark)
        .join(MarkVersion, Dyrkningsomraade.mark_version_id == MarkVersion.id)
        .join(Mark, MarkVersion.mark_id == Mark.id)
        .where(Dyrkningsomraade.id == part_id, Mark.id == mark_id)
    ).first()
    if row is None:
        raise LookupError("Striben findes ikke i den mark.")
    return row[0], row[1], row[2]


def rename(db: Session, part: Dyrkningsomraade, new_name: str) -> tuple[str, str]:
    name = " ".join((new_name or "").split())
    if not name:
        raise StripError("Navnet må ikke være tomt.")
    if len(name) > 50:
        raise StripError("Navnet må højst være 50 tegn.")
    clash = db.scalar(
        select(Dyrkningsomraade.id).where(
            Dyrkningsomraade.mark_version_id == part.mark_version_id,
            Dyrkningsomraade.navn == name,
            Dyrkningsomraade.id != part.id,
        )
    )
    if clash:
        raise StripError(f"Der er allerede et område, der hedder {name}.")
    old, part.navn = part.navn, name
    db.flush()
    return old, name


@dataclass
class CropInput:
    kode: int | None
    sort: str | None = None
    efterafgroede: str | None = None
    raekkeafstand_cm: int | None = None


def parse_crop_form(kode: str, sort: str, efterafgroede: str, raekkeafstand: str) -> CropInput:
    def text(v, limit, label):
        v = " ".join((v or "").split()) or None
        if v and len(v) > limit:
            raise StripError(f"{label} må højst være {limit} tegn.")
        return v

    k = int(kode) if (kode or "").strip().isdigit() else None
    if (kode or "").strip() and k is None:
        raise StripError("Vælg en afgrøde fra listen.")
    spacing = None
    if (raekkeafstand or "").strip():
        try:
            spacing = int(raekkeafstand)
        except ValueError as e:
            raise StripError("Rækkeafstand skal være et helt antal cm.") from e
        if not 5 <= spacing <= 300:
            raise StripError("Rækkeafstand skal være mellem 5 og 300 cm.")
    return CropInput(k, text(sort, 100, "Sort"), text(efterafgroede, 100, "Efterafgrøde"), spacing)


def crop_dict(choice: Afgroedevalg | None) -> dict | None:
    if choice is None:
        return None
    return {
        "kode": choice.hovedafgroede_kode,
        "sort": choice.sort,
        "efterafgroede": choice.efterafgroede,
        "raekkeafstand_cm": choice.raekkeafstand_cm,
    }


def set_crop(
    db: Session, part: Dyrkningsomraade, crop: CropInput
) -> tuple[dict | None, dict | None]:
    """Set, change or (kode None) remove the strip's crop. Returns (before, after) for audit."""
    choice = db.scalar(select(Afgroedevalg).where(Afgroedevalg.omraade_id == part.id))
    before = crop_dict(choice)
    if crop.kode is None:
        if choice is not None:
            db.delete(choice)
            db.flush()
        return before, None
    if db.get(Afgroede, crop.kode) is None:
        raise StripError(f"Afgrødekode {crop.kode} findes ikke.")
    if choice is None:
        choice = Afgroedevalg(omraade_id=part.id, hovedafgroede_kode=crop.kode)
        db.add(choice)
    choice.hovedafgroede_kode = crop.kode
    choice.sort = crop.sort
    choice.efterafgroede = crop.efterafgroede
    choice.raekkeafstand_cm = crop.raekkeafstand_cm
    db.flush()
    return before, crop_dict(choice)


def crops_for_picker(db: Session) -> tuple[list[Afgroede], dict[str, list[Afgroede]]]:
    """Crops this farm has used first, then all crops grouped."""
    used_codes = set(db.scalars(select(Afgroedevalg.hovedafgroede_kode).distinct()))
    all_crops = db.scalars(select(Afgroede).order_by(Afgroede.navn)).all()
    used = [c for c in all_crops if c.kode in used_codes]
    groups: dict[str, list[Afgroede]] = {}
    for c in all_crops:
        groups.setdefault(c.gruppe, []).append(c)
    return used, groups
