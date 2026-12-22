"""Telemetry endpoints."""

from __future__ import annotations

import asyncio
import json
import logging
import math
import shutil
from pathlib import Path
from typing import Any, Optional

from fastapi import APIRouter, HTTPException, Response

from rapidfoam.core import caseconfig
from rapidfoam.postproc.checkmesh import (
    apply_refinement_cap,
    check_mesh_quality,
    checkmesh_targets_from_dict,
    find_snappy_logs,
    gate_limits,
    parse_checkmesh,
    parse_layer_coverage,
    parse_layering_diagnostics,
    parse_refinement_cap,
    verdict_bands_from_dict,
)
from rapidfoam.postproc.fielddata import (
    find_field_min_max_files,
    parse_field_min_max,
    read_field_min_max,
)
from rapidfoam.postproc.forces import (
    axis_config_from_dict,
    check_convergence,
    find_coefficient_files,
    find_force_files,
    find_moment_files,
    find_per_part_force_files,
    is_symmetry_case,
    load_axis_config,
    normalize_coefficient_columns,
    normalize_component_columns,
    parse_tabular_dat,
    read_forces,
    window_stats,
)
from rapidfoam.postproc.layerfields import (
    find_layer_field_files,
    first_layer_coverage,
    load_summary,
    summary_from_json,
    summary_path,
)
from rapidfoam.postproc.residuals import find_residual_files, read_residuals
from rapidfoam.postproc.runhealth import assess_run, force_trend, parse_bounding
from rapidfoam.postproc.summary import monitor_status_from_texts, read_monitor_status, run_status
from rapidfoam.postproc.surfacecheck import (
    check_surface,
    find_surfacecheck_logs,
    parse_surfacecheck,
    surface_check_policy_from_dict,
)
from rapidfoam.postproc.yplus import find_yplus_files, read_yplus
from rapidfoam.web.services.telemetry import (
    _average_vector,
    _compute_aero_balance,
    _compute_coefficients,
    _downsample_columns,
    _lateral_axis_index,
    _latest_vector,
    _load_reference_quantities,
    _per_part_forces,
    _project_coefficient_columns_for_symmetry,
    _project_force_columns_for_symmetry,
    _project_moment_columns_for_symmetry,
    _read_remote_telemetry,
    _read_text_files,
    _read_text_tail_lines,
    _read_yplus_texts,
    _shift_moment_columns,
    _sorted_segments,
    _subsample_indices,
    _summarise_yplus,
    _time_dir_key,
    _yplus_target_from_config,
    cached_first_layer_coverage,
    disconnected_status,
    parse_residuals_from_log,
    parse_solver_diagnostics_from_log,
    parse_solver_equations,
    parse_solver_info_text,
    parse_stage_timing,
    prepare_study_root,
    read_remote_layer_fields,
    remote_telemetry_status,
    should_read_remote,
    summarize_run_recipe,
)
from rapidfoam.web.ssh_client import REFINEMENT_CAP_SUFFIX
from rapidfoam.web.state import ALLOWED_LOG_TYPES, CASE_NAME_REGEX, PROJECT_ROOT, ssh_client

log = logging.getLogger("rapidfoam.web")

router = APIRouter()


def _bundled_case_config(bundle: dict[str, str]) -> Optional[dict[str, Any]]:
    """The cluster case's ``case_config.json`` from a telemetry bundle, if present."""
    for path, text in bundle.items():
        if path.endswith("/case_config.json"):
            try:
                parsed = json.loads(text)
            except ValueError:
                return None
            return parsed if isinstance(parsed, dict) else None
    return None


def _case_config(case_name: str, bundle: dict[str, str]) -> Optional[dict[str, Any]]:
    """Case config: the cluster copy when the case is remote, else the local one."""
    cfg = _bundled_case_config(bundle) if bundle else None
    if cfg is None:
        cfg = caseconfig.read_case_config(
            config_path=str(PROJECT_ROOT / "configs" / f"{case_name}.json"),
            case_dir=PROJECT_ROOT / "cases" / case_name,
        )
    return cfg


def _monitor_status(case_name: str, bundle: dict[str, str]) -> Optional[dict[str, Any]]:
    """The convergence monitor's verdict: from the bundle for a cluster case, else from disk."""
    if bundle:
        status_text = next((v for p, v in bundle.items() if p.endswith("/monitor_status.json")), None)
        log_text = next((v for p, v in bundle.items() if p.endswith("/log.convergenceMonitor")), None)
        return monitor_status_from_texts(status_text, log_text)
    local_case = PROJECT_ROOT / "cases" / case_name
    return read_monitor_status(local_case) if local_case.is_dir() else None


def _assemble_force_segments(
    remote_bundle: dict[str, str],
    local_case: Path,
    drag_idx: int,
    drag_sign: int,
    df_idx: int,
    df_sign: int,
):
    """Gather and parse force/moment/coefficient segments (sync; runs in a thread).

    Returns the raw parsed histories so the caller can apply symmetry scaling and
    build the response. Heavy file reads + tabular parsing stay off the loop.
    """
    force_segments: list[str] = []
    moment_segments: list[str] = []
    coeff_segments: list[str] = []
    parts_segments: dict[str, list[str]] = {}

    if remote_bundle:
        force_segments = _sorted_segments(remote_bundle, "/force.dat", "/forces/")
        moment_segments = _sorted_segments(remote_bundle, "/moment.dat")
        coeff_segments = _sorted_segments(remote_bundle, "/coefficient.dat")
        part_items: dict[str, list[tuple[str, str]]] = {}
        for path, text in remote_bundle.items():
            if not path.endswith("/force.dat") or "/forces_" not in path:
                continue
            for segment in path.split("/"):
                if segment.startswith("forces_"):
                    part_items.setdefault(segment[len("forces_"):], []).append((path, text))
                    break
        for part, items in part_items.items():
            items.sort(key=lambda item: _time_dir_key(item[0]))
            parts_segments[part] = [text for _, text in items]

    is_local = local_case.is_dir()
    if not force_segments and is_local:
        force_segments = _read_text_files(find_force_files(local_case))
        moment_segments = _read_text_files(find_moment_files(local_case))
        coeff_segments = _read_text_files(find_coefficient_files(local_case))
    if not parts_segments and is_local:
        for part, files in find_per_part_force_files(local_case).items():
            parts_segments[part] = _read_text_files(files)

    times, force_rows, force_header = parse_tabular_dat(force_segments)
    force_cols = normalize_component_columns(force_rows, force_header)

    raw_drags: list[float] = []
    raw_downforces: list[float] = []
    if times:
        drag_key = f"total_{'xyz'[drag_idx]}"
        df_key = f"total_{'xyz'[df_idx]}"
        if drag_key in force_cols and df_key in force_cols:
            raw_drags = [v * drag_sign for v in force_cols[drag_key]]
            raw_downforces = [v * df_sign for v in force_cols[df_key]]
        else:
            legacy_files = find_force_files(local_case) if is_local else []
            if legacy_files:
                try:
                    times, raw_drags, raw_downforces = read_forces(
                        legacy_files, drag_idx, drag_sign, df_idx, df_sign
                    )
                except Exception as exc:
                    log.warning("Could not read forces: %s", exc)

    return (
        force_segments,
        moment_segments,
        coeff_segments,
        parts_segments,
        times,
        force_cols,
        raw_drags,
        raw_downforces,
    )


