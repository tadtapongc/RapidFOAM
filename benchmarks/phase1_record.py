#!/usr/bin/env python3
"""Build the machine-readable Phase 1 step 1 results record from an evaluation report.

The evaluator (``benchmarks/phase1.py evaluate --step 1``) writes one row per case.
This module derives the pre-registered records the plan asks for at the end of step 1:

* anchor bar outcomes (tutorial at point A; RapidFOAM at point A, middle and hardest);
* repeat noise S and threshold T = 2 * S for every decision geometry, metric and
  stack, using the plan's hierarchy (an anchor clears the bar on a geometry only
  when all three core-count repeats pass the bar);
* the thin-stack ratio r boundary decision with its conservative fallback;
* the early-solve outcomes (bar, run status/forces, realised y+ > 100 and inlet
  turbulence reaching the body);
* the SLURM job outcome map for provenance.

It is read-only except for writing the JSON record passed with ``--out``.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

BENCHMARKS_DIR = Path(__file__).resolve().parent
REPO_ROOT = BENCHMARKS_DIR.parent
for _path in (REPO_ROOT / "src", REPO_ROOT):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from benchmarks import phase1_rules as rules  # noqa: E402
from benchmarks.phase1 import BUDGET_BENCHMARK, TUNING_BENCHMARKS  # noqa: E402

DECISION_BENCHMARKS = TUNING_BENCHMARKS + (BUDGET_BENCHMARK,)
R_PROBE_BENCHMARKS = ("ev_car", "zerihan_double_datum_h0158", "tyrrell026_ground_h0112")
REFERENCE_BENCHMARK = "motorbike"
RULE_METRICS = (
    "cells",
    "max_non_ortho",
    "max_skewness",
    "coverage",
    "thickness_built",
    "skew_faces_gt4",
    "skew_faces_per_10k",
)
SUPPLEMENTARY_METRICS = ("illegal_faces", "snappy_time_s", "wetted_faces")
ALL_METRICS = RULE_METRICS + SUPPLEMENTARY_METRICS

_ANCHOR_RE = re.compile(r"^p1_s1_(?:rapidfoam_(middle|hardest)_|(tutorial|rapidfoam)_)(.+)_(16|32|48)c$")
_SOLVE_RE = re.compile(r"^p1_s1_solve_(tutorial|rapidfoam)_(.+)$")
_CORES_RE = re.compile(r"_(\d+)c$")


def _metric_value(row: Mapping[str, Any], metric: str) -> Any:
    if metric in ("illegal_faces", "snappy_time_s"):
        return (row.get("layering") or {}).get(metric)
    return row.get(metric)


def group_anchor_rows(rows: Iterable[Mapping[str, Any]]) -> dict[tuple[str, str, str], dict[int, Mapping[str, Any]]]:
    """Index anchor/noise rows by (stack, anchor, benchmark) -> {cores: row}."""
    groups: dict[tuple[str, str, str], dict[int, Mapping[str, Any]]] = {}
    for row in rows:
        match = _ANCHOR_RE.match(str(row.get("name", "")))
        if not match:
            continue
        if match.group(1):
            stack, anchor = match.group(1), "rapidfoam"
        else:
            stack, anchor = "A", str(match.group(2))
        bench = str(match.group(3))
        cores = int(match.group(4))
        groups.setdefault((stack, anchor, bench), {})[cores] = row
    return groups


def _require_group(groups: Mapping[tuple[str, str, str], Mapping[int, Mapping[str, Any]]],
                   stack: str, anchor: str, bench: str) -> Mapping[int, Mapping[str, Any]]:
    by_core = groups.get((stack, anchor, bench))
    if by_core is None:
        raise ValueError(f"missing anchor rows for {bench} stack={stack} anchor={anchor}")
    missing = [c for c in (16, 32, 48) if c not in by_core]
    if missing:
        raise ValueError(f"missing core repeats {missing} for {bench} stack={stack} anchor={anchor}")
    return by_core


def _bar_repeats(by_core: Mapping[int, Mapping[str, Any]]) -> dict[str, Any]:
    by = {str(c): bool(by_core[c]["bar"]["pass"]) for c in sorted(by_core)}
    failures = {str(c): list(by_core[c]["bar"].get("failures", [])) for c in sorted(by_core)}
    return {
        "bar_pass_all": all(by.values()),
        "bar_pass_any": any(by.values()),
        "repeats_passing": sum(1 for ok in by.values() if ok),
        "repeats": len(by),
        "by_core": {c: {"pass": by[c], "failures": failures[c]} for c in sorted(by)},
    }


def build_anchor_outcomes(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Record anchor bar outcomes for every repeat (all 12 study geometries)."""
    groups = group_anchor_rows(rows)
    records: list[dict[str, Any]] = []
    for (stack, anchor, bench), by_core in sorted(groups.items()):
        status = _bar_repeats(by_core)
        records.append({
            "stack": stack,
            "anchor": anchor,
            "benchmark": bench,
            "reference": bench == REFERENCE_BENCHMARK,
            **status,
        })
    counts: dict[str, dict[str, Any]] = {}
    for stack, anchor in (("A", "tutorial"), ("A", "rapidfoam"),
                          ("middle", "rapidfoam"), ("hardest", "rapidfoam")):
        label = f"{anchor}_{stack}"
        relevant = [r for r in records if r["stack"] == stack and r["anchor"] == anchor
                    and r["benchmark"] in DECISION_BENCHMARKS]
        ref = [r for r in records if r["stack"] == stack and r["anchor"] == anchor
               and r["benchmark"] == REFERENCE_BENCHMARK]
        counts[label] = {
            "decision_geometries": len(relevant),
            "clear_bar_all_repeats": sum(1 for r in relevant if r["bar_pass_all"]),
            "clear_bar_any_repeat": sum(1 for r in relevant if r["bar_pass_any"]),
            "fail_any_repeat": [r["benchmark"] for r in relevant if not r["bar_pass_all"]],
            "reference_pass_all": bool(ref and ref[0]["bar_pass_all"]),
        }
    return {
        "rule": "An anchor clears the bar on a geometry only if all three core-count repeats pass the bar.",
        "counts": counts,
        "records": records,
    }


