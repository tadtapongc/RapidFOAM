"""Ground-gap refinement box: refine the gap between a body's underside and the ground.

Opt-in through ``mesh_params.ground_gap`` (off by default). The automatic gap
refinement (``auto_gap``) only sees gaps between refinement surfaces, and the
ground is a background-mesh patch, so without this box the gap under the front
of a body is refined only by the distance shells (the near-wake box starts at
0.6 of the flow length).

The box is built from named body parts (supports such as stilts or pins, wheels
and plinths are left out by not listing them), so its lowest point is the body,
not the ground:

* flow direction: the parts' front to rear;
* lateral: the parts' width plus ``LATERAL_PAD_FRACTION`` of it each side,
  clipped at a symmetry plane;
* up: from the ground to the highest point of the parts' underside over their
  footprint, capped at the lowest underside point plus ``height_cap_ratio`` of
  the parts' height.

The underside is found by casting vertical rays through a grid of
``grid`` columns over the footprint; each column keeps the lowest hit. The box is
applied only when the smallest body-to-ground gap is below ``max_gap_ratio`` of
the parts' flow length, so a wing far above the ground gets no box.
"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from rapidfoam.geometry.stl import Triangle

# Defaults for mesh_params.ground_gap (the option is off unless enabled).
GROUND_GAP_DEFAULTS: dict[str, Any] = {
    "enabled": False,
    "level": None,            # None: the bulk surface level (surface_level[0])
    "parts": None,            # None: every STL part except wheels
    "max_gap_ratio": 0.5,     # applied only when min gap / flow length < this
    "height_cap_ratio": 0.3,  # box top <= lowest underside + this x parts height
    "grid": [64, 32],         # underside sample columns (flow, lateral)
}

# Lateral margin each side, as a fraction of the parts' width (no metre floor,
# so the box scales with the model).
LATERAL_PAD_FRACTION = 0.15

REGION_NAME = "groundGapBox"


def ground_gap_settings(user_mesh: Mapping[str, Any]) -> dict[str, Any]:
    """``mesh_params.ground_gap`` merged over :data:`GROUND_GAP_DEFAULTS`."""
    raw = user_mesh.get("ground_gap")
    out = dict(GROUND_GAP_DEFAULTS)
    if isinstance(raw, Mapping):
        out.update({k: raw[k] for k in raw if k in GROUND_GAP_DEFAULTS and raw[k] is not None})
    return out


def underside_heights(
    triangles: Sequence[Triangle],
    flow_idx: int,
    lat_idx: int,
    up_idx: int,
    lo: Sequence[float],
    hi: Sequence[float],
    grid: Sequence[int],
) -> list[float]:
    """Lowest surface height in each grid column over the footprint ``lo``-``hi``.

    Columns are sampled at their centres; a column no triangle covers is left
    out. Only the flow and lateral components of ``lo`` / ``hi`` are used.
    """
    nf, nl = max(int(grid[0]), 1), max(int(grid[1]), 1)
    f0, l0 = float(lo[flow_idx]), float(lo[lat_idx])
    df = (float(hi[flow_idx]) - f0) / nf
    dl = (float(hi[lat_idx]) - l0) / nl
    if df <= 0 or dl <= 0:
        return []
    lowest: dict[tuple[int, int], float] = {}
    for tri in triangles:
        a, b, c = tri[1], tri[2], tri[3]
        ax, ay, az = a[flow_idx], a[lat_idx], a[up_idx]
        bx, by, bz = b[flow_idx], b[lat_idx], b[up_idx]
        cx, cy, cz = c[flow_idx], c[lat_idx], c[up_idx]
        det = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy)
        if abs(det) < 1e-18:
            continue  # vertical in projection: a ray cannot hit its interior
        i_min = max(int((min(ax, bx, cx) - f0) / df - 0.5), 0)
        i_max = min(int((max(ax, bx, cx) - f0) / df - 0.5) + 1, nf - 1)
        j_min = max(int((min(ay, by, cy) - l0) / dl - 0.5), 0)
        j_max = min(int((max(ay, by, cy) - l0) / dl - 0.5) + 1, nl - 1)
        for i in range(i_min, i_max + 1):
            px = f0 + (i + 0.5) * df
            for j in range(j_min, j_max + 1):
                py = l0 + (j + 0.5) * dl
                w1 = ((by - cy) * (px - cx) + (cx - bx) * (py - cy)) / det
                w2 = ((cy - ay) * (px - cx) + (ax - cx) * (py - cy)) / det
                w3 = 1.0 - w1 - w2
                if w1 < -1e-12 or w2 < -1e-12 or w3 < -1e-12:
                    continue
                z = w1 * az + w2 * bz + w3 * cz
                key = (i, j)
                if z < lowest.get(key, float("inf")):
                    lowest[key] = z
    return list(lowest.values())


def ground_gap_region(
    settings: Mapping[str, Any],
    parts: Mapping[str, Sequence[Triangle]],
    *,
    flow_idx: int,
    lat_idx: int,
    up_idx: int,
    ground_plane: float,
    box_bottom: float,
    symmetry_coord: float | None,
    default_level: int,
) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    """Build the ground-gap refinement region.

    Returns ``(region or None, info)``; ``info`` records the decision and the
    measured gap so the case snapshot shows why the box was or was not added.
    """
    tris = [t for name in sorted(parts) for t in parts[name]]
    info: dict[str, Any] = {"parts": sorted(parts), "applied": False}
    if not tris:
        info["reason"] = "no triangles in the named parts"
        return None, info
    lo = [min(min(t[k][d] for k in (1, 2, 3)) for t in tris) for d in range(3)]
    hi = [max(max(t[k][d] for k in (1, 2, 3)) for t in tris) for d in range(3)]
    flow_len = hi[flow_idx] - lo[flow_idx]
    height = hi[up_idx] - lo[up_idx]
    heights = underside_heights(tris, flow_idx, lat_idx, up_idx, lo, hi, settings["grid"])
    if not heights or flow_len <= 0:
        info["reason"] = "no underside found"
        return None, info
    low, high = min(heights), max(heights)
    min_gap = low - float(ground_plane)
    ratio = min_gap / flow_len
    info.update(min_gap=round(min_gap, 6), gap_ratio=round(ratio, 6),
                underside_low=round(low, 6), underside_high=round(high, 6))
    if ratio >= float(settings["max_gap_ratio"]):
        info["reason"] = f"gap / flow length {ratio:.3g} >= max_gap_ratio {float(settings['max_gap_ratio']):g}"
        return None, info
    top = min(high, low + float(settings["height_cap_ratio"]) * height)
    if top <= box_bottom:
        info["reason"] = "underside at or below the ground"
        return None, info
    width = hi[lat_idx] - lo[lat_idx]
    box_min, box_max = list(lo), list(hi)
    box_min[lat_idx] -= LATERAL_PAD_FRACTION * width
    box_max[lat_idx] += LATERAL_PAD_FRACTION * width
    if symmetry_coord is not None:
        box_min[lat_idx] = max(box_min[lat_idx], float(symmetry_coord))
    box_min[up_idx], box_max[up_idx] = float(box_bottom), top
    level = settings.get("level")
    level = int(default_level if level is None else level)
    info.update(applied=True, top=round(top, 6), level=level, capped=top < high)
    region = {
        "name": REGION_NAME,
        "min": [round(v, 6) for v in box_min],
        "max": [round(v, 6) for v in box_max],
        "level": level,
    }
    return region, info


__all__ = [
    "GROUND_GAP_DEFAULTS",
    "LATERAL_PAD_FRACTION",
    "REGION_NAME",
    "ground_gap_region",
    "ground_gap_settings",
    "underside_heights",
]
