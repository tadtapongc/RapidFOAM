#!/usr/bin/env python3
"""Product-focused research batches for RapidFOAM mesh settings (2026-12-19).

Two batches, both mesh-only at the current product budgets:
  autogap     - 24 runs, auto_gap extra level on vs off, all 12 geometries.
  layer_screen - 90 runs, baseline + 17 one-setting alternatives on 5 hard geometries.

Usage:
  product_research_batch.py specs --repo REPO --batch autogap|layer_screen --out FILE
  product_research_batch.py generate --repo REPO --profile PROFILE --batch ... --cases-root DIR
  product_research_batch.py verify --repo REPO --batch ... --cases-root DIR
  product_research_batch.py evaluate --repo REPO --batch ... --cases-root DIR --out FILE
"""

from __future__ import annotations

import argparse
import copy
import json
import shutil
import sys
import tempfile
from pathlib import Path


def _write_lf(path, text):
    with Path(path).open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
from typing import Any, Mapping

PRODUCT_BUDGETS: dict[str, Any] = {
    "snap": {"nSolveIter": 300, "nFeatureSnapIter": 20, "nRelaxIter": 20},
    "layers": {"nRelaxIter": 15, "nLayerIter": 75},
}
LAYER_GEOMETRIES = (
    "ahmed_25deg",
    "tyrrell026_ground_h0112",
    "windsor_squareback_nw",
    "zerihan_double_datum_h0395",
    "ev_car",
)
FOLLOWUP_GEOMETRIES = (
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
    "ev_car",
)
HEADER_REQUIRED = (
    "#SBATCH --qos=cu_hpc",
    "#SBATCH --partition=cpu",
    "#SBATCH --exclude=cpu-dx360m4-[01-02]",
    "#SBATCH --nodes=1",
    "#SBATCH --ntasks=16",
    "#SBATCH --cpus-per-task=1",
    "#SBATCH --mem-per-cpu=2G",
    "#SBATCH --time=04:00:00",
    "module load GCC/11.3.0",
    "module load OpenMPI/4.1.4-GCC-11.3.0",
    "source /work/project/escience/Rapidamente/software/OpenFOAM-v2606/etc/bashrc",
)


