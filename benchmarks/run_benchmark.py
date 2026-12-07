#!/usr/bin/env python3
"""RapidFOAM public validation benchmark runner.

Generates canonical benchmark cases from analytic STL generators (or local STLs),
evaluates finished OpenFOAM runs via ``rapidfoam.postproc.evaluate_case()``, and
compares simulated aerodynamic coefficients against published wind-tunnel data
in each benchmark's ``reference.json``.

Examples:
    python benchmarks/run_benchmark.py list
    python benchmarks/run_benchmark.py generate ahmed_35deg --fidelity standard
    python benchmarks/run_benchmark.py evaluate ahmed_35deg cases/bench_ahmed_35deg --record
"""

from __future__ import annotations

import argparse
import datetime
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
BENCHMARKS_DIR = Path(__file__).resolve().parent
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from rapidfoam.casegen.builder import build_case_from_dict
from rapidfoam.core.caseconfig import read_case_config  # noqa: E402
from rapidfoam.postproc.summary import evaluate_case


def discover_benchmarks(root: Path = BENCHMARKS_DIR) -> dict[str, Path]:
    """Return sorted ``{name: benchmark_dir}`` for all valid benchmark specs."""
    found: dict[str, Path] = {}
    for sub in sorted(root.iterdir()):
        if sub.is_dir() and (sub / "reference.json").is_file() and (sub / "config.json").is_file():
            found[sub.name] = sub
    return found


def load_benchmark_spec(name: str, root: Path = BENCHMARKS_DIR) -> tuple[dict[str, Any], dict[str, Any], Path]:
    """Load ``(reference, config, bench_dir)`` for benchmark ``name``."""
    benches = discover_benchmarks(root)
    if name not in benches:
        raise KeyError(f"Unknown benchmark {name!r}. Available: {sorted(benches)}")
    bench_dir = benches[name]
    ref = json.loads((bench_dir / "reference.json").read_text(encoding="utf-8"))
    cfg = json.loads((bench_dir / "config.json").read_text(encoding="utf-8"))
    return ref, cfg, bench_dir


def _build_stls_for_benchmark(ref: dict[str, Any], bench_dir: Path, stl_out_dir: Path) -> dict[str, Path]:
    gen = ref.get("generator")
    if isinstance(gen, dict) and gen.get("module") == "benchmarks.ahmed.generate_stl":
        from benchmarks.ahmed.generate_stl import generate_ahmed_stls

        return generate_ahmed_stls(
            stl_out_dir,
            slant_deg=float(gen["slant_deg"]),
            include_stilts=bool(gen.get("include_stilts", True)),
            half_stilts=bool(gen.get("half_stilts", True)),
        )
    if isinstance(gen, dict) and gen.get("module") == "benchmarks.wing.generate_stl":
        from benchmarks.wing.generate_stl import generate_wing_stls

        return generate_wing_stls(
            stl_out_dir,
            code=str(gen.get("code", "0012")),
            chord=float(gen.get("chord", 0.30)),
            half_span=float(gen.get("half_span", 0.90)),
            aoa_deg=float(gen.get("aoa_deg", 8.0)),
            ride_height=(
                float(gen["ride_height"]) if gen.get("ride_height") is not None else None
            ),
            inverted=bool(gen.get("inverted", True)),
            te_thickness=float(gen.get("te_thickness", 0.0015)),
            endplate=gen.get("endplate") if isinstance(gen.get("endplate"), dict) else None,
            elements=gen.get("elements") if isinstance(gen.get("elements"), list) else None,
        )
    geometry = ref.get("geometry")
    if isinstance(geometry, dict) and geometry.get("external"):
        # Geometry that cannot be stored in git: a prepare script writes the listed
        # files into the benchmark folder (where *.stl is git-ignored).
        files = [bench_dir / f for f in geometry.get("files", [])]
        missing = [f.name for f in files if not f.is_file()]
        if missing or not files:
            raise FileNotFoundError(
                f"{bench_dir.name}: external geometry not prepared (missing {', '.join(missing) or 'file list'}). "
                f"Run: python {geometry.get('prepare', 'the prepare script')}"
            )
        return {f.stem: f for f in files}
    # Fallback: use pre-existing STL files located inside the benchmark folder
    stls: dict[str, Path] = {}
    for p in sorted(bench_dir.glob("*.stl")) + sorted(bench_dir.glob("*.STL")):
        stls[p.stem] = p
    if not stls:
        raise FileNotFoundError(f"No generator or STL files found in {bench_dir}")
    return stls


