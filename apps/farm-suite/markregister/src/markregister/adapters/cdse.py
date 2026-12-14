"""Copernicus Data Space (CDSE) through openEO: Sentinel-2 bands and Sentinel-1 radar for a cluster
of fields (V7).

One batch job per cluster and source. Only the fields' polygons (WGS84) leave the farm, never names.
The result is one GeoTIFF per day, put onto the cluster's own 10 m grid in EPSG:25832 here, so every
day lines up pixel for pixel. The app's own code (satellit.py) works on plain numpy arrays and never
sees openEO; the tests give it a fake with the same two methods.
"""

from __future__ import annotations

import re
import tempfile
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

import numpy as np
from pyproj import Transformer
from shapely.geometry import mapping
from shapely.ops import transform

URL = "https://openeo.dataspace.copernicus.eu"
S2_BANDS = ("B02", "B03", "B04", "B05", "B08", "B11", "SCL")  # blue, green for colour (V7b)
DAY = re.compile(r"(\d{4})-?(\d{2})-?(\d{2})")


class CdseError(Exception):
    """Copernicus could not deliver; the message is for the user (Danish)."""


class AuthError(CdseError):
    pass


class QuotaError(CdseError):
    pass


class ServiceError(CdseError):
    pass


@dataclass
class S2Scene:
    dato: date
    bands: dict[str, np.ndarray]  # B02 ... B11 as reflectance (0-1), SCL as classes


@dataclass
class S1Scene:
    dato: date
    vh: np.ndarray  # backscatter, linear
    vv: np.ndarray


def translate(e: Exception) -> CdseError:
    """openEO's and the network's errors as ours, with a message the user can act on."""
    if isinstance(e, CdseError):
        return e
    import requests
    from openeo.rest import OpenEoApiError

    if isinstance(e, OpenEoApiError):
        status = e.http_status_code
        if status in (401, 403):
            return AuthError(
                "Copernicus afviste nøglerne (MARKREGISTER_CDSE_CLIENT_ID/SECRET). "
                "Tjek dem, eller lav en ny OAuth-klient."
            )
        if status in (402, 429):
            return QuotaError(
                "Copernicus' gratis kvote er brugt for nu (credits eller for mange kald). "
                "Det hentede er gemt; resten hentes næste gang."
            )
        return ServiceError(f"Copernicus svarede {status}: {e.message}")
    if isinstance(e, requests.RequestException):
        return ServiceError(f"Copernicus kunne ikke nås ({type(e).__name__}). Prøv igen senere.")
    return ServiceError(f"Copernicus-jobbet fejlede: {e}")


class Cdse:
    def __init__(self, client_id: str, client_secret: str, url: str = URL):
        self._id, self._secret, self._url = client_id, client_secret, url
        self._con = None
        self.credits = 0.0

    def _connection(self):
        if self._con is None:
            import openeo

            try:
                con = openeo.connect(self._url)
                con.authenticate_oidc_client_credentials(
                    client_id=self._id, client_secret=self._secret
                )
            except Exception as e:
                err = translate(e)
                if isinstance(err, ServiceError) and "invalid_client" in str(e):
                    err = AuthError("Copernicus kender ikke OAuth-klienten. Tjek nøglerne i .env.")
                raise err from e
            self._con = con
        return self._con

    def _cube(self, collection, grid, geoms, start, end, bands):
        con = self._connection()
        extent = {
            "west": grid.x0, "south": grid.y0 - 10 * grid.h, "east": grid.x0 + 10 * grid.w,
            "north": grid.y0, "crs": 25832,
        }  # fmt: skip
        cube = con.load_collection(
            collection,
            spatial_extent=extent,
            temporal_extent=[start.isoformat(), (end + timedelta(days=1)).isoformat()],
            bands=list(bands),
        )
        return cube, _polygons(geoms)

    def _run(self, cube, title) -> list[tuple[date, Path]]:
        """A batch job, waited for; its GeoTIFFs (one per day) in a temporary folder."""
        tmp = Path(tempfile.mkdtemp(prefix="markregister-cdse-"))
        try:
            job = cube.create_job(title=title, out_format="GTiff")
            job.start_and_wait(print=lambda *a, **k: None)
            try:
                costs = job.describe().get("costs")
                self.credits += float(costs or 0)
            except Exception:
                pass
            files = job.get_results().download_files(tmp)
        except Exception as e:
            raise translate(e) from e
        out = []
        for f in files:
            m = DAY.search(Path(f).name)
            if Path(f).suffix.lower() in (".tif", ".tiff") and m:
                out.append((date(int(m[1]), int(m[2]), int(m[3])), Path(f)))
        return sorted(out)

    def fetch_s2(self, grid, geoms, start: date, end: date) -> list[S2Scene]:
        cube, polys = self._cube("SENTINEL2_L2A", grid, geoms, start, end, S2_BANDS)
        cube = cube.resample_spatial(resolution=10, projection=25832, method="near")
        cube = cube.mask_polygon(polys)
        scenes = []
        for d, path in self._run(cube, "markregister S2"):
            arr = _on_grid(path, grid)
            bands = {b: arr[i] / 10_000 for i, b in enumerate(S2_BANDS[:-1])}
            bands["SCL"] = np.nan_to_num(arr[-1], nan=0).astype(np.int16)
            scenes.append(S2Scene(dato=d, bands=bands))
        return scenes

    def fetch_s1(self, grid, geoms, start: date, end: date) -> list[S1Scene]:
        cube, polys = self._cube("SENTINEL1_GRD", grid, geoms, start, end, ("VH", "VV"))
        cube = cube.sar_backscatter(coefficient="sigma0-ellipsoid")
        cube = cube.resample_spatial(resolution=10, projection=25832, method="bilinear")
        cube = cube.mask_polygon(polys)
        return [
            S1Scene(dato=d, vh=arr[0], vv=arr[1])
            for d, arr in ((d, _on_grid(p, grid)) for d, p in self._run(cube, "markregister S1"))
        ]


def _polygons(geoms) -> dict:
    to_wgs = Transformer.from_crs(25832, 4326, always_xy=True).transform
    return {
        "type": "FeatureCollection",
        "features": [
            {"type": "Feature", "properties": {}, "geometry": mapping(transform(to_wgs, g))}
            for g in geoms
        ],
    }


def _on_grid(path: Path, grid) -> np.ndarray:
    """The file's bands as floats on our grid (NaN where the file has nothing)."""
    import rasterio

    with rasterio.open(path) as src:
        data = src.read().astype(np.float64)
        if src.nodata is not None:
            data[data == src.nodata] = np.nan
        t = src.transform
        col0 = int(round((t.c - grid.x0) / 10))
        row0 = int(round((grid.y0 - t.f) / 10))
    out = np.full((data.shape[0], grid.h, grid.w), np.nan)
    r0, c0 = max(row0, 0), max(col0, 0)
    r1, c1 = min(row0 + data.shape[1], grid.h), min(col0 + data.shape[2], grid.w)
    if r1 > r0 and c1 > c0:
        out[:, r0:r1, c0:c1] = data[:, r0 - row0 : r1 - row0, c0 - col0 : c1 - col0]
    return out
