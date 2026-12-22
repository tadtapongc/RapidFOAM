"""Residual / solver / y+ parsing and summarisation (no FastAPI imports)."""

from __future__ import annotations

import asyncio
import base64
import binascii
import copy
import json
import logging
import math
import re
import shlex
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Optional

from rapidfoam.config import DEFAULT_CONFIG
from rapidfoam.core import caseconfig
from rapidfoam.web.ssh_client import SINCE_SUFFIX
from rapidfoam.web.state import ssh_client

log = logging.getLogger("rapidfoam.web")


_RESIDUAL_RE = re.compile(
    r"Solving for (p|Ux|Uy|Uz|k|omega|epsilon|nuTilda),\s+Initial residual\s+=\s+([0-9\.eE\+\-]+)",
    re.IGNORECASE,
)

# Canonical residual field names. Anything unrecognised is kept verbatim so a
# field is never silently relabelled (the historical epsilon -> omega bug).
_RESIDUAL_VAR_NAMES = {
    "p": "p", "ux": "Ux", "uy": "Uy", "uz": "Uz",
    "k": "k", "omega": "omega", "epsilon": "epsilon", "nutilda": "nuTilda",
}


def parse_residuals_from_log(log_text: str) -> dict[float, dict[str, float]]:
    """Extract initial residuals from OpenFOAM solver log text."""
    rows: dict[float, dict[str, float]] = {}
    current_iter: Optional[float] = None
    previous: Optional[float] = None
    for raw in log_text.splitlines():
        line = raw.strip()
        if not line:
            continue
        # Anchored match, so "ExecutionTime ="/"ClockTime =" are not mistaken
        # for the iteration counter.
        time_match = _LOG_TIME_RE.match(line)
        if time_match:
            try:
                current_iter = float(time_match.group(1))
            except ValueError:
                current_iter = None
            # A restarted/requeued run supersedes the old trajectory from here on.
            if current_iter is not None and previous is not None and current_iter <= previous:
                rows = {key: value for key, value in rows.items() if key < round(current_iter, 8)}
            previous = current_iter
            continue
        if current_iter is None or current_iter <= 0:
            continue
        match = _RESIDUAL_RE.search(line)
        if not match:
            continue
        var = _RESIDUAL_VAR_NAMES.get(match.group(1).lower(), match.group(1))
        t_key = round(current_iter, 8)
        entry = rows.setdefault(t_key, {})
        # Keep the FIRST residual for each variable in this time-step (initial residual)
        if var not in entry:
            try:
                val = float(match.group(2))
            except ValueError:
                continue
            if math.isfinite(val) and val > 0:
                entry[var] = val
    return rows


def parse_solver_info_text(content: str) -> dict[float, dict[str, float]]:
    """Parse tabulated residuals from solverInfo.dat or residuals.dat."""
    headers: list[str] = []
    rows: dict[float, dict[str, float]] = {}
    segment_started = False
    for line in content.splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith("#"):
            if "Time" in line:
                # Each file of a restarted run starts with its own header: its first row
                # supersedes whatever an earlier segment wrote from that time on.
                headers = line.strip("# \t\r\n").split()
                segment_started = False
            continue
        if not headers:
            continue
        parts = line.split()
        if not parts:
            continue
        try:
            t = float(parts[0])
        except ValueError:
            continue
        t_key = round(t, 8)
        if not segment_started:
            rows = {k: v for k, v in rows.items() if k < t_key}
            segment_started = True
        row: dict[str, float] = {}
        for i, h in enumerate(headers):
            if i < len(parts):
                try:
                    val = float(parts[i])
                    if math.isfinite(val) and val > 0:
                        row[h] = val
                except ValueError:
                    pass
        rows[t_key] = row
    return rows



def parse_solver_equations(content: str) -> dict[str, dict[str, Any]]:
    """Per-equation diagnostics from the last ``solverInfo.dat`` row.

    Returns ``{equation: {final, iters, converged, solver}}`` for Ux/Uy/Uz/k/
    omega/p — the final residual, linear iterations, convergence flag and
    solver name the residuals series drops. Empty when the table is absent.
    """
    headers: list[str] = []
    last: list[str] = []
    for raw in content.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#"):
            if "Time" in line:
                headers = line.strip("# \t\r\n").split()
            continue
        if headers:
            parts = line.split()
            if len(parts) >= len(headers):
                last = parts
    if not headers or not last:
        return {}
    row = dict(zip(headers, last))

    def num(key: str) -> Optional[float]:
        try:
            value = float(row[key])
        except (KeyError, ValueError):
            return None
        return value if math.isfinite(value) else None

    equations: dict[str, dict[str, Any]] = {}
    for equation, final_key, iters_key, converged_key, solver_key in (
        ("Ux", "Ux_final", "Ux_iters", "U_converged", "U_solver"),
        ("Uy", "Uy_final", "Uy_iters", "U_converged", "U_solver"),
        ("Uz", "Uz_final", "Uz_iters", "U_converged", "U_solver"),
        ("k", "k_final", "k_iters", "k_converged", "k_solver"),
        ("omega", "omega_final", "omega_iters", "omega_converged", "omega_solver"),
        ("p", "p_final", "p_iters", "p_converged", "p_solver"),
    ):
        final = num(final_key)
        iters = num(iters_key)
        if final is None and iters is None:
            continue
        equations[equation] = {
            "final": final,
            "iters": int(iters) if iters is not None else None,
            "converged": str(row.get(converged_key, "")).lower() == "true",
            "solver": row.get(solver_key) or None,
        }
    return equations



_SOLVE_ITERS_RE = re.compile(r"Solving for (\w+),.*?No Iterations\s+(\d+)")
_CONTINUITY_RE = re.compile(
    r"time step continuity errors\s*:.*?global\s*=\s*([0-9.eE+\-]+).*?cumulative\s*=\s*([0-9.eE+\-]+)"
)
_EXEC_TIME_RE = re.compile(r"ExecutionTime\s*=\s*([0-9.eE+\-]+)\s*s")
_LOG_TIME_RE = re.compile(r"^Time = ([0-9.eE+\-]+)")


def parse_solver_diagnostics_from_log(log_text: str) -> dict[float, dict[str, Any]]:
    """Extract per-iteration continuity, linear-solver effort, and timing from a log.

    Reads the ``time step continuity errors``, ``No Iterations``, and
    ``ExecutionTime`` entries that map to the current ``Time =`` step.
    """
    rows: dict[float, dict[str, Any]] = {}
    current: Optional[float] = None
    previous: Optional[float] = None
    for raw in log_text.splitlines():
        line = raw.strip()
        if not line:
            continue
        match = _LOG_TIME_RE.match(line)
        if match:
            try:
                current = float(match.group(1))
            except ValueError:
                current = None
            if current is not None and previous is not None and current <= previous:
                # A restarted run supersedes the old trajectory from here on.
                rows = {key: value for key, value in rows.items() if key < round(current, 8)}
            previous = current
            continue
        if current is None or current <= 0:
            continue
        key = round(current, 8)
        row = rows.setdefault(
            key,
            {
                "time": current,
                "linear_iters": 0,
                "linear_iters_max": 0,
                "continuity_global": None,
                "continuity_cumulative": None,
                "execution_time": None,
            },
        )
        match = _SOLVE_ITERS_RE.search(line)
        if match:
            iterations = int(match.group(2))
            row["linear_iters"] += iterations
            row["linear_iters_max"] = max(row["linear_iters_max"], iterations)
        match = _CONTINUITY_RE.search(line)
        if match:
            row["continuity_global"] = float(match.group(1))
            row["continuity_cumulative"] = float(match.group(2))
        match = _EXEC_TIME_RE.search(line)
        if match:
            row["execution_time"] = float(match.group(1))
    return rows


