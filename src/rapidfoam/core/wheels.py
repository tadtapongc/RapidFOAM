"""Wheel settings shared by generation and measurement: rotation, contact plinths, force basis.

``wheels`` is an opt-in config section (absent = no wheel treatment, output unchanged)::

    "wheels": {
        "parts": ["wheel_fl", {"stl": "wheel_rl", "radius": 0.26}],
        "include_in_forces": true,
        "contact": {"plinth": false, "height": null, "refinement_level": null}
    }

A part names one STL stem. ``rotating`` (default true) gives the patch a
``rotatingWallVelocity`` boundary condition whose tread speed matches the moving
ground, so a rotating part must hold exactly one wheel; a static part may hold several
(it is only used for the contact plinths). ``centre``, ``axis`` and ``radius`` are
derived from the STL bounding box unless given.

Everything here is pure math on the config and on STL bounding boxes; axes come from
:mod:`rapidfoam.core.axes`, never from hard-coded indices.
"""

from __future__ import annotations

import math
from typing import Any, Mapping, Sequence

from rapidfoam.core.axes import AXIS_MAP, flow_axis_index_sign, parse_axis, up_axis_index

BBox = Sequence[Sequence[float]]

# A wheel's bounding box is about as long (flow axis) as it is tall (up axis); outside this
# range the STL almost certainly holds more than one wheel or a support strut.
WHEEL_ASPECT_RANGE = (0.8, 1.25)
# Default plinth height as a fraction of the tyre radius (DrivAer: 0.34 m -> 6.8 mm; FSAE
# 0.23 m -> 4.6 mm; 35 % DrivAer hp-F 0.12 m -> 2.4 mm).
DEFAULT_PLINTH_HEIGHT_FRACTION = 0.02
# Cells across the plinth height when the contact refinement level is derived.
PLINTH_CELLS_ACROSS = 3

PART_KEYS = frozenset({"stl", "rotating", "centre", "axis", "radius"})
CONTACT_KEYS = frozenset({"plinth", "height", "refinement_level"})


def _section(cfg: Mapping[str, Any]) -> Mapping[str, Any]:
    wheels = cfg.get("wheels")
    return wheels if isinstance(wheels, Mapping) else {}


