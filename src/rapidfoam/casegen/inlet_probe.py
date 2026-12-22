"""Stagnation-line inlet-turbulence probe location (plan Phase 1 step 8)."""

from __future__ import annotations

from typing import Any, Mapping

from rapidfoam.core.axes import flow_axis_index_sign, up_axis_index
from rapidfoam.core.faces import patch_role


def _symmetry_coordinate(cfg: Mapping[str, Any], lat_idx: int) -> float | None:
    """The symmetry plane's lateral coordinate: as configured, else the domain face it lies on."""
    for key in ("symmetry_plane", "centerline"):
        value = cfg.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return float(value)
    box, faces = cfg.get("domain_box"), cfg.get("domain_faces")
    if isinstance(box, Mapping) and isinstance(faces, Mapping):
        for sign, end in (("-", "min"), ("+", "max")):
            if patch_role(cfg.get("patches") or {}, faces.get(f"{sign}{'xyz'[lat_idx]}", "")) == "symmetry":
                return float(box[end][lat_idx])
    return None


def stagnation_probe(cfg: Mapping[str, Any], bounds: tuple[tuple[float, ...], tuple[float, ...]]) -> dict[str, Any]:
    """Probe point on the stagnation line one flow-direction length upstream of the body.

    The upstream face is the minimum flow-axis coordinate when the flow vector points
    along the positive axis, otherwise the maximum. Lateral coordinate is the
    symmetry plane when the case has one, else the body midpoint; vertical coordinate
    is the body midpoint. If the probe falls outside the derived domain box it is
    clamped just inside it and the actual upstream distance is recorded.
    """
    lo, hi = bounds
    flow_idx, flow_sign = flow_axis_index_sign(dict(cfg))
    up_idx = up_axis_index(dict(cfg))
    lat_idx = 3 - flow_idx - up_idx
    flow_len = float(hi[flow_idx]) - float(lo[flow_idx])
    front = float(lo[flow_idx]) if flow_sign > 0 else float(hi[flow_idx])
    loc = [0.0, 0.0, 0.0]
    loc[flow_idx] = front - flow_sign * flow_len
    sym = _symmetry_coordinate(cfg, lat_idx)
    loc[lat_idx] = sym if sym is not None else 0.5 * (float(lo[lat_idx]) + float(hi[lat_idx]))
    loc[up_idx] = 0.5 * (float(lo[up_idx]) + float(hi[up_idx]))
    clamped = False
    box = cfg.get("domain_box")
    if (isinstance(box, Mapping)
            and isinstance(box.get("min"), (list, tuple))
            and isinstance(box.get("max"), (list, tuple))):
        for i in range(3):
            bmin, bmax = float(box["min"][i]), float(box["max"][i])
            margin = 1e-6 * max(1.0, abs(bmax - bmin))
            if loc[i] < bmin + margin or loc[i] > bmax - margin:
                loc[i] = min(max(loc[i], bmin + margin), bmax - margin)
                clamped = True
    actual_distance = abs(float(loc[flow_idx]) - front)
    return {
        "location": [round(v, 6) for v in loc],
        "flow_length": round(flow_len, 6),
        "requested_upstream_distance": round(flow_len, 6),
        "upstream_distance": round(actual_distance, 6),
        "clamped_to_domain": clamped,
    }


__all__ = ["stagnation_probe"]
