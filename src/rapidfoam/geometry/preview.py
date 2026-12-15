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

from rapidfoam.geometry import stl as _stl_mod
from rapidfoam.geometry.stl import _iter_binary_facets, is_binary_stl

Vertex = tuple[float, float, float]

# Grid cells across the longest extent. 400 gives ~12 mm cells on a 4.6 m car and ~2.5 mm on a 1 m wing:
# enough to read the shape in the side and 3D views, small enough to load quickly.
DEFAULT_CELLS_ACROSS = 400


def iter_triangles(path: Path) -> Iterator[tuple[Vertex, Vertex, Vertex]]:
    """Yield the vertices of every triangle, streaming, for ASCII or binary STL."""
    path = Path(path)
    if is_binary_stl(path):
        for _normal, a, b, c in _iter_binary_facets(path):
            yield a, b, c
        return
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
    if _stl_mod._np is not None and is_binary_stl(path):
        fast = _stl_mod._stl_info_binary_np(path)
        if fast is not None:
            return fast[2]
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


def _unique_tri_first_indices(np, tri_idx, n_pts: int):
    """First-occurrence indices of unique canonical triangles (sorted vertex-index triples)."""
    canon = np.sort(tri_idx, axis=1)
    if n_pts < (1 << 21):
        c0 = canon[:, 0].astype(np.int64)
        c1 = canon[:, 1].astype(np.int64)
        c2 = canon[:, 2].astype(np.int64)
        code = (c0 << 42) | (c1 << 21) | c2
        _, first = np.unique(code, return_index=True)
    else:
        _, first = np.unique(canon, axis=0, return_index=True)
    first.sort()
    return first


def _write_preview_binary_np(
    src: Path,
    dst: Path,
    lo: Vertex,
    hi: Vertex,
    cell: float,
) -> dict | None:
    """Vectorised NumPy vertex-clustering preview for a binary STL (bounded memory).

    Matches the pure-Python path in ``write_preview_stl`` (same clusters, centroids, kept triangles,
    winding and order). Returns ``None`` if indices fall outside the 20-bit key packing range or
    non-finite vertices appear, letting the caller fall back to pure Python.
    """
    np = _stl_mod._np
    lo_arr = np.array(lo, dtype=np.float64)
    chunk_keys = []
    chunk_counts = []
    chunk_sums = []
    chunk_tris = []
    n_in = 0

    for verts in _stl_mod._iter_binary_vert_chunks_np(src):
        k_tris = int(verts.shape[0])
        n_in += k_tris
        v64 = verts.reshape(-1, 3).astype(np.float64)
        if not np.all(np.isfinite(v64)):
            return None
        q = np.trunc((v64 - lo_arr) / cell).astype(np.int64)
        if int(q.min()) < 0 or int(q.max()) >= (1 << 20):
            return None
        keys = (q[:, 0] << 40) | (q[:, 1] << 20) | q[:, 2]
        uniq_k, inv = np.unique(keys, return_inverse=True)
        counts = np.bincount(inv).astype(np.float64)
        sums = np.column_stack([np.bincount(inv, weights=v64[:, d]) for d in range(3)])
        chunk_keys.append(uniq_k)
        chunk_counts.append(counts)
        chunk_sums.append(sums)

        tri_inv = inv.reshape(k_tris, 3)
        keep = (tri_inv[:, 0] != tri_inv[:, 1]) & (tri_inv[:, 1] != tri_inv[:, 2]) & (tri_inv[:, 0] != tri_inv[:, 2])
        kept = tri_inv[keep]
        if kept.shape[0] > 0:
            first = _unique_tri_first_indices(np, kept, int(uniq_k.shape[0]))
            chunk_tris.append(uniq_k[kept[first]])

    if n_in == 0:
        raise ValueError(f"{src.name}: no triangles")

    if len(chunk_keys) == 1:
        global_k = chunk_keys[0]
        pts = chunk_sums[0] / chunk_counts[0][:, None]
    else:
        all_k = np.concatenate(chunk_keys)
        all_counts = np.concatenate(chunk_counts)
        all_sums = np.vstack(chunk_sums)
        global_k, g_inv = np.unique(all_k, return_inverse=True)
        total_counts = np.bincount(g_inv, weights=all_counts)
        pts = np.column_stack([np.bincount(g_inv, weights=all_sums[:, d]) / total_counts for d in range(3)])

    if chunk_tris:
        all_tris = chunk_tris[0] if len(chunk_tris) == 1 else np.vstack(chunk_tris)
        tri_idx = np.searchsorted(global_k, all_tris)
        if len(chunk_tris) > 1:
            first = _unique_tri_first_indices(np, tri_idx, int(global_k.shape[0]))
            tri_idx = tri_idx[first]
    else:
        tri_idx = np.empty((0, 3), dtype=np.int64)

    n_out = int(tri_idx.shape[0])
    out = np.zeros(n_out, dtype=_stl_mod._NP_BINARY_FACET)
    if n_out > 0:
        p = pts[tri_idx[:, 0]]
        q_pt = pts[tri_idx[:, 1]]
        r = pts[tri_idx[:, 2]]
        normal = np.cross(q_pt - p, r - p)
        norm = np.linalg.norm(normal, axis=1, keepdims=True)
        norm = np.where(norm == 0.0, 1.0, norm)
        out["normal"] = (normal / norm).astype(np.float32)
        out["verts"][:, 0, :] = p.astype(np.float32)
        out["verts"][:, 1, :] = q_pt.astype(np.float32)
        out["verts"][:, 2, :] = r.astype(np.float32)

    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_suffix(dst.suffix + ".part")
    with open(tmp, "wb") as f:
        f.write(b"RapidFOAM display preview".ljust(80, b" "))
        f.write(struct.pack("<I", n_out))
        if n_out > 0:
            out.tofile(f)
    tmp.replace(dst)
    return {
        "triangles_in": n_in,
        "triangles_out": n_out,
        "cell_size": cell,
        "bounds": {"min": list(lo), "max": list(hi)},
    }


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

    if _stl_mod._np is not None and is_binary_stl(src):
        fast = _write_preview_binary_np(src, dst, lo, hi, cell)
        if fast is not None:
            return fast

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