def wheel_parts(cfg: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Normalised ``wheels.parts``: one dict per part with every key present."""
    raw = _section(cfg).get("parts")
    if not isinstance(raw, list):
        return []
    out: list[dict[str, Any]] = []
    for item in raw:
        spec = {"stl": item} if isinstance(item, str) else (dict(item) if isinstance(item, Mapping) else None)
        if spec is None:
            continue
        stl = spec.get("stl")
        if isinstance(stl, str) and "." in stl:
            stl = stl.rsplit(".", 1)[0]
        out.append({
            "stl": stl,
            "rotating": spec.get("rotating", True),
            "centre": spec.get("centre"),
            "axis": spec.get("axis"),
            "radius": spec.get("radius"),
        })
    return out


def wheel_stems(cfg: Mapping[str, Any], *, rotating_only: bool = False) -> list[str]:
    """STL stems listed as wheels (optionally only the rotating ones), in config order."""
    return [
        p["stl"] for p in wheel_parts(cfg)
        if isinstance(p["stl"], str) and (not rotating_only or p["rotating"] is True)
    ]


def include_wheels_in_forces(cfg: Mapping[str, Any]) -> bool:
    """False when the total force objects should leave the wheel patches out."""
    return _section(cfg).get("include_in_forces", True) is not False


def force_patches(cfg: Mapping[str, Any], stl_names: Sequence[str]) -> list[str]:
    """Patches summed by the total ``forces``/``forceCoeffs`` objects."""
    if include_wheels_in_forces(cfg):
        return list(stl_names)
    wheels = set(wheel_stems(cfg))
    return [n for n in stl_names if n not in wheels]


def contact_settings(cfg: Mapping[str, Any]) -> dict[str, Any]:
    """``wheels.contact`` with defaults filled in."""
    raw = _section(cfg).get("contact")
    raw = raw if isinstance(raw, Mapping) else {}
    return {
        "plinth": raw.get("plinth", False) is True,
        "height": raw.get("height"),
        "refinement_level": raw.get("refinement_level"),
    }


def plinth_patch_name(cfg: Mapping[str, Any], stem: str) -> str:
    """Patch name of the contact plinth(s) generated under wheel part *stem*.

    It starts with the ground patch name so post-processing treats it as part of the
    floor (``layer_summary.is_domain_patch``), not as a car part.
    """
    patches = cfg.get("patches")
    ground = patches.get("ground", "ground") if isinstance(patches, Mapping) else "ground"
    return f"{ground}_plinth_{stem}"


def axis_vector(value: Any) -> tuple[float, float, float] | None:
    """Parse an axis given as ``"+y"`` or ``[x, y, z]``; ``None`` if invalid or zero."""
    if isinstance(value, str):
        if value.strip().lower() not in AXIS_MAP:
            return None
        return tuple(float(v) for v in parse_axis(value))  # type: ignore[return-value]
    if (isinstance(value, (list, tuple)) and len(value) == 3
            and all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in value)):
        norm = math.sqrt(sum(float(v) ** 2 for v in value))
        if norm <= 0:
            return None
        return (float(value[0]) / norm, float(value[1]) / norm, float(value[2]) / norm)
    return None


def _cross(a: Sequence[float], b: Sequence[float]) -> tuple[float, float, float]:
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _dot(a: Sequence[float], b: Sequence[float]) -> float:
    return sum(x * y for x, y in zip(a, b))


def frame(cfg: Mapping[str, Any]) -> dict[str, Any]:
    """Flow/up/lateral indices and unit vectors of the case."""
    flow_idx, flow_sign = flow_axis_index_sign(cfg)  # type: ignore[arg-type]
    up_idx = up_axis_index(cfg)  # type: ignore[arg-type]
    lat_idx = next(i for i in range(3) if i not in (flow_idx, up_idx))
    flow_vec = [0.0, 0.0, 0.0]
    flow_vec[flow_idx] = float(flow_sign)
    up_vec = [0.0, 0.0, 0.0]
    up_vec[up_idx] = 1.0
    return {
        "flow_index": flow_idx, "up_index": up_idx, "lateral_index": lat_idx,
        "flow": tuple(flow_vec), "up": tuple(up_vec),
    }


def rolling_axis(cfg: Mapping[str, Any]) -> tuple[float, float, float]:
    """Rotation axis for which a positive omega rolls the wheel with the ground.

    With the car at rest the ground moves along the flow direction ``d``; the contact
    point sits at ``-R u`` below the centre, so ``omega a x (-R u) = U d`` needs
    ``a x u = -d``, i.e. ``a = d x u``. The top of the tyre then moves at ``-U d``.
    """
    fr = frame(cfg)
    return _cross(fr["flow"], fr["up"])  # type: ignore[return-value]


def wheel_geometry(cfg: Mapping[str, Any], part: Mapping[str, Any], bbox: BBox | None) -> dict[str, Any]:
    """Centre, radius and the bounding-box aspect check of one wheel part.

    Defaults from the bounding box: the radius is half the flow-axis length (the
    unloaded tyre, which a flattened contact patch does not shorten); the centre lies
    mid-box along the flow and lateral axes and one radius below the top of the tyre.
    """
    fr = frame(cfg)
    fi, ui, li = fr["flow_index"], fr["up_index"], fr["lateral_index"]
    out: dict[str, Any] = {"aspect": None}
    if bbox is not None:
        lo, hi = [float(v) for v in bbox[0]], [float(v) for v in bbox[1]]
        length = hi[fi] - lo[fi]
        height = hi[ui] - lo[ui]
        out["aspect"] = (length / height) if height > 0 else None
    radius = part.get("radius")
    if radius is None and bbox is not None:
        radius = 0.5 * (hi[fi] - lo[fi])
    out["radius"] = float(radius) if radius is not None else None
    centre = part.get("centre")
    if centre is None and bbox is not None and out["radius"] is not None:
        c = [0.0, 0.0, 0.0]
        c[fi] = 0.5 * (lo[fi] + hi[fi])
        c[li] = 0.5 * (lo[li] + hi[li])
        c[ui] = hi[ui] - out["radius"]
        centre = c
    out["centre"] = [float(v) for v in centre] if centre is not None else None
    return out


def wheel_motion(
    cfg: Mapping[str, Any],
    bboxes: Mapping[str, BBox],
) -> list[dict[str, Any]]:
    """``rotatingWallVelocity`` settings for every rotating wheel part.

    Returns ``[{"patch", "origin", "axis", "omega", "radius"}]``; ``omega`` (rad/s) is
    signed so that the tread at the contact moves with the ground at the free-stream
    speed (``|omega| = U / r``). Raises ``ValueError`` with a user-facing message when a
    wheel cannot be resolved.
    """
    flow = cfg.get("flow")
    speed = float(flow.get("velocity", 0.0)) if isinstance(flow, Mapping) else 0.0
    fr = frame(cfg)
    roll = rolling_axis(cfg)
    out: list[dict[str, Any]] = []
    for part in wheel_parts(cfg):
        if part["rotating"] is not True:
            continue
        stem = part["stl"]
        geo = wheel_geometry(cfg, part, bboxes.get(stem))
        derived = part["centre"] is None or part["radius"] is None
        aspect = geo["aspect"]
        if derived and aspect is not None and not (WHEEL_ASPECT_RANGE[0] <= aspect <= WHEEL_ASPECT_RANGE[1]):
            raise ValueError(
                f"wheels: '{stem}' is {aspect:.2f}x as long as it is tall, so it does not look like "
                "one wheel (one STL per rotating wheel is needed). Split the STL, or give its "
                "centre and radius explicitly."
            )
        if geo["centre"] is None or geo["radius"] is None or geo["radius"] <= 0:
            raise ValueError(f"wheels: cannot derive centre and radius of '{stem}'")
        if part["axis"] is None:
            axis = roll
            sign = 1.0
        else:
            axis = axis_vector(part["axis"])
            if axis is None:
                raise ValueError(f"wheels: '{stem}' axis must be '+x'..'-z' or three finite numbers")
            # Tread velocity at the contact for a positive omega, along the ground motion.
            along = _dot(_cross(axis, fr["up"]), fr["flow"])
            if abs(along) < 0.5:
                raise ValueError(
                    f"wheels: '{stem}' axis must be roughly perpendicular to the flow and up axes"
                )
            sign = -1.0 if along > 0 else 1.0
        omega = sign * speed / geo["radius"]
        out.append({
            "patch": stem,
            "origin": geo["centre"],
            "axis": [float(v) + 0.0 for v in axis],  # + 0.0 turns -0.0 into 0.0
            "omega": omega,
            "radius": geo["radius"],
        })
    return out


__all__ = [
    "CONTACT_KEYS",
    "DEFAULT_PLINTH_HEIGHT_FRACTION",
    "PART_KEYS",
    "PLINTH_CELLS_ACROSS",
    "WHEEL_ASPECT_RANGE",
    "axis_vector",
    "contact_settings",
    "force_patches",
    "frame",
    "include_wheels_in_forces",
    "plinth_patch_name",
    "rolling_axis",
    "wheel_geometry",
    "wheel_motion",
    "wheel_parts",
    "wheel_stems",
]
