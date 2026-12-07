#!/usr/bin/env python3
"""Sensitivity studies on the validation benchmarks.

A study (``benchmarks/sensitivity/<name>.json``) starts from one benchmark and
lists variants that each change a few config values (``overrides``, merged with
:func:`run_benchmark.merge_config`; ``null`` deletes a key). The recorded
benchmark run is the baseline. Two kinds exist:

* ``presets`` (Stage 1): the shipped fidelity presets (``fast`` / ``standard`` /
  ``fine``) with no benchmark-specific mesh/layer overrides, scored against the
  benchmark's own fixed ``reference.json`` tolerances alongside cost (cells, hours).
* ``variants`` (Stage 2): one-at-a-time candidate default changes, each compared
  with the baseline.
* ``grid`` (Stage 3): a mesh-refinement ladder (coarse / medium / fine at a fixed
  ratio). The report gives the observed order of accuracy and the Grid Convergence
  Index.

The pass criteria (``thresholds``) and their meaning (``decision``) are written in
the study file before any variant is run and are not changed afterwards.

Examples:
    python benchmarks/sensitivity.py list
    python benchmarks/sensitivity.py generate grid_ahmed_25deg [--variant fine] [--dry-run]
    python benchmarks/sensitivity.py evaluate grid_ahmed_25deg --record
"""

from __future__ import annotations

import argparse
import datetime
import json
import re
import sys
from pathlib import Path
from typing import Any

BENCHMARKS_DIR = Path(__file__).resolve().parent
REPO_ROOT = BENCHMARKS_DIR.parent
STUDIES_DIR = BENCHMARKS_DIR / "sensitivity"
for _path in (REPO_ROOT / "src", REPO_ROOT):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from benchmarks.run_benchmark import (  # noqa: E402
    discover_benchmarks,
    evaluate_benchmark,
    generate_benchmark_case,
)
from rapidfoam.postproc.gridstudy import _gci_pct, _richardson_p  # noqa: E402

STUDY_KINDS = ("presets", "variants", "grid")
_FIDELITIES = ("fast", "standard", "fine")
_CLOCK_RE = re.compile(r"ClockTime\s*=\s*([0-9]+(?:\.[0-9]+)?)\s*s")
_MESH_TIME_RE = re.compile(r"Finished meshing in\s*=\s*([0-9]+(?:\.[0-9]+)?)\s*s")


def discover_studies(root: Path = STUDIES_DIR) -> dict[str, Path]:
    """Return sorted ``{name: path}`` of the study files."""
    return {p.stem: p for p in sorted(root.glob("*.json"))}


def load_study(name: str, root: Path = STUDIES_DIR) -> dict[str, Any]:
    studies = discover_studies(root)
    if name not in studies:
        raise KeyError(f"Unknown study {name!r}. Available: {sorted(studies)}")
    study = json.loads(studies[name].read_text(encoding="utf-8"))
    problems = check_study(study, name)
    if problems:
        raise ValueError(f"Study {name!r} is invalid: " + "; ".join(problems))
    return study


