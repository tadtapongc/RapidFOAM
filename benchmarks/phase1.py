#!/usr/bin/env python3
"""Phase 1 case generator and manifest for the from-zero mesh-setting study (plan revision 15).

Builds the case specifications (manifest entries) for the smoke tests and Phase 1
steps 1-10, and can generate any entry with ``generate_benchmark_case``. Case
generation is dry-run-safe: nothing is submitted or run. The deterministic sets
(smoke, steps 1, 2, 3, 7, 8, 9, 10) are built from the plan; steps whose levels
come from earlier results (4, 5, 6, 10 benchmark assumptions) take those inputs
as arguments or are skipped until their rules are frozen.

The anchors are explicit key->value dictionaries (no preset-name shorthand) and
the three layer stacks keep point A's sizes (plan §3.3: hardest y+ 46, 12 layers, 1.05).
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

BENCHMARKS_DIR = Path(__file__).resolve().parent
REPO_ROOT = BENCHMARKS_DIR.parent
for _path in (REPO_ROOT / "src", REPO_ROOT):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

STUDY_PATH = BENCHMARKS_DIR / "sensitivity" / "drafts" / "preset_from_zero.json"
SPEC_PATH = BENCHMARKS_DIR / "sensitivity" / "spaces" / "preset_from_zero.json"
REPEATABILITY_PATH = BENCHMARKS_DIR / "sensitivity" / "spaces" / "repeatability.json"

TUNING_BENCHMARKS = (
    "ahmed_0deg",
    "ahmed_12_5deg",
    "ahmed_25deg",
    "ahmed_35deg",
    "tyrrell026_freestream",
    "tyrrell026_ground_h0112",
    "zerihan_double_datum_h0158",
    "zerihan_double_datum_h0395",
    "zerihan_double_low_h0395",
    "windsor_squareback_nw",
)
BUDGET_BENCHMARK = "ev_car"
REFERENCE_BENCHMARK = "motorbike"
PHASE1_BENCHMARKS = TUNING_BENCHMARKS + (BUDGET_BENCHMARK, REFERENCE_BENCHMARK)

# Reference/threshold numbering for the study bar (plan section 6).
R_PROBE_BENCHMARKS = ("ev_car", "zerihan_double_datum_h0158", "tyrrell026_ground_h0112")
R_PROBE_TARGETS = (0.07, 0.09, 0.11, 0.13, 0.15, 0.17)
STEP1_CORES = (16, 32, 48)
STEP2_BUDGETS = (
    (30, 10), (100, 10), (200, 15), (300, 20), (30, 20), (100, 20), (200, 20),
    (300, 10), (300, 15),
)
STEP2_CAPS = (
    ("snap_nRelaxIter", "snap.nRelaxIter", (5, 10, 15, 20)),
    ("layer_nRelaxIter", "layers.nRelaxIter", (3, 15, 30, 60)),
    ("nLayerIter", "layers.nLayerIter", (50, 75, 150, 200)),
)
# Owner-declared step-2(a) extension (2026-12-19): higher levels only for the three counts
# left unsettled by the revision-15 level grid. Recorded in the results log before any runs.
STEP2A_EXTENSION_SOLVE_FEATURES = ((400, 20), (500, 20), (300, 25), (300, 30))
STEP2A_EXTENSION_LAYER_NRELAX = (90, 120)
STEP3_STACKS = ("A", "middle", "hardest")
STEP7_VARIANTS = ("current_spalding", "current_nutk", "tutorial_spalding", "tutorial_nutk")
STEP8_BENCHMARKS = PHASE1_BENCHMARKS
STEP9_BENCHMARKS = (
    "ahmed_25deg", "tyrrell026_ground_h0112", "zerihan_double_datum_h0158",
    "windsor_squareback_nw", "ev_car",
)
STEP9_FACTORS = (
    "shell_distance_x2", "bulk_l0_eq_l1", "n_cells_between_levels_2", "far_wake_l0_minus_1",
    "far_wake_length_x1.5", "padding_floors_x1.5", "near_wake_start_0.3",
)


def _load_json(path: Path) -> dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def load_phase1_inputs() -> dict[str, Any]:
    """Study, space spec, repeatability points and the three stacks."""
    from benchmarks.preset_space import load_spec, point_to_settings

    study = _load_json(STUDY_PATH)
    spec = load_spec(SPEC_PATH)
    repeat = _load_json(REPEATABILITY_PATH)
    point_a = dict(repeat["points"]["A"])
    stacks = {
        "A": point_a,
        "middle": dict(point_a, y_plus=46.0, n_layers=10, expansion=1.10),
        # Pre-step-1 Windsor pilot: y+ 51.8 at 12 layers / 1.05 failed the
        # bar on Windsor (coverage 79.96 %, thickness 46.81 %); y+ 46 clears it with margin.
        "hardest": dict(point_a, y_plus=46.0, n_layers=12, expansion=1.05),
    }
    return {
        "study": study,
        "spec": spec,
        "stacks": stacks,
        "stack_settings": {name: point_to_settings(p, spec) for name, p in stacks.items()},
        "point_b": dict(repeat["points"]["B"]),
    }


# Explicit anchor dictionaries (plan §3.3; no preset-name shorthand).
ANCHORS: dict[str, dict[str, Any]] = {
    "tutorial": {
        "mesh_params": {"resolveFeatureAngle": 30, "nCellsBetweenLevels": 3,
                        "minRefinementCells": 10},
        "feature_extract": {"includedAngle": 150},
        "snap": {"nSmoothPatch": 3, "tolerance": 2.0, "nSolveIter": 30, "nRelaxIter": 5,
                 "nFeatureSnapIter": 10, "explicitFeatureSnap": True,
                 "implicitFeatureSnap": False},
        "layers": {"featureAngle": 60, "slipFeatureAngle": 30, "nGrow": 0,
                   "nSmoothSurfaceNormals": 1, "nSmoothNormals": 3, "nSmoothThickness": 10,
                   "maxFaceThicknessRatio": 0.5, "maxThicknessToMedialRatio": 0.3,
                   "minMedialAxisAngle": 90, "nBufferCellsNoExtrude": 0, "nRelaxIter": 3,
                   "nLayerIter": 50, "two_pass": False, "nRelaxedIter": 0,
                   "min_thickness_ratio": 0.35, "detectExtrusionIsland": True},
        "mesh_quality": {
            "maxNonOrtho": 65, "maxBoundarySkewness": 20, "maxInternalSkewness": 4,
            "maxConcave": 80, "minVol": 1e-13, "minTetQuality": 1e-15,
            "minDeterminant": 0.001, "minFaceWeight": 0.05, "minVolRatio": 0.01,
            "minTwist": 0.02, "nSmoothScale": 4, "errorReduction": 0.75,
            "layering_relaxed": {
                "maxNonOrtho": 65, "maxBoundarySkewness": 20, "maxInternalSkewness": 4,
                "maxConcave": 80, "minFaceWeight": 0.05,
            },
        },
    },
    "rapidfoam": {
        "mesh_params": {"resolveFeatureAngle": 35, "nCellsBetweenLevels": 3,
                        "minRefinementCells": 10},
        "feature_extract": {"includedAngle": 140},
        "snap": {"nSmoothPatch": 5, "tolerance": 2.0, "nSolveIter": 100, "nRelaxIter": 10,
                 "nFeatureSnapIter": 10, "explicitFeatureSnap": True,
                 "implicitFeatureSnap": True},
        "layers": {"featureAngle": 170, "slipFeatureAngle": 30, "nGrow": 0,
                   "nSmoothSurfaceNormals": 3, "nSmoothNormals": 3, "nSmoothThickness": 20,
                   "maxFaceThicknessRatio": 0.5, "maxThicknessToMedialRatio": 0.3,
                   "minMedialAxisAngle": 90, "nBufferCellsNoExtrude": 0, "nRelaxIter": 15,
                   "nLayerIter": 75, "two_pass": True, "nRelaxedIter": 20,
                   "min_thickness_ratio": 0.35, "detectExtrusionIsland": True},
        "mesh_quality": {
            "maxNonOrtho": 65, "maxBoundarySkewness": 20, "maxInternalSkewness": 4,
            "maxConcave": 80, "minVol": 1e-13, "minTetQuality": 1e-15,
            "minDeterminant": 0.001, "minFaceWeight": 0.05, "minVolRatio": 0.01,
            "minTwist": 0.02, "nSmoothScale": 4, "errorReduction": 0.75,
            "layering_relaxed": {
                "maxNonOrtho": 65, "maxBoundarySkewness": 22, "maxInternalSkewness": 5,
                "maxConcave": 82, "minFaceWeight": 0.05,
            },
        },
    },
}


def _entry(name: str, step: str, benchmark: str, stack: str, *, purpose: str,
           anchor: str | None = None, overrides: Iterable[dict[str, Any]] = (),
           n_procs: int = 16, mesh_only: bool = True, end_time: int | None = None,
           custom: str | None = None, slurm: Mapping[str, Any] | None = None,
           monitor: Mapping[str, Any] | None = None) -> dict[str, Any]:
    return {
        "name": name,
        "step": step,
        "benchmark": benchmark,
        "stack": stack,
        "anchor": anchor,
        "purpose": purpose,
        "overrides": [dict(o) for o in overrides if o],
        "n_procs": int(n_procs),
        "mesh_only": bool(mesh_only),
        "end_time": end_time,
        "custom": custom,
        "slurm": dict(slurm or {}),
        "monitor": dict(monitor or {}),
    }


def _deep_merge(base: Mapping[str, Any], extra: Mapping[str, Any]) -> dict[str, Any]:
    """Recursively merge nested override dictionaries into a new dict."""
    out = json.loads(json.dumps(base))
    for key, value in extra.items():
        if isinstance(value, Mapping) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = json.loads(json.dumps(value))
    return out


def _merged_overrides(overrides: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    merged: dict[str, Any] = {}
    for item in overrides:
        if item:
            merged = _deep_merge(merged, item)
    return merged


def _stack_base(inputs: Mapping[str, Any], stack: str) -> dict[str, Any]:
    if stack == "B":
        from benchmarks.preset_space import point_to_settings

        return _nested_settings(point_to_settings(inputs["point_b"], inputs["spec"]))
    return _stack_overrides(inputs, stack)


def _nested_settings(settings: Mapping[str, Any]) -> dict[str, Any]:
    root: dict[str, Any] = {}
    for dotted, value in settings.items():
        node = root
        parts = dotted.split(".")
        for part in parts[:-1]:
            node = node.setdefault(part, {})
        node[parts[-1]] = value
    return root


def _step3_row_overrides(design: Mapping[str, Any], row: Sequence[int],
                         factors: Sequence[str]) -> dict[str, Any]:
    levels = design.get("factor_levels")
    if not isinstance(levels, Mapping):
        from benchmarks.preset_space import PHASE1_SCREEN_LEVELS

        levels = PHASE1_SCREEN_LEVELS
    overrides: list[dict[str, Any]] = []
    for name, bit in zip(factors, row):
        entry = levels.get(name)
        if not isinstance(entry, Mapping) or int(bit) not in (0, 1):
            raise ValueError(f"step-3 design row invalid for factor {name!r}")
        overrides.append(entry["high" if int(bit) else "low"])
    return _merged_overrides(overrides)


def _stack_overrides(inputs: Mapping[str, Any], stack: str) -> dict[str, Any]:
    """Dotted-key override dict; kept as a nested override by merge_config."""
    from benchmarks.preset_space import point_to_settings

    settings = point_to_settings(inputs["stacks"][stack], inputs["spec"])
    # Apply a dotted-key flat dict as nested overrides.
    root: dict[str, Any] = {}
    for dotted, value in settings.items():
        node = root
        parts = dotted.split(".")
        for part in parts[:-1]:
            node = node.setdefault(part, {})
        node[parts[-1]] = value
    return root


def smoke_specs(inputs: Mapping[str, Any]) -> list[dict[str, Any]]:
    specs = []
    for name, bench, stack in (("p1_smoke_A_ev_car", "ev_car", "A"),
                               ("p1_smoke_A_motorbike", "motorbike", "A"),
                               ("p1_smoke_B_ev_car", "ev_car", "B")):
        if stack == "B":
            specs.append(_entry(name, "smoke", bench, "B", purpose="smoke EV at point B",
                                n_procs=16))
        else:
            specs.append(_entry(name, "smoke", bench, stack, purpose="smoke at point A",
                                overrides=[_stack_overrides(inputs, stack)], n_procs=16))
    specs.append(_entry("p1_smoke_rotating_wheel", "smoke", "wheel_standin", "A",
                        purpose="rotating-wheel case end to end", mesh_only=False, n_procs=16,
                        end_time=200, custom="rotating_wheel"))
    return specs


def step1_specs(inputs: Mapping[str, Any]) -> list[dict[str, Any]]:
    specs: list[dict[str, Any]] = []
    for bench in PHASE1_BENCHMARKS:
        for anchor in ("tutorial", "rapidfoam"):
            for cores in STEP1_CORES:
                name = f"p1_s1_{anchor}_{bench}_{cores}c"
                specs.append(_entry(name, "1", bench, "A", anchor=anchor,
                                    purpose="anchor/noise (point A)",
                                    overrides=[ANCHORS[anchor]], n_procs=cores))
        for stack in ("middle", "hardest"):
            for cores in STEP1_CORES:
                name = f"p1_s1_rapidfoam_{stack}_{bench}_{cores}c"
                specs.append(_entry(name, "1", bench, stack, anchor="rapidfoam",
                                    purpose=f"RapidFOAM anchor noise ({stack} stack)",
                                    overrides=[ANCHORS["rapidfoam"]], n_procs=cores))
    # Thin-stack ratio boundary candidates (r is a pool filter, not a generator key).
    from benchmarks.preset_space import r_boundary_candidates

    # Use declared candidate points stored in the artifact if present; else local facts.
    artifact = BENCHMARKS_DIR / "sensitivity" / "spaces" / "phase1_r_candidates.json"
    if artifact.is_file():
        candidates = _load_json(artifact)["candidates"]
    else:
        from benchmarks.preset_space import benchmark_facts

        facts = {b: benchmark_facts(b) for b in R_PROBE_BENCHMARKS}
        candidates = r_boundary_candidates(inputs["spec"], facts, ratio_benchmark="ev_car")
    for cand in candidates:
        root: dict[str, Any] = {}
        for dotted, value in cand["settings"].items():
            node = root
            parts = dotted.split(".")
            for part in parts[:-1]:
                node = node.setdefault(part, {})
            node[parts[-1]] = value
        label = cand["name"][2:].replace(".", "_")
        for bench in R_PROBE_BENCHMARKS:
            specs.append(_entry(f"p1_s1_r_{label}_{bench}", "1", bench, "A",
                                purpose="thin-stack r boundary", overrides=[root], n_procs=16))
    # Early solves on both anchors.
    for bench in ("tyrrell026_ground_h0112", "ahmed_25deg", "ev_car"):
        for anchor in ("tutorial", "rapidfoam"):
            specs.append(_entry(f"p1_s1_solve_{anchor}_{bench}", "1", bench, "A",
                                anchor=anchor, purpose="early solve", mesh_only=False,
                                overrides=[ANCHORS[anchor]], n_procs=16, end_time=800))
    return specs


def step2_specs(inputs: Mapping[str, Any],
                step2a_budgets: Mapping[str, Any] | None = None) -> list[dict[str, Any]]:
    specs: list[dict[str, Any]] = []
    budget_override = dict(step2a_budgets or {})
    for (solve_iter, feature_iter) in STEP2_BUDGETS:
        overrides = [ANCHORS["rapidfoam"], {
            "snap": {"nSolveIter": solve_iter, "nFeatureSnapIter": feature_iter,
                     "nRelaxIter": 200},
            "layers": {"nRelaxIter": 200, "nLayerIter": 200},
        }]
        for bench in PHASE1_BENCHMARKS:
            name = f"p1_s2a_solve{solve_iter}_feat{feature_iter}_{bench}"
            specs.append(_entry(name, "2a", bench, "A", purpose="iteration budgets",
                                overrides=overrides, n_procs=16))
    for label, dotted, levels in STEP2_CAPS:
        for level in levels:
            overrides = [ANCHORS["rapidfoam"], {
                "snap": {"nRelaxIter": 200},
                "layers": {"nRelaxIter": 200, "nLayerIter": 200},
            }]
            section, key = dotted.split(".")
            overrides.append({section: {key: level}})
            for bench in PHASE1_BENCHMARKS:
                name = f"p1_s2a_{label}_{level}_{bench}"
                specs.append(_entry(name, "2a", bench, "A", purpose="iteration budgets",
                                    overrides=overrides, n_procs=16))
    for extra in (True, False):
        # auto_gap_extra_level False writes gapLevel (4 l0 l1), the no-extra-level arm.
        overrides = [ANCHORS["rapidfoam"], budget_override, {
            "mesh_params": {"auto_gap": True, "auto_gap_extra_level": bool(extra)},
        }]
        for bench in PHASE1_BENCHMARKS:
            name = f"p1_s2b_autogap_{'on' if extra else 'noextra'}_{bench}"
            specs.append(_entry(name, "2b", bench, "A", purpose="auto_gap setting",
                                overrides=overrides, n_procs=16))
    return specs


def step2a_extension_specs(inputs: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Owner-declared step-2(a) extension (2026-12-19): 72 higher-level mesh-only runs.

    Extends the single-count sweeps for the three counts left unsettled by revision 15:
    nSolveIter 400/500 at nFeatureSnapIter 20, nFeatureSnapIter 25/30 at nSolveIter 300,
    and layer nRelaxIter 90/120 with the other caps held at 200. Not part of step2_specs().
    """
    specs: list[dict[str, Any]] = []
    for solve_iter, feature_iter in STEP2A_EXTENSION_SOLVE_FEATURES:
        overrides = [ANCHORS["rapidfoam"], {
            "snap": {"nSolveIter": solve_iter, "nFeatureSnapIter": feature_iter,
                     "nRelaxIter": 200},
            "layers": {"nRelaxIter": 200, "nLayerIter": 200},
        }]
        for bench in PHASE1_BENCHMARKS:
            name = f"p1_s2a_solve{solve_iter}_feat{feature_iter}_{bench}"
            specs.append(_entry(name, "2a_ext", bench, "A",
                                purpose="iteration budgets extension", overrides=overrides,
                                n_procs=16))
    for level in STEP2A_EXTENSION_LAYER_NRELAX:
        overrides = [ANCHORS["rapidfoam"], {
            "snap": {"nRelaxIter": 200},
            "layers": {"nRelaxIter": 200, "nLayerIter": 200},
        }, {"layers": {"nRelaxIter": level}}]
        for bench in PHASE1_BENCHMARKS:
            name = f"p1_s2a_layer_nRelaxIter_{level}_{bench}"
            specs.append(_entry(name, "2a_ext", bench, "A",
                                purpose="iteration budgets extension", overrides=overrides,
                                n_procs=16))
    return specs


