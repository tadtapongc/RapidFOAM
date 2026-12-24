#!/usr/bin/env python3
"""Relaxed rev-15 Stage 3: error-cost preset sweep (specification: notes/relaxed_rev15_roadmap.md).

  screen - mesh only: 48 design points on the EV car, to measure cells and the mesh bar before paying for solves.
  screen2 - mesh only: 32 more EV car points without edge refinement and with 5-7 layers (the first gave only 6).
  solve  - 24 of the points that passed, on the 5 core geometries (120 solves).

Usage:
  product_stage3_batch.py design    --repo REPO --design FILE
  product_stage3_batch.py extend    --repo REPO --design FILE
  product_stage3_batch.py generate  --repo REPO --design FILE --part screen|screen2|solve --profile PROFILE
                                    --cases-root DIR [--benchmark NAME]
  product_stage3_batch.py verify    --repo REPO --design FILE --part screen|screen2|solve --cases-root DIR
  product_stage3_batch.py evaluate  --repo REPO --design FILE --part screen|screen2|solve --cases-root DIR --out FILE
  product_stage3_batch.py select    --repo REPO --design FILE --screen-json FILE [FILE ...]

``extend`` adds the second screen's points to the design file.
``select`` writes the chosen points into the design file, which ``--part solve`` then reads.
"""

from __future__ import annotations

import argparse
import copy
import json
import random
import re
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import product_research_batch as prb  # noqa: E402
import product_step7_batch as ps7  # noqa: E402

PREFIXES = {"screen": "p1_rel_s3m_", "screen2": "p1_rel_s3m_", "solve": "p1_rel_s3_"}
GEOMETRIES = ps7.STEP7_GEOMETRIES
SEED = 20261223
POOL = 4096
N_SCREEN = 48
N_SOLVE = 24
MIN_PASSING = 16  # fewer usable points than this: stop and ask the owner
CELL_BINS_M = ((2.0, 5.0), (5.0, 10.0), (10.0, 15.0))
ESTIMATE_RANGE_M = (1.5, 20.0)
# Second screen: points per range of predicted cells (M), kept inside the bins to allow for the model's error.
SCREEN2_QUOTAS = ((2.3, 4.6, 7), (5.4, 9.2, 10), (10.8, 13.7, 15))
MAX_GLOBAL_CELLS = 30_000_000
DEPTH = 4
DIMS: list[dict[str, Any]] = [
    {"name": "surface_size", "type": "log", "low": 0.0014, "high": 0.0030},
    {"name": "bulk_offset", "type": "int", "low": -1, "high": 0},
    {"name": "edge_offset", "type": "int", "low": 0, "high": 2},
    {"name": "wake_offset", "type": "int", "low": -2, "high": 0},
    {"name": "wake_length", "type": "float", "low": 0.5, "high": 3.0},
    {"name": "ground_gap", "type": "int", "low": -1, "high": 0},
    {"name": "shell_scale", "type": "int", "low": 1, "high": 2},
    {"name": "y_plus", "type": "float", "low": 30.0, "high": 60.0},
    {"name": "n_layers", "type": "int", "low": 5, "high": 10},
    {"name": "expansion", "type": "float", "low": 1.10, "high": 1.25},
]


def point_spec(spec: dict[str, Any], point: dict[str, Any]) -> dict[str, Any]:
    """The study's space spec with this point's bulk level and shell distances."""
    out = copy.deepcopy(spec)
    out["fixed"]["bulk_level_offset"] = point["bulk_offset"]
    out["fixed"]["shells"] = [[cells * point["shell_scale"], offset] for cells, offset in spec["fixed"]["shells"]]
    return out


def estimated_cells_m(point: dict[str, Any]) -> float:
    """Rough EV car cell count in millions, only to keep hopeless points out of the screen.

    Anchored on measured meshes: point A 2.2 M, the same with l0 = l1 7.8 M, and point B 14.3 M.
    """
    return (2.2 * (0.0022 / point["surface_size"]) ** 2.5 * 3.5 ** (point["bulk_offset"] + 1)
            * 1.2 ** point["edge_offset"] * 2.2 ** (point["wake_offset"] + 1) * 1.3 ** (point["ground_gap"] + 1))