def _default_slurm_from_project(project_dir: Path) -> dict[str, Any] | None:
    """Inherit the user's cluster SLURM settings from configs/config.json if present."""
    cfg_path = project_dir / "configs" / "config.json"
    if not cfg_path.is_file():
        return None
    try:
        raw = json.loads(cfg_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    slurm = raw.get("slurm") if isinstance(raw, dict) else None
    if not isinstance(slurm, dict):
        return None
    return {k: v for k, v in slurm.items() if not k.startswith("_")}


def merge_config(base: dict[str, Any], overrides: dict[str, Any]) -> dict[str, Any]:
    """Return ``base`` with ``overrides`` merged in, recursively.

    Nested objects merge key by key; any other value replaces the base value; a
    ``None`` value deletes the key, so a variant can drop a benchmark setting and
    fall back to the preset or default. Neither input is modified.
    """
    merged = json.loads(json.dumps(base))
    for key, value in overrides.items():
        if value is None:
            merged.pop(key, None)
        elif isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = merge_config(merged[key], value)
        elif isinstance(value, dict):
            merged[key] = merge_config({}, value)
        else:
            merged[key] = json.loads(json.dumps(value))
    return merged


def generate_benchmark_case(
    name: str,
    *,
    project_dir: Path = REPO_ROOT,
    case_dir: Path | None = None,
    fidelity: str | None = None,
    n_procs: int | None = None,
    dry_run: bool = False,
    root: Path = BENCHMARKS_DIR,
    reporter=None,
    config_overrides: dict[str, Any] | list[dict[str, Any]] | None = None,
) -> Path | None:
    """Generate a ready-to-run OpenFOAM case for benchmark ``name``.

    ``config_overrides`` (see :func:`merge_config`) changes the benchmark's config
    for a sensitivity variant; the geometry and reference are unchanged. A list is
    merged in order, so a later entry can set a key an earlier one deleted.
    """
    ref, cfg, bench_dir = load_benchmark_spec(name, root=root)
    layers = config_overrides if isinstance(config_overrides, list) else [config_overrides]
    for overrides in layers:
        if overrides:
            cfg = merge_config(cfg, overrides)
    # Cluster settings (modules, OpenFOAM env, excluded nodes) come from the
    # project config; a benchmark's own slurm keys (e.g. a longer walltime)
    # override them key by key instead of replacing the whole block.
    project_slurm = _default_slurm_from_project(project_dir)
    if project_slurm:
        bench_slurm = cfg.get("slurm") if isinstance(cfg.get("slurm"), dict) else {}
        cfg["slurm"] = {**project_slurm, **bench_slurm}
    if fidelity is not None:
        cfg["fidelity"] = fidelity
    if n_procs is not None:
        cfg.setdefault("parallel", {})["n_procs"] = int(n_procs)

    with tempfile.TemporaryDirectory(prefix=f"rapidfoam_bench_{name}_") as tmp:
        stl_paths = _build_stls_for_benchmark(ref, bench_dir, Path(tmp))
        return build_case_from_dict(
            cfg,
            project_dir=project_dir,
            stl_paths=stl_paths,
            case_dir=case_dir,
            dry_run=dry_run,
            reporter=reporter,
        )


def _git_sha() -> str | None:
    try:
        out = subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=REPO_ROOT,
            stderr=subprocess.DEVNULL,
            text=True,
        ).strip()
        return out or None
    except Exception:
        return None


def _check_case_matches_conditions(name: str, case_dir: str | Path, cond: dict[str, Any]) -> None:
    """Refuse to score a case that ran at a different speed or viscosity than the reference.

    Coefficients are formed with the reference's dynamic pressure, so a case run at
    another speed (for example one generated before the benchmark's conditions changed)
    would otherwise be mis-scored silently.
    """
    case_cfg = read_case_config(case_dir=case_dir)
    checks = (
        ("velocity", case_cfg.get("flow", {}).get("velocity"), cond.get("velocity_m_s"), "m/s"),
        ("viscosity", case_cfg.get("fluid", {}).get("nu"), cond.get("nu_m2_s"), "m2/s"),
    )
    for label, ran, expected, unit in checks:
        if ran is None or expected is None:
            continue
        if abs(float(ran) - float(expected)) > 1e-6 * max(abs(float(expected)), 1e-12):
            raise ValueError(
                f"{name}: the case in {case_dir} ran with {label} {float(ran):g} {unit}, but the "
                f"benchmark's reference conditions are {float(expected):g} {unit}. Regenerate the "
                "case from the current benchmark spec, or score it against the spec it was made from."
            )