def step3_specs(inputs: Mapping[str, Any], design: Mapping[str, Any] | None = None,
                base_overrides: Sequence[dict[str, Any]] = ()) -> list[dict[str, Any]]:
    """Step-3 screen manifest: each of the 256 design rows applies its 16 factor levels.

    ``base_overrides`` carries the frozen step-2 settings (selected budgets, caps and
    auto_gap setting); it is applied after the stack and before the row's levels.
    """
    if design is None:
        from benchmarks.preset_space import resolution_v_design

        design = resolution_v_design()
    runs = design["design"]
    factors = design.get("factors")
    if not isinstance(factors, Sequence) or len(factors) != 16:
        raise ValueError("step 3 design must name its 16 factors")
    if len(runs) != 256:
        raise ValueError("step 3 design must have 256 runs")
    specs: list[dict[str, Any]] = []
    for idx, row in enumerate(runs):
        if len(row) != 16:
            raise ValueError(f"step 3 row {idx} must have 16 levels")
        row_override = _step3_row_overrides(design, row, factors)
        for stack in STEP3_STACKS:
            stack_override = _stack_overrides(inputs, stack)
            for bench in PHASE1_BENCHMARKS:
                specs.append(_entry(
                    f"p1_s3_r{idx:03d}_{stack}_{bench}", "3", bench, stack,
                    purpose="16-setting screen (resolution V)",
                    overrides=[stack_override, *base_overrides, row_override],
                    n_procs=16,
                ))
    return specs