@router.get("/api/telemetry/forces")
async def api_telemetry_forces(
    case_name: str,
    aref: Optional[float] = None,
    lref: Optional[float] = None,
    rho: Optional[float] = None,
    velocity: Optional[float] = None,
    cofr: Optional[str] = None,
    wheelbase: Optional[float] = None,
    front_pct: Optional[float] = None,
    max_points: int = 400,
) -> dict[str, Any]:
    """Fetch force, coefficient, and component telemetry for a case.

    Drag/downforce histories are axis-mapped and doubled for symmetry cases.
    Coefficient histories prefer the solver's ``forceCoeffs`` output, but can
    be recomputed from raw forces using post-run reference overrides supplied
    as ``aref``/``lref``/``rho``/``velocity``/``cofr`` query parameters.
    ``max_points <= 0`` returns the full history (used by the CSV export).
    """
    if not CASE_NAME_REGEX.match(case_name):
        raise HTTPException(status_code=400, detail="Invalid case_name")

    local_case = PROJECT_ROOT / "cases" / case_name
    local_cfg = PROJECT_ROOT / "configs" / f"{case_name}.json"

    # Fetch the remote bundle first (single SSH command, shared 2.5 s cache) so
    # axis mapping / symmetry can use the *remote* case_config.json when the case
    # lives only on the cluster. A case that exists locally is served from local
    # files even while connected, so a local view never blocks on SSH.
    remote_bundle: dict[str, str] = {}
    remote_status: dict[str, Any] = {}
    if should_read_remote(case_name, local_case):
        remote_bundle = await _read_remote_telemetry(case_name)
        remote_status = remote_telemetry_status(case_name)
    else:
        remote_status = disconnected_status(local_case)

    bundled_cfg = _bundled_case_config(remote_bundle)

    if bundled_cfg is not None:
        drag_idx, drag_sign, df_idx, df_sign, drag_axis_name, df_axis_name = axis_config_from_dict(bundled_cfg)
        is_sym = caseconfig.has_symmetry(bundled_cfg)
        ref_cfg = bundled_cfg
    else:
        cfg_path = str(local_cfg) if local_cfg.is_file() else None
        case_dir = local_case if local_case.is_dir() else None
        drag_idx, drag_sign, df_idx, df_sign, drag_axis_name, df_axis_name = load_axis_config(
            config_path=cfg_path, case_dir=case_dir
        )
        is_sym = is_symmetry_case(config_path=cfg_path, case_dir=case_dir)
        ref_cfg = caseconfig.read_case_config(config_path=cfg_path, case_dir=case_dir)
    sym_scale = 2.0 if is_sym else 1.0
    lateral_idx = _lateral_axis_index(drag_idx, df_idx)
    symmetry = None
    if is_sym:
        # A half model found only from polyMesh/boundary has no config to say more: assume the default.
        symmetry = caseconfig.symmetry_cut(ref_cfg, lateral_idx) or {
            "axis": "xyz"[lateral_idx], "coord": None, "keep": 1,
        }
    reference = _load_reference_quantities(ref_cfg)
    stl_files = caseconfig.stl_files(ref_cfg)
    vehicle = caseconfig.vehicle_geometry(ref_cfg)
    cofr_run = list(reference.get("CofR", [0.0, 0.0, 0.0]))

    # Post-run reference overrides from the inline telemetry editor. Blank
    # fields fall back to the case configuration.
    reference_overridden = any(
        value is not None for value in (aref, lref, rho, velocity, cofr)
    )
    if rho is not None:
        reference["rho"] = round(float(rho), 6)
    if velocity is not None:
        reference["velocity"] = round(float(velocity), 4)
    if aref is not None:
        reference["Aref"] = round(float(aref), 6)
    if lref is not None:
        reference["lRef"] = round(float(lref), 6)
    cofr_effective = cofr_run
    if cofr is not None:
        try:
            parsed_cofr = [float(part) for part in str(cofr).split(",")]
        except ValueError:
            raise HTTPException(status_code=400, detail="cofr must be three comma-separated numbers") from None
        if len(parsed_cofr) != 3:
            raise HTTPException(status_code=400, detail="cofr must be three comma-separated numbers")
        cofr_effective = parsed_cofr
    reference["CofR"] = [round(v, 6) for v in cofr_effective]
    reference["dynamic_pressure"] = round(
        0.5 * reference["rho"] * reference["velocity"] * reference["velocity"], 4
    )

    # Reading + parsing the force/moment/coefficient files is CPU/IO heavy for a
    # long run; run it off the event loop.
    (
        force_segments,
        moment_segments,
        coeff_segments,
        parts_segments,
        times,
        force_cols,
        raw_drags,
        raw_downforces,
    ) = await asyncio.to_thread(
        _assemble_force_segments,
        remote_bundle,
        local_case,
        drag_idx,
        drag_sign,
        df_idx,
        df_sign,
    )

    case_cfg = _case_config(case_name, remote_bundle)
    timing_text = next(
        (v for p, v in remote_bundle.items() if p.endswith("/log.timing")), ""
    )
    if not timing_text and (local_case / "log.timing").is_file():
        try:
            timing_text = (local_case / "log.timing").read_text(encoding="utf-8", errors="replace")
        except OSError:
            timing_text = ""
    cfg_procs = None
    if isinstance(case_cfg, dict) and isinstance(case_cfg.get("parallel"), dict):
        try:
            cfg_procs = int(case_cfg["parallel"].get("n_procs"))
        except (TypeError, ValueError):
            cfg_procs = None
    run_summary = summarize_run_recipe(case_cfg, parse_stage_timing(timing_text, n_procs=cfg_procs))

    if not times:
        per_part = _per_part_forces(parts_segments, drag_idx, drag_sign, df_idx, df_sign, sym_scale)
        case_stage = "Generated"
        has_mesh = False
        remote_simple = next(
            (v for p, v in remote_bundle.items() if p.endswith("/log.simpleFoam")), None
        )
        remote_layering = next(
            (v for p, v in remote_bundle.items() if p.endswith("/log.snappyHexMesh.layering")), None
        )
        remote_snappy = next(
            (v for p, v in remote_bundle.items() if p.endswith("/log.snappyHexMesh")), None
        )
        remote_checkmesh = next(
            (v for p, v in remote_bundle.items() if p.endswith("/log.checkMesh")), None
        )
        local_simple = local_case / "log.simpleFoam"
        local_layering = local_case / "log.snappyHexMesh.layering"
        local_snappy = local_case / "log.snappyHexMesh"
        two_pass_cfg = bool(
            (local_case / "system" / "snappyHexMeshDict_layering").is_file()
            or (
                isinstance(bundled_cfg, dict)
                and isinstance(bundled_cfg.get("layers"), dict)
                and bundled_cfg["layers"].get("two_pass") is True
            )
        )
        if (local_case / "constant" / "polyMesh" / "points").is_file() or remote_checkmesh:
            has_mesh = True
            case_stage = "Meshed"
        if remote_simple is not None or local_simple.is_file():
            case_stage = "Solving"
        elif remote_layering is not None or local_layering.is_file():
            layer_tail = (
                remote_layering
                if remote_layering is not None
                else _read_text_tail_lines(local_layering, max_lines=60)
            )
            if "End" in layer_tail or "Finalising parallel run" in layer_tail:
                case_stage = "Meshed"
                has_mesh = True
            else:
                case_stage = "Meshing (Pass 2: Layers)"
        elif remote_snappy is not None or local_snappy.is_file():
            snappy_tail = (
                remote_snappy
                if remote_snappy is not None
                else _read_text_tail_lines(local_snappy, max_lines=60)
            )
            if "End" in snappy_tail or "Finalising parallel run" in snappy_tail:
                if two_pass_cfg and not (remote_checkmesh or (local_case / "log.checkMesh").is_file()):
                    case_stage = "Meshing (Pass 2 Pending)"
                else:
                    case_stage = "Meshed"
                    has_mesh = True
            else:
                case_stage = "Meshing (Pass 1)" if two_pass_cfg else "Meshing"

        message = f"No force.dat found yet for case '{case_name}'. Current stage: {case_stage}."
        if remote_status.get("transient") and not remote_bundle:
            message = remote_status["message"]
        elif ssh_client.is_connected and not remote_bundle and remote_status.get("reason"):
            message = (
                f"No telemetry fetched for case '{case_name}' from the cluster "
                f"({remote_status['reason']}). Check the remote repo path and case name."
            )
        return {
            "has_data": False,
            "case_name": case_name,
            "stage": case_stage,
            "has_mesh": has_mesh,
            "run_command": "./Allrun.parallel",
            "message": message,
            "remote_status": remote_status,
            "reference": reference,
            "stl_files": stl_files,
            "vehicle": vehicle,
            "balance": {"available": False},
            "coefficients": {"available": False, "summary": {}, "series": {}},
            "components": {"available": False},
            "per_part": per_part,
            "run_summary": run_summary,
        }

    # Apply symmetry projection to full-car values: drag/downforce (in-plane)
    # double, while side force (normal to the symmetry plane) cancels.
    drags = [v * sym_scale for v in raw_drags]
    downforces = [v * sym_scale for v in raw_downforces]
    if is_sym and force_cols:
        force_cols = _project_force_columns_for_symmetry(force_cols, lateral_idx)

    # Same window/threshold as the case's convergence monitor (and evaluate_case).
    mon_window, mon_threshold = caseconfig.monitor_settings(case_cfg)
    converged, d_pct, f_pct, d_avg, f_avg = check_convergence(
        drags, downforces, window=mon_window, threshold=mon_threshold, **caseconfig.monitor_rule(case_cfg)
    )
    per_part = _per_part_forces(
        parts_segments,
        drag_idx,
        drag_sign,
        df_idx,
        df_sign,
        sym_scale,
        total_drag=d_avg,
        total_downforce=f_avg,
    )
    # Run outcome by the rule of evaluate_case (and the trust card): a run that
    # reached endTime without converging is "completed", not still solving.
    monitor = _monitor_status(case_name, remote_bundle)
    status = run_status(
        monitor.get("status") if isinstance(monitor, dict) else None,
        converged,
        True,
        len(times),
        times[-1],
        caseconfig.solver_end_time(case_cfg),
    )
    ld_ratio = abs(f_avg / d_avg) if abs(d_avg) > 1e-3 else 0.0
    # Is the averaged value still drifting, and how much does it move between
    # blocks of the averaging window? Downforce is scaled against at least a
    # quarter of the drag, as the monitor does, so a near-zero lift is not inflated.
    trend = {
        "drag": force_trend(drags, window=mon_window),
        "downforce": force_trend(downforces, window=mon_window, scale_floor=0.25 * abs(d_avg)),
    }

    # ---- Components (force + moment), scaled to full-car if symmetric ----
    moment_times, moment_rows, moment_header = parse_tabular_dat(moment_segments)
    moment_cols = normalize_component_columns(moment_rows, moment_header)
    if is_sym and moment_cols:
        moment_cols = _project_moment_columns_for_symmetry(moment_cols, lateral_idx)
    moment_cols = _shift_moment_columns(moment_cols, force_cols, cofr_run, cofr_effective)

    # ---- Coefficients (solver output, recomputed, or config fallback) ----
    coeff_times, coeff_rows, coeff_header = parse_tabular_dat(coeff_segments)
    coeff_cols = normalize_coefficient_columns(coeff_rows, coeff_header)
    coeff_source = "forceCoeffs"
    recomputed: dict[str, list[float]] = {}
    if reference_overridden and force_cols:
        recomputed = _compute_coefficients(
            force_cols,
            moment_cols,
            drag_idx,
            drag_sign,
            df_idx,
            df_sign,
            reference["rho"],
            reference["velocity"],
            reference["Aref"],
            reference["lRef"],
        )
    if recomputed:
        coeff_cols = recomputed
        coeff_times = times
        coeff_source = "recomputed"
    elif coeff_cols:
        if is_sym:
            coeff_cols = _project_coefficient_columns_for_symmetry(coeff_cols)
    else:
        velocity_ref = reference["velocity"]
        dynamic_pressure_area = (
            0.5 * reference["rho"] * velocity_ref * velocity_ref * reference["Aref"]
        )
        if dynamic_pressure_area > 0:
            coeff_cols = {
                "Cd": [v / dynamic_pressure_area for v in drags],
                "Cl": [v / dynamic_pressure_area for v in downforces],
            }
            coeff_times = times
            coeff_source = "computed"

    coeff_summary: dict[str, dict[str, Optional[float]]] = {}
    for name in ("Cd", "Cl", "Cs", "CmPitch", "CmRoll", "CmYaw"):
        values = coeff_cols.get(name)
        if values:
            avg, pct = window_stats(values)
            coeff_summary[name] = {
                "current": round(values[-1], 5),
                "avg": round(avg, 5) if avg is not None else None,
                "pct": round(pct, 3) if pct is not None else None,
            }

    sub_indices = _subsample_indices(len(times), max_points)
    coeff_sub_indices = _subsample_indices(len(coeff_times), max_points) if coeff_times else []

    # ---- Force & moment component breakdown ----
    moment_sub_indices = _subsample_indices(len(moment_times), max_points) if moment_times else []

    force_avg_total = _average_vector(force_cols, "total")
    moment_avg_total = _average_vector(moment_cols, "total")
    effective_wheelbase = wheelbase if wheelbase is not None else vehicle.get("wheelbase")
    effective_front_pct = front_pct if front_pct is not None else vehicle.get("front_weight_pct")
    balance = _compute_aero_balance(
        force_avg_total,
        moment_avg_total,
        cofr_effective,
        drag_idx,
        drag_sign,
        df_idx,
        df_sign,
        effective_wheelbase,
        effective_front_pct,
    )

    force_components = {
        "available": bool(force_cols),
        "iterations": [times[i] for i in sub_indices],
        "series": _downsample_columns(force_cols, sub_indices),
        "latest": {
            "total": _latest_vector(force_cols, "total"),
            "pressure": _latest_vector(force_cols, "pressure"),
            "viscous": _latest_vector(force_cols, "viscous"),
        },
        "average": {
            "total": force_avg_total,
            "pressure": _average_vector(force_cols, "pressure"),
            "viscous": _average_vector(force_cols, "viscous"),
        },
    }
    moment_components = {
        "available": bool(moment_cols),
        "iterations": [moment_times[i] for i in moment_sub_indices],
        "series": _downsample_columns(moment_cols, moment_sub_indices),
        "latest": {
            "total": _latest_vector(moment_cols, "total"),
            "pressure": _latest_vector(moment_cols, "pressure"),
            "viscous": _latest_vector(moment_cols, "viscous"),
        },
        "average": {
            "total": moment_avg_total,
            "pressure": _average_vector(moment_cols, "pressure"),
            "viscous": _average_vector(moment_cols, "viscous"),
        },
    }

    return {
        "has_data": True,
        "case_name": case_name,
        "is_symmetry": is_sym,
        "symmetry": symmetry,
        "remote_status": remote_status,
        "drag_axis": drag_axis_name,
        "downforce_axis": df_axis_name,
        "total_iterations": len(times),
        "latest_iteration": times[-1] if times else 0,
        "converged": converged,
        "run_status": status,
        "end_time": caseconfig.solver_end_time(case_cfg),
        "drag_avg": round(d_avg, 3),
        "downforce_avg": round(f_avg, 3),
        "drag_pct": round(d_pct, 3),
        "downforce_pct": round(f_pct, 3),
        "ld_ratio": round(ld_ratio, 3),
        "monitor_window": mon_window,
        "monitor_threshold": mon_threshold,
        "trend": trend,
        "reference": reference,
        "stl_files": stl_files,
        "vehicle": vehicle,
        "balance": balance,
        "series": {
            "iterations": [times[i] for i in sub_indices],
            "drag": [round(drags[i], 3) for i in sub_indices],
            "downforce": [round(downforces[i], 3) for i in sub_indices],
        },
        "coefficients": {
            "available": bool(coeff_cols),
            "source": coeff_source if coeff_cols else None,
            "summary": coeff_summary,
            "series": {
                "iterations": [coeff_times[i] for i in coeff_sub_indices],
                **_downsample_columns(coeff_cols, coeff_sub_indices),
            },
        },
        "components": {
            "available": bool(force_cols) or bool(moment_cols),
            "force": force_components,
            "moment": moment_components,
        },
        "per_part": per_part,
        "run_summary": run_summary,
    }


