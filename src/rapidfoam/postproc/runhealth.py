"""Run-health diagnostics: are the averaged forces settled, and is the solver clean?

Three checks the convergence monitor's 200-iteration ``±%`` cannot make:

* :func:`force_trend` — whether the *averaged* value is still drifting over a
  longer span (the Ahmed 0°/12.5° runs had ε 0.09–0.12 % yet their drag still
  trended 1.2–1.3 % over the last 1000 iterations), and how far the
  average moves between 50-iteration blocks of the averaging window (an
  uncertainty band for oscillating values such as DrivAer's lift).
* :func:`parse_bounding` — how often the turbulence model had to clip negative
  ``k``/``omega`` ("bounding" in the solver log). Healthy runs clip only during
  start-up (Ahmed 25°: last at iteration 44); clipping that persists to the end
  points at bad cells (DrivAer ``standard``: every iteration up to 2500).
* :func:`assess_run` — one verdict from the run outcome, mesh, surface and the
  two checks above. *Usable* uses exactly the rule of
  :func:`rapidfoam.postproc.summary.evaluate_case` (shared helpers), so the
  Studio and the benchmark scoring never disagree; everything else is a warning.
"""

from __future__ import annotations

import math
import re
import statistics
from typing import Any, Optional, Sequence

from rapidfoam.postproc.summary import is_usable, mesh_fatal_issues, run_status

_TIME_RE = re.compile(r"^Time = ([0-9.eE+\-]+)\s*$")
_BOUNDING_RE = re.compile(r"^bounding (\w+),")


