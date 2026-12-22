"""Wheel treatment during case generation: rotation settings and tyre contact plinths.

Called by :func:`rapidfoam.casegen.builder.build_case` only when the opt-in ``wheels``
section is present, so default output is unchanged. Results are stored in the derived
config (``wheel_motion``, ``contact_plinths``) for the field writers and the
``case_config.json`` snapshot.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Mapping

from rapidfoam.core.faces import effective_ground_mode, face_assignments, ground_belt_box
from rapidfoam.core.wheels import (
    DEFAULT_PLINTH_HEIGHT_FRACTION,
    PLINTH_CELLS_ACROSS,
    contact_settings,
    frame,
    plinth_patch_name,
    wheel_parts,
)
from rapidfoam.geometry.contact import contact_plinths
from rapidfoam.geometry.stl import write_stl


def ground_coordinate(cfg: Mapping[str, Any]) -> float | None:
    """Up-axis coordinate of the ground plane (the domain's lower up face), or ``None``."""
    fr = frame(cfg)
    ui = fr["up_index"]
    patches = cfg.get("patches", {})
    faces = face_assignments(cfg)  # type: ignore[arg-type]
    if faces.get(f"-{'xyz'[ui]}") != patches.get("ground"):
        return None
    box = cfg.get("domain_box")
    if not isinstance(box, Mapping):
        return None
    return float(box["min"][ui])


def tyre_radius(cfg: Mapping[str, Any], part: Mapping[str, Any], bbox: Any) -> float | None:
    """The part's explicit ``radius``, else half the STL's up-axis height.

    Half the height holds also for an STL with several wheels in a row.
    """
    radius = part.get("radius")
    if radius is None and bbox is not None:
        ui = frame(cfg)["up_index"]
        radius = 0.5 * (float(bbox[1][ui]) - float(bbox[0][ui]))
    return float(radius) if radius is not None and radius > 0 else None


def plinth_height(cfg: Mapping[str, Any], radius: float | None) -> float | None:
    """Plinth height: ``wheels.contact.height`` or a fixed fraction of the tyre radius."""
    explicit = contact_settings(cfg)["height"]
    if explicit is not None:
        return float(explicit)
    return DEFAULT_PLINTH_HEIGHT_FRACTION * radius if radius else None


def contact_refinement_level(cfg: Mapping[str, Any], base_cell: float, height: float) -> int:
    """Refinement level at the contact: explicit, or the coarsest with the plinth >= 3 cells tall."""
    explicit = contact_settings(cfg)["refinement_level"]
    if explicit is not None:
        return int(explicit)
    if base_cell <= 0 or height <= 0:
        return 0
    return max(0, math.ceil(math.log2(base_cell * PLINTH_CELLS_ACROSS / height) - 1e-9))


def _inside_belt(cfg: Mapping[str, Any], lo: list[float], hi: list[float]) -> bool:
    belt = ground_belt_box(cfg)
    if belt is None:
        return False
    fr = frame(cfg)
    for i in (fr["flow_index"], fr["lateral_index"]):
        bl, bh = min(belt["min"][i], belt["max"][i]), max(belt["min"][i], belt["max"][i])
        if lo[i] < bl or hi[i] > bh:
            return False
    return True


def build_contact_plinths(
    cfg: dict[str, Any],
    stl_files: Mapping[str, Path],
    bboxes: Mapping[str, Any],
    base_cell: float,
) -> tuple[list[dict[str, Any]], list[str]]:
    """Derive the contact plinths of every wheel part; return ``(plinths, warnings)``.

    Each plinth entry (one per wheel part with a footprint) holds the patch name, the
    BC mode of its walls (``moving`` when the floor under it moves), height, refinement
    level, the footprints' boxes and the prism triangles (removed before the config
    snapshot is written). Raises ``ValueError`` on a user-facing error.
    """
    warnings: list[str] = []
    if not contact_settings(cfg)["plinth"]:
        return [], warnings
    ground = ground_coordinate(cfg)
    if ground is None:
        raise ValueError("wheels.contact.plinth needs a ground face on the lower side of the up axis")
    fr = frame(cfg)
    ground_mode_moving = effective_ground_mode(cfg) == "moving"
    plinths: list[dict[str, Any]] = []
    for part in wheel_parts(cfg):
        stem = part["stl"]
        if stem not in stl_files:
            continue
        radius = tyre_radius(cfg, part, bboxes.get(stem))
        height = plinth_height(cfg, radius)
        if height is None or height <= 0:
            raise ValueError(f"wheels: cannot derive the contact plinth height for '{stem}'")
        footprints = contact_plinths(
            stl_files[stem],
            flow_index=fr["flow_index"],
            lateral_index=fr["lateral_index"],
            up_index=fr["up_index"],
            ground=ground,
            height=height,
            radius=radius,
        )
        if not footprints:
            warnings.append(
                f"wheels: '{stem}' does not come within {height * 1000:.2f} mm of the ground; "
                "no contact plinth generated"
            )
            continue
        if ground_mode_moving:
            moving = True
        else:
            inside = [_inside_belt(cfg, fp["min"], fp["max"]) for fp in footprints]
            moving = all(inside)
            if any(inside) and not moving:
                warnings.append(
                    f"wheels: '{stem}' has contact patches both on and off the moving belt; "
                    "its plinth walls are treated as fixed"
                )
        level = contact_refinement_level(cfg, base_cell, height)
        triangles = [t for fp in footprints for t in fp["triangles"]]
        plinths.append({
            "patch": plinth_patch_name(cfg, stem),
            "wheel": stem,
            "mode": "moving" if moving else "fixed",
            "height": height,
            "level": level,
            "footprints": [
                {"min": [round(v, 6) for v in fp["min"]], "max": [round(v, 6) for v in fp["max"]]}
                for fp in footprints
            ],
            "triangles": triangles,
        })
    return plinths, warnings


def add_plinths_to_mesh(cfg: dict[str, Any], plinths: list[dict[str, Any]]) -> None:
    """Add each plinth surface and a refinement box around each footprint to ``cfg['mesh_params']``.

    The box spans the footprint plus five plinth heights on each side, from one height
    below the ground to three above it (the plinth walls and the tyre just above them).
    """
    if not plinths:
        return
    fr = frame(cfg)
    fi, li, ui = fr["flow_index"], fr["lateral_index"], fr["up_index"]
    mesh = cfg["mesh_params"]
    regions = list(mesh.get("refinement_regions", []))
    surface_levels = dict(mesh.get("surface_levels") or {})
    layer_overrides = dict(mesh.get("layer_overrides") or {})
    layers = cfg.get("layers", {})
    ground_layers = int(layers.get("ground_n_layers", 0) or 0) if layers.get("ground_layers") else 0
    ground_layers = min(ground_layers, int(layers.get("n_layers", 0) or 0))  # as the ground patch itself
    for plinth in plinths:
        h = float(plinth["height"])
        level = int(plinth["level"])
        for k, fp in enumerate(plinth["footprints"], start=1):
            lo, hi = list(fp["min"]), list(fp["max"])
            for i in (fi, li):
                lo[i] -= 5.0 * h
                hi[i] += 5.0 * h
            ground = fp["min"][ui]
            lo[ui], hi[ui] = ground - h, ground + 3.0 * h
            regions.append({
                "name": f"{plinth['patch']}_box{k}",
                "min": [round(v, 6) for v in lo],
                "max": [round(v, 6) for v in hi],
                "level": level,
            })
        surface_levels[plinth["patch"]] = {"surface_level": [level, level], "edge_level": level}
        layer_overrides[plinth["patch"]] = ground_layers
    mesh["refinement_regions"] = regions
    mesh["surface_levels"] = surface_levels
    mesh["layer_overrides"] = layer_overrides


def write_plinth_stls(plinths: list[dict[str, Any]], tri_dir: Path) -> None:
    """Write each plinth as ``constant/triSurface/<patch>.stl``."""
    for plinth in plinths:
        write_stl(tri_dir / f"{plinth['patch']}.stl", plinth["patch"], plinth["triangles"])


def plinth_summary(plinths: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Plinth records for the config snapshot (without the triangles)."""
    return [{k: v for k, v in p.items() if k != "triangles"} for p in plinths]


__all__ = [
    "add_plinths_to_mesh",
    "build_contact_plinths",
    "contact_refinement_level",
    "ground_coordinate",
    "plinth_height",
    "plinth_summary",
    "tyre_radius",
    "write_plinth_stls",
]