def _read_yplus_texts(texts: list[str]) -> dict[str, dict[str, float]]:
    """Parse y+ data directly from text segments (no temp files)."""
    rows: dict[str, dict[str, float]] = {}
    for text in texts:
        for line in text.splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            parts = line.split()
            if len(parts) < 5:
                continue
            try:
                time = float(parts[0])
                lo = float(parts[2])
                hi = float(parts[3])
                avg = float(parts[4])
            except ValueError:
                continue
            if not math.isfinite(time):
                continue
            patch = parts[1]
            prev = rows.get(patch)
            if prev is None or time >= prev.get("time", -math.inf):
                rows[patch] = {"min": lo, "max": hi, "average": avg, "time": time}
    return rows


def _summarise_yplus(
    data: dict[str, dict[str, float]],
    target: Optional[float],
) -> dict[str, Any]:
    """Attach realised y+ to a target and flag patches that miss it.

    Delegates the regime-aware verdict to ``postproc.yplus.check_yplus_target``
    so the Studio and ``read_forces.py --yplus`` agree, then adapts it to the
    compact JSON shape the panel consumes.
    """
    if not data:
        return {"available": False}
    from rapidfoam.postproc.yplus import check_yplus_target

    summary = check_yplus_target(data, target)
    if not summary.get("available"):
        return {"available": False}

    per_patch: dict[str, dict[str, Any]] = {}
    for patch, stats in summary["patches"].items():
        avg = stats.get("average")
        entry: dict[str, Any] = {
            "min": stats.get("min"),
            "max": stats.get("max"),
            "average": avg,
            "status": stats.get("status"),
        }
        if target and target > 0 and isinstance(avg, (int, float)) and math.isfinite(avg):
            ratio = avg / target
            entry["ratio"] = round(ratio, 3)
            entry["ok"] = stats.get("status") in ("on_target", "acceptable")
        per_patch[patch] = entry

    # Without a configured target the panel reports realised values only, so no
    # patch is listed as "missed" (matching the previous contract).
    missed = list(summary.get("off_target", [])) if target else []
    return {
        "available": True,
        "target": target,
        "band": summary.get("band"),
        "patches": per_patch,
        "missed": missed,
        "note": summary.get("note", ""),
    }




