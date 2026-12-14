"""Fake SGAV, Datafordeler (Matriklen2 WFS) and DAR (GraphQL), answering from the fixtures.

Unlike a canned answer, they apply the filters the app sends (CVR, bbox, BFE, matrikelnummer), so
the tests check that the app asks for the right thing. Fields 15-0 and 15-1 are given to another
farm (CVR 87654321): land let out and reported by the tenant.
"""

import json
import re
from pathlib import Path
from xml.etree import ElementTree

import httpx
from shapely.geometry import box, shape

FIX = Path(__file__).parent / "fixtures"
OWN = "12345678"
OTHER = "87654321"
LET_OUT = {"15-0", "15-1"}
NS = {
    "wfs": "http://www.opengis.net/wfs/2.0",
    "mat": "http://data.gov.dk/schemas/matrikel/1",
}


def _features(year: int) -> list[dict]:
    data = json.loads((FIX / f"sgav_marker_{year}.json").read_bytes().decode("cp1252"))
    for f in data["features"]:
        if f["properties"]["Marknr"] in LET_OUT:
            f["properties"]["CVR"] = OTHER
    return data["features"]


def sgav(years=(2025, 2026), seen=None) -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        q = request.url.params
        year = int(q["typeNames"].rsplit("_", 1)[1])
        if year not in years:
            return httpx.Response(400, text="<ows:ExceptionReport/>")
        feats = _features(year)
        if "CQL_FILTER" in q:
            cvr = re.fullmatch(r"CVR='(\d{8})'", q["CQL_FILTER"]).group(1)
            feats = [f for f in feats if f["properties"]["CVR"] == cvr]
        if "bbox" in q:
            b = box(*[float(v) for v in q["bbox"].split(",")[:4]])
            feats = [f for f in feats if shape(f["geometry"]).intersects(b)]
        body = json.dumps({"type": "FeatureCollection", "features": feats}, ensure_ascii=False)
        return httpx.Response(
            200,
            content=body.encode("cp1252"),
            headers={"content-type": "application/json;charset=ISO-8859-1"},
        )

    return httpx.Client(transport=httpx.MockTransport(handler))


def _parcel_matches(member, q) -> bool:
    from markregister.adapters.datafordeler import _polygons

    el = member.find("mat:Jordstykke_Gaeldende", NS)
    if el is None:
        return False

    def text(tag):
        t = el.find(f"mat:{tag}", NS)
        return t.text if t is not None else None

    if "CQL_FILTER" in q:
        flt = q["CQL_FILTER"]
        bfes = re.findall(r"samletFastEjendomLokalId=(\d+)", flt)
        if bfes and text("samletFastEjendomLokalId") not in bfes:
            return False
        m = re.fullmatch(r"ejerlavskode=(\d+) AND matrikelnummer='([^']+)'", flt)
        if m and (text("ejerlavskode"), text("matrikelnummer")) != m.groups():
            return False
    if "bbox" in q:
        b = box(*[float(v) for v in q["bbox"].split(",")[:4]])
        polys = _polygons(el.find("mat:geometri", NS))
        if not any(p.intersects(b) for p in polys):
            return False
    return True


def matrikel(seen=None, status=200) -> httpx.Client:
    raw = (FIX / "matrikel_jordstykker.xml").read_bytes()

    def handler(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        if status != 200:
            return httpx.Response(status, json={"status": status})
        root = ElementTree.fromstring(raw)
        for member in list(root.findall("wfs:member", NS)):
            if not _parcel_matches(member, request.url.params):
                root.remove(member)
        return httpx.Response(
            200,
            content=ElementTree.tostring(root),
            headers={"content-type": "application/gml+xml; version=3.2"},
        )

    return httpx.Client(transport=httpx.MockTransport(handler))


ADDRESS_ID = "0a3f5080-abb3-32b8-e044-0003ba298018"
ADDRESSES = [
    ("0a3f507b-24a4-32b8-e044-0003ba298018", "Markvej 7, 6000 Kolding"),
    (ADDRESS_ID, "Markvej 7, 6100 Haderslev"),
]


def dar(point: tuple[float, float], seen=None) -> httpx.Client:
    """DAR with two addresses "Markvej 7"; the second one lies at `point` (EPSG:25832)."""

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        if seen is not None:
            seen.append(body)
        v = body["variables"]
        if "DAR_Adressepunkt" in body["query"]:
            wkt = f"POINT ({point[0]} {point[1]})" if v["id"] == "punkt-" + ADDRESS_ID else None
            nodes = [{"position": {"wkt": wkt}}] if wkt else []
            return httpx.Response(200, json={"data": {"DAR_Adressepunkt": {"nodes": nodes}}})
        where = v["where"]
        if "id_lokalId" in where:
            rows = [a for a in ADDRESSES if a[0] == where["id_lokalId"]["eq"]]
        else:
            prefix = where["adgangsadressebetegnelse"]["startsWith"]
            rows = [a for a in ADDRESSES if a[1].startswith(prefix)][: v["first"]]
        nodes = [
            {"id_lokalId": i, "adgangsadressebetegnelse": t, "adgangspunkt": "punkt-" + i}
            for i, t in rows
        ]
        return httpx.Response(200, json={"data": {"DAR_Husnummer": {"nodes": nodes}}})

    return httpx.Client(transport=httpx.MockTransport(handler))


def datafordeler(point: tuple[float, float]) -> httpx.Client:
    """Matriklen2 and DAR behind one client, as the app's datafordeler.client() gives."""
    wfs, gql = matrikel(), dar(point)

    def handler(request: httpx.Request) -> httpx.Response:
        target = gql if request.url.host.startswith("graphql.") else wfs
        return target._transport.handle_request(request)

    return httpx.Client(transport=httpx.MockTransport(handler))