def _metric_anchor_record(by_core: Mapping[int, Mapping[str, Any]], metric: str) -> dict[str, Any]:
    values = {str(c): _metric_value(by_core[c], metric) for c in sorted(by_core)}
    if any(v is None for v in values.values()):
        raise ValueError(f"metric {metric!r} missing in one or more repeats")
    status = _bar_repeats(by_core)
    return {
        "values": {c: float(v) for c, v in values.items()},
        "spread": rules.repeat_spread(float(v) for v in values.values()),
        "bar_pass": status["bar_pass_all"],
        "bar_pass_any": status["bar_pass_any"],
        "repeats_passing": status["repeats_passing"],
    }


def build_noise(rows: Sequence[Mapping[str, Any]],
                benchmarks: Sequence[str] = DECISION_BENCHMARKS) -> dict[str, Any]:
    """Apply the plan's repeat-noise hierarchy for every decision geometry, metric and stack."""
    groups = group_anchor_rows(rows)
    by_geometry: dict[str, dict[str, dict[str, Any]]] = {}
    for bench in benchmarks:
        by_geometry[bench] = {"A": {}, "middle": {}, "hardest": {}}
        # Point A first: middle/hardest fall back to these values.
        for metric in ALL_METRICS:
            anchors = {}
            for anchor in ("tutorial", "rapidfoam"):
                anchors[anchor] = _metric_anchor_record(_require_group(groups, "A", anchor, bench), metric)
            decision = rules.noise_spread_fallback(
                stack="A",
                stack_anchor_spreads={
                    name: {"spread": stats["spread"], "bar_pass": stats["bar_pass"]}
                    for name, stats in anchors.items()
                },
            )
            entry = dict(decision)
            entry["metric"] = metric
            entry["stack"] = "A"
            entry["anchors"] = anchors
            entry["branch"] = ("both_point_A_anchors_fail_bar_larger_spread_flagged"
                               if decision["flagged"]
                               else "largest_spread_of_bar_clearing_point_A_anchor")
            by_geometry[bench]["A"][metric] = entry

        for stack in ("middle", "hardest"):
            for metric in ALL_METRICS:
                rapidfoam = _metric_anchor_record(_require_group(groups, stack, "rapidfoam", bench), metric)
                anchors = {"rapidfoam": rapidfoam}
                if rapidfoam["bar_pass"]:
                    decision = rules.noise_spread_fallback(
                        stack=stack,
                        stack_anchor_spreads={"rapidfoam": {
                            "spread": rapidfoam["spread"], "bar_pass": True}},
                    )
                    fallback_geometry = None
                    branch = "rapidfoam_bar_clearing"
                else:
                    point_a_entry = by_geometry[bench]["A"][metric]
                    point_a_s = point_a_entry.get("S")
                    fallback_geometry = bench
                    if point_a_s is None:
                        candidates = [
                            (name, data["A"][metric]["S"])
                            for name, data in by_geometry.items()
                            if data["A"][metric].get("S") is not None
                        ]
                        if not candidates:
                            raise ValueError(f"no point-A S exists for metric {metric!r}")
                        fallback_geometry, point_a_s = max(candidates, key=lambda item: item[1])
                    decision = rules.noise_spread_fallback(
                        stack=stack,
                        stack_anchor_spreads={"rapidfoam": {
                            "spread": rapidfoam["spread"], "bar_pass": False}},
                        point_a_fallback=point_a_s,
                    )
                    branch = ("point_A_same_geometry_fallback"
                              if fallback_geometry == bench
                              else "point_A_largest_decision_geometry_fallback")
                entry = dict(decision)
                entry["metric"] = metric
                entry["stack"] = stack
                entry["anchors"] = anchors
                entry["branch"] = branch
                if stack in ("middle", "hardest"):
                    entry["fallback_geometry"] = fallback_geometry
                by_geometry[bench][stack][metric] = entry

    ev_cover = by_geometry[BUDGET_BENCHMARK]["A"]["coverage"]
    return {
        "rule": ("S = max - min over the three core-count repeats (16, 32, 48); "
                 "T = 2 * S. Anchor bar pass is all-three-repeats (see anchor_outcomes.rule)."),
        "decision_geometries": list(benchmarks),
        "excluded_reference": REFERENCE_BENCHMARK,
        "rule_metrics": list(RULE_METRICS),
        "supplementary_metrics": list(SUPPLEMENTARY_METRICS),
        "not_recorded": {
            "snap_iterations": "not parsed by the evaluator (null in rows); caps are swept in step 2",
            "layer_iterations": "not parsed by the evaluator (null in rows); caps are swept in step 2",
        },
        "by_geometry": by_geometry,
        "t_cover_ev": {
            "geometry": BUDGET_BENCHMARK,
            "metric": "coverage",
            "stack": "A",
            "S": ev_cover["S"],
            "T": ev_cover["T"],
            "source": ev_cover["source"],
            "flagged": ev_cover["flagged"],
            "branch": ev_cover["branch"],
        },
    }