def evaluate_benchmark(
    name: str,
    case_dir: str | Path,
    *,
    root: Path = BENCHMARKS_DIR,
) -> dict[str, Any]:
    """Compare a finished benchmark run in ``case_dir`` against ``reference.json``."""
    ref, _cfg, _bench_dir = load_benchmark_spec(name, root=root)
    cond = ref["conditions"]
    _check_case_matches_conditions(name, case_dir, cond)
    summary = evaluate_case(case_dir)
    ref_vals = ref["reference"]

    forces = summary["forces"]
    cd_sim = forces.get("cd")
    cl_sim = forces.get("cl")

    # Derive Cd/Cl from raw full-model forces if forceCoeffs coefficient.dat is absent
    q = 0.5 * float(cond["rho_kg_m3"]) * (float(cond["velocity_m_s"]) ** 2)
    aref = float(cond["aref_full_m2"])
    q_area = q * aref
    if cd_sim is None and forces.get("drag_N") is not None and q_area > 0:
        cd_sim = float(forces["drag_N"]) / q_area
    if cl_sim is None and forces.get("downforce_N") is not None and q_area > 0:
        cl_sim = float(forces["downforce_N"]) / q_area
    cd_total = cd_sim

    # Some references exclude part of the model (Ahmed 1984 / Meile 2011 subtract the
    # stilts' tare drag), so score only the listed per-part force objects. A missing
    # part leaves Cd/Cl unset, which fails the benchmark rather than silently falling
    # back to the total.
    force_parts = ref_vals.get("force_parts") or []
    force_basis = "total"
    basis_error: str | None = None
    if force_parts:
        force_basis = "parts: " + ", ".join(force_parts)
        parts = forces.get("parts") or {}
        missing = [
            p for p in force_parts
            if (parts.get(p) or {}).get("drag_N") is None or (parts.get(p) or {}).get("downforce_N") is None
        ]
        cd_sim = cl_sim = None
        if missing:
            basis_error = "missing per-part forces for: " + ", ".join(missing)
        elif q_area > 0:
            cd_sim = sum(float(parts[p]["drag_N"]) for p in force_parts) / q_area
            cl_sim = sum(float(parts[p]["downforce_N"]) for p in force_parts) / q_area

    cd_ref = ref_vals.get("cd")
    cd_tol = ref_vals.get("cd_tolerance_pct")
    cd_err_pct: float | None = None
    cd_ok: bool | None = None
    if cd_ref is not None and cd_sim is not None and abs(cd_ref) > 1e-12:
        cd_err_pct = abs(cd_sim - cd_ref) / abs(cd_ref) * 100.0
        cd_ok = (cd_err_pct <= float(cd_tol)) if cd_tol is not None else True

    cl_ref = ref_vals.get("cl")
    cl_tol = ref_vals.get("cl_tolerance_pct")
    cl_err_pct: float | None = None
    cl_ok: bool | None = None
    if cl_ref is not None and cl_sim is not None and abs(cl_ref) > 1e-12:
        cl_err_pct = abs(cl_sim - cl_ref) / abs(cl_ref) * 100.0
        cl_ok = (cl_err_pct <= float(cl_tol)) if cl_tol is not None else True

    checks = [v for v in (cd_ok, cl_ok) if v is not None]
    passed = bool(summary["usable"] and checks and all(checks))

    return {
        "benchmark": name,
        "title": ref.get("title", name),
        "case_dir": Path(case_dir).as_posix(),  # forward slashes on every OS
        "passed": passed,
        "usable": summary["usable"],
        "status": summary["status"],
        "force_basis": force_basis,
        "force_basis_error": basis_error,
        "cd_total": round(cd_total, 5) if cd_total is not None else None,
        "cd_ref": cd_ref,
        "cd_sim": round(cd_sim, 5) if cd_sim is not None else None,
        "cd_error_pct": round(cd_err_pct, 2) if cd_err_pct is not None else None,
        "cd_tolerance_pct": cd_tol,
        "cd_ok": cd_ok,
        "cl_ref": cl_ref,
        "cl_sim": round(cl_sim, 5) if cl_sim is not None else None,
        "cl_error_pct": round(cl_err_pct, 2) if cl_err_pct is not None else None,
        "cl_tolerance_pct": cl_tol,
        "cl_ok": cl_ok,
        "forces": {
            "drag_N": forces.get("drag_N"),
            "downforce_N": forces.get("downforce_N"),
            "iterations": forces.get("iterations"),
            "parts": forces.get("parts", {}),
        },
        "mesh_verdict": summary["mesh"]["verdict"],
        "mesh_fatal": list(summary["mesh"].get("fatal_issues") or []),
        "mesh_cells": summary["mesh"]["stats"].get("cells"),
        "yplus": summary["yplus"],
        "git_sha": _git_sha(),
        "recorded_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }


def _cmd_list() -> None:
    benches = discover_benchmarks()
    if not benches:
        print("No benchmarks found.")
        return
    print(f"{'Benchmark':<24} {'Ref Cd':>8} {'Ref Cl':>8} {'Recorded':>12}  Title")
    print("-" * 88)
    for name, bdir in benches.items():
        ref = json.loads((bdir / "reference.json").read_text(encoding="utf-8"))
        cd = ref["reference"].get("cd")
        cl = ref["reference"].get("cl")
        res_file = bdir / "results.json"
        rec = "pending"
        if res_file.is_file():
            res = json.loads(res_file.read_text(encoding="utf-8"))
            tag = "PASS" if res.get("passed") else "FAIL"
            val = res.get("cd_sim") if cd is not None else res.get("cl_sim")
            rec = f"{val} ({tag})"
        cd_s = f"{cd:.3f}" if cd is not None else "—"
        cl_s = f"{cl:.3f}" if cl is not None else "—"
        print(f"{name:<24} {cd_s:>8} {cl_s:>8} {rec:>12}  {ref.get('title', '')}")


def main() -> None:
    parser = argparse.ArgumentParser(description="RapidFOAM public benchmark runner.")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("list", help="List available public benchmarks")

    gen_p = sub.add_parser("generate", help="Generate OpenFOAM case for a benchmark")
    gen_p.add_argument("name", help="Benchmark name (e.g. ahmed_35deg)")
    gen_p.add_argument("--fidelity", choices=["fast", "standard", "fine"], default=None)
    gen_p.add_argument("--n-procs", type=int, default=None, help="Override parallel.n_procs")
    gen_p.add_argument("--case-dir", type=Path, default=None, help="Custom output case directory")
    gen_p.add_argument("--dry-run", "-n", action="store_true", help="Preview without writing files")

    ev_p = sub.add_parser("evaluate", help="Evaluate a finished benchmark case against reference.json")
    ev_p.add_argument("name", help="Benchmark name (e.g. ahmed_35deg)")
    ev_p.add_argument("case_dir", type=Path, help="Path to finished OpenFOAM case directory")
    ev_p.add_argument("--record", action="store_true", help="Write results.json inside benchmarks/<name>/")
    ev_p.add_argument("--json", action="store_true", help="Print full JSON report")

    args = parser.parse_args()

    if args.command == "list":
        _cmd_list()
        return

    if args.command == "generate":
        generate_benchmark_case(
            args.name,
            case_dir=args.case_dir,
            fidelity=args.fidelity,
            n_procs=args.n_procs,
            dry_run=args.dry_run,
        )
        return

    if args.command == "evaluate":
        try:
            report = evaluate_benchmark(args.name, args.case_dir)
        except ValueError as exc:
            print(f"  ERROR: {exc}", file=sys.stderr)
            sys.exit(2)
        if args.record:
            _, _, bench_dir = load_benchmark_spec(args.name)
            out_path = bench_dir / "results.json"
            out_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
            print(f"  ✓ Recorded: {out_path}", file=sys.stderr if args.json else sys.stdout)
        if args.json:
            print(json.dumps(report, indent=2))
        else:
            verdict = "PASS" if report["passed"] else "FAIL"
            print(f"\nBenchmark: {report['title']} [{verdict}]")
            print(f"  Status:   {report['status']} (usable={report['usable']})")
            if report["force_basis"] != "total":
                print(f"  Forces:   {report['force_basis']} (total-model Cd={report['cd_total']})")
            if report["force_basis_error"]:
                print(f"  ERROR:    {report['force_basis_error']}")
            if report["cd_ref"] is not None:
                print(f"  Cd:       sim={report['cd_sim']} vs ref={report['cd_ref']} "
                      f"(err={report['cd_error_pct']}%, tol=±{report['cd_tolerance_pct']}%)")
            elif report["cd_sim"] is not None:
                print(f"  Cd:       sim={report['cd_sim']}")
            if report["cl_ref"] is not None:
                print(f"  Cl:       sim={report['cl_sim']} vs ref={report['cl_ref']} "
                      f"(err={report['cl_error_pct']}%, tol=±{report['cl_tolerance_pct']}%)")
            elif report["cl_sim"] is not None:
                print(f"  Cl:       sim={report['cl_sim']}")
            print(f"  Mesh:     verdict={report['mesh_verdict']}, cells={report['mesh_cells']}")
        sys.exit(0 if report["passed"] else 2)


if __name__ == "__main__":
    main()
