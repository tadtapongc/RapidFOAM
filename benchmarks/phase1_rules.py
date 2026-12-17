"""Deterministic Phase 1 rule evaluators (plan revision 14, §6).

These helpers turn recorded Phase 1 metrics/forces into the decisions the plan
declares: repeat noise, plateau choice, auto_gap choice, step-3 classification
and follow-up, step-4 objective/ties, step-7/8/9 pass/join rules. They do not
touch the cluster and never decide anything outside the frozen thresholds.
"""

from __future__ import annotations

import math
from typing import Any, Iterable, Mapping, Sequence


def repeat_spread(values: Iterable[float]) -> float:
    vals = [float(v) for v in values if isinstance(v, (int, float)) and math.isfinite(float(v))]
    if len(vals) < 2:
        raise ValueError("a repeat spread needs at least two finite values")
    return max(vals) - min(vals)


def noise_threshold(spread: float) -> float:
    return 2.0 * float(spread)


def force_noise(spreads_by_geometry: Mapping[str, float]) -> dict[str, Any]:
    """Largest measured force spread by geometry and the conservative fallback value."""
    clean = {k: float(v) for k, v in spreads_by_geometry.items() if isinstance(v, (int, float))}
    if not clean:
        raise ValueError("no force-noise repeats supplied")
    largest_name = max(clean, key=clean.get)
    return {"by_geometry": clean, "largest": clean[largest_name], "largest_geometry": largest_name,
            "fallback": clean[largest_name]}


def noise_spread_fallback(
    *,
    stack: str,
    stack_anchor_spreads: Mapping[str, Mapping[str, Any]],
    point_a_fallback: float | None = None,
) -> dict[str, Any]:
    """Apply the plan's noise-spread hierarchy for one geometry/metric.

    ``stack_anchor_spreads`` maps anchor name -> {"spread": float, "bar_pass": bool}
    measured at this stack. At point A use the largest spread of anchors that pass
    the bar; if both fail, use the larger spread and flag. At middle/hardest use
    the RapidFOAM anchor spread if it passes, else the supplied point-A fallback.
    """
    usable = {k: float(v["spread"]) for k, v in stack_anchor_spreads.items()
              if isinstance(v, Mapping) and isinstance(v.get("spread"), (int, float))}
    passing = {k: float(v["spread"]) for k, v in stack_anchor_spreads.items()
               if isinstance(v, Mapping) and isinstance(v.get("spread"), (int, float))
               and bool(v.get("bar_pass"))}
    if stack == "A":
        if passing:
            name = max(passing, key=passing.get)
            return {"S": passing[name], "T": 2.0 * passing[name], "source": name, "flagged": False}
        if usable:
            name = max(usable, key=usable.get)
            return {"S": usable[name], "T": 2.0 * usable[name], "source": name,
                    "flagged": True, "note": "both point-A anchors failed the bar"}
        raise ValueError("no point-A anchor spreads")
    rf = stack_anchor_spreads.get("rapidfoam")
    if isinstance(rf, Mapping) and rf.get("bar_pass") and isinstance(rf.get("spread"), (int, float)):
        s = float(rf["spread"])
        return {"S": s, "T": 2.0 * s, "source": "rapidfoam", "flagged": False}
    if point_a_fallback is None:
        raise ValueError(f"{stack} stack needs point-A fallback spread when the RapidFOAM anchor fails")
    s = float(point_a_fallback)
    return {"S": s, "T": 2.0 * s, "source": "point_a_fallback", "flagged": True}


def plateau_choice(
    levels: Sequence[Any],
    metrics_by_level: Mapping[Any, Mapping[str, float]],
    threshold: float,
) -> dict[str, Any]:
    """Choose the next tested level after the smallest settled plateau (one-level margin)."""
    ordered = list(levels)
    if len(ordered) < 2:
        raise ValueError("plateau choice needs at least two tested levels")
    n = len(ordered)
    settled_at = None
    for k in range(n - 1):
        ok = True
        for j in range(k, n - 1):
            a, b = metrics_by_level[ordered[j]], metrics_by_level[ordered[j + 1]]
            for metric in set(a) & set(b):
                if abs(float(a[metric]) - float(b[metric])) > threshold:
                    ok = False
                    break
            if not ok:
                break
        if ok:
            settled_at = k
            break
    if settled_at is None:
        return {"chosen": ordered[-1], "settled_at": None, "settled": False}
    chosen = ordered[min(settled_at + 1, n - 1)]
    return {"chosen": chosen, "settled_at": ordered[settled_at], "settled": True}