def fitted_cells_m(point: dict[str, Any]) -> float:
    """EV car cells in millions, fitted to 46 meshes of the first screen (leave-one-out rms error 7%)."""
    size = 0.0022 / point["surface_size"]
    bulk = point["bulk_offset"]
    return (size ** 2 * (1.218 + 1.500 * 4.0 ** bulk + 0.316 * (2.0 ** point["edge_offset"] - 1))
            + size ** 3 * (2.510 * 8.0 ** (bulk + point["ground_gap"])
                           + 8.0 ** (bulk + point["wake_offset"]) * (7.323 + 15.751 * point["wake_length"])))


def point_reasons(ps: Any, point: dict[str, Any], facts: dict[str, dict[str, Any]], spec: dict[str, Any]) -> list[str]:
    """Why this point cannot be built on all geometries (empty when it can)."""
    own = point_spec(spec, point)
    reasons = ps.point_problems(point, own)
    for bench, fact in sorted(facts.items()):
        if not ps.y_plus_check(point, fact, own)["feasible"]:
            reasons.append(f"y+ not buildable: {bench}")
        elif ps.last_layer_ratio(point, fact, own) < own["fixed"]["min_last_layer_ratio"]:
            reasons.append(f"prism stack too thin: {bench}")
    return reasons


def build_design(facts: dict[str, dict[str, Any]], spec: dict[str, Any]) -> dict[str, Any]:
    """Seeded random pool, filtered for feasibility, then a space-filling MaxPro selection."""
    from benchmarks import preset_space as ps

    rng = random.Random(SEED)
    space = {"dims": DIMS}
    feasible, rejected = [], {}
    for _ in range(POOL):
        unit = [rng.random() for _ in DIMS]
        point = {**ps.unit_to_point(unit, space), "depth": DEPTH, "u_scheme": "bounded Gauss limitedLinear 1"}
        reasons = point_reasons(ps, point, facts, spec)
        if not ESTIMATE_RANGE_M[0] <= estimated_cells_m(point) <= ESTIMATE_RANGE_M[1]:
            reasons.append("estimated cells out of range")
        for reason in reasons:
            rejected[reason] = rejected.get(reason, 0) + 1
        if not reasons:
            feasible.append((unit, point))
    chosen = _maxpro(ps, [unit for unit, _ in feasible], N_SCREEN)
    return {
        "name": "relaxed_rev15_stage3_design", "seed": SEED, "pool": POOL, "feasible": len(feasible),
        "rejected": dict(sorted(rejected.items())), "dims": DIMS, "facts": facts,
        "points": [
            {"id": f"d{i:02d}", "unit": feasible[j][0], "point": feasible[j][1],
             "estimated_cells_m": round(estimated_cells_m(feasible[j][1]), 2)}
            for i, j in enumerate(chosen, 1)
        ],
    }


