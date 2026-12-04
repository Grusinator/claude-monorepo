# ruff: noqa: E501  (a check script: long lines of URLs and parameters read better unwrapped)
"""V0: try every data source for knowledge and decision support from code, around a point.

Prints what each source answers (status, format, what is in it) and saves small sample answers in
tests/fixtures/viden/ for the adapters' tests. Run again when a source changes:

    uv run python scripts/tjek_videnskilder.py            # around the farm's fields (from the database)
    uv run python scripts/tjek_videnskilder.py 9.10 55.83 # around a point (lon lat)

The Datafordeler key is read from the settings and never printed.
"""

import json
import sys
from pathlib import Path

import httpx
from pyproj import Transformer

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from markregister.config import get_settings  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "viden"
SGAV = "https://geodata.fvm.dk/geoserver/wfs"
UA = {"User-Agent": "markregister (farm field register; data source check)"}


def point() -> tuple[float, float]:
    if len(sys.argv) == 3:
        return float(sys.argv[1]), float(sys.argv[2])
    from sqlalchemy import func, select
    from sqlalchemy.orm import Session

    from markregister.db import get_engine
    from markregister.models import MarkVersion

    with Session(get_engine()) as db:
        c = db.scalar(
            select(
                func.ST_AsText(
                    func.ST_Transform(func.ST_Centroid(func.ST_Collect(MarkVersion.geometri)), 4326)
                )
            )
        )
    lon, lat = c.removeprefix("POINT(").removesuffix(")").split()
    return float(lon), float(lat)


def save(name: str, text: str, limit: int = 60_000) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / name).write_text(text[:limit], encoding="utf-8")


def show(name: str, ok: bool, note: str) -> None:
    print(f"{'OK  ' if ok else 'NEJ '} {name}: {note}")


def get(client: httpx.Client, url: str, **params) -> httpx.Response:
    return client.get(url, params=params, timeout=40, headers=UA, follow_redirects=True)


def sgav_layers(client: httpx.Client) -> list[str]:
    r = get(client, SGAV, service="WFS", version="2.0.0", request="GetCapabilities")
    import re

    if "Maintenance" in r.text[:500]:
        raise RuntimeError("SGAV's GeoServer er nede til vedligeholdelse; prøv igen senere")
    return re.findall(r"<(?:\w+:)?Name>([^<]+)</(?:\w+:)?Name>", r.text)


def sgav_features(client, layer: str, bbox: tuple, n: int = 50) -> dict:
    r = get(client, SGAV, service="WFS", version="2.0.0", request="GetFeature", typeNames=layer,
            outputFormat="application/json", count=n, bbox=",".join(f"{v:.0f}" for v in bbox) + ",EPSG:25832")  # fmt: skip
    r.raise_for_status()
    try:
        return r.json()
    except json.JSONDecodeError:
        return json.loads(r.content.decode("cp1252"))


