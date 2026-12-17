#!/usr/bin/env python3
"""Search space of the from-zero mesh-setting study (sensitivity/notes/mesh_setting_from_zero.md).

A *space spec* (JSON) names the ten searched settings of plan §3.4 with their ranges,
plus the fixed study settings. This module turns a point of the unit hypercube into
those settings, and those settings into the config keys every case is generated with:

* sizes are relative to each model, so one point gives the same settings for every
  benchmark: the finest surface cell ``surface_size`` x L and the level depth ``d``
  give ``cells_per_length = 1 / (surface_size * 2**d)`` and ``surface_level
  [d - 1, d]`` (the bulk level l0 = l1 - 1, as every shipped preset);
* the edge level is an offset from l1, the near-wake and ground-gap levels offsets
  from l0, and the distance shells are given in bulk-surface cells and written as
  base-cell multiples at levels below l0;
* the y+ estimate uses the turbulent law for every case, and a case whose y+ cannot be
  built is refused (``layers.y_plus_infeasible``), never clamped.

It also checks y+ feasibility the way the generator does (``meshing.layers``, on the
geometry facts of each benchmark), draws the scrambled Sobol candidate pool (scipy,
imported only when a pool is drawn) and picks the initial design from the feasible pool
by a seeded greedy MaxPro-criterion heuristic, because filtering breaks the Sobol balance.

Phase 1 parameterisation (revision 8): the y+ feasibility cap ``fixed.max_face_thickness_ratio``
is read from the spec (default 0.5); the thin-stack ratio ``fixed.min_last_layer_ratio`` and the
shells/far-wake rules are spec values; additional searched dimensions may follow the ten
standard ones in ``dims``, each with a dotted ``key`` config path. The Phase 1 step-3 screen
uses the regular 256-run resolution-V design built here from the binary [16,8,5] generator
matrix (:func:`resolution_v_design`).
"""

from __future__ import annotations

import json
import math
import random
import sys
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
for _path in (REPO_ROOT / "src", REPO_ROOT):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from rapidfoam.config import DEFAULT_CONFIG  # noqa: E402
from rapidfoam.meshing.layers import estimate_friction_velocity, first_layer_height  # noqa: E402

# The ten searched settings of plan §3.4, in the order of the unit-cube coordinates.
DIM_NAMES = (
    "surface_size",   # finest surface cell / L (log scale)
    "depth",          # level depth: refinement levels from the base cell to the finest surface cell
    "edge_offset",    # edge level - l1
    "wake_offset",    # near-wake level - l0
    "wake_length",    # near-wake length / flow-direction length
    "ground_gap",     # "off", or the ground-gap level - l0
    "y_plus",         # first-layer y+ target (flat-plate estimate)
    "n_layers",       # prism layer count
    "expansion",      # layer expansion ratio
    "u_scheme",       # div(phi,U) scheme
)
DIM_TYPES = ("log", "float", "int", "ordinal", "categorical")

# Generator limits a point must respect (config.validate).
CELLS_PER_LENGTH_RANGE = (5.0, 100.0)
# Default maxFaceThicknessRatio when the spec does not set fixed.max_face_thickness_ratio.
MAX_FACE_THICKNESS_RATIO = 0.5

# The 16 factors screened in Phase 1 step 3, in the design-column order.
PHASE1_SCREEN_FACTORS = (
    "featureAngle",
    "nSmoothSurfaceNormals",
    "nSmoothThickness",
    "implicitFeatureSnap",
    "nSmoothPatch",
    "feature_angle_pair",
    "maxThicknessToMedialRatio",
    "min_thickness_ratio",
    "two_pass",
    "layering_pass_gate",
    "relaxed_tier",
    "detectExtrusionIsland",
    "maxFaceThicknessRatio",
    "slipFeatureAngle",
    "minMedialAxisAngle",
    "nSmoothNormals",
)

# Declared low/high factor level overrides for the 16 step-3 screen factors (plan revision 10).
# Level 0 (low) is the first listed/tutorial/current value; level 1 (high) is the candidate.
PHASE1_SCREEN_LEVELS: dict[str, dict[str, dict[str, Any]]] = {
    "featureAngle": {
        "low": {"layers": {"featureAngle": 60}},
        "high": {"layers": {"featureAngle": 170}},
    },
    "nSmoothSurfaceNormals": {
        "low": {"layers": {"nSmoothSurfaceNormals": 1}},
        "high": {"layers": {"nSmoothSurfaceNormals": 3}},
    },
    "nSmoothThickness": {
        "low": {"layers": {"nSmoothThickness": 10}},
        "high": {"layers": {"nSmoothThickness": 20}},
    },
    "implicitFeatureSnap": {
        "low": {"snap": {"implicitFeatureSnap": False}},
        "high": {"snap": {"implicitFeatureSnap": True}},
    },
    "nSmoothPatch": {
        "low": {"snap": {"nSmoothPatch": 3}},
        "high": {"snap": {"nSmoothPatch": 5}},
    },
    "feature_angle_pair": {
        "low": {"mesh_params": {"resolveFeatureAngle": 30}, "feature_extract": {"includedAngle": 150}},
        "high": {"mesh_params": {"resolveFeatureAngle": 35}, "feature_extract": {"includedAngle": 140}},
    },
    "maxThicknessToMedialRatio": {
        "low": {"layers": {"maxThicknessToMedialRatio": 0.3}},
        "high": {"layers": {"maxThicknessToMedialRatio": 0.5}},
    },
    "min_thickness_ratio": {
        "low": {"layers": {"min_thickness_ratio": 0.35}},
        "high": {"layers": {"min_thickness_ratio": 1.0}},
    },
    "two_pass": {
        "low": {"layers": {"two_pass": True}},
        "high": {"layers": {"two_pass": False}},
    },
    "layering_pass_gate": {
        "low": {"mesh_quality": {"layering_relaxed": {
            "maxNonOrtho": 65, "maxBoundarySkewness": 22, "maxInternalSkewness": 5,
            "maxConcave": 82, "minFaceWeight": 0.05,
        }}},
        "high": {"mesh_quality": {"layering_relaxed": {
            "maxNonOrtho": 65, "maxBoundarySkewness": 20, "maxInternalSkewness": 4,
            "maxConcave": 80, "minFaceWeight": 0.05,
        }}},
    },
    "relaxed_tier": {
        "low": {"layers": {"nRelaxedIter": 20}},
        "high": {"layers": {"nRelaxedIter": 0}},
    },
    "detectExtrusionIsland": {
        "low": {"layers": {"detectExtrusionIsland": True}},
        "high": {"layers": {"detectExtrusionIsland": False}},
    },
    "maxFaceThicknessRatio": {
        "low": {"layers": {"maxFaceThicknessRatio": 0.5}},
        "high": {"layers": {"maxFaceThicknessRatio": 0.8}},
    },
    "slipFeatureAngle": {
        "low": {"layers": {"slipFeatureAngle": 30}},
        "high": {"layers": {"slipFeatureAngle": 45}},
    },
    "minMedialAxisAngle": {
        "low": {"layers": {"minMedialAxisAngle": 90}},
        "high": {"layers": {"minMedialAxisAngle": 130}},
    },
    "nSmoothNormals": {
        "low": {"layers": {"nSmoothNormals": 3}},
        "high": {"layers": {"nSmoothNormals": 10}},
    },
}

