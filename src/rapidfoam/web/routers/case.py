"""Case generation, submission, download and domain-preview endpoints."""

from __future__ import annotations

import asyncio
import json
import shlex
import threading
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.concurrency import run_in_threadpool

from rapidfoam.config import effective_config, find_stl, validate
from rapidfoam.core.axes import flow_axis_index_sign, up_axis_index
from rapidfoam.geometry.stl import EdgeStats, FeatureAngleStats, stl_analyze_full
from rapidfoam.meshing.domain import compute_domain_box
from rapidfoam.meshing.plan import needs_stl_statistics as _needs_stl_statistics
from rapidfoam.web.routers.stl import _stl_info_cached
from rapidfoam.web.schemas import (
    CaseDownloadRequest,
    DomainBoxRequest,
    GenerateCaseRequest,
    JobCancelRequest,
    JobSubmitRequest,
    RefinementStudyRequest,
)
from rapidfoam.web.services.downloads import _run_download
from rapidfoam.web.services.geometry import (
    _local_stl_exists,
    frontal_area_cache_file,
    layer_preview,
    per_surface_preview,
    preview_frontal_area,
    preview_ground_gap_parts,
    preview_plan,
    regions_preview,
)
from rapidfoam.web.services.telemetry import clear_cluster_submission, record_cluster_submission
from rapidfoam.web.state import (
    CASE_NAME_REGEX,
    JOB_ID_REGEX,
    PROJECT_ROOT,
    _download_progress,
    _download_progress_lock,
    _get_download_progress,
    _list_download_progress,
    _set_download_progress,
    ssh_client,
)

router = APIRouter()

# stl_analyze_full streams the whole file (minutes for the 2 GB of DrivAer STLs). Case setup asks for the
# domain box on every geometry or config change, and this ran inside the event loop, so the whole Studio
# froze each time. Results are kept per file version and computed in a worker thread, once.
_analysis_cache: dict[tuple[str, int, int], Any] = {}
_analysis_locks: dict[tuple[str, int, int], threading.Lock] = {}
_analysis_guard = threading.Lock()


def _analyze_cached(p: Path) -> Any:
    st = p.stat()
    key = (str(p.resolve()), st.st_size, st.st_mtime_ns)
    with _analysis_guard:
        hit = _analysis_cache.get(key)
        lock = _analysis_locks.setdefault(key, threading.Lock())
    if hit is not None:
        return hit
    with lock:
        with _analysis_guard:
            hit = _analysis_cache.get(key)
        if hit is None:
            hit = stl_analyze_full(p)
            with _analysis_guard:
                _analysis_cache[key] = hit
    return hit


def _stl_paths(names: list[str]) -> dict[str, Path]:
    """{stem: path} of each configured STL found in stl/."""
    out = {}
    for sname in names:
        safe_sname = Path(sname).name
        stem = safe_sname.rsplit(".", 1)[0] if "." in safe_sname else safe_sname
        p = find_stl(PROJECT_ROOT / "stl", safe_sname)
        if p and p.is_file():
            out[stem] = p
    return out


def _analyze_stls(names: list[str], full: bool = True) -> list[tuple[str, Any]]:
    """(stem, analysis) for each configured STL found in stl/; unreadable files are skipped.

    ``full=False`` returns only the exact name, triangle count and bounds, from the library's cache
    (kept on disk), with no edge or angle statistics: a full pass over a large ASCII STL takes
    seconds (8 s for 223 MB) and its statistics are read only by ``mesh_params.auto_size`` and
    ``auto_feature_angle``. Generation always reads the full files.
    """
    out = []
    for sname in names:
        safe_sname = Path(sname).name
        stem = safe_sname.rsplit(".", 1)[0] if "." in safe_sname else safe_sname
        p = find_stl(PROJECT_ROOT / "stl", safe_sname)
        if p and p.is_file():
            try:
                if full:
                    out.append((stem, _analyze_cached(p)))
                else:
                    name, n_tri, bounds = _stl_info_cached(p)
                    out.append((stem, (name, n_tri, bounds, None, None)))
            except Exception:
                continue
    return out