@router.get("/api/telemetry/export")
async def api_telemetry_export(case_name: str, format: str = "csv") -> Response:
    """Export the telemetry histories as CSV or JSON for offline analysis."""
    if not CASE_NAME_REGEX.match(case_name):
        raise HTTPException(status_code=400, detail="Invalid case_name")

    data = await api_telemetry_forces(case_name, max_points=0)
    if not data.get("has_data"):
        raise HTTPException(status_code=404, detail=f"No telemetry available for case '{case_name}'")

    if format.lower() == "json":
        payload = json.dumps(data, indent=2)
        return Response(
            content=payload,
            media_type="application/json",
            headers={"Content-Disposition": f'attachment; filename="{case_name}_telemetry.json"'},
        )

    series = data.get("series", {})
    iterations = series.get("iterations", [])
    drags = series.get("drag", [])
    downforces = series.get("downforce", [])

    coeff_series = (data.get("coefficients") or {}).get("series", {})
    coeff_names = [name for name in ("Cd", "Cl", "Cs", "CmPitch", "CmRoll", "CmYaw") if name in coeff_series]
    coeff_lookup: dict[str, dict[float, Optional[float]]] = {}
    for name in coeff_names:
        coeff_lookup[name] = {
            round(t, 8): v
            for t, v in zip(coeff_series.get("iterations", []), coeff_series[name])
        }

    header = ["iteration", "drag_N", "downforce_N", "L_over_D"] + coeff_names
    lines = [",".join(header)]
    for index, iteration in enumerate(iterations):
        drag = drags[index] if index < len(drags) else None
        downforce = downforces[index] if index < len(downforces) else None
        ld = abs(downforce / drag) if drag not in (None, 0) and downforce is not None else None
        row = [
            str(iteration),
            "" if drag is None else f"{drag:.4f}",
            "" if downforce is None else f"{downforce:.4f}",
            "" if ld is None else f"{ld:.4f}",
        ]
        key = round(float(iteration), 8)
        for name in coeff_names:
            value = coeff_lookup[name].get(key)
            row.append("" if value is None else f"{value:.6f}")
        lines.append(",".join(row))

    return Response(
        content="\n".join(lines) + "\n",
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{case_name}_telemetry.csv"'},
    )