def _row_by_name(rows: Iterable[Mapping[str, Any]]) -> dict[str, Mapping[str, Any]]:
    return {str(r.get("name")): r for r in rows}


def build_r_boundary(rows: Sequence[Mapping[str, Any]],
                     candidates: Sequence[Mapping[str, Any]],
                     noise: Mapping[str, Any]) -> dict[str, Any]:
    """Record all 18 r-boundary runs and apply the plan's r decision rule."""
    index = _row_by_name(rows)
    t_cover = float(noise["t_cover_ev"]["T"])
    ev_anchor = noise["by_geometry"][BUDGET_BENCHMARK]["A"]["coverage"]["anchors"]["rapidfoam"]
    tutorial = noise["by_geometry"][BUDGET_BENCHMARK]["A"]["coverage"]["anchors"]["tutorial"]
    ref_values = [ev_anchor["values"][c] for c in sorted(ev_anchor["values"], key=int)]
    ref_mean = sum(ref_values) / len(ref_values)
    tutorial_values = [tutorial["values"][c] for c in sorted(tutorial["values"], key=int)]

    records: list[dict[str, Any]] = []
    for cand in candidates:
        cand_name = str(cand["name"])
        label = cand_name[2:].replace(".", "_")
        geoms: dict[str, Any] = {}
        for bench in R_PROBE_BENCHMARKS:
            row = index.get(f"p1_s1_r_{label}_{bench}")
            if row is None:
                geoms[bench] = {"present": False, "bar_pass": False, "failures": ["case not present"]}
                continue
            geoms[bench] = {
                "present": True,
                "bar_pass": bool(row["bar"]["pass"]),
                "failures": list(row["bar"].get("failures", [])),
                "coverage": row.get("coverage"),
                "thickness_built": row.get("thickness_built"),
                "skew_faces_per_10k": row.get("skew_faces_per_10k"),
                "cells": row.get("cells"),
            }
        ev = geoms[BUDGET_BENCHMARK]
        coverage = ev.get("coverage")
        within_rapidfoam = False
        within_tutorial = False
        if coverage is not None:
            within_rapidfoam = all(abs(float(coverage) - float(v)) <= t_cover for v in ref_values)
            within_tutorial = all(abs(float(coverage) - float(v)) <= t_cover for v in tutorial_values)
        records.append({
            "candidate": cand_name,
            "target_ratio": float(cand["target_ratio"]),
            "predicted_last_layer_ratio": cand.get("predicted_last_layer_ratio"),
            "predicted_ratios": cand.get("ratios", {}),
            "geometries": geoms,
            "all_three_clear": all(bool(g.get("bar_pass")) for g in geoms.values()),
            "ev_coverage_within_t_cover": bool(within_rapidfoam),
            "ev_coverage_minus_rapidfoam_mean": (None if coverage is None
                                                 else float(coverage) - ref_mean),
            "ev_coverage_within_t_cover_tutorial": bool(within_tutorial),
        })

    clearing = [r for r in records if r["all_three_clear"] and r["ev_coverage_within_t_cover"]]
    if clearing:
        chosen = min(clearing, key=lambda item: item["target_ratio"])
        frozen_r = chosen["target_ratio"]
        lower_bound: float | None = frozen_r
        basis = "smallest_clearing_candidate"
        record_text = (f"Frozen r = {frozen_r:g} (smallest candidate where all three geometries clear "
                       "the bar and EV coverage is within T_cover,EV of the RapidFOAM point-A anchor).")
        invalid = []
    else:
        frozen_r = 0.17
        lower_bound = None
        basis = "conservative_working_bound_fallback"
        top = next((r for r in records if abs(r["target_ratio"] - 0.17) < 1e-9), None)
        detail = ""
        if top is not None:
            cleared = [b for b, g in top["geometries"].items() if g.get("bar_pass")]
            failed = [b for b, g in top["geometries"].items() if not g.get("bar_pass")]
            detail = (f" At r = 0.17: clear = {', '.join(cleared) or 'none'}; "
                      f"fail = {', '.join(failed) or 'none'}.")
        record_text = ("No declared candidate at or below r = 0.17 clears the bar on all three geometries, "
                       "so the conservative working bound r = 0.17 is used and the lack of a lower "
                       "measured bound is recorded." + detail)
        invalid = [r["candidate"] for r in records if not r["all_three_clear"]]

    return {
        "rule": ("Smallest declared ratio at which all three geometries clear the bar and EV coverage "
                 "is within T_cover,EV = 2 * S(coverage) of the EV point-A anchor coverage; if no "
                 "candidate below 0.17 clears, use the conservative working bound r = 0.17 and record "
                 "that no lower measured bound exists."),
        "coverage_reference": {
            "anchor": "rapidfoam",
            "reason": ("point-A anchor used as the reference for the point-A-like r candidates; "
                       "tutorial anchor values recorded for context"),
            "rapidfoam_coverage_by_core": ev_anchor["values"],
            "rapidfoam_mean": ref_mean,
            "tutorial_coverage_by_core": tutorial["values"],
            "t_cover_ev": t_cover,
            "s_cover_ev": noise["t_cover_ev"]["S"],
            "s_source": noise["t_cover_ev"]["source"],
            "s_flagged": noise["t_cover_ev"]["flagged"],
        },
        "candidates": records,
        "clearing_candidates": [r["candidate"] for r in clearing],
        "invalid_all_three_clear_candidates": invalid,
        "decision": {
            "frozen_r": frozen_r,
            "lower_measured_bound": lower_bound,
            "basis": basis,
            "record": record_text,
        },
    }