@router.post("/api/geometry/domain-box")
async def api_geometry_domain_box(req: DomainBoxRequest) -> dict[str, Any]:
    """Compute and preview the OpenFOAM wind tunnel domain box."""
    cfg = req.config
    try:
        merged = effective_config(cfg)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid configuration format: {exc}") from exc

    # Gather STL edge and crease-angle statistics for feature-based auto-sizing
    # (and bounds when the caller did not supply them), one streaming pass per file version.
    feature_stats = EdgeStats()
    angle_stats = FeatureAngleStats()
    stats_by_stem: dict[str, EdgeStats] = {}
    extents_by_stem: dict[str, list[float]] = {}
    have_stats = False
    computed_min = [float("inf")] * 3
    computed_max = [float("-inf")] * 3
    full = _needs_stl_statistics(merged)
    for stem, analysis in await run_in_threadpool(_analyze_stls, list(cfg.get("stl_files", [])), full):
        _, _, b, stats, angles = analysis
        if stats is not None:
            feature_stats.merge(stats)
            angle_stats.merge(angles)
            stats_by_stem[stem] = stats
            have_stats = True
        extents_by_stem[stem] = [b[1][i] - b[0][i] for i in range(3)]
        for i in range(3):
            computed_min[i] = min(computed_min[i], b[0][i])
            computed_max[i] = max(computed_max[i], b[1][i])

    bounds_tuple = None
    if req.bounds and "min" in req.bounds and "max" in req.bounds:
        bounds_tuple = (req.bounds["min"], req.bounds["max"])
    elif computed_min[0] != float("inf"):
        bounds_tuple = (computed_min, computed_max)
    else:
        # Default reference geometry bounds (half-model)
        bounds_tuple = ([-0.7, 0.035, -1.8], [0.7, 1.1, 1.2])

    stats_for_sizing = feature_stats if have_stats else None
    stats_for_angle = angle_stats if angle_stats.n_angles > 0 else None

    try:
        # If explicit domain_box coordinates are configured, use them for domain
        flow_idx, _ = flow_axis_index_sign(merged)
        up_idx = up_axis_index(merged)
        lateral_idx = next(i for i in range(3) if i != flow_idx and i != up_idx)
        stl_by_stem = _stl_paths(list(cfg.get("stl_files", [])))
        blockage_info = None
        explicit_box = merged.get("domain_box")  # top level or under overrides
        if isinstance(explicit_box, dict) and "min" in explicit_box and "max" in explicit_box:
            domain = explicit_box
        else:
            domain = compute_domain_box(merged, bounds_tuple)
            blockage = merged.get("domain", {}).get("blockage")
            # Frontal area of the full STLs, exactly as case generation measures it and from the same
            # cache, so a blockage target gives the walls generation will. The window comes from the exact
            # bounds read on the server, as in generation (the browser's may be float32-rounded).
            # Without a target it is still reported, so the Studio shows the blockage of the domain drawn.
            if stl_by_stem:
                exact = (computed_min, computed_max) if computed_min[0] != float("inf") else bounds_tuple
                lo, hi = exact
                factor_box = compute_domain_box(merged, exact)
                window = (max(lo[lateral_idx], factor_box["min"][lateral_idx]),
                          min(hi[lateral_idx], factor_box["max"][lateral_idx]),
                          max(lo[up_idx], factor_box["min"][up_idx]), min(hi[up_idx], factor_box["max"][up_idx]))
                # Without a target the readout is a bonus: an area not yet measured is measured in the
                # background, the domain is returned at once and the Studio asks again ("pending").
                cache_file = frontal_area_cache_file(PROJECT_ROOT)
                area = await run_in_threadpool(lambda: preview_frontal_area(
                    list(stl_by_stem.values()), (lateral_idx, up_idx), window, cache_file, wait=bool(blockage)))
                if area is not None:
                    if blockage:
                        domain = compute_domain_box(merged, exact, frontal_area=area)
                    section = ((domain["max"][lateral_idx] - domain["min"][lateral_idx])
                               * (domain["max"][up_idx] - domain["min"][up_idx]))
                    blockage_info = {"target": float(blockage) if blockage else None,
                                     "frontal_area": round(area, 6),
                                     "blockage": round(area / section, 6) if section > 0 else None,
                                     "preview": True}
                else:
                    blockage_info = {"target": None, "frontal_area": None, "blockage": None,
                                     "preview": True, "pending": True}
            elif blockage:
                blockage_info = {"target": float(blockage), "frontal_area": None, "blockage": None,
                                 "preview": True, "note": "no local STL to measure the frontal area"}

        gg_parts, gg_missing = await run_in_threadpool(preview_ground_gap_parts, merged, stl_by_stem)
        planned = preview_plan(merged, cfg, bounds_tuple, stats_for_sizing, stats_for_angle,
                               domain_box=domain, ground_gap_parts=gg_parts,
                               per_surface_stats=stats_by_stem, per_surface_extents=extents_by_stem)
        center_lateral = (bounds_tuple[0][lateral_idx] + bounds_tuple[1][lateral_idx]) / 2.0
        return {
            "domain_blockage": blockage_info,
            "refinement": {**regions_preview(planned[1], cfg), "ground_gap_missing_parts": gg_missing},
            "domain_box": domain,
            "bounds": {"min": bounds_tuple[0], "max": bounds_tuple[1]},
            "auto_symmetry_plane": round(center_lateral, 4),
            "lateral_axis": "xyz"[lateral_idx],
            "layer_preview": layer_preview(merged, cfg, bounds_tuple, stats_for_sizing, stats_for_angle,
                                           planned=planned),
            "per_surface": per_surface_preview(
                merged, cfg, stats_by_stem, extents_by_stem,
                list(
                    cfg.get("stl_names")
                    or [n.rsplit(".", 1)[0] if "." in n else n for n in cfg.get("stl_files", [])]
                ),
                base_cell_size=float(planned[1].mesh_params["base_cell_size"]),
            ),
        }
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/api/case/check-exists")
async def api_case_check_exists(case_name: str) -> dict[str, Any]:
    """Check if a case name already exists locally or on cluster, and whether it's currently running."""
    safe_name = case_name.strip()
    if not safe_name:
        return {"case_name": "", "exists": False, "local_exists": False, "cluster_exists": False, "is_running": False}
    if not CASE_NAME_REGEX.match(safe_name):
        raise HTTPException(
            status_code=400,
            detail="case_name must contain only alphanumeric characters, underscores, and hyphens",
        )

    local_case = (PROJECT_ROOT / "cases" / safe_name).is_dir()
    local_cfg = (PROJECT_ROOT / "configs" / f"{safe_name}.json").is_file()
    local_exists = local_case or local_cfg

    cluster_exists = False
    is_running = False
    if ssh_client.is_connected:
        def _remote_checks() -> tuple[bool, bool]:
            remote_case = f"{ssh_client.remote_repo_path}/cases/{safe_name}"
            remote_cfg = f"{ssh_client.remote_repo_path}/configs/{safe_name}.json"
            exists = ssh_client.remote_file_exists(remote_case) or ssh_client.remote_file_exists(remote_cfg)
            return exists, ssh_client.is_case_running(safe_name)

        try:
            cluster_exists, is_running = await asyncio.to_thread(_remote_checks)
        except Exception:
            pass

    return {
        "case_name": safe_name,
        "exists": local_exists or cluster_exists,
        "local_exists": local_exists,
        "cluster_exists": cluster_exists,
        "is_running": is_running,
    }