# Generator matrix of the optimal binary [16,8,5] code (codetables.de / Bayreuth code table,
# https://mathe2.uni-bayreuth.de/michael/codes/2/8/16.html, fetched 2026-12-16). Its 16 columns
# are the factors: the 256 runs u^T G have minimum defining-relation weight 5 (resolution V),
# so all 16 main effects and all 120 two-factor interactions are estimable and mutually
# orthogonal (verified by :func:`verify_resolution_v_design`).
RESOLUTION_V_GENERATOR = (
    "0000000011111111",
    "0000011100000111",
    "0001101101111011",
    "0110110110111100",
    "1011011010001011",
    "1101100111010011",
    "0110000100010001",
    "1000000111011010",
)


def load_spec(path: Path) -> dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def check_spec(spec: Mapping[str, Any]) -> list[str]:
    """Problems with a space spec (empty when valid)."""
    problems: list[str] = []
    dims = spec.get("dims")
    if not isinstance(dims, list):
        return ["'dims' must be a list"]
    if not all(isinstance(d, dict) for d in dims):
        problems.append("each dim must be an object")
    names = [d.get("name") for d in dims if isinstance(d, dict)]
    if tuple(names[: len(DIM_NAMES)]) != DIM_NAMES:
        problems.append(f"dims must be, in order: {', '.join(DIM_NAMES)}")
    extra_names = names[len(DIM_NAMES):]
    if len(set(names)) != len(names):
        problems.append("dims must have unique names")
    for d in dims:
        if not isinstance(d, dict):
            continue
        kind = d.get("type")
        if kind not in DIM_TYPES:
            problems.append(f"{d.get('name')}: type must be one of {DIM_TYPES}")
        elif kind in ("ordinal", "categorical"):
            if not isinstance(d.get("values"), list) or len(d["values"]) < 2:
                problems.append(f"{d.get('name')}: needs at least two 'values'")
        else:
            lo, hi = d.get("low"), d.get("high")
            if not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in (lo, hi)) or lo >= hi:
                problems.append(f"{d.get('name')}: needs numeric low < high")
            elif kind == "log" and lo <= 0:
                problems.append(f"{d.get('name')}: a log range must be positive")
            elif kind == "int" and not (float(lo).is_integer() and float(hi).is_integer()):
                problems.append(f"{d.get('name')}: an int range needs integer bounds")
    extra_keys: list[str] = []
    for d in dims:
        if not isinstance(d, dict) or d.get("name") not in extra_names:
            continue
        key = d.get("key")
        if not isinstance(key, str) or "." not in key or not key.strip():
            problems.append(f"{d.get('name')}: an added dimension needs a dotted 'key' config path")
        elif key in extra_keys:
            problems.append(f"{d.get('name')}: duplicate key {key!r}")
        else:
            extra_keys.append(key)
    fixed = spec.get("fixed") if isinstance(spec.get("fixed"), dict) else {}
    cap = fixed.get("max_face_thickness_ratio")
    if cap is not None and (not isinstance(cap, (int, float)) or isinstance(cap, bool)
                            or not 0 < cap <= 1):
        problems.append("fixed.max_face_thickness_ratio must be null or a fraction in (0, 1]")
    bulk_offset = fixed.get("bulk_level_offset", -1)
    if (not isinstance(bulk_offset, int) or isinstance(bulk_offset, bool)
            or not -1 <= bulk_offset <= 0):
        problems.append("fixed.bulk_level_offset must be an integer in {-1, 0}")
    shells = fixed.get("shells")
    if not isinstance(shells, list) or not all(
            isinstance(s, list) and len(s) == 2 and isinstance(s[0], (int, float)) and s[0] > 0
            and isinstance(s[1], int) and s[1] < 0 for s in shells):
        problems.append("fixed.shells must be [[bulk-surface cells > 0, level offset from l0 < 0], ...]")
    far = fixed.get("far_wake_length_factor")
    if not isinstance(far, (int, float)) or isinstance(far, bool) or far <= 0:
        problems.append("fixed.far_wake_length_factor must be a positive number")
    far_offset = fixed.get("far_wake_offset")
    if not isinstance(far_offset, int) or isinstance(far_offset, bool) or far_offset > 0:
        problems.append("fixed.far_wake_offset must be an integer level offset from l0, at most 0")
    ratio = fixed.get("min_last_layer_ratio")
    if ratio is not None and (not isinstance(ratio, (int, float)) or isinstance(ratio, bool) or not 0 < ratio < 1):
        problems.append("fixed.min_last_layer_ratio must be null or a fraction between 0 and 1")
    return problems


def _round(name: str, value: float) -> float:
    """Round continuous values so a point and its settings are stable in JSON."""
    if name == "surface_size":
        return float(f"{value:.4g}")
    if name == "expansion":
        return round(value, 3)
    return round(value, 2)


def unit_to_point(u: Sequence[float], spec: Mapping[str, Any]) -> dict[str, Any]:
    """Map unit-cube coordinates (one per dim, in [0, 1)) to setting values."""
    dims = spec["dims"]
    if len(u) != len(dims):
        raise ValueError(f"expected {len(dims)} coordinates, got {len(u)}")
    point: dict[str, Any] = {}
    for d, x in zip(dims, u):
        x = min(max(float(x), 0.0), 1.0 - 1e-12)
        kind, name = d["type"], d["name"]
        if kind == "log":
            lo, hi = float(d["low"]), float(d["high"])
            point[name] = _round(name, lo * (hi / lo) ** x)
        elif kind == "float":
            lo, hi = float(d["low"]), float(d["high"])
            point[name] = _round(name, lo + x * (hi - lo))
        elif kind == "int":
            lo, hi = int(d["low"]), int(d["high"])
            point[name] = lo + int(x * (hi - lo + 1))
        else:
            values = d["values"]
            point[name] = values[int(x * len(values))]
    return point


def cells_per_length(point: Mapping[str, Any]) -> float:
    return 1.0 / (float(point["surface_size"]) * 2 ** int(point["depth"]))


def point_to_settings(point: Mapping[str, Any], spec: Mapping[str, Any]) -> dict[str, Any]:
    """Dotted config keys (``section.key``) one point is generated with, the same for every case."""
    d = int(point["depth"])
    fixed = spec["fixed"]
    bulk_offset = int(fixed.get("bulk_level_offset", -1))
    l0 = d + bulk_offset
    shells = [[round(float(cells) / 2 ** l0, 6), l0 + int(offset)] for cells, offset in fixed["shells"]]
    settings: dict[str, Any] = {
        "mesh_params.cells_per_length": round(cells_per_length(point), 4),
        "mesh_params.surface_level": [l0, d],
        "mesh_params.edge_level": d + int(point["edge_offset"]),
        "mesh_params.near_wake_level": l0 + int(point["wake_offset"]),
        "mesh_params.near_wake_length_factor": float(point["wake_length"]),
        "mesh_params.far_wake_length_factor": float(fixed["far_wake_length_factor"]),
        "mesh_params.far_wake_level": l0 + int(fixed["far_wake_offset"]),
        "mesh_params.distance_shells": shells,
        "mesh_params.ground_gap.enabled": point["ground_gap"] != "off",
        "layers.y_plus_target": float(point["y_plus"]),
        "layers.n_layers": int(point["n_layers"]),
        "layers.expansion_ratio": float(point["expansion"]),
        "layers.y_plus_correlation": "turbulent",
        "layers.y_plus_infeasible": "error",
        "schemes.div_U": point["u_scheme"],
    }
    if point["ground_gap"] != "off":
        settings["mesh_params.ground_gap.level"] = l0 + int(point["ground_gap"])
    cap = fixed.get("max_face_thickness_ratio")
    if cap is not None:
        settings["layers.maxFaceThicknessRatio"] = float(cap)
    for d in spec["dims"][len(DIM_NAMES):]:
        settings[d["key"]] = point[d["name"]]
    return settings


