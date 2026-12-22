"""Domain bounding-box derivation (moved from geometry.py, Phase 2)."""

from __future__ import annotations

import math
from typing import Any

from rapidfoam.core.axes import flow_axis_index_sign, up_axis_index
from rapidfoam.core.faces import face_assignments, face_role
from rapidfoam.geometry.stl import BBox

# Small distance the ground patch is embedded below the configured plane so the
# moving-ground wall reliably cuts the background mesh. Shared by the domain
# sizing and the ground-layer clearance guard so they stay consistent.
GROUND_EMBED = 0.01

# Default auto-domain padding multipliers per fidelity:
# (upstream_factor, downstream_factor, lateral_factor, top_factor).
# Unified across all fidelities so fast/standard/fine solve the same virtual
# wind tunnel without introducing blockage drift between presets.
DOMAIN_PADDING_FACTORS: dict[str, tuple[int, int, int, int]] = {
    "fast": (4, 8, 4, 4),
    "standard": (4, 8, 4, 4),
    "fine": (4, 8, 4, 4),
}


def compute_domain_box(
    cfg: dict[str, Any], combined_bounds: BBox, frontal_area: float | None = None
) -> dict[str, list[float]]:
    """Compute domain bounding box from STL bounds.

    Uses generous padding to avoid blockage effects (unified across fidelities;
    overridable via ``domain.*_factor``):
      - Upstream: 4× geometry length (L)
      - Downstream: 8× geometry length (L)
      - Top (and bottom in free air): 4× geometry height (H)
      - Lateral sides: 4× geometry width (W, or half-width from symmetry plane)
      - Ground at smin[up_idx] (for ground vehicles)
      - Symmetry at lateral=smin[lateral_idx] if symmetry face, else padded

    With ``domain.blockage`` set (opt-in, off by default) and ``frontal_area`` given (the body's
    projected area inside the domain, m²), the side and top walls move further out when needed so
    that frontal area / domain cross-section ≤ ``domain.blockage``; see :func:`blockage_clearance`.

    Returns:
        {"min": [x,y,z], "max": [x,y,z]}
    """
    smin, smax = combined_bounds
    extents = [smax[i] - smin[i] for i in range(3)]

    flow_idx, flow_sign = flow_axis_index_sign(cfg)
    up_idx = up_axis_index(cfg)
    lateral_idx = next(i for i in range(3) if i != flow_idx and i != up_idx)

    # Padding factors (unified 4/8/4/4 across fidelities; override via domain.*_factor)
    fidelity = cfg.get("fidelity", "standard")
    default_up, default_down, default_lat, default_top = DOMAIN_PADDING_FACTORS.get(
        fidelity, DOMAIN_PADDING_FACTORS["standard"]
    )

    upstream = cfg.get("domain", {}).get("upstream_factor", default_up)
    downstream = cfg.get("domain", {}).get("downstream_factor", default_down)
    lateral = cfg.get("domain", {}).get("lateral_factor", default_lat)
    top = cfg.get("domain", {}).get("top_factor", default_top)

    dmin = [0.0] * 3
    dmax = [0.0] * 3

    # Flow axis
    flow_extent = max(extents[flow_idx], 0.1)
    if flow_sign > 0:
        dmin[flow_idx] = smin[flow_idx] - flow_extent * upstream
        dmax[flow_idx] = smax[flow_idx] + flow_extent * downstream
    else:
        dmin[flow_idx] = smin[flow_idx] - flow_extent * downstream
        dmax[flow_idx] = smax[flow_idx] + flow_extent * upstream

    # Up axis: ground plane for vehicles, or open air padding for airplanes/free-flight
    up_extent = max(extents[up_idx], 0.1)
    domain_faces = {d: face_role(cfg, name) for d, name in face_assignments(cfg).items()}
    up_min_key = f"-{'xyz'[up_idx]}"
    is_ground = "ground" in domain_faces.get(up_min_key, "").lower()

    ground_coord = cfg.get("ground_plane")
    if ground_coord is not None and is_ground:  # without a ground face it is not the domain floor
        dmin[up_idx] = float(ground_coord)
    elif "ground_clearance" in cfg and cfg["ground_clearance"] is not None and is_ground:
        dmin[up_idx] = smin[up_idx] - float(cfg["ground_clearance"])
    elif is_ground:
        dmin[up_idx] = smin[up_idx]  # ground plane touches bottom of car
    else:
        # Airborne / airplane: open atmosphere below aircraft
        bottom_factor = cfg.get("domain", {}).get("bottom_factor", top)
        dmin[up_idx] = smin[up_idx] - up_extent * bottom_factor

    dmax[up_idx] = smax[up_idx] + up_extent * top

    # Lateral axis
    lat_extent = max(extents[lateral_idx], 0.1)
    lateral_min_key = f"-{'xyz'[lateral_idx]}"
    is_symmetry = "symmetry" in domain_faces.get(lateral_min_key, "").lower()

    # Centerline / symmetry plane coordinate (supports planes not at 0)
    sym_coord = cfg.get("symmetry_plane")
    if sym_coord is None:
        sym_coord = cfg.get("centerline")

    if is_symmetry:
        if sym_coord is not None:
            dmin[lateral_idx] = float(sym_coord)
            car_half_width = max(0.1, smax[lateral_idx] - float(sym_coord))
            dmax[lateral_idx] = smax[lateral_idx] + car_half_width * lateral
        elif abs(smin[lateral_idx]) < 0.05:
            dmin[lateral_idx] = 0.0
            dmax[lateral_idx] = smax[lateral_idx] + lat_extent * lateral
        else:
            dmin[lateral_idx] = smin[lateral_idx]
            dmax[lateral_idx] = smax[lateral_idx] + lat_extent * lateral
    else:
        dmin[lateral_idx] = smin[lateral_idx] - lat_extent * lateral
        dmax[lateral_idx] = smax[lateral_idx] + lat_extent * lateral

    # The positive-face variants retain the half-model on the opposite side.
    if domain_faces.get(f"+{'xyz'[up_idx]}") == "ground":
        dmin[up_idx] = smin[up_idx] - up_extent * cfg.get("domain", {}).get("bottom_factor", top)
        dmax[up_idx] = (float(ground_coord) if ground_coord is not None else
                        smax[up_idx] + float(cfg.get("ground_clearance") or 0))
    if domain_faces.get(f"+{'xyz'[lateral_idx]}") == "symmetry":
        edge = smax[lateral_idx]
        plane = (float(sym_coord) if sym_coord is not None else
                 0.0 if abs(edge) < 0.05 else edge)
        width = max(0.1, plane - smin[lateral_idx]) if sym_coord is not None else lat_extent
        dmax[lateral_idx] = plane
        dmin[lateral_idx] = smin[lateral_idx] - width * lateral

    blockage = cfg.get("domain", {}).get("blockage")
    if blockage and frontal_area:
        roles = {d: face_role(cfg, name) for d, name in face_assignments(cfg).items()}
        _apply_blockage(dmin, dmax, smin, smax, (lateral_idx, up_idx), roles, float(frontal_area), float(blockage))

    return {
        "min": [round(v, 4) for v in dmin],
        "max": [round(v, 4) for v in dmax],
    }


