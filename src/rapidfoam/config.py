"""Configuration loading, defaults, and validation.

The user config is minimal — just geometry + flow conditions.
Everything else is derived from universal defaults that work for any geometry.
"""

from __future__ import annotations

import copy
import json
import logging
import math
import re
from pathlib import Path
from typing import Any, Mapping

from rapidfoam.core.hostlist import expand_hostlist
from rapidfoam.meshing.quality import LAYERING_LIMITS, QUALITY_LIMITS, RELAXED_LIMITS

log = logging.getLogger(__name__)

_SAFE_CASE_NAME_RE = re.compile(r"^[A-Za-z0-9_.-]+$")
_SAFE_SLURM_TOKEN_RE = re.compile(r"^[A-Za-z0-9_.-]+$")
_SAFE_SLURM_TIME_RE = re.compile(r"^(auto|\d+(-\d{1,2})?(:\d{1,2}){0,2})$")
_SAFE_SLURM_MEM_RE = re.compile(r"^\d+[KMGTP]?$", re.IGNORECASE)
_SAFE_SLURM_HOSTLIST_RE = re.compile(r"^[A-Za-z0-9_.,\[\]-]+$")
_SAFE_MODULE_NAME_RE = re.compile(r"^[A-Za-z0-9_.+/:-]+$")
_SAFE_SOURCE_PATH_RE = re.compile(
    r"^(?:\$HOME|\$\{HOME\}|\$[A-Za-z_][A-Za-z0-9_]*|\$\{[A-Za-z_][A-Za-z0-9_]*\})?[A-Za-z0-9_./+-]+$"
)


def _is_safe(pattern: re.Pattern[str], value: str) -> bool:
    """Whole-string match, ignoring spaces around the value but not line breaks: it is written as given."""
    return pattern.fullmatch(value.strip(" \t")) is not None


def validate_slurm_fields(slurm_cfg: Mapping[str, Any]) -> list[str]:
    """Validate SLURM string fields interpolated into ``run.sh`` (prevents shell injection)."""
    errors: list[str] = []
    if not isinstance(slurm_cfg, Mapping):
        return errors

    for key in ("qos", "partition"):
        val = slurm_cfg.get(key)
        if val is not None and (not isinstance(val, str) or not _is_safe(_SAFE_SLURM_TOKEN_RE, val)):
            errors.append(f"slurm.{key} must contain only letters, digits, '.', '_', or '-' (got {val!r})")

    time_val = slurm_cfg.get("time")
    if time_val is not None and (not isinstance(time_val, str) or not _is_safe(_SAFE_SLURM_TIME_RE, time_val)):
        errors.append(f"slurm.time must be 'auto' or a SLURM time string like '04:00:00' (got {time_val!r})")

    mem_val = slurm_cfg.get("mem_per_cpu")
    if mem_val is not None and (not isinstance(mem_val, str) or not _is_safe(_SAFE_SLURM_MEM_RE, mem_val)):
        errors.append(f"slurm.mem_per_cpu must be a memory size like '2G' or '4096M' (got {mem_val!r})")

    for key in ("exclude", "nodelist"):
        val = slurm_cfg.get(key)
        if val is None:
            continue
        items = val if isinstance(val, list) else [val]
        if isinstance(val, (str, list)) and items:
            for item in items:
                if isinstance(item, str) and item.strip() and not _is_safe(_SAFE_SLURM_HOSTLIST_RE, item):
                    errors.append(f"slurm.{key} contains invalid characters: {item!r}")

    mod_val = slurm_cfg.get("openfoam_module")
    if mod_val is not None:
        mods = mod_val if isinstance(mod_val, list) else [mod_val]
        if not isinstance(mod_val, (str, list)) or any(
            not isinstance(m, str) or not _is_safe(_SAFE_MODULE_NAME_RE, m) for m in mods
        ):
            errors.append("slurm.openfoam_module entries must be safe module names (e.g. 'GCC/11.3.0')")

    src_val = slurm_cfg.get("openfoam_source")
    if src_val is not None and src_val != "":
        if not isinstance(src_val, str) or not _is_safe(_SAFE_SOURCE_PATH_RE, src_val):
            errors.append(
                "slurm.openfoam_source must be a clean bashrc path (e.g. '$HOME/OpenFOAM/OpenFOAM-v2606/etc/bashrc')"
            )

    return errors

# ============================================================
# UNIVERSAL DEFAULTS — Settings that work for any geometry
# ============================================================

# Fixed project-relative layout (not configurable): the Studio and CLI both
# resolve geometry and cases against these, and the web layer relies on the
# fixed base for its path-traversal checks.
STL_DIR = "stl"
CASE_DIR = "cases"

