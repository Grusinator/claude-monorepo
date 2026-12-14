"""Build small field files in memory for the import tests (no binary files in git)."""

import io
import json
import tempfile
import zipfile
from pathlib import Path

import numpy as np
from pyogrio import raw
from pyproj import Transformer
from shapely import box, to_wkb
from shapely.geometry import LineString, MultiPolygon, Polygon, mapping
from shapely.ops import transform

X0, Y0 = 530_000, 6_120_000  # Southern Jutland, EPSG:25832


def rect(x, y, w, h) -> Polygon:
    return box(X0 + x, Y0 + y, X0 + x + w, Y0 + y + h)


def three_fields():
    """(marknr, name, polygon): 10 ha, 6 ha and 2.5 ha."""
    return [
        ("1", "Bakken", rect(0, 0, 100, 1000)),
        ("2", "Engen", rect(200, 0, 200, 300)),
        ("10", "Kæret", rect(500, 0, 50, 500)),
    ]


def shapefile_zip(fields=None, with_prj=True, crs="EPSG:25832") -> bytes:
    fields = fields if fields is not None else three_fields()
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "marker.shp"
        geoms = np.array([to_wkb(MultiPolygon([g])) for _, _, g in fields], dtype=object)
        raw.write(
            path,
            geoms,
            [
                np.array([f[0] for f in fields], dtype=object),
                np.array([f[1] for f in fields], dtype=object),
            ],
            ["MARKNR", "MARKNAVN"],
            geometry_type="MultiPolygon",
            crs=crs,
            encoding="UTF-8",
        )
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            for p in Path(tmp).iterdir():
                if p.suffix == ".prj" and not with_prj:
                    continue
                zf.write(p, f"Markkort/{p.name}")
        return buf.getvalue()


def to_wgs84(geom):
    return transform(Transformer.from_crs(25832, 4326, always_xy=True).transform, geom)


def geojson(features) -> bytes:
    """features: (properties, shapely geometry in EPSG:25832). Written in WGS 84 per RFC 7946."""
    fc = {
        "type": "FeatureCollection",
        "features": [
            {"type": "Feature", "properties": props, "geometry": mapping(to_wgs84(g))}
            for props, g in features
        ],
    }
    return json.dumps(fc).encode()


BOWTIE = Polygon([(X0, Y0), (X0 + 100, Y0 + 100), (X0 + 100, Y0), (X0, Y0 + 100)])
LINE = LineString([(X0, Y0), (X0 + 100, Y0 + 100)])


def zip_with(names: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, data in names.items():
            zf.writestr(name, data)
    return buf.getvalue()
