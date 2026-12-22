#!/usr/bin/env python3
"""Relaxed rev-15 Stage 1 and 2 batches: Steps 7-8 (numerics, robustness) and Step 9 (refinement geometry).

Builds on shipped v1.12.0 defaults (fa60_mtr1 + product budgets 300/20/20, 15/75) at point-A
resolution with ``field_outputs.inlet_probe = True``, 16 cores per job, ``end_time = 2000`` and
convergence monitor active (min_iters 500, window 200). ``monitor.threshold`` is in percent: Part A
ran with 0.005 (%), so nearly every run went to end_time; Part B uses 0.1 (%).

Parts:
  step7 - 20 solves: 4 arms (current/tutorial schemes x nutUSpalding/nutk) x 5 core geometries.
  step8 -  6 solves per arm: the chosen arm(s), comma-separated, x remaining 6 decision geometries.
  decay -  2 solves: the chosen arm x the two open-road geometries whose inlet turbulence decayed below
           half, with kOmegaSST decayControl holding the inlet k and omega. Part A settings otherwise.
  step9 - 40 solves (Stage 2): the chosen numerics arm with decayControl, as a baseline plus one arm per
           refinement-geometry setting of plan section 3.3 step 9, x 5 core geometries.

Usage:
  product_step7_batch.py specs     --repo REPO [--part step7|step8|decay|step9] [--arm ARM] --out FILE
  product_step7_batch.py generate  --repo REPO --profile PROFILE [--part ...] [--arm ...] --cases-root DIR
  product_step7_batch.py verify    --repo REPO [--part ...] [--arm ...] --cases-root DIR
  product_step7_batch.py evaluate  --repo REPO [--part ...] [--arm ...] --cases-root DIR --out FILE
  product_step7_batch.py summarize --repo REPO --eval-json FILE
"""

from __future__ import annotations

import argparse
import copy
import json
import re
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any


def _write_lf(path: Path, text: str) -> None:
    with Path(path).open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import product_research_batch as prb  # noqa: E402

STEP7_PREFIX = "p1_rel_s7_"
STEP8_PREFIX = "p1_rel_s8_"
DECAY_PREFIX = "p1_rel_dc_"
STEP9_PREFIX = "p1_rel_s9_"
DECAY_PARTS = ("decay", "step9")

STEP7_GEOMETRIES = (
    "ahmed_25deg",
    "tyrrell026_ground_h0112",
    "zerihan_double_datum_h0158",
    "windsor_squareback_nw",
    "ev_car",
)
STEP8_GEOMETRIES = (
    "ahmed_0deg",
    "ahmed_12_5deg",
    "ahmed_35deg",
    "tyrrell026_freestream",
    "zerihan_double_datum_h0395",
    "zerihan_double_low_h0395",
)
DECAY_GEOMETRIES = ("ahmed_25deg", "ev_car")
SHIPPED_LAYERS = {"featureAngle": 60, "min_thickness_ratio": 1.0}
END_TIME = 2000
MONITOR_SETTINGS: dict[str, Any] = {
    "min_iters": 500,
    "window": 200,
    "threshold": 0.005,  # percent, not a fraction; kept because it is what Part A ran with
}
# Replayed on the Part A histories, 0.1 % stops within 0.3 % of the final forces; 0.5 % is up to 1.9 % off.
STEP8_MONITOR_SETTINGS: dict[str, Any] = {**MONITOR_SETTINGS, "threshold": 0.1}
# Finer arms need more than the 4 h / 2 GB per core of Stage 1 (Windsor already took 2.6 h).
STEP9_TIME = "12:00:00"
STEP9_MEM = {"bulk_l0_eq_l1": "4G"}
# case_config.json holds the derived boxes and metre distances, not these inputs, so verify reads the
# snappyHexMeshDict lines each arm must change against its baseline.
DERIVED_MESH_INPUTS = {
    "cells_per_length", "near_wake_level", "near_wake_length_factor", "far_wake_length_factor",
    "far_wake_level", "distance_shells", "wake_padding_scale", "near_wake_start_factor",
}
STEP9_SNAPPY_CHANGES = {
    "baseline": set(),
    "shell_distance_x2": {"distance"},
    "bulk_l0_eq_l1": {"surface", "distance", "nearWakeBox level", "farWakeBox level", "groundGapBox level"},
    "n_cells_between_levels_2": {"nCellsBetweenLevels"},
    "far_wake_l0_minus_1": {"farWakeBox level"},
    "far_wake_length_x1p5": {"farWakeBox box"},
    "padding_floors_x1p5": {"nearWakeBox box", "farWakeBox box"},
    "near_wake_start_0p3": {"nearWakeBox box"},
}
WALL_UPDATES: dict[str, dict[str, str]] = {
    "spalding": {"nut": "nutUSpaldingWallFunction"},
    "nutk": {"nut": "nutkWallFunction"},
}