@router.post("/api/case/generate-and-submit")
async def api_case_generate_and_submit(req: GenerateCaseRequest) -> dict[str, Any]:
    """Generate OpenFOAM case locally and/or on cluster, and optionally submit SLURM job."""
    cfg = req.config
    case_name = cfg.get("case_name", "").strip()
    if not case_name:
        raise HTTPException(status_code=400, detail="case_name is required")
    if not CASE_NAME_REGEX.match(case_name):
        raise HTTPException(
            status_code=400,
            detail="case_name must contain only alphanumeric characters, underscores, and hyphens",
        )

    # 1. Validate config
    try:
        merged = effective_config(cfg)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid configuration format: {exc}") from exc
    errors, warnings = validate(merged, PROJECT_ROOT)
    if errors:
        raise HTTPException(status_code=400, detail=f"Config validation errors: {', '.join(errors)}")

    # Every referenced geometry must exist locally before we generate or ship
    # anything: a silent skip would upload a config whose STL is missing (or a
    # stale same-named STL) and only fail later on the cluster.
    missing_stls = [
        Path(sname).name for sname in cfg.get("stl_files", [])
        if not _local_stl_exists(Path(sname).name)
    ]
    if missing_stls:
        raise HTTPException(
            status_code=400,
            detail=(
                "STL not found in stl/: " + ", ".join(missing_stls) +
                ". Upload the geometry before generating or submitting."
            ),
        )

    # 2. Save config locally only when an action actually uses it. A pure
    #    validation request must not create or overwrite a config file.
    local_cfg_path = PROJECT_ROOT / "configs" / f"{case_name}.json"
    if req.generate_locally or req.upload_to_cluster:
        cfg_dir = PROJECT_ROOT / "configs"
        cfg_dir.mkdir(exist_ok=True)
        local_cfg_path.write_text(json.dumps(cfg, indent=4) + "\n", encoding="utf-8")

    local_actions: dict[str, Any] = {}
    cluster_actions: dict[str, Any] = {}

    # 3. Generate locally if requested
    if req.generate_locally:
        from rapidfoam.casegen.builder import build_case
        try:
            await asyncio.to_thread(build_case, local_cfg_path, PROJECT_ROOT, False)
            # A fresh local generation is no longer the case running on the cluster.
            clear_cluster_submission(PROJECT_ROOT / "cases" / case_name)
            local_actions["generated_locally"] = True
            local_actions["case_path"] = str(PROJECT_ROOT / "cases" / case_name)
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"Local case generation failed: {exc}") from exc

    # 4. Cluster synchronization and remote execution
    if req.upload_to_cluster:
        if not await asyncio.to_thread(ssh_client.ensure_connected):
            raise HTTPException(status_code=400, detail="Not connected to cluster. Please connect via SSH first.")

        remote_repo = ssh_client.remote_repo_path

        # Upload STLs used in this config (SHA-256 cached + atomically replaced so
        # unchanged geometry transfers 0 bytes and revised same-name STLs never
        # mutate older cases).
        stl_files = cfg.get("stl_files", [])
        uploaded_stls = []
        cached_stls = []
        linked_stls: dict[str, str] = {}
        for sname in stl_files:
            safe_sname = Path(sname).name
            local_stl = find_stl(PROJECT_ROOT / "stl", safe_sname)
            if not (local_stl and local_stl.is_file()):
                raise HTTPException(
                    status_code=400,
                    detail=f"STL '{safe_sname}' disappeared before upload; re-upload the geometry.",
                )
            remote_stl = f"{remote_repo}/stl/{local_stl.name}"
            did_upload = await asyncio.to_thread(ssh_client.upload_file_if_changed, local_stl, remote_stl)
            if did_upload:
                uploaded_stls.append(sname)
            else:
                cached_stls.append(sname)
            linked_stls[local_stl.name] = remote_stl

        cluster_actions["uploaded_stls"] = uploaded_stls
        cluster_actions["cached_stls"] = cached_stls

        # Upload config JSON
        remote_cfg = f"{remote_repo}/configs/{case_name}.json"
        await asyncio.to_thread(ssh_client.upload_text, json.dumps(cfg, indent=4) + "\n", remote_cfg)
        cluster_actions["uploaded_config"] = remote_cfg

        # Prefer remote setup_case.py only when explicitly requested AND a cluster
        # RapidFOAM checkout exists; otherwise generate locally (if needed) and
        # upload the complete self-contained case folder directly (zero code on cluster).
        use_remote_setup = False
        if req.generate_remotely:
            use_remote_setup = await asyncio.to_thread(
                ssh_client.remote_file_exists, f"{remote_repo}/setup_case.py"
            )

        if use_remote_setup:
            remote_cfg_arg = shlex.quote(f"configs/{case_name}.json")
            gen_cmd = f"cd {shlex.quote(remote_repo)} && python3 setup_case.py {remote_cfg_arg}"
            code, out, err = await asyncio.to_thread(ssh_client.run_command, gen_cmd, timeout=45)
            cluster_actions["setup_exit_code"] = code
            cluster_actions["setup_output"] = out.strip()
            cluster_actions["setup_error"] = err.strip()

            if code != 0:
                raise HTTPException(
                    status_code=500,
                    detail=f"Remote setup_case.py failed with exit code {code}: {err or out}",
                )
        elif req.generate_locally or req.generate_remotely or req.submit_slurm:
            local_case_dir = PROJECT_ROOT / "cases" / case_name
            if not local_actions.get("generated_locally"):
                from rapidfoam.casegen.builder import build_case
                try:
                    await asyncio.to_thread(build_case, local_cfg_path, PROJECT_ROOT, False)
                    clear_cluster_submission(local_case_dir)
                    local_actions["generated_locally"] = True
                    local_actions["case_path"] = str(local_case_dir)
                except Exception as exc:
                    raise HTTPException(status_code=500, detail=f"Local case generation failed: {exc}") from exc
            remote_case_dir = f"{remote_repo}/cases/{case_name}"
            uploaded_bytes = await asyncio.to_thread(
                ssh_client.upload_case_directory,
                local_case_dir,
                remote_case_dir,
                linked_stls,
            )
            cluster_actions["uploaded_case"] = remote_case_dir
            cluster_actions["uploaded_case_bytes"] = uploaded_bytes

        # Submit SLURM job
        if req.submit_slurm:
            submit_res = await asyncio.to_thread(ssh_client.submit_job, case_name)
            cluster_actions["slurm_submit"] = submit_res
            record_cluster_submission(PROJECT_ROOT / "cases" / case_name, submit_res)

    return {
        "success": True,
        "case_name": case_name,
        "warnings": warnings,
        "local_actions": local_actions,
        "cluster_actions": cluster_actions,
    }


