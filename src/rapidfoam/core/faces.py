"""Boundary face-role assignment (extracted from geometry.py, Phase 1c)."""

from __future__ import annotations

import math
from typing import Any, Mapping

from rapidfoam.core.axes import flow_axis_index_sign, up_axis_index


def effective_ground_mode(cfg: Mapping[str, Any]) -> str:
    """Return the active ground BC mode: ``'moving'``, ``'fixed'``, or ``'slip'``."""
    flow = cfg.get("flow")
    if not isinstance(flow, Mapping):
        return "moving"
    raw_mode = flow.get("ground_mode")
    if isinstance(raw_mode, str) and raw_mode.strip():
        return raw_mode.strip().lower()
    return "moving" if flow.get("ground", True) else "slip"


def ground_no_slip_start(cfg: Mapping[str, Any]) -> float | None:
    """Return the flow-axis coordinate (m) where no-slip ground starts, or ``None``."""
    flow = cfg.get("flow")
    if not isinstance(flow, Mapping):
        return None
    val = flow.get("ground_no_slip_start")
    if val is None or isinstance(val, bool) or not isinstance(val, (int, float)):
        return None
    fval = float(val)
    return fval if math.isfinite(fval) else None


def ground_upstream_patch(cfg: Mapping[str, Any]) -> str | None:
    """Return the upstream slip ground patch name when split floor is active, else ``None``."""
    if ground_no_slip_start(cfg) is None or effective_ground_mode(cfg) == "slip":
        return None
    patches = cfg.get("patches")
    ground = patches.get("ground", "ground") if isinstance(patches, Mapping) else "ground"
    return f"{ground}_upstream"


def _finite_vector(value: Any) -> list[float] | None:
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        return None
    if not all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in value):
        return None
    return [float(v) for v in value]


def ground_belt_box(cfg: Mapping[str, Any]) -> dict[str, list[float]] | None:
    """Return the moving-belt box ``{"min", "max"}`` (metres) from ``flow.belt``, or ``None``.

    Only the two in-plane axes of the box are used; its up-axis extent is ignored and
    replaced by a slab around the ground plane when the faces are selected.
    """
    flow = cfg.get("flow")
    if not isinstance(flow, Mapping):
        return None
    belt = flow.get("belt")
    if not isinstance(belt, Mapping):
        return None
    lo, hi = _finite_vector(belt.get("min")), _finite_vector(belt.get("max"))
    if lo is None or hi is None:
        return None
    return {"min": lo, "max": hi}


def ground_belt_patch(cfg: Mapping[str, Any]) -> str | None:
    """Return the moving-belt patch name (``<ground>_belt``) when a belt is set, else ``None``."""
    if ground_belt_box(cfg) is None or effective_ground_mode(cfg) == "slip":
        return None
    patches = cfg.get("patches")
    ground = patches.get("ground", "ground") if isinstance(patches, Mapping) else "ground"
    return f"{ground}_belt"


def patch_role(patches: Mapping[str, str], patch_name: str) -> str:
    """Resolve a patch name to its configured boundary role."""
    for role, name in patches.items():
        if patch_name == name:
            return role
    return {"farField": "walls"}.get(patch_name, patch_name)


def face_role(cfg: dict[str, Any], patch_name: str) -> str:
    """Resolve a patch name to its configured boundary role."""
    return patch_role(cfg["patches"], patch_name)


def face_assignments(cfg: dict[str, Any]) -> dict[str, str]:
    """Resolve the six faces once for domain sizing and every writer."""
    patches = cfg["patches"]
    if "domain_faces" in cfg:
        return {direction: patches.get(face_role(cfg, name), name)
                for direction, name in cfg["domain_faces"].items()}
    flow_idx, flow_sign = flow_axis_index_sign(cfg)
    up_idx = up_axis_index(cfg)
    lateral_idx = next(i for i in range(3) if i not in (flow_idx, up_idx))
    faces = {sign + axis: patches["walls"] for axis in "xyz" for sign in "-+"}
    faces[("-" if flow_sign > 0 else "+") + "xyz"[flow_idx]] = patches["inlet"]
    faces[("+" if flow_sign > 0 else "-") + "xyz"[flow_idx]] = patches["outlet"]
    faces["-" + "xyz"[up_idx]] = (
        patches["walls"] if effective_ground_mode(cfg) == "slip" else patches["ground"]
    )
    faces["-" + "xyz"[lateral_idx]] = patches["symmetry"]
    return faces


__all__ = [
    "effective_ground_mode",
    "face_assignments",
    "face_role",
    "ground_belt_box",
    "ground_belt_patch",
    "ground_no_slip_start",
    "ground_upstream_patch",
    "patch_role",
]
