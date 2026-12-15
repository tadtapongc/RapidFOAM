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

from rapidfoam.geometry.preview import iter_triangles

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
        for tri in iter_triangles(Path(path)):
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