@router.post("/api/case/refinement-study")
async def api_case_refinement_study(req: RefinementStudyRequest) -> dict[str, Any]:
    """Create a 3-case refinement study (coarse/medium/fine) from one config.

    The variants differ only in ``mesh_params.cells_per_length`` — physics,
    near-wall layers and end time are pinned to the base — so the resulting forces
    form a valid grid-independence ladder. Optionally generates locally and/or
    uploads + submits all three.
    """
    import json as _json

    from rapidfoam.config import effective_config
    from rapidfoam.meshing.presets import FIDELITY_PRESETS
    from rapidfoam.postproc.gridstudy import configure_refinement_study

    cfg = req.config
    case_name = cfg.get("case_name", "").strip()
    if not case_name or not CASE_NAME_REGEX.match(case_name):
        raise HTTPException(status_code=400, detail="A valid case_name is required")
    levels = [int(x) for x in req.levels if isinstance(x, int) and x > 0] or [20, 30, 45]

    cfg_dir = PROJECT_ROOT / "configs"
    cfg_dir.mkdir(exist_ok=True)
    base_path = cfg_dir / f"{case_name}.json"
    base_path.write_text(_json.dumps(cfg, indent=4) + "\n", encoding="utf-8")

    fidelity = effective_config(cfg).get("fidelity", "standard")
    preset = FIDELITY_PRESETS.get(fidelity, FIDELITY_PRESETS["standard"])

    variants = await asyncio.to_thread(
        configure_refinement_study, base_path, base_name=case_name, levels=tuple(levels),
        out_dir=cfg_dir, co_refine_surface=req.co_refine_surface, preset=preset,
    )

    results = []
    for v in variants:
        variant_cfg = _json.loads(Path(v["config_path"]).read_text(encoding="utf-8"))
        try:
            res = await api_case_generate_and_submit(GenerateCaseRequest(
                config=variant_cfg,
                generate_locally=req.generate_locally,
                upload_to_cluster=req.upload_to_cluster,
                generate_remotely=req.upload_to_cluster,
                submit_slurm=req.submit_slurm,
            ))
            results.append({"case_name": v["name"], "ok": True, "result": res})
        except HTTPException as exc:
            results.append({"case_name": v["name"], "ok": False, "error": exc.detail})
    return {"base": case_name, "levels": levels, "variants": results}


