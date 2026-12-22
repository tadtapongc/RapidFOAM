"""Fidelity presets and their application.

The preset table and the (single) application logic live here. ``geometry.py``
re-exports ``FIDELITY_PRESETS`` for existing callers.
"""

from __future__ import annotations

from typing import Any, Callable

FIDELITY_PRESETS: dict[str, dict[str, Any]] = {
    "fast": {
        # Quick look. Rebuilt in search_fast_r2 (c09, benchmarks/README-history.md §10): tuning 12.89 vs old 16.43,
        # held-back 12.93 (zero flagged families); DrivAer half-car 2.01 M cells and 53 min on 32 cores
        # (68.3 % layers); FSAE EV half-car 1.92 M cells, 91.2 % layers, converged at iter 998.
        # The older 1.66 M / 0.74 h / 69.3 % figures were confounded by the node type (plan §4).
        "desc": "Quick iterative design turnaround",
        "cell_estimate": "0.5-1.9 M cells measured",
        "runtime_estimate": "6-50 min measured",
        "cells_per_length": 28,        # base cell = longest STL extent / 28
        "surface_level": [3, 4],       # 13.4mm - 6.7mm surface cells at ~3m model
        "edge_level": 4,               # 6.7mm at edges
        "n_layers": 8,
        "expansion_ratio": 1.15,
        "y_plus_target": 30,
        "ground_layers": False,
        "end_time": 1600,
        "write_interval": 400,
        "maxGlobalCells": 10_000_000,
        "nCellsBetweenLevels": 3,       # 3 buffer cells: smooth level transitions
        "resolveFeatureAngle": 35,
        "nSolveIter": 300,             # snap iterations
        "nFeatureSnapIter": 20,
        "nLayerIter": 75,
        "nRelaxIter_layers": 15,
        "slurm_time": "04:00:00",
        "slurm_mem_per_cpu": "2G",
        # Feature-based auto-sizing: refine until the smallest feature spans
        # feature_cells, capped at max_surface_level.
        "feature_percentile": 25.0,
        "feature_cells": 3.0,
        "max_surface_level": 6,
        # Feature-angle derivation: resolve creases in the high tail of the
        # normal-angle histogram, keeping the threshold a ratio below them.
        "crease_percentile": 99.0,
        "feature_angle_ratio": 0.75,
        "crease_angle_floor": 15.0,
        # Distance-based refinement shells, as multiples of the base cell
        "distance_shells": [
            (0.25, 3),    # quarter cell -> level 3
            (0.80, 2),    # ~cell -> level 2
        ],
        "near_wake_level": 2,
        "far_wake_level": 1,
        "calibration": {
            "status": "validated",
            "status_label": "Validated · search_fast_r2 (c09)",
            "budget": "3–5 M half-car cells · ≤ 1 h on 32 cores",
            "method": (
                "Selected from a two-round Latin hypercube search (530 tuning runs across 10 wind-tunnel "
                "cases: Ahmed 0°/12.5°/25°/35°, Tyrrell 026 wing, Zerihan 2-element wing, Windsor body), "
                "gated on half-car DrivAer cells, wall time, divergence, and ≥ 50 % prism-layer coverage, "
                "then verified on 3 held-back cases (Tyrrell h/c 0.224 & 0.448, wheeled Windsor)."
            ),
            "evidence": (
                "Tuning error 12.89 vs old 16.43 (improved all 4 families); held-back 12.93 with zero "
                "flagged families; DrivAer half-car 2.01 M cells / 53 min on 32 cores / 68.3 % layers "
                "(4L/8L/4H/4W domain); FSAE EV half-car 1.92 M cells / 91.2 % layers, converged at iter 998."
            ),
            "source": "benchmarks/sensitivity/archive/results/search_fast_r2.json",
        },
    },
    "standard": {
        # Default. Measured (benchmarks/README-history.md §9, stage 1): 3.5-8.4 M cells and 1.0-2.1 h on 16 cores
        # for the Tyrrell wing; 21.8 M cells and 14.9 h on 32 cores for the full DrivAer car.
        "desc": "Balanced accuracy and speed for FSAE aero",
        "cell_estimate": "3.5-22 M cells measured",
        "runtime_estimate": "1-15 h measured",
        "cells_per_length": 30,        # base cell = longest STL extent / 30
        "surface_level": [4, 5],       # 6.25mm bodywork, 3.125mm fine features
        "edge_level": 6,               # 1.56mm at sharp aero edges (wings/gurneys)
        "n_layers": 8,
        "expansion_ratio": 1.1,        # shorter stack (16.1mm vs 19.3mm at 1.15): measured on the
                                       # full car, coverage 44% -> 50% at equal quality (first
                                       # cell unchanged); see the Aero_Base/test_exp11 A/B
        "y_plus_target": 30,
        "ground_layers": False,
        "end_time": 2500,
        "write_interval": 500,
        "maxGlobalCells": 20_000_000,
        "nCellsBetweenLevels": 3,      # 3 buffer cells: smoother transitions, lower non-orthogonality
        "resolveFeatureAngle": 35,     # Prevents general body curvature from ballooning to max level
        "nSolveIter": 300,
        "nFeatureSnapIter": 20,
        "nLayerIter": 75,
        "nRelaxIter_layers": 15,
        "slurm_time": "08:00:00",
        "slurm_mem_per_cpu": "2G",
        # Feature-based auto-sizing: refine until the smallest feature spans
        # feature_cells, capped at max_surface_level.
        "feature_percentile": 25.0,
        "feature_cells": 4.0,
        "max_surface_level": 7,
        # Feature-angle derivation: resolve creases in the high tail of the
        # normal-angle histogram, keeping the threshold a ratio below them.
        "crease_percentile": 99.0,
        "feature_angle_ratio": 0.75,
        "crease_angle_floor": 15.0,
        # Conforming distance shells, as multiples of the base cell
        "distance_shells": [
            (0.25, 4),    # quarter cell -> level 4 (6.25mm at ~3m model)
            (0.80, 3),    # ~cell -> level 3 (12.5mm)
        ],
        "near_wake_level": 3,          # rear wing vortex / diffuser
        "far_wake_level": 1,           # downstream transport (saves cells)
        "calibration": {
            "status": "legacy",
            "status_label": "Legacy · rebuild pending",
            "budget": "10–15 M half-car cells · ≤ 4 h on 64 cores (target)",
            "method": (
                "Pre-rebuild default from Stage 1 validation; not yet searched through the multi-geometry "
                "Latin hypercube preset rebuild."
            ),
            "evidence": (
                "Stage 1 measured: Ahmed 25° C_D −0.9 %; Tyrrell wing 3.5–8.4 M cells (1–2 h on 16c); "
                "DrivAer full car 21.8 M cells (14.9 h on 32c, above the rebuild target budget)."
            ),
            "source": "benchmarks/README-history.md §9–§10",
        },
    },
    "fine": {
        # Wall-resolved low-Re tier. No plain-preset run has finished yet, so there is no measured
        # cell count or run time (benchmarks/README-history.md §9).
        "desc": "Wall-resolved tier (y+ ~ 1 first cell, fine near-wall stack); "
                "pair with a low-Re-consistent wall treatment and validate",
        "cell_estimate": "not measured yet",
        "runtime_estimate": "not measured yet",
        "cells_per_length": 37.5,      # base cell = longest STL extent / 37.5
        "surface_level": [4, 5],       # keep tangential cells, layers carry the near-wall work
        "edge_level": 7,               # 0.68mm at sharp aero edges (trailing edges, gurneys)
        "n_layers": 20,
        "expansion_ratio": 1.1,
        "y_plus_target": 1,
        "ground_layers": False,
        # Layer-pass (two-pass meshing) limits for y+ ~ 1 prisms. A micron-scale first layer
        # on a millimetre face is flat by design and fails the default determinant (0.001),
        # volume (1e-13 m3) and tet-quality (1e-15) checks: on a wing in ground effect the
        # default gate kept layers on 55 % of the faces (none on the ground) against 92 %
        # with these values. Angle, skewness and volume-ratio limits are unchanged, and the
        # first meshing pass keeps the default gate. Values the user sets win.
        "layering_quality": {"minDeterminant": 1e-6, "minVol": 1e-20, "minTetQuality": -1e30},
        # Mesh-verdict band for aspect ratio. The default (good 50, caution 100) assumes a
        # wall-function first layer; a 15 um layer on a 1.25 mm face is already ~83, and y+ ~ 1
        # stacks reach a few hundred. Caution at checkMesh's own limit (1000). Other bands keep
        # their defaults. Skipped when the user sets mesh_quality.verdict_bands.
        "verdict_bands": {"max_aspect_ratio": {"good": 500.0, "caution": 1000.0}},
        "end_time": 2500,
        "write_interval": 500,
        "maxGlobalCells": 32_000_000,
        "nCellsBetweenLevels": 3,
        "resolveFeatureAngle": 30,
        "nSolveIter": 300,
        "nFeatureSnapIter": 20,
        "nLayerIter": 75,
        "nRelaxIter_layers": 15,
        "slurm_time": "14:00:00",
        "slurm_mem_per_cpu": "4G",
        # Feature-based auto-sizing: refine until the smallest feature spans
        # feature_cells, capped at max_surface_level.
        "feature_percentile": 25.0,
        "feature_cells": 5.0,
        "max_surface_level": 8,
        # Feature-angle derivation: resolve creases in the high tail of the
        # normal-angle histogram, keeping the threshold a ratio below them.
        "crease_percentile": 99.0,
        "feature_angle_ratio": 0.75,
        "crease_angle_floor": 15.0,
        # Conforming distance shells, as multiples of the base cell
        "distance_shells": [
            (0.25, 5),    # 2.5mm at ~3m model
            (0.75, 4),    # 6.25mm
            (1.90, 3),    # 12.5mm
        ],
        "near_wake_level": 4,
        "far_wake_level": 2,
        "calibration": {
            "status": "legacy",
            "status_label": "Legacy · rebuild pending",
            "budget": "30–40 M half-car cells · ≤ 12 h on 128 cores (target)",
            "method": (
                "Low-y+ (y+ ≈ 1, 20 layers, wall-function-bridged via Spalding's law) with relaxed "
                "layer-pass quality gate for thin prisms; not yet run through the preset rebuild."
            ),
            "evidence": (
                "No plain-preset full-car run recorded yet; wall-resolved wing benchmarks (26 layers, "
                "y+ 1.5–2.0) validate the relaxed thin-prism layer gate."
            ),
            "source": "benchmarks/README-history.md §9–§10",
        },
    },
}