@router.get("/api/telemetry/residuals")
async def api_telemetry_residuals(case_name: str) -> dict[str, Any]:
    """Parse solver residuals from solverInfo.dat or log.simpleFoam with aligned iterations."""
    if not CASE_NAME_REGEX.match(case_name):
        raise HTTPException(status_code=400, detail="Invalid case_name")

    rows: dict[float, dict[str, float]] = {}

    # 1. Check remote cluster first (only when the case is cluster-only)
    if should_read_remote(case_name, PROJECT_ROOT / "cases" / case_name):
        bundle = await _read_remote_telemetry(case_name)
        solverinfo = _sorted_segments(bundle, "/solverInfo.dat") or _sorted_segments(
            bundle, "/residuals.dat"
        )
        if solverinfo:
            rows = parse_solver_info_text("\n".join(solverinfo))

        # Fallback to the solver log if no solverInfo.dat is present
        if not rows:
            log_text = next(
                (value for path, value in bundle.items() if path.endswith("/log.simpleFoam")),
                "",
            )
            if log_text:
                rows = parse_residuals_from_log(log_text)

    # 2. Check local case directory if no rows yet
    local_case = PROJECT_ROOT / "cases" / case_name
    if not rows and local_case.is_dir():
        res_files = find_residual_files(local_case)
        if res_files:
            try:
                data_dict, headers = read_residuals(res_files)
                times = data_dict.get("Time", [])
                for idx, t in enumerate(times):
                    if t is not None:
                        t_key = round(float(t), 8)
                        row = {}
                        for h in headers:
                            val = data_dict.get(h, [])[idx] if idx < len(data_dict.get(h, [])) else None
                            if val is not None and math.isfinite(val) and val > 0:
                                row[h] = float(val)
                        rows[t_key] = row
            except Exception as exc:
                log.warning("Could not read local residual files: %s", exc)

        # Fallback to local log.simpleFoam
        if not rows:
            local_log = local_case / "log.simpleFoam"
            if local_log.is_file():
                try:
                    log_content = _read_text_tail_lines(local_log, max_lines=5000)
                    rows = parse_residuals_from_log(log_content)
                except Exception as exc:
                    log.warning("Could not read local log.simpleFoam: %s", exc)

    if not rows:
        return {
            "has_data": False,
            "message": f"No residual data or log.simpleFoam found for case '{case_name}'.",
        }

    sorted_iters = sorted(rows.keys())
    if not sorted_iters:
        return {"has_data": False, "message": "No iterations found in residual data."}

    # Each model's own scale variable, under its own name.
    turb = next((v for v in ("omega", "epsilon", "nuTilda")
                 if any(v in row or f"{v}_initial" in row for row in rows.values())), "omega")
    var_candidates = {
        "p": ["p_initial", "p"],
        "Ux": ["Ux_initial", "Ux"],
        "Uy": ["Uy_initial", "Uy"],
        "Uz": ["Uz_initial", "Uz"],
        "k": ["k_initial", "k"],
        turb: [f"{turb}_initial", turb],
    }

    all_vars = ["p", "Ux", "Uy", "Uz", "k", turb]
    residuals_aligned: dict[str, list[Optional[float]]] = {v: [] for v in all_vars}

    for it in sorted_iters:
        row = rows[it]
        for v in all_vars:
            val = None
            for cand in var_candidates[v]:
                if cand in row and row[cand] is not None:
                    val = round(row[cand], 8)
                    break
            residuals_aligned[v].append(val)

    # Downsample if iterations > 400 to keep UI rendering fast while showing entire run
    max_pts = 400
    if len(sorted_iters) > max_pts:
        step = math.ceil(len(sorted_iters) / max_pts)
        sub_indices = list(range(0, len(sorted_iters), step))
        if (len(sorted_iters) - 1) not in sub_indices:
            sub_indices.append(len(sorted_iters) - 1)

        iters_sub = [int(sorted_iters[i]) for i in sub_indices]
        residuals_sub = {v: [residuals_aligned[v][i] for i in sub_indices] for v in all_vars}
    else:
        iters_sub = [int(it) for it in sorted_iters]
        residuals_sub = residuals_aligned

    return {
        "has_data": True,
        "total_iterations": len(sorted_iters),
        "latest_iteration": int(sorted_iters[-1]),
        "iterations": iters_sub,
        "residuals": residuals_sub,
    }