def _deep_merge(base: Mapping[str, Any], extra: Mapping[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(dict(base))
    for key, value in extra.items():
        if isinstance(value, Mapping) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = copy.deepcopy(value)
    return out


def _flatten(data: Mapping[str, Any], prefix: str = "") -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in data.items():
        dotted = f"{prefix}.{key}" if prefix else str(key)
        if isinstance(value, Mapping):
            out.update(_flatten(value, dotted))
        else:
            out[dotted] = value
    return out


def _load_phase1(repo: Path):
    repo = repo.resolve()
    for path in (repo / "src", repo):
        if str(path) not in sys.path:
            sys.path.insert(0, str(path))
    from benchmarks import phase1
    return phase1


def _entry(phase1, name: str, step: str, bench: str, purpose: str,
           overrides: list[dict[str, Any]]) -> dict[str, Any]:
    return phase1._entry(
        name, step, bench, "A", purpose=purpose, overrides=overrides,
        n_procs=16, mesh_only=True,
    )


def autogap_specs(repo: Path) -> list[dict[str, Any]]:
    phase1 = _load_phase1(repo)
    inputs = phase1.load_phase1_inputs()
    specs = phase1.step2_specs(inputs, step2a_budgets=PRODUCT_BUDGETS)
    out = [s for s in specs if s["step"] == "2b"]
    if len(out) != 24:
        raise RuntimeError(f"expected 24 auto-gap specs, got {len(out)}")
    return out


def _layer_alternatives(repo: Path) -> dict[str, dict[str, Any]]:
    phase1 = _load_phase1(repo)
    design = json.loads(
        (repo / "benchmarks/sensitivity/spaces/phase1_step3_design.json").read_text(encoding="utf-8")
    )
    current = _deep_merge(phase1.ANCHORS["rapidfoam"], PRODUCT_BUDGETS)
    current_flat = _flatten(current)
    alternatives: dict[str, dict[str, Any]] = {}
    for factor, levels in design["factor_levels"].items():
        low, high = levels["low"], levels["high"]
        low_flat, high_flat = _flatten(low), _flatten(high)
        low_matches = all(current_flat.get(k) == v for k, v in low_flat.items())
        high_matches = all(current_flat.get(k) == v for k, v in high_flat.items())
        if low_matches and not high_matches:
            alt = high
        elif high_matches and not low_matches:
            alt = low
        else:
            raise RuntimeError(
                f"cannot pick alternate for {factor}: low_matches={low_matches} high_matches={high_matches}"
            )
        alternatives[factor] = copy.deepcopy(alt)
    # Extra product candidate supported by the earlier endplate evidence.
    alternatives["nSmoothThickness_5"] = {"layers": {"nSmoothThickness": 5}}
    return alternatives


def layer_screen_specs(repo: Path) -> list[dict[str, Any]]:
    phase1 = _load_phase1(repo)
    base = [copy.deepcopy(phase1.ANCHORS["rapidfoam"]), copy.deepcopy(PRODUCT_BUDGETS)]
    alternatives = _layer_alternatives(repo)
    specs: list[dict[str, Any]] = []
    for bench in LAYER_GEOMETRIES:
        specs.append(_entry(
            phase1, f"p1_prod_layer_base_{bench}", "prod_layer", bench,
            "product layer screen baseline", copy.deepcopy(base),
        ))
    for label, alt in alternatives.items():
        for bench in LAYER_GEOMETRIES:
            specs.append(_entry(
                phase1, f"p1_prod_layer_{label}_{bench}", "prod_layer", bench,
                f"product layer screen {label}", [*copy.deepcopy(base), copy.deepcopy(alt)],
            ))
    if len(specs) != 90:
        raise RuntimeError(f"expected 90 layer-screen specs, got {len(specs)}")
    return specs


def _followup_alternatives() -> dict[str, dict[str, Any]]:
    fa60 = {"layers": {"featureAngle": 60}}
    pair30 = {"mesh_params": {"resolveFeatureAngle": 30},
              "feature_extract": {"includedAngle": 150}}
    mtr1 = {"layers": {"min_thickness_ratio": 1.0}}
    dei0 = {"layers": {"detectExtrusionIsland": False}}
    alternatives: dict[str, dict[str, Any]] = {
        "featureAngle60": fa60,
        "feature_angle_pair30_150": pair30,
        "min_thickness_ratio1": mtr1,
        "detectExtrusionIsland_false": dei0,
    }
    alternatives["fa60_pair30"] = _deep_merge(fa60, pair30)
    alternatives["fa60_mtr1"] = _deep_merge(fa60, mtr1)
    alternatives["fa60_dei0"] = _deep_merge(fa60, dei0)
    alternatives["fa60_pair30_mtr1"] = _deep_merge(_deep_merge(fa60, pair30), mtr1)
    alternatives["all_four"] = _deep_merge(
        _deep_merge(_deep_merge(fa60, pair30), mtr1), dei0
    )
    return alternatives


def followup_specs(repo: Path) -> list[dict[str, Any]]:
    phase1 = _load_phase1(repo)
    base = [copy.deepcopy(phase1.ANCHORS["rapidfoam"]), copy.deepcopy(PRODUCT_BUDGETS)]
    alternatives = _followup_alternatives()
    specs: list[dict[str, Any]] = []
    for bench in FOLLOWUP_GEOMETRIES:
        specs.append(_entry(
            phase1, f"p1_prod_follow_base_{bench}", "prod_follow", bench,
            "product follow-up baseline", copy.deepcopy(base),
        ))
    for label, alt in alternatives.items():
        for bench in FOLLOWUP_GEOMETRIES:
            specs.append(_entry(
                phase1, f"p1_prod_follow_{label}_{bench}", "prod_follow", bench,
                f"product follow-up {label}", [*copy.deepcopy(base), copy.deepcopy(alt)],
            ))
    if len(specs) != 110:
        raise RuntimeError(f"expected 110 follow-up specs, got {len(specs)}")
    return specs


def build_specs(repo: Path, batch: str) -> list[dict[str, Any]]:
    if batch == "autogap":
        return autogap_specs(repo)
    if batch == "layer_screen":
        return layer_screen_specs(repo)
    if batch == "followup":
        return followup_specs(repo)
    raise ValueError(f"unknown batch {batch!r}")


def manifest_document(repo: Path, batch: str) -> dict[str, Any]:
    specs = build_specs(repo, batch)
    doc: dict[str, Any] = {
        "name": f"product_research_{batch}_2026-12-19",
        "date": "2026-12-19",
        "budgets": PRODUCT_BUDGETS,
        "note": (
            "Product-focused research batch at the current product defaults "
            "(snap 300/20/20, layers nRelaxIter 15 / nLayerIter 75). Mesh-only."
        ),
        "cases": specs,
    }
    if batch == "layer_screen":
        doc["geometries"] = list(LAYER_GEOMETRIES)
        doc["alternatives"] = _layer_alternatives(repo)
    elif batch == "followup":
        doc["name"] = "product_research_followup_2026-12-20"
        doc["date"] = "2026-12-20"
        doc["geometries"] = list(FOLLOWUP_GEOMETRIES)
        doc["alternatives"] = _followup_alternatives()
    return doc


def cmd_specs(args: argparse.Namespace) -> int:
    doc = manifest_document(args.repo, args.batch)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    _write_lf(args.out, json.dumps(doc, indent=2) + "\n")
    print(f"wrote {args.out}: {len(doc['cases'])} cases")
    if args.batch in ("layer_screen", "followup"):
        for label in doc["alternatives"]:
            print("  alternative:", label, json.dumps(doc["alternatives"][label], sort_keys=True))
    return 0


def cmd_generate(args: argparse.Namespace) -> int:
    repo = args.repo.resolve()
    phase1 = _load_phase1(repo)
    inputs = phase1.load_phase1_inputs()
    profile = json.loads(args.profile.read_text(encoding="utf-8"))
    pslurm = profile["slurm"]
    doc = manifest_document(repo, args.batch)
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


def _effective_expected(base: list[dict[str, Any]], extra: dict[str, Any] | None = None) -> dict[str, Any]:
    merged: dict[str, Any] = {}
    for item in [*base, *( [extra] if extra else [])]:
        merged = _deep_merge(merged, item)
    return merged


def cmd_verify(args: argparse.Namespace) -> int:
    repo = args.repo.resolve()
    doc = manifest_document(repo, args.batch)
    specs = doc["cases"]
    names = [s["name"] for s in specs]
    cases_root = args.cases_root
    dirs = sorted(p.name for p in cases_root.iterdir() if p.is_dir()) if cases_root.is_dir() else []
    problems: list[str] = []
    if len(dirs) != len(names):
        problems.append(f"directory count {len(dirs)} != manifest {len(names)}")
    if set(dirs) != set(names):
        problems.append(f"dir mismatch missing={sorted(set(names)-set(dirs))[:5]} extra={sorted(set(dirs)-set(names))[:5]}")
    for entry in specs:
        name = entry["name"]
        case_dir = cases_root / name
        run_sh = case_dir / "run.sh"
        cfg_path = case_dir / "case_config.json"
        if not run_sh.is_file() or not cfg_path.is_file():
            problems.append(f"{name}: missing run.sh or case_config.json")
            continue
        text = run_sh.read_text(encoding="utf-8")
        for needle in HEADER_REQUIRED:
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
        expected = _effective_expected(entry["overrides"])
        for dotted, value in _flatten(expected).items():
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
    print(f"OK: all {args.batch} cases match manifest names, headers and config expectations")
    return 0


def cmd_evaluate(args: argparse.Namespace) -> int:
    repo = args.repo.resolve()
    phase1 = _load_phase1(repo)
    doc = manifest_document(repo, args.batch)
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
    specs = sub.add_parser("specs")
    specs.add_argument("--repo", type=Path, required=True)
    specs.add_argument("--batch", choices=("autogap", "layer_screen", "followup"), required=True)
    specs.add_argument("--out", type=Path, required=True)
    specs.set_defaults(func=cmd_specs)
    generate = sub.add_parser("generate")
    generate.add_argument("--repo", type=Path, required=True)
    generate.add_argument("--profile", type=Path, required=True)
    generate.add_argument("--batch", choices=("autogap", "layer_screen", "followup"), required=True)
    generate.add_argument("--cases-root", type=Path, required=True)
    generate.set_defaults(func=cmd_generate)
    verify = sub.add_parser("verify")
    verify.add_argument("--repo", type=Path, required=True)
    verify.add_argument("--batch", choices=("autogap", "layer_screen", "followup"), required=True)
    verify.add_argument("--cases-root", type=Path, required=True)
    verify.set_defaults(func=cmd_verify)
    evaluate = sub.add_parser("evaluate")
    evaluate.add_argument("--repo", type=Path, required=True)
    evaluate.add_argument("--batch", choices=("autogap", "layer_screen", "followup"), required=True)
    evaluate.add_argument("--cases-root", type=Path, required=True)
    evaluate.add_argument("--out", type=Path, required=True)
    evaluate.set_defaults(func=cmd_evaluate)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