def point_problems(point: Mapping[str, Any], spec: Mapping[str, Any] | None = None) -> list[str]:
    """Reasons a point cannot be generated on any geometry (empty when it can).

    With ``spec``, the fixed far-wake and shell levels (offsets from l0) are checked too.
    """
    problems: list[str] = []
    cpl = cells_per_length(point)
    lo, hi = CELLS_PER_LENGTH_RANGE
    if not lo <= round(cpl, 4) <= hi:
        problems.append(f"cells_per_length outside {lo:g}-{hi:g}")
    d = int(point["depth"])
    bulk_offset = -1
    if spec is not None:
        bulk_offset = int((spec.get("fixed") or {}).get("bulk_level_offset", -1))
    l0 = d + bulk_offset
    if l0 + int(point["wake_offset"]) < 0:
        problems.append("near-wake level below 0")
    if point["ground_gap"] != "off" and l0 + int(point["ground_gap"]) < 0:
        problems.append("ground-gap level below 0")
    if spec is not None:
        fixed = spec["fixed"]
        offsets = [int(fixed["far_wake_offset"])] + [int(o) for _c, o in fixed["shells"]]
        if l0 + min(offsets) < 0:
            problems.append("far-wake or shell level below 0")
    return problems


def _face_thickness_ratio(
    spec: Mapping[str, Any] | None = None,
    max_face_thickness_ratio: float | None = None,
) -> float:
    """maxFaceThicknessRatio for the feasibility check: explicit, then spec fixed, then default."""
    if max_face_thickness_ratio is not None:
        return float(max_face_thickness_ratio)
    if spec is not None:
        ratio = (spec.get("fixed") or {}).get("max_face_thickness_ratio")
        if ratio is not None:
            return float(ratio)
    return MAX_FACE_THICKNESS_RATIO


def y_plus_check(
    point: Mapping[str, Any],
    facts: Mapping[str, Any],
    spec: Mapping[str, Any] | None = None,
    *,
    max_face_thickness_ratio: float | None = None,
) -> dict[str, Any]:
    """Whether the point's y+ target can be built on one benchmark, as ``resolve_layers`` decides.

    ``facts``: ``longest_extent`` and ``flow_length`` of the combined STL bounds (m),
    ``velocity`` (m/s) and ``nu`` (m2/s). Returns the requested and largest buildable
    first layer and the y+ the generator would build if it clamped. The cap is
    ``max_face_thickness_ratio`` if given, else ``spec.fixed.max_face_thickness_ratio``,
    else the default 0.5 (revision 8 parameterisation: the Phase 1 screen tests 0.8).
    """
    ratio = _face_thickness_ratio(spec, max_face_thickness_ratio)
    base = round(float(facts["longest_extent"]) / round(cells_per_length(point), 4), 4)
    finest = base / 2 ** int(point["depth"])
    thickness_max = ratio * finest
    nu = float(facts["nu"])
    u_tau = estimate_friction_velocity(float(facts["velocity"]), nu, float(facts["flow_length"]), "turbulent")
    requested = first_layer_height(float(point["y_plus"]), u_tau, nu)
    buildable = requested <= thickness_max
    built = min(requested, thickness_max)
    return {
        "feasible": buildable,
        "requested_m": requested,
        "max_m": thickness_max,
        "finest_m": finest,
        "built_y_plus": built * u_tau / (2.0 * nu) if u_tau > 0 else None,
    }


def last_layer_ratio(
    point: Mapping[str, Any],
    facts: Mapping[str, Any],
    spec: Mapping[str, Any] | None = None,
    *,
    max_face_thickness_ratio: float | None = None,
) -> float:
    """The last prism layer's thickness over the finest surface cell on one benchmark.

    Last layer = first layer x expansion ** (n_layers - 1), with the first layer the
    point's y+ target needs (plan §3.4, thin prism stacks). Below a fraction of about
    0.07-0.17 the face to the first ordinary cell fails snappyHexMesh's interpolation-
    weight check and the layers peel away (the DrivAer window check).
    """
    res = y_plus_check(point, facts, spec, max_face_thickness_ratio=max_face_thickness_ratio)
    last = res["requested_m"] * float(point["expansion"]) ** (int(point["n_layers"]) - 1)
    return last / res["finest_m"]


MESH_STABILITY_FACTOR = 1.3


def mesh_stability_point(point: Mapping[str, Any], factor: float = MESH_STABILITY_FACTOR) -> dict[str, Any]:
    """Refined-mesh point for the front-confirmation stability gate (plan revision 10).

    Refines the mesh by ``cells_per_length x factor`` (equivalent to
    ``surface_size / factor``) and co-refines the near-wall y+ target by the same
    factor with the layer count and expansion unchanged, so prism-to-cell ratios
    and y+ buildability are preserved. The caller checks the refined point with
    :func:`point_problems`, :func:`y_plus_check` and :func:`last_layer_ratio`; a
    candidate whose refined point fails those checks fails the stability gate.
    """
    if factor <= 0:
        raise ValueError("mesh-stability refinement factor must be positive")
    refined = dict(point)
    refined["surface_size"] = float(point["surface_size"]) / float(factor)
    refined["y_plus"] = float(point["y_plus"]) / float(factor)
    return refined


def max_surface_level_check(
    spec: Mapping[str, Any],
    *,
    preset_max_level: int = 7,
    auto_size: bool = False,
) -> dict[str, Any]:
    """Whether the ``max_surface_level`` cap can bind any point of the search space.

    In the study ``auto_gap`` derives its gap refinement level as
    ``min(l1 + 1, max_surface_level)`` with ``l1 = depth`` (plan §3.3, §6 Phase 0).
    The preset's absolute cap (7 at the benchmarks' ``standard`` fidelity) does not
    follow the searched depth. Returns the depths whose requested gap level exceeds
    the cap and the exact gap-level range; ``auto_size`` (feature-based levels, off
    in the study) is reported but not evaluated here because it depends on each
    benchmark's STL crease statistics.
    """
    dims = {d.get("name"): d for d in spec.get("dims", []) if isinstance(d, Mapping)}
    depth = dims.get("depth")
    if not isinstance(depth, Mapping) or not all(
        isinstance(depth.get(k), (int, float)) and not isinstance(depth.get(k), bool)
        for k in ("low", "high")
    ):
        raise ValueError("spec needs an integer 'depth' dimension with low and high bounds")
    lo = int(math.ceil(float(depth["low"])))
    hi = int(math.floor(float(depth["high"])))
    cap = int(preset_max_level)
    depths = list(range(lo, hi + 1))
    requested = [d + 1 for d in depths]
    capped = [d for d in depths if d + 1 > cap]
    at_or_above = [d for d in depths if d + 1 >= cap]
    return {
        "preset_max_surface_level": cap,
        "depth_range": [lo, hi],
        "gap_max_levels_requested": requested,
        "deepest_gap_max_level": min(max(requested), cap) if requested else None,
        "depths_capped": capped,
        "any_capped": bool(capped),
        "depths_at_or_above_cap": at_or_above,
        "auto_size_enabled": bool(auto_size),
        "note": (
            "auto_gap level capped for depths: " + ", ".join(str(d) for d in capped)
            if capped else "no point of the search space has its auto_gap level capped"
        ),
    }


