"""Geofence geometry. Mirror of firmware/collar/src/geofence.cpp (same projection + maths)."""
from __future__ import annotations

import math

EARTH_R_M = 6371008.8
M_PER_DEG = EARTH_R_M * math.pi / 180

LatLon = tuple[float, float]


class Fence:
    def __init__(self, vertices: list[LatLon]):
        if len(vertices) < 3:
            raise ValueError("a fence needs at least 3 vertices")
        self.vertices = [(float(a), float(b)) for a, b in vertices]
        # Same as firmware: origin = first vertex, int 1e-7 deg deltas
        self._lat0 = round(self.vertices[0][0] * 1e7)
        self._lon0 = round(self.vertices[0][1] * 1e7)
        self._ky = M_PER_DEG * 1e-7
        self._kx = M_PER_DEG * 1e-7 * math.cos(math.radians(self.vertices[0][0]))
        self._xy = [self.project(lat, lon) for lat, lon in self.vertices]

    def project(self, lat: float, lon: float) -> tuple[float, float]:
        return ((round(lon * 1e7) - self._lon0) * self._kx, (round(lat * 1e7) - self._lat0) * self._ky)

    def unproject(self, x: float, y: float) -> LatLon:
        return ((self._lat0 + y / self._ky) / 1e7, (self._lon0 + x / self._kx) / 1e7)

    def signed_distance(self, lat: float, lon: float) -> float:
        """Metres to the boundary: positive inside, negative outside."""
        px, py = self.project(lat, lon)
        inside = False
        best2 = float("inf")
        n = len(self._xy)
        j = n - 1
        for i in range(n):
            xi, yi = self._xy[i]
            xj, yj = self._xy[j]
            if (yi > py) != (yj > py) and px < (xj - xi) * (py - yi) / (yj - yi) + xi:
                inside = not inside
            dx, dy = xi - xj, yi - yj
            len2 = dx * dx + dy * dy
            t = ((px - xj) * dx + (py - yj) * dy) / len2 if len2 > 0 else 0.0
            t = max(0.0, min(1.0, t))
            cx, cy = xj + t * dx - px, yj + t * dy - py
            best2 = min(best2, cx * cx + cy * cy)
            j = i
        d = math.sqrt(best2)
        return d if inside else -d

    def contains(self, lat: float, lon: float) -> bool:
        return self.signed_distance(lat, lon) > 0

    def area_m2(self) -> float:
        a = 0.0
        n = len(self._xy)
        for i in range(n):
            x1, y1 = self._xy[i]
            x2, y2 = self._xy[(i + 1) % n]
            a += x1 * y2 - x2 * y1
        return abs(a) / 2

    def perimeter_m(self) -> float:
        n = len(self._xy)
        return sum(math.dist(self._xy[i], self._xy[(i + 1) % n]) for i in range(n))

    def centroid(self) -> LatLon:
        n = len(self.vertices)
        return (sum(v[0] for v in self.vertices) / n, sum(v[1] for v in self.vertices) / n)


def _segments_intersect(p1, p2, p3, p4) -> bool:
    def orient(a, b, c):
        v = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
        return 0 if abs(v) < 1e-12 else (1 if v > 0 else -1)

    o1, o2, o3, o4 = orient(p1, p2, p3), orient(p1, p2, p4), orient(p3, p4, p1), orient(p3, p4, p2)
    return o1 != o2 and o3 != o4 and 0 not in (o1, o2, o3, o4)


def validate_polygon(vertices: list[LatLon], max_vertices: int = 64) -> list[str]:
    """Returns a list of problems (empty = OK)."""
    problems: list[str] = []
    if len(vertices) < 3:
        return ["needs at least 3 vertices"]
    if len(vertices) > max_vertices:
        problems.append(f"too many vertices ({len(vertices)} > {max_vertices}), simplify the line")
    for lat, lon in vertices:
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            problems.append(f"invalid coordinate {lat},{lon}")
            return problems
    f = Fence(vertices)
    xy = f._xy
    n = len(xy)
    for i in range(n):
        for k in range(i + 1, n):
            if abs(i - k) <= 1 or (i == 0 and k == n - 1):
                continue
            if _segments_intersect(xy[i], xy[(i + 1) % n], xy[k], xy[(k + 1) % n]):
                problems.append(f"edges {i}-{(i + 1) % n} and {k}-{(k + 1) % n} cross")
    if f.area_m2() < 100:
        problems.append("area under 100 m², probably a mistake")
    span = max(math.dist(a, b) for a in xy for b in xy)
    if span > 20_000:
        problems.append("fence wider than 20 km, check the coordinates")
    return problems


def simplify(vertices: list[LatLon], tolerance_m: float = 1.0) -> list[LatLon]:
    """Douglas-Peucker on a closed ring (for walked lines with many points)."""
    if len(vertices) <= 3:
        return vertices
    f = Fence(vertices)
    pts = f._xy

    def perp(p, a, b):
        if a == b:
            return math.dist(p, a)
        (x, y), (x1, y1), (x2, y2) = p, a, b
        return abs((y2 - y1) * x - (x2 - x1) * y + x2 * y1 - y2 * x1) / math.dist(a, b)

    def dp(idx: list[int]) -> list[int]:
        if len(idx) < 3:
            return idx
        a, b = pts[idx[0]], pts[idx[-1]]
        dmax, imax = 0.0, 0
        for k in range(1, len(idx) - 1):
            d = perp(pts[idx[k]], a, b)
            if d > dmax:
                dmax, imax = d, k
        if dmax <= tolerance_m:
            return [idx[0], idx[-1]]
        return dp(idx[: imax + 1])[:-1] + dp(idx[imax:])

    # split the ring at the vertex farthest from vertex 0
    far = max(range(len(pts)), key=lambda i: math.dist(pts[0], pts[i]))
    first = dp(list(range(0, far + 1)))
    second = dp(list(range(far, len(pts))) + [0])
    keep = first[:-1] + second[:-1]
    return [vertices[i] for i in keep] if len(keep) >= 3 else vertices