def main() -> None:
    lon, lat = point()
    x, y = Transformer.from_crs(4326, 25832, always_xy=True).transform(lon, lat)
    bbox = (x - 700, y - 700, x + 700, y + 700)
    print(f"Punkt {lon:.4f} {lat:.4f} (EPSG:25832 {x:.0f} {y:.0f}), felt ±700 m\n")
    key = get_settings().datafordeler_api_key
    with httpx.Client() as client:
        # --- SGAV: everything on the open GeoServer ---
        try:
            names = sgav_layers(client)
            wanted = [n for n in names if any(w in n.lower() for w in (
                "jordbund", "lavbund", "udled", "oversv", "kystvand", "retention", "drae", "okolog",
                "bio", "ekstensiv", "kulstof", "humus", "tekstur", "hoejde", "terraen", "erosion", "naerings"))]  # fmt: skip
            save("sgav_lag.json", json.dumps(sorted(names), ensure_ascii=False, indent=0))
            show(
                "SGAV GeoServer", True, f"{len(names)} lag; relevante: " + ", ".join(sorted(wanted))
            )
        except Exception as e:  # noqa: BLE001
            show("SGAV GeoServer", False, repr(e))
            wanted = []
        for layer in sorted(wanted):
            try:
                fc = sgav_features(client, layer, bbox)
                feats = fc.get("features", [])
                props = sorted(feats[0]["properties"]) if feats else []
                if feats:
                    save(
                        f"sgav_{layer.replace(':', '_')}.json",
                        json.dumps({**fc, "features": feats[:5]}, ensure_ascii=False),
                    )
                show(
                    f"  {layer}",
                    True,
                    f"{len(feats)} flader ved gården; felter: {', '.join(props)[:300]}",
                )
            except Exception as e:  # noqa: BLE001
                show(f"  {layer}", False, repr(e)[:200])

        # --- Datafordeler: Danmarks Højdemodel (terræn) ---
        if key:
            for name, url in (
                ("DHM terræn (WCS)", "https://wcs.datafordeler.dk/DHMNedboer/dhm_wcs/1.0.0/WCS"),
                ("DHM kort (WMS)", "https://wms.datafordeler.dk/DHMNedboer/dhm/1.0.0/WMS"),
            ):
                try:
                    svc = "WCS" if "WCS" in url else "WMS"
                    r = get(client, url, service=svc, request="GetCapabilities", apikey=key)
                    ok = r.status_code == 200 and "Capabilities" in r.text[:2000]
                    import re

                    layers = re.findall(
                        r"<(?:\w+:)?(?:Name|Identifier|CoverageId)>([^<]+)<", r.text
                    )[:15]
                    show(
                        name,
                        ok,
                        f"HTTP {r.status_code}; "
                        + (", ".join(layers) if ok else r.text[:150].replace("\n", " ")),
                    )
                    if ok:
                        save(
                            f"datafordeler_{svc.lower()}_{name.split()[1].replace('æ', 'ae')}.xml",
                            r.text.replace(key, "APIKEY"),
                            20_000,
                        )
                except Exception as e:  # noqa: BLE001
                    show(name, False, repr(e)[:200])
        else:
            show("Datafordeler DHM", False, "ingen API-nøgle i .env")

        # --- DMI: observations, climate grid, forecast (no key according to DMI) ---
        dmi = "https://opendataapi.dmi.dk"
        tests = [
            ("DMI observationer (stationer i nærheden)", f"{dmi}/v2/metObs/collections/station/items",
             {"bbox": f"{lon - 0.3},{lat - 0.2},{lon + 0.3},{lat + 0.2}", "limit": 20}),
            ("DMI klimadata (stationer, døgn)", f"{dmi}/v2/climateData/collections/stationValue/items",
             {"bbox": f"{lon - 0.3},{lat - 0.2},{lon + 0.3},{lat + 0.2}", "timeResolution": "day",
              "parameterId": "acc_precip", "datetime": "2026-04-01T00:00:00Z/2026-04-10T00:00:00Z", "limit": 50}),
            ("DMI prognose (EDR, punkt)", f"{dmi}/v1/forecastedr/collections/harmonie_dini_sf/position",
             {"coords": f"POINT({lon} {lat})", "parameter-name": "temperature-2m,total-precipitation", "f": "GeoJSON"}),
        ]  # fmt: skip
        for name, url, params in tests:
            try:
                r = get(client, url, **params)
                ok = r.status_code == 200
                body = r.json() if ok else {}
                n = len(body.get("features", [])) if isinstance(body, dict) else 0
                note = f"HTTP {r.status_code}; {n} elementer"
                if ok and body.get("features"):
                    p = body["features"][0].get("properties", {})
                    note += "; felter: " + ", ".join(sorted(p))[:200]
                    save(
                        "dmi_" + name.split("(")[0].split()[1] + ".json",
                        json.dumps({**body, "features": body["features"][:10]}),
                    )
                elif not ok:
                    note += " " + r.text[:150].replace("\n", " ")
                show(name, ok, note)
            except Exception as e:  # noqa: BLE001
                show(name, False, repr(e)[:200])

        # --- Danmarks Statistik: harvest statistics ---
        try:
            r = client.post(
                "https://api.statbank.dk/v1/tables", json={"lang": "da"}, timeout=40, headers=UA
            )
            tables = [t for t in r.json() if t["id"].startswith(("HST", "HALM", "AFG", "GROV"))]
            save("dst_tabeller.json", json.dumps(tables, ensure_ascii=False))
            show(
                "Danmarks Statistik (statbank API)",
                bool(tables),
                "; ".join(
                    f"{t['id']}: {t['text']} ({t['firstPeriod']}-{t['latestPeriod']})"
                    for t in tables
                )[:600],
            )
        except Exception as e:  # noqa: BLE001
            show("Danmarks Statistik", False, repr(e)[:200])

        # --- Zenodo: the organic trials of Landsforsøgene (project OrganicYieldsUP) ---
        for rec in (
            "15704182",
            "15276082",
        ):  # variety trials 1992-2024 (SQLite); variable definitions
            try:
                m = get(client, f"https://zenodo.org/api/records/{rec}").json()
                files = ", ".join(
                    f"{f['key']} ({f['size'] // 1000} kB)" for f in m.get("files", [])
                )
                show(
                    f"Zenodo {rec}",
                    True,
                    f"{m['metadata']['title']} [{m['metadata'].get('license', {}).get('id')}]: {files}",
                )
            except Exception as e:  # noqa: BLE001
                show(f"Zenodo {rec}", False, repr(e)[:200])

        # --- SortInfo / Landsforsøgene ---
        for name, url in (
            ("SortInfo", "https://sortinfo.dk/"),
            ("Landsforsøgene (nfts.dk)", "https://nfts.dk/"),
        ):
            try:
                r = get(client, url)
                show(
                    name,
                    r.status_code == 200,
                    f"HTTP {r.status_code}, {len(r.text)} tegn, api nævnt: {'api' in r.text.lower()}",
                )
            except Exception as e:  # noqa: BLE001
                show(name, False, repr(e)[:200])

        # --- Copernicus: Sentinel-2 scenes (STAC) ---
        try:
            r = get(client, "https://stac.dataspace.copernicus.eu/v1/collections/sentinel-2-l2a/items",
                    bbox=f"{lon - 0.01},{lat - 0.01},{lon + 0.01},{lat + 0.01}", limit=3,
                    datetime="2026-05-01T00:00:00Z/2026-06-30T00:00:00Z")  # fmt: skip
            items = r.json().get("features", [])
            show(
                "Copernicus Sentinel-2 (STAC)",
                r.status_code == 200,
                f"HTTP {r.status_code}; {len(items)} scener maj-jun 2026; skydække: "
                + ", ".join(str(i["properties"].get("eo:cloud_cover")) for i in items),
            )
        except Exception as e:  # noqa: BLE001
            show("Copernicus", False, repr(e)[:200])


if __name__ == "__main__":
    main()