def force_trend(
    values: Sequence[Optional[float]],
    window: int = 200,
    span: int = 1000,
    blocks: int = 4,
    steady_pct: float = 0.5,
    warn_pct: float = 2.0,
    scale_floor: float = 0.0,
) -> dict[str, Any]:
    """Drift and block spread of a force history's trailing-window mean.

    ``drift_pct`` is the least-squares trend of the raw values over the last
    ``span`` iterations — capped at half the run, so a run that converged early
    is not judged on its start-up transient — expressed as the change over that
    span, in % of the current ``window`` mean. ``direction`` is ``steady`` below
    ``steady_pct``; ``level`` is ``ok`` (steady), ``info`` (a slow drift, common
    in steady RANS and shown for information) or ``warn`` (``|drift| >= warn_pct``).
    The 0.5 % and 2 % defaults were set from the recorded benchmark runs: Ahmed
    0°/12.5° drag drifts 1.2–1.3 % per 1000 iterations without changing any
    verdict (info), while the values already known to be unsettled — Ahmed 0° and
    35° downforce, DrivAer lift, the Tyrrell drags — drift 2.2–5.1 % (warn).

    ``spread`` is half the range of the means of ``blocks`` equal blocks of the
    last window: how much the reported average depends on which part of the
    window is used. It is a band, not a statistical confidence interval.

    ``scale_floor`` floors the denominator so a near-zero mean (a body making
    almost no downforce) does not inflate the percentages; callers pass
    0.25 × |mean drag| for downforce, as the convergence monitor does.
    """
    finite = [float(v) for v in values if v is not None and math.isfinite(v)]
    n = len(finite)
    minimum = 2 * window
    if window < blocks * 2 or n < minimum:
        return {"available": False, "note": f"needs at least {minimum} iterations ({n} so far)"}

    used = min(span, n // 2)
    tail = finite[-used:]
    mean_x = (used - 1) / 2.0
    mean_y = statistics.mean(tail)
    denom = sum((x - mean_x) ** 2 for x in range(used))
    slope = sum((x - mean_x) * (y - mean_y) for x, y in enumerate(tail)) / denom
    now = finite[-window:]
    mean_now = statistics.mean(now)
    scale = max(abs(mean_now), abs(scale_floor))
    if scale <= 0:
        return {"available": False, "note": "mean is zero"}
    drift_pct = slope * used / scale * 100.0
    if abs(drift_pct) < steady_pct:
        direction, level = "steady", "ok"
    else:
        direction = "rising" if drift_pct > 0 else "falling"
        level = "warn" if abs(drift_pct) >= warn_pct else "info"

    size = window // blocks
    block_means = [statistics.mean(now[k * size:(k + 1) * size]) for k in range(blocks)]
    spread = (max(block_means) - min(block_means)) / 2.0
    return {
        "available": True,
        "mean": mean_now,
        "drift_pct": round(drift_pct, 3),
        "span": used,
        "direction": direction,
        "level": level,
        "steady_pct": steady_pct,
        "warn_pct": warn_pct,
        "spread": spread,
        "spread_pct": round(spread / scale * 100.0, 3),
        "window": window,
        "blocks": blocks,
    }


def parse_bounding(log_text: str, startup: int = 100, recent: int = 100) -> dict[str, Any]:
    """Count turbulence-model clipping ("bounding k/omega") in a solver log.

    ``persistent`` is True when clipping happened within the last ``recent``
    iterations of a run past ``startup`` iterations — i.e. it did not die out
    after start-up. ``partial`` is True when the text does not start at the first
    iteration (a log tail), so ``events`` counts only the iterations it covers.
    """
    current: Optional[float] = None
    first_time: Optional[float] = None
    events = 0
    fields: dict[str, int] = {}
    iterations: set[float] = set()
    for raw in log_text.splitlines():
        line = raw.strip()
        match = _TIME_RE.match(line)
        if match:
            try:
                current = float(match.group(1))
            except ValueError:
                continue
            if first_time is None:
                first_time = current
            continue
        match = _BOUNDING_RE.match(line)
        if match and current is not None:
            events += 1
            name = match.group(1)
            fields[name] = fields.get(name, 0) + 1
            iterations.add(current)

    latest = current
    last = max(iterations) if iterations else None
    recent_count = (
        sum(1 for it in iterations if it > latest - recent) if latest is not None else 0
    )
    persistent = bool(
        last is not None and latest is not None and latest > startup
        and last > startup and last > latest - recent
    )
    return {
        "available": latest is not None,
        "events": events,
        "fields": dict(sorted(fields.items())),
        "iterations_with_bounding": len(iterations),
        "first_iteration": min(iterations) if iterations else None,
        "last_iteration": last,
        "latest_iteration": latest,
        "recent_window": recent,
        "recent_iterations_with_bounding": recent_count,
        "startup": startup,
        "persistent": persistent,
        "partial": bool(first_time is not None and first_time > 1),
        "log_first_iteration": first_time,
    }


def _check(name: str, state: str, detail: str) -> dict[str, str]:
    return {"name": name, "state": state, "detail": detail}


def _fmt_pct(value: float) -> str:
    return f"{value:+.2f} %"


def assess_run(
    *,
    monitor: Optional[dict[str, Any]],
    forces_available: bool,
    converged: bool,
    iterations: int,
    latest_iteration: Optional[float],
    end_time: Optional[float],
    mesh: Optional[dict[str, Any]],
    surface: Optional[dict[str, Any]],
    trend: Optional[dict[str, dict[str, Any]]] = None,
    bounding: Optional[dict[str, Any]] = None,
    yplus_missed: Sequence[str] = (),
) -> dict[str, Any]:
    """One trust verdict for a run, with the checks behind it.

    ``usable`` and ``status`` follow :func:`evaluate_case` exactly. The verdict
    is ``not_usable`` (a blocker), ``running`` (no blocker yet, run unfinished),
    ``usable_with_warnings`` or ``usable``. Each check carries a state
    (``ok``/``warn``/``fail``/``info``/``na``) and a sentence for the user.
    """
    mesh = mesh or {}
    surface = surface or {}
    trend = trend or {}
    mon_state = monitor.get("status") if isinstance(monitor, dict) else None
    status = run_status(mon_state, converged, forces_available, iterations, latest_iteration, end_time)
    fatal = mesh_fatal_issues(mesh)
    surface_available = bool(surface.get("available"))
    surface_ok = (not surface_available) or bool(surface.get("ok"))
    usable = is_usable(status, forces_available, fatal, surface_ok)

    checks: list[dict[str, str]] = []
    # 1. Run outcome.
    if status == "diverged":
        at = monitor.get("iteration") if isinstance(monitor, dict) else None
        checks.append(_check("Run outcome", "fail", f"diverged{f' at iteration {at}' if at else ''}"))
    elif status == "converged":
        checks.append(_check("Run outcome", "ok", "forces converged (monitor criterion met)"))
    elif status == "completed":
        checks.append(_check(
            "Run outcome", "warn",
            "stopped at the iteration limit without meeting the convergence criterion",
        ))
    elif status == "incomplete":
        limit = f" of {end_time:g}" if end_time else ""
        checks.append(_check("Run outcome", "info", f"running: iteration {latest_iteration or 0:g}{limit}"))
    else:
        checks.append(_check("Run outcome", "fail", "no force data"))

    # 2. Mesh.
    if not mesh.get("available"):
        checks.append(_check("Mesh", "na", "no checkMesh report"))
    elif fatal:
        checks.append(_check("Mesh", "fail", "; ".join(fatal)))
    elif mesh.get("verdict") in ("bad", "marginal"):
        checks.append(_check("Mesh", "warn", f"rated {mesh.get('verdict')} but no fatal defect"))
    else:
        checks.append(_check("Mesh", "ok", f"rated {mesh.get('verdict', 'ok')}"))

    # 3. Surface (STL) integrity.
    if not surface_available:
        checks.append(_check("Surface", "na", "no surfaceCheck report"))
    elif not surface_ok:
        issues = surface.get("issues") or ["surface check failed"]
        checks.append(_check("Surface", "fail", "; ".join(str(i) for i in issues)))
    else:
        checks.append(_check("Surface", "ok", "STL passed surfaceCheck"))

    # 4. Averaged forces settled (drift) and their spread.
    for key, label in (("drag", "Drag average"), ("downforce", "Downforce average")):
        info = trend.get(key) or {}
        if not info.get("available"):
            checks.append(_check(label, "na", info.get("note", "not enough iterations yet")))
            continue
        detail = (
            f"trend {_fmt_pct(info['drift_pct'])} over the last {info['span']} iterations "
            f"({info['direction']}); block spread ±{info['spread_pct']:.2f} %"
        )
        state = info.get("level", "ok")
        checks.append(_check(label, state, detail))

    # 5. Turbulence-model clipping.
    if not bounding or not bounding.get("available"):
        checks.append(_check("Turbulence clipping", "na", "no solver log"))
    elif bounding.get("persistent"):
        checks.append(_check(
            "Turbulence clipping", "warn",
            f"k/omega still clipped in {bounding['recent_iterations_with_bounding']} of the last "
            f"{bounding['recent_window']} iterations (last at {bounding['last_iteration']:g}); "
            f"usually bad cells",
        ))
    elif bounding.get("last_iteration") is not None:
        checks.append(_check(
            "Turbulence clipping", "ok",
            f"only during start-up (last at iteration {bounding['last_iteration']:g})",
        ))
    elif bounding.get("partial") and bounding.get("log_first_iteration") is not None:
        checks.append(_check(
            "Turbulence clipping", "ok",
            f"none since iteration {bounding['log_first_iteration']:g} (earlier log not read)",
        ))
    else:
        checks.append(_check("Turbulence clipping", "ok", "none"))

    # 6. Near-wall y+ against its target.
    if yplus_missed:
        checks.append(_check("y+ target", "warn", "off target on " + ", ".join(yplus_missed)))

    blockers = [c for c in checks if c["state"] == "fail"]
    warnings = [c for c in checks if c["state"] == "warn"]
    if not usable:
        verdict = "not_usable"
    elif status == "incomplete":
        verdict = "running"
    elif warnings:
        verdict = "usable_with_warnings"
    else:
        verdict = "usable"
    return {
        "verdict": verdict,
        "usable": usable,
        "status": status,
        "blockers": [f"{c['name']}: {c['detail']}" for c in blockers],
        "warnings": [f"{c['name']}: {c['detail']}" for c in warnings],
        "checks": checks,
    }


__all__ = ["assess_run", "force_trend", "parse_bounding"]