def check_study(study: dict[str, Any], name: str | None = None) -> list[str]:
    """Return a list of problems with a study definition (empty when valid)."""
    problems: list[str] = []
    if name is not None and study.get("name") != name:
        problems.append(f"name {study.get('name')!r} does not match the file name {name!r}")
    if study.get("kind") not in STUDY_KINDS:
        problems.append(f"kind must be one of {STUDY_KINDS}")
    stage = study.get("stage")
    if stage is not None and (not isinstance(stage, int) or isinstance(stage, bool) or stage not in (1, 2, 3)):
        problems.append("stage must be 1, 2, or 3 when specified")
    if study.get("benchmark") not in discover_benchmarks():
        problems.append(f"unknown benchmark {study.get('benchmark')!r}")
    for key in ("question", "decision"):
        if not str(study.get(key, "")).strip():
            problems.append(f"'{key}' is required")
    if not isinstance(study.get("thresholds"), dict) or not study["thresholds"]:
        problems.append("'thresholds' is required (fixed before running)")
    variants = study.get("variants") or []
    names = [v.get("name") for v in variants]
    if not variants:
        problems.append("at least one variant is required")
    if len(set(names)) != len(names) or any(not n for n in names):
        problems.append("variant names must be present and unique")
    for v in variants:
        if not isinstance(v.get("overrides"), dict):
            problems.append(f"variant {v.get('name')!r} needs an 'overrides' object")
    if study.get("kind") == "presets":
        for v in variants:
            ov = v.get("overrides") if isinstance(v.get("overrides"), dict) else {}
            if ov.get("fidelity") not in _FIDELITIES:
                problems.append(f"preset variant {v.get('name')!r} must set overrides.fidelity to one of {_FIDELITIES}")
    if study.get("kind") == "grid":
        # The ladder is every entry with a position; the baseline may stand outside it
        # (position null) when its settings differ from the ladder's.
        raw = [study.get("baseline", {}).get("position")] + [v.get("position") for v in variants]
        positions = sorted(p for p in raw if p is not None)
        if positions != list(range(len(positions))) or len(positions) < 3:
            problems.append("grid positions must be 0..n-1 without gaps, with at least three levels")
        if not isinstance(study.get("refinement_ratio"), (int, float)) or study["refinement_ratio"] <= 1.0:
            problems.append("grid studies need a refinement_ratio > 1")
    return problems


def variant_case_name(study_name: str, variant_name: str) -> str:
    return f"sens_{study_name}_{variant_name}"


def variant_overrides(study: dict[str, Any], variant: dict[str, Any]) -> dict[str, Any]:
    """Config overrides for a variant, including its case name and core count."""
    overrides = json.loads(json.dumps(variant["overrides"]))
    overrides["case_name"] = variant_case_name(study["name"], variant["name"])
    if variant.get("n_procs"):
        overrides.setdefault("parallel", {})["n_procs"] = int(variant["n_procs"])
    return overrides


def generate_study(name: str, *, only: str | None = None, dry_run: bool = False,
                   cases_root: Path | None = None) -> list[Path]:
    """Generate the case of every variant (or only ``only``)."""
    study = load_study(name)
    root = cases_root or (REPO_ROOT / "cases")
    written: list[Path] = []
    for variant in study["variants"]:
        if only and variant["name"] != only:
            continue
        case_dir = root / variant_case_name(name, variant["name"])
        print(f"\n=== {name}: {variant['name']} -> {case_dir}")
        out = generate_benchmark_case(
            study["benchmark"],
            case_dir=case_dir,
            dry_run=dry_run,
            config_overrides=variant_overrides(study, variant),
        )
        if out is not None:
            written.append(Path(out))
    return written


def _pct(value: float | None, ref: float | None) -> float | None:
    if value is None or ref is None or ref == 0:
        return None
    return (value / ref - 1.0) * 100.0


def _read_clock_hours(case_dir: Path | None) -> float | None:
    """Estimate total mesh + solve wall-clock hours from OpenFOAM logs if present."""
    if case_dir is None or not case_dir.is_dir():
        return None
    total_s = 0.0
    found = False
    for log_name, pattern in (
        ("log.snappyHexMesh", _MESH_TIME_RE),
        ("log.snappyHexMesh.layering", _MESH_TIME_RE),
        ("log.simpleFoam", _CLOCK_RE),
    ):
        log_path = case_dir / log_name
        if not log_path.is_file():
            continue
        try:
            text = log_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        matches = pattern.findall(text)
        if matches:
            total_s += float(matches[-1])
            found = True
    return round(total_s / 3600.0, 2) if found else None