# ---- moved from web/server.py (Phase 6c) ----
def _read_text_files(paths: list[Path]) -> list[str]:
    """Read a list of files into memory, skipping unreadable entries."""
    segments: list[str] = []
    for path in paths:
        try:
            segments.append(path.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            pass
    return segments


async def _read_remote_bundle(
    specs: list[tuple[str, Optional[int]]], report: Optional[dict] = None, timeout: Optional[float] = None,
) -> dict[str, str]:
    """Read many remote files with a single SSH command (see read_remote_bundle).

    ``timeout`` replaces the default limits for a read that may take long on a slow link.
    """
    limit = timeout or _REMOTE_BUNDLE_TIMEOUT
    ssh_limit = {"timeout": timeout} if timeout else {}
    if not ssh_client.is_connected:
        if report is not None:
            report.clear()
            report.update({"ok": False, "reason": "not connected"})
        return {}
    if not specs:
        return {}
    try:
        return await asyncio.wait_for(
            asyncio.to_thread(ssh_client.read_remote_bundle, specs, report=report, **ssh_limit),
            timeout=limit,
        )
    except asyncio.TimeoutError:
        log.warning("Remote bundle read timed out after %ss", limit)
        if report is not None:
            report.clear()
            report.update({"ok": False, "reason": f"timed out after {limit:.0f}s"})
        return {}
    except Exception as exc:
        log.warning("Remote bundle read failed: %s", exc)
        if report is not None:
            report.clear()
            report.update({"ok": False, "reason": str(exc)[:200]})
        return {}


def _sorted_segments(bundle: dict[str, str], suffix: str, contain: str | None = None) -> list[str]:
    """Select bundle entries ending with ``suffix`` (and containing ``contain``).

    ``contain`` disambiguates the combined ``forces`` output from the per-part
    ``forces_<part>`` outputs, which share the same ``/force.dat`` suffix.
    """
    paths = [
        path for path in bundle
        if path.endswith(suffix) and (contain is None or contain in path)
    ]
    paths.sort(key=_time_dir_key)
    return [bundle[path] for path in paths]


def _per_part_forces(
    parts_segments: dict[str, list[str]],
    drag_idx: int,
    drag_sign: int,
    df_idx: int,
    df_sign: int,
    sym_scale: float,
    total_drag: Optional[float] = None,
    total_downforce: Optional[float] = None,
) -> dict[str, dict[str, Any]]:
    """Trailing-window drag/downforce per component (forces_<part> outputs)."""
    from rapidfoam.postproc.forces import (
        normalize_component_columns,
        parse_tabular_dat,
        window_stats,
    )

    drag_axis = "xyz"[drag_idx]
    df_axis = "xyz"[df_idx]
    drag_key = f"total_{drag_axis}"
    df_key = f"total_{df_axis}"
    drag_p_key = f"pressure_{drag_axis}"
    drag_v_key = f"viscous_{drag_axis}"
    df_p_key = f"pressure_{df_axis}"
    df_v_key = f"viscous_{df_axis}"

    def _avg_col(cols: dict[str, list[float]], key: str, sign: int) -> Optional[float]:
        values = cols.get(key)
        if not values:
            return None
        avg, _ = window_stats([v * sign * sym_scale for v in values])
        return round(avg, 3) if avg is not None else None

    result: dict[str, dict[str, Any]] = {}
    for part, segments in parts_segments.items():
        times, rows, header = parse_tabular_dat(segments)
        cols = normalize_component_columns(rows, header)
        if not times or drag_key not in cols or df_key not in cols:
            continue
        drags = [value * drag_sign * sym_scale for value in cols[drag_key]]
        downforces = [value * df_sign * sym_scale for value in cols[df_key]]
        drag_avg, drag_pct = window_stats(drags)
        df_avg, df_pct = window_stats(downforces)
        drag_share = (
            round(100.0 * drag_avg / total_drag, 1)
            if drag_avg is not None and total_drag is not None and abs(total_drag) > 1e-6
            else None
        )
        df_share = (
            round(100.0 * df_avg / total_downforce, 1)
            if df_avg is not None and total_downforce is not None and abs(total_downforce) > 1e-6
            else None
        )
        result[part] = {
            "drag": round(drag_avg, 3) if drag_avg is not None else None,
            "downforce": round(df_avg, 3) if df_avg is not None else None,
            "ld": round(abs(df_avg / drag_avg), 2)
            if drag_avg not in (None, 0) and df_avg is not None else None,
            "drag_pct": round(drag_pct, 3) if drag_pct is not None else None,
            "downforce_pct": round(df_pct, 3) if df_pct is not None else None,
            "drag_pressure": _avg_col(cols, drag_p_key, drag_sign),
            "drag_viscous": _avg_col(cols, drag_v_key, drag_sign),
            "downforce_pressure": _avg_col(cols, df_p_key, df_sign),
            "downforce_viscous": _avg_col(cols, df_v_key, df_sign),
            "drag_share_pct": drag_share,
            "downforce_share_pct": df_share,
            "iterations": len(times),
        }
    return result


def parse_stage_timing(text: str, n_procs: Optional[int] = None) -> dict[str, Any]:
    """Parse ``log.timing`` stage epoch markers into mesh/solver wall durations and core-hours."""
    marks: dict[str, float] = {}
    for line in (text or "").splitlines():
        parts = line.strip().split()
        if len(parts) < 2:
            continue
        try:
            marks[parts[0]] = float(parts[1])
        except ValueError:
            continue

    def _delta(start_key: str, end_key: str) -> Optional[float]:
        s = marks.get(start_key)
        e = marks.get(end_key)
        if s is None or e is None or e < s:
            return None
        return round(e - s, 1)

    mesh_s = _delta("mesh_start", "mesh_end")
    solver_s = _delta("solver_start", "solver_end")
    end_mark = marks.get("solver_end") or marks.get("mesh_end")
    total_s: Optional[float] = None
    if "job_start" in marks and end_mark is not None and end_mark >= marks["job_start"]:
        total_s = round(end_mark - marks["job_start"], 1)
    elif mesh_s is not None or solver_s is not None:
        total_s = round((mesh_s or 0.0) + (solver_s or 0.0), 1)

    core_hours: Optional[float] = None
    if total_s is not None and n_procs and n_procs > 0:
        core_hours = round(total_s * float(n_procs) / 3600.0, 2)

    return {
        "available": any(v is not None for v in (mesh_s, solver_s, total_s)),
        "mesh_seconds": mesh_s,
        "solver_seconds": solver_s,
        "total_seconds": total_s,
        "core_hours": core_hours,
    }


def summarize_run_recipe(
    case_cfg: Optional[dict[str, Any]],
    timing: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """Compact case recipe + stage timing summary for the Telemetry header strip."""
    cfg = case_cfg if isinstance(case_cfg, dict) else {}
    parallel = cfg.get("parallel") if isinstance(cfg.get("parallel"), dict) else {}
    flow = cfg.get("flow") if isinstance(cfg.get("flow"), dict) else {}
    turb = cfg.get("turbulence") if isinstance(cfg.get("turbulence"), dict) else {}
    mesh_params = cfg.get("mesh_params") if isinstance(cfg.get("mesh_params"), dict) else {}
    layers = cfg.get("layers") if isinstance(cfg.get("layers"), dict) else {}
    schemes = cfg.get("schemes") if isinstance(cfg.get("schemes"), dict) else {}
    domain = cfg.get("domain") if isinstance(cfg.get("domain"), dict) else {}
    blockage = cfg.get("domain_blockage") if isinstance(cfg.get("domain_blockage"), dict) else {}

    n_procs = parallel.get("n_procs")
    try:
        n_procs_int = int(n_procs) if n_procs is not None else None
    except (TypeError, ValueError):
        n_procs_int = None

    blockage_pct: Optional[float] = None
    if isinstance(blockage.get("blockage"), (int, float)):  # measured by the case builder
        blockage_pct = round(float(blockage["blockage"]) * 100.0, 2)
    elif isinstance(domain.get("blockage"), (int, float)):
        blockage_pct = round(float(domain["blockage"]) * 100.0, 2)

    grading_info = mesh_params.get("grading_info")
    grading_label: Optional[str] = None
    if isinstance(grading_info, dict) and grading_info.get("mode"):
        mode = str(grading_info["mode"])
        ratio = grading_info.get("ratio")
        if mode == "core" and isinstance(ratio, (int, float)):
            grading_label = f"core R={ratio:g}"
        else:
            grading_label = mode
    elif mesh_params.get("grading") in (None, False, "off", "uniform"):
        grading_label = "uniform" if mesh_params else None
    elif isinstance(mesh_params.get("grading"), str):
        grading_label = mesh_params["grading"]

    base_cell = mesh_params.get("base_cell_size")
    base_cell_m = round(float(base_cell), 4) if isinstance(base_cell, (int, float)) and base_cell > 0 else None

    y_plus_target = layers.get("y_plus_target")
    y_plus_val = round(float(y_plus_target), 1) if isinstance(y_plus_target, (int, float)) else None

    div_u_raw = schemes.get("div_U")
    div_u: Optional[str] = None
    if isinstance(div_u_raw, str) and div_u_raw.strip():
        div_u = div_u_raw.strip().replace("bounded Gauss ", "").replace("Gauss ", "")

    timing_info = timing if isinstance(timing, dict) else {"available": False}
    available = bool(cfg) or bool(timing_info.get("available"))
    return {
        "available": available,
        "fidelity": cfg.get("fidelity"),
        "n_procs": n_procs_int,
        "turbulence_model": turb.get("model"),
        "ground_mode": flow.get("ground_mode"),
        "blockage_pct": blockage_pct,
        "grading": grading_label,
        "base_cell_m": base_cell_m,
        "y_plus_target": y_plus_val,
        "two_pass": layers.get("two_pass") if "two_pass" in layers else None,
        "div_u": div_u,
        "timing": timing_info,
    }


def _time_dir_key(path: str) -> float:
    try:
        return float(Path(path).parent.name)
    except ValueError:
        return 0.0


# Short-lived cache so the forces/residuals/solver/mesh/surface endpoints share
# one remote read per poll instead of issuing separate SSH command batches. Reads
# are single-flighted per case (one task per key) so concurrent callers
# await the same read rather than each firing an SSH command on the shared,
# serialised session. Empty/failed reads are cached briefly so a poll does not
# repeat a slow/failing command on every endpoint.
_REMOTE_TELEMETRY_TTL = 2.5
_REMOTE_TELEMETRY_EMPTY_TTL = 1.0
# How long a telemetry request waits for a remote bundle read, so a stalled SSH
# command cannot hang it (the page gives up after 15 s).
_REMOTE_BUNDLE_TIMEOUT = 12.0
# How long the read itself may take. It goes on after the request stopped waiting, and a
# later poll picks up its result: on a slow link a read restarted every 12 s never finishes.
_REMOTE_READ_TIMEOUT = 60.0
# Failed reads that are answers about the case or the setup, not a connection problem.
_REMOTE_DEFINITE_REASONS = ("no matching files", "remote repo not found")


def _remote_telemetry_key(case_name: str) -> str:
    return f"{ssh_client.host}|{ssh_client.remote_repo_path}|{case_name}"


class _RemoteEntry:
    """Per-case cache slot: last bundle + freshness + the running read + incremental file state."""

    __slots__ = ("bundle", "fetched_at", "ttl", "task", "started_at", "status", "files")

    def __init__(self) -> None:
        self.bundle: dict[str, str] = {}
        self.fetched_at = 0.0
        self.ttl = 0.0
        self.task: Optional[asyncio.Task] = None
        self.started_at = 0.0
        self.status: dict[str, Any] = {}
        self.files: dict[str, _GrowingFile] = {}


# Incremental reads of the files a run only appends to (force.dat, solverInfo.dat, the solver
# log...). A 4,000-iteration case re-sent ~6.6 MB on every 5 s poll; now a poll asks each such
# file only for the bytes past what it already holds, and merges them here, so consumers still
# see whole files. Every partial read starts this many bytes early: the overlap must equal the
# bytes already held, otherwise the file was replaced (a new run) and is read whole again.
_SINCE_OVERLAP_BYTES = 1024


class _GrowingFile:
    """What is held of one append-only remote file: its merged text and where it ended."""

    __slots__ = ("size", "text", "tail", "exact")

    def __init__(self, size: int, text: str, tail: bytes, exact: bool) -> None:
        self.size = size  # remote size in bytes when last read
        self.text = text  # merged content (capped to the spec's tail lines)
        self.tail = tail  # last _SINCE_OVERLAP_BYTES bytes of the file, to check the overlap
        # False when the text may not stand for the bytes (see _transport_safe): the next read
        # of that file is then a whole one, as before incremental reads.
        self.exact = exact


# Characters the bundle transport does not carry byte for byte: str.splitlines() in the
# bundle parser turns these line breaks into "\n", and U+FFFD marks bytes that were not UTF-8
# (or a character cut at the size boundary). Text without them re-encodes to the exact bytes.
_UNSAFE_TRANSPORT_CHARS = re.compile("[\r\x0b\x0c\x1c\x1d\x1e\x85\u2028\u2029\ufffd]")


def _transport_safe(text: str) -> bool:
    return _UNSAFE_TRANSPORT_CHARS.search(text) is None


def _tail_lines(text: str, lines: int) -> str:
    """The last ``lines`` lines of ``text``, like ``tail -n``."""
    end = len(text) - 1 if text.endswith("\n") else len(text)
    pos = end
    for _ in range(lines):
        pos = text.rfind("\n", 0, pos)
        if pos < 0:
            return text
    return text[pos + 1:]


def _since_offsets(files: dict[str, _GrowingFile]) -> dict[str, tuple[int, int]]:
    """``{path: (size, offset)}`` to send with mode ``"since"`` specs."""
    known: dict[str, tuple[int, int]] = {}
    for path, state in files.items():
        if state.exact and state.size > _SINCE_OVERLAP_BYTES:
            known[path] = (state.size, state.size - _SINCE_OVERLAP_BYTES)
    return known


def _merge_since(
    files: dict[str, _GrowingFile], raw: dict[str, str], ok: bool,
) -> tuple[dict[str, str], list[tuple[str, int]]]:
    """Merge a bundle read into the held files.

    Returns the bundle for consumers (plain path keys, whole files) and the
    ``(path, tail_lines)`` of partial reads whose overlap did not match: the file
    changed under us and must be read whole. Updates ``files`` in place; after a
    successful read, files no longer on the cluster are forgotten.
    """
    bundle: dict[str, str] = {}
    refetch: list[tuple[str, int]] = []
    seen: set[str] = set()
    for key, text in raw.items():
        path, sep, meta = key.partition(SINCE_SUFFIX)
        if not sep:
            bundle[key] = text
            continue
        try:
            size, offset, lines = (int(part) for part in meta.split(":"))
        except ValueError:
            continue
        seen.add(path)
        data = text.encode("utf-8")
        state = files.get(path)
        if offset == 0:
            # Whole file (or its last `lines` lines): replaces whatever was held.
            exact = _transport_safe(text) and (len(data) <= size if lines else len(data) == size)
            files[path] = _GrowingFile(size, text, data[-_SINCE_OVERLAP_BYTES:], exact)
        else:
            overlap = state.size - offset if state is not None else -1
            if (state is None or not 0 < overlap <= len(data) or len(state.tail) < overlap
                    or data[:overlap] != state.tail[len(state.tail) - overlap:]
                    or not _transport_safe(text)):
                if state is not None:
                    state.exact = False
                refetch.append((path, lines))
                continue
            fresh = data[overlap:]
            merged = state.text + fresh.decode("utf-8", errors="replace")
            state.text = _tail_lines(merged, lines) if lines else merged
            state.tail = (state.tail + fresh)[-_SINCE_OVERLAP_BYTES:]
            state.size = size
        bundle[path] = files[path].text
    if ok:
        for path in list(files):
            if path not in seen:
                del files[path]
    return bundle, refetch


_remote_telemetry_entries: dict[str, _RemoteEntry] = {}
_remote_telemetry_registry_lock = threading.Lock()


def _remote_entry(key: str) -> _RemoteEntry:
    with _remote_telemetry_registry_lock:
        entry = _remote_telemetry_entries.get(key)
        if entry is None:
            entry = _RemoteEntry()
            _remote_telemetry_entries[key] = entry
        return entry


def clear_remote_telemetry_cache() -> None:
    """Drop all cached remote bundles (used between tests)."""
    with _remote_telemetry_registry_lock:
        _remote_telemetry_entries.clear()
    _layer_field_cache.clear()
    with _local_layer_cache_lock:
        _local_layer_cache.clear()


def remote_telemetry_status(case_name: str) -> dict[str, Any]:
    """Last diagnostic for a case's remote bundle read (ok / reason)."""
    return dict(_remote_entry(_remote_telemetry_key(case_name)).status)


#: Written into a local case folder when the Studio submits that case to the
#: cluster, so telemetry knows the live run is remote (see should_read_remote).
CLUSTER_RUN_MARKER = ".cluster_run.json"


def record_cluster_submission(local_dir: "Path | str", submit_result: dict[str, Any]) -> None:
    """Mark a local case as running on the cluster after a successful ``sbatch``.

    Best effort: a missing local folder (cluster-only case) or a write error is
    ignored, since telemetry for such a case is read remotely anyway.
    """
    case_dir = Path(local_dir)
    if not submit_result.get("success") or not case_dir.is_dir():
        return
    payload = {
        "job_id": submit_result.get("job_id"),
        "remote_case_dir": submit_result.get("case_dir"),
        "submitted_at": time.time(),
    }
    try:
        (case_dir / CLUSTER_RUN_MARKER).write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    except OSError as exc:
        log.warning("could not record cluster submission in %s: %s", case_dir, exc)


def clear_cluster_submission(local_dir: "Path | str") -> None:
    """Forget a cluster submission (the local case was regenerated)."""
    try:
        (Path(local_dir) / CLUSTER_RUN_MARKER).unlink()
    except OSError:
        pass


def _has_local_solver_output(case_dir: Path) -> bool:
    return (case_dir / "postProcessing").is_dir() or (case_dir / "log.simpleFoam").is_file()


def should_read_remote(case_name: str, local_dir: "Path | str | None") -> bool:
    """Whether a telemetry request should hit the cluster.

    A case that exists locally is served from local files even while connected,
    so connecting to a cluster never makes a local view block on SSH. The remote
    bundle is fetched for cluster-only cases, and for a local case the Studio
    submitted to the cluster (``CLUSTER_RUN_MARKER``) as long as the local copy
    has no solver output of its own: otherwise a case generated here and run
    there would only ever show its empty local folder.
    """
    if not ssh_client.is_connected:
        return False
    if local_dir is None:
        return True
    try:
        case_dir = Path(local_dir)
        if not case_dir.is_dir():
            return True
        return (case_dir / CLUSTER_RUN_MARKER).is_file() and not _has_local_solver_output(case_dir)
    except Exception:
        return True


async def _read_remote_telemetry(case_name: str) -> dict[str, str]:
    """Read every telemetry file for a case in one SSH command (cached ~2.5s).

    Single-flight per case: concurrent callers await one shared read, for at most
    ``_REMOTE_BUNDLE_TIMEOUT`` after it started. A slower read goes on in the background.
    Until it finishes, and after a connection failure, callers get the last good bundle
    (empty if there is none) and ``remote_telemetry_status`` says ``transient``.
    """
    if not ssh_client.is_connected:
        return {}
    entry = _remote_entry(_remote_telemetry_key(case_name))
    now = time.monotonic()
    if entry.bundle is not None and entry.ttl and now - entry.fetched_at < entry.ttl:
        return entry.bundle

    if entry.task is None or entry.task.done():
        entry.started_at = now
        entry.task = asyncio.create_task(_refresh_remote_entry(entry, case_name))
    await asyncio.wait({entry.task}, timeout=max(0.0, entry.started_at + _REMOTE_BUNDLE_TIMEOUT - now))
    if not entry.task.done():
        entry.status = _transient_status(
            "still reading", bool(entry.bundle), "Cluster connection is slow: still loading this case.")
    return entry.bundle


async def _refresh_remote_entry(entry: _RemoteEntry, case_name: str) -> None:
    """One remote read of a case into its cache slot; a connection failure keeps the last good bundle."""
    try:
        report: dict[str, Any] = {}
        raw = await _read_remote_bundle(
            _remote_bundle_specs(case_name, entry.files), report=report, timeout=_REMOTE_READ_TIMEOUT)
        if not _connection_failed(report):
            bundle, refetch = _merge_since(entry.files, raw, bool(report.get("ok")))
            if refetch:
                # A partial read that did not continue what we held: read those files whole.
                again_report: dict[str, Any] = {}
                again = await _read_remote_bundle(
                    [(shlex.quote(path), lines or None, "since", {}) for path, lines in refetch],
                    report=again_report, timeout=_REMOTE_READ_TIMEOUT,
                )
                more, _ = _merge_since(entry.files, again, False)
                bundle.update(more)
                for path, _lines in refetch:
                    if path not in more:
                        entry.files.pop(path, None)
                if _connection_failed(again_report):
                    report = again_report
    except Exception as exc:
        log.warning("Remote telemetry read of %s failed: %s", case_name, exc)
        report = {"ok": False, "reason": str(exc)[:200] or type(exc).__name__}
    if _connection_failed(report):
        reason = str(report["reason"])
        entry.status = _transient_status(
            reason, bool(entry.bundle), f"Could not read this case from the cluster ({reason}). Retrying.")
    else:
        entry.status = report
        entry.bundle = bundle
    entry.ttl = _REMOTE_TELEMETRY_TTL if report.get("ok") else _REMOTE_TELEMETRY_EMPTY_TTL
    entry.fetched_at = time.monotonic()


def _connection_failed(report: dict[str, Any]) -> bool:
    """Whether a read failed without telling anything about the case itself."""
    reason = report.get("reason")
    return not report.get("ok") and bool(reason) and reason not in _REMOTE_DEFINITE_REASONS


def _transient_status(reason: str, held: bool, message: str) -> dict[str, Any]:
    """Status of a read that says nothing about the case; ``held``: the last good data is served."""
    return {"ok": False, "transient": True, "held": held, "reason": reason, "message": message}


def disconnected_status(local_dir: "Path | str") -> dict[str, Any]:
    """The transient status of a case that would be read from the cluster if it were connected.

    Empty when connected, and for a case that is served from local files (see should_read_remote).
    A case without a local folder counts as a cluster case once this session had a connection.
    """
    case_dir = Path(local_dir)
    if ssh_client.is_connected or _has_local_solver_output(case_dir):
        return {}
    if case_dir.is_dir():
        on_cluster = (case_dir / CLUSTER_RUN_MARKER).is_file()
    else:
        on_cluster = bool(ssh_client.host)
    if not on_cluster:
        return {}
    return _transient_status("not connected", False, "Not connected to the cluster, so this case cannot be read.")


# Local first-layer coverage: snappy's layer fields hold a value per cell (150-330
# MB on fine and full-car meshes) and take seconds to decode, but never change
# after meshing. The mesh panel is polled every 5 s, so the result is cached per
# set of files and recomputed only when a file's size or modification time changes.
_LOCAL_LAYER_CACHE_MAX = 8
_local_layer_cache: dict[tuple[tuple[str, int, int], ...], dict[str, Any]] = {}
_local_layer_cache_lock = threading.Lock()


def _layer_files_signature(paths: list[Path]) -> Optional[tuple[tuple[str, int, int], ...]]:
    signature = []
    for path in paths:
        try:
            info = path.stat()
        except OSError:
            return None
        signature.append((str(path.resolve()), info.st_size, info.st_mtime_ns))
    return tuple(sorted(signature))


def cached_first_layer_coverage(paths: list[Path]) -> dict[str, Any]:
    """``first_layer_coverage`` for local field files, cached until a file changes.

    Blocking (it may decode hundreds of MB): call it via ``asyncio.to_thread``.
    """
    from rapidfoam.postproc.layerfields import first_layer_coverage

    signature = _layer_files_signature(paths) if paths else None
    if signature is not None:
        with _local_layer_cache_lock:
            hit = _local_layer_cache.get(signature)
        if hit is not None:
            return copy.deepcopy(hit)
    result = first_layer_coverage(paths)
    if signature is not None:
        with _local_layer_cache_lock:
            if len(_local_layer_cache) >= _LOCAL_LAYER_CACHE_MAX:
                _local_layer_cache.pop(next(iter(_local_layer_cache)))
            _local_layer_cache[signature] = copy.deepcopy(result)
    return result


def _remote_bundle_specs(
    case_name: str, files: Optional[dict[str, _GrowingFile]] = None,
) -> list[tuple[str, Any]]:
    """The glob specs the telemetry bundle fetches for a case.

    Files a run only appends to use mode ``"since"``: given what ``files`` already
    holds, only their new bytes come back (see ``_merge_since``).
    """
    known = _since_offsets(files or {})
    return [
        (f"cases/{case_name}/postProcessing/forces/*/force.dat", None, "since", known),
        (f"cases/{case_name}/postProcessing/forces_*/*/force.dat", None, "since", known),
        (f"cases/{case_name}/postProcessing/forces/*/moment.dat", None, "since", known),
        (f"cases/{case_name}/postProcessing/forceCoeffs/*/coefficient.dat", None, "since", known),
        (f"cases/{case_name}/postProcessing/residuals/*/solverInfo.dat", None, "since", known),
        (f"cases/{case_name}/postProcessing/residuals/*/residuals.dat", None, "since", known),
        # The solver log is held as its last 20,000 lines, as the plain tail it replaces.
        (f"cases/{case_name}/log.simpleFoam", 20000, "since", known),
        # Mesh-quality inputs: checkMesh is small; the final snappy layer table
        # sits near the end of the log, so a modest tail is enough. Glob the
        # snappy log so two-pass cases also fetch log.snappyHexMesh.layering.
        # Full checkMesh (not a tail): its "cells:" line sits at the top, and the
        # grid study reads it for the realised cell count.
        (f"cases/{case_name}/log.checkMesh", None),
        (f"cases/{case_name}/log.snappyHexMesh*", 600),
        # The maxGlobalCells stop line sits mid-log, outside that tail: grep the whole
        # log for it (at most 3 short lines back, keyed "<path>::refinement_cap").
        (f"cases/{case_name}/log.snappyHexMesh*", None, "refinement_cap"),
        (f"cases/{case_name}/log.surfaceCheck", None),
        (f"cases/{case_name}/postProcessing/yPlus/*/yPlus.dat", None, "since", known),
        (f"cases/{case_name}/postProcessing/fieldMinMax/*/fieldMinMax.dat", None, "since", known),
        (f"cases/{case_name}/case_config.json", None),
        # Stage clock (job_start, mesh_start/end, solver_start/end), ~120 bytes.
        (f"cases/{case_name}/log.timing", None),
        # The convergence monitor's verdict (converged / diverged), for the trust card.
        (f"cases/{case_name}/monitor_status.json", None),
        (f"cases/{case_name}/log.convergenceMonitor", 400),
        # The job's first-layer summary (a few kB) replaces the layer fields when present.
        (f"cases/{case_name}/meshDiagnostics/first_layer.json", None),
        # snappy's layer fields (meshDiagnostics/*/nSurfaceLayers) are NOT in this
        # bundle: they hold a value for every cell and reach ~140 MB on a full car,
        # which stalled every telemetry panel. See read_remote_layer_fields.
    ]


# snappy's layer fields feed only the first-layer coverage metric. They are
# fetched on their own, after a size probe, and only when small enough to come
# back well inside the shared SSH session's time budget (the session runs one
# command at a time, so a long transfer would stall the force/residual polls).
# They do not change after meshing, so a result is kept for several minutes.
_LAYER_FIELD_MAX_BYTES = 8 * 1024 * 1024
_LAYER_FIELD_TTL = 300.0
_LAYER_FIELD_FAILED_TTL = 15.0
_layer_field_cache: dict[str, tuple[float, float, list[bytes], dict[str, Any]]] = {}


async def read_remote_layer_fields(case_name: str) -> tuple[list[bytes], dict[str, Any]]:
    """Fetch a cluster case's ``nSurfaceLayers`` fields when they are small enough.

    Returns ``(field_bytes, status)``. ``status["fetched"]`` is False with a
    human-readable ``reason`` when there is no field, the probe failed, or the
    fields exceed ``_LAYER_FIELD_MAX_BYTES`` (then ``status["bytes"]`` is their size).
    """

    key = _remote_telemetry_key(case_name)
    now = time.monotonic()
    cached = _layer_field_cache.get(key)
    if cached is not None and now - cached[0] < cached[1]:
        return list(cached[2]), dict(cached[3])

    pattern = f"cases/{case_name}/meshDiagnostics/*/nSurfaceLayers"
    data: list[bytes] = []
    probe_report: dict[str, Any] = {}
    sizes = await _read_remote_bundle([(pattern, None, "size")], report=probe_report)
    total = 0
    for text in sizes.values():
        try:
            total += int(text.strip() or 0)
        except ValueError:
            continue
    ttl = _LAYER_FIELD_TTL
    if not sizes:
        reason = probe_report.get("reason") or "no layer field on the cluster"
        if reason == "no matching files":
            reason = "no snappy layer field preserved on the cluster"
        else:
            ttl = _LAYER_FIELD_FAILED_TTL
        status: dict[str, Any] = {"fetched": False, "reason": reason}
    elif total > _LAYER_FIELD_MAX_BYTES:
        mib = 1024 * 1024
        status = {
            "fetched": False,
            "bytes": total,
            "reason": (
                f"first-layer coverage not fetched: the layer fields on the cluster are "
                f"{total / mib:.0f} MB, over the {_LAYER_FIELD_MAX_BYTES / mib:.0f} MB live-fetch "
                f"limit; download the case to see it"
            ),
        }
    else:
        fetch_report: dict[str, Any] = {}
        bundle = await _read_remote_bundle([(pattern, None, "base64")], report=fetch_report)
        for _path, text in sorted(bundle.items()):
            try:
                data.append(base64.b64decode(text, validate=True))
            except (binascii.Error, ValueError):
                continue
        if data:
            status = {"fetched": True, "bytes": total, "files": len(data)}
        else:
            ttl = _LAYER_FIELD_FAILED_TTL
            status = {"fetched": False, "reason": fetch_report.get("reason") or "layer fields unreadable"}
    _layer_field_cache[key] = (time.monotonic(), ttl, list(data), dict(status))
    return data, status


# --- Grid-study staging (cluster-aware) -----------------------------------
#
# ``grid_study`` discovers and reads cases from a single directory tree. To let
# the Grid Independence panel analyse a study whose levels live only on the
# cluster, we stage the small set of files it needs (coefficient.dat, force.dat,
# case_config.json) into one temporary root: local levels are copied, cluster-only
# levels come from the cached remote bundle. ``grid_study`` then runs unchanged.

# Only these staged entries are needed by _coefficients_for_case / config reads.
def _is_staged_study_path(rel: str) -> bool:
    if rel in ("case_config.json", "log.checkMesh"):
        return True
    if rel.startswith("postProcessing/forceCoeffs/") and rel.endswith("/coefficient.dat"):
        return True
    if rel.startswith("postProcessing/forces/") and rel.endswith("/force.dat"):
        return True
    return False


def _matches_study_base(name: str, base: str) -> bool:
    return bool(name) and (name == base or name.startswith(base + "_"))


def _stage_local_case(src: Path, dst: Path) -> None:
    """Copy the study-relevant files of a local case into the staging root."""
    from rapidfoam.postproc.forces import find_coefficient_files, find_force_files

    config = src / "case_config.json"
    if config.is_file():
        dest = dst / "case_config.json"
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(config.read_bytes())
    checkmesh = src / "log.checkMesh"
    if checkmesh.is_file():
        dest = dst / "log.checkMesh"
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(checkmesh.read_bytes())
    for finder in (find_coefficient_files, find_force_files):
        try:
            files = finder(src)
        except Exception:
            files = []
        for path in files:
            try:
                rel = path.relative_to(src)
            except ValueError:
                continue
            dest = dst / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            try:
                dest.write_bytes(path.read_bytes())
            except OSError:
                continue


def _stage_remote_case(case_dir: Path, name: str, bundle: dict[str, str]) -> None:
    """Write a remote case's study-relevant bundle entries into the staging root."""
    prefix = f"cases/{name}/"
    for path, text in bundle.items():
        if not path.startswith(prefix):
            continue
        rel = path[len(prefix):]
        if not _is_staged_study_path(rel):
            continue
        dest = case_dir / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(text, encoding="utf-8")


async def prepare_study_root(base: str, local_cases_dir: Path) -> tuple[Path, Optional[Path]]:
    """Resolve a cases root for ``grid_study``, including cluster-only levels.

    Returns ``(root, temp_root)``. ``temp_root`` is a staging directory the caller
    must remove, or ``None`` when the local ``cases/`` directory can be used
    directly (not connected, or the cluster holds no level for ``base``). When the
    cluster does hold levels, every local and remote level is staged into one
    temporary root so ``grid_study`` sees a single coherent ladder.
    """
    if not ssh_client.is_connected:
        return local_cases_dir, None
    try:
        remote = await asyncio.to_thread(ssh_client.list_remote_cases_detailed)
    except Exception:
        return local_cases_dir, None
    remote_names = [
        str(case.get("name", "")) for case in remote
        if isinstance(case, dict) and _matches_study_base(str(case.get("name", "")), base)
    ]
    if not remote_names:
        return local_cases_dir, None

    temp_root = Path(tempfile.mkdtemp(prefix="rapidfoam-study-"))
    local_names: set[str] = set()
    if local_cases_dir.is_dir():
        for entry in local_cases_dir.iterdir():
            if entry.is_dir() and _matches_study_base(entry.name, base):
                local_names.add(entry.name)
                try:
                    _stage_local_case(entry, temp_root / entry.name)
                except OSError:
                    pass

    remote_only = [name for name in remote_names if name and name not in local_names]
    bundles = await asyncio.gather(
        *(_read_remote_telemetry(name) for name in remote_only),
        return_exceptions=True,
    )
    for name, bundle in zip(remote_only, bundles):
        if isinstance(bundle, dict) and bundle:
            try:
                _stage_remote_case(temp_root / name, name, bundle)
            except OSError:
                pass
    return temp_root, temp_root


def _subsample_indices(count: int, max_pts: int = 400) -> list[int]:
    """Evenly spaced indices that always retain the first and last sample.

    ``max_pts <= 0`` disables downsampling (used by the full-history export).
    """
    if max_pts <= 0 or count <= max_pts:
        return list(range(count))
    step = math.ceil(count / max_pts)
    indices = list(range(0, count, step))
    if indices[-1] != count - 1:
        indices.append(count - 1)
    return indices


def _downsample_columns(cols: dict[str, list[float]], indices: list[int]) -> dict[str, list[float]]:
    return {
        name: [round(values[i], 4) for i in indices if i < len(values)]
        for name, values in cols.items()
    }


def _latest_vector(cols: dict[str, list[float]], kind: str) -> Optional[list[float]]:
    keys = [f"{kind}_{axis}" for axis in ("x", "y", "z")]
    if all(key in cols and cols[key] for key in keys):
        return [round(cols[key][-1], 4) for key in keys]
    return None


def _average_vector(
    cols: dict[str, list[float]], kind: str, window: int = 200
) -> Optional[list[float]]:
    """Trailing-window mean of a force/moment vector component (same basis as KPIs)."""
    keys = [f"{kind}_{axis}" for axis in ("x", "y", "z")]
    averages: list[float] = []
    for key in keys:
        series = cols.get(key)
        if not series:
            return None
        size = min(window, len(series))
        window_values = [v for v in series[-size:] if v is not None and math.isfinite(v)]
        if not window_values:
            return None
        averages.append(round(sum(window_values) / len(window_values), 4))
    return averages


def _load_reference_quantities(cfg_obj: Optional[dict[str, Any]]) -> dict[str, Any]:
    # Fallbacks mirror the universal defaults (DEFAULT_CONFIG), not magic numbers.
    default_fluid = DEFAULT_CONFIG.get("fluid", {})
    default_refs = DEFAULT_CONFIG.get("force_refs", {})
    rho = float(default_fluid.get("rho", 1.225))
    velocity = 0.0
    aref = float(default_refs.get("Aref", 1.0))
    lref = float(default_refs.get("lRef", 1.0))
    cofr: list[float] = list(default_refs.get("CofR", [0.0, 0.0, 0.0]))
    ground_plane: Optional[float] = None
    ground_clearance: Optional[float] = None
    if cfg_obj:
        try:
            rho = float(cfg_obj.get("fluid", {}).get("rho", rho) or rho)
            velocity = float(cfg_obj.get("flow", {}).get("velocity", 0.0) or 0.0)
            aref = float(cfg_obj.get("force_refs", {}).get("Aref", aref) or aref)
            lref = float(cfg_obj.get("force_refs", {}).get("lRef", lref) or lref)
            raw_cofr = cfg_obj.get("force_refs", {}).get("CofR")
            if isinstance(raw_cofr, (list, tuple)) and len(raw_cofr) == 3:
                cofr = [float(v) for v in raw_cofr]
            if cfg_obj.get("ground_plane") is not None:
                ground_plane = float(cfg_obj["ground_plane"])
            if cfg_obj.get("ground_clearance") is not None:
                ground_clearance = float(cfg_obj["ground_clearance"])
        except Exception:
            pass
    return {
        "rho": round(rho, 6),
        "velocity": round(velocity, 4),
        "Aref": round(aref, 6),
        "lRef": round(lref, 6),
        "CofR": [round(v, 6) for v in cofr],
        "ground_plane": ground_plane,
        "ground_clearance": ground_clearance,
        "dynamic_pressure": round(0.5 * rho * velocity * velocity, 4),
    }


def _compute_aero_balance(
    force: Optional[list[float]],
    moment: Optional[list[float]],
    cofr: list[float],
    drag_idx: int,
    drag_sign: int,
    df_idx: int,
    df_sign: int,
    wheelbase: Optional[float],
    front_pct: Optional[float],
) -> dict[str, Any]:
    """Center of pressure and front/rear aero load split.

    Locates the CoP along the flow axis (where the pitch moment vanishes),
    then applies the lever rule with downforce applied at the CoP. Assumes
    ``CofR`` is at the CoG and ``front_pct`` is the static front weight fraction.
    """
    if (not force or not moment or wheelbase is None or front_pct is None
            or wheelbase <= 0 or not (0.0 <= front_pct <= 100.0)):
        return {"available": False}
    e_flow = _axis_vector(drag_idx, drag_sign)
    lift = _axis_vector(df_idx, df_sign)
    pitch = _cross(lift, e_flow)
    norm = math.sqrt(_dot(pitch, pitch))
    if norm <= 1e-12:
        return {"available": False}
    pitch = (pitch[0] / norm, pitch[1] / norm, pitch[2] / norm)
    force_v = (float(force[0]), float(force[1]), float(force[2]))
    moment_v = (float(moment[0]), float(moment[1]), float(moment[2]))
    origin = (float(cofr[0]), float(cofr[1]), float(cofr[2]))

    denom = _dot(pitch, _cross(e_flow, force_v))
    if abs(denom) < 1e-9:
        return {"available": False, "note": "vertical aerodynamic force too small"}
    offset = _dot(pitch, moment_v) / denom
    cop = tuple(origin[i] + offset * e_flow[i] for i in range(3))

    downforce = _dot(force_v, lift)
    if abs(downforce) < 1e-9:
        return {"available": False, "note": "no downforce"}

    projection = lambda point: _dot(point, e_flow)  # noqa: E731
    s_cg = projection(origin)
    d_front = (1.0 - front_pct / 100.0) * wheelbase
    d_rear = (front_pct / 100.0) * wheelbase
    s_front = s_cg - d_front        # forward = -e_flow
    s_rear = s_cg + d_rear
    s_cop = projection(cop)
    length = s_rear - s_front
    if abs(length) < 1e-9:
        return {"available": False}

    front_load = downforce * (s_rear - s_cop) / length
    rear_load = downforce - front_load
    inside = 0.0 <= front_load <= downforce if downforce > 0 else False
    note = "Assumes CofR is at the CoG."
    if not inside:
        note += " CoP is outside the wheelbase — set CofR to the CoG."
    return {
        "available": True,
        "cop": [round(c, 4) for c in cop],
        "cop_behind_front_axle": round(s_cop - s_front, 4),
        "cop_pct_wheelbase": round((s_cop - s_front) / length * 100.0, 2),
        "wheelbase": round(wheelbase, 4),
        "static_front_pct": round(front_pct, 2),
        "front_load": round(front_load, 3),
        "rear_load": round(rear_load, 3),
        "front_pct": round(front_load / downforce * 100.0, 2),
        "downforce": round(downforce, 3),
        "inside_wheelbase": bool(inside),
        "note": note,
    }


def _axis_vector(index: int, sign: int) -> tuple[float, float, float]:
    vector = [0.0, 0.0, 0.0]
    vector[index] = float(sign)
    return (vector[0], vector[1], vector[2])


def _dot(a: tuple[float, ...], b: tuple[float, ...]) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a: tuple[float, ...], b: tuple[float, ...]) -> tuple[float, float, float]:
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _lateral_axis_index(drag_idx: int, df_idx: int) -> int:
    """Index of the axis normal to the symmetry plane (neither flow nor up)."""
    for index in range(3):
        if index != drag_idx and index != df_idx:
            return index
    return 0


def _project_force_columns_for_symmetry(
    cols: dict[str, list[float]], lateral_idx: int
) -> dict[str, list[float]]:
    """Full-car forces: in-plane components double, the normal component cancels."""
    projected: dict[str, list[float]] = {}
    for name, values in cols.items():
        axis = name[-1] if name else ""
        if axis not in "xyz":
            # Unknown / derived column (e.g. a magnitude) has no defined
            # orientation on the symmetry plane; leave it untouched.
            projected[name] = list(values)
        elif "xyz".index(axis) == lateral_idx:
            projected[name] = [0.0 for _ in values]
        else:
            projected[name] = [value * 2.0 for value in values]
    return projected


def _project_moment_columns_for_symmetry(
    cols: dict[str, list[float]], lateral_idx: int
) -> dict[str, list[float]]:
    """Full-car moments (pseudovector): about-normal doubles, others cancel."""
    projected: dict[str, list[float]] = {}
    for name, values in cols.items():
        axis = name[-1] if name else ""
        if axis not in "xyz":
            # Unknown / derived column has no defined orientation here.
            projected[name] = list(values)
        elif "xyz".index(axis) == lateral_idx:
            projected[name] = [value * 2.0 for value in values]
        else:
            projected[name] = [0.0 for _ in values]
    return projected


# Force/moment coefficients perpendicular to the symmetry plane cancel for the
# projected full car (side force, roll, yaw).
_SYMMETRY_ZERO_COEFFICIENTS = {"Cs", "Cs(f)", "Cs(r)", "CmRoll", "CmYaw"}


def _project_coefficient_columns_for_symmetry(
    cols: dict[str, list[float]],
) -> dict[str, list[float]]:
    """Full-car coefficients: in-plane double, out-of-plane (side/roll/yaw) cancel."""
    return {
        name: (
            [0.0 for _ in values]
            if name in _SYMMETRY_ZERO_COEFFICIENTS
            else [value * 2.0 for value in values]
        )
        for name, values in cols.items()
    }


def _shift_moment_columns(
    moment_cols: dict[str, list[float]],
    force_cols: dict[str, list[float]],
    cofr_run: list[float],
    cofr_effective: list[float],
) -> dict[str, list[float]]:
    """Translate stored moments from the run-time CofR to an effective CofR.

    Uses the parallel-axis theorem ``M_new = M_old + (CofR_run - CofR_new) x F``
    so the moment vector, pressure/viscous breakdown, and coefficients all agree
    on the same reference point.
    """
    if not moment_cols:
        return moment_cols
    delta = (
        cofr_run[0] - cofr_effective[0],
        cofr_run[1] - cofr_effective[1],
        cofr_run[2] - cofr_effective[2],
    )
    if delta == (0.0, 0.0, 0.0):
        return moment_cols

    shifted = {name: list(values) for name, values in moment_cols.items()}
    for kind in ("total", "pressure", "viscous"):
        mkeys = [f"{kind}_x", f"{kind}_y", f"{kind}_z"]
        fkeys = mkeys if kind != "total" else ["total_x", "total_y", "total_z"]
        if not all(key in moment_cols for key in mkeys):
            continue
        if not all(key in force_cols for key in fkeys):
            continue
        count = min(len(moment_cols[mkeys[0]]), len(force_cols[fkeys[0]]))
        for index in range(count):
            force = (
                force_cols[fkeys[0]][index],
                force_cols[fkeys[1]][index],
                force_cols[fkeys[2]][index],
            )
            offset = _cross(delta, force)
            shifted[mkeys[0]][index] += offset[0]
            shifted[mkeys[1]][index] += offset[1]
            shifted[mkeys[2]][index] += offset[2]
    return shifted


def _compute_coefficients(
    force_cols: dict[str, list[float]],
    moment_cols: dict[str, list[float]],
    drag_idx: int,
    drag_sign: int,
    df_idx: int,
    df_sign: int,
    rho: float,
    velocity: float,
    aref: float,
    lref: float,
) -> dict[str, list[float]]:
    """Normalize force/moment histories with the effective reference values.

    ``moment_cols`` must already be expressed about the effective CofR (see
    :func:`_shift_moment_columns`). Axes follow the OpenFOAM ``forceCoeffs``
    conventions (drag/lift directions plus pitch/roll/yaw about drag/lift/side).
    """
    dynamic_pressure = 0.5 * rho * velocity * velocity
    if dynamic_pressure <= 0 or aref <= 0:
        return {}
    force_keys = ("total_x", "total_y", "total_z")
    if not all(key in force_cols and force_cols[key] for key in force_keys):
        return {}

    drag_dir = _axis_vector(drag_idx, drag_sign)
    lift_dir = _axis_vector(df_idx, df_sign)
    side_dir = _cross(lift_dir, drag_dir)
    roll_axis, pitch_axis, yaw_axis = drag_dir, side_dir, lift_dir

    count = len(force_cols["total_x"])
    has_moment = all(
        key in moment_cols and len(moment_cols[key]) == count for key in force_keys
    )

    q_area = dynamic_pressure * aref
    q_area_length = q_area * lref if lref > 0 else 0.0

    series: dict[str, list[float]] = {"Cd": [], "Cl": [], "Cs": []}
    if has_moment and q_area_length > 0:
        series["CmPitch"] = []
        series["CmRoll"] = []
        series["CmYaw"] = []

    for index in range(count):
        force = (
            force_cols["total_x"][index],
            force_cols["total_y"][index],
            force_cols["total_z"][index],
        )
        series["Cd"].append(_dot(force, drag_dir) / q_area)
        series["Cl"].append(_dot(force, lift_dir) / q_area)
        series["Cs"].append(_dot(force, side_dir) / q_area)

        if has_moment and q_area_length > 0:
            moment = (
                moment_cols["total_x"][index],
                moment_cols["total_y"][index],
                moment_cols["total_z"][index],
            )
            series["CmPitch"].append(_dot(moment, pitch_axis) / q_area_length)
            series["CmRoll"].append(_dot(moment, roll_axis) / q_area_length)
            series["CmYaw"].append(_dot(moment, yaw_axis) / q_area_length)

    return series




# Bytes read per step when walking back from the end of a log.
_TAIL_BLOCK = 64 * 1024
_LINE_RE = re.compile(r"[^\n]*\n|[^\n]+$")


def _read_text_tail_lines(path: Path, max_lines: int = 50000) -> str:
    """Return the last ``max_lines`` lines of a text file.

    Reads backwards from the end in blocks, so the cost depends on the lines
    asked for, not on the file: a 9 MB ``log.simpleFoam`` is no longer read and
    decoded whole on every poll. The text matches reading the file in text mode
    (UTF-8 with replacement, universal newlines) and keeping its last lines.
    """
    try:
        with open(path, "rb") as handle:
            pos = handle.seek(0, 2)
            blocks: list[bytes] = []
            newlines = 0
            # One newline more than the lines wanted: the first, cut line is dropped.
            while pos > 0 and newlines <= max_lines:
                step = min(_TAIL_BLOCK, pos)
                pos -= step
                handle.seek(pos)
                block = handle.read(step)
                blocks.append(block)
                newlines += block.count(b"\n")
    except OSError:
        return ""
    data = b"".join(reversed(blocks))
    if pos > 0:
        data = data[data.index(b"\n") + 1:]  # started inside a line: drop that part
    text = data.decode("utf-8", errors="replace").replace("\r\n", "\n").replace("\r", "\n")
    lines = _LINE_RE.findall(text)
    return "".join(lines[-max_lines:]) if max_lines > 0 else ""


def _load_solver_end_time(cfg_path: Optional[str], case_dir: Optional[Path] = None) -> Optional[float]:
    return caseconfig.solver_end_time_from_case(config_path=cfg_path, case_dir=case_dir)




def _yplus_target_from_config(config_dict: Optional[dict[str, Any]]) -> Optional[float]:
    """Read ``layers.y_plus_target`` (or its resolved fallback) from a config."""
    return caseconfig.yplus_target(config_dict)




def read_file_tail(file_path: Path, max_bytes: int = 8192) -> str:
    """Read the tail of a file efficiently without loading the whole file into memory."""
    try:
        size = file_path.stat().st_size
        with open(file_path, "rb") as f:
            if size > max_bytes:
                f.seek(size - max_bytes)
            return f.read().decode("utf-8", errors="replace")
    except Exception:
        return ""