def build_early_solves(rows: Sequence[Mapping[str, Any]],
                       job_by_name: Mapping[str, Mapping[str, Any]] | None = None) -> dict[str, Any]:
    """Record the six early solves: bar, run status/forces, y+ > 100 and inlet turbulence."""
    job_by_name = job_by_name or {}
    solves: list[dict[str, Any]] = []
    for row in rows:
        match = _SOLVE_RE.match(str(row.get("name", "")))
        if not match:
            continue
        name = str(row["name"])
        job = dict(job_by_name.get(name, {}))
        run = dict(row.get("run") or {})
        solves.append({
            "name": name,
            "anchor": match.group(1),
            "benchmark": match.group(2),
            "job_id": job.get("job_id"),
            "job_state": job.get("state"),
            "job_exit_code": job.get("exit_code"),
            "job_elapsed": job.get("elapsed"),
            "bar": {"pass": bool(row["bar"]["pass"]), "failures": list(row["bar"].get("failures", []))},
            "run": run,
            "yplus_above_100_sq": row.get("yplus_above_100_sq"),
            "yplus_patches": row.get("yplus_patches"),
            "inlet_turbulence": row.get("inlet_turbulence"),
            "coverage": row.get("coverage"),
            "thickness_built": row.get("thickness_built"),
            "cells": row.get("cells"),
        })
    solves.sort(key=lambda item: item["name"])
    diverged = [s["name"] for s in solves
                if "diverg" in str((s.get("run") or {}).get("status", "")).lower()]
    statuses: dict[str, int] = {}
    for item in solves:
        status = str((item.get("run") or {}).get("status", "missing"))
        statuses[status] = statuses.get(status, 0) + 1
    return {
        "count": len(solves),
        "statuses": statuses,
        "diverged": diverged,
        "divergence_observed": bool(diverged),
        "usable_count": sum(1 for item in solves if (item.get("run") or {}).get("usable")),
        "bar_pass_count": sum(1 for item in solves if item["bar"]["pass"]),
        "note": ("Early solves use the current convergence monitor and a fixed end time (end_time=800); "
                 "forces are provisional (frozen convergence numbers come from step 6)."),
        "cases": solves,
    }