def _parse_solver_texts(content: str, solverinfo_text: str) -> tuple[dict, dict, Any]:
    """(equations, per-iteration rows, bounding) from the solver log and solverInfo.dat."""
    # Per-equation final residual / iters / converged flag / solver name from
    # solverInfo.dat — the residuals series only carries initial residuals.
    equations = parse_solver_equations(solverinfo_text) if solverinfo_text else {}
    rows = parse_solver_diagnostics_from_log(content) if content else {}
    bounding = parse_bounding(content) if rows else None
    return equations, rows, bounding


@router.get("/api/telemetry/solver")
async def api_telemetry_solver(case_name: str) -> dict[str, Any]:
    """Return solver-health diagnostics: continuity, linear effort, timing, and ETA."""
    if not CASE_NAME_REGEX.match(case_name):
        raise HTTPException(status_code=400, detail="Invalid case_name")

    content = ""
    solverinfo_text = ""
    bundle: dict[str, str] = {}
    local_case = PROJECT_ROOT / "cases" / case_name
    if should_read_remote(case_name, local_case):
        bundle = await _read_remote_telemetry(case_name)
        content = next(
            (value for path, value in bundle.items() if path.endswith("/log.simpleFoam")),
            "",
        )
        solverinfo_text = "\n".join(_sorted_segments(bundle, "/solverInfo.dat"))

    if not content and local_case.is_dir():
        local_log = local_case / "log.simpleFoam"
        if local_log.is_file():
            content = await asyncio.to_thread(_read_text_tail_lines, local_log)
    if not solverinfo_text and local_case.is_dir():
        residual_files = find_residual_files(local_case)
        if residual_files:
            solverinfo_text = await asyncio.to_thread(lambda: "\n".join(_read_text_files(residual_files)))

    # Parsing tens of thousands of log lines takes ~0.1 s: off the event loop.
    equations, rows, bounding = await asyncio.to_thread(_parse_solver_texts, content, solverinfo_text)
    if not rows:
        return {
            "has_data": False,
            "case_name": case_name,
            "equations": equations,
            "message": f"No solver diagnostics found for case '{case_name}'.",
        }

    sorted_iters = sorted(rows.keys())
    iterations = [int(it) for it in sorted_iters]
    continuity_global = [rows[it]["continuity_global"] for it in sorted_iters]
    continuity_cumulative = [rows[it]["continuity_cumulative"] for it in sorted_iters]
    linear_iters = [rows[it]["linear_iters"] for it in sorted_iters]
    linear_iters_max = [rows[it]["linear_iters_max"] for it in sorted_iters]
    execution_time = [rows[it]["execution_time"] for it in sorted_iters]

    # Iteration rate from the two most recent fully timed steps.
    timed = [(it, rows[it]["execution_time"]) for it in sorted_iters if rows[it]["execution_time"]]
    iterations_per_second: Optional[float] = None
    if len(timed) >= 2:
        (it0, et0), (it1, et1) = timed[-2], timed[-1]
        if et1 > et0:
            iterations_per_second = (it1 - it0) / (et1 - et0)
    elif timed:
        it1, et1 = timed[-1]
        if et1 > 0:
            iterations_per_second = it1 / et1

    elapsed = execution_time[-1] if execution_time and execution_time[-1] is not None else None
    # The cluster copy of case_config.json for a remote case (the local config
    # alone left end_time, and so the ETA, empty for cluster-only cases).
    end_time = caseconfig.solver_end_time(_case_config(case_name, bundle))
    remaining = (end_time - iterations[-1]) if end_time is not None else None
    eta_seconds = (
        remaining / iterations_per_second
        if remaining is not None and remaining > 0 and iterations_per_second
        else (0.0 if remaining is not None and remaining <= 0 else None)
    )

    sub_indices = _subsample_indices(len(iterations))
    latest_continuity = next(
        (value for value in reversed(continuity_global) if value is not None), None
    )
    return {
        "has_data": True,
        "case_name": case_name,
        "total_iterations": len(iterations),
        "latest_iteration": iterations[-1],
        "iterations_per_second": round(iterations_per_second, 4) if iterations_per_second is not None else None,
        "elapsed_seconds": round(elapsed, 2) if elapsed is not None else None,
        "end_time": end_time,
        "eta_seconds": round(eta_seconds, 1) if eta_seconds is not None else None,
        "latest_continuity_global": latest_continuity,
        "latest_linear_iters": linear_iters[-1],
        "bounding": bounding,
        "equations": equations,
        "series": {
            "iterations": [iterations[i] for i in sub_indices],
            "continuity_global": [continuity_global[i] for i in sub_indices],
            "continuity_cumulative": [continuity_cumulative[i] for i in sub_indices],
            "linear_iters": [linear_iters[i] for i in sub_indices],
            "linear_iters_max": [linear_iters_max[i] for i in sub_indices],
        },
    }