def blockage_clearance(widths: tuple[float, float], padded: tuple[int, int], target_area: float) -> float:
    """Wall clearance ``p`` that gives a cross-section of ``target_area``.

    ``widths`` are the body's extents across the flow (lateral, up) inside the domain and ``padded``
    how many walls each axis has (2, or 1 when a symmetry plane or the ground bounds it). Every
    padded wall sits ``p`` from the body, the same clearance on the sides and the top, so
    ``(w + n_w p)(h + n_h p) = target_area``. Returns 0 when the body already fills it.
    """
    (w, h), (nw, nh) = widths, padded
    a, b, c = nw * nh, nw * h + nh * w, w * h - target_area
    if c >= 0:
        return 0.0
    return (-b + math.sqrt(b * b - 4 * a * c)) / (2 * a)


def _apply_blockage(dmin: list[float], dmax: list[float], smin, smax, axes: tuple[int, int],
                    roles: dict[str, str], area: float, blockage: float) -> None:
    """Move padded side/top walls out (never in) so ``area / cross-section <= blockage``."""
    walls = []  # (axis, sign) of every wall that is padded, i.e. not a symmetry plane or the ground
    widths = []
    for idx in axes:
        lo, hi = max(smin[idx], dmin[idx]), min(smax[idx], dmax[idx])
        widths.append(max(hi - lo, 0.0))
        for sign in "-+":
            if roles.get(f"{sign}{'xyz'[idx]}") not in ("symmetry", "ground"):
                walls.append((idx, sign))
    counts = tuple(max(1, sum(1 for i, _ in walls if i == idx)) for idx in axes)
    p = blockage_clearance((widths[0], widths[1]), (counts[0], counts[1]), area / blockage)
    for idx, sign in walls:
        if sign == "-":
            dmin[idx] = min(dmin[idx], smin[idx] - p)
        else:
            dmax[idx] = max(dmax[idx], smax[idx] + p)


__all__ = ["DOMAIN_PADDING_FACTORS", "GROUND_EMBED", "blockage_clearance", "compute_domain_box"]