def _baseline_entry(study: dict[str, Any]) -> dict[str, Any]:
    path = BENCHMARKS_DIR / study["benchmark"] / "results.json"
    rec = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    rec_case = rec.get("case_dir")
    case_path = (REPO_ROOT / rec_case) if isinstance(rec_case, str) and rec_case else None
    return {
        "name": "baseline",
        "label": study.get("baseline", {}).get("label", "recorded benchmark run"),
        "position": study.get("baseline", {}).get("position"),
        "cd": rec.get("cd_sim"),
        "cl": rec.get("cl_sim"),
        "cd_ref": rec.get("cd_ref"),
        "cl_ref": rec.get("cl_ref"),
        "cd_ok": rec.get("cd_ok"),
        "cl_ok": rec.get("cl_ok"),
        "passed": rec.get("passed"),
        "usable": rec.get("usable"),
        "status": rec.get("status"),
        "cells": rec.get("mesh_cells"),
        "hours": _read_clock_hours(case_path),
        "mesh_verdict": rec.get("mesh_verdict"),
        "case_dir": rec_case,
        "run": bool(rec),
    }


def _variant_entry(study: dict[str, Any], variant: dict[str, Any], cases_root: Path) -> dict[str, Any]:
    case_dir = cases_root / variant_case_name(study["name"], variant["name"])
    entry: dict[str, Any] = {
        "name": variant["name"],
        "label": variant.get("label", variant["name"]),
        "position": variant.get("position"),
        "case_dir": (case_dir.relative_to(REPO_ROOT) if case_dir.is_relative_to(REPO_ROOT) else case_dir).as_posix(),
        "run": False,
    }
    if not case_dir.is_dir():
        entry["note"] = "case not generated"
        return entry
    try:
        res = evaluate_benchmark(study["benchmark"], case_dir)
    except Exception as exc:  # unfinished or broken case: report, do not guess
        entry["note"] = f"not evaluable: {exc}"
        return entry
    entry.update({
        "run": res.get("cd_sim") is not None or res.get("cl_sim") is not None,
        "cd": res.get("cd_sim"),
        "cl": res.get("cl_sim"),
        "cd_ref": res.get("cd_ref"),
        "cl_ref": res.get("cl_ref"),
        "cd_ok": res.get("cd_ok"),
        "cl_ok": res.get("cl_ok"),
        "passed": res.get("passed"),
        "usable": res.get("usable"),
        "status": res.get("status"),
        "cells": res.get("mesh_cells"),
        "hours": _read_clock_hours(case_dir),
        "mesh_verdict": res.get("mesh_verdict"),
        "mesh_fatal": res.get("mesh_fatal") or [],
    })
    return entry


def _unusable_reason(row: dict[str, Any]) -> str:
    """Short reason a run is not usable, for the verdict column."""
    fatal = [str(f) for f in row.get("mesh_fatal") or []]
    if any(f.startswith("mesh truncated") for f in fatal):
        return "mesh truncated"
    if fatal:
        return "mesh"
    status = row.get("status")
    return status if status and status != "converged" else "unusable"