@router.get("/api/telemetry/mesh")
async def api_telemetry_mesh(case_name: str) -> dict[str, Any]:
    """Verify mesh quality from the checkMesh and snappyHexMesh logs.

    Returns the parsed checkMesh metrics, the per-patch boundary-layer coverage
    and an overall verdict, using the case's configured limits where available.
    """
    if not CASE_NAME_REGEX.match(case_name):
        raise HTTPException(status_code=400, detail="Invalid case_name")

    checkmesh_text = ""
    snappy_text = ""
    cap_text = ""
    config_dict: Optional[dict[str, Any]] = None
    yplus_files: list[Path] = []
    yplus_data: dict[str, dict[str, float]] = {}
    field_min_max: dict[str, Any] = {}
    layer_field_bytes: list[bytes] = []
    layer_status: dict[str, Any] = {}
    # The job's small first-layer summary, when it wrote one (preferred over the fields).
    layer_summary: Optional[dict[str, Any]] = None

    # 1. Remote cluster first (only when the case is cluster-only).
    local_case = PROJECT_ROOT / "cases" / case_name
    if should_read_remote(case_name, local_case):
        bundle = await _read_remote_telemetry(case_name)
        checkmesh_text = next(
            (value for path, value in bundle.items() if path.endswith("/log.checkMesh")), ""
        )
        snappy_text = "\n".join(
            value for path, value in sorted(bundle.items())
            if "/log.snappyHexMesh" in path and not path.endswith(REFINEMENT_CAP_SUFFIX)
        )
        # The maxGlobalCells stop lines, grepped from the whole log (the tail above misses them).
        cap_text = "\n".join(
            value for path, value in sorted(bundle.items()) if path.endswith(REFINEMENT_CAP_SUFFIX)
        )
        yplus_data = _read_yplus_texts(_sorted_segments(bundle, "/yPlus.dat"))
        for path, text in bundle.items():
            if path.endswith("/fieldMinMax.dat"):
                field_min_max.update(parse_field_min_max(text))
        summary_text = next(
            (value for path, value in bundle.items() if path.endswith("/meshDiagnostics/first_layer.json")), ""
        )
        if summary_text:
            try:
                layer_summary = summary_from_json(json.loads(summary_text))
            except ValueError:
                layer_summary = None
        if layer_summary is None and bundle:
            # No summary (meshed before it existed): fetch the fields, size-checked first.
            layer_field_bytes, layer_status = await read_remote_layer_fields(case_name)
        cfg_text = next(
            (value for path, value in bundle.items() if path.endswith("/case_config.json")), ""
        )
        if cfg_text:
            try:
                parsed_cfg = json.loads(cfg_text)
                if isinstance(parsed_cfg, dict):
                    config_dict = parsed_cfg
            except ValueError:
                config_dict = None

    # 2. Local case directory fallback.
    if not checkmesh_text and (local_case / "log.checkMesh").is_file():
        checkmesh_text = _read_text_tail_lines(local_case / "log.checkMesh")
    if not snappy_text:
        snappy_logs = find_snappy_logs(local_case)
        if snappy_logs:
            snappy_text = "\n".join(_read_text_tail_lines(p) for p in snappy_logs)
    if not yplus_data:
        yplus_files = find_yplus_files(local_case)
        if yplus_files:
            yplus_data = read_yplus(yplus_files)
    if local_case.is_dir() and not field_min_max:
        field_min_max = read_field_min_max(find_field_min_max_files(local_case))
    if layer_summary is None and not layer_field_bytes:
        layer_summary = await asyncio.to_thread(load_summary, summary_path(local_case))
    if layer_summary is not None:
        layer_sources: list[Path | bytes] = []
    elif not layer_field_bytes:
        layer_sources = find_layer_field_files(local_case)
    else:
        layer_sources = list(layer_field_bytes)
    if config_dict is None:
        config_dict = caseconfig.read_case_config(
            config_path=str(PROJECT_ROOT / "configs" / f"{case_name}.json"),
            case_dir=local_case,
        )

    if not checkmesh_text and not snappy_text:
        return {
            "has_data": False,
            "case_name": case_name,
            "message": f"No checkMesh or snappyHexMesh log found for case '{case_name}'.",
        }

    stats = parse_checkmesh(checkmesh_text)
    layers = parse_layer_coverage(snappy_text)
    targets = checkmesh_targets_from_dict(config_dict)
    summary = check_mesh_quality(
        stats,
        layers,
        int(targets["target_layers"]) if "target_layers" in targets else None,
        **gate_limits(targets),
        bands=verdict_bands_from_dict(config_dict),
        has_symmetry=caseconfig.has_symmetry(config_dict),
    )
    apply_refinement_cap(summary, parse_refinement_cap(snappy_text + "\n" + cap_text))
    summary["layering"] = parse_layering_diagnostics(snappy_text)

    # Cross-reference the realised near-wall y+ (from the yPlus function object)
    # against the sizing target so "layers all present" is not mistaken for
    # "layers at the right height".
    yplus_target = _yplus_target_from_config(config_dict)
    summary["y_plus"] = _summarise_yplus(yplus_data, yplus_target)
    summary["field_min_max"] = field_min_max
    # First-layer coverage from snappy's preserved nSurfaceLayers field: the
    # per-patch average cannot show how many faces carry no prism layer at all.
    # Decoding the fields can take seconds on a large mesh: keep it off the event
    # loop, and reuse the cached result for unchanged local files.
    # The job's summary needs no decoding at all.
    if layer_summary is not None:
        summary["first_layer"] = {**layer_summary, "source": "summary"}
    elif layer_sources and all(isinstance(source, Path) for source in layer_sources):
        summary["first_layer"] = await asyncio.to_thread(cached_first_layer_coverage, list(layer_sources))
    else:
        summary["first_layer"] = await asyncio.to_thread(first_layer_coverage, layer_sources)
    if not summary["first_layer"].get("available") and layer_status.get("reason"):
        summary["first_layer"]["note"] = layer_status["reason"]
        if layer_status.get("bytes"):
            summary["first_layer"]["remote_bytes"] = layer_status["bytes"]

    return {"has_data": True, "case_name": case_name, **summary}