def _arms(phase1: Any) -> dict[str, dict[str, Any]]:
    arms: dict[str, dict[str, Any]] = {}
    for variant in phase1.STEP7_VARIANTS:
        scheme_name, wall_name = variant.split("_", 1)
        arms[variant] = {
            "schemes": dict(phase1.STEP7_SCHEME_SETS[scheme_name]),
            "wall_functions": dict(WALL_UPDATES[wall_name]),
        }
    return arms


def _base_overrides(phase1: Any) -> list[dict[str, Any]]:
    return [
        copy.deepcopy(phase1.ANCHORS["rapidfoam"]),
        copy.deepcopy(prb.PRODUCT_BUDGETS),
        {"layers": copy.deepcopy(SHIPPED_LAYERS)},
    ]


def _selected_arms(arms: dict[str, Any], arm: str) -> list[str]:
    selected = [name.strip() for name in arm.split(",")]
    unknown = [name for name in selected if name not in arms]
    if unknown:
        raise ValueError(f"unknown arm {unknown[0]!r}; expected one of {sorted(arms)}")
    return selected


def _monitor_settings(part: str) -> dict[str, Any]:
    return STEP8_MONITOR_SETTINGS if part in ("step8", "step9") else MONITOR_SETTINGS


def _step9_arms(phase1: Any, numerics: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    """Baseline and one arm per step-9 factor, each the full override list on top of the numerics arm."""
    inputs = phase1.load_phase1_inputs()
    count = len(phase1.STEP9_FACTORS)
    arms = {}
    for index, name in enumerate(("baseline", *phase1.STEP9_FACTORS)):
        bits = [int(i == index - 1) for i in range(count)]
        arms[name] = [copy.deepcopy(numerics), *phase1._step9_overrides(inputs, bits)]
    return arms


def _step9_specs(phase1: Any, numerics: dict[str, Any], arm: str) -> list[dict[str, Any]]:
    # The changes go last: the base restates nCellsBetweenLevels and would undo that arm.
    specs: list[dict[str, Any]] = []
    for bench in STEP7_GEOMETRIES:
        for name, changes in _step9_arms(phase1, numerics).items():
            entry = prb._entry(
                phase1, f"{STEP9_PREFIX}{name.replace('.', 'p')}_{bench}", "rel_s9", bench,
                f"relaxed rev-15 step 9 {name} ({arm}, decayControl)", [*_base_overrides(phase1), *changes],
            )
            entry["mesh_only"] = False
            entry["end_time"] = END_TIME
            entry["monitor"] = dict(_monitor_settings("step9"))
            entry["slurm"] = {"time": STEP9_TIME, "mem_per_cpu": STEP9_MEM.get(name, "2G")}
            specs.append(entry)
    return specs


def _specs(repo: Path, part: str = "step7", arm: str = "current_spalding") -> list[dict[str, Any]]:
    phase1 = prb._load_phase1(repo)
    arms = _arms(phase1)
    if part == "step7":
        selected_arms = list(arms.keys())
        geometries = STEP7_GEOMETRIES
        prefix = STEP7_PREFIX
        step_label = "rel_s7"
        purpose_prefix = "relaxed rev-15 step 7"
    elif part == "step8":
        selected_arms = _selected_arms(arms, arm)
        geometries = STEP8_GEOMETRIES
        prefix = STEP8_PREFIX
        step_label = "rel_s8"
        purpose_prefix = "relaxed rev-15 step 8"
    elif part == "decay":
        selected_arms = _selected_arms(arms, arm)
        geometries = DECAY_GEOMETRIES
        prefix = DECAY_PREFIX
        step_label = "rel_dc"
        purpose_prefix = "relaxed rev-15 decayControl test"
    elif part == "step9":
        (selected,) = _selected_arms(arms, arm)
        return _step9_specs(phase1, arms[selected], selected)
    else:
        raise ValueError(f"unknown part {part!r}; expected 'step7', 'step8', 'decay' or 'step9'")

    base = _base_overrides(phase1)
    specs: list[dict[str, Any]] = []
    for bench in geometries:
        for arm_name in selected_arms:
            overrides = [*copy.deepcopy(base), copy.deepcopy(arms[arm_name])]
            entry = prb._entry(
                phase1,
                f"{prefix}{arm_name}_{bench}",
                step_label,
                bench,
                f"{purpose_prefix} {arm_name}",
                overrides,
            )
            entry["mesh_only"] = False
            entry["end_time"] = END_TIME
            entry["monitor"] = dict(_monitor_settings(part))
            specs.append(entry)
    return specs


def manifest_document(repo: Path, part: str = "step7", arm: str = "current_spalding") -> dict[str, Any]:
    phase1 = prb._load_phase1(repo)
    arms = _arms(phase1)
    specs = _specs(repo, part=part, arm=arm)
    geometries = {"step7": STEP7_GEOMETRIES, "step8": STEP8_GEOMETRIES, "decay": DECAY_GEOMETRIES,
                  "step9": STEP7_GEOMETRIES}[part]
    used_arms: dict[str, Any] = (
        arms if part == "step7" else {name: arms[name] for name in _selected_arms(arms, arm)}
    )
    if part == "step9":
        used_arms = _step9_arms(phase1, arms[arm])
    date = "2026-12-22" if part == "step9" else "2026-12-21"
    return {
        "name": f"relaxed_rev15_{part}_{date}",
        "date": date,
        "part": part,
        "budgets": prb.PRODUCT_BUDGETS,
        "shipped_layers": dict(SHIPPED_LAYERS),
        "end_time": END_TIME,
        "monitor": dict(_monitor_settings(part)),
        "decay_control": part in DECAY_PARTS,
        "note": (
            f"Relaxed rev-15 Stage {2 if part == 'step9' else 1} ({part}) on shipped v1.12.0 defaults (fa60_mtr1 + "
            f"product budgets), point-A stack, end_time={END_TIME}, inlet_probe=True."
        ),
        "geometries": list(geometries),
        "alternatives": used_arms,
        "cases": specs,
    }


def _inlet_value(case_dir: Path, field: str) -> str:
    match = re.search(r"internalField\s+uniform\s+(\S+);", (case_dir / "0" / field).read_text(encoding="utf-8"))
    if not match:
        raise ValueError(f"{case_dir.name}: 0/{field} has no uniform internalField")
    return match.group(1)


def _decay_block(case_dir: Path) -> str:
    return (
        "    kOmegaSSTCoeffs\n    {\n"
        "        decayControl    yes;\n"
        f"        kInf            {_inlet_value(case_dir, 'k')};\n"
        f"        omegaInf        {_inlet_value(case_dir, 'omega')};\n"
        "    }\n"
    )


def add_decay_control(case_dir: Path) -> None:
    """Hold the free-stream k and omega at their inlet values (Spalart & Rumsey 2007 sustaining terms)."""
    path = case_dir / "constant" / "turbulenceProperties"
    text = path.read_text(encoding="utf-8")
    anchor = "    RASModel        kOmegaSST;\n"
    if text.count(anchor) != 1 or "decayControl" in text:
        raise ValueError(f"{case_dir.name}: unexpected constant/turbulenceProperties")
    _write_lf(path, text.replace(anchor, anchor + _decay_block(case_dir)))


def _check_dict_files(case_dir: Path, name: str, expected: dict[str, Any]) -> list[str]:
    problems: list[str] = []
    schemes = expected.get("schemes") or {}
    fv_schemes = case_dir / "system" / "fvSchemes"
    if not fv_schemes.is_file():
        problems.append(f"{name}: missing system/fvSchemes")
    else:
        text = fv_schemes.read_text(encoding="utf-8")
        for key in ("div_U", "div_k", "div_omega", "grad_U", "grad_k", "grad_omega", "laplacian", "snGrad"):
            val = schemes.get(key)
            if val and val not in text:
                problems.append(f"{name}: system/fvSchemes missing {key}={val!r}")

    nut_wf = (expected.get("wall_functions") or {}).get("nut")
    nut_file = case_dir / "0" / "nut"
    if not nut_file.is_file():
        problems.append(f"{name}: missing 0/nut")
    elif nut_wf and nut_wf not in nut_file.read_text(encoding="utf-8"):
        problems.append(f"{name}: 0/nut missing wall function {nut_wf!r}")

    ctrl = case_dir / "system" / "controlDict"
    if not ctrl.is_file():
        problems.append(f"{name}: missing system/controlDict")
    elif "inletProbe" not in ctrl.read_text(encoding="utf-8"):
        problems.append(f"{name}: system/controlDict missing inletProbe")
    return problems


def verify_case_dir(entry: dict[str, Any], case_dir: Path) -> list[str]:
    """Verify one generated case directory against its manifest entry."""
    name = entry["name"]
    problems: list[str] = []
    run_sh = case_dir / "run.sh"
    cfg_path = case_dir / "case_config.json"
    if not run_sh.is_file() or not cfg_path.is_file():
        return [f"{name}: missing run.sh or case_config.json"]

    text = run_sh.read_text(encoding="utf-8")
    slurm = entry.get("slurm") or {}
    for needle in prb.HEADER_REQUIRED:
        if slurm:
            needle = needle.replace("--time=04:00:00", f"--time={slurm['time']}")
            needle = needle.replace("--mem-per-cpu=2G", f"--mem-per-cpu={slurm['mem_per_cpu']}")
        if needle not in text:
            problems.append(f"{name}: run.sh missing {needle!r}")
    if f"#SBATCH --job-name={name}" not in text:
        problems.append(f"{name}: job-name mismatch")

    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    if cfg.get("solver", {}).get("end_time") != END_TIME:
        problems.append(f"{name}: solver.end_time != {END_TIME}")
    if cfg.get("solver", {}).get("write_interval") != END_TIME:
        problems.append(f"{name}: solver.write_interval != {END_TIME}")
    if cfg.get("solver", {}).get("reconstruct") != "latest":
        problems.append(f"{name}: solver.reconstruct != 'latest'")
    if cfg.get("field_outputs", {}).get("inlet_probe") is not True:
        problems.append(f"{name}: field_outputs.inlet_probe not true")
    for key, val in entry["monitor"].items():
        if cfg.get("monitor", {}).get(key) != val:
            problems.append(f"{name}: monitor.{key}={cfg.get('monitor', {}).get(key)!r} expected {val!r}")
    if cfg.get("parallel", {}).get("n_procs") != 16:
        problems.append(f"{name}: parallel.n_procs != 16")
    if cfg.get("mesh_quality", {}).get("minFaceWeight") != 0.05:
        problems.append(f"{name}: minFaceWeight != 0.05")
    if cfg.get("mesh_params", {}).get("auto_gap") is not True:
        problems.append(f"{name}: auto_gap not true")
    surface_level = [4, 4] if "_bulk_l0_eq_l1_" in name else [3, 4]
    if cfg.get("mesh_params", {}).get("surface_level") != surface_level:
        problems.append(f"{name}: surface_level != {surface_level}")
    if cfg.get("layers", {}).get("n_layers") != 8 or cfg.get("layers", {}).get("expansion_ratio") != 1.15:
        problems.append(f"{name}: point-A stack differs")

    expected = prb._effective_expected(entry["overrides"])
    for dotted, value in prb._flatten(expected).items():
        section, key = dotted.split(".", 1)
        if section == "mesh_params" and key == "auto_gap_extra_level":
            continue
        if name.startswith(STEP9_PREFIX) and section == "mesh_params" and key in DERIVED_MESH_INPUTS:
            continue
        node: Any = cfg
        for part in dotted.split("."):
            if not isinstance(node, dict) or part not in node:
                node = None
                break
            node = node[part]
        if (
            isinstance(value, (int, float))
            and not isinstance(value, bool)
            and isinstance(node, (int, float))
            and not isinstance(node, bool)
        ):
            same = abs(float(node) - float(value)) <= 1e-12 * max(1.0, abs(float(value)))
        else:
            same = node == value
        if not same:
            problems.append(f"{name}: {dotted}={node!r} expected {value!r}")

    problems.extend(_check_dict_files(case_dir, name, expected))
    turbulence = (case_dir / "constant" / "turbulenceProperties").read_text(encoding="utf-8")
    if name.startswith((DECAY_PREFIX, STEP9_PREFIX)):
        if _decay_block(case_dir) not in turbulence:
            problems.append(f"{name}: turbulenceProperties lacks the decayControl block with the inlet k and omega")
    elif "decayControl" in turbulence:
        problems.append(f"{name}: unexpected decayControl in turbulenceProperties")
    return problems


def snappy_changes(baseline: str, other: str) -> set[str]:
    """Kinds of snappyHexMeshDict lines that differ between two texts."""
    old, new = baseline.splitlines(), other.splitlines()
    if len(old) != len(new):
        return {"line count"}
    kinds = set()
    for before, after in zip(old, new):
        if before == after:
            continue
        name = before.split()[0] if before.split() else ""
        if "searchableBox" in before:
            kinds.add(f"{name} box")
        elif "mode inside" in before:
            kinds.add(f"{name} level")
        elif "mode distance" in before:
            kinds.add("distance")
        elif "gapLevel" in before:
            kinds.add("surface")
        else:
            kinds.add(name)
    return kinds


def verify_step9_changes(specs: list[dict[str, Any]], cases_root: Path) -> list[str]:
    """Check that every step-9 arm changes its own mesh lines against the baseline, and no others."""
    problems = []
    for entry in specs:
        bench = entry["benchmark"]
        arm = _arm_from_name(entry["name"], bench)
        texts = [
            (cases_root / f"{STEP9_PREFIX}{name}_{bench}" / "system" / "snappyHexMeshDict").read_text(encoding="utf-8")
            for name in ("baseline", arm)
        ]
        changes = snappy_changes(*texts)
        if changes != STEP9_SNAPPY_CHANGES[arm]:
            problems.append(f"{entry['name']}: changed {sorted(changes)}, expected {sorted(STEP9_SNAPPY_CHANGES[arm])}")
    return problems


def cmd_generate(args: argparse.Namespace) -> int:
    repo = args.repo.resolve()
    phase1 = prb._load_phase1(repo)
    inputs = phase1.load_phase1_inputs()
    profile = json.loads(args.profile.read_text(encoding="utf-8"))
    pslurm = profile["slurm"]
    doc = manifest_document(repo, part=args.part, arm=args.arm)
    specs = doc["cases"]
    cases_root = args.cases_root
    cases_root.mkdir(parents=True, exist_ok=True)
    manifest_path = cases_root.parent / f"{cases_root.name}_manifest.json"
    _write_lf(manifest_path, json.dumps(doc, indent=2) + "\n")
    tmp_project = Path(tempfile.mkdtemp(prefix="rf_product_project_"))
    try:
        (tmp_project / "configs").mkdir(parents=True)
        raw = json.loads((repo / "configs" / "config.json").read_text(encoding="utf-8"))
        slurm = dict(raw.get("slurm") or {})
        for key in ("qos", "partition"):
            if pslurm.get(key):
                slurm[key] = pslurm[key]
        if pslurm.get("exclude"):
            slurm["exclude"] = pslurm["exclude"]
        if pslurm.get("openfoam_module"):
            slurm["openfoam_module"] = list(pslurm["openfoam_module"])
        if pslurm.get("openfoam_source"):
            slurm["openfoam_source"] = pslurm["openfoam_source"]
        raw["slurm"] = slurm
        _write_lf(tmp_project / "configs" / "config.json", json.dumps(raw, indent=2) + "\n")
        print(f"tmp_project={tmp_project} slurm={json.dumps(slurm, sort_keys=True)}", flush=True)
        from benchmarks.run_benchmark import generate_benchmark_case

        for index, entry in enumerate(specs, 1):
            case_dir = cases_root / entry["name"]
            print(f"[{index}/{len(specs)}] generate {entry['name']} ({entry['benchmark']})", flush=True)
            generate_benchmark_case(
                entry["benchmark"],
                project_dir=tmp_project,
                case_dir=case_dir,
                n_procs=int(entry["n_procs"]),
                config_overrides=phase1.case_config_layers(entry, inputs),
            )
            if args.part in DECAY_PARTS:
                add_decay_control(case_dir)
        print(f"done: generated {len(specs)} cases in {cases_root}; manifest {manifest_path}", flush=True)
    finally:
        shutil.rmtree(tmp_project, ignore_errors=True)
    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    repo = args.repo.resolve()
    doc = manifest_document(repo, part=args.part, arm=args.arm)
    specs = doc["cases"]
    names = [s["name"] for s in specs]
    cases_root = args.cases_root
    dirs = sorted(p.name for p in cases_root.iterdir() if p.is_dir()) if cases_root.is_dir() else []
    problems: list[str] = []
    if len(dirs) != len(names):
        problems.append(f"directory count {len(dirs)} != manifest {len(names)}")
    if set(dirs) != set(names):
        problems.append(
            f"dir mismatch missing={sorted(set(names) - set(dirs))[:5]} "
            f"extra={sorted(set(dirs) - set(names))[:5]}"
        )
    for entry in specs:
        problems.extend(verify_case_dir(entry, cases_root / entry["name"]))
    if args.part == "step9" and not problems:
        problems.extend(verify_step9_changes(specs, cases_root))
    print(f"checked {len(names)} manifest cases against {len(dirs)} directories")
    if problems:
        print(f"FAILED: {len(problems)} problem(s)")
        for item in problems[:80]:
            print(" -", item)
        return 1
    print(f"OK: all {args.part} cases match manifest names, headers, configs and OpenFOAM dicts")
    return 0


def cmd_evaluate(args: argparse.Namespace) -> int:
    repo = args.repo.resolve()
    phase1 = prb._load_phase1(repo)
    doc = manifest_document(repo, part=args.part, arm=args.arm)
    report = phase1.evaluate_step(doc["cases"], args.cases_root)
    from benchmarks.run_benchmark import evaluate_benchmark

    # The scored coefficients: some references cover only part of the model (Ahmed: body without stilts).
    for row in report["rows"]:
        if (row.get("run") or {}).get("cd") is not None:
            score = evaluate_benchmark(row["benchmark"], args.cases_root / row["name"])
            row["score"] = {key: score[key] for key in ("force_basis", "cd_sim", "cl_sim", "cd_ok", "cl_ok")}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    _write_lf(args.out, json.dumps(report, indent=2) + "\n")
    summary = dict(report["summary"])
    summary.pop("failed_cases", None)
    print(f"wrote {args.out}: {json.dumps(summary)}")
    return 0


def _arm_from_name(name: str, bench: str) -> str:
    for prefix in (STEP7_PREFIX, STEP8_PREFIX, DECAY_PREFIX, STEP9_PREFIX):
        if name.startswith(prefix) and name.endswith(f"_{bench}"):
            return name[len(prefix) : -(len(bench) + 1)]
    return name


def _load_ref(repo: Path, bench: str) -> dict[str, Any]:
    ref_path = repo / "benchmarks" / bench / "reference.json"
    if not ref_path.is_file():
        return {}
    return json.loads(ref_path.read_text(encoding="utf-8")).get("reference") or {}


def format_summary_table(repo: Path, report: dict[str, Any]) -> str:
    """Format a Markdown comparison table for an evaluated report."""
    lines = [
        "| Geometry | Arm | Status | Usable | Bar | Cd (err%) | Cl (err%) | y+>100 | Inlet ratio |",
        "| :--- | :--- | :--- | :--- | :--- | ---: | ---: | ---: | ---: |",
    ]
    for row in report.get("rows") or []:
        bench = str(row.get("benchmark") or "")
        arm = _arm_from_name(str(row.get("name") or ""), bench)
        run = row.get("run") or {}
        ref = _load_ref(repo, bench)
        status = str(run.get("status") or ("missing" if not row.get("present") else "n/a"))
        usable = str(run.get("usable")) if "usable" in run else "n/a"
        bar = "pass" if (row.get("bar") or {}).get("pass") else "fail"

        score = row.get("score") or {}
        cd = score.get("cd_sim", run.get("cd"))
        ref_cd = ref.get("cd")
        if ref.get("force_parts") and not score:
            ref_cd = None  # the total is not comparable with a part-only reference
        if cd is not None and ref_cd:
            cd_str = f"{cd:.4f} ({100.0 * (cd - ref_cd) / ref_cd:+.1f}%)"
        elif cd is not None:
            cd_str = f"{cd:.4f}"
        else:
            cd_str = "n/a"

        cl = score.get("cl_sim", run.get("cl"))
        ref_cl = ref.get("cl")
        if cl is not None and ref_cl:
            cl_str = f"{cl:.4f} ({100.0 * (cl - ref_cl) / ref_cl:+.1f}%)"
        elif cl is not None:
            cl_str = f"{cl:.4f}"
        else:
            cl_str = "n/a"

        yp = row.get("yplus_above_100_sq")
        yp_str = f"{yp:.4f}" if isinstance(yp, (int, float)) else "n/a"

        inlet = row.get("inlet_turbulence") or {}
        ratio = inlet.get("intensity_ratio")
        if isinstance(ratio, (int, float)):
            flag = " (<0.5)" if inlet.get("below_half_inlet") else ""
            inlet_str = f"{ratio:.3f}{flag}"
        else:
            inlet_str = "n/a"

        lines.append(
            f"| `{bench}` | `{arm}` | {status} | {usable} | {bar} | {cd_str} | {cl_str} | {yp_str} | {inlet_str} |"
        )
    return "\n".join(lines) + "\n"


def cmd_summarize(args: argparse.Namespace) -> int:
    report = json.loads(args.eval_json.read_text(encoding="utf-8"))
    print(format_summary_table(args.repo.resolve(), report), end="")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="cmd", required=True)
    for name in ("specs", "generate", "verify", "evaluate"):
        p = sub.add_parser(name)
        p.add_argument("--repo", type=Path, required=True)
        p.add_argument("--part", choices=("step7", "step8", "decay", "step9"), default="step7")
        p.add_argument("--arm", default="current_spalding")
        if name == "generate":
            p.add_argument("--profile", type=Path, required=True)
        if name == "specs":
            p.add_argument("--out", type=Path, required=True)
        if name in ("generate", "verify", "evaluate"):
            p.add_argument("--cases-root", type=Path, required=True)
        if name == "evaluate":
            p.add_argument("--out", type=Path, required=True)
    p_sum = sub.add_parser("summarize")
    p_sum.add_argument("--repo", type=Path, required=True)
    p_sum.add_argument("--eval-json", type=Path, required=True)

    args = parser.parse_args(argv)
    if args.cmd == "specs":
        doc = manifest_document(args.repo, part=args.part, arm=args.arm)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        _write_lf(args.out, json.dumps(doc, indent=2) + "\n")
        print(f"wrote {args.out}: {len(doc['cases'])} cases")
        return 0
    if args.cmd == "generate":
        return cmd_generate(args)
    if args.cmd == "verify":
        return cmd_verify(args)
    if args.cmd == "evaluate":
        return cmd_evaluate(args)
    return cmd_summarize(args)


if __name__ == "__main__":
    raise SystemExit(main())