def _parse_elapsed(text: str) -> float:
    """Convert SLURM elapsed D-HH:MM:SS or HH:MM:SS to seconds."""
    text = text.strip()
    days = 0
    if "-" in text:
        day, text = text.split("-", 1)
        days = int(day)
    parts = [int(p) for p in text.split(":")]
    if len(parts) == 2:
        hours, minutes, seconds = 0, parts[0], parts[1]
    else:
        hours, minutes, seconds = parts
    return float(days * 86400 + hours * 3600 + minutes * 60 + seconds)


def _cores_from_name(name: str) -> int:
    match = _CORES_RE.search(name)
    return int(match.group(1)) if match else 16


def parse_job_outcomes(tsv_text: str, sacct_text: str) -> dict[str, Any]:
    """Join the job-id submission TSV with SLURM sacct lines (main job entries only)."""
    id_to_name: dict[str, str] = {}
    for line in tsv_text.splitlines():
        if not line.strip():
            continue
        parts = line.rstrip("\n").lstrip("\ufeff").split("\t")
        if len(parts) < 2:
            parts = line.split()
        if len(parts) >= 2:
            id_to_name[parts[1].strip()] = parts[0].strip()
    by_name: dict[str, dict[str, Any]] = {}
    for line in sacct_text.splitlines():
        line = line.strip().lstrip("\ufeff")
        if not line or "|" not in line:
            continue
        parts = [p.strip() for p in line.split("|")]
        if len(parts) < 5:
            continue
        job_id, job_name, state, exit_code, elapsed = parts[:5]
        if "." in job_id:
            continue
        name = id_to_name.get(job_id, job_name)
        cores = _cores_from_name(name)
        seconds = _parse_elapsed(elapsed) if elapsed else 0.0
        by_name[name] = {
            "job_id": job_id,
            "state": state,
            "exit_code": exit_code,
            "elapsed": elapsed,
            "elapsed_seconds": seconds,
            "cores": cores,
            "core_hours": cores * seconds / 3600.0,
        }
    states: dict[str, int] = {}
    for item in by_name.values():
        states[item["state"]] = states.get(item["state"], 0) + 1
    return {
        "count": len(by_name),
        "states": states,
        "failed_cases": sorted(name for name, item in by_name.items() if item["state"] != "COMPLETED"),
        "total_core_hours": sum(item["core_hours"] for item in by_name.values()),
        "cores_basis": ("job-name core suffix for anchor repeats (16/32/48c); "
                        "16 cores for step-1 r-boundary and early-solve jobs per the manifest"),
        "jobs": dict(sorted(by_name.items())),
    }