IsSetFn = Callable[[str, str], bool]


def _never_set(section: str, key: str) -> bool:
    return False


def apply_fidelity_preset(
    cfg: dict[str, Any],
    is_set: IsSetFn | None = None,
) -> dict[str, Any]:
    """Apply the active fidelity preset to fields the user did not set.

    Mutates ``cfg`` in place (the pre-Phase-2 contract) and returns it. ``is_set``
    is a ``(section, key) -> bool`` predicate used to tell a user-provided value
    from a default; callers pass a partial of :func:`rapidfoam.config.user_set`.
    """
    is_set = is_set or _never_set
    fidelity = cfg.get("fidelity", "standard")
    preset = FIDELITY_PRESETS.get(fidelity, FIDELITY_PRESETS["standard"])

    solver = cfg.setdefault("solver", {})
    layers = cfg.setdefault("layers", {})
    snap = cfg.setdefault("snap", {})
    slurm = cfg.setdefault("slurm", {})

    if not is_set("solver", "end_time"):
        solver["end_time"] = preset.get("end_time", solver.get("end_time"))
    if not is_set("layers", "n_layers"):
        layers["n_layers"] = preset.get("n_layers", layers.get("n_layers"))
    if not is_set("layers", "expansion_ratio"):
        layers["expansion_ratio"] = preset.get("expansion_ratio", layers.get("expansion_ratio"))

    if "y_plus_target" in preset:
        if not is_set("layers", "y_plus_target") and not is_set("layers", "first_layer_thickness"):
            layers["y_plus_target"] = preset["y_plus_target"]
    elif not is_set("layers", "first_layer_thickness"):
        layers["first_layer_thickness"] = preset.get(
            "first_layer_thickness", layers.get("first_layer_thickness")
        )

    if not is_set("layers", "nLayerIter"):
        layers["nLayerIter"] = preset.get("nLayerIter", 75)
    if not is_set("layers", "nRelaxIter"):
        layers["nRelaxIter"] = preset.get("nRelaxIter_layers", 15)
    if not is_set("layers", "ground_layers"):
        layers["ground_layers"] = preset.get("ground_layers", False)
    if not is_set("solver", "write_interval"):
        solver["write_interval"] = preset.get("write_interval", solver.get("write_interval"))
    if not is_set("snap", "nSolveIter"):
        snap["nSolveIter"] = preset.get("nSolveIter", 300)
    if not is_set("snap", "nFeatureSnapIter"):
        snap["nFeatureSnapIter"] = preset.get("nFeatureSnapIter", 20)
    # A present but unset value (null, or "auto" for the time) means "use the preset's".
    if not is_set("slurm", "time") or str(slurm.get("time") or "auto").strip().lower() == "auto":
        slurm["time"] = preset.get("slurm_time", "04:00:00")
    if not is_set("slurm", "mem_per_cpu") or slurm.get("mem_per_cpu") is None:
        slurm["mem_per_cpu"] = preset.get("slurm_mem_per_cpu", slurm.get("mem_per_cpu"))

    layering_quality = preset.get("layering_quality")
    if layering_quality:
        # Fill only keys absent from mesh_quality.layering_relaxed: its defaults carry none
        # of them, so a key that is present was set by the user and is kept.
        quality = cfg.setdefault("mesh_quality", {})
        current = quality.get("layering_relaxed")
        layering = dict(current) if isinstance(current, dict) else {}
        for key, value in layering_quality.items():
            layering.setdefault(key, value)
        quality["layering_relaxed"] = layering

    preset_bands = preset.get("verdict_bands")
    if preset_bands and not is_set("mesh_quality", "verdict_bands"):
        quality = cfg.setdefault("mesh_quality", {})
        current = quality.get("verdict_bands")
        bands = dict(current) if isinstance(current, dict) else {}
        for metric, band in preset_bands.items():
            bands[metric] = dict(band)
        quality["verdict_bands"] = bands
    return cfg


__all__ = ["FIDELITY_PRESETS", "apply_fidelity_preset"]