def _bits_from_rows(rows: Sequence[str]) -> list[list[int]]:
    """Columns of a binary generator matrix as 8-bit masks."""
    if len(rows) != 8 or any(len(row) != 16 or set(row) - {"0", "1"} for row in rows):
        raise ValueError("generator must be 8 rows of 16 binary digits")
    return [
        sum((int(rows[r][c]) << r) for r in range(8))
        for c in range(16)
    ]


def _xor_relation_min_weight(keys: Sequence[int]) -> int:
    """Smallest number of columns whose XOR is zero (the design's resolution)."""
    best = len(keys) + 1
    for mask in range(1, 1 << len(keys)):
        weight = bin(mask).count("1")
        if weight >= best:
            continue
        value = 0
        for j, key in enumerate(keys):
            if mask >> j & 1:
                value ^= key
        if value == 0:
            best = weight
    return best


def resolution_v_design(
    generator: Sequence[str] = RESOLUTION_V_GENERATOR,
    factors: Sequence[str] = PHASE1_SCREEN_FACTORS,
) -> dict[str, Any]:
    """The regular 256-run, 16-factor resolution-V screen for Phase 1 step 3.

    Builds the 2^(16-8) design from the binary [16,8,5] generator matrix: run u in GF(2)^8
    has factor j at level ``parity(u & g_j)`` (0 = low, 1 = high), where ``g_j`` is column j
    of the generator. The result is verified by :func:`verify_resolution_v_design`: all 16
    main effects and all 120 two-factor interactions are estimable with an orthogonal model
    matrix (rank 137), and the minimum defining-relation weight is 5 (resolution V): no main
    effect or 2FI is aliased with another main effect or 2FI; 2FIs are aliased with 3FIs and
    with higher-order interactions (the frozen artifact stores the 2FI-to-3FI subset).
    """
    if len(factors) != 16:
        raise ValueError("resolution_v_design expects exactly 16 factor names")
    keys = _bits_from_rows(generator)
    runs: list[list[int]] = []
    for u in range(256):
        row = []
        for key in keys:
            value = 0
            for r in range(8):
                if (u >> r) & 1 and (key >> r) & 1:
                    value ^= 1
            row.append(value)
        runs.append(row)

    # Character keys: main effect j = factor column; a product of factors XORs their keys.
    pair_keys: dict[int, str] = {}
    pair_alias: dict[str, list[str]] = {}
    for a in range(16):
        for b in range(a + 1, 16):
            pair_keys[keys[a] ^ keys[b]] = f"{factors[a]}*{factors[b]}"
    triple_by_key: dict[int, list[str]] = {}
    for a in range(16):
        for b in range(a + 1, 16):
            for c in range(b + 1, 16):
                key = keys[a] ^ keys[b] ^ keys[c]
                triple_by_key.setdefault(key, []).append(f"{factors[a]}*{factors[b]}*{factors[c]}")
    for key, name in pair_keys.items():
        pair_alias[name] = sorted(triple_by_key.get(key, []))

    return {
        "name": "phase1_step3_screen",
        "kind": "regular_fractional_factorial",
        "resolution": "V",
        "n_factors": 16,
        "n_runs": 256,
        "factors": list(factors),
        "generator_rows": list(generator),
        "level_codes": {"0": "low", "1": "high"},
        "factor_levels": {
            f: {"low": PHASE1_SCREEN_LEVELS[f]["low"], "high": PHASE1_SCREEN_LEVELS[f]["high"]}
            for f in factors
        },
        "design": runs,
        "aliases_2fi_3fi": dict(sorted(pair_alias.items())),
    }