def summarise(study: dict[str, Any], baseline: dict[str, Any], variants: list[dict[str, Any]]) -> dict[str, Any]:
    """Compare variants with the baseline and apply the study's thresholds.

    Pure function of the numbers, so it is testable without OpenFOAM output.
    """
    th = study.get("thresholds", {})
    rows = []
    for entry in [baseline] + variants:
        row = dict(entry)
        for coeff in ("cd", "cl"):
            row[f"{coeff}_vs_ref_pct"] = _pct(entry.get(coeff), entry.get(f"{coeff}_ref"))
            row[f"{coeff}_vs_baseline_pct"] = (
                None if entry is baseline else _pct(entry.get(coeff), baseline.get(coeff))
            )
        rows.append(row)

    report: dict[str, Any] = {
        "study": study["name"],
        "stage": study.get("stage"),
        "kind": study["kind"],
        "benchmark": study["benchmark"],
        "question": study["question"],
        "decision": study["decision"],
        "thresholds": th,
        "rows": rows,
    }

    if study["kind"] == "presets":
        preset_rows = rows if baseline.get("run") else rows[1:]
        report["rows"] = preset_rows
        for row in preset_rows:
            if not row.get("run"):
                row["verdict"] = "not run"
                continue
            if row.get("passed"):
                status = row.get("status")
                row["verdict"] = "PASS" if status == "converged" else f"PASS ({status or 'unconverged'})"
            else:
                reasons: list[str] = []
                if row.get("usable") is False:
                    reasons.append(_unusable_reason(row))
                if row.get("cd_ok") is False:
                    reasons.append("Cd")
                if row.get("cl_ok") is False:
                    reasons.append("Cl")
                row["verdict"] = "FAIL" + (f" ({', '.join(reasons)})" if reasons else "")
        return report

    if study["kind"] == "variants":
        for row in rows[1:]:
            if not row.get("run"):
                row["verdict"] = "not run"
                continue
            checks = []
            for coeff in ("cd", "cl"):
                limit = th.get(f"{coeff}_pct")
                delta = row.get(f"{coeff}_vs_baseline_pct")
                if limit is not None and delta is not None:
                    checks.append(abs(delta) <= float(limit))
            row["verdict"] = ("within thresholds" if all(checks) else "outside thresholds") if checks else "no data"
        return report

    # Grid study: order coarse -> fine; need all three levels for Richardson.
    ladder = sorted((r for r in rows if r.get("position") is not None), key=lambda r: r["position"])
    report["ladder"] = [r["name"] for r in ladder]
    r_ratio = float(study["refinement_ratio"])
    grid: dict[str, Any] = {}
    complete = len(ladder) >= 3 and all(r.get("run") for r in ladder[-3:])
    for coeff in ("cd", "cl"):
        vals = [r.get(coeff) for r in ladder[-3:]]
        if not complete or any(v is None for v in vals):
            grid[coeff] = {"available": False}
            continue
        coarse, medium, fine = (float(v) for v in vals)
        p = _richardson_p(coarse, medium, fine, r_ratio)
        monotonic = (medium - coarse) * (fine - medium) > 0
        gci = _gci_pct(medium, fine, r_ratio, p) if (p is not None and monotonic) else None
        limit = th.get(f"gci_{coeff}_pct")
        entry = {
            "available": True,
            "values": [coarse, medium, fine],
            "observed_order": round(p, 3) if p is not None else None,
            "monotonic": monotonic,
            "gci_fine_pct": gci,
            "medium_fine_change_pct": round(_pct(fine, medium), 3),
        }
        if limit is not None:
            entry["gci_limit_pct"] = limit
            entry["converged"] = bool(monotonic and gci is not None and gci <= float(limit))
        grid[coeff] = entry
    report["grid"] = grid
    return report


def evaluate_study(name: str, *, cases_root: Path | None = None) -> dict[str, Any]:
    study = load_study(name)
    root = cases_root or (REPO_ROOT / "cases")
    baseline = _baseline_entry(study)
    variants = [_variant_entry(study, v, root) for v in study["variants"]]
    report = summarise(study, baseline, variants)
    report["recorded_utc"] = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return report


def _fmt(value: Any, spec: str = ".4f", suffix: str = "") -> str:
    if value is None:
        return "—"
    if isinstance(value, float):
        return f"{value:{spec}}{suffix}"
    return f"{value}{suffix}"


