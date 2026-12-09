"""Context the mesh writers need that is not part of mesh derivation.

Keeps the writers free of raw ``cfg`` indexing: STL names, boundary patches,
the resolved face map, snappy quality controls and the flow/up/lateral axis
indices are resolved once by :func:`build_mesh_context`.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from rapidfoam.core.axes import flow_axis_index_sign, up_axis_index
from rapidfoam.core.faces import (
    effective_ground_mode,
    face_assignments,
    ground_belt_box,
    ground_belt_patch,
    ground_no_slip_start,
    ground_upstream_patch,
)


@dataclass(frozen=True)
class MeshContext:
    stl_names: tuple[str, ...]
    patches: Mapping[str, str]
    faces: Mapping[str, str]
    snap: Mapping[str, Any]
    quality: Mapping[str, Any]
    flow_index: int
    flow_sign: int
    up_index: int
    lateral_index: int
    ground_mode: str = "moving"
    ground_no_slip_start: float | None = None
    ground_upstream_patch: str | None = None
    ground_belt_box: Mapping[str, Any] | None = None
    ground_belt_patch: str | None = None


def build_mesh_context(
    cfg: dict[str, Any],
    *,
    stl_names: Sequence[str] | None = None,
) -> MeshContext:
    flow_index, flow_sign = flow_axis_index_sign(cfg)
    up_index = up_axis_index(cfg)
    lateral_index = next(i for i in range(3) if i not in (flow_index, up_index))
    names = tuple(stl_names if stl_names is not None else cfg.get("stl_names", []))
    # Generated tyre contact plinths (wheels.contact.plinth) are meshed like STL
    # surfaces but are not car parts, so they live outside stl_names.
    plinths = cfg.get("contact_plinths")
    if isinstance(plinths, list):
        names += tuple(
            p["patch"] for p in plinths
            if isinstance(p, Mapping) and isinstance(p.get("patch"), str) and p["patch"] not in names
        )
    return MeshContext(
        stl_names=names,
        patches=dict(cfg.get("patches", {})),
        faces=dict(face_assignments(cfg)),
        snap=dict(cfg.get("snap", {})),
        quality=dict(cfg.get("mesh_quality", {})),
        flow_index=flow_index,
        flow_sign=flow_sign,
        up_index=up_index,
        lateral_index=lateral_index,
        ground_mode=effective_ground_mode(cfg),
        ground_no_slip_start=ground_no_slip_start(cfg),
        ground_upstream_patch=ground_upstream_patch(cfg),
        ground_belt_box=ground_belt_box(cfg),
        ground_belt_patch=ground_belt_patch(cfg),
    )


__all__ = ["MeshContext", "build_mesh_context"]