def extend_design(design: dict[str, Any], spec: dict[str, Any]) -> dict[str, Any]:
    """Add the second screen: edge offset 0 and 5-7 layers, space-filling within each range of predicted cells."""
    from benchmarks import preset_space as ps

    if any(p["id"].startswith("e") for p in design["points"]):
        raise ValueError("the design already has a second screen")
    rng = random.Random(SEED + 1)
    names = [dim["name"] for dim in DIMS]
    pools: list[list[tuple[list[float], dict[str, Any]]]] = [[] for _ in SCREEN2_QUOTAS]
    for _ in range(4 * POOL):
        unit = [rng.random() for _ in DIMS]
        unit[names.index("edge_offset")] /= 3  # lowest of 3 levels
        unit[names.index("n_layers")] /= 2  # lowest 3 of 6 levels
        point = {**ps.unit_to_point(unit, {"dims": DIMS}), "depth": DEPTH, "u_scheme": "bounded Gauss limitedLinear 1"}
        for pool, (low, high, _count) in zip(pools, SCREEN2_QUOTAS):
            if low <= fitted_cells_m(point) <= high and not point_reasons(ps, point, design["facts"], spec):
                pool.append((unit, point))
    chosen = [pool[i] for pool, (_, _, count) in zip(pools, SCREEN2_QUOTAS)
              for i in _maxpro(ps, [unit for unit, _ in pool], count)]
    out = copy.deepcopy(design)
    if "selection" in out:
        out["selection_first_screen"] = out.pop("selection")
    out["screen2"] = {"seed": SEED + 1, "pool": 4 * POOL, "feasible": [len(p) for p in pools], "quotas": SCREEN2_QUOTAS}
    out["points"] += [{"id": f"e{i:02d}", "unit": unit, "point": point,
                       "estimated_cells_m": round(fitted_cells_m(point), 2)}
                      for i, (unit, point) in enumerate(chosen, 1)]
    return out


def _maxpro(ps: Any, units: list[list[float]], count: int) -> list[int]:
    space = {"dims": DIMS}
    return ps.maxpro_select([ps.design_coords(u, space) for u in units], count, SEED, *ps.maxpro_terms(space))


