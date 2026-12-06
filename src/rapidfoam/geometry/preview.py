"""Lightweight display copies of large STL files.

A full-car STL can be hundreds of MB of ASCII (DrivAer body: 650 MB, 2.7 M triangles), too much for a
browser to download and parse. ``write_preview_stl`` streams the file once for its bounding box (skipped when
the caller already knows it) and once more to merge vertices that fall in the same cell of a uniform grid
(vertex clustering), then writes a small binary STL. The copy is for display only: it is never meshed or used
for forces.
"""

from __future__ import annotations

import math
import struct
from pathlib import Path
from typing import Iterator

from rapidfoam.geometry.stl import is_binary_stl

Vertex = tuple[float, float, float]

# Grid cells across the longest extent. 400 gives ~12 mm cells on a 4.6 m car and ~2.5 mm on a 1 m wing:
# enough to read the shape in the side and 3D views, small enough to load quickly.
DEFAULT_CELLS_ACROSS = 400


def iter_triangles(path: Path) -> Iterator[tuple[Vertex, Vertex, Vertex]]:
    """Yield the vertices of every triangle, streaming, for ASCII or binary STL."""
    path = Path(path)
    if is_binary_stl(path):
        unpack = struct.Struct("<12x9f2x").unpack_from
        with open(path, "rb") as f:
            f.seek(84)
            while True:
                chunk = f.read(50 * 4096)
                if not chunk:
                    return
                for off in range(0, len(chunk) - 49, 50):
                    a = unpack(chunk, off)
                    yield (a[0], a[1], a[2]), (a[3], a[4], a[5]), (a[6], a[7], a[8])
    verts: list[Vertex] = []
    with open(path, "rb") as f:
        for line in f:
            s = line.lstrip()
            if s[:6] != b"vertex":
                continue
            parts = s.split()
            verts.append((float(parts[1]), float(parts[2]), float(parts[3])))
            if len(verts) == 3:
                yield verts[0], verts[1], verts[2]
                verts = []


def _bounds(path: Path) -> tuple[Vertex, Vertex]:
    x0 = y0 = z0 = math.inf
    x1 = y1 = z1 = -math.inf
    for tri in iter_triangles(path):
        for x, y, z in tri:
            if x < x0:
                x0 = x
            if x > x1:
                x1 = x
            if y < y0:
                y0 = y
            if y > y1:
                y1 = y
            if z < z0:
                z0 = z
            if z > z1:
                z1 = z
    return (x0, y0, z0), (x1, y1, z1)


def write_preview_stl(
    src: Path,
    dst: Path,
    cells_across: int = DEFAULT_CELLS_ACROSS,
    bounds: tuple[Vertex, Vertex] | None = None,
) -> dict:
    """Write a simplified binary STL of ``src`` to ``dst``; return triangle counts, the cell size and the
    exact bounds of ``src``.

    ``bounds`` (``(min, max)``, e.g. from a cached ``stl_info``) saves the first of the two passes over the
    file; they must be the bounds of ``src`` itself.
    """
    src, dst = Path(src), Path(dst)
    if bounds is None:
        lo, hi = _bounds(src)
    else:
        lo, hi = tuple(bounds[0]), tuple(bounds[1])
    if not all(math.isfinite(x) for x in lo + hi):
        raise ValueError(f"{src.name}: no triangles")
    extent = max(hi[i] - lo[i] for i in range(3))
    cell = extent / cells_across if extent > 0 else 1.0

    index: dict[tuple[int, int, int], int] = {}
    sums: list[list[float]] = []
    tris: list[tuple[int, int, int]] = []
    seen: set[tuple[int, int, int]] = set()
    n_in = 0
    for tri in iter_triangles(src):
        n_in += 1
        ids = []
        for v in tri:
            key = (int((v[0] - lo[0]) / cell), int((v[1] - lo[1]) / cell), int((v[2] - lo[2]) / cell))
            k = index.get(key)
            if k is None:
                k = index[key] = len(sums)
                sums.append([0.0, 0.0, 0.0, 0.0])
            acc = sums[k]
            acc[0] += v[0]
            acc[1] += v[1]
            acc[2] += v[2]
            acc[3] += 1.0
            ids.append(k)
        a, b, c = ids
        if a == b or b == c or a == c:
            continue  # collapsed into an edge or a point
        canon = tuple(sorted(ids))
        if canon in seen:
            continue
        seen.add(canon)
        tris.append((a, b, c))

    pts = [(s[0] / s[3], s[1] / s[3], s[2] / s[3]) for s in sums]
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_suffix(dst.suffix + ".part")
    pack = struct.Struct("<12f2x").pack
    with open(tmp, "wb") as f:
        f.write(b"RapidFOAM display preview".ljust(80, b" "))
        f.write(struct.pack("<I", len(tris)))
        for a, b, c in tris:
            p, q, r = pts[a], pts[b], pts[c]
            ux, uy, uz = q[0] - p[0], q[1] - p[1], q[2] - p[2]
            vx, vy, vz = r[0] - p[0], r[1] - p[1], r[2] - p[2]
            nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
            norm = math.sqrt(nx * nx + ny * ny + nz * nz) or 1.0
            f.write(pack(nx / norm, ny / norm, nz / norm, *p, *q, *r))
    tmp.replace(dst)
    # The exact bounds of the original: the copy's are up to one cell smaller (cluster centroids).
    return {
        "triangles_in": n_in,
        "triangles_out": len(tris),
        "cell_size": cell,
        "bounds": {"min": list(lo), "max": list(hi)},
    }
