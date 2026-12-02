"""Read field polygons from an uploaded file: Shapefile (zipped), GeoJSON, GML or GeoPackage.

Returns plain features with attributes and a Shapely geometry in EPSG:25832. Knows nothing about
the database; the domain decides what to do with the features.
"""

import tempfile
import zipfile
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

import numpy as np
import pyogrio
from pyogrio import raw
from pyproj import CRS, Transformer
from shapely import from_wkb, make_valid
from shapely.geometry import MultiPolygon, Polygon
from shapely.geometry.base import BaseGeometry
from shapely.ops import transform

TARGET = CRS.from_epsg(25832)
MAX_UPLOAD_BYTES = 20 * 1024 * 1024
MAX_UNZIPPED_BYTES = 200 * 1024 * 1024
DATA_SUFFIXES = {".shp", ".geojson", ".json", ".gml", ".gpkg"}
# RFC 7946: GeoJSON without a "crs" member is WGS 84.
DEFAULT_CRS = {".geojson": 4326, ".json": 4326}


class GeoFileError(ValueError):
    pass


@dataclass
class Feature:
    index: int  # 1-based position in the file, for messages
    properties: dict
    geometry: MultiPolygon | None
    warnings: list[str] = field(default_factory=list)
    error: str | None = None


@dataclass
class GeoFile:
    filename: str
    crs_name: str
    fields: list[str]
    features: list[Feature]


def _safe_extract(data: bytes, target: Path) -> None:
    """Unzip, refusing paths outside the target and archives that unpack to something huge."""
    try:
        zf = zipfile.ZipFile(_bytes_file(data))
    except zipfile.BadZipFile as e:
        raise GeoFileError("Zip-filen kan ikke læses.") from e
    with zf:
        total = 0
        for info in zf.infolist():
            name = PurePosixPath(info.filename)
            if name.is_absolute() or ".." in name.parts or ":" in info.filename:
                raise GeoFileError(f"Zip-filen indeholder en ugyldig sti: {info.filename}")
            total += info.file_size
            if total > MAX_UNZIPPED_BYTES:
                raise GeoFileError("Zip-filen er for stor, når den pakkes ud.")
        zf.extractall(target)


def _bytes_file(data: bytes):
    import io

    return io.BytesIO(data)


def _find_dataset(folder: Path) -> Path:
    found = [p for p in folder.rglob("*") if p.suffix.lower() in DATA_SUFFIXES and p.is_file()]
    found = [p for p in found if not p.name.startswith(("._", "."))]  # macOS metadata
    if not found:
        raise GeoFileError(
            "Zip-filen indeholder ingen kortdata (.shp, .geojson, .gml eller .gpkg)."
        )
    if len(found) > 1:
        names = ", ".join(sorted(p.name for p in found))
        raise GeoFileError(f"Zip-filen indeholder flere kortfiler ({names}). Upload én ad gangen.")
    shp = found[0]
    if shp.suffix.lower() == ".shp":
        missing = [
            s
            for s in (".shx", ".dbf")
            if not shp.with_suffix(s).exists() and not shp.with_suffix(s.upper()).exists()
        ]
        if missing:
            raise GeoFileError(f"Shapefilen mangler {', '.join(missing)}-filen.")
    return shp


def _crs_of(meta: dict, path: Path) -> CRS:
    if meta.get("crs"):
        return CRS.from_user_input(meta["crs"])
    epsg = DEFAULT_CRS.get(path.suffix.lower())
    if epsg:
        return CRS.from_epsg(epsg)
    hint = " (.prj-filen mangler)" if path.suffix.lower() == ".shp" else ""
    raise GeoFileError(
        f"Filen siger ikke, hvilket koordinatsystem den bruger{hint}. Eksportér den igen med "
        "koordinatsystem, fx ETRS89 / UTM zone 32N (EPSG:25832)."
    )


def _as_multipolygon(geom: BaseGeometry) -> MultiPolygon | None:
    if isinstance(geom, Polygon):
        return MultiPolygon([geom])
    if isinstance(geom, MultiPolygon):
        return geom
    if hasattr(geom, "geoms"):  # a collection after make_valid: keep the polygon parts
        parts = []
        for g in geom.geoms:
            m = _as_multipolygon(g)
            if m is not None:
                parts.extend(m.geoms)
        return MultiPolygon(parts) if parts else None
    return None


def _clean(value):
    if isinstance(value, np.generic):
        value = value.item()
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return None
    return value if isinstance(value, (int, float, bool)) else str(value).strip()


def read(filename: str, data: bytes) -> GeoFile:
    """Parse an uploaded file. Problems with single features go on the feature, not raised."""
    if len(data) > MAX_UPLOAD_BYTES:
        raise GeoFileError("Filen er for stor (højst 20 MB).")
    suffix = Path(filename).suffix.lower()
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        if suffix == ".zip":
            _safe_extract(data, folder)
            path = _find_dataset(folder)
        elif suffix in DATA_SUFFIXES - {".shp"}:
            path = folder / f"upload{suffix}"
            path.write_bytes(data)
        elif suffix == ".shp":
            raise GeoFileError(
                "En shapefil består af flere filer. Pak .shp, .shx, .dbf og .prj i en zip."
            )
        else:
            raise GeoFileError(
                "Filtypen kendes ikke. Brug .zip (shapefil), .geojson, .gml eller .gpkg."
            )
        try:
            meta, _, wkb, field_data = raw.read(path)
        except pyogrio.errors.DataSourceError as e:
            raise GeoFileError("Filen kan ikke læses som kortdata.") from e
        source_crs = _crs_of(meta, path)
    to_target = Transformer.from_crs(source_crs, TARGET, always_xy=True).transform
    names = [str(n) for n in meta["fields"]]
    features = []
    for i in range(len(wkb)):
        props = {name: _clean(field_data[j][i]) for j, name in enumerate(names)}
        f = Feature(index=i + 1, properties=props, geometry=None)
        if wkb[i] is None:
            f.error = "har ingen geometri"
        else:
            geom = from_wkb(wkb[i])
            if not source_crs.equals(TARGET):
                geom = transform(to_target, geom)
            if not geom.is_valid:
                geom = make_valid(geom)
                f.warnings.append("geometrien var ugyldig (fx selvskærende) og er repareret")
            mp = _as_multipolygon(geom)
            if mp is None or mp.is_empty or mp.area < 1:
                f.error = "er ikke en flade (polygon)"
            else:
                f.geometry = mp
        features.append(f)
    if not features:
        raise GeoFileError("Filen indeholder ingen marker.")
    return GeoFile(filename=filename, crs_name=source_crs.name, fields=names, features=features)