def step4_specs(inputs: Mapping[str, Any], setting_points: Mapping[str, Sequence[Any]] | None = None,
                *, points_per_setting: int = 64,
                base_overrides: Sequence[dict[str, Any]] = ()) -> list[dict[str, Any]]:
    """Step 4 per-setting optimisation runs; needs the frozen setting->point list.

    ``setting_points`` maps a dotted config key (e.g. ``layers.featureAngle``) to
    its declared candidate values (about 64 Sobol points per setting; a categorical
    setting passes its two declared levels). ``base_overrides`` carries the frozen
    step-2/3 base settings applied before the searched setting. Returns [] when not
    yet supplied (the ranges are frozen before step 4).
    """
    if not setting_points:
        return []
    specs: list[dict[str, Any]] = []
    for setting, values in setting_points.items():
        section, key = setting.split(".", 1)
        for idx, value in enumerate(values[:points_per_setting]):
            for stack in STEP3_STACKS:
                stack_override = _stack_overrides(inputs, stack)
                for bench in PHASE1_BENCHMARKS:
                    specs.append(_entry(
                        f"p1_s4_{setting.replace('.', '_')}_{idx:02d}_{stack}_{bench}",
                        "4", bench, stack, purpose=f"optimise {setting}",
                        overrides=[stack_override, *base_overrides,
                                   {section: {key: value}}],
                        n_procs=16,
                    ))
    return specs


