#!/usr/bin/env python3
"""Relaxed rev-15 Stage 1 batch: Step 7 (schemes x wall function) and Step 8 (broad robustness).

Builds on shipped v1.12.0 defaults (fa60_mtr1 + product budgets 300/20/20, 15/75) at point-A
resolution with ``field_outputs.inlet_probe = True``, 16 cores per job, ``end_time = 2000`` and
convergence monitor active (min_iters 500, window 200, threshold 0.005).

Parts:
  step7 - 20 solves: 4 arms (current/tutorial schemes x nutUSpalding/nutk) x 5 core geometries.
  step8 -  6 solves: 1 chosen arm x remaining 6 decision geometries.

Usage:
  product_step7_batch.py specs     --repo REPO [--part step7|step8] [--arm ARM] --out FILE
  product_step7_batch.py generate  --repo REPO --profile PROFILE [--part ...] [--arm ...] --cases-root DIR
  product_step7_batch.py verify    --repo REPO [--part ...] [--arm ...] --cases-root DIR
  product_step7_batch.py evaluate  --repo REPO [--part ...] [--arm ...] --cases-root DIR --out FILE
  product_step7_batch.py summarize --repo REPO --eval-json FILE
"""

from __future__ import annotations

import argparse
import copy
import json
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
SHIPPED_LAYERS = {"featureAngle": 60, "min_thickness_ratio": 1.0}
END_TIME = 2000
MONITOR_SETTINGS: dict[str, Any] = {
    "min_iters": 500,
    "window": 200,
    "threshold": 0.005,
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
        if arm not in arms:
            raise ValueError(f"unknown arm {arm!r}; expected one of {sorted(arms)}")
        selected_arms = [arm]
        geometries = STEP8_GEOMETRIES
        prefix = STEP8_PREFIX
        step_label = "rel_s8"
        purpose_prefix = "relaxed rev-15 step 8"
    else:
        raise ValueError(f"unknown part {part!r}; expected 'step7' or 'step8'")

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
            entry["monitor"] = dict(MONITOR_SETTINGS)
            specs.append(entry)
    return specs


def manifest_document(repo: Path, part: str = "step7", arm: str = "current_spalding") -> dict[str, Any]:
    phase1 = prb._load_phase1(repo)
    arms = _arms(phase1)
    specs = _specs(repo, part=part, arm=arm)
    geometries = STEP7_GEOMETRIES if part == "step7" else STEP8_GEOMETRIES
    used_arms = arms if part == "step7" else {arm: arms[arm]}
    return {
        "name": f"relaxed_rev15_{part}_2026-12-21",
        "date": "2026-12-21",
        "part": part,
        "budgets": prb.PRODUCT_BUDGETS,
        "shipped_layers": dict(SHIPPED_LAYERS),
        "end_time": END_TIME,
        "monitor": dict(MONITOR_SETTINGS),
        "note": (
            f"Relaxed rev-15 Stage 1 ({part}) on shipped v1.12.0 defaults (fa60_mtr1 + "
            f"product budgets), point-A stack, end_time={END_TIME}, inlet_probe=True."
        ),
        "geometries": list(geometries),
        "alternatives": used_arms,
        "cases": specs,
    }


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
    for needle in prb.HEADER_REQUIRED:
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
    for key, val in MONITOR_SETTINGS.items():
        if cfg.get("monitor", {}).get(key) != val:
            problems.append(f"{name}: monitor.{key}={cfg.get('monitor', {}).get(key)!r} expected {val!r}")
    if cfg.get("parallel", {}).get("n_procs") != 16:
        problems.append(f"{name}: parallel.n_procs != 16")
    if cfg.get("mesh_quality", {}).get("minFaceWeight") != 0.05:
        problems.append(f"{name}: minFaceWeight != 0.05")
    if cfg.get("mesh_params", {}).get("auto_gap") is not True:
        problems.append(f"{name}: auto_gap not true")
    if cfg.get("mesh_params", {}).get("surface_level") != [3, 4]:
        problems.append(f"{name}: surface_level != [3, 4]")
    if cfg.get("layers", {}).get("n_layers") != 8 or cfg.get("layers", {}).get("expansion_ratio") != 1.15:
        problems.append(f"{name}: point-A stack differs")

    expected = prb._effective_expected(entry["overrides"])
    for dotted, value in prb._flatten(expected).items():
        section, key = dotted.split(".", 1)
        if section == "mesh_params" and key == "auto_gap_extra_level":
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
    args.out.parent.mkdir(parents=True, exist_ok=True)
    _write_lf(args.out, json.dumps(report, indent=2) + "\n")
    summary = dict(report["summary"])
    summary.pop("failed_cases", None)
    print(f"wrote {args.out}: {json.dumps(summary)}")
    return 0


def _arm_from_name(name: str, bench: str) -> str:
    for prefix in (STEP7_PREFIX, STEP8_PREFIX):
        if name.startswith(prefix) and name.endswith(f"_{bench}"):
            return name[len(prefix) : -(len(bench) + 1)]
    return name


def _load_ref(repo: Path, bench: str) -> dict[str, Any]:
    ref_path = repo / "benchmarks" / bench / "reference.json"
    if not ref_path.is_file():
        return {}
    return json.loads(ref_path.read_text(encoding="utf-8")).get("reference") or {}


def format_summary_table(repo: Path, report: dict[str, Any]) -> str:
    """Format a Markdown comparison table for an evaluated Stage 1 report."""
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

        cd = run.get("cd")
        ref_cd = ref.get("cd")
        if cd is not None and ref_cd:
            cd_str = f"{cd:.4f} ({100.0 * (cd - ref_cd) / ref_cd:+.1f}%)"
        elif cd is not None:
            cd_str = f"{cd:.4f}"
        else:
            cd_str = "n/a"

        cl = run.get("cl")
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
        p.add_argument("--part", choices=("step7", "step8"), default="step7")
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