def print_report(report: dict[str, Any]) -> None:
    stage_tag = f"stage {report['stage']}, " if report.get("stage") else ""
    print(f"\n{report['study']} ({stage_tag}{report['kind']}, benchmark {report['benchmark']})")
    print(f"  Question: {report['question']}")
    if report["kind"] == "presets":
        print(
            f"  {'variant':<14} {'Cd':>8} {'errCd':>8} {'Cl':>8} {'errCl':>8} "
            f"{'cells':>11} {'hrs':>6}  status / verdict"
        )
        for row in report["rows"]:
            print(
                f"  {row['name']:<14} {_fmt(row.get('cd')):>8} {_fmt(row.get('cd_vs_ref_pct'), '+.1f', '%'):>8} "
                f"{_fmt(row.get('cl')):>8} {_fmt(row.get('cl_vs_ref_pct'), '+.1f', '%'):>8} "
                f"{_fmt(row.get('cells')):>11} {_fmt(row.get('hours'), '.2f'):>6}  "
                f"{row.get('status') or row.get('note') or '—'}"
                + (f" / {row['verdict']}" if row.get("verdict") else "")
            )
    else:
        print(f"  {'variant':<18} {'Cd':>8} {'ΔCd':>8} {'Cl':>8} {'ΔCl':>8} {'cells':>11}  status / verdict")
        for row in report["rows"]:
            print(
                f"  {row['name']:<18} {_fmt(row.get('cd')):>8} {_fmt(row.get('cd_vs_baseline_pct'), '+.2f', '%'):>8} "
                f"{_fmt(row.get('cl')):>8} {_fmt(row.get('cl_vs_baseline_pct'), '+.2f', '%'):>8} "
                f"{_fmt(row.get('cells')):>11}  {row.get('status') or row.get('note') or '—'}"
                + (f" / {row['verdict']}" if row.get("verdict") else "")
            )
    for coeff, g in (report.get("grid") or {}).items():
        if not g.get("available"):
            print(f"  {coeff.upper()}: grid metrics need all three levels")
            continue
        print(
            f"  {coeff.upper()}: observed order {_fmt(g['observed_order'], '.2f')}, monotonic {g['monotonic']}, "
            f"GCI(fine) {_fmt(g['gci_fine_pct'], '.2f', '%')}, "
            f"medium→fine {_fmt(g['medium_fine_change_pct'], '+.2f', '%')}"
            + (f", converged (limit {g['gci_limit_pct']} %): {g['converged']}" if "converged" in g else "")
        )
    print(f"  Decision rule: {report['decision']}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list", help="List the sensitivity studies")
    gen = sub.add_parser("generate", help="Generate the variant cases of a study")
    gen.add_argument("name")
    gen.add_argument("--variant", default=None, help="Only this variant")
    gen.add_argument("--dry-run", "-n", action="store_true")
    gen.add_argument("--cases-root", type=Path, default=None)
    ev = sub.add_parser("evaluate", help="Compare finished variants with the baseline")
    ev.add_argument("name")
    ev.add_argument("--cases-root", type=Path, default=None)
    ev.add_argument("--record", action="store_true", help="Write sensitivity/<name>_results.json")
    ev.add_argument("--json", action="store_true")
    args = parser.parse_args()

    if args.cmd == "list":
        entries = []
        for name, path in discover_studies().items():
            study = json.loads(path.read_text(encoding="utf-8"))
            entries.append((study.get("stage") or 9, name, study))
        for stage, name, study in sorted(entries, key=lambda x: (x[0], x[1])):
            st = f"S{stage}" if stage in (1, 2, 3) else "—"
            print(f"  {st:<3} {name:<32} {study.get('kind'):<9} {study.get('benchmark'):<26} "
                  f"{len(study.get('variants', []))} variant(s)")
        return
    if args.cmd == "generate":
        generate_study(args.name, only=args.variant, dry_run=args.dry_run, cases_root=args.cases_root)
        return
    report = evaluate_study(args.name, cases_root=args.cases_root)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print_report(report)
    if args.record:
        out = STUDIES_DIR / "results" / f"{args.name}.json"
        out.parent.mkdir(exist_ok=True)
        out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(f"\n  Recorded: {out.relative_to(REPO_ROOT)}")


if __name__ == "__main__":
    main()