def step5_specs(inputs: Mapping[str, Any], final_overrides: Sequence[dict[str, Any]] = (),
                *, include_b: bool = True) -> list[dict[str, Any]]:
    sizes = ["A"] + (["B"] if include_b else [])
    specs: list[dict[str, Any]] = []
    for size_label in sizes:
        for bench in PHASE1_BENCHMARKS:
            specs.append(_entry(f"p1_s5_{size_label}_{bench}", "5", bench, size_label,
                                purpose=f"final set at {size_label}",
                                overrides=list(final_overrides), n_procs=16))
    return specs


def step5_fallback_specs(inputs: Mapping[str, Any], joint_points: Sequence[Mapping[str, Any]],
                         failed_size: str = "B") -> list[dict[str, Any]]:
    if failed_size not in ("A", "B"):
        raise ValueError("failed_size must be 'A' or 'B'")
    specs: list[dict[str, Any]] = []
    for idx, joint in enumerate(joint_points):
        for bench in PHASE1_BENCHMARKS:
            specs.append(_entry(f"p1_s5fb_{failed_size}_{idx:02d}_{bench}", "5", bench, failed_size,
                                purpose="final-set fallback joint Sobol",
                                overrides=[dict(joint)], n_procs=16))
    return specs


def step6_specs(inputs: Mapping[str, Any], design: Mapping[str, Any] | None = None,
                final_overrides: Sequence[dict[str, Any]] = ()) -> list[dict[str, Any]]:
    """Step 6 repeatability cases from the rebuilt repeatability design.

    The old DrivAer design is retired. Without an explicit design the current
    ``spaces/repeatability.json`` is loaded if it lists the rebuilt runs
    explicitly (benchmark, point A/B, repeat, core count, node, whole-node flag).
    ``final_overrides`` are the frozen final-set settings applied to every case.
    """
    if design is None and REPEATABILITY_PATH.is_file():
        design = _load_json(REPEATABILITY_PATH)
    if not design:
        return []
    specs: list[dict[str, Any]] = []
    end_time = int(design.get("end_time", 4000))
    for run in design.get("runs", []):
        if run.get("benchmark") == "drivaer_notchback":
            continue
        repeat = int(run.get("repeat", 1))
        kind = str(run.get("kind", "repeat"))
        node = str(run.get("node", "cpu-x3850x6-01"))
        node_label = node.split("-")[1] if "-" in node else node
        whole = bool(run.get("exclusive", False))
        name = (f"p1_s6_{kind}_{run['benchmark']}_{run['point']}_r{repeat}_"
                f"{int(run['n_procs'])}c_{node_label}" + ("_whole" if whole else ""))
        slurm = {"time": run.get("time", "08:00:00"), "nodelist": node,
                 "exclusive": whole}
        if run.get("mem_per_cpu"):
            slurm["mem_per_cpu"] = run["mem_per_cpu"]
        specs.append(_entry(
            name, "6", run["benchmark"], run["point"], purpose=f"repeatability ({kind})",
            n_procs=int(run["n_procs"]), mesh_only=False,
            end_time=int(run.get("end_time", end_time)), slurm=slurm,
            overrides=list(final_overrides),
        ))
    return specs