def autogap_decision(
    extra_rows: Sequence[Mapping[str, Any]],
    noextra_rows: Sequence[Mapping[str, Any]],
    threshold: float,
    *,
    reference_benchmark: str = "motorbike",
) -> dict[str, Any]:
    """Apply the step-2(b) rule: extra level stays if it keeps the bar and adds <= T skewed faces."""
    def by_bench(rows: Sequence[Mapping[str, Any]]) -> dict[str, Mapping[str, Any]]:
        return {str(r["benchmark"]): r for r in rows if r.get("benchmark") != reference_benchmark}

    ex, no = by_bench(extra_rows), by_bench(noextra_rows)
    if not ex or set(ex) != set(no):
        raise ValueError("auto_gap comparison needs matching non-reference rows for both arms")
    ex_bar = all(bool(r.get("bar_pass")) for r in ex.values())
    no_bar = all(bool(r.get("bar_pass")) for r in no.values())
    if ex_bar:
        adds = [float(ex[b].get("skew_faces_gt4", 0)) - float(no[b].get("skew_faces_gt4", 0))
                for b in sorted(ex)]
        adds_ok = all(d <= threshold for d in adds)
        return {"choice": "extra" if adds_ok else ("noextra" if no_bar else "undecided"),
                "extra_bar": True, "noextra_bar": no_bar, "skew_differences": adds,
                "rule": "bar_ok_and_skew_within_T" if adds_ok else "extra_adds_more_than_T"}
    if no_bar:
        return {"choice": "noextra", "extra_bar": False, "noextra_bar": True,
                "skew_differences": [], "rule": "extra_fails_bar"}
    return {"choice": "undecided", "extra_bar": False, "noextra_bar": False,
            "skew_differences": [], "rule": "neither_clears_bar"}


def midpoint_round(low: int, high: int) -> int:
    """Integer midpoint rounded half-up (e.g. 3 and 10 -> 7)."""
    return int(math.floor((float(low) + float(high)) / 2.0 + 0.5))


def quadratic_contrast(low: float, high: float, mid: float) -> float:
    return 0.5 * (float(low) + float(high)) - float(mid)


def classify_effect(effects: Sequence[float], threshold: float) -> str:
    """Clear positive / clear null / borderline using signed beneficial effect sizes."""
    vals = [float(v) for v in effects]
    if not vals:
        raise ValueError("no effect estimates")
    if any(v < -threshold for v in vals):
        return "borderline"
    if sum(1 for v in vals if v > threshold) >= 2:
        return "clear_positive"
    if all(abs(v) <= threshold for v in vals):
        return "clear_null"
    return "borderline"


def decision_table_action(
    classification: str,
    *,
    kind: str = "main",
    is_gate: bool = False,
    is_categorical: bool = False,
    followup_quadratic: float | None = None,
    followup_effects: Sequence[float] | None = None,
    threshold: float = 0.0,
) -> dict[str, Any]:
    """Return the plan's step-3 action for a clear/borderline term."""
    if is_gate:
        return {"action": "guard_rail", "reason": "gate settings are never optimised for coverage"}
    if classification == "clear_positive":
        return {"action": "step4" if kind == "main" or kind == "2fi" else "report"}
    if classification == "clear_null":
        return {"action": "sourced_value"}
    if kind == "2fi":
        return {"action": "report", "reason": "borderline 2FI has no follow-up"}
    if is_categorical:
        return {"action": "step4", "reason": "borderline categorical/binary enters step4"}
    if followup_quadratic is None or followup_effects is None:
        return {"action": "followup_required", "reason": "third-level midpoint run needed"}
    if abs(followup_quadratic) > threshold and sum(1 for v in followup_effects if v > threshold) >= 2 \
            and not any(v < -threshold for v in followup_effects):
        return {"action": "step4", "reason": "quadratic contrast exceeds T consistently"}
    return {"action": "sourced_value", "reason": "quadratic contrast not established"}