@router.post("/api/case/submit")
async def api_case_submit(req: JobSubmitRequest) -> dict[str, Any]:
    """Submit sbatch for an existing case on the cluster."""
    if not CASE_NAME_REGEX.match(req.case_name):
        raise HTTPException(status_code=400, detail="Invalid case_name")
    if not await asyncio.to_thread(ssh_client.ensure_connected):
        raise HTTPException(status_code=400, detail="Not connected to cluster")
    res = await asyncio.to_thread(ssh_client.submit_job, req.case_name)
    if not res.get("success"):
        raise HTTPException(status_code=500, detail=res.get("error", "Failed to submit job"))
    record_cluster_submission(PROJECT_ROOT / "cases" / req.case_name, res)
    return res


@router.post("/api/case/cancel")
async def api_case_cancel(req: JobCancelRequest) -> dict[str, Any]:
    """Cancel a SLURM job."""
    job_id = str(req.job_id).strip()
    if not JOB_ID_REGEX.match(job_id):
        raise HTTPException(status_code=400, detail="job_id must be numeric")
    if not await asyncio.to_thread(ssh_client.ensure_connected):
        raise HTTPException(status_code=400, detail="Not connected to cluster")
    res = await asyncio.to_thread(ssh_client.cancel_job, job_id)
    return res