# Step-7 scheme sets (plan §3.3 step 7): "current" uses point A's limitedLinear 1 U
# scheme with cell-limited gradients for U, k and omega; "tutorial" uses
# linearUpwindV grad(U), upwind k/omega, and unrestricted Gauss linear gradients for
# k and omega (cell-limited for grad(U) only).
STEP7_SCHEME_SETS: dict[str, dict[str, str]] = {
    "current": {
        "div_U": "bounded Gauss limitedLinear 1",
        "div_k": "bounded Gauss limitedLinear 1",
        "div_omega": "bounded Gauss limitedLinear 1",
        "grad_U": "cellLimited Gauss linear 1",
        "grad_k": "cellLimited Gauss linear 1",
        "grad_omega": "cellLimited Gauss linear 1",
        "grad": "cellLimited Gauss linear 1",
        "laplacian": "Gauss linear limited corrected 0.5",
        "snGrad": "limited corrected 0.5",
    },
    "tutorial": {
        "div_U": "bounded Gauss linearUpwindV grad(U)",
        "div_k": "bounded Gauss upwind",
        "div_omega": "bounded Gauss upwind",
        "grad_U": "cellLimited Gauss linear 1",
        "grad_k": "Gauss linear",
        "grad_omega": "Gauss linear",
        "grad": "cellLimited Gauss linear 1",
        "laplacian": "Gauss linear corrected",
        "snGrad": "corrected",
    },
}


def _monitor_kwargs(monitor: Mapping[str, Any] | None) -> dict[str, Any]:
    return {"monitor": dict(monitor)} if monitor else {}


def step7_specs(inputs: Mapping[str, Any], final_overrides: Sequence[dict[str, Any]] = (),
                *, end_time: int | None = None,
                monitor: Mapping[str, Any] | None = None) -> list[dict[str, Any]]:
    wall_updates = {
        "spalding": {"nut": "nutUSpaldingWallFunction"},
        "nutk": {"nut": "nutkWallFunction"},
    }
    specs: list[dict[str, Any]] = []
    for variant in STEP7_VARIANTS:
        scheme_name, wall_name = variant.split("_")
        overrides = [*final_overrides,
                     {"schemes": dict(STEP7_SCHEME_SETS[scheme_name])},
                     {"wall_functions": wall_updates[wall_name]}]
        for bench in PHASE1_BENCHMARKS:
            specs.append(_entry(f"p1_s7_{variant}_{bench}", "7", bench, "A",
                                purpose="scheme x wall-function check", mesh_only=False,
                                overrides=overrides, n_procs=16, end_time=end_time,
                                **_monitor_kwargs(monitor)))
    return specs


def step8_specs(inputs: Mapping[str, Any], final_overrides: Sequence[dict[str, Any]] = (),
                *, end_time: int | None = None,
                monitor: Mapping[str, Any] | None = None) -> list[dict[str, Any]]:
    specs: list[dict[str, Any]] = []
    for bench in STEP8_BENCHMARKS:
        specs.append(_entry(f"p1_s8_{bench}", "8", bench, "A",
                            purpose="solver robustness", mesh_only=False,
                            overrides=list(final_overrides), n_procs=16,
                            end_time=end_time, **_monitor_kwargs(monitor)))
    return specs


def _step9_overrides(inputs: Mapping[str, Any], bits: Sequence[int]) -> list[dict[str, Any]]:
    """Overrides for one step-9 factorial row; all levels follow the selected l0."""
    base = _stack_overrides(inputs, "A")
    mesh = json.loads(json.dumps(base.get("mesh_params", {})))
    layers = json.loads(json.dumps(base.get("layers", {})))
    depth = int(inputs["stacks"]["A"]["depth"])
    bulk_offset = int(inputs["spec"].get("fixed", {}).get("bulk_level_offset", -1))
    base_l0 = depth + bulk_offset
    old_levels = mesh.get("surface_level", [base_l0, depth])
    old_l0 = int(old_levels[0])
    wake_off = int(mesh.get("near_wake_level", old_l0 - 1)) - old_l0
    far_off = int(mesh.get("far_wake_level", old_l0 - 2)) - old_l0
    shells = [list(s) for s in mesh.get("distance_shells", [])]
    shell_offsets = [int(s[1]) - old_l0 for s in shells]
    gap = mesh.get("ground_gap")
    gap_off = int(gap.get("level", old_l0 - 1)) - old_l0 if isinstance(gap, dict) else None
    new_l0 = depth if bits[1] else base_l0
    if bits[0]:
        shells = [[round(float(s[0]) * 2.0, 6), int(s[1])] for s in shells]
    if bits[1]:
        mesh["surface_level"] = [new_l0, depth]
    mesh["near_wake_level"] = new_l0 + wake_off
    new_far_off = -1 if bits[3] else far_off
    mesh["far_wake_level"] = new_l0 + new_far_off
    mesh["distance_shells"] = [
        [s[0], new_l0 + off] for s, off in zip(shells, shell_offsets)
    ]
    if gap_off is not None:
        mesh["ground_gap"] = dict(gap, level=new_l0 + gap_off)
    if bits[2]:
        mesh["nCellsBetweenLevels"] = 2
    if bits[4]:
        mesh["far_wake_length_factor"] = float(mesh.get("far_wake_length_factor", 4.0)) * 1.5
    if bits[5]:
        mesh["wake_padding_scale"] = 1.5
    if bits[6]:
        mesh["near_wake_start_factor"] = 0.3
    return [{"mesh_params": mesh}, {"layers": layers}]


def step9_specs(inputs: Mapping[str, Any], final_overrides: Sequence[dict[str, Any]] = (),
                *, end_time: int | None = None,
                monitor: Mapping[str, Any] | None = None) -> list[dict[str, Any]]:
    specs: list[dict[str, Any]] = []
    for mask in range(128):
        bits = [(mask >> i) & 1 for i in range(len(STEP9_FACTORS))]
        overrides = [*final_overrides, *_step9_overrides(inputs, bits)]
        for bench in STEP9_BENCHMARKS:
            specs.append(_entry(f"p1_s9_{mask:03d}_{bench}", "9", bench, "A",
                                purpose="refinement-geometry 2^7 factorial",
                                mesh_only=False, overrides=overrides, n_procs=16,
                                end_time=end_time, **_monitor_kwargs(monitor)))
    return specs