DEFAULT_CONFIG: dict[str, Any] = {
    "case_name": "my_case",
    "stl_files": [],

    # Flow conditions
    "flow": {
        "velocity": 16.67,          # m/s
        "direction": "-z",          # freestream direction
        # Ground BC mode: "moving" (moving road), "fixed" (stationary no-slip tunnel floor), or "slip" (free air).
        "ground_mode": "moving",
        # Optional flow-axis coordinate (metres) where the no-slip/moving ground starts;
        # ground faces upstream of it are split into a slip patch (<ground>_upstream)
        # via topoSet + createPatch. Unset/null keeps the whole ground uniform.
        # Optional partial-width moving belt (rolling road), unset/null by default:
        #   "belt": {"min": [x, y, z], "max": [x, y, z]}
        # Ground faces inside the box (its up-axis extent is ignored) move into
        # <ground>_belt, which moves at the free-stream speed; the rest of the
        # floor keeps flow.ground_mode, which must be "fixed". Same
        # topoSet + createPatch step as ground_no_slip_start.
    },

    # Optional wheel treatment (core/wheels.py), absent by default so generated
    # output is unchanged:
    #   "wheels": {
    #       "parts": [],               # STL stems, or {"stl", "rotating", "centre", "axis", "radius"}
    #       "include_in_forces": true, # false: leave the wheels out of the total forces
    #       "contact": {
    #           "plinth": false,         # generate a contact plinth under each tyre
    #           "height": null,          # plinth height, m (null: 2 % of the tyre radius)
    #           "refinement_level": null # null: coarsest level with the plinth >= 3 cells tall
    #       }
    #   }
    # A rotating part (default) gets rotatingWallVelocity with omega = U / r so the
    # tread moves with the ground; it must hold one wheel. centre/axis/radius are
    # derived from the STL bounding box unless given.

    # Output axes
    "outputs": {
        "drag_axis": "-z",
        "downforce_axis": "-y",
    },

    # Fluid properties (air at sea level, 20°C)
    "fluid": {
        "nu": 1.516e-5,
        "rho": 1.225,
    },

    # Turbulence (k-omega SST with wall functions — universal choice)
    "turbulence": {
        "model": "kOmegaSST",
        "intensity": 0.005,      # 0.5% — typical for external aero / FSAE
        "nut_ratio": 10,
    },

    # Domain patches
    "patches": {
        "inlet": "inlet",
        "outlet": "outlet",
        "ground": "ground",
        "walls": "farField",
        "symmetry": "symmetry",
    },

    # Force references
    "force_refs": {
        "lRef": 1.0,
        "Aref": 1.0,
        "CofR": [0, 0, 0],
    },

    # Vehicle geometry (for aero-balance / center-of-pressure handoff)
    "vehicle": {
        "wheelbase": None,        # m
        "front_weight_pct": None, # static front weight fraction, %
    },

    # Parallel
    "parallel": {
        "n_procs": 10,
        "method": "scotch",
    },

    # SLURM
    "slurm": {
        "qos": "cu_hpc",
        "partition": "cpu",
        "nodes": 1,
        "time": "auto",
        "mem_per_cpu": "2G",
        "cpus_per_task": 1,
        "exclude": None,          # optional SLURM --exclude node list (str or list of str)
        "nodelist": None,         # optional SLURM --nodelist: pin the job to these node(s) (str or list of str)
        "exclusive": False,       # SLURM --exclusive: the whole node, no other jobs (for timed budget runs)
        "openfoam_module": None,
        "openfoam_source": "$HOME/OpenFOAM/OpenFOAM-v2606/etc/bashrc",
    },

    # Solver settings (conservative, never-diverge)
    "solver": {
        "end_time": 800,
        "write_interval": 400,
        "purge_write": 2,
        # Parallel field reconstruction after simpleFoam:
        #   "latest" — reconstruct only the latest time directory (default; halves disk & time)
        #   "all"    — reconstruct all written time directories
        #   "none"   — skip reconstructPar (keeps postProcessing/ forces & logs;
        #              ideal for high-throughput optimization trials)
        "reconstruct": "latest",
    },

    # Background convergence auto-stop & divergence guard (convergence_monitor.py)
    "monitor": {
        "threshold": 0.5,             # percent rolling stdev / half-window drift for auto-stop
        "window": 200,                # iterations averaged
        "min_iters": 300,             # minimum iterations before checking convergence
        "interval": 10,               # polling interval (seconds)
        "blowup_factor": 50.0,        # divergence guard multiplier (<= 0 disables)
        "blowup_window": 50,          # rolling reference window for divergence guard
        "fail_on_divergence": True,   # exit 2 from Allrun/run.sh when divergence guard fires
        # Stop rule: "window" tests scatter and drift over `window`; "blocks" (opt-in)
        # stops when half the range of the last n_blocks averages of block_iters
        # iterations is below `threshold` %, so a lift that keeps oscillating around a
        # settled average still stops.
        "rule": "window",
        "block_iters": 100,
        "n_blocks": 5,
    },

    # Numerical schemes — stable second-order bounded across U, k, and omega
    "schemes": {
        "div_U": "bounded Gauss limitedLinear 1",
        "div_k": "bounded Gauss limitedLinear 1",
        "div_omega": "bounded Gauss limitedLinear 1",
        "grad": "cellLimited Gauss linear 1",
        "laplacian": "Gauss linear limited corrected 0.5",
        "snGrad": "limited corrected 0.5",
        "wallDist": "meshWave",
    },

    # Linear solvers
    "linear_solvers": {
        "p": {
            "solver": "GAMG",
            "smoother": "DICGaussSeidel",
            "tolerance": 1e-7,
            "relTol": 0.01,
            "nPreSweeps": 0,
            "nPostSweeps": 2,
            "cacheAgglomeration": True,
            "agglomerator": "faceAreaPair",
            "nCellsInCoarsestLevel": 500,
            "mergeLevels": 2,
        },
        "U": {
            "solver": "PBiCGStab",
            "preconditioner": "DILU",
            "tolerance": 1e-8,
            "relTol": 0.01,
            "minIter": 1,
        },
    },

    # SIMPLE algorithm (SIMPLEC — more stable than classic SIMPLE)
    "simple": {
        "nNonOrthogonalCorrectors": 2,
        "consistent": True,
    },

    # Relaxation — SIMPLEC-optimized (consistent formulation enables U=0.7, p=0.7)
    "relaxation": {
        "fields": {"p": 0.7},
        "equations": {"U": 0.7, "k": 0.5, "omega": 0.5},
    },

    # Wall functions (Spalding bridges entire y+ range)
    "wall_functions": {
        "nut": "nutUSpaldingWallFunction",
        "k": "kqRWallFunction",
        "omega": "omegaWallFunction",
    },

    # Mesh — snappy settings (geometry-independent)
    "snap": {
        "nSmoothPatch": 5,
        "tolerance": 2.0,
        "nSolveIter": 300,
        "nRelaxIter": 20,
        "nFeatureSnapIter": 20,
        "implicitFeatureSnap": True,
        "explicitFeatureSnap": True,
        "multiRegionFeatureSnap": False,
    },

    # Boundary layers. The defaults below are tuned for robust boundary-layer
    # coverage on real, complex geometry (multi-part cars): keep the full
    # first-layer gate (min_thickness_ratio 1.0), bound the layer thickness
    # (maxFaceThicknessRatio) so thick prisms cannot wreck skewness, and use a
    # dedicated layer pass (two_pass) with a bounded quality gate. The layer
    # featureAngle 60 (snappy tutorial value) and min_thickness_ratio 1.0 are
    # the product follow-up winner (benchmarks/sensitivity/spaces/
    # product_followup_evaluation_2026-12-20.json).
    "layers": {
        "n_layers": 5,
        "expansion_ratio": 1.15,
        # relativeSizes=true: thicknesses are fractions of the local cell size
        # relativeSizes=false: thicknesses are absolute, in metres
        "relativeSizes": True,
        "first_layer_thickness": 0.3,   # fraction of cell (or metres if relativeSizes=false)
        "min_thickness": 0.05,          # same units as first_layer_thickness
        # Fraction of the derived first layer used as minThickness. 1.0 keeps the
        # all-or-nothing full-first-layer gate; <1 lets snappy keep partial layer
        # stacks instead of dropping them entirely.
        "min_thickness_ratio": 1.0,
        "y_plus_target": None,          # absolute near-wall target; overrides first_layer_thickness
        "featureAngle": 60,
        "slipFeatureAngle": 30,
        "nGrow": 0,
        # Layer thickness ceiling as a fraction of the local face. 0.5 bounds
        # layer-induced skewness (a real case measured max skewness 14 at 0.7)
        # while still building the y+~30 first layer on standard surfaces.
        # Opt-in layers.y_plus_fit can raise this (up to 0.8) for target matching.
        "maxFaceThicknessRatio": 0.5,
        "nSmoothSurfaceNormals": 3,
        "nSmoothThickness": 20,
        "nSmoothNormals": 3,
        "nRelaxIter": 15,
        "nBufferCellsNoExtrude": 0,
        "nLayerIter": 75,
        "maxAlignedCells": 200000,
        "minMedialAxisAngle": 90,
        "maxThicknessToMedialRatio": 0.3,
        "nMedialAxisIter": 10,
        "nSmoothDisplacement": 0,
        "detectExtrusionIsland": True,
        "nRelaxedIter": 20,
        "ground_layers": False,
        "ground_n_layers": 2,
        # Two-pass meshing: pass 1 castellates and snaps, pass 2 adds layers with
        # the quality gate relaxed (system/snappyHexMeshDict_layering) to reach
        # much higher boundary-layer coverage on complex geometry. On by default
        # (it costs ~30-80% more meshing time); set false for a single pass.
        "two_pass": True,
        # Opt-in target-matching tool (bool): when true and the requested y+
        # target cannot be built at the current surface resolution, raise
        # maxFaceThicknessRatio (up to 0.8, surface levels untouched) so the
        # target is met instead of being clamped; if even 0.8 cannot build it,
        # the plain clamp + warning applies. Off by default (it is a
        # coverage/target trade-off, not a coverage lever).
        "y_plus_fit": False,
        # Skin-friction law behind the y+ -> first-layer estimate: "auto" uses the
        # laminar Blasius mean Cf below Re 5e5 (on the model's flow length) and the
        # turbulent 1/7-power law above; "turbulent" uses the turbulent law at
        # every Re, which matches fully turbulent runs of small models.
        "y_plus_correlation": "auto",
        # What to do when maxFaceThicknessRatio cannot build the y+ target's first
        # layer: "clamp" builds the thinner, buildable layer and reports it;
        # "error" refuses to generate the case (for studies that must build the
        # y+ they ask for).
        "y_plus_infeasible": "clamp",
    },

    # Feature extraction (140° captures real aero edges without cosmetic CAD seams)
    "feature_extract": {
        "extractionMethod": "extractFromSurface",
        "includedAngle": 140,
    },

    # Diagnostic surface/field outputs for ParaView inspection of the spatial
    # load map (wall shear stress, the wall pressure as the p boundary) and the
    # y+ field, plus the fieldMinMax text reduction (max y+ value + location)
    # the telemetry can read. Cheap enough to leave on; set a flag false to
    # suppress.
    "field_outputs": {
        "wall_shear_stress": True,
        "y_plus": True,
        "field_min_max": True,
        "vorticity": False,
        # Opt-in: sample y+ on the model walls with face geometry so the run reports
        # its area-weighted y+ distribution (share of area per y+ band, percentiles).
        "y_plus_distribution": False,
    },

    # Mesh quality controls. snappyHexMesh's limits are where it stops *trying*,
    # not where a mesh becomes good, so they are set near the CFD-practical good
    # bands (verdict_bands below) to push it to actually fix bad faces. The
    # tiers themselves live in meshing/quality.py (single tuning source):
    #   main      -> system/snappyHexMeshDict
    #   relaxed   -> in-iteration fallback for the main gate
    #   layering  -> system/snappyHexMeshDict_layering (bounded relaxation;
    #                this gate bounds the final mesh quality)
    # Tightening costs meshing time; verify with `read_forces.py --mesh`.
    "mesh_quality": {
        **QUALITY_LIMITS,
        # Good/caution bands for the mesh-quality verdict (independent of the
        # snappyHexMesh pass/fail limits above). "good" is the value at which a
        # metric is considered healthy; "caution" is the boundary beyond which
        # it is marginal/bad. Override per team standard.
        "verdict_bands": {
            "max_non_ortho": {"good": 60.0, "caution": 70.0},
            "max_skewness": {"good": 2.0, "caution": 4.0},
            "max_aspect_ratio": {"good": 50.0, "caution": 100.0},
            "min_determinant": {"good": 0.05, "caution": 0.001},
            "min_interp_weight": {"good": 0.1, "caution": 0.01},
            "min_volume_ratio": {"good": 0.05, "caution": 0.01},
            # Fraction of all cells. snappy's 2:1 refinement transitions always
            # produce some concave cells (typically ~0.5-3%); only a large share
            # indicates a geometry/snapping problem.
            "concave_cells": {"good": 0.03, "caution": 0.10},
            # Fraction of the requested layer stack actually built per patch.
            # Partial stacks (0.5-0.9) are normal on complex geometry and warn;
            # below 0.5 is real dropout. The realised y+ is authoritative.
            "layer_coverage": {"good": 0.9, "caution": 0.5},
        },
        "relaxed": dict(RELAXED_LIMITS),
        # meshQualityControls for the two-pass layering pass
        # (system/snappyHexMeshDict_layering). A bounded relaxation of the main
        # gate: enough margin to keep boundary-layer coverage, bounded so the
        # final mesh stays inside the good/caution bands. Override per case with
        # mesh_quality.layering_relaxed.
        "layering_relaxed": dict(LAYERING_LIMITS),
    },

    # Post-mesh guard: stop before the solver when checkMesh finds zero- or
    # negative-volume cells. Such a mesh gives no valid result (the solve
    # usually crashes; if it survives, the forces are invalid), so the guard only
    # saves the solve. Turn off to get forces from a broken mesh for inspection.
    "mesh_check": {
        "stop_on_invalid_cells": True,
    },

    # Pre-mesh surface integrity gate (surfaceCheck). Runs before meshing and
    # aborts on leaking/self-intersecting/illegal geometry so a dirty CAD export
    # fails fast instead of after a long snappyHexMesh run. A symmetry half model
    # is open along the cut and is exempt from the closure requirement.
    "surface_check": {
        "enabled": True,
        "enforce": False,                  # abort the run on defects; false = run + report only
        "check_self_intersection": True,   # -checkSelfIntersection (slower on big meshes)
        "allow_open": False,               # permit an open surface without a symmetry plane
        "max_illegal_triangles": 0,
        "max_unconnected_parts": 1,
    },

    # Grid-independence study defaults (workflow, not a fidelity preset). A study
    # builds three cases from one base config that differ ONLY in
    # mesh_params.cells_per_length — physics, near-wall layers and end_time are
    # pinned — so the resulting forces form a valid refinement ladder.
    "grid_study": {
        "levels": [20, 30, 45],            # cells_per_length, coarse -> fine
        "co_refine_surface": False,        # true also steps surface_level/edge_level by rung (+0/+1/+2)
        "cd_threshold": 0.03,              # fine vs previous Cd tolerance
        "cl_threshold": 0.05,              # fine vs previous Cl tolerance
        # Per-level SLURM resources so the fine mesh is not starved by the base's
        # (usually smaller) walltime/memory.
        "slurm": {
            "time": ["04:00:00", "08:00:00", "14:00:00"],
            "mem_per_cpu": ["2G", "2G", "4G"],
        },
    },

    # potentialFoam
    "potential_flow": {
        "nNonOrthogonalCorrectors": 10,
    },
}


