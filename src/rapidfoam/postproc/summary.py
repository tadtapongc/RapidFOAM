"""Unified machine-readable evaluation of a RapidFOAM case directory.

Aggregates aerodynamic forces (full-model scaled), per-component forces,
convergence/divergence monitor outcome, mesh-quality verdict, near-wall y+,
and surface-integrity verdict into a single JSON-serialisable dictionary.
Designed for programmatic consumers (such as external optimisation drivers)
and ``rapidfoam-forces --json``.
"""

from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Any

from rapidfoam.core import caseconfig
from rapidfoam.postproc.checkmesh import mesh_quality_report
from rapidfoam.postproc.forces import (
    axis_config_from_dict,
    check_convergence,
    find_coefficient_files,
    find_force_files,
    find_per_part_force_files,
    is_symmetry_case,
    normalize_coefficient_columns,
    parse_tabular_dat,
    read_forces,
    window_stats,
)
from rapidfoam.postproc.surfacecheck import surface_check_report
from rapidfoam.postproc.yplus import check_yplus_target, find_yplus_files, read_yplus, read_yplus_distribution

_DIVERGING_RE = re.compile(r"DIVERGING at iteration\s+(\d+)")
_CONVERGED_RE = re.compile(r"CONVERGED at iteration\s+(\d+)")


def _clean_float(val: Any) -> float | None:
    if val is None:
        return None
    try:
        f = float(val)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def monitor_status_from_texts(
    status_text: str | None = None, log_text: str | None = None
) -> dict[str, Any] | None:
    """Monitor outcome from the *contents* of ``monitor_status.json`` / ``log.convergenceMonitor``.

    Shared by :func:`read_monitor_status` (files on disk) and the Studio, which
    receives the same files' text from the cluster.
    """
    if status_text:
        try:
            raw = json.loads(status_text)
            if isinstance(raw, dict) and isinstance(raw.get("status"), str):
                return raw
        except ValueError:
            pass
    if log_text:
        div_matches = _DIVERGING_RE.findall(log_text)
        if div_matches:
            return {"status": "diverged", "iteration": int(div_matches[-1]), "source": "log"}
        conv_matches = _CONVERGED_RE.findall(log_text)
        if conv_matches:
            return {"status": "converged", "iteration": int(conv_matches[-1]), "source": "log"}
    return None


def read_monitor_status(case_dir: str | Path) -> dict[str, Any] | None:
    """Read structured outcome from ``monitor_status.json`` or ``log.convergenceMonitor``.

    Returns a dict with at least ``{"status": "converged" | "diverged", ...}``,
    or ``None`` when neither file records a monitor stop.
    """
    base = Path(case_dir)
    status_text = log_text = None
    status_path = base / "monitor_status.json"
    if status_path.is_file():
        try:
            status_text = status_path.read_text(encoding="utf-8")
        except OSError:
            status_text = None
    log_path = base / "log.convergenceMonitor"
    if log_path.is_file():
        try:
            log_text = log_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            log_text = None
    return monitor_status_from_texts(status_text, log_text)


def mesh_fatal_issues(mesh: dict[str, Any]) -> list[str]:
    """Return fatal finite-volume mesh defects that invalidate a CFD result.

    ``checkMesh -allGeometry -allTopology`` routinely flags snapped 2:1 octree
    refinement transition cells as ``concave_cells`` (and tiny counts of
    ``determinant < 0.001``) even on healthy ``snappyHexMesh`` grids that
    converge accurately. Those are graded by their bands in ``mesh["verdict"]``
    (see ``checkmesh._GRADED_CHECK_THRESHOLDS``), while ``usable`` only rejects
    genuinely invalid meshes
    (negative/zero cell volume, leaking open patches, bad face pyramids, or
    extreme non-orthogonality / skewness).
    """
    fatal: list[str] = []
    # A refinement stopped at maxGlobalCells is not the mesh the settings describe; its result
    # must not count as a pass however good the cells are.
    cap = mesh.get("refinement_cap")
    if isinstance(cap, dict) and cap.get("reached"):
        fatal.append(f"mesh truncated at maxGlobalCells ({cap.get('limit')})")
    if not mesh.get("available"):
        return fatal
    # A checkMesh run killed before "End" checked only part of the mesh; its result
    # must not count as a passed check.
    if mesh.get("check_incomplete"):
        fatal.append("checkMesh incomplete (log.checkMesh has no 'End' line)")
    stats = mesh.get("stats") if isinstance(mesh.get("stats"), dict) else {}
    if mesh.get("open_patches"):
        fatal.append(f"open patches: {mesh['open_patches']}")
    cells = stats.get("cells")
    if isinstance(cells, (int, float)) and cells <= 0:
        fatal.append("zero mesh cells")
    min_vol = _clean_float(stats.get("min_volume"))
    if min_vol is not None and min_vol <= 0.0:
        fatal.append(f"non-positive min cell volume ({min_vol:g})")
    max_no = _clean_float(stats.get("max_non_ortho"))
    if max_no is not None and max_no > 75.0:
        fatal.append(f"extreme non-orthogonality ({max_no:g} > 75)")
    max_skew = _clean_float(stats.get("max_skewness"))
    if max_skew is not None and max_skew > 6.0:
        fatal.append(f"extreme skewness ({max_skew:g} > 6)")
    layering = mesh.get("layering") if isinstance(mesh.get("layering"), dict) else {}
    if layering.get("has_illegal"):
        fatal.append(f"illegal faces left after layering ({layering.get('illegal_faces')})")
    if layering.get("complete") is False:
        fatal.append("snappyHexMesh incomplete (log has no 'Finished meshing' line)")
    for failure in mesh.get("failures") or []:
        low = str(failure).lower()
        if any(tok in low for tok in (
            "pyramid", "incorrectly oriented", "decomposition tets", "zero or negative",
            "negative volume", "non-orthogonality error",
        )):
            fatal.append(str(failure))
    return fatal