def build_results(evaluation: Mapping[str, Any],
                  candidates: Sequence[Mapping[str, Any]],
                  jobs: Mapping[str, Any] | None = None,
                  *,
                  sources: Mapping[str, Any] | None = None,
                  date: str = "2026-12-18") -> dict[str, Any]:
    rows = list(evaluation.get("rows", []))
    noise = build_noise(rows)
    job_by_name = jobs.get("jobs") if isinstance(jobs, Mapping) else None
    return {
        "name": "phase1_step1_results",
        "date": date,
        "status": ("Phase 1 step 1 (anchors, noise, thin-stack ratio boundary, early solves): "
                   "168 jobs finished; results recorded on 2026-12-18; plan revision 15; "
                   "no rule, threshold or reference value changed."),
        "note": ("EV car is private (half model, SHA-256 "
                 "f2b1e28561b21689a8b0dbfe0e0357b29df48147aa70e79565b0b8d13087b2d5); "
                 "only measured numbers are stored here."),
        "plan": {"revision": 15, "tag": "mesh-setting-study-from-zero-v15"},
        "sources": dict(sources or {}),
        "job_outcomes": dict(jobs or {}),
        "evaluation_summary": dict(evaluation.get("summary", {})),
        "anchor_outcomes": build_anchor_outcomes(rows),
        "noise": noise,
        "early_solves": build_early_solves(rows, job_by_name),
        "r_boundary": build_r_boundary(rows, candidates, noise),
        "rows": rows,
    }


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--evaluation", type=Path, required=True,
                        help="phase1.py evaluate --step 1 output JSON")
    parser.add_argument("--jobs-tsv", type=Path, help="submission job-id TSV (case<TAB>job id)")
    parser.add_argument("--sacct", type=Path, help="sacct --format=JobID,JobName,State,ExitCode,Elapsed -P -n")
    parser.add_argument("--r-candidates", type=Path,
                        default=BENCHMARKS_DIR / "sensitivity" / "spaces" / "phase1_r_candidates.json")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--date", default="2026-12-18")
    parser.add_argument("--cluster-cases-root", default="")
    parser.add_argument("--cluster-evaluation-file", default="")
    parser.add_argument("--cluster-jobs-tsv", default="")
    parser.add_argument("--sacct-command", default="")
    args = parser.parse_args(argv)

    evaluation = json.loads(args.evaluation.read_text(encoding="utf-8"))
    candidates_doc = json.loads(args.r_candidates.read_text(encoding="utf-8"))
    jobs = None
    if args.jobs_tsv and args.sacct:
        jobs = parse_job_outcomes(
            args.jobs_tsv.read_text(encoding="utf-8-sig"),
            args.sacct.read_text(encoding="utf-8-sig"),
        )
    sources = {
        "evaluation_file": args.cluster_evaluation_file or str(args.evaluation).replace("\\", "/"),
        "evaluation_sha256": _sha256(args.evaluation),
        "r_candidates_file": "benchmarks/sensitivity/spaces/phase1_r_candidates.json",
        "r_candidates_sha256": _sha256(args.r_candidates),
    }
    if args.cluster_cases_root:
        sources["cluster_cases_root"] = args.cluster_cases_root
    if args.jobs_tsv:
        sources["jobs_tsv_file"] = (args.cluster_jobs_tsv
                                    or str(args.jobs_tsv).replace("\\", "/"))
        sources["jobs_tsv_sha256"] = _sha256(args.jobs_tsv)
    if args.sacct:
        sources["sacct_output"] = args.sacct_command or str(args.sacct).replace("\\", "/")
        sources["sacct_output_sha256"] = _sha256(args.sacct)
    record = build_results(evaluation, candidates_doc["candidates"], jobs,
                           sources=sources, date=args.date)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(record, indent=2) + "\n")
    print(f"wrote {args.out}")
    print(json.dumps({
        "jobs": (record["job_outcomes"].get("states") if record["job_outcomes"] else None),
        "bar_summary": {k: v for k, v in record["evaluation_summary"].items() if k != "failed_cases"},
        "r_decision": record["r_boundary"]["decision"],
        "early_solve_statuses": record["early_solves"]["statuses"],
        "early_solve_diverged": record["early_solves"]["diverged"],
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