def verify_resolution_v_design(doc: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Check the resolution-V screen: shape, balance, rank 137, orthogonality, aliasing.

    With ``doc`` verify that document's design equals the regenerated design; without it
    verify :func:`resolution_v_design`. Returns a short report with ``"ok"`` and the
    numbers; raises nothing (callers/tests assert on it).
    """
    regenerated = resolution_v_design()
    design = doc.get("design") if isinstance(doc, Mapping) else None
    runs = design if design is not None else regenerated["design"]
    problems: list[str] = []
    if len(runs) != 256 or any(len(row) != 16 for row in runs):
        problems.append("design must be 256 rows of 16 levels")
    if design is not None and design != regenerated["design"]:
        problems.append("design does not match the regenerated resolution-v design")
    if isinstance(doc, Mapping) and doc.get("generator_rows") not in (None, list(RESOLUTION_V_GENERATOR)):
        problems.append("generator_rows differ from the frozen [16,8,5] matrix")
    if isinstance(doc, Mapping):
        levels = doc.get("factor_levels")
        if levels != regenerated["factor_levels"]:
            problems.append("factor_levels missing or differ from the declared screen levels")
    keys = _bits_from_rows(RESOLUTION_V_GENERATOR)
    min_weight = _xor_relation_min_weight(keys)
    if min_weight < 5:
        problems.append(f"minimum defining-relation weight {min_weight} < 5")
    if not problems:
        columns = [[1 - 2 * row[j] for row in runs] for j in range(16)]
        main_cols = [[1] * 256] + columns
        pairs: dict[int, list[int]] = {}
        for a in range(16):
            for b in range(a + 1, 16):
                pairs.setdefault(keys[a] ^ keys[b], [columns[a][u] * columns[b][u] for u in range(256)])
        if len(pairs) != 120:
            problems.append("not all 120 two-factor interactions are distinct")
        model_cols = main_cols + list(pairs.values())
        max_off = 0
        for a in range(len(model_cols)):
            for b in range(a + 1, len(model_cols)):
                dot = sum(model_cols[a][i] * model_cols[b][i] for i in range(256))
                max_off = max(max_off, abs(dot))
        if max_off != 0:
            problems.append(f"model columns not orthogonal (max |off-diagonal| = {max_off})")
        if any(sum(row[j] for row in runs) != 128 for j in range(16)):
            problems.append("a factor is not balanced 128/128")
    else:
        max_off = None
    return {
        "ok": not problems,
        "problems": problems,
        "n_runs": len(runs),
        "n_factors": 16,
        "model_parameters": 137,
        "model_rank": 137 if not problems else None,
        "orthogonal": max_off == 0,
        "max_off_diagonal": max_off,
        "minimum_relation_weight": min_weight,
        "resolution": "V" if min_weight >= 5 else None,
        "aliases_2fi_3fi": len(regenerated["aliases_2fi_3fi"]),
        "balanced": not problems,
    }


def _dim_values(spec: Mapping[str, Any], name: str) -> list[Any]:
    dim = {d["name"]: d for d in spec["dims"]}[name]
    if dim["type"] == "int":
        return list(range(int(dim["low"]), int(dim["high"]) + 1))
    if dim["type"] in ("ordinal", "categorical"):
        return list(dim["values"])
    return [float(dim["low"]), float(dim["high"])]


def _r_probe_grid(spec: Mapping[str, Any]) -> dict[str, list[Any]]:
    """Declared near/beyond-range grid for the thin-stack-ratio boundary experiment.

    The working search range cannot reach ratios of 0.07-0.17 (the smallest geometry
    stack ratio is ~0.53), so this boundary experiment varies the four stack drivers
    around/outside the search ranges while keeping the other point-A-like settings fixed.
    """
    dim = {d["name"]: d for d in spec["dims"]}
    ss_hi = float(dim["surface_size"]["high"])
    yp_lo = float(dim["y_plus"]["low"])
    nl_lo, nl_hi = int(dim["n_layers"]["low"]), int(dim["n_layers"]["high"])
    er_lo = float(dim["expansion"]["low"])
    surface = [round(ss_hi * (0.85 + 0.06 * i), 4) for i in range(11)]  # 0.85*high .. 1.45*high
    y_plus = [round(yp_lo * factor, 2) for factor in
              (0.5, 0.6, 0.67, 0.73, 0.83, 0.93, 1.0, 1.07, 1.17, 1.33)]
    n_layers = list(range(nl_lo, min(nl_hi, nl_lo + 3) + 1))
    expansion = [round(max(1.0, er_lo - 0.05) + 0.02 * i, 3) for i in range(7)]
    expansion = [e for e in expansion if max(1.0, er_lo - 0.05) <= e <= er_lo + 0.08]
    return {"surface_size": surface, "y_plus": y_plus, "n_layers": n_layers,
            "expansion": expansion}


def r_boundary_candidates(
    spec: Mapping[str, Any],
    facts: Mapping[str, Mapping[str, Any]],
    *,
    ratio_benchmark: str = "ev_car",
    targets: Sequence[float] = (0.07, 0.09, 0.11, 0.13, 0.15, 0.17),
    window: tuple[float, float] = (0.05, 0.20),
) -> list[dict[str, Any]]:
    """Pick declared candidate points whose predicted thin-stack ratios span 0.07-0.17.

    Phase 1 step 1 measures the thin-stack threshold r with candidate points (r itself
    is a pool-rejection filter, not a generator setting). A deterministic grid over
    surface size, y+, layer count and expansion (all other settings point-A-like, see
    :func:`_r_probe_grid`) is decoded, filtered for feasibility on every benchmark in
    ``facts`` (y+ buildable; the provisional pool thin-stack limit is deliberately not
    applied) and for the ratio window, then matched to each target ratio in ascending
    order. Each candidate carries the point, its settings, and the ratios on every benchmark.
    """
    if ratio_benchmark not in facts:
        raise ValueError(f"ratio benchmark {ratio_benchmark!r} is not in facts")
    dim = {d["name"]: d for d in spec["dims"]}

    def pick_in_range(name: str, preferred: Any) -> Any:
        values = _dim_values(spec, name)
        if _levels(dim[name]) is None:
            lo, hi = float(dim[name]["low"]), float(dim[name]["high"])
            if isinstance(preferred, (int, float)) and lo <= preferred <= hi:
                return _round(name, float(preferred))
            return _round(name, (lo + hi) / 2.0)
        if preferred in values:
            return preferred
        return values[0]

    base = {
        "surface_size": pick_in_range("surface_size", 0.0022),
        "depth": pick_in_range("depth", 4),
        "edge_offset": pick_in_range("edge_offset", 0),
        "wake_offset": pick_in_range("wake_offset", -1),
        "wake_length": pick_in_range("wake_length", 1.75),
        "ground_gap": pick_in_range("ground_gap", -1),
        "y_plus": pick_in_range("y_plus", float(dim["y_plus"]["low"])),
        "n_layers": pick_in_range("n_layers", 8),
        "expansion": pick_in_range("expansion", 1.15),
        "u_scheme": "bounded Gauss limitedLinear 1"
        if "bounded Gauss limitedLinear 1" in _dim_values(spec, "u_scheme")
        else _dim_values(spec, "u_scheme")[0],
    }
    grid = _r_probe_grid(spec)
    pool: list[dict[str, Any]] = []
    for ss in grid["surface_size"]:
        for yp in grid["y_plus"]:
            for nl in grid["n_layers"]:
                for er in grid["expansion"]:
                    point = dict(base, surface_size=_round("surface_size", ss),
                                 y_plus=_round("y_plus", yp), n_layers=int(nl),
                                 expansion=_round("expansion", er))
                    if point_problems(point, spec):
                        continue
                    ratios = {}
                    ok = True
                    for name, bench_facts in facts.items():
                        if not y_plus_check(point, bench_facts, spec)["feasible"]:
                            ok = False
                            break
                        ratios[name] = last_layer_ratio(point, bench_facts, spec)
                    if not ok or not window[0] <= ratios[ratio_benchmark] <= window[1]:
                        continue
                    pool.append({
                        "point": point,
                        "last_layer_ratio": ratios[ratio_benchmark],
                        "ratios": {k: round(v, 4) for k, v in sorted(ratios.items())},
                    })
    if len(pool) < len(targets):
        raise ValueError(
            f"only {len(pool)} feasible candidate points in ratio window {window}"
        )
    chosen: list[dict[str, Any]] = []
    used: set[tuple[Any, ...]] = set()
    for target in sorted(targets):
        options = sorted(
            (entry for entry in pool if tuple(sorted(entry["point"].items())) not in used),
            key=lambda entry: (abs(entry["last_layer_ratio"] - target), entry["last_layer_ratio"]),
        )
        if not options:
            raise ValueError(f"no unused candidate point left for target ratio {target:g}")
        pick = options[0]
        used.add(tuple(sorted(pick["point"].items())))
        chosen.append({
            "name": f"r_{target:.2f}",
            "target_ratio": target,
            "point": pick["point"],
            "predicted_last_layer_ratio": round(pick["last_layer_ratio"], 4),
            "settings": point_to_settings(pick["point"], spec),
            "ratios": pick["ratios"],
        })
    return chosen


def benchmark_facts(name: str) -> dict[str, Any]:
    """Geometry and flow facts of one benchmark, from its STLs (large ones are slow to read)."""
    import tempfile

    from benchmarks.run_benchmark import _build_stls_for_benchmark, load_benchmark_spec
    from rapidfoam.core.axes import flow_axis_index_sign
    from rapidfoam.geometry.stl import stl_bounds

    ref, cfg, bench_dir = load_benchmark_spec(name)
    with tempfile.TemporaryDirectory() as tmp:
        stls = _build_stls_for_benchmark(ref, bench_dir, Path(tmp))
        bounds = [stl_bounds(p) for p in stls.values()]
    lo = [min(b[0][i] for b in bounds) for i in range(3)]
    hi = [max(b[1][i] for b in bounds) for i in range(3)]
    flow_idx, _ = flow_axis_index_sign(cfg)
    return {
        "longest_extent": round(max(top - bottom for bottom, top in zip(lo, hi)), 6),
        "flow_length": round(hi[flow_idx] - lo[flow_idx], 6),
        "velocity": float(cfg["flow"]["velocity"]),
        "nu": float(cfg.get("fluid", {}).get("nu", DEFAULT_CONFIG["fluid"]["nu"])),
    }


def sobol_unit(n_log2: int, dims: int, seed: int) -> list[list[float]]:
    """``2**n_log2`` scrambled Sobol points in the unit cube (scipy.stats.qmc, imported here only)."""
    try:
        from scipy.stats import qmc
    except ImportError as exc:  # pragma: no cover - depends on the environment
        raise RuntimeError("drawing the Sobol pool needs scipy (scipy.stats.qmc)") from exc
    sampler = qmc.Sobol(d=dims, scramble=True, seed=seed)
    return [list(map(float, row)) for row in sampler.random_base2(m=n_log2)]


def build_pool(
    unit_points: Iterable[Sequence[float]],
    spec: Mapping[str, Any],
    facts: Mapping[str, Mapping[str, Any]],
) -> dict[str, Any]:
    """Decode every unit point and keep those buildable on every benchmark in ``facts``.

    Returns ``{"feasible": [...], "rejected": {reason: count}, "total": n}``; each feasible
    entry holds its unit coordinates, point and settings, in the input order. With
    ``fixed.min_last_layer_ratio`` set, a point whose last prism layer is thinner than that
    fraction of the finest surface cell on any benchmark is rejected too (plan §3.4).
    """
    min_ratio = spec.get("fixed", {}).get("min_last_layer_ratio")
    feasible: list[dict[str, Any]] = []
    rejected: dict[str, int] = {}
    total = 0
    for u in unit_points:
        total += 1
        point = unit_to_point(u, spec)
        reasons = point_problems(point, spec)
        if not reasons:
            for bench in sorted(facts):
                if not y_plus_check(point, facts[bench], spec)["feasible"]:
                    reasons.append(f"y+ not buildable: {bench}")
                elif min_ratio is not None and last_layer_ratio(point, facts[bench], spec) < min_ratio:
                    reasons.append(f"prism stack too thin: {bench}")
        if reasons:
            for r in reasons:
                rejected[r] = rejected.get(r, 0) + 1
            continue
        feasible.append({"unit": [round(float(x), 9) for x in u], "point": point,
                         "settings": point_to_settings(point, spec)})
    return {"feasible": feasible, "rejected": dict(sorted(rejected.items())), "total": total}


def _levels(dim: Mapping[str, Any]) -> int | None:
    """Number of levels of a discrete setting, None for a continuous one."""
    if dim["type"] == "int":
        return int(dim["high"]) - int(dim["low"]) + 1
    if dim["type"] in ("ordinal", "categorical"):
        return len(dim["values"])
    return None


def design_coords(unit: Sequence[float], spec: Mapping[str, Any]) -> list[float]:
    """A point's coordinates for design selection: the unit coordinate for a continuous setting,
    the level index / (L - 1) for a discrete one (binned exactly as :func:`unit_to_point` bins)."""
    coords: list[float] = []
    for dim, x in zip(spec["dims"], unit):
        x = min(max(float(x), 0.0), 1.0 - 1e-12)
        levels = _levels(dim)
        coords.append(x if levels is None else int(x * levels) / (levels - 1))
    return coords


def maxpro_terms(spec: Mapping[str, Any]) -> tuple[list[bool], list[float]]:
    """Per setting: whether it is nominal (the scheme), and the MaxPro floor delta_l.

    delta_l is 1 / (4 (L - 1)**2) for a discrete setting with L levels (a shared level is
    penalised but not forbidden) and a 1e-9 guard for a continuous one.
    """
    nominal = [dim["type"] == "categorical" for dim in spec["dims"]]
    deltas = []
    for dim in spec["dims"]:
        levels = _levels(dim)
        deltas.append(1e-9 if levels is None else 1.0 / (4.0 * (levels - 1) ** 2))
    return nominal, deltas


def maxpro_select(
    coords: Sequence[Sequence[float]],
    k: int,
    seed: int,
    nominal: Sequence[bool],
    deltas: Sequence[float],
) -> list[int]:
    """Indices of ``k`` points chosen greedily by the MaxPro criterion (Joseph, Gul & Ba 2015).

    Each next point minimises the sum, over the points already chosen, of
    ``1 / prod_l (d_l**2 + delta_l)``: a small difference in any single setting makes the
    product small and the term large, so the points spread along every setting, not only in
    the full space. ``d_l`` is the coordinate difference (0 or 1 for a nominal setting). The
    first point is drawn with ``seed``; ties go to the lower index, so the result is
    deterministic.
    """
    n = len(coords)
    if k > n:
        raise ValueError(f"asked for {k} points from a pool of {n}")
    if k <= 0:
        return []
    pts = [list(map(float, p)) for p in coords]
    dims = range(len(deltas))

    def term(a: list[float], b: list[float]) -> float:
        prod = 1.0
        for i in dims:
            d = (0.0 if a[i] == b[i] else 1.0) if nominal[i] else a[i] - b[i]
            prod *= d * d + deltas[i]
        return 1.0 / prod

    chosen = [random.Random(seed).randrange(n)]
    taken = {chosen[0]}
    score = [term(p, pts[chosen[0]]) for p in pts]
    while len(chosen) < k:
        best = min((i for i in range(n) if i not in taken), key=lambda i: (score[i], i))
        chosen.append(best)
        taken.add(best)
        for i, p in enumerate(pts):
            if i not in taken:
                score[i] += term(p, pts[best])
    return chosen


def level_counts(points: Sequence[Mapping[str, Any]], spec: Mapping[str, Any]) -> dict[str, dict[str, int]]:
    """How often each level of every discrete setting appears in ``points`` (for the report)."""
    counts: dict[str, dict[str, int]] = {}
    for dim in spec["dims"]:
        if _levels(dim) is None:
            continue
        values = (list(range(int(dim["low"]), int(dim["high"]) + 1)) if dim["type"] == "int"
                  else list(dim["values"]))
        tally = {str(v): 0 for v in values}
        for p in points:
            tally[str(p[dim["name"]])] += 1
        counts[dim["name"]] = tally
    return counts


def maximin_select(unit_points: Sequence[Sequence[float]], k: int, seed: int) -> list[int]:
    """Indices of ``k`` points chosen greedily to maximise the smallest distance between them.

    The first point is drawn with ``seed``; each next one is the point farthest from all
    chosen so far (ties go to the lower index), so the result is deterministic.
    """
    n = len(unit_points)
    if k > n:
        raise ValueError(f"asked for {k} points from a pool of {n}")
    if k <= 0:
        return []
    pts = [list(map(float, p)) for p in unit_points]
    chosen = [random.Random(seed).randrange(n)]
    nearest = [math.dist(p, pts[chosen[0]]) for p in pts]
    while len(chosen) < k:
        best = max(range(n), key=lambda i: (nearest[i], -i))
        chosen.append(best)
        for i, p in enumerate(pts):
            dist = math.dist(p, pts[best])
            if dist < nearest[i]:
                nearest[i] = dist
    return chosen


def window_case_name(point_name: str, benchmark: str) -> str:
    return f"window_{point_name}_{benchmark}"


def _study_case(study: dict[str, Any], benchmark: str, study_path: Path, n_procs: int) -> dict[str, Any]:
    cases = [c for c in study["cases"] if c["benchmark"] == benchmark]
    if not cases:
        raise ValueError(f"benchmark {benchmark!r} is not a case of {study_path}")
    return dict(cases[0], n_procs=n_procs)


def _point_case(
    study: dict[str, Any],
    case: dict[str, Any],
    name: str,
    point: dict[str, Any],
    spec: dict[str, Any],
    facts: dict[str, Any],
    extra: dict[str, Any],
    case_dir: Path,
    *,
    dry_run: bool,
) -> Path | None:
    """One case of a named point, set up as the study's case, with ``extra`` layered last.

    The point must be feasible on the benchmark, every searched setting must reach the
    merged config, and the generated dictionaries must hold the study's fixed values.
    """
    from benchmarks.run_benchmark import generate_benchmark_case
    from benchmarks.sensitivity import (
        fixed_values_not_written,
        merged_search_config,
        search_case_layers,
        settings_not_applied,
    )

    benchmark = case["benchmark"]
    problems = point_problems(point, spec)
    y_plus = y_plus_check(point, facts, spec)
    if problems or not y_plus["feasible"]:
        raise ValueError(f"point {name!r} is not feasible on {benchmark}: {problems or y_plus}")
    combo = {"name": name, "settings": point_to_settings(point, spec)}
    wrong = settings_not_applied(merged_search_config(study, case, combo), combo["settings"])
    if wrong:
        raise RuntimeError(f"point {name!r}: settings not applied: " + "; ".join(wrong))
    layers = search_case_layers(study, case, combo)
    layers.append(extra)
    out = generate_benchmark_case(benchmark, case_dir=case_dir, dry_run=dry_run, config_overrides=layers)
    if out is None:
        return None
    missing = fixed_values_not_written(Path(out), study.get("fixed_expect"))
    if missing:
        raise RuntimeError(f"point {name!r}: fixed values not written: " + "; ".join(missing))
    return Path(out)


def window_cases(
    study_path: Path,
    points_path: Path,
    benchmark: str,
    *,
    cases_root: Path,
    n_procs: int,
    dry_run: bool = False,
) -> list[Path]:
    """Mesh-only cases of named points on one benchmark, set up exactly as the study's case.

    For the budget-window checks (plan §6, Phase 0): each point's settings are layered
    on the study's ``common_overrides`` and the benchmark's case ``overrides``, then the
    solve is cut to one iteration so the run reports the mesh (cells, snappyHexMesh time)
    and stops. Every point must be feasible on the benchmark.
    """
    study = json.loads(Path(study_path).read_text(encoding="utf-8"))
    study.setdefault("name", Path(study_path).stem)
    case = _study_case(study, benchmark, study_path, n_procs)
    doc = json.loads(Path(points_path).read_text(encoding="utf-8"))
    spec = load_spec(Path(points_path).parent / doc["spec"])
    facts = benchmark_facts(benchmark)
    written: list[Path] = []
    for name, point in doc["points"].items():
        # The thin-stack rule is not applied here: window checks are how its fraction is measured.
        print(f"{name}: last prism layer / finest surface cell = {last_layer_ratio(point, facts, spec):.3f}")
        extra = {"case_name": window_case_name(name, benchmark),
                 "solver": {"end_time": 1, "write_interval": 1},
                 "slurm": {"time": doc.get("slurm_time", "04:00:00")}}
        out = _point_case(study, case, name, point, spec, facts, extra,
                          Path(cases_root) / window_case_name(name, benchmark), dry_run=dry_run)
        if out is not None:
            written.append(out)
    return written


def repeat_case_name(run: dict[str, Any]) -> str:
    node = str(run["node"]).split("-")[1]
    whole = "_whole" if run.get("exclusive") is True else ""
    repeat = f"_r{int(run['repeat'])}" if run.get("repeat") is not None else ""
    return f"repeat_{run['point']}_{run['benchmark']}_{node}_{int(run['n_procs'])}c{repeat}{whole}"


def repeat_runs(doc: dict[str, Any], batch: int | None = None) -> list[dict[str, Any]]:
    """The design's runs (all, or one batch), checked: known point, positive cores, no duplicate."""
    runs = [r for r in doc["runs"] if batch is None or r.get("batch") == batch]
    names = [repeat_case_name(r) for r in doc["runs"]]
    dup = sorted({n for n in names if names.count(n) > 1})
    if dup:
        raise ValueError("runs repeat the same point, case, node and core count: " + ", ".join(dup))
    for r in runs:
        if r["point"] not in doc["points"]:
            raise ValueError(f"run {repeat_case_name(r)}: unknown point {r['point']!r}")
        if not isinstance(r["n_procs"], int) or isinstance(r["n_procs"], bool) or r["n_procs"] < 1:
            raise ValueError(f"run of {r['point']} on {r['benchmark']}: n_procs must be a positive integer")
        if not isinstance(r.get("exclusive"), bool):
            raise ValueError(f"run {repeat_case_name(r)}: 'exclusive' must be true or false (whole node or shared)")
    return runs


def repeat_cases(
    study_path: Path,
    design_path: Path,
    *,
    cases_root: Path,
    batch: int | None = None,
    facts: dict[str, dict[str, Any]] | None = None,
    dry_run: bool = False,
) -> list[Path]:
    """Cases of the Phase 0 repeatability runs (plan §6), set up exactly as the study's cases.

    Each run is a named point on a benchmark at a core count, pinned to a node. A timing
    run takes the node whole (``exclusive: true``) so its stage-clock wall time is not
    shared; a shared run (``exclusive: false``) measures forces, cells and histories only,
    and its time is not used for cost. A run may set its own ``mem_per_cpu``. The solve
    runs ``end_time`` iterations with no convergence stop (``monitor.min_iters`` above the
    end time; the divergence guard stays on), so every repeat has a full force history.
    Unlike the window checks, the thin-stack rule applies: these points stand for the search.
    """
    study = json.loads(Path(study_path).read_text(encoding="utf-8"))
    study.setdefault("name", Path(study_path).stem)
    doc = json.loads(Path(design_path).read_text(encoding="utf-8"))
    spec = load_spec(Path(design_path).parent / doc["spec"])
    end_time = int(doc["end_time"])
    min_ratio = (spec.get("fixed") or {}).get("min_last_layer_ratio")
    facts = dict(facts or {})
    written: list[Path] = []
    for run in repeat_runs(doc, batch):
        bench = run["benchmark"]
        if bench not in facts:
            facts[bench] = benchmark_facts(bench)
        point = doc["points"][run["point"]]
        ratio = last_layer_ratio(point, facts[bench], spec)
        if min_ratio is not None and ratio < float(min_ratio):
            raise ValueError(f"point {run['point']!r}: prism stack too thin on {bench} ({ratio:.3f})")
        name = repeat_case_name(run)
        extra = {"case_name": name,
                 "solver": {"end_time": end_time, "write_interval": end_time, "reconstruct": "latest"},
                 "monitor": {"min_iters": end_time + 1},
                 "slurm": {"time": run["time"], "nodelist": run["node"], "exclusive": run["exclusive"]}}
        if run.get("mem_per_cpu"):
            extra["slurm"]["mem_per_cpu"] = run["mem_per_cpu"]
        case = _study_case(study, bench, study_path, int(run["n_procs"]))
        out = _point_case(study, case, run["point"], point, spec, facts[bench], extra,
                          Path(cases_root) / name, dry_run=dry_run)
        if out is not None:
            written.append(out)
    return written


def main(argv: Sequence[str] | None = None) -> int:
    """``facts`` caches each benchmark's geometry facts; ``pool`` draws the feasible pool and the design."""
    import argparse

    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("facts", help="read each benchmark's STLs once and store its geometry facts")
    f.add_argument("benchmarks", nargs="+")
    f.add_argument("--out", type=Path, required=True, help="facts JSON (updated in place)")
    p = sub.add_parser("pool", help="draw the Sobol pool, keep feasible points, pick the initial design")
    p.add_argument("--spec", type=Path, required=True)
    p.add_argument("--facts", type=Path, required=True)
    p.add_argument("--log2", type=int, default=14, help="pool size is 2**log2")
    p.add_argument("--seed", type=int, required=True)
    p.add_argument("--design", type=int, default=256,
                   help="initial design size (plan revision 5+: 256)")
    p.add_argument("--select", choices=("maxpro", "maximin"), default="maxpro",
                   help="how the design is picked from the feasible pool (plan: maxpro)")
    p.add_argument("--out", type=Path, required=True)
    rv = sub.add_parser("resolution-v", help="write the 256-run resolution-V Phase 1 step 3 design")
    rv.add_argument("--out", type=Path, help="write the design JSON (default: print a summary)")
    rc = sub.add_parser("r-candidates", help="pick the declared thin-stack-ratio boundary candidates")
    rc.add_argument("--spec", type=Path, required=True)
    rc.add_argument("--benchmarks", nargs="+",
                    default=["ev_car", "zerihan_double_datum_h0158", "tyrrell026_ground_h0112"],
                    help="benchmarks the candidates must be feasible on")
    rc.add_argument("--ratio-benchmark", default="ev_car")
    rc.add_argument("--out", type=Path, help="write candidates JSON")
    w = sub.add_parser("window", help="mesh-only cases of named points on one benchmark (budget-window check)")
    w.add_argument("--study", type=Path, required=True, help="study whose case set-up the cases copy")
    w.add_argument("--points", type=Path, required=True, help="named points JSON (its 'spec' is relative to it)")
    w.add_argument("--benchmark", required=True)
    w.add_argument("--cores", type=int, required=True)
    w.add_argument("--cases-root", type=Path, default=REPO_ROOT / "cases")
    w.add_argument("--dry-run", action="store_true")
    r = sub.add_parser("repeats", help="cases of the Phase 0 repeatability runs (plan section 6)")
    r.add_argument("--study", type=Path, required=True, help="study whose case set-up the cases copy")
    r.add_argument("--design", type=Path, required=True, help="repeat design JSON (its 'spec' is relative to it)")
    r.add_argument("--batch", type=int, help="only this batch of runs")
    r.add_argument("--facts", type=Path, help="facts JSON (else each benchmark's STLs are read)")
    r.add_argument("--cases-root", type=Path, default=REPO_ROOT / "cases")
    r.add_argument("--dry-run", action="store_true")
    c = sub.add_parser("cap-check", help="check whether max_surface_level caps any point of a space spec")
    c.add_argument("--spec", type=Path, required=True)
    c.add_argument("--max-surface-level", type=int, default=7,
                   help="preset max_surface_level (7 at the benchmarks' standard fidelity)")
    c.add_argument("--auto-size", action="store_true", help="note that feature-based auto_size is enabled")
    args = ap.parse_args(argv)

    if args.cmd == "cap-check":
        spec = load_spec(args.spec)
        problems = check_spec(spec)
        if problems:
            print("spec problems:\n  " + "\n  ".join(problems), file=sys.stderr)
            return 1
        print(json.dumps(max_surface_level_check(
            spec, preset_max_level=args.max_surface_level, auto_size=args.auto_size), indent=2))
        return 0

    if args.cmd == "resolution-v":
        doc = resolution_v_design()
        report = verify_resolution_v_design(doc)
        if not report["ok"]:
            print("design verification failed: " + "; ".join(report["problems"]), file=sys.stderr)
            return 1
        if args.out:
            args.out.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
            print(f"wrote {args.out} ({report['n_runs']} runs x {report['n_factors']} factors, "
                  f"rank {report['model_rank']}, resolution {report['resolution']})")
        else:
            print(json.dumps({k: v for k, v in report.items() if k != "aliases_2fi_3fi"}, indent=2))
        return 0

    if args.cmd == "r-candidates":
        spec = load_spec(args.spec)
        problems = check_spec(spec)
        if problems:
            print("spec problems:\n  " + "\n  ".join(problems), file=sys.stderr)
            return 1
        facts = {name: benchmark_facts(name) for name in args.benchmarks}
        if args.ratio_benchmark not in facts:
            print(f"ratio benchmark {args.ratio_benchmark!r} must be in --benchmarks", file=sys.stderr)
            return 1
        doc = {
            "name": "phase1_r_boundary_candidates",
            "factor": "thin-stack ratio r (pool-rejection threshold only)",
            "ratio_benchmark": args.ratio_benchmark,
            "grid": _r_probe_grid(spec),
            "candidates": r_boundary_candidates(
                spec, facts, ratio_benchmark=args.ratio_benchmark),
        }
        text = json.dumps(doc, indent=2) + "\n"
        if args.out:
            args.out.write_text(text, encoding="utf-8")
            print(f"wrote {args.out} ({len(doc['candidates'])} candidates)")
        else:
            print(text, end="")
        return 0

    if args.cmd == "repeats":
        known = json.loads(args.facts.read_text(encoding="utf-8")) if args.facts else None
        out = repeat_cases(args.study, args.design, cases_root=args.cases_root, batch=args.batch,
                           facts=known, dry_run=args.dry_run)
        print(f"{len(out)} case(s) written" if not args.dry_run else "dry run complete")
        return 0

    if args.cmd == "window":
        out = window_cases(args.study, args.points, args.benchmark, cases_root=args.cases_root,
                           n_procs=args.cores, dry_run=args.dry_run)
        print(f"{len(out)} case(s) written" if not args.dry_run else "dry run complete")
        return 0

    if args.cmd == "facts":
        store = json.loads(args.out.read_text(encoding="utf-8")) if args.out.is_file() else {}
        for name in args.benchmarks:
            store[name] = benchmark_facts(name)
            print(f"{name}: {store[name]}")
        args.out.write_text(json.dumps(store, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        return 0

    spec = load_spec(args.spec)
    problems = check_spec(spec)
    if problems:
        print("spec problems:\n  " + "\n  ".join(problems), file=sys.stderr)
        return 1
    facts = json.loads(args.facts.read_text(encoding="utf-8"))
    pool = build_pool(sobol_unit(args.log2, len(DIM_NAMES), args.seed), spec, facts)
    if args.select == "maxpro":
        nominal, deltas = maxpro_terms(spec)
        coords = [design_coords(e["unit"], spec) for e in pool["feasible"]]
        picks = maxpro_select(coords, args.design, args.seed, nominal, deltas)
    else:
        picks = maximin_select([e["unit"] for e in pool["feasible"]], args.design, args.seed)
    # The spec and facts are copied in, so the design records exactly what it was drawn from.
    out = {"spec": str(args.spec), "spec_content": spec, "facts": facts,
           "seed": args.seed, "log2": args.log2, "benchmarks": sorted(facts),
           "total": pool["total"], "feasible": len(pool["feasible"]), "rejected": pool["rejected"],
           "select": args.select,
           "level_counts": level_counts([pool["feasible"][i]["point"] for i in picks], spec),
           "design": [dict(pool["feasible"][i], pool_index=i) for i in picks]}
    args.out.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(f"pool {pool['total']}: {len(pool['feasible'])} feasible; design of {len(picks)} written to {args.out}")
    for reason, count in pool["rejected"].items():
        print(f"  rejected {count}: {reason}")
    for name, tally in out["level_counts"].items():
        print(f"  {name}: {tally}")
    return 0


__all__ = [
    "DIM_NAMES",
    "benchmark_facts",
    "build_pool",
    "cells_per_length",
    "check_spec",
    "load_spec",
    "design_coords",
    "last_layer_ratio",
    "level_counts",
    "maximin_select",
    "maxpro_select",
    "maxpro_terms",
    "point_problems",
    "point_to_settings",
    "sobol_unit",
    "unit_to_point",
    "window_cases",
    "y_plus_check",
]


if __name__ == "__main__":
    sys.exit(main())