# ============================================================
# CONFIG LOADING
# ============================================================

def deep_merge(base: dict, override: dict) -> dict:
    """Recursively merge override dict into base dict."""
    result = copy.deepcopy(base)
    for key, val in override.items():
        if key.startswith("_"):
            continue
        if isinstance(val, dict):
            result[key] = deep_merge(result.get(key, {}) if isinstance(result.get(key), dict) else {}, val)
        else:
            result[key] = copy.deepcopy(val)
    return result


def effective_config(raw_user: dict[str, Any]) -> dict[str, Any]:
    """Resolve a raw user config (defaults + top-level keys + ``overrides``).

    This is the single merge used by both the file loader and the web layer, so
    the effective settings are identical whether a case is generated by the CLI
    or the Studio. Comment keys (``_``-prefixed) are dropped, matching
    ``deep_merge``.
    """
    if not isinstance(raw_user, dict):
        raise ValueError("Config must be a JSON object")
    clean_cfg = {k: v for k, v in raw_user.items() if not k.startswith("_")}
    overrides = clean_cfg.pop("overrides", {})
    if not isinstance(overrides, dict):
        raise ValueError("'overrides' must be an object")
    cfg = deep_merge(DEFAULT_CONFIG, clean_cfg)
    if overrides:
        cfg = deep_merge(cfg, overrides)
    # An explicit null in mesh_params means "unset" (validate() accepts it as such), so drop
    # the key: readers then fall back to the fidelity preset instead of using None.
    if isinstance(cfg.get("mesh_params"), dict):
        cfg["mesh_params"] = {k: v for k, v in cfg["mesh_params"].items() if v is not None}
    # Read-only compatibility for legacy on-disk case_config.json files that used flow.ground.
    flow = cfg.get("flow")
    if isinstance(flow, dict) and "ground" in flow:
        legacy_ground = flow.pop("ground")
        raw_flow = clean_cfg.get("flow") if isinstance(clean_cfg.get("flow"), dict) else {}
        ovr_flow = overrides.get("flow") if isinstance(overrides.get("flow"), dict) else {}
        explicit_mode = ovr_flow.get("ground_mode") if "ground_mode" in ovr_flow else raw_flow.get("ground_mode")
        if explicit_mode is None and isinstance(legacy_ground, bool):
            flow["ground_mode"] = "moving" if legacy_ground else "slip"
    return cfg


def load_config(config_path: str | Path) -> dict[str, Any]:
    """Load user config JSON and merge with universal defaults.

    User only needs to specify:
      - case_name
      - stl_files
      - flow (velocity, direction, ground_mode)
      - outputs (drag_axis, downforce_axis)

    Everything else uses universal defaults.
    """
    config_path = Path(config_path)
    with open(config_path, encoding="utf-8") as f:
        user_cfg = json.load(f)
    return effective_config(user_cfg)


# ============================================================
# VALIDATION
# ============================================================