def select_points(design: dict[str, Any], screen: dict[str, Any], ps: Any) -> dict[str, Any]:
    """Up to 8 points per EV cell bin among those that pass the bar, topped up to 24 from the rest."""
    rows = {row["name"][len(PREFIXES["screen"]):].split("_", 1)[0]: row for row in screen["rows"]}
    points = {p["id"]: p for p in design["points"]}
    cells, passing = {}, []
    for pid in points:
        row = rows.get(pid) or {}
        cells[pid] = row.get("cells")
        if (row.get("bar") or {}).get("pass") and cells[pid] and (
                CELL_BINS_M[0][0] * 1e6 <= cells[pid] < CELL_BINS_M[-1][1] * 1e6):
            passing.append(pid)

    def pick(pool: list[str], count: int) -> list[str]:
        if len(pool) <= count:
            return list(pool)
        return [pool[i] for i in _maxpro(ps, [points[p]["unit"] for p in pool], count)]

    chosen: list[str] = []
    bins = {}
    for low, high in CELL_BINS_M:
        members = [p for p in passing if low * 1e6 <= cells[p] < high * 1e6]
        bins[f"{low:g}-{high:g} M"] = len(members)
        chosen += pick(members, N_SOLVE // len(CELL_BINS_M))
    chosen += pick([p for p in passing if p not in chosen], N_SOLVE - len(chosen))
    return {"passing": len(passing), "passing_per_bin": bins, "enough": len(passing) >= MIN_PASSING,
            "chosen": sorted(chosen), "screen_cells": cells}


def _solve_resources(cells: int) -> tuple[int, dict[str, str]]:
    """Cores and SLURM limits from the screened EV cell count (about 21 core-hours per million cells)."""
    if cells < 5_000_000:
        return 16, {"time": "12:00:00", "mem_per_cpu": "2G"}
    return 32, {"time": "24:00:00", "mem_per_cpu": "3G"}


def build_specs(repo: Path, design: dict[str, Any], part: str) -> list[dict[str, Any]]:
    from benchmarks.preset_space import point_to_settings

    phase1 = prb._load_phase1(repo)
    spec = phase1.load_phase1_inputs()["spec"]
    numerics = ps7._arms(phase1)["current_nutk"]
    selection = design.get("selection") or {}
    if part == "solve" and not selection.get("enough"):
        raise ValueError("run 'select' first; it must find enough usable points")
    benches = GEOMETRIES if part == "solve" else ("ev_car",)
    specs = []
    for item in design["points"]:
        if part == "solve" and item["id"] not in selection["chosen"]:
            continue
        if part != "solve" and item["id"].startswith("e") != (part == "screen2"):
            continue
        settings = phase1._nested_settings(point_to_settings(item["point"], point_spec(spec, item["point"])))
        settings["mesh_params"]["maxGlobalCells"] = MAX_GLOBAL_CELLS
        for bench in benches:
            entry = prb._entry(
                phase1, f"{PREFIXES[part]}{item['id']}_{bench}", "rel_s3", bench,
                f"relaxed rev-15 stage 3 {part} {item['id']} (current_nutk, decayControl)",
                [*ps7._base_overrides(phase1), copy.deepcopy(numerics), copy.deepcopy(settings)],
            )
            if part != "solve":
                entry["slurm"] = {"time": "04:00:00", "mem_per_cpu": "4G"}
            else:
                entry["n_procs"], entry["slurm"] = _solve_resources(selection["screen_cells"][item["id"]])
                entry["mesh_only"] = False
                entry["end_time"] = ps7.END_TIME
                entry["monitor"] = dict(ps7.STEP8_MONITOR_SETTINGS)
            specs.append(entry)
    return specs


def expected_snappy(entry: dict[str, Any]) -> dict[str, str]:
    """snappyHexMeshDict values that this entry's settings must produce."""
    mesh = prb._effective_expected(entry["overrides"])["mesh_params"]
    layers = prb._effective_expected(entry["overrides"])["layers"]
    low, high = mesh["surface_level"]
    return {
        "surface": f"{low} {high}", "nearWakeBox": str(mesh["near_wake_level"]),
        "farWakeBox": str(mesh["far_wake_level"]), "edge": str(mesh["edge_level"]),
        "shells": " ".join(str(level) for _, level in mesh["distance_shells"]),
        "nCellsBetweenLevels": str(mesh["nCellsBetweenLevels"]), "maxGlobalCells": str(MAX_GLOBAL_CELLS),
        "nSurfaceLayers": str(layers["n_layers"]), "expansionRatio": f"{layers['expansion_ratio']:g}",
    }


def read_snappy(text: str) -> dict[str, str]:
    def find(pattern: str) -> str:
        match = re.search(pattern, text)
        return match.group(1) if match else "missing"

    shells = re.search(r"mode distance; levels \((.*?)\);", text)
    ratio = find(r"expansionRatio\s+([\d.]+);")
    return {
        "surface": find(r"\{ level \((\d+ \d+)\)"),
        "nearWakeBox": find(r"nearWakeBox\s*\{ mode inside; levels \(\(1e15 (\d+)\)\)"),
        "farWakeBox": find(r"farWakeBox\s*\{ mode inside; levels \(\(1e15 (\d+)\)\)"),
        "edge": find(r"\.eMesh\"; level (\d+);"),
        "shells": " ".join(re.findall(r"\([\d.e-]+ (\d+)\)", shells.group(1))) if shells else "missing",
        "nCellsBetweenLevels": find(r"nCellsBetweenLevels\s+(\d+);"),
        "maxGlobalCells": find(r"maxGlobalCells\s+(\d+);"),
        "nSurfaceLayers": find(r"nSurfaceLayers\s+(\d+);"),
        "expansionRatio": f"{float(ratio):g}" if ratio != "missing" else ratio,
    }


def verify_case(entry: dict[str, Any], case_dir: Path) -> list[str]:
    name = entry["name"]
    if not (case_dir / "run.sh").is_file() or not (case_dir / "case_config.json").is_file():
        return [f"{name}: missing run.sh or case_config.json"]
    problems = []
    run_sh = (case_dir / "run.sh").read_text(encoding="utf-8")
    slurm = entry["slurm"]
    replaced = {"--ntasks=16": f"--ntasks={entry['n_procs']}",
                "--mem-per-cpu=2G": f"--mem-per-cpu={slurm['mem_per_cpu']}",
                "--time=04:00:00": f"--time={slurm['time']}"}
    for needle in (*prb.HEADER_REQUIRED, f"#SBATCH --job-name={name}"):
        for old, new in replaced.items():
            needle = needle.replace(old, new)
        if needle not in run_sh:
            problems.append(f"{name}: run.sh missing {needle!r}")
    wanted = expected_snappy(entry)
    found = read_snappy((case_dir / "system" / "snappyHexMeshDict").read_text(encoding="utf-8"))
    problems += [f"{name}: snappyHexMeshDict {k}={found[k]!r} expected {v!r}"
                 for k, v in wanted.items() if found[k] != v]
    cfg = json.loads((case_dir / "case_config.json").read_text(encoding="utf-8"))
    expected = prb._effective_expected(entry["overrides"])
    for section, key in (("layers", "y_plus_target"), ("layers", "featureAngle"), ("layers", "min_thickness_ratio"),
                         ("layers", "nLayerIter"), ("snap", "nSolveIter"), ("snap", "nFeatureSnapIter")):
        if cfg[section].get(key) != expected[section][key]:
            problems.append(f"{name}: {section}.{key}={cfg[section].get(key)!r} expected {expected[section][key]!r}")
    if cfg["mesh_quality"].get("minFaceWeight") != 0.05 or cfg["mesh_params"].get("auto_gap") is not True:
        problems.append(f"{name}: minFaceWeight or auto_gap differs")
    steps = 1 if entry["mesh_only"] else entry["end_time"]
    if cfg["solver"].get("end_time") != steps:
        problems.append(f"{name}: solver.end_time != {steps}")
    if not entry["mesh_only"]:
        problems += ps7._check_dict_files(case_dir, name, expected)
        problems += [f"{name}: monitor.{k} differs" for k, v in entry["monitor"].items() if cfg["monitor"].get(k) != v]
    turbulence = (case_dir / "constant" / "turbulenceProperties").read_text(encoding="utf-8")
    if ps7._decay_block(case_dir) not in turbulence:
        problems.append(f"{name}: turbulenceProperties lacks the decayControl block")
    return problems


def cmd_generate(args: argparse.Namespace, specs: list[dict[str, Any]]) -> int:
    from benchmarks.run_benchmark import generate_benchmark_case

    specs = [s for s in specs if args.benchmark in (None, s["benchmark"])]
    phase1 = prb._load_phase1(args.repo)
    inputs = phase1.load_phase1_inputs()
    profile = json.loads(args.profile.read_text(encoding="utf-8"))["slurm"]
    args.cases_root.mkdir(parents=True, exist_ok=True)
    project = Path(tempfile.mkdtemp(prefix="rf_product_project_"))
    try:
        (project / "configs").mkdir()
        raw = json.loads((args.repo / "configs" / "config.json").read_text(encoding="utf-8"))
        keys = ("qos", "partition", "exclude", "openfoam_module", "openfoam_source")
        raw["slurm"] = {**(raw.get("slurm") or {}), **{k: profile[k] for k in keys if profile.get(k)}}
        ps7._write_lf(project / "configs" / "config.json", json.dumps(raw, indent=2) + "\n")
        for index, entry in enumerate(specs, 1):
            print(f"[{index}/{len(specs)}] generate {entry['name']}", flush=True)
            case_dir = args.cases_root / entry["name"]
            generate_benchmark_case(entry["benchmark"], project_dir=project, case_dir=case_dir,
                                    n_procs=entry["n_procs"], config_overrides=phase1.case_config_layers(entry, inputs))
            ps7.add_decay_control(case_dir)
    finally:
        shutil.rmtree(project, ignore_errors=True)
    print(f"done: generated {len(specs)} cases in {args.cases_root}")
    return 0


def cmd_verify(args: argparse.Namespace, specs: list[dict[str, Any]]) -> int:
    names = {s["name"] for s in specs}
    dirs = {p.name for p in args.cases_root.iterdir() if p.is_dir()}
    problems = [f"directories differ from the manifest: {sorted(names ^ dirs)[:5]}"] if names != dirs else []
    texts: dict[str, str] = {}
    for entry in specs:
        problems += verify_case(entry, args.cases_root / entry["name"])
        path = args.cases_root / entry["name"] / "system" / "snappyHexMeshDict"
        text = path.read_text(encoding="utf-8") if path.is_file() else entry["name"]
        if text in texts:
            problems.append(f"{entry['name']}: same snappyHexMeshDict as {texts[text]}")
        texts[text] = entry["name"]
    print(f"checked {len(names)} cases against {len(dirs)} directories")
    for item in problems[:80]:
        print(" -", item)
    print(f"FAILED: {len(problems)} problem(s)" if problems else f"OK: all {args.part} cases match the design")
    return int(bool(problems))


def cmd_evaluate(args: argparse.Namespace, specs: list[dict[str, Any]]) -> int:
    from benchmarks.run_benchmark import evaluate_benchmark

    report = prb._load_phase1(args.repo).evaluate_step(specs, args.cases_root)
    for row in report["rows"]:
        if (row.get("run") or {}).get("cd") is not None:
            score = evaluate_benchmark(row["benchmark"], args.cases_root / row["name"])
            row["score"] = {key: score[key] for key in ("force_basis", "cd_sim", "cl_sim", "cd_ok", "cl_ok")}
    ps7._write_lf(args.out, json.dumps(report, indent=2) + "\n")
    print(f"wrote {args.out}: { {k: v for k, v in report['summary'].items() if k != 'failed_cases'} }")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    for name in ("design", "extend", "generate", "verify", "evaluate", "select"):
        p = sub.add_parser(name)
        p.add_argument("--repo", type=Path, required=True)
        p.add_argument("--design", type=Path, required=True)
        if name in ("generate", "verify", "evaluate"):
            p.add_argument("--part", choices=("screen", "screen2", "solve"), required=True)
            p.add_argument("--cases-root", type=Path, required=True)
        if name == "generate":
            p.add_argument("--profile", type=Path, required=True)
            p.add_argument("--benchmark", choices=GEOMETRIES, help="only this geometry, to generate in parallel")
        if name == "evaluate":
            p.add_argument("--out", type=Path, required=True)
        if name == "select":
            p.add_argument("--screen-json", type=Path, nargs="+", required=True)
    args = parser.parse_args(argv)
    args.repo = args.repo.resolve()
    phase1 = prb._load_phase1(args.repo)
    from benchmarks import preset_space

    if args.cmd == "design":
        facts = {bench: preset_space.benchmark_facts(bench) for bench in GEOMETRIES}
        design = build_design(facts, phase1.load_phase1_inputs()["spec"])
        ps7._write_lf(args.design, json.dumps(design, indent=1) + "\n")
        print(f"wrote {args.design}: {len(design['points'])} of {design['feasible']} feasible points")
        return 0
    design = json.loads(args.design.read_text(encoding="utf-8"))
    if args.cmd == "extend":
        design = extend_design(design, phase1.load_phase1_inputs()["spec"])
        ps7._write_lf(args.design, json.dumps(design, indent=1) + "\n")
        print(f"wrote {args.design}: {len(design['points'])} points, feasible {design['screen2']['feasible']}")
        return 0
    if args.cmd == "select":
        screen = {"rows": [r for f in args.screen_json for r in json.loads(f.read_text(encoding="utf-8"))["rows"]]}
        design["selection"] = select_points(design, screen, preset_space)
        ps7._write_lf(args.design, json.dumps(design, indent=1) + "\n")
        print(json.dumps(design["selection"], indent=1))
        return 0 if design["selection"]["enough"] else 1
    return {"generate": cmd_generate, "verify": cmd_verify, "evaluate": cmd_evaluate}[args.cmd](
        args, build_specs(args.repo, design, args.part))


if __name__ == "__main__":
    raise SystemExit(main())
