"""Frontal (projected) area of a set of STL surfaces, for sizing the domain by blockage.

The body is projected onto the plane normal to the flow and the union of the projected triangles
is rasterised: a pixel counts when its centre lies inside any triangle. Overlapping parts (a body
and its wheels) are counted once, and the area can be clipped to the part of the plane inside the
domain (a full-width STL cut by a symmetry plane, or anything below the ground). The STLs are
streamed, so a 2 GB car never sits in memory. Pure Python: about 1 µs per triangle smaller than a
pixel, more for large ones.

Accuracy: the error comes from pixels along the silhouette, about (perimeter × pixel) / 2 at worst
and much less on average since cut pixels are counted by their centres; 1,000 pixels across keeps
it well under 1 % for a car or an Ahmed body. Features thinner than a pixel can be missed.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path
from typing import Iterable

from rapidfoam.geometry.preview import iter_triangles

DEFAULT_PIXELS_ACROSS = 1000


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
    ia, ib = axes
    a0, a1, b0, b1 = (float(v) for v in window)
    if not (a1 > a0 and b1 > b0):
        return 0.0
    h = max(a1 - a0, b1 - b0) / max(int(pixels_across), 1)
    na, nb = max(1, math.ceil((a1 - a0) / h)), max(1, math.ceil((b1 - b0) / h))
    mask = bytearray(na * nb)
    for path in paths:
        for tri in iter_triangles(Path(path)):
            # Pixel coordinates; pixel (i, j) has its centre at (i + 0.5, j + 0.5).
            x0, y0 = (tri[0][ia] - a0) / h, (tri[0][ib] - b0) / h
            x1, y1 = (tri[1][ia] - a0) / h, (tri[1][ib] - b0) / h
            x2, y2 = (tri[2][ia] - a0) / h, (tri[2][ib] - b0) / h
            i_lo = max(0, math.ceil(min(x0, x1, x2) - 0.5))
            i_hi = min(na - 1, math.floor(max(x0, x1, x2) - 0.5))
            if i_lo > i_hi:
                continue
            j_lo = max(0, math.ceil(min(y0, y1, y2) - 0.5))
            j_hi = min(nb - 1, math.floor(max(y0, y1, y2) - 0.5))
            if j_lo > j_hi:
                continue
            det = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
            if det == 0.0:
                continue  # edge-on: no projected area
            for i in range(i_lo, i_hi + 1):
                px = i + 0.5 - x2
                row = i * nb
                for j in range(j_lo, j_hi + 1):
                    py = j + 0.5 - y2
                    l1 = ((y1 - y2) * px + (x2 - x1) * py) / det
                    if l1 < 0.0:
                        continue
                    l2 = ((y2 - y0) * px + (x0 - x2) * py) / det
                    if l2 >= 0.0 and l1 + l2 <= 1.0:
                        mask[row + j] = 1
    return sum(mask) * h * h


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
    unreadable cache is not an error: the area is measured and the cache rewritten.
    """
    paths = [Path(p).resolve() for p in paths]
    parts = [f"{p}|{p.stat().st_size}|{p.stat().st_mtime_ns}" for p in paths]
    parts.append(f"{tuple(axes)}|{tuple(round(float(v), 6) for v in window)}|{int(pixels_across)}")
    key = hashlib.sha1("\n".join(parts).encode()).hexdigest()
    cache_file = Path(cache_file)
    try:
        cache = json.loads(cache_file.read_text(encoding="utf-8"))
        if not isinstance(cache, dict):
            cache = {}
    except (OSError, ValueError):
        cache = {}
    if isinstance(cache.get(key), (int, float)):
        return float(cache[key])
    area = frontal_area(paths, axes, window, pixels_across)
    cache[key] = area
    try:
        cache_file.parent.mkdir(parents=True, exist_ok=True)
        tmp = cache_file.with_name(f"{cache_file.name}.{os.getpid()}.part")
        tmp.write_text(json.dumps(cache), encoding="utf-8")
        tmp.replace(cache_file)
    except OSError:
        pass  # a read-only project still gets the area, just not the cache
    return area


__all__ = ["DEFAULT_PIXELS_ACROSS", "cached_frontal_area", "frontal_area"]