_mesh_fatal_issues = mesh_fatal_issues  # backwards-compatible private name


def run_status(
    monitor_state: str | None,
    converged: bool,
    forces_available: bool,
    iterations: int,
    latest_time: float | None,
    end_time: float | None,
) -> str:
    """Run outcome: ``diverged`` / ``converged`` / ``completed`` / ``incomplete`` / ``no_data``.

    ``completed`` = reached ``endTime`` without meeting the convergence criterion.
    """
    if monitor_state == "diverged":
        return "diverged"
    if monitor_state == "converged" or converged:
        return "converged"
    if forces_available:
        if end_time is not None and (
            iterations >= end_time or (latest_time is not None and latest_time >= end_time)
        ):
            return "completed"
        return "incomplete"
    return "no_data"


def is_usable(status: str, forces_available: bool, mesh_fatal: list[str], surface_ok: bool) -> bool:
    """Whether a run's forces may be used: not diverged, forces present, no fatal mesh or surface defect."""
    return bool(status != "diverged" and forces_available and not mesh_fatal and surface_ok)


def _read_coefficients(
    case_dir: Path, sym_factor: float, window: int = 200,
) -> tuple[float | None, float | None]:
    coeff_files = find_coefficient_files(case_dir)
    if not coeff_files:
        return None, None
    segments: list[str] = []
    for path in coeff_files:
        try:
            segments.append(path.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            pass
    if not segments:
        return None, None
    _times, rows, header = parse_tabular_dat(segments)
    cols = normalize_coefficient_columns(rows, header)
    cd_series = cols.get("Cd")
    cl_series = cols.get("Cl")
    cd_val = _clean_float(window_stats(cd_series, window)[0] * sym_factor) if cd_series else None
    cl_val = _clean_float(window_stats(cl_series, window)[0] * sym_factor) if cl_series else None
    return cd_val, cl_val


def evaluate_case(
    case_dir: str | Path,
    config_path: str | Path | None = None,
) -> dict[str, Any]:
    """Return a unified, JSON-serialisable evaluation summary for ``case_dir``.

    All force and coefficient values are scaled to full-model convention
    (multiplied by 2 when a symmetry boundary is active).
    """
    base = Path(case_dir)
    cfg_path_str = str(config_path) if config_path is not None else None
    cfg = caseconfig.read_case_config(config_path=cfg_path_str, case_dir=base)
    drag_idx, drag_sign, df_idx, df_sign, drag_axis, df_axis = axis_config_from_dict(cfg)
    sym = is_symmetry_case(config_path=cfg_path_str, case_dir=base)
    sym_factor = 2.0 if sym else 1.0

    mon_window, mon_threshold = caseconfig.monitor_settings(cfg)
    mon_rule = caseconfig.monitor_rule(cfg)

    monitor_status = read_monitor_status(base)

    # Forces (total + per-part + coefficients)
    force_files = find_force_files(base)
    times, drags, downforces = (
        read_forces(force_files, drag_idx, drag_sign, df_idx, df_sign)
        if force_files
        else ([], [], [])
    )

    forces_block: dict[str, Any] = {
        "available": bool(times),
        "iterations": len(times),
        "latest_time": _clean_float(times[-1]) if times else None,
        "converged": False,
        "drag_N": None,
        "downforce_N": None,
        "ld_ratio": None,
        "drag_variation_pct": None,
        "downforce_variation_pct": None,
        "cd": None,
        "cl": None,
        "parts": {},
    }

    if times:
        converged, d_pct, f_pct, d_avg, f_avg = check_convergence(
            drags, downforces, window=mon_window, threshold=mon_threshold, **mon_rule
        )
        full_drag = d_avg * sym_factor
        full_df = f_avg * sym_factor
        ld = (full_df / full_drag) if abs(full_drag) > 1e-12 else None
        # Same trailing window as the force averages above. With the blocks rule
        # mon_window = block_iters * n_blocks, so this is the mean of the last K blocks.
        cd_val, cl_val = _read_coefficients(base, sym_factor, mon_window)
        end_time_known = caseconfig.solver_end_time(cfg)
        tau_cap = caseconfig.monitor_tau_cap(cfg)
        reached_cap = bool(
            end_time_known is not None and len(times) >= end_time_known
        )
        cap_accepted = bool(
            not converged and reached_cap and tau_cap is not None
            and d_pct <= float(tau_cap) and f_pct <= float(tau_cap)
        )
        if cap_accepted:
            converged = True

        parts: dict[str, dict[str, float | None]] = {}
        for part_name, pfiles in find_per_part_force_files(base).items():
            ptimes, pdrags, pdfs = read_forces(pfiles, drag_idx, drag_sign, df_idx, df_sign)
            if not ptimes:
                continue
            _pc, pd_pct, pf_pct, pd_avg, pf_avg = check_convergence(
                pdrags, pdfs, window=mon_window, threshold=mon_threshold, **mon_rule
            )
            parts[part_name] = {
                "drag_N": _clean_float(pd_avg * sym_factor),
                "downforce_N": _clean_float(pf_avg * sym_factor),
                "drag_variation_pct": _clean_float(pd_pct),
                "downforce_variation_pct": _clean_float(pf_pct),
            }

        forces_block.update({
            "converged": bool(converged),
            "drag_N": _clean_float(full_drag),
            "downforce_N": _clean_float(full_df),
            "ld_ratio": _clean_float(ld),
            "drag_variation_pct": _clean_float(d_pct),
            "downforce_variation_pct": _clean_float(f_pct),
            "iterative_uncertainty_pct": {
                "drag": _clean_float(d_pct),
                "downforce": _clean_float(f_pct),
            },
            "cap_accepted": cap_accepted,
            "cd": cd_val,
            "cl": cl_val,
            "parts": parts,
        })

    # Mesh quality, y+, and surface integrity
    mesh = mesh_quality_report(base, config_path=cfg_path_str)
    yp_files = find_yplus_files(base)
    yp_data = read_yplus(yp_files) if yp_files else {}
    yp_target = caseconfig.yplus_target(cfg)
    yplus_summary = check_yplus_target(yp_data, yp_target) if yp_data else {
        "available": False,
        "target": _clean_float(yp_target),
        "note": "no yPlus output found",
    }
    if (base / "postProcessing" / "yPlusSurfaces").is_dir():
        yplus_summary["distribution"] = read_yplus_distribution(base)
    surface = surface_check_report(base, config_path=cfg_path_str)

    # Overall run outcome
    end_time = caseconfig.solver_end_time(cfg)
    mon_state = monitor_status.get("status") if isinstance(monitor_status, dict) else None
    status = run_status(
        mon_state,
        bool(forces_block["converged"]),
        bool(forces_block["available"]),
        int(forces_block["iterations"]),
        forces_block["latest_time"],
        end_time,
    )

    mesh_fatal = mesh_fatal_issues(mesh)
    mesh_usable = not mesh_fatal
    surface_ok = (not surface.get("available")) or bool(surface.get("ok"))
    forces_ok = bool(
        forces_block["available"]
        and forces_block["drag_N"] is not None
        and forces_block["downforce_N"] is not None
    )
    usable = is_usable(status, forces_ok, mesh_fatal, surface_ok)

    return {
        "case_dir": str(base),
        "case_name": base.name,
        "status": status,
        "usable": usable,
        "symmetric": sym,
        "symmetry_factor": sym_factor,
        "axes": {"drag": drag_axis, "downforce": df_axis},
        "monitor": monitor_status,
        "forces": forces_block,
        "mesh": {
            "available": bool(mesh.get("available")),
            "verdict": mesh.get("verdict", "unknown"),
            "ok": mesh.get("ok"),
            "check_incomplete": bool(mesh.get("check_incomplete")),
            "solver_usable": mesh_usable,
            "fatal_issues": mesh_fatal,
            "stats": mesh.get("stats", {}),
            "layers": mesh.get("layers", {}),
            "first_layer": mesh.get("first_layer", {}),
            "issues": list(mesh.get("issues", [])),
            "warnings": list(mesh.get("warnings", [])),
        },
        "yplus": yplus_summary,
        "surface": {
            "available": bool(surface.get("available")),
            "verdict": surface.get("verdict", "unknown"),
            "ok": surface.get("ok"),
            "issues": list(surface.get("issues", [])),
            "warnings": list(surface.get("warnings", [])),
        },
    }


__all__ = [
    "evaluate_case",
    "is_usable",
    "mesh_fatal_issues",
    "monitor_status_from_texts",
    "read_monitor_status",
    "run_status",
]
