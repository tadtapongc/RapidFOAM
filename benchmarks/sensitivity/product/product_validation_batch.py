#!/usr/bin/env python3
"""Product validation batch (2026-12-20): generalization + missing-combination tests.

Arms (on top of the same product budgets used by the follow-up batch):
  base             - rapidfoam anchor + product budgets (old defaults 170 / 0.35)
  fa60_mtr1        - + layers.featureAngle 60, layers.min_thickness_ratio 1.0
  fa60_mtr1_dei0   - + layers.detectExtrusionIsland false

Cases:
  - held-back geometries (not in the 11 decision geometries): base, fa60_mtr1 and
    fa60_mtr1_dei0 at point-A resolution.
  - the 11 decision geometries: fa60_mtr1_dei0 (the untested combination that may clear
    the residual tyrrell026_freestream illegal face).

Usage mirrors product_research_batch.py with --batch validation.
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


def _write_lf(path, text):
    with Path(path).open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import product_research_batch as prb  # noqa: E402

PREFIX = "p1_prod_valid_"
HELD_BACK_GEOMETRIES = (
    "tyrrell026_ground_h0224",
    "tyrrell026_ground_h0448",
    "windsor_squareback_ww",
    "naca0012_wing_a8",
    "naca4412_ground_h015",
    "drivaer_notchback",
)
HELD_BACK_CASE_OVERRIDES: dict[str, dict[str, Any]] = {
    "tyrrell026_ground_h0224": {"mesh_params": {"ground_gap": {"parts": ["wing"]}}},
    "tyrrell026_ground_h0448": {"mesh_params": {"ground_gap": {"parts": ["wing"]}}},
    "windsor_squareback_ww": {"mesh_params": {"ground_gap": {"parts": ["windsor_ww_body"]}}},
    "naca0012_wing_a8": {},
    "naca4412_ground_h015": {"mesh_params": {"ground_gap": {"parts": ["wing", "endplate"]}}},
    "drivaer_notchback": {
        "mesh_params": {"grading": "core", "grading_ratio": 8.0,
                        "ground_gap": {"parts": ["drivaer_body"]}}
    },
}


def _arms() -> dict[str, dict[str, Any]]:
    return {
        "base": {},
        "fa60_mtr1": {"layers": {"featureAngle": 60, "min_thickness_ratio": 1.0}},
        "fa60_mtr1_dei0": {
            "layers": {"featureAngle": 60, "min_thickness_ratio": 1.0,
                       "detectExtrusionIsland": False}
        },
    }


def _base_overrides(repo: Path) -> list[dict[str, Any]]:
    phase1 = prb._load_phase1(repo)
    return [copy.deepcopy(phase1.ANCHORS["rapidfoam"]), copy.deepcopy(prb.PRODUCT_BUDGETS)]


def _specs(repo: Path) -> list[dict[str, Any]]:
    phase1 = prb._load_phase1(repo)
    base = _base_overrides(repo)
    arms = _arms()
    specs: list[dict[str, Any]] = []
    for bench in HELD_BACK_GEOMETRIES:
        for arm, extra in arms.items():
            overrides = [*copy.deepcopy(base)]
            if extra:
                overrides.append(copy.deepcopy(extra))
            specs.append(prb._entry(
                phase1, f"{PREFIX}{arm}_{bench}", "prod_valid", bench,
                f"product validation {arm} (held-back)", overrides,
            ))
    for bench in prb.FOLLOWUP_GEOMETRIES:
        specs.append(prb._entry(
            phase1, f"{PREFIX}fa60_mtr1_dei0_{bench}", "prod_valid", bench,
            "product validation fa60_mtr1_dei0 (follow-up geometry)",
            [*copy.deepcopy(base), copy.deepcopy(arms["fa60_mtr1_dei0"])],
        ))
    return specs


def _inputs_with_held_back(repo: Path) -> dict[str, Any]:
    phase1 = prb._load_phase1(repo)
    inputs = phase1.load_phase1_inputs()
    cases = list(inputs["study"]["cases"])
    known = {c["benchmark"] for c in cases}
    for bench in HELD_BACK_GEOMETRIES:
        if bench in known:
            continue
        cases.append({
            "benchmark": bench,
            "family": None,
            "n_procs": 16,
            "overrides": copy.deepcopy(HELD_BACK_CASE_OVERRIDES[bench]),
        })
    inputs["study"]["cases"] = cases
    return inputs


def manifest_document(repo: Path) -> dict[str, Any]:
    specs = _specs(repo)
    return {
        "name": "product_validation_2026-12-20",
        "date": "2026-12-20",
        "budgets": prb.PRODUCT_BUDGETS,
        "note": (
            "Product validation batch at current product budgets: held-back geometries "
            "base/fa60_mtr1/fa60_mtr1_dei0 + fa60_mtr1_dei0 on the 11 follow-up geometries. "
            "Mesh-only."
        ),
        "geometries": list(HELD_BACK_GEOMETRIES),
        "followup_geometries": list(prb.FOLLOWUP_GEOMETRIES),
        "alternatives": _arms(),
        "cases": specs,
    }


def cmd_generate(args: argparse.Namespace) -> int:
    repo = args.repo.resolve()
    phase1 = prb._load_phase1(repo)
    inputs = _inputs_with_held_back(repo)
    profile = json.loads(args.profile.read_text(encoding="utf-8"))
    pslurm = profile["slurm"]
    doc = manifest_document(repo)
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
        with (tmp_project / "configs" / "config.json").open("w", encoding="utf-8", newline="\n") as handle:
            handle.write(json.dumps(raw, indent=2) + "\n")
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
    doc = manifest_document(repo)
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
        name = entry["name"]
        case_dir = cases_root / name
        run_sh = case_dir / "run.sh"
        cfg_path = case_dir / "case_config.json"
        if not run_sh.is_file() or not cfg_path.is_file():
            problems.append(f"{name}: missing run.sh or case_config.json")
            continue
        text = run_sh.read_text(encoding="utf-8")
        for needle in prb.HEADER_REQUIRED:
            if needle not in text:
                problems.append(f"{name}: run.sh missing {needle!r}")
        if f"#SBATCH --job-name={name}" not in text:
            problems.append(f"{name}: job-name mismatch")
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        if cfg.get("solver", {}).get("end_time") != 1:
            problems.append(f"{name}: solver.end_time != 1")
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
        if cfg.get("snap", {}).get("nSolveIter") != 300:
            problems.append(f"{name}: snap.nSolveIter={cfg.get('snap', {}).get('nSolveIter')!r}")
        if cfg.get("snap", {}).get("nFeatureSnapIter") != 20:
            problems.append(f"{name}: snap.nFeatureSnapIter={cfg.get('snap', {}).get('nFeatureSnapIter')!r}")
        if cfg.get("snap", {}).get("nRelaxIter") != 20:
            problems.append(f"{name}: snap.nRelaxIter={cfg.get('snap', {}).get('nRelaxIter')!r}")
        if cfg.get("layers", {}).get("nRelaxIter") != 15:
            problems.append(f"{name}: layers.nRelaxIter={cfg.get('layers', {}).get('nRelaxIter')!r}")
        if cfg.get("layers", {}).get("nLayerIter") != 75:
            problems.append(f"{name}: layers.nLayerIter={cfg.get('layers', {}).get('nLayerIter')!r}")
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
            if isinstance(value, (int, float)) and not isinstance(value, bool) and isinstance(node, (int, float)) and not isinstance(node, bool):
                same = abs(float(node) - float(value)) <= 1e-12 * max(1.0, abs(float(value)))
            else:
                same = node == value
            if not same:
                problems.append(f"{name}: {dotted}={node!r} expected {value!r}")
    print(f"checked {len(names)} manifest cases against {len(dirs)} directories")
    if problems:
        print(f"FAILED: {len(problems)} problem(s)")
        for item in problems[:80]:
            print(" -", item)
        return 1
    print(f"OK: all validation cases match manifest names, headers and config expectations")
    return 0


def cmd_evaluate(args: argparse.Namespace) -> int:
    repo = args.repo.resolve()
    phase1 = prb._load_phase1(repo)
    doc = manifest_document(repo)
    report = phase1.evaluate_step(doc["cases"], args.cases_root)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    _write_lf(args.out, json.dumps(report, indent=2) + "\n")
    summary = dict(report["summary"])
    summary.pop("failed_cases", None)
    print(f"wrote {args.out}: {json.dumps(summary)}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="cmd", required=True)
    for name in ("specs", "generate", "verify", "evaluate"):
        p = sub.add_parser(name)
        p.add_argument("--repo", type=Path, required=True)
        if name in ("specs", "generate"):
            p.add_argument("--profile", type=Path, required=name == "generate")
        if name == "specs":
            p.add_argument("--out", type=Path, required=True)
        if name in ("generate", "verify", "evaluate"):
            p.add_argument("--cases-root", type=Path, required=True)
        if name == "evaluate":
            p.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.cmd == "specs":
        doc = manifest_document(args.repo)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        _write_lf(args.out, json.dumps(doc, indent=2) + "\n")
        print(f"wrote {args.out}: {len(doc['cases'])} cases")
        return 0
    if args.cmd == "generate":
        return cmd_generate(args)
    if args.cmd == "verify":
        return cmd_verify(args)
    return cmd_evaluate(args)


if __name__ == "__main__":
    raise SystemExit(main())
