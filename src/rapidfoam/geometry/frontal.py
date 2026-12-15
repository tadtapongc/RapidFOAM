"""Frontal (projected) area of a set of STL surfaces, for sizing the domain by blockage.

The body is projected onto the plane normal to the flow and the union of the projected triangles
is rasterised: a pixel counts when its centre lies inside any triangle. Overlapping parts (a body
and its wheels) are counted once, and the area can be clipped to the part of the plane inside the
domain (a full-width STL cut by a symmetry plane, or anything below the ground). The STLs are
streamed, so a 2 GB car never sits in memory. Pure Python: each triangle costs a few µs plus a little
per pixel column it spans (the rows of a column are set in one slice), so large triangles are cheap too.

Accuracy: the error comes from pixels along the silhouette, about (perimeter × pixel) / 2 at worst
and much less on average since cut pixels are counted by their centres; 1,000 pixels across keeps
it well under 1 % for a car or an Ahmed body. Features thinner than a pixel can be missed.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import threading
from pathlib import Path
from typing import Iterable

from rapidfoam.geometry import stl as _stl_mod
from rapidfoam.geometry.preview import iter_triangles
from rapidfoam.geometry.stl import is_binary_stl

DEFAULT_PIXELS_ACROSS = 1000


def _inside(px: float, py: float, x0, y0, x1, y1, x2, y2, det) -> bool:
    """The pixel-centre test: barycentric coordinates relative to vertex 2, all three >= 0."""
    l1 = ((y1 - y2) * px + (x2 - x1) * py) / det
    if l1 < 0.0:
        return False
    l2 = ((y2 - y0) * px + (x0 - x2) * py) / det
    return l2 >= 0.0 and l1 + l2 <= 1.0


def _fill_triangle(mask: bytearray, na: int, nb: int, ones: bytes, x0, y0, x1, y1, x2, y2) -> None:
    """Set the pixels of ``mask`` (column-major, ``nb`` rows) whose centres lie in the triangle.

    Each of the three tests in :func:`_inside` is linear in the row, so in one column the triangle
    covers a single run of rows. The run's ends come from those lines, widened by a pixel and then
    tightened with :func:`_inside` itself, and the run is set in one slice: the pixels are the
    ones the per-pixel test picks, at a cost per column instead of per pixel.
    """
    i_lo = max(0, math.ceil(min(x0, x1, x2) - 0.5))
    i_hi = min(na - 1, math.floor(max(x0, x1, x2) - 0.5))
    if i_lo > i_hi:
        return
    j_lo = max(0, math.ceil(min(y0, y1, y2) - 0.5))
    j_hi = min(nb - 1, math.floor(max(y0, y1, y2) - 0.5))
    if j_lo > j_hi:
        return
    det = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
    if det == 0.0:
        return  # edge-on: no projected area
    b1, b2 = (x2 - x1) / det, (x0 - x2) / det
    b3 = -(b1 + b2)
    for i in range(i_lo, i_hi + 1):
        px = i + 0.5 - x2
        a1 = (y1 - y2) * px / det
        a2 = (y2 - y0) * px / det
        lo, hi = -math.inf, math.inf
        empty = False
        for a, b in ((a1, b1), (a2, b2), (1.0 - a1 - a2, b3)):  # a + b * py >= 0
            if b > 0.0:
                lo = max(lo, -a / b)
            elif b < 0.0:
                hi = min(hi, -a / b)
            elif a < 0.0:
                empty = True
        if empty or lo > hi + 2.0:
            continue
        # py = j + 0.5 - y2: rows from the bounds, one pixel of margin either side.
        js = j_lo if lo == -math.inf else max(j_lo, math.ceil(lo + y2 - 0.5) - 1)
        je = j_hi if hi == math.inf else min(j_hi, math.floor(hi + y2 - 0.5) + 1)
        while js <= je and not _inside(px, js + 0.5 - y2, x0, y0, x1, y1, x2, y2, det):
            js += 1
        while je > js and not _inside(px, je + 0.5 - y2, x0, y0, x1, y1, x2, y2, det):
            je -= 1
        if js <= je:
            row = i * nb
            mask[row + js:row + je + 1] = ones[:je - js + 1]


# Batch size (in triangle-column pairs) for the vectorised strip rasteriser: ~1.6 MB per float64 array.
_NP_COL_BATCH = 200_000


def _inside_np(px, py, x0, y0, x1, y1, x2, y2, det):
    """Vectorised equivalent of :func:`_inside` (identical float64 operations)."""
    l1 = ((y1 - y2) * px + (x2 - x1) * py) / det
    l2 = ((y2 - y0) * px + (x0 - x2) * py) / det
    return (l1 >= 0.0) & (l2 >= 0.0) & (l1 + l2 <= 1.0)


def _rasterize_strips_np(np, diff, nb: int, x0, y0, x1, y1, x2, y2, i_lo, i_hi, j_lo, j_hi, det) -> None:
    """Vectorised column-strip rasteriser matching :func:`_fill_triangle` pixel for pixel.

    Expands multi-pixel triangles into ``(triangle, column)`` pairs in bounded batches, computes
    the exact tightened ``[js, je]`` row run per column, and stamps runs into the 1D difference
    array ``diff`` (stride ``nb + 1``) with no Python per-triangle or per-column loops.
    """
    counts = i_hi - i_lo + 1
    cum = np.cumsum(counts)
    total_cols = int(cum[-1])
    stride = nb + 1

    # Split triangles into batches of at most _NP_COL_BATCH triangle-column pairs.
    start_tri = 0
    n_tris = int(counts.shape[0])
    while start_tri < n_tris:
        base_cum = int(cum[start_tri - 1]) if start_tri > 0 else 0
        if total_cols - base_cum <= _NP_COL_BATCH:
            end_tri = n_tris
        else:
            end_tri = int(np.searchsorted(cum, base_cum + _NP_COL_BATCH, side="right"))
            if end_tri <= start_tri:
                end_tri = start_tri + 1

        sl = slice(start_tri, end_tri)
        c_b = counts[sl]
        n_cols = int(c_b.sum())
        local_idx = np.repeat(np.arange(end_tri - start_tri, dtype=np.int64), c_b)
        offsets = np.cumsum(c_b) - c_b
        col_i = np.repeat(i_lo[sl], c_b) + (np.arange(n_cols, dtype=np.int64) - np.repeat(offsets, c_b))

        tx0 = x0[sl][local_idx]
        ty0 = y0[sl][local_idx]
        tx1 = x1[sl][local_idx]
        ty1 = y1[sl][local_idx]
        tx2 = x2[sl][local_idx]
        ty2 = y2[sl][local_idx]
        tdet = det[sl][local_idx]
        tj_lo = j_lo[sl][local_idx]
        tj_hi = j_hi[sl][local_idx]

        px = col_i + 0.5 - tx2
        a1 = (ty1 - ty2) * px / tdet
        a2 = (ty2 - ty0) * px / tdet
        b1 = (tx2 - tx1) / tdet
        b2 = (tx0 - tx2) / tdet
        b3 = -(b1 + b2)

        lo = np.full(n_cols, -np.inf, dtype=np.float64)
        hi = np.full(n_cols, np.inf, dtype=np.float64)
        empty = np.zeros(n_cols, dtype=bool)
        for a_e, b_e in ((a1, b1), (a2, b2), (1.0 - a1 - a2, b3)):
            pos = b_e > 0.0
            neg = b_e < 0.0
            if np.any(pos):
                ratio = np.divide(-a_e, b_e, out=np.zeros_like(a_e), where=pos)
                lo = np.where(pos, np.maximum(lo, ratio), lo)
            if np.any(neg):
                ratio = np.divide(-a_e, b_e, out=np.zeros_like(a_e), where=neg)
                hi = np.where(neg, np.minimum(hi, ratio), hi)
            empty |= (~pos) & (~neg) & (a_e < 0.0)

        keep = (~empty) & (lo <= hi + 2.0)
        if np.any(keep):
            col_i = col_i[keep]
            px = px[keep]
            tx0, ty0 = tx0[keep], ty0[keep]
            tx1, ty1 = tx1[keep], ty1[keep]
            tx2, ty2 = tx2[keep], ty2[keep]
            tdet = tdet[keep]
            tj_lo, tj_hi = tj_lo[keep], tj_hi[keep]
            lo, hi = lo[keep], hi[keep]

            lo_fin = np.isfinite(lo)
            hi_fin = np.isfinite(hi)
            js_est = np.ceil(np.where(lo_fin, lo + ty2 - 0.5, 0.0)).astype(np.int64) - 1
            je_est = np.floor(np.where(hi_fin, hi + ty2 - 0.5, 0.0)).astype(np.int64) + 1
            js = np.where(lo_fin, np.maximum(tj_lo, js_est), tj_lo)
            je = np.where(hi_fin, np.minimum(tj_hi, je_est), tj_hi)

            # Tighten js up and je down using the exact _inside predicate (usually 1-2 iterations).
            active = np.flatnonzero(js <= je)
            while active.size > 0:
                ins = _inside_np(px[active], js[active] + 0.5 - ty2[active],
                                 tx0[active], ty0[active], tx1[active], ty1[active],
                                 tx2[active], ty2[active], tdet[active])
                miss = active[~ins]
                if miss.size == 0:
                    break
                js[miss] += 1
                active = miss[js[miss] <= je[miss]]

            active = np.flatnonzero(je > js)
            while active.size > 0:
                ins = _inside_np(px[active], je[active] + 0.5 - ty2[active],
                                 tx0[active], ty0[active], tx1[active], ty1[active],
                                 tx2[active], ty2[active], tdet[active])
                miss = active[~ins]
                if miss.size == 0:
                    break
                je[miss] -= 1
                active = miss[je[miss] > js[miss]]

            valid_run = js <= je
            if np.any(valid_run):
                base = col_i[valid_run] * stride
                np.add.at(diff, base + js[valid_run], 1)
                np.add.at(diff, base + je[valid_run] + 1, -1)

        start_tri = end_tri


def _rasterize_binary_np(
    mask: bytearray,
    na: int,
    nb: int,
    path: Path,
    ia: int,
    ib: int,
    a0: float,
    b0: float,
    h: float,
) -> bool:
    """Vectorised pixel-exact rasteriser for a binary STL.

    Single-pixel candidates use one direct barycentric check; multi-pixel triangles use the
    vectorised column-strip rasteriser and a difference array. Returns ``False`` if non-finite
    coordinates appear so the caller can fall back to pure Python.
    """
    np = _stl_mod._np
    mask_2d = np.frombuffer(mask, dtype=np.uint8).reshape(na, nb)
    diff = None

    for verts in _stl_mod._iter_binary_vert_chunks_np(path):
        x = (verts[:, :, ia].astype(np.float64) - a0) / h
        y = (verts[:, :, ib].astype(np.float64) - b0) / h
        if not (np.all(np.isfinite(x)) and np.all(np.isfinite(y))):
            return False

        i_lo = np.maximum(0, np.ceil(x.min(axis=1) - 0.5).astype(np.int64))
        i_hi = np.minimum(na - 1, np.floor(x.max(axis=1) - 0.5).astype(np.int64))
        j_lo = np.maximum(0, np.ceil(y.min(axis=1) - 0.5).astype(np.int64))
        j_hi = np.minimum(nb - 1, np.floor(y.max(axis=1) - 0.5).astype(np.int64))
        valid = (i_lo <= i_hi) & (j_lo <= j_hi)
        if not np.any(valid):
            continue

        x = x[valid]
        y = y[valid]
        i_lo = i_lo[valid]
        i_hi = i_hi[valid]
        j_lo = j_lo[valid]
        j_hi = j_hi[valid]

        x0, x1, x2 = x[:, 0], x[:, 1], x[:, 2]
        y0, y1, y2 = y[:, 0], y[:, 1], y[:, 2]
        det = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
        nonzero = det != 0.0
        if not np.any(nonzero):
            continue

        x0, x1, x2 = x0[nonzero], x1[nonzero], x2[nonzero]
        y0, y1, y2 = y0[nonzero], y1[nonzero], y2[nonzero]
        i_lo, i_hi = i_lo[nonzero], i_hi[nonzero]
        j_lo, j_hi = j_lo[nonzero], j_hi[nonzero]
        det = det[nonzero]

        single = (i_lo == i_hi) & (j_lo == j_hi)
        if np.any(single):
            px = i_lo[single] + 0.5 - x2[single]
            py = j_lo[single] + 0.5 - y2[single]
            hit = _inside_np(px, py, x0[single], y0[single], x1[single], y1[single],
                             x2[single], y2[single], det[single])
            if np.any(hit):
                mask_2d[i_lo[single][hit], j_lo[single][hit]] = 1

        multi = ~single
        if np.any(multi):
            if diff is None:
                diff = np.zeros(na * (nb + 1), dtype=np.int32)
            _rasterize_strips_np(
                np, diff, nb,
                x0[multi], y0[multi], x1[multi], y1[multi], x2[multi], y2[multi],
                i_lo[multi], i_hi[multi], j_lo[multi], j_hi[multi], det[multi],
            )

    if diff is not None:
        covered = np.cumsum(diff.reshape(na, nb + 1), axis=1)[:, :nb] > 0
        mask_2d[covered] = 1

    return True


def frontal_mask(
    paths: Iterable[str | Path],
    axes: tuple[int, int],
    window: tuple[float, float, float, float],
    pixels_across: int = DEFAULT_PIXELS_ACROSS,
) -> tuple[bytearray, float]:
    """The raster behind :func:`frontal_area`: ``(mask, pixel size)``, one byte per pixel, 1 when covered.

    The mask is column-major on the window: pixel ``(i, j)`` (``i`` along ``axes[0]``) is
    ``mask[i * nb + j]`` with ``nb = ceil((b_max - b_min) / pixel)``. Empty for an empty window.
    """
    ia, ib = axes
    a0, a1, b0, b1 = (float(v) for v in window)
    if not (a1 > a0 and b1 > b0):
        return bytearray(), 0.0
    h = max(a1 - a0, b1 - b0) / max(int(pixels_across), 1)
    na, nb = max(1, math.ceil((a1 - a0) / h)), max(1, math.ceil((b1 - b0) / h))
    mask = bytearray(na * nb)
    ones = b"\x01" * nb
    for path in paths:
        p = Path(path)
        if _stl_mod._np is not None and is_binary_stl(p):
            if _rasterize_binary_np(mask, na, nb, p, ia, ib, a0, b0, h):
                continue
        for tri in iter_triangles(p):
            # Pixel coordinates; pixel (i, j) has its centre at (i + 0.5, j + 0.5).
            _fill_triangle(mask, na, nb, ones,
                           (tri[0][ia] - a0) / h, (tri[0][ib] - b0) / h,
                           (tri[1][ia] - a0) / h, (tri[1][ib] - b0) / h,
                           (tri[2][ia] - a0) / h, (tri[2][ib] - b0) / h)
    return mask, h


def frontal_area(
    paths: Iterable[str | Path],
    axes: tuple[int, int],
    window: tuple[float, float, float, float],
    pixels_across: int = DEFAULT_PIXELS_ACROSS,
) -> float:
    """Projected area (m²) of the surfaces in ``paths`` inside ``window``.

    ``axes`` are the two coordinate indices spanning the projection plane (lateral, up) and
    ``window`` is ``(a_min, a_max, b_min, b_max)`` on them: the body's extent clipped to the domain.
    """
    mask, h = frontal_mask(paths, axes, window, pixels_across)
    return mask.count(1) * h * h


# Studio requests and a background measurement can update the same cache file at once.
_cache_lock = threading.Lock()


def _cache_key(paths: list[Path], axes, window, pixels_across: int) -> str:
    parts = [f"{p}|{p.stat().st_size}|{p.stat().st_mtime_ns}" for p in paths]
    parts.append(f"{tuple(axes)}|{tuple(round(float(v), 6) for v in window)}|{int(pixels_across)}")
    return hashlib.sha1("\n".join(parts).encode()).hexdigest()


def _read_cache(cache_file: Path) -> dict:
    try:
        cache = json.loads(cache_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return cache if isinstance(cache, dict) else {}


def lookup_frontal_area(
    paths: Iterable[str | Path],
    axes: tuple[int, int],
    window: tuple[float, float, float, float],
    cache_file: str | Path,
    pixels_across: int = DEFAULT_PIXELS_ACROSS,
) -> float | None:
    """The area :func:`cached_frontal_area` has remembered for these inputs, or None: never measures."""
    key = _cache_key([Path(p).resolve() for p in paths], axes, window, pixels_across)
    hit = _read_cache(Path(cache_file)).get(key)
    return float(hit) if isinstance(hit, (int, float)) else None


def cached_frontal_area(
    paths: Iterable[str | Path],
    axes: tuple[int, int],
    window: tuple[float, float, float, float],
    cache_file: str | Path,
    pixels_across: int = DEFAULT_PIXELS_ACROSS,
) -> float:
    """:func:`frontal_area`, remembered in ``cache_file`` (JSON) per file version and window.

    The key is each file's absolute path, size and modification time plus the projection axes,
    window and resolution, so an edited STL or a different domain is measured again. A missing or
    unreadable cache is not an error: the area is measured and the cache rewritten. Case generation
    and the Studio share one cache (``cases/.cache/frontal_area.json``), so each file version is
    measured once for both.
    """
    paths = [Path(p).resolve() for p in paths]
    key = _cache_key(paths, axes, window, pixels_across)
    cache_file = Path(cache_file)
    hit = _read_cache(cache_file).get(key)
    if isinstance(hit, (int, float)):
        return float(hit)
    area = frontal_area(paths, axes, window, pixels_across)
    with _cache_lock:
        cache = _read_cache(cache_file)  # again: another writer may have added entries meanwhile
        cache[key] = area
        try:
            cache_file.parent.mkdir(parents=True, exist_ok=True)
            tmp = cache_file.with_name(f"{cache_file.name}.{os.getpid()}.{threading.get_ident()}.part")
            tmp.write_text(json.dumps(cache), encoding="utf-8")
            tmp.replace(cache_file)
        except OSError:
            pass  # a read-only project still gets the area, just not the cache
    return area


__all__ = ["DEFAULT_PIXELS_ACROSS", "cached_frontal_area", "frontal_area", "frontal_mask", "lookup_frontal_area"]