@router.post("/api/case/download")
async def api_case_download(req: CaseDownloadRequest) -> dict[str, Any]:
    """Start mirroring a cluster case into the local cases/ folder.

    The transfer runs in a background executor thread, so the request returns
    immediately and the browser may navigate or reload while it continues.
    Poll ``/api/case/download/progress`` for status.
    """
    if not CASE_NAME_REGEX.match(req.case_name):
        raise HTTPException(status_code=400, detail="Invalid case_name")
    if not await asyncio.to_thread(ssh_client.ensure_connected):
        raise HTTPException(status_code=400, detail="Not connected to cluster")

    remote_case = f"{ssh_client.remote_repo_path}/cases/{req.case_name}"
    if not await asyncio.to_thread(ssh_client.remote_file_exists, remote_case):
        raise HTTPException(status_code=404, detail=f"Case '{req.case_name}' not found on cluster")

    local_dir = PROJECT_ROOT / "cases" / req.case_name

    # Reserve the case atomically: check-for-active and set-active must happen in
    # one critical section, otherwise two concurrent POSTs can both see inactive
    # and both start writing into the same local case directory.
    with _download_progress_lock:
        state = _download_progress.get(req.case_name, {})
        if state.get("active"):
            return {"success": True, "already_running": True, "case_name": req.case_name}
        if not req.overwrite and local_dir.is_dir() and any(local_dir.iterdir()):
            raise HTTPException(
                status_code=409,
                detail=f"Case '{req.case_name}' already exists locally. Set overwrite to re-download.",
            )
        _download_progress[req.case_name] = {
            **state,
            "active": True, "done": False, "error": None,
            "files": 0, "dirs": 0, "bytes": 0, "total_bytes": 0,
        }

    try:
        asyncio.get_running_loop().run_in_executor(
            None, _run_download, req.case_name, remote_case, local_dir
        )
    except Exception:
        _set_download_progress(req.case_name, active=False, done=True, error="Failed to schedule download")
        raise
    return {"success": True, "started": True, "case_name": req.case_name}


@router.get("/api/case/download/active")
async def api_case_download_active() -> dict[str, Any]:
    """List in-progress case downloads (used to restore the UI after reload)."""
    return {"downloads": _list_download_progress(active_only=True)}


@router.get("/api/case/download/progress")
async def api_case_download_progress(case_name: str) -> dict[str, Any]:
    """Return live progress for an in-flight case download."""
    if not CASE_NAME_REGEX.match(case_name):
        raise HTTPException(status_code=400, detail="Invalid case_name")
    return _get_download_progress(case_name)
