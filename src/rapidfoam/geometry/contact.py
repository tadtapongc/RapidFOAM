"""Tyre contact plinths: a small step under each tyre footprint, generated from the STL.

A tyre resting on the ground meets it at a vanishing angle, which leaves a wedge-shaped
gap that snappyHexMesh can only fill with highly skewed cells (DrivAer: max skewness 15
at the front contact patches). Published rotating-wheel CFD removes the wedge by cutting
the tyre a few millimetres above the ground and extruding the cut down to the floor (a
contact "plinth" or "step").

:func:`contact_plinths` does that without editing the tyre: it slices the wheel STL at
``ground + height``, groups the section into one footprint per wheel, and returns a
closed prism per footprint whose cross-section is the convex hull of that section. The
prism runs from below the ground (outside the domain) to ``ground + 2 * height``. Above
the cut the tyre widens, so the prism's top lies inside the tyre and the only exposed
faces are its vertical walls from the floor to the cut, which meet the tyre at a clear
angle instead of a wedge.

Pure geometry: indices of the flow, lateral and up axes come from the caller.
"""

from __future__ import annotations

from pathlib import Path
from typing import Iterable, Sequence

from rapidfoam.geometry.preview import iter_triangles
from rapidfoam.geometry.stl import Triangle

Point2 = tuple[float, float]
Vertex = tuple[float, float, float]

# Footprints are grouped on a grid (see cluster_segments). The cell is the larger of
# 5 plinth heights and a quarter of the tyre radius: the section of a tyre at the cut is
# two lines across the tread about 0.4 R apart (joined only through the sidewalls,
# which an STL may not close), while wheels stand several radii apart.
CLUSTER_CELL_HEIGHTS = 5.0
CLUSTER_CELL_RADII = 0.25


def section_segments(
    triangles: Iterable[tuple[Vertex, Vertex, Vertex]],
    up_index: int,
    plane: float,
    plane_axes: tuple[int, int],
) -> list[list[Point2]]:
    """Where each triangle crosses ``x[up_index] == plane``: its cut points, in ``plane_axes`` coordinates.

    One list per crossing triangle (normally the two ends of a segment), so the points
    of one cut stay connected however long the triangle is.
    """
    a0, a1 = plane_axes
    segments: list[list[Point2]] = []
    for tri in triangles:
        ups = [v[up_index] - plane for v in tri]
        if min(ups) > 0.0 or max(ups) < 0.0:
            continue
        pts: list[Point2] = []
        for i in range(3):
            p, q = tri[i], tri[(i + 1) % 3]
            dp, dq = ups[i], ups[(i + 1) % 3]
            if dp == 0.0:
                pts.append((p[a0], p[a1]))
            elif dp * dq < 0.0:
                t = dp / (dp - dq)
                pts.append((p[a0] + t * (q[a0] - p[a0]), p[a1] + t * (q[a1] - p[a1])))
        if pts:
            segments.append(pts)
    return segments