def step10_cost_specs(inputs: Mapping[str, Any],
                      window_points: Mapping[str, Mapping[str, Any]] | None = None,
                      final_overrides: Sequence[dict[str, Any]] = (),
                      *, n_procs: int = 64, end_time: int | None = None,
                      monitor: Mapping[str, Any] | None = None) -> list[dict[str, Any]]:
    """Step-10(b) EV/motorBike window points and point B, under the budget protocol.

    Runs use whole nodes at the budget core count (default 64) with a fixed
    iteration count and the frozen final settings; EV point B is generated with
    point B's settings and the 96 GB memory floor.
    """
    if window_points is None:
        points_path = BENCHMARKS_DIR / "sensitivity" / "spaces" / "standard_window_check.json"
        if points_path.is_file():
            window_points = _load_json(points_path).get("points", {})
    specs: list[dict[str, Any]] = []
    from benchmarks.preset_space import point_to_settings

    slurm = {"time": "12:00:00", "exclusive": True}
    for name, point in (window_points or {}).items():
        root = _nested_settings(point_to_settings(point, inputs["spec"]))
        for bench in ("ev_car", "motorbike"):
            specs.append(_entry(f"p1_s10b_{name}_{bench}", "10b", bench, "A",
                                purpose="cost/band check", mesh_only=False,
                                overrides=[root, *final_overrides], n_procs=n_procs,
                                end_time=end_time, slurm=slurm,
                                **_monitor_kwargs(monitor)))
    specs.append(_entry("p1_s10b_B_ev_car", "10b", "ev_car", "B",
                        purpose="point B cell count / cost", mesh_only=False,
                        overrides=list(final_overrides), n_procs=n_procs,
                        end_time=end_time, slurm=slurm, **_monitor_kwargs(monitor)))
    return specs


def all_specs(step: str = "all", *, setting_points: Mapping[str, Sequence[Any]] | None = None,
              final_overrides: Sequence[dict[str, Any]] = (),
              base_overrides: Sequence[dict[str, Any]] = (),
              repeatability_design: Mapping[str, Any] | None = None) -> list[dict[str, Any]]:
    inputs = load_phase1_inputs()
    if step == "all":
        return (smoke_specs(inputs) + step1_specs(inputs) + step2_specs(inputs) +
                step3_specs(inputs, base_overrides=base_overrides) +
                step4_specs(inputs, setting_points, base_overrides=base_overrides) +
                step5_specs(inputs, final_overrides) +
                step6_specs(inputs, repeatability_design, final_overrides) +
                step7_specs(inputs, final_overrides) + step8_specs(inputs, final_overrides) +
                step9_specs(inputs, final_overrides) +
                step10_cost_specs(inputs, final_overrides=final_overrides))
    builders: dict[str, Any] = {
        "smoke": smoke_specs,
        "1": step1_specs,
        "2": step2_specs,
        "3": step3_specs,
        "7": step7_specs,
        "8": step8_specs,
        "9": step9_specs,
        "10b": step10_cost_specs,
    }
    if step == "4":
        return step4_specs(inputs, setting_points, points_per_setting=64,
                           base_overrides=base_overrides)
    if step == "5":
        return step5_specs(inputs, final_overrides)
    if step == "6":
        return step6_specs(inputs, repeatability_design, final_overrides)
    if step not in builders:
        raise ValueError(f"unknown step {step!r}")
    builder = builders[step]
    if step == "3":
        return step3_specs(inputs, base_overrides=base_overrides)
    if step in ("7", "8", "9"):
        return builder(inputs, final_overrides)
    if step == "10b":
        return builder(inputs, final_overrides=final_overrides)
    return builder(inputs)


def case_config_layers(entry: Mapping[str, Any], inputs: Mapping[str, Any],
                       study: Mapping[str, Any] | None = None) -> list[dict[str, Any]]:
    """Override layers passed to ``generate_benchmark_case`` for one manifest entry."""
    from benchmarks.preset_space import point_to_settings
    from benchmarks.sensitivity import search_case_layers

    study = dict(study or inputs["study"])
    case = next(c for c in study["cases"] if c["benchmark"] == entry["benchmark"])
    stack = entry["stack"]
    if stack == "B":
        point = inputs["point_b"]
    else:
        point = inputs["stacks"][stack]
    combo = {"name": entry["name"], "settings": point_to_settings(point, inputs["spec"])}
    layers = search_case_layers(study, case, combo)
    # Main gate minFaceWeight 0.05 fixed at the ESI default (plan section 3.2).
    layers.append({"mesh_quality": {"minFaceWeight": 0.05}})
    if entry.get("anchor") in ANCHORS:
        layers.append(json.loads(json.dumps(ANCHORS[entry["anchor"]])))
    layers.extend(json.loads(json.dumps(entry.get("overrides") or [])))
    n_procs = int(entry["n_procs"])
    default_mem = "2G"
    if stack == "B":
        # Plan section 6: every point-B run requests at least 96 GB.
        default_mem = f"{max(2, math.ceil(96 / max(1, n_procs)))}G"
    slurm = {"time": "04:00:00", "mem_per_cpu": default_mem,
             **dict(entry.get("slurm") or {})}
    own: dict[str, Any] = {
        "case_name": entry["name"],
        "parallel": {"n_procs": n_procs},
        "slurm": slurm,
    }
    if entry["mesh_only"]:
        own["solver"] = {"end_time": 1, "write_interval": 1}
    else:
        own["field_outputs"] = {"inlet_probe": True}
        if entry.get("end_time"):
            own["solver"] = {"end_time": int(entry["end_time"]),
                             "write_interval": int(entry["end_time"]),
                             "reconstruct": "latest"}
            if entry["step"] == "6":
                own["monitor"] = {"min_iters": int(entry["end_time"]) + 1}
    if entry.get("monitor"):
        merged = dict(own.get("monitor") or {})
        merged.update(dict(entry["monitor"]))
        own["monitor"] = merged
    layers.append(own)
    return layers


def generate_case(entry: Mapping[str, Any], *, cases_root: Path,
                  dry_run: bool = False, inputs: Mapping[str, Any] | None = None) -> Path | None:
    """Generate one manifest entry as a benchmark case (or dry-run)."""
    from benchmarks.run_benchmark import generate_benchmark_case

    inputs = dict(inputs or load_phase1_inputs())
    if entry.get("custom") == "rotating_wheel":
        return generate_rotating_wheel_case(Path(cases_root) / entry["name"], dry_run=dry_run)
    case_dir = Path(cases_root) / entry["name"]
    return generate_benchmark_case(
        entry["benchmark"], case_dir=case_dir, dry_run=dry_run,
        n_procs=int(entry["n_procs"]),
        config_overrides=case_config_layers(entry, inputs),
    )