@router.get("/api/telemetry/surface")
async def api_telemetry_surface(case_name: str) -> dict[str, Any]:
    """Report surface integrity from the surfaceCheck log.

    Report-only: the pipeline only aborts on a defect when
    ``surface_check.enforce`` is set. A symmetry half model is open along the
    cut and is exempt from the closure requirement.
    """
    if not CASE_NAME_REGEX.match(case_name):
        raise HTTPException(status_code=400, detail="Invalid case_name")

    surface_text = ""
    config_dict: Optional[dict[str, Any]] = None
    local_case = PROJECT_ROOT / "cases" / case_name

    # 1. Remote cluster first (only when the case is cluster-only).
    if should_read_remote(case_name, local_case):
        bundle = await _read_remote_telemetry(case_name)
        surface_text = "\n".join(
            value for path, value in bundle.items() if "/log.surfaceCheck" in path
        )
        cfg_text = next(
            (value for path, value in bundle.items() if path.endswith("/case_config.json")), ""
        )
        if cfg_text:
            try:
                parsed_cfg = json.loads(cfg_text)
                if isinstance(parsed_cfg, dict):
                    config_dict = parsed_cfg
            except ValueError:
                config_dict = None

    # 2. Local case directory fallback.
    if not surface_text:
        surface_logs = find_surfacecheck_logs(local_case)
        if surface_logs:
            surface_text = "\n".join(_read_text_tail_lines(p) for p in surface_logs)
    if config_dict is None:
        config_dict = caseconfig.read_case_config(
            config_path=str(PROJECT_ROOT / "configs" / f"{case_name}.json"),
            case_dir=local_case,
        )

    if not surface_text:
        return {
            "has_data": False,
            "case_name": case_name,
            "message": f"No surfaceCheck log found for case '{case_name}'.",
        }

    summary = check_surface(
        parse_surfacecheck(surface_text),
        has_symmetry=caseconfig.has_symmetry(config_dict),
        **surface_check_policy_from_dict(config_dict),
    )
    return {"has_data": True, "case_name": case_name, **summary}