def step4_rank(points: Sequence[Mapping[str, Any]], t_cover: float) -> dict[str, Any]:
    """Rank step-4 points by the worst-coverage objective and declared tie rules.

    Each point has ``name``, ``worst_coverage``, ``mean_coverage``, optional
    ``sourced`` (bool), ``median_mesh_core_hours`` and ``index``.
    """
    if not points:
        return {"ordered": [], "near_best": [], "tied": []}
    best_worst = max(float(p["worst_coverage"]) for p in points)
    near = [p for p in points if float(p["worst_coverage"]) >= best_worst - t_cover]
    best_mean = max(float(p["mean_coverage"]) for p in near)
    tied = [p for p in near if float(p["mean_coverage"]) >= best_mean - t_cover]
    tied.sort(key=lambda p: (0 if p.get("sourced") else 1,
                             float(p.get("median_mesh_core_hours", math.inf)),
                             int(p.get("index", 0))))
    rest = [p for p in near if p not in tied]
    rest.sort(key=lambda p: (-float(p["mean_coverage"]), float(p.get("median_mesh_core_hours", math.inf))))
    outside = sorted([p for p in points if p not in near],
                     key=lambda p: -float(p["worst_coverage"]))
    ordered = tied + rest + outside
    return {"ordered": [p["name"] for p in ordered], "near_best": [p["name"] for p in near],
            "tied": [p["name"] for p in tied], "best_worst_coverage": best_worst,
            "best_mean_coverage": best_mean}


def force_difference(base: Mapping[str, Mapping[str, float]],
                     other: Mapping[str, Mapping[str, float]]) -> dict[str, float]:
    """Absolute CD/CL differences keyed by geometry (only common keys)."""
    out: dict[str, float] = {}
    for case in sorted(set(base) & set(other)):
        for metric in ("cd", "cl"):
            if metric in base[case] and metric in other[case]:
                out[f"{case}:{metric}"] = abs(float(other[case][metric]) - float(base[case][metric]))
    return out


def step7_compare(
    baseline: Mapping[str, Mapping[str, float]],
    other: Mapping[str, Mapping[str, float]],
    threshold_force: float,
    *,
    baseline_diverged: bool = False,
    other_diverged: bool = False,
) -> dict[str, Any]:
    diffs = force_difference(baseline, other)
    exceeded = sorted(k for k, v in diffs.items() if v > threshold_force)
    return {"differences": diffs, "exceeded": exceeded,
            "exceeds_threshold": bool(exceeded),
            "any_diverged": bool(baseline_diverged or other_diverged),
            "force_comparison_usable": not (baseline_diverged or other_diverged)}


def step8_robustness_pass(
    runs: Sequence[Mapping[str, Any]], *,
    reference_benchmark: str = "motorbike",
) -> dict[str, Any]:
    decision = [r for r in runs if r.get("benchmark") != reference_benchmark]
    failed = [r.get("benchmark", "?") for r in decision
              if r.get("diverged") or not r.get("converged")]
    return {"pass": not failed, "failed": failed,
            "checked": len(decision), "reference": len(runs) - len(decision)}


def step9_decision(
    effects: Sequence[float],
    threshold_force: float,
    *,
    bar_pass_low: bool,
    bar_pass_high: bool,
) -> dict[str, Any]:
    """Join the search only if both levels pass the bar and a main/2FI effect exceeds T_force."""
    if not (bar_pass_low and bar_pass_high):
        failed = [name for name, ok in (("low", bar_pass_low), ("high", bar_pass_high)) if not ok]
        return {"join_search": False, "reason": "level_fails_bar", "failed_levels": failed}
    moves = [abs(float(v)) for v in effects]
    if any(v > threshold_force for v in moves):
        return {"join_search": True, "reason": "effect_exceeds_T_force"}
    return {"join_search": False, "reason": "effect_within_T_force"}


__all__ = [
    "autogap_decision",
    "classify_effect",
    "decision_table_action",
    "force_difference",
    "force_noise",
    "midpoint_round",
    "noise_spread_fallback",
    "noise_threshold",
    "plateau_choice",
    "quadratic_contrast",
    "repeat_spread",
    "step4_rank",
    "step7_compare",
    "step8_robustness_pass",
    "step9_decision",
]