def cluster_segments(segments: Sequence[Sequence[Point2]], cell: float) -> list[list[Point2]]:
    """Group cut points into footprints.

    Points of one segment always join; besides, points fall into grid cells of size
    *cell* and touching cells (8-neighbourhood) join, so separate segments up to about
    two cells apart belong to one footprint.
    """
    if not segments:
        return []
    if cell <= 0:
        return [[p for seg in segments for p in seg]]
    parent: dict[tuple[int, int], tuple[int, int]] = {}

    def find(key: tuple[int, int]) -> tuple[int, int]:
        root = key
        while parent[root] != root:
            root = parent[root]
        while parent[key] != root:
            parent[key], key = root, parent[key]
        return root

    def union(a: tuple[int, int], b: tuple[int, int]) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[max(ra, rb)] = min(ra, rb)

    buckets: dict[tuple[int, int], list[Point2]] = {}
    for seg in segments:
        keys = []
        for p in seg:
            key = (int(p[0] // cell), int(p[1] // cell))
            buckets.setdefault(key, []).append(p)
            parent.setdefault(key, key)
            keys.append(key)
        for key in keys[1:]:
            union(keys[0], key)
    for key in list(buckets):
        for di in (-1, 0, 1):
            for dj in (-1, 0, 1):
                nb = (key[0] + di, key[1] + dj)
                if nb in buckets:
                    union(key, nb)
    groups: dict[tuple[int, int], list[Point2]] = {}
    for key, pts in buckets.items():
        groups.setdefault(find(key), []).extend(pts)
    return [groups[k] for k in sorted(groups)]


def convex_hull(points: Sequence[Point2]) -> list[Point2]:
    """Counter-clockwise convex hull (Andrew's monotone chain), without collinear points."""
    pts = sorted(set(points))
    if len(pts) < 3:
        return pts

    def cross(o: Point2, a: Point2, b: Point2) -> float:
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower: list[Point2] = []
    for p in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    upper: list[Point2] = []
    for p in reversed(pts):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return lower[:-1] + upper[:-1]


def _normal(a: Vertex, b: Vertex, c: Vertex) -> Vertex:
    u = (b[0] - a[0], b[1] - a[1], b[2] - a[2])
    v = (c[0] - a[0], c[1] - a[1], c[2] - a[2])
    n = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
    mag = (n[0] ** 2 + n[1] ** 2 + n[2] ** 2) ** 0.5
    return (n[0] / mag, n[1] / mag, n[2] / mag) if mag > 0 else (0.0, 0.0, 0.0)


def prism_triangles(
    hull: Sequence[Point2],
    plane_axes: tuple[int, int],
    up_index: int,
    bottom: float,
    top: float,
) -> list[Triangle]:
    """Closed prism over a convex polygon, with outward-facing triangles."""
    a0, a1 = plane_axes

    def vert(p: Point2, h: float) -> Vertex:
        v = [0.0, 0.0, 0.0]
        v[a0], v[a1], v[up_index] = p[0], p[1], h
        return (v[0], v[1], v[2])

    n = len(hull)
    lo = [vert(p, bottom) for p in hull]
    hi = [vert(p, top) for p in hull]
    centre = tuple(sum(v[i] for v in lo + hi) / (2 * n) for i in range(3))
    tris: list[tuple[Vertex, Vertex, Vertex]] = []
    for i in range(1, n - 1):
        tris.append((lo[0], lo[i], lo[i + 1]))
        tris.append((hi[0], hi[i], hi[i + 1]))
    for i in range(n):
        j = (i + 1) % n
        tris.append((lo[i], lo[j], hi[j]))
        tris.append((lo[i], hi[j], hi[i]))
    out: list[Triangle] = []
    for a, b, c in tris:
        nrm = _normal(a, b, c)
        mid = tuple((a[k] + b[k] + c[k]) / 3.0 for k in range(3))
        if sum(nrm[k] * (mid[k] - centre[k]) for k in range(3)) < 0:
            b, c = c, b
            nrm = (-nrm[0], -nrm[1], -nrm[2])
        out.append((nrm, a, b, c))
    return out


def contact_plinths(
    path: Path,
    *,
    flow_index: int,
    lateral_index: int,
    up_index: int,
    ground: float,
    height: float,
    radius: float | None = None,
) -> list[dict]:
    """Contact plinths under every tyre footprint of the STL at *path*.

    Returns one dict per footprint: ``hull`` (counter-clockwise ``(flow, lateral)``
    points), ``min``/``max`` (3-D bounding box of the exposed part, ground to
    ``ground + height``) and ``triangles`` (the closed prism). Empty when no part of
    the STL comes within *height* of the ground. *radius* (the tyre radius) sets the
    footprint grouping distance; without it only the plinth height does.
    """
    plane_axes = (flow_index, lateral_index)
    cut = ground + height
    segments = section_segments(iter_triangles(path), up_index, cut, plane_axes)
    plinths: list[dict] = []
    cell = max(CLUSTER_CELL_HEIGHTS * height, CLUSTER_CELL_RADII * radius if radius else 0.0)
    for group in cluster_segments(segments, cell):
        hull = convex_hull(group)
        if len(hull) < 3:
            continue
        lo = [0.0, 0.0, 0.0]
        hi = [0.0, 0.0, 0.0]
        lo[flow_index] = min(p[0] for p in hull)
        hi[flow_index] = max(p[0] for p in hull)
        lo[lateral_index] = min(p[1] for p in hull)
        hi[lateral_index] = max(p[1] for p in hull)
        lo[up_index], hi[up_index] = ground, cut
        plinths.append({
            "hull": hull,
            "min": lo,
            "max": hi,
            "triangles": prism_triangles(hull, plane_axes, up_index, ground - height, ground + 2.0 * height),
        })
    plinths.sort(key=lambda p: (p["min"][flow_index], p["min"][lateral_index]))
    return plinths


__all__ = [
    "CLUSTER_CELL_HEIGHTS",
    "CLUSTER_CELL_RADII",
    "cluster_segments",
    "contact_plinths",
    "convex_hull",
    "prism_triangles",
    "section_segments",
]