@router.get("/api/telemetry/trust")
async def api_telemetry_trust(case_name: str) -> dict[str, Any]:
    """One "can I trust this result?" verdict, with the checks behind it.

    Combines the run outcome, mesh, surface, force drift/spread and turbulence
    clipping. ``usable``/``status`` use exactly the rule of
    ``postproc.summary.evaluate_case``, so the Studio never disagrees with the
    benchmark scoring.
    """
    if not CASE_NAME_REGEX.match(case_name):
        raise HTTPException(status_code=400, detail="Invalid case_name")

    # Independent reads: run them together so the slow one (the mesh logs and
    # layer fields) is not added to the others. Remote reads are single-flight
    # per case, so this costs no extra SSH traffic.
    forces, solver, mesh, surface = await asyncio.gather(
        api_telemetry_forces(case_name, max_points=2),
        api_telemetry_solver(case_name),
        api_telemetry_mesh(case_name),
        api_telemetry_surface(case_name),
    )

    # Nothing was read: that is no verdict on the case.
    remote_status = forces.get("remote_status") or {}
    if remote_status.get("transient") and not remote_status.get("held"):
        return {"case_name": case_name, "verdict": "unavailable", "usable": None, "checks": [],
                "message": remote_status["message"]}

    local_case = PROJECT_ROOT / "cases" / case_name
    bundle: dict[str, str] = {}
    if should_read_remote(case_name, local_case):
        bundle = await _read_remote_telemetry(case_name)
    monitor = _monitor_status(case_name, bundle)
    end_time = caseconfig.solver_end_time(_case_config(case_name, bundle))

    has_forces = bool(forces.get("has_data"))
    yplus = mesh.get("y_plus") if isinstance(mesh.get("y_plus"), dict) else {}
    report = assess_run(
        monitor=monitor,
        forces_available=has_forces,
        converged=bool(forces.get("converged")),
        iterations=int(forces.get("total_iterations") or 0),
        latest_iteration=forces.get("latest_iteration") if has_forces else None,
        end_time=end_time,
        mesh=mesh if mesh.get("has_data") else None,
        surface=surface if surface.get("has_data") else None,
        trend=forces.get("trend"),
        bounding=solver.get("bounding"),
        yplus_missed=yplus.get("missed") or (),
    )
    return {"case_name": case_name, "monitor": monitor, **report}


@router.get("/api/telemetry/grid")
async def api_telemetry_grid(base: str) -> dict[str, Any]:
    """Grid-independence study over a base's fidelity or refinement levels.

    Reads local cases directly. When the cluster is connected and holds levels
    for this base (e.g. a submitted study), those are pulled from the shared
    remote bundle and staged alongside any local ones so the study spans both.
    """
    if not CASE_NAME_REGEX.match(base):
        raise HTTPException(status_code=400, detail="Invalid base name")
    from rapidfoam.postproc.gridstudy import grid_study

    root, temp_root = await prepare_study_root(base, PROJECT_ROOT / "cases")
    try:
        report = await asyncio.to_thread(grid_study, base, cases_root=root)
    finally:
        if temp_root is not None:
            shutil.rmtree(temp_root, ignore_errors=True)
    return {"base": base, **report}


@router.get("/api/telemetry/logs")
async def api_telemetry_logs(case_name: str, log_type: str = "simpleFoam", lines: int = 100) -> dict[str, Any]:
    """Tail log files with strict type whitelisting and length limits."""
    if not CASE_NAME_REGEX.match(case_name):
        raise HTTPException(status_code=400, detail="Invalid case_name")
    if log_type not in ALLOWED_LOG_TYPES:
        raise HTTPException(status_code=400, detail=f"Unsupported log_type: {log_type}")

    safe_lines = max(1, min(int(lines), 2000))
    filename = f"log.{log_type}"
    content = ""
    local_file = PROJECT_ROOT / "cases" / case_name / filename

    if should_read_remote(case_name, PROJECT_ROOT / "cases" / case_name):
        remote_path = f"{ssh_client.remote_repo_path}/cases/{case_name}/{filename}"
        content = await asyncio.to_thread(ssh_client.read_remote_text, remote_path, max_lines=safe_lines)

    if not content and local_file.is_file():
        # Only the tail, read backwards, in a worker thread: this endpoint is
        # polled every few seconds while a multi-MB log.simpleFoam grows.
        content = await asyncio.to_thread(_read_text_tail_lines, local_file, safe_lines)

    return {
        "case_name": case_name,
        "log_type": log_type,
        "content": content or f"No entries in {filename} yet.",
        "log_file": filename,
        "size_bytes": len((content or "").encode("utf-8")),
    }