def validate(
    cfg: dict[str, Any],
    project_dir: Path,
    *,
    stl_paths: Mapping[str, Path | str] | None = None,
) -> tuple[list[str], list[str]]:
    """Validate config. Returns (errors, warnings).

    When ``stl_paths`` is provided (mapping STL stem or filename to an explicit
    file path on disk), those entries are validated directly instead of looking
    them up under ``project_dir / stl/``.
    """
    errors: list[str] = []
    warnings: list[str] = []

    from rapidfoam.core.axes import parse_axis
    from rapidfoam.core.faces import face_assignments, face_role
    from rapidfoam.meshing.presets import FIDELITY_PRESETS

    # Check containers before dereferencing nested values.
    sections = [key for key, value in DEFAULT_CONFIG.items() if isinstance(value, dict)]
    for section in sections + ["mesh_params", "domain"]:
        if not isinstance(cfg.get(section, {}), dict):
            errors.append(f"'{section}' must be an object")
    if errors:
        return errors, warnings

    def finite(value: Any) -> bool:
        return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)

    def vector(value: Any, label: str) -> bool:
        valid = isinstance(value, (list, tuple)) and len(value) == 3 and all(finite(v) for v in value)
        if not valid:
            errors.append(f"{label} must contain three finite numbers")
        return valid

    def positive(section: str, key: str, integer: bool = False, allow_zero: bool = False) -> None:
        value = cfg.get(section, {}).get(key)
        if key not in cfg.get(section, {}):
            return
        if (not finite(value) or (value < 0 if allow_zero else value <= 0)
                or (integer and not isinstance(value, int))):
            errors.append(f"{section}.{key} must be a finite {'integer' if integer else 'number'} "
                          f"{'≥ 0' if allow_zero else '> 0'}")

    # Required fields
    stl_files = cfg.get("stl_files")
    if not isinstance(stl_files, list) or not stl_files or not all(isinstance(n, str) and n for n in stl_files):
        errors.append("'stl_files' is required (list of STL filenames)")
        stl_files = []

    name = cfg.get("case_name")
    if not isinstance(name, str) or not name or name in (".", "..") or not _SAFE_CASE_NAME_RE.fullmatch(name):
        errors.append("'case_name' must be a nonempty folder name using only letters, digits, '.', '_', or '-'")
    if not isinstance(cfg.get("fidelity", "standard"), str) or cfg.get("fidelity", "standard") not in FIDELITY_PRESETS:
        errors.append("fidelity must be fast, standard, or fine")

    # Flow
    flow = cfg.get("flow", {})
    positive("flow", "velocity")
    ground_mode = flow.get("ground_mode")
    if not isinstance(ground_mode, str) or ground_mode.strip().lower() not in ("moving", "fixed", "slip"):
        errors.append("flow.ground_mode must be 'moving', 'fixed', or 'slip'")

    split_start = flow.get("ground_no_slip_start")
    if split_start is not None:
        if not finite(split_start):
            errors.append(
                "flow.ground_no_slip_start must be a finite number (metres along the flow axis) or null"
            )
        elif isinstance(ground_mode, str) and ground_mode.strip().lower() == "slip":
            errors.append(
                "flow.ground_no_slip_start requires an active ground "
                "(cannot be used when flow.ground_mode is 'slip')"
            )

    try:
        parse_axis(flow.get("direction", ""))
    except ValueError as e:
        errors.append(f"flow.direction: {e}")

    # Output axes
    outputs = cfg.get("outputs", {})
    for key in ("drag_axis", "downforce_axis"):
        try:
            parse_axis(outputs.get(key, ""))
        except ValueError as e:
            errors.append(f"outputs.{key}: {e}")

    # STL files
    explicit_stls: dict[str, Path] = {}
    if stl_paths:
        for raw_key, raw_path in stl_paths.items():
            key_stem = raw_key.rsplit(".", 1)[0] if "." in raw_key else raw_key
            explicit_stls[key_stem] = Path(raw_path)

    stl_dir = project_dir / STL_DIR
    need_stl_dir = False
    stems: set[str] = set()
    for name in stl_files:
        stem = name.rsplit(".", 1)[0] if "." in name else name
        if not stem or stem in stems or any(c in name for c in '/\\\r\n'):
            errors.append(f"STL names must be filenames with unique nonempty stems: {name!r}")
            continue
        stems.add(stem)
        if stem in explicit_stls:
            if not explicit_stls[stem].is_file():
                errors.append(f"STL not found: '{name}' at {explicit_stls[stem]}")
        else:
            need_stl_dir = True

    if need_stl_dir:
        if not stl_dir.is_dir():
            errors.append(f"STL directory not found: {stl_dir}")
        else:
            for name in stl_files:
                stem = name.rsplit(".", 1)[0] if "." in name else name
                if not stem or stem in explicit_stls or any(c in name for c in '/\\\r\n'):
                    continue
                found = _find_stl(stl_dir, name)
                if not found:
                    errors.append(f"STL not found: '{name}' in {stl_dir}")
    elif not stl_files and not stl_dir.is_dir() and not explicit_stls:
        errors.append(f"STL directory not found: {stl_dir}")

    # Patches
    required_patches = {"inlet", "outlet", "ground", "walls", "symmetry"}
    missing = required_patches - set(cfg.get("patches", {}).keys())
    if missing:
        errors.append(f"Missing patch keys: {missing}")
    patch_names = list(cfg.get("patches", {}).values())
    if not all(isinstance(n, str) and n and not any(c.isspace() for c in n) for n in patch_names):
        errors.append("patch names must be nonempty strings without whitespace")
    elif len(set(patch_names)) != len(patch_names):
        errors.append("patch names must be unique")

    for section, keys in {
        "fluid": ("nu", "rho"), "turbulence": ("intensity", "nut_ratio"),
        "solver": ("end_time", "write_interval"),
        "layers": ("expansion_ratio", "first_layer_thickness", "min_thickness"),
        "force_refs": ("lRef", "Aref"),
    }.items():
        for key in keys:
            positive(section, key)

    # Physics guardrails: fail fast on the two common turbulence footguns.
    turb_model = cfg.get("turbulence", {}).get("model")
    if isinstance(turb_model, str) and turb_model.strip().lower() != "komegasst":
        warnings.append(
            f"turbulence.model '{turb_model}' is not kOmegaSST; the default wall_functions "
            "(nutUSpaldingWallFunction / omegaWallFunction / kqRWallFunction) and the y+ "
            "presets assume a k-omega model — set wall_functions to match the model."
        )
    intensity = cfg.get("turbulence", {}).get("intensity")
    if finite(intensity) and intensity >= 0.2:
        warnings.append(
            f"turbulence.intensity {intensity:g} is a fraction (0.005 = 0.5%), not a "
            "percentage; values at or above 0.2 are unusually high for external aero."
        )

    # Expert numeric guardrails. These sections are not shown in the shipped
    # config, but an override typo would otherwise fail late at run time — or
    # silently fall back to a default (mesh_quality) — so validate ranges here.
    relaxation = cfg.get("relaxation", {})
    for group in ("fields", "equations"):
        values = relaxation.get(group)
        if not isinstance(values, dict):
            continue
        for key, value in values.items():
            if not finite(value) or value <= 0:
                errors.append(f"relaxation.{group}.{key} must be a finite number > 0")
            elif value > 1.0:
                warnings.append(
                    f"relaxation.{group}.{key} {value:g} > 1 — under-relaxation above 1 "
                    "usually destabilises the solve."
                )
    simple = cfg.get("simple", {})
    correctors = simple.get("nNonOrthogonalCorrectors")
    if correctors is not None and (
            not isinstance(correctors, int) or isinstance(correctors, bool) or correctors < 0):
        errors.append("simple.nNonOrthogonalCorrectors must be an integer >= 0")
    if "consistent" in simple and not isinstance(simple["consistent"], bool):
        errors.append("simple.consistent must be true or false")

    solvers = cfg.get("linear_solvers", {})
    for name in ("p", "U"):
        block = solvers.get(name)
        if not isinstance(block, dict):
            continue
        tol = block.get("tolerance")
        if tol is not None and (not finite(tol) or tol <= 0):
            errors.append(f"linear_solvers.{name}.tolerance must be a finite number > 0")
        rel = block.get("relTol")
        if rel is not None and (not finite(rel) or not (0.0 <= rel <= 1.0)):
            errors.append(f"linear_solvers.{name}.relTol must be a number in [0, 1]")

    snap = cfg.get("snap", {})
    snap_tolerance = snap.get("tolerance")
    if snap_tolerance is not None and (not finite(snap_tolerance) or snap_tolerance <= 0):
        errors.append("snap.tolerance must be a finite number > 0")
    for key in ("nSmoothPatch", "nSolveIter", "nRelaxIter", "nFeatureSnapIter"):
        value = snap.get(key)
        if value is not None and (
                not isinstance(value, int) or isinstance(value, bool) or value < 0):
            errors.append(f"snap.{key} must be an integer >= 0")
    for key in ("implicitFeatureSnap", "explicitFeatureSnap", "multiRegionFeatureSnap"):
        if key in snap and not isinstance(snap[key], bool):
            errors.append(f"snap.{key} must be true or false")

    method = cfg.get("parallel", {}).get("method")
    if not isinstance(method, str) or not method or any(c.isspace() for c in method):
        errors.append("parallel.method must be a nonempty string without whitespace")
    elif method.lower() not in {"scotch", "ptscotch", "hierarchical", "simple", "metis", "manual"}:
        warnings.append(
            f"parallel.method '{method}' is not a standard OpenFOAM method "
            "(scotch/ptscotch/hierarchical/simple/metis/manual); decomposePar will "
            "fail at run time if it is not recognised."
        )

    included = cfg.get("feature_extract", {}).get("includedAngle")
    if included is not None and (not finite(included) or not (0.0 < included <= 180.0)):
        errors.append("feature_extract.includedAngle must be a number in (0, 180]")
    for key in ("featureAngle", "slipFeatureAngle"):
        value = cfg.get("layers", {}).get(key)
        if value is not None and (not finite(value) or not (0.0 <= value <= 180.0)):
            errors.append(f"layers.{key} must be a number in [0, 180]")

    pot_correctors = cfg.get("potential_flow", {}).get("nNonOrthogonalCorrectors")
    if pot_correctors is not None and (
            not isinstance(pot_correctors, int) or isinstance(pot_correctors, bool)
            or pot_correctors < 0):
        errors.append("potential_flow.nNonOrthogonalCorrectors must be an integer >= 0")

    quality = cfg.get("mesh_quality", {})
    for key in QUALITY_LIMITS:
        value = quality.get(key)
        if value is not None and not finite(value):
            errors.append(f"mesh_quality.{key} must be a finite number")

    reconstruct = cfg.get("solver", {}).get("reconstruct", "latest")
    if not isinstance(reconstruct, str) or reconstruct.strip().lower() not in ("all", "latest", "none"):
        errors.append("solver.reconstruct must be 'all', 'latest', or 'none'")

    slurm_cfg = cfg.get("slurm", {}) if isinstance(cfg.get("slurm"), dict) else {}
    node_lists_ok = True
    for key, example in (("exclude", "cpu-dx360m4-[01-02]"), ("nodelist", "cpu-sr850-01")):
        value = slurm_cfg.get(key)
        if value is None:
            continue
        items = value if isinstance(value, list) else [value]
        if (
            not isinstance(value, (str, list))
            or not items
            or any(
                not isinstance(it, str) or not it.strip() or any(c.isspace() for c in it.strip())
                for it in items
            )
        ):
            node_lists_ok = False
            errors.append(
                f"slurm.{key} must be a non-empty node string (e.g. '{example}') "
                "or list of node strings without whitespace"
            )
    if node_lists_ok and slurm_cfg.get("nodelist") is not None:
        pinned = expand_hostlist(slurm_cfg["nodelist"])
        nodes = slurm_cfg.get("nodes", 1)
        if isinstance(nodes, int) and not isinstance(nodes, bool) and nodes >= 1 and len(pinned) > nodes:
            errors.append(
                f"slurm.nodelist names {len(pinned)} nodes but slurm.nodes is {nodes}: SLURM must use "
                "every listed node, so the job would never start (list one node per job, or leave it "
                "unset and use slurm.exclude)"
            )
        both = sorted(set(pinned) & set(expand_hostlist(slurm_cfg.get("exclude"))))
        if both:
            errors.append(f"slurm.nodelist and slurm.exclude both name {', '.join(both)}")

    if isinstance(slurm_cfg, dict) and "exclusive" in slurm_cfg and not isinstance(slurm_cfg["exclusive"], bool):
        errors.append("slurm.exclusive must be true or false")
    errors.extend(validate_slurm_fields(slurm_cfg))

    monitor_cfg = cfg.get("monitor", {})
    if isinstance(monitor_cfg, dict):
        positive("monitor", "threshold")
        positive("monitor", "interval")
        mon_win = monitor_cfg.get("window")
        if mon_win is not None and (
                not isinstance(mon_win, int) or isinstance(mon_win, bool) or mon_win < 2):
            errors.append("monitor.window must be an integer >= 2")
        mon_min = monitor_cfg.get("min_iters")
        if mon_min is not None and (
                not isinstance(mon_min, int) or isinstance(mon_min, bool) or mon_min < 1):
            errors.append("monitor.min_iters must be an integer >= 1")
        mon_bf = monitor_cfg.get("blowup_factor")
        if mon_bf is not None and not finite(mon_bf):
            errors.append("monitor.blowup_factor must be a finite number")
        mon_bw = monitor_cfg.get("blowup_window")
        if mon_bw is not None and (
                not isinstance(mon_bw, int) or isinstance(mon_bw, bool) or mon_bw < 2):
            errors.append("monitor.blowup_window must be an integer >= 2")
        if "fail_on_divergence" in monitor_cfg and not isinstance(monitor_cfg["fail_on_divergence"], bool):
            errors.append("monitor.fail_on_divergence must be true or false")
        if monitor_cfg.get("rule", "window") not in ("window", "blocks"):
            errors.append('monitor.rule must be "window" or "blocks"')
        for key, low in (("block_iters", 1), ("n_blocks", 2)):
            value = monitor_cfg.get(key)
            if value is not None and (not isinstance(value, int) or isinstance(value, bool) or value < low):
                errors.append(f"monitor.{key} must be an integer >= {low}")

    end_time = cfg.get("solver", {}).get("end_time")
    write_interval = cfg.get("solver", {}).get("write_interval")
    if finite(end_time) and finite(write_interval) and write_interval >= end_time:
        warnings.append(
            f"solver.write_interval {write_interval:g} >= solver.end_time {end_time:g}: "
            "no intermediate write is produced, so a crash or divergence loses the whole "
            "run. Set write_interval below end_time."
        )

    vehicle = cfg.get("vehicle", {})
    wheelbase = vehicle.get("wheelbase")
    front_pct = vehicle.get("front_weight_pct")
    if front_pct is None:
        front_pct = vehicle.get("front_pct")  # legacy name
    if wheelbase is not None and (not finite(wheelbase) or wheelbase <= 0):
        errors.append("vehicle.wheelbase must be a finite number > 0 (or null)")
    if front_pct is not None and (not finite(front_pct) or not (0.0 <= front_pct <= 100.0)):
        errors.append("vehicle.front_weight_pct must be a number in [0, 100] (or null)")
    if (wheelbase is None) != (front_pct is None):
        warnings.append(
            "vehicle: set both wheelbase and front_weight_pct for the aero-balance / "
            "centre-of-pressure handoff; with only one, it is unavailable."
        )

    grid_study = cfg.get("grid_study", {})
    levels = grid_study.get("levels")
    if levels is not None and (
            not isinstance(levels, (list, tuple)) or len(levels) < 2
            or not all(finite(v) and 5.0 <= v <= 100.0 for v in levels)
            or any(b <= a for a, b in zip(levels, levels[1:]))):
        errors.append(
            "grid_study.levels must be >= 2 strictly increasing numbers between 5 "
            "and 100 (cells_per_length)"
        )
    for key in ("cd_threshold", "cl_threshold"):
        value = grid_study.get(key)
        if value is not None and (not finite(value) or value <= 0):
            errors.append(f"grid_study.{key} must be a finite number > 0")
    if "co_refine_surface" in grid_study and not isinstance(grid_study["co_refine_surface"], bool):
        errors.append("grid_study.co_refine_surface must be true or false")
    gs_slurm = grid_study.get("slurm")
    if isinstance(gs_slurm, dict) and isinstance(levels, (list, tuple)):
        for key in ("time", "mem_per_cpu"):
            values = gs_slurm.get(key)
            if values is not None and (
                    not isinstance(values, (list, tuple)) or len(values) != len(levels)):
                errors.append(
                    f"grid_study.slurm.{key} must be a list matching grid_study.levels "
                    f"({len(levels)} entries)"
                )

    base_cell = cfg.get("mesh_params", {}).get("base_cell_size")
    if base_cell is not None and base_cell != "auto":
        positive("mesh_params", "base_cell_size")
    cells_per_length = cfg.get("mesh_params", {}).get("cells_per_length")
    if cells_per_length is not None and (
            not finite(cells_per_length) or not (5.0 <= cells_per_length <= 100.0)):
        errors.append("mesh_params.cells_per_length must be a number between 5 and 100")
    auto_size = cfg.get("mesh_params", {}).get("auto_size")
    if auto_size is not None and not isinstance(auto_size, bool):
        errors.append("mesh_params.auto_size must be true or false")
    ground_gap = cfg.get("mesh_params", {}).get("ground_gap")
    if ground_gap is not None:
        if not isinstance(ground_gap, dict):
            errors.append("mesh_params.ground_gap must be an object")
        else:
            known = {"enabled", "level", "parts", "max_gap_ratio", "height_cap_ratio", "grid"}
            unknown = sorted(k for k in ground_gap if k not in known and not str(k).startswith("_"))
            if unknown:
                errors.append(f"mesh_params.ground_gap has unknown keys: {', '.join(unknown)}")
            if "enabled" in ground_gap and not isinstance(ground_gap["enabled"], bool):
                errors.append("mesh_params.ground_gap.enabled must be true or false")
            gg_level = ground_gap.get("level")
            if gg_level is not None and (
                    not isinstance(gg_level, int) or isinstance(gg_level, bool) or not (0 <= gg_level <= 12)):
                errors.append("mesh_params.ground_gap.level must be an integer from 0 to 12 (or null)")
            gg_parts = ground_gap.get("parts")
            if gg_parts is not None and (
                    not isinstance(gg_parts, list) or not gg_parts
                    or not all(isinstance(p, str) and p for p in gg_parts)):
                errors.append("mesh_params.ground_gap.parts must be a non-empty list of STL names (or null)")
            for key, lo, hi in (("max_gap_ratio", 0.0, 10.0), ("height_cap_ratio", 0.0, 1.0)):
                val = ground_gap.get(key)
                if val is not None and (not finite(val) or not (lo < val <= hi)):
                    errors.append(f"mesh_params.ground_gap.{key} must be a number in ({lo:g}, {hi:g}]")
            gg_grid = ground_gap.get("grid")
            if gg_grid is not None and (
                    not isinstance(gg_grid, list) or len(gg_grid) != 2
                    or not all(isinstance(n, int) and not isinstance(n, bool) and 1 <= n <= 1024 for n in gg_grid)):
                errors.append("mesh_params.ground_gap.grid must be two integers from 1 to 1024")
    auto_gap = cfg.get("mesh_params", {}).get("auto_gap")
    if auto_gap is not None and not isinstance(auto_gap, bool):
        errors.append("mesh_params.auto_gap must be true or false")
    auto_gap_extra = cfg.get("mesh_params", {}).get("auto_gap_extra_level")
    if auto_gap_extra is not None and not isinstance(auto_gap_extra, bool):
        errors.append("mesh_params.auto_gap_extra_level must be true or false")
    feature_percentile = cfg.get("mesh_params", {}).get("feature_percentile")
    if feature_percentile is not None and (
            not finite(feature_percentile) or not (0.0 < feature_percentile <= 100.0)):
        errors.append("mesh_params.feature_percentile must be a number in (0, 100]")
    feature_cells = cfg.get("mesh_params", {}).get("feature_cells")
    if feature_cells is not None and (not finite(feature_cells) or feature_cells <= 0):
        errors.append("mesh_params.feature_cells must be a positive number")
    max_surface_level = cfg.get("mesh_params", {}).get("max_surface_level")
    if max_surface_level is not None and (
            not isinstance(max_surface_level, int) or isinstance(max_surface_level, bool)
            or max_surface_level < 1):
        errors.append("mesh_params.max_surface_level must be an integer >= 1")
    auto_feature_angle = cfg.get("mesh_params", {}).get("auto_feature_angle")
    if auto_feature_angle is not None and not isinstance(auto_feature_angle, bool):
        errors.append("mesh_params.auto_feature_angle must be true or false")
    crease_percentile = cfg.get("mesh_params", {}).get("crease_percentile")
    if crease_percentile is not None and (
            not finite(crease_percentile) or not (0.0 <= crease_percentile <= 100.0)):
        errors.append("mesh_params.crease_percentile must be a number in [0, 100]")
    feature_angle_ratio = cfg.get("mesh_params", {}).get("feature_angle_ratio")
    if feature_angle_ratio is not None and (
            not finite(feature_angle_ratio) or not (0.05 <= feature_angle_ratio <= 1.0)):
        errors.append("mesh_params.feature_angle_ratio must be a number in (0, 1]")
    crease_angle_floor = cfg.get("mesh_params", {}).get("crease_angle_floor")
    if crease_angle_floor is not None and (
            not finite(crease_angle_floor) or not (0.0 <= crease_angle_floor < 90.0)):
        errors.append("mesh_params.crease_angle_floor must be a number in [0, 90)")
    resolve_feature_angle = cfg.get("mesh_params", {}).get("resolveFeatureAngle")
    if resolve_feature_angle is not None and (
            not finite(resolve_feature_angle) or not (0.0 < resolve_feature_angle <= 180.0)):
        errors.append("mesh_params.resolveFeatureAngle must be a number in (0, 180]")
    grading = cfg.get("mesh_params", {}).get("grading")
    if grading is not None and not isinstance(grading, bool):
        if isinstance(grading, str):
            if grading.strip().lower() not in ("auto", "core", "off", "none", "uniform"):
                errors.append("mesh_params.grading must be 'auto', 'core', 'off', or three positive numbers")
        elif isinstance(grading, (list, tuple)):
            if len(grading) != 3 or not all(finite(v) and v > 0 for v in grading):
                errors.append("mesh_params.grading must be three positive numbers")
        else:
            errors.append("mesh_params.grading must be 'auto', 'off', or three positive numbers")
    grading_ratio = cfg.get("mesh_params", {}).get("grading_ratio")
    if grading_ratio is not None and (
            not finite(grading_ratio) or not (1.0 <= grading_ratio <= 20.0)):
        errors.append("mesh_params.grading_ratio must be a number between 1 and 20")
    if "ground_layers" in cfg.get("layers", {}) and not isinstance(cfg["layers"]["ground_layers"], bool):
        errors.append("layers.ground_layers must be true or false")
    if "two_pass" in cfg.get("layers", {}) and not isinstance(cfg["layers"]["two_pass"], bool):
        errors.append("layers.two_pass must be true or false")
    min_ratio = cfg.get("layers", {}).get("min_thickness_ratio")
    if min_ratio is not None:
        if not finite(min_ratio) or min_ratio <= 0 or min_ratio > 1.0:
            errors.append("layers.min_thickness_ratio must be a finite number in (0, 1]")
    y_plus_fit = cfg.get("layers", {}).get("y_plus_fit")
    if y_plus_fit is not None and not isinstance(y_plus_fit, bool):
        errors.append("layers.y_plus_fit must be true or false")
    y_plus_correlation = cfg.get("layers", {}).get("y_plus_correlation")
    if y_plus_correlation is not None and y_plus_correlation not in ("auto", "turbulent"):
        errors.append("layers.y_plus_correlation must be 'auto' or 'turbulent'")
    y_plus_infeasible = cfg.get("layers", {}).get("y_plus_infeasible")
    if y_plus_infeasible is not None and y_plus_infeasible not in ("clamp", "error"):
        errors.append("layers.y_plus_infeasible must be 'clamp' or 'error'")
    max_stack_m = cfg.get("layers", {}).get("max_stack_m")
    if max_stack_m is not None:
        if not finite(max_stack_m) or max_stack_m <= 0:
            errors.append("layers.max_stack_m must be a positive finite number (metres)")
    if cfg.get("layers", {}).get("two_pass") is True:
        warnings.append(
            "layers.two_pass is enabled: the layering pass uses a bounded relaxed "
            "mesh-quality gate (mesh_quality.layering_relaxed, default "
            f"maxNonOrtho {LAYERING_LIMITS['maxNonOrtho']:g} / "
            f"maxInternalSkewness {LAYERING_LIMITS['maxInternalSkewness']:g}) to reach "
            "higher boundary-layer coverage. Verify the result with checkMesh and "
            "taper the limits back if quality degrades."
        )
    verdict_bands = cfg.get("mesh_quality", {}).get("verdict_bands")
    if verdict_bands is not None:
        if not isinstance(verdict_bands, dict):
            errors.append("mesh_quality.verdict_bands must be an object")
        else:
            for metric, band in verdict_bands.items():
                if not isinstance(band, dict) or set(band) != {"good", "caution"}:
                    errors.append(
                        f"mesh_quality.verdict_bands.{metric} must have exactly "
                        f"'good' and 'caution' numbers"
                    )
                elif not finite(band.get("good")) or not finite(band.get("caution")):
                    errors.append(
                        f"mesh_quality.verdict_bands.{metric}.good/caution must be finite numbers"
                    )
    def _validate_gap(spec: dict[str, Any], label: str) -> None:
        gl = spec.get("gap_level")
        if gl is not None and (
                not isinstance(gl, (list, tuple)) or len(gl) != 3
                or not all(isinstance(v, int) and not isinstance(v, bool) for v in gl)
                or gl[0] < 1 or gl[1] < 0 or gl[1] > gl[2]):
            errors.append(
                f"{label}.gap_level must be [nCellsMin, levelMin, levelMax] "
                "with integers nCellsMin >= 1 and 0 <= levelMin <= levelMax"
            )
        gm = spec.get("gap_mode")
        if gm is not None and (
                not isinstance(gm, str) or gm.strip().lower() not in ("inside", "outside", "mixed")):
            errors.append(f"{label}.gap_mode must be 'inside', 'outside', or 'mixed'")

    regions = cfg.get("mesh_regions")
    if regions is not None:
        if not isinstance(regions, dict):
            errors.append("mesh_regions must be an object mapping STL stems to overrides")
        else:
            known_stems = {n.rsplit(".", 1)[0] if "." in n else n for n in stl_files}
            for stem, spec in regions.items():
                if stem not in known_stems:
                    warnings.append(f"mesh_regions: '{stem}' is not one of stl_files {sorted(known_stems)}")
                if not isinstance(spec, dict):
                    errors.append(f"mesh_regions.{stem} must be an object")
                    continue
                extra = set(spec) - {"surface_level", "edge_level", "n_layers", "gap_level", "gap_mode"}
                if extra:
                    errors.append(f"mesh_regions.{stem} has unknown keys: {sorted(extra)}")
                level = spec.get("surface_level")
                if level is not None and (
                        not isinstance(level, (list, tuple)) or len(level) != 2
                        or not all(isinstance(n, int) and not isinstance(n, bool) and n >= 0 for n in level)
                        or level[0] > level[1]):
                    errors.append(f"mesh_regions.{stem}.surface_level must be two ordered nonnegative integers")
                for key in ("edge_level", "n_layers"):
                    value = spec.get(key)
                    if value is not None and (
                            not isinstance(value, int) or isinstance(value, bool) or value < 0):
                        errors.append(f"mesh_regions.{stem}.{key} must be a nonnegative integer")
                _validate_gap(spec, f"mesh_regions.{stem}")
    relaxed = cfg.get("mesh_quality", {}).get("relaxed")
    if relaxed is not None:
        if not isinstance(relaxed, dict):
            errors.append("mesh_quality.relaxed must be an object")
        else:
            for key, value in relaxed.items():
                if not finite(value):
                    errors.append(f"mesh_quality.relaxed.{key} must be a finite number")
    layering_relaxed = cfg.get("mesh_quality", {}).get("layering_relaxed")
    if layering_relaxed is not None:
        if not isinstance(layering_relaxed, dict):
            errors.append("mesh_quality.layering_relaxed must be an object")
        else:
            for key, value in layering_relaxed.items():
                if not finite(value):
                    errors.append(f"mesh_quality.layering_relaxed.{key} must be a finite number")
            # The layering pass bounds the final mesh; a main gate tightened far
            # below the default layering gate would let the layer pass undo it.
            main_nonortho = cfg.get("mesh_quality", {}).get("maxNonOrtho")
            lay_nonortho = layering_relaxed.get("maxNonOrtho")
            margin = LAYERING_LIMITS["maxNonOrtho"] - QUALITY_LIMITS["maxNonOrtho"]
            if (finite(main_nonortho) and finite(lay_nonortho)
                    and float(lay_nonortho) - float(main_nonortho) > margin + 1e-9):
                warnings.append(
                    f"mesh_quality.layering_relaxed.maxNonOrtho ({float(lay_nonortho):g}) is "
                    f"looser than mesh_quality.maxNonOrtho ({float(main_nonortho):g}) by more "
                    f"than the default bounded margin ({margin:g}); the layering pass will "
                    "bound the final mesh at the layering limit. Lower "
                    "layering_relaxed.maxNonOrtho to match the tightened main gate."
                )
    mesh_check = cfg.get("mesh_check", {})
    if not isinstance(mesh_check, dict):
        errors.append("mesh_check must be an object")
    elif "stop_on_invalid_cells" in mesh_check and not isinstance(mesh_check["stop_on_invalid_cells"], bool):
        errors.append("mesh_check.stop_on_invalid_cells must be true or false")
    surface_check = cfg.get("surface_check", {})
    for key in ("enabled", "enforce", "check_self_intersection", "allow_open"):
        if key in surface_check and not isinstance(surface_check[key], bool):
            errors.append(f"surface_check.{key} must be true or false")
    for key in ("max_illegal_triangles", "max_unconnected_parts"):
        value = surface_check.get(key)
        if value is not None and (not isinstance(value, int)
                                  or isinstance(value, bool) or value < 0):
            errors.append(f"surface_check.{key} must be an integer ≥ 0")
    field_outputs = cfg.get("field_outputs", {})
    if not isinstance(field_outputs, dict):
        errors.append("'field_outputs' must be an object")
    else:
        for key in ("wall_shear_stress", "y_plus", "field_min_max", "vorticity", "y_plus_distribution"):
            if key in field_outputs and not isinstance(field_outputs[key], bool):
                errors.append(f"field_outputs.{key} must be true or false")
    for section, keys in {
        "parallel": ("n_procs",), "slurm": ("nodes", "cpus_per_task"),
        "mesh_params": ("maxGlobalCells", "maxLocalCells", "nCellsBetweenLevels"),
    }.items():
        for key in keys:
            positive(section, key, integer=True)
    for key in ("near_wake_length", "far_wake_length", "near_wake_length_factor", "far_wake_length_factor"):
        positive("mesh_params", key)
    for reg_key in ("refinement_regions", "extra_refinement_regions"):
        reg_list = cfg.get("mesh_params", {}).get(reg_key)
        if reg_list is not None:
            if not isinstance(reg_list, list):
                errors.append(f"mesh_params.{reg_key} must be a list of region objects")
            else:
                seen_names: set[str] = set()
                for idx, item in enumerate(reg_list):
                    label = f"mesh_params.{reg_key}[{idx}]"
                    if not isinstance(item, dict):
                        errors.append(f"{label} must be an object")
                        continue
                    rname = item.get("name")
                    if not isinstance(rname, str) or not rname or any(c.isspace() for c in rname):
                        errors.append(f"{label}.name must be a nonempty string without whitespace")
                    elif rname in seen_names:
                        errors.append(f"{label}.name '{rname}' is duplicated")
                    else:
                        seen_names.add(rname)
                    rmin_ok = vector(item.get("min"), f"{label}.min")
                    rmax_ok = vector(item.get("max"), f"{label}.max")
                    if rmin_ok and rmax_ok:
                        for ax in range(3):
                            if item["min"][ax] >= item["max"][ax]:
                                errors.append(f"{label}.min[{ax}] >= max[{ax}]")
                    rlvl = item.get("level")
                    if not isinstance(rlvl, int) or isinstance(rlvl, bool) or rlvl < 0:
                        errors.append(f"{label}.level must be a nonnegative integer")
                    _validate_gap(item, label)
    for key in ("edge_level", "near_wake_level", "far_wake_level", "wake_level", "minRefinementCells"):
        positive("mesh_params", key, integer=True, allow_zero=True)
    positive("layers", "n_layers", integer=True, allow_zero=True)
    positive("layers", "ground_n_layers", integer=True, allow_zero=True)
    positive("solver", "purge_write", integer=True, allow_zero=True)
    for key in cfg.get("domain", {}):
        if key.endswith("_factor"):
            positive("domain", key)
    blockage = cfg.get("domain", {}).get("blockage")
    if blockage is not None and (not finite(blockage) or not 0 < blockage <= 0.2):
        errors.append("domain.blockage must be null or a fraction > 0 and ≤ 0.2 (e.g. 0.005 for 0.5 %)")
    elif blockage is not None and isinstance(cfg.get("domain_box"), dict):
        warnings.append("domain.blockage is ignored: domain_box is given explicitly")
    floors = cfg.get("mesh_params", {}).get("wake_padding_floors")
    if floors is not None and floors not in ("absolute", "relative"):
        errors.append("mesh_params.wake_padding_floors must be 'absolute' or 'relative'")
    wake_start = cfg.get("mesh_params", {}).get("near_wake_start_factor")
    if wake_start is not None and (
            not finite(wake_start) or not (0.0 < wake_start < 1.0)):
        errors.append("mesh_params.near_wake_start_factor must be a number in (0, 1)")
    pad_scale = cfg.get("mesh_params", {}).get("wake_padding_scale")
    if pad_scale is not None and (not finite(pad_scale) or pad_scale <= 0):
        errors.append("mesh_params.wake_padding_scale must be a positive number")
    for key in ("ground_plane", "ground_clearance", "symmetry_plane", "centerline"):
        value = cfg.get(key)
        if value is not None and (not finite(value) or (key == "ground_clearance" and value < 0)):
            errors.append(f"{key} must be finite" + (" and ≥ 0" if key == "ground_clearance" else ""))
    vector(cfg["force_refs"].get("CofR"), "force_refs.CofR")
    mesh = cfg.get("mesh_params", {})
    for key in ("locationInMesh", "location_in_mesh"):
        if key in mesh:
            vector(mesh[key], f"mesh_params.{key}")
    level = mesh.get("surface_level")
    if level is not None and (not isinstance(level, (list, tuple)) or len(level) != 2
                             or not all(isinstance(n, int) and not isinstance(n, bool) and n >= 0 for n in level)
                             or level[0] > level[1]):
        errors.append("mesh_params.surface_level must be two ordered nonnegative integers")

    # Ground settings precedence warning
    if cfg.get("ground_plane") is not None and cfg.get("ground_clearance") is not None:
        warnings.append(
            f"Both 'ground_plane' ({cfg['ground_plane']}) and 'ground_clearance' "
            f"({cfg['ground_clearance']}) are defined; 'ground_plane' takes precedence."
        )

    # A layer stack that cannot reach minThickness makes snappyHexMesh unmark
    # every extrusion, silently adding 0 boundary layers.
    lay = cfg.get("layers", {})
    y_target = lay.get("y_plus_target")
    if y_target is not None:
        if not finite(y_target) or not (0.1 <= y_target <= 200):
            errors.append("layers.y_plus_target must be a finite number between 0.1 and 200 (or null)")
    n_layers = lay.get("n_layers")
    ratio = lay.get("expansion_ratio")
    first = lay.get("first_layer_thickness")
    min_th = lay.get("min_thickness")
    if (isinstance(n_layers, int) and not isinstance(n_layers, bool) and n_layers >= 1
            and finite(first) and finite(ratio) and finite(min_th)):
        if math.isclose(ratio, 1.0):
            total = first * n_layers
        else:
            total = first * (ratio ** n_layers - 1) / (ratio - 1)
        if total < min_th:
            mode = "fraction of cell size" if lay.get("relativeSizes", True) else "metres"
            warnings.append(
                f"layers.stack: first_layer_thickness {first:g} x {n_layers} layers "
                f"(expansion {ratio:g}) = {total:.3g} total, below min_thickness {min_th:g} "
                f"(units: {mode}) — snappyHexMesh will add 0 layers. Increase "
                f"first_layer_thickness/n_layers or lower min_thickness."
            )

    # Absolute layers thicker than the finest surface cell cannot be inserted
    # next to it (snappy respects maxFaceThicknessRatio), so layers silently drop.
    # Only meaningful for user-set absolute thicknesses; y+ resolution is clamped.
    mesh = cfg.get("mesh_params", {})
    base_cell = mesh.get("base_cell_size")
    surf_level = mesh.get("surface_level")
    if (lay.get("relativeSizes") is False and finite(first) and first > 0
            and finite(base_cell) and base_cell not in (None, "auto")
            and isinstance(surf_level, (list, tuple)) and len(surf_level) == 2
            and isinstance(surf_level[1], int) and not isinstance(surf_level[1], bool) and surf_level[1] >= 0):
        cell_fine = float(base_cell) / (2 ** surf_level[1])
        thickness_ratio = float(lay.get("maxFaceThicknessRatio", 0.5) or 0.5)
        if first > thickness_ratio * cell_fine:
            warnings.append(
                f"layers.first_layer_thickness {first:g} m exceeds "
                f"maxFaceThicknessRatio ({thickness_ratio:g}) of the finest "
                f"surface cell ({cell_fine:.3g} m, level {surf_level[1]}) — snappyHexMesh "
                f"may drop boundary layers. Reduce the thickness, raise surface_level, "
                f"lower base_cell_size, or enable layers.y_plus_fit."
            )

    # Domain box (can be "auto" or {"min": [x,y,z], "max": [x,y,z]})
    box = cfg.get("domain_box")
    if box not in ("auto", None) and not isinstance(box, dict):
        errors.append("'domain_box' must be 'auto' or a dict: {\"min\": [x,y,z], \"max\": [x,y,z]}")
    elif isinstance(box, dict):
        min_valid = vector(box.get("min"), "domain_box.min")
        max_valid = vector(box.get("max"), "domain_box.max")
        if min_valid and max_valid:
            for i in range(3):
                if box["min"][i] >= box["max"][i]:
                    errors.append(f"domain_box min[{i}] >= max[{i}]")

    # Geometry and field writers require independent flow and vertical axes.
    try:
        flow_vec = parse_axis(flow.get("direction", ""))
        up_vec = parse_axis(outputs.get("downforce_axis", ""))
        drag_vec = parse_axis(outputs.get("drag_axis", ""))
        if any(a and b for a, b in zip(flow_vec, up_vec)):
            errors.append("flow.direction and outputs.downforce_axis must use different axes")
        if any(a and b for a, b in zip(drag_vec, up_vec)):
            errors.append("drag_axis and downforce_axis must use different axes")
    except ValueError:
        pass
    faces = cfg.get("domain_faces")
    if "domain_faces" in cfg:
        if not isinstance(faces, dict) or set(faces) != {s+a for a in "xyz" for s in "-+"}:
            errors.append("domain_faces must assign all six faces: -x, +x, -y, +y, -z, +z")
        elif any(not isinstance(v, str) or face_role(cfg, v) not in required_patches for v in faces.values()):
            errors.append("domain_faces values must be boundary roles or configured patch names")
    if not errors:
        resolved = face_assignments(cfg)
        roles = {d: face_role(cfg, p) for d, p in resolved.items()}
        if "inlet" not in roles.values() or "outlet" not in roles.values():
            errors.append("domain_faces must include inlet and outlet")
        up_idx = next(i for i, v in enumerate(up_vec) if v)
        flow_idx = next(i for i, v in enumerate(flow_vec) if v)
        lateral_idx = next(i for i in range(3) if i not in (up_idx, flow_idx))
        for role, axis in (("ground", up_idx), ("symmetry", lateral_idx)):
            assigned = [d for d, r in roles.items() if r == role]
            if len(assigned) > 1 or any(d[-1] != "xyz"[axis] for d in assigned):
                errors.append(f"{role} must occupy at most one face on the {'xyz'[axis]} axis")
        if split_start is not None:
            if "ground" not in roles.values():
                errors.append("flow.ground_no_slip_start requires a ground face in domain_faces")
            upstream_patch = f"{cfg['patches']['ground']}_upstream"
            if upstream_patch in set(patch_names) or upstream_patch in stems:
                errors.append(
                    f"flow.ground_no_slip_start patch name '{upstream_patch}' collides with an "
                    "existing patch or STL name"
                )
            if isinstance(box, dict):
                dmin = float(box["min"][flow_idx])
                dmax = float(box["max"][flow_idx])
                if not (dmin < float(split_start) < dmax):
                    errors.append(
                        f"flow.ground_no_slip_start ({float(split_start):g}) must lie strictly "
                        f"inside domain_box along the {'xyz'[flow_idx]} axis ({dmin:g}, {dmax:g})"
                    )
        _validate_belt(cfg, errors, roles, stems, patch_names, flow_idx, int(flow_vec[flow_idx]), up_idx)
    _validate_wheels(cfg, errors, warnings, stems, patch_names)
    return errors, warnings