def bar_check(metrics: Mapping[str, Any]) -> dict[str, Any]:
    """Apply Phase 1 bar rules 1-4 to :func:`sensitivity.mesh_metrics` output.

    Missing values are failures (honesty rule): absent coverage, thickness or
    skewness metrics do not pass. Returns {"pass": bool, "failures": [str, ...]}.
    """
    failures: list[str] = []
    fatal = metrics.get("mesh_fatal")
    if not isinstance(fatal, list):
        failures.append("rule1: mesh_fatal missing or not a list")
    elif fatal:
        failures.extend(f"rule1: {item}" for item in fatal)
    coverage = metrics.get("first_layer")
    if not isinstance(coverage, (int, float)) or isinstance(coverage, bool):
        failures.append("rule2: first-layer coverage missing")
    elif coverage < 0.80:
        failures.append(f"rule2: first-layer coverage {coverage:.5f} < 0.80")
    thickness = metrics.get("thickness_built")
    if not isinstance(thickness, (int, float)) or isinstance(thickness, bool):
        failures.append("rule3: layer thickness built missing")
    elif thickness < 0.50:
        failures.append(f"rule3: layer thickness built {thickness:.5f} < 0.50")
    skew_per_10k = metrics.get("skew_faces_per_10k")
    if not isinstance(skew_per_10k, (int, float)) or isinstance(skew_per_10k, bool):
        failures.append("rule4: skewness>4 face count/wetted faces missing")
    elif skew_per_10k > 5.0:
        failures.append(f"rule4: skewness>4 faces {skew_per_10k:.2f} per 10k > 5")
    return {"pass": not failures, "failures": failures}