def _finite_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _validate_belt(
    cfg: dict[str, Any],
    errors: list[str],
    roles: Mapping[str, str],
    stems: set[str],
    patch_names: list[Any],
    flow_idx: int,
    flow_sign: int,
    up_idx: int,
) -> None:
    """Validate ``flow.belt`` (partial-width moving belt)."""
    flow = cfg.get("flow", {})
    belt = flow.get("belt")
    if belt is None:
        return
    if not isinstance(belt, dict) or set(belt) - {"min", "max"}:
        errors.append('flow.belt must be null or {"min": [x, y, z], "max": [x, y, z]}')
        return
    lo, hi = belt.get("min"), belt.get("max")
    if not all(isinstance(v, (list, tuple)) and len(v) == 3 and all(_finite_number(c) for c in v) for v in (lo, hi)):
        errors.append("flow.belt.min and flow.belt.max must each contain three finite numbers")
        return
    for i in range(3):
        if i != up_idx and not lo[i] < hi[i]:
            errors.append(f"flow.belt.min must be below flow.belt.max along {'xyz'[i]}")
    mode = flow.get("ground_mode")
    if not (isinstance(mode, str) and mode.strip().lower() == "fixed"):
        errors.append(
            "flow.belt needs flow.ground_mode 'fixed' (the floor outside the belt is a "
            "stationary no-slip wall)"
        )
    if "ground" not in roles.values():
        errors.append("flow.belt requires a ground face in domain_faces")
    belt_patch = f"{cfg['patches']['ground']}_belt"
    if belt_patch in set(patch_names) or belt_patch in stems:
        errors.append(f"flow.belt patch name '{belt_patch}' collides with an existing patch or STL name")
    split = flow.get("ground_no_slip_start")
    if _finite_number(split):
        upstream_edge = lo[flow_idx] if flow_sign > 0 else hi[flow_idx]
        if (upstream_edge < float(split)) if flow_sign > 0 else (upstream_edge > float(split)):
            errors.append(
                f"flow.belt must lie downstream of flow.ground_no_slip_start ({float(split):g}) "
                "so the two ground splits do not overlap"
            )