def evaluate_case_entry(entry: Mapping[str, Any], cases_root: Path,
                        inputs: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Evaluate one manifest entry's generated/run case against the Phase 1 bar."""
    from benchmarks.sensitivity import mesh_metrics
    from rapidfoam.postproc.checkmesh import mesh_quality_report
    from rapidfoam.postproc.yplus import read_yplus_distribution

    case_dir = Path(cases_root) / entry["name"]
    row: dict[str, Any] = {
        "name": entry["name"],
        "step": entry["step"],
        "benchmark": entry["benchmark"],
        "stack": entry["stack"],
        "purpose": entry.get("purpose", ""),
        "gated": entry["benchmark"] != REFERENCE_BENCHMARK,
        "present": case_dir.is_dir(),
    }
    if not case_dir.is_dir():
        row["bar"] = {"pass": False, "failures": ["case not generated"]}
        return row
    mesh = mesh_quality_report(case_dir)
    metrics = mesh_metrics(mesh)
    bar = bar_check(metrics)
    row.update({
        "bar": bar,
        "coverage": metrics.get("first_layer"),
        "thickness_built": metrics.get("thickness_built"),
        "thickness_patches": metrics.get("thickness_patches"),
        "thickness_missing": metrics.get("thickness_missing"),
        "skew_faces_gt4": metrics.get("skew_faces_gt4"),
        "wetted_faces": metrics.get("wetted_faces"),
        "skew_faces_per_10k": metrics.get("skew_faces_per_10k"),
        "cells": metrics.get("cells"),
        "max_skewness": metrics.get("max_skewness"),
        "max_non_ortho": metrics.get("max_non_ortho"),
        "mesh_fatal": metrics.get("mesh_fatal") or [],
        "layering": mesh.get("layering"),
        "iterations": mesh.get("iterations"),
    })
    yplus = read_yplus_distribution(case_dir)
    if yplus.get("available"):
        row["yplus_above_100_sq"] = yplus.get("above_100_fraction")
        row["yplus_patches"] = {
            patch: dist.get("above_100_fraction")
            for patch, dist in (yplus.get("patches") or {}).items()
        }
    if not entry.get("mesh_only"):
        try:
            from rapidfoam.postproc.summary import evaluate_case

            summary = evaluate_case(case_dir)
            row["run"] = {
                "status": summary.get("status"),
                "usable": summary.get("usable"),
                "cd": summary.get("forces", {}).get("cd"),
                "cl": summary.get("forces", {}).get("cl"),
            }
        except Exception as exc:  # broken/incomplete case: report, do not guess
            row["run"] = {"note": f"not evaluable: {exc}"}
        try:
            from rapidfoam.postproc.inlet import inlet_turbulence_summary

            row["inlet_turbulence"] = inlet_turbulence_summary(case_dir)
        except Exception as exc:
            row["inlet_turbulence"] = {"available": False, "note": f"not evaluable: {exc}"}
        try:
            from rapidfoam.postproc.gapcheck import auto_gap_reopen_check

            gap = auto_gap_reopen_check(case_dir)
            if gap.get("diverged") or gap.get("gap_level_cells") is not None:
                row["auto_gap"] = gap
        except Exception as exc:
            row["auto_gap"] = {"note": f"not evaluable: {exc}"}
    return row


def evaluate_step(specs: Sequence[Mapping[str, Any]], cases_root: Path,
                  inputs: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Evaluate a manifest and summarise bar pass/fail over gated geometries."""
    rows = [evaluate_case_entry(entry, cases_root, inputs) for entry in specs]
    gated = [r for r in rows if r["gated"]]
    reference = [r for r in rows if not r["gated"]]
    summary = {
        "total": len(rows),
        "present": sum(1 for r in rows if r["present"]),
        "gated": len(gated),
        "gated_pass": sum(1 for r in gated if r["bar"]["pass"]),
        "gated_fail": sum(1 for r in gated if r["present"] and not r["bar"]["pass"]),
        "missing": sum(1 for r in gated if not r["present"]),
        "reference": len(reference),
        "reference_pass": sum(1 for r in reference if r["bar"]["pass"]),
        "failed_cases": [
            {"name": r["name"], "failures": r["bar"]["failures"]}
            for r in gated if r["present"] and not r["bar"]["pass"]
        ],
    }
    return {"summary": summary, "rows": rows}


def write_standin_wheel_stl(path: Path, *, radius: float = 0.25, width: float = 0.18,
                            segments: int = 48) -> Path:
    """Write a closed procedural cylinder wheel STL (axis x, touching y = 0) as ASCII."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    half = width / 2.0
    ring = []
    for k in range(segments):
        angle = 2.0 * math.pi * k / segments
        y = radius + radius * math.cos(angle)
        z = radius * math.sin(angle)
        ring.append((y, z))
    facets: list[tuple[tuple[float, float, float], ...]] = []

    def normal(a: tuple[float, ...], b: tuple[float, ...], c: tuple[float, ...]) -> tuple[float, float, float]:
        ux, uy, uz = (b[i] - a[i] for i in range(3))
        vx, vy, vz = (c[i] - a[i] for i in range(3))
        nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
        mag = math.sqrt(nx * nx + ny * ny + nz * nz)
        return (nx / mag, ny / mag, nz / mag) if mag > 0 else (0.0, 0.0, 0.0)

    def add_tri(a, b, c):
        facets.append((normal(a, b, c), a, b, c))

    # Tread quads.
    for k in range(segments):
        k2 = (k + 1) % segments
        (y1, z1), (y2, z2) = ring[k], ring[k2]
        a = (-half, y1, z1)
        b = (half, y1, z1)
        c = (half, y2, z2)
        d = (-half, y2, z2)
        add_tri(a, b, c)
        add_tri(a, c, d)
    # End caps (fans from disc centres).
    for x, sign in ((-half, -1.0), (half, 1.0)):
        centre = (x, radius, 0.0)
        for k in range(segments):
            k2 = (k + 1) % segments
            p1 = (x, ring[k][0], ring[k][1])
            p2 = (x, ring[k2][0], ring[k2][1])
            if sign < 0:
                add_tri(centre, p2, p1)
            else:
                add_tri(centre, p1, p2)
    lines = ["solid wheel_standin"]
    for n, a, b, c in facets:
        lines.append(f"  facet normal {n[0]:.6e} {n[1]:.6e} {n[2]:.6e}")
        lines.append("    outer loop")
        for p in (a, b, c):
            lines.append(f"      vertex {p[0]:.6e} {p[1]:.6e} {p[2]:.6e}")
        lines.append("    endloop")
        lines.append("  endfacet")
    lines.append("endsolid wheel_standin")
    with path.open("w", encoding="ascii", newline="\n") as handle:
        handle.write("\n".join(lines) + "\n")
    return path


def rotating_wheel_config() -> dict[str, Any]:
    """In-memory config for the rotating-wheel smoke case (stand-in wheel)."""
    return {
        "case_name": "p1_smoke_rotating_wheel",
        "stl_files": ["wheel_standin.stl"],
        "fidelity": "fast",
        "flow": {"velocity": 20.0, "direction": "-z", "ground_mode": "moving"},
        "outputs": {"drag_axis": "-z", "downforce_axis": "-y"},
        "force_refs": {"lRef": 0.5, "Aref": 0.09, "CofR": [0.0, 0.25, 0.0]},
        "field_outputs": {"inlet_probe": True},
        "domain_box": "auto",
        # Full-wheel case: no symmetry face (flow is -z, up +y, lateral x).
        "domain_faces": {
            "-x": "farField", "+x": "farField",
            "-y": "ground", "+y": "farField",
            "+z": "inlet", "-z": "outlet",
        },
        "wheels": {
            "parts": [{"stl": "wheel_standin", "rotating": True, "centre": [0.0, 0.25, 0.0],
                       "axis": "+x", "radius": 0.25}],
            "include_in_forces": True,
            "contact": {"plinth": False},
        },
        "solver": {"end_time": 200, "write_interval": 200, "reconstruct": "latest"},
        "parallel": {"n_procs": 16},
        "slurm": {"time": "01:00:00", "mem_per_cpu": "2G"},
    }


def generate_rotating_wheel_case(case_dir: Path, *, dry_run: bool = False) -> Path | None:
    from rapidfoam.casegen.builder import build_case_from_dict

    case_dir = Path(case_dir)
    if not dry_run:
        case_dir.mkdir(parents=True, exist_ok=True)
        stl = write_standin_wheel_stl(case_dir / "wheel_standin.stl")
    else:
        stl = case_dir / "wheel_standin.stl"
    cfg = rotating_wheel_config()
    cfg["case_name"] = case_dir.name
    return build_case_from_dict(cfg, project_dir=REPO_ROOT,
                                stl_paths={"wheel_standin": stl},
                                case_dir=case_dir, dry_run=dry_run)


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plan", help="print manifest counts for each Phase 1 step")
    p.add_argument("--step", default="all")
    m = sub.add_parser("manifest", help="write the manifest JSON for one step")
    m.add_argument("--step", default="all")
    m.add_argument("--out", type=Path, required=True)
    g = sub.add_parser("generate", help="generate one case by manifest name")
    g.add_argument("--step", default="smoke")
    g.add_argument("--name", required=True)
    g.add_argument("--out-root", type=Path, default=REPO_ROOT / "cases")
    g.add_argument("--dry-run", action="store_true")
    gs = sub.add_parser("generate-step", help="generate every case of one step")
    gs.add_argument("--step", required=True)
    gs.add_argument("--out-root", type=Path, default=REPO_ROOT / "cases")
    gs.add_argument("--limit", type=int, help="generate only the first N cases")
    gs.add_argument("--dry-run", action="store_true")
    ev = sub.add_parser("evaluate", help="evaluate generated cases against the Phase 1 bar")
    ev.add_argument("--step", required=True)
    ev.add_argument("--cases-root", type=Path, default=REPO_ROOT / "cases")
    ev.add_argument("--out", type=Path, help="write JSON report")
    a = ap.parse_args(argv)

    if a.cmd == "plan":
        specs = all_specs(a.step)
        counts: dict[str, int] = {}
        for spec in specs:
            counts[spec["step"]] = counts.get(spec["step"], 0) + 1
        print(json.dumps({"total": len(specs), "by_step": counts}, indent=2))
        return 0
    if a.cmd == "manifest":
        specs = all_specs(a.step)
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(json.dumps({"step": a.step, "cases": specs}, indent=2) + "\n",
                         encoding="utf-8")
        print(f"wrote {a.out} ({len(specs)} cases)")
        return 0
    if a.cmd == "generate":
        specs = all_specs(a.step)
        match = [s for s in specs if s["name"] == a.name]
        if not match:
            print(f"no case named {a.name!r} in step {a.step!r}", file=sys.stderr)
            return 1
        out = generate_case(match[0], cases_root=a.out_root, dry_run=a.dry_run)
        print(f"generated {out}" if out else "dry run complete")
        return 0
    if a.cmd == "generate-step":
        specs = all_specs(a.step)
        if a.limit is not None:
            specs = specs[:a.limit]
        inputs = load_phase1_inputs()
        written = 0
        for entry in specs:
            generate_case(entry, cases_root=a.out_root, dry_run=a.dry_run, inputs=inputs)
            written += 1
        print(f"{'dry run' if a.dry_run else 'generated'}: {written} case(s)")
        return 0
    if a.cmd == "evaluate":
        specs = all_specs(a.step)
        report = evaluate_step(specs, a.cases_root)
        text = json.dumps(report, indent=2) + "\n"
        if a.out:
            a.out.parent.mkdir(parents=True, exist_ok=True)
            a.out.write_text(text, encoding="utf-8")
            print(f"wrote {a.out}: {json.dumps(report['summary'])}")
        else:
            print(text, end="")
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