def _validate_wheels(
    cfg: dict[str, Any],
    errors: list[str],
    warnings: list[str],
    stems: set[str],
    patch_names: list[Any],
) -> None:
    """Validate the opt-in ``wheels`` section (see ``core/wheels.py``)."""
    from rapidfoam.core.faces import effective_ground_mode
    from rapidfoam.core.wheels import CONTACT_KEYS, PART_KEYS, axis_vector, plinth_patch_name

    if "wheels" not in cfg or cfg.get("wheels") is None:
        return
    wheels = cfg["wheels"]
    if not isinstance(wheels, dict):
        errors.append("'wheels' must be an object")
        return
    extra = set(wheels) - {"parts", "include_in_forces", "contact"}
    if extra:
        errors.append(f"wheels has unknown keys: {sorted(extra)}")
    parts = wheels.get("parts", [])
    if not isinstance(parts, list):
        errors.append("wheels.parts must be a list of STL stems or part objects")
        parts = []
    seen: set[str] = set()
    rotating_any = False
    for idx, item in enumerate(parts):
        label = f"wheels.parts[{idx}]"
        spec = {"stl": item} if isinstance(item, str) else item
        if not isinstance(spec, dict):
            errors.append(f"{label} must be an STL stem or an object")
            continue
        unknown = set(spec) - PART_KEYS
        if unknown:
            errors.append(f"{label} has unknown keys: {sorted(unknown)}")
        stl = spec.get("stl")
        stem = stl.rsplit(".", 1)[0] if isinstance(stl, str) and "." in stl else stl
        if not isinstance(stem, str) or not stem:
            errors.append(f"{label}.stl must name one of stl_files")
            continue
        if stem not in stems:
            errors.append(f"{label}.stl '{stem}' is not one of stl_files {sorted(stems)}")
        if stem in seen:
            errors.append(f"{label}.stl '{stem}' is listed twice")
        seen.add(stem)
        rotating = spec.get("rotating", True)
        if not isinstance(rotating, bool):
            errors.append(f"{label}.rotating must be true or false")
        rotating_any = rotating_any or rotating is True
        centre = spec.get("centre")
        if centre is not None and not (
                isinstance(centre, (list, tuple)) and len(centre) == 3 and all(_finite_number(v) for v in centre)):
            errors.append(f"{label}.centre must be null or three finite numbers")
        axis = spec.get("axis")
        if axis is not None and axis_vector(axis) is None:
            errors.append(f"{label}.axis must be null, '+x'..'-z', or three finite numbers (not all zero)")
        radius = spec.get("radius")
        if radius is not None and (not _finite_number(radius) or radius <= 0):
            errors.append(f"{label}.radius must be null or a finite number > 0")
        plinth = plinth_patch_name(cfg, stem)
        if plinth in set(patch_names) or plinth in stems:
            errors.append(f"wheels: plinth patch name '{plinth}' collides with an existing patch or STL name")

    include = wheels.get("include_in_forces", True)
    if not isinstance(include, bool):
        errors.append("wheels.include_in_forces must be true or false")
    elif include is False and seen and not (stems - seen):
        errors.append("wheels.include_in_forces false needs at least one STL part that is not a wheel")

    contact = wheels.get("contact", {})
    if not isinstance(contact, dict):
        errors.append("wheels.contact must be an object")
        contact = {}
    unknown = set(contact) - CONTACT_KEYS
    if unknown:
        errors.append(f"wheels.contact has unknown keys: {sorted(unknown)}")
    if not isinstance(contact.get("plinth", False), bool):
        errors.append("wheels.contact.plinth must be true or false")
    height = contact.get("height")
    if height is not None and (not _finite_number(height) or height <= 0):
        errors.append("wheels.contact.height must be null or a finite number > 0 (metres)")
    level = contact.get("refinement_level")
    if level is not None and (not isinstance(level, int) or isinstance(level, bool) or not 0 <= level <= 12):
        errors.append("wheels.contact.refinement_level must be null or an integer in [0, 12]")
    if contact.get("plinth") is True and not seen:
        errors.append("wheels.contact.plinth needs at least one entry in wheels.parts")

    if rotating_any:
        mode = effective_ground_mode(cfg)
        if mode == "slip":
            warnings.append("wheels: rotating wheels with a slip ground (free air) - check that this is intended")
        elif mode == "fixed" and cfg.get("flow", {}).get("belt") is None:
            warnings.append(
                "wheels: rotating wheels on a fixed (stationary) floor - set flow.ground_mode 'moving' "
                "or a flow.belt so the ground moves with the tread"
            )


def _find_stl(stl_dir: Path, name: str) -> Path | None:
    """Search for STL file with flexible naming."""
    # Strip extension if user included it
    stem = name.rsplit(".", 1)[0] if "." in name else name

    for pattern in (name, f"{stem}.stl", f"{stem}.STL",
                    f"{stem.lower()}.stl", f"{stem.lower()}.STL"):
        p = stl_dir / pattern
        if p.is_file():
            return p
    return None


def find_stl(stl_dir: Path, name: str) -> Path | None:
    """Public interface for STL file search."""
    return _find_stl(stl_dir, name)


def user_set(raw_user: dict[str, Any], section: str, key: str) -> bool:
    """True when a config value was explicitly provided by the user.

    Checks the top level of the raw config and its 'overrides' block, the
    two places the CLI and the Studio accept explicit values.
    """
    if not isinstance(raw_user, dict):
        return False
    overrides = raw_user.get("overrides")
    if isinstance(overrides, dict):
        block = overrides.get(section)
        if isinstance(block, dict) and key in block:
            return True
    block = raw_user.get(section)
    return isinstance(block, dict) and key in block
