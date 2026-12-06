"""STL upload / listing endpoints."""

from __future__ import annotations

import hashlib
import tempfile
import threading
from pathlib import Path
from typing import Annotated, Any, Optional

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse

from rapidfoam.config import find_stl
from rapidfoam.geometry.preview import write_preview_stl
from rapidfoam.geometry.stl import stl_info
from rapidfoam.web.state import CASE_NAME_REGEX, PROJECT_ROOT, ssh_client

router = APIRouter()


@router.get("/api/stl/list")
async def api_stl_list() -> list[dict[str, Any]]:
    """List local STL files with geometric bounds and metadata."""
    stl_dir = PROJECT_ROOT / "stl"
    stls = []
    seen_paths = set()
    if stl_dir.is_dir():
        # Deduplicate paths (prevent duplicates on case-insensitive filesystems like Windows)
        all_candidates = sorted(stl_dir.glob("*.stl")) + sorted(stl_dir.glob("*.STL"))
        for p in all_candidates:
            resolved = p.resolve()
            if resolved in seen_paths:
                continue
            seen_paths.add(resolved)
            try:
                solid_name, n_facets, bounds = stl_info(p)
                (xmin, ymin, zmin), (xmax, ymax, zmax) = bounds
                dx = xmax - xmin
                dy = ymax - ymin
                dz = zmax - zmin
                is_likely_mm = max(dx, dy, dz) > 20.0
                stls.append({
                    "filename": p.name,
                    "size_bytes": p.stat().st_size,
                    "format": "ASCII STL",
                    "solid_name": solid_name,
                    "triangles": n_facets,
                    "bounds": {"min": [xmin, ymin, zmin], "max": [xmax, ymax, zmax]},
                    "dimensions": [dx, dy, dz],
                    "is_likely_mm": is_likely_mm,
                })
            except Exception as exc:
                stls.append({"filename": p.name, "size_bytes": p.stat().st_size, "error": str(exc)})
    return stls


@router.get("/api/stl/file/{filename}")
async def api_get_stl_file(filename: str):
    """Serve a local STL file by name."""
    safe_filename = Path(filename).name
    stl_dir = (PROJECT_ROOT / "stl").resolve()
    p = find_stl(stl_dir, safe_filename)
    if not p or not p.is_file() or not p.resolve().is_relative_to(stl_dir):
        raise HTTPException(status_code=404, detail=f"STL file '{safe_filename}' not found")
    return FileResponse(path=p, media_type="application/octet-stream", filename=p.name)


@router.get("/api/stl/case/{case_name}/{filename}")
async def api_get_case_stl_file(case_name: str, filename: str):
    """Serve the STL a case was generated from: its own copy in constant/triSurface/ first,
    then the project stl/ folder. The case copy is what was meshed, and stl/ usually holds
    only the geometry of the current setup, so telemetry views of older cases need it."""
    if not CASE_NAME_REGEX.match(case_name):
        raise HTTPException(status_code=400, detail="Invalid case name")
    safe_filename = Path(filename).name
    if not safe_filename.lower().endswith(".stl"):
        raise HTTPException(status_code=400, detail="Not an STL file name")
    tri_dir = (PROJECT_ROOT / "cases" / case_name / "constant" / "triSurface").resolve()
    p = (tri_dir / safe_filename).resolve()
    if not (p.is_file() and p.is_relative_to(tri_dir)):
        stl_dir = (PROJECT_ROOT / "stl").resolve()
        found = find_stl(stl_dir, safe_filename)
        if not found or not found.is_file() or not found.resolve().is_relative_to(stl_dir):
            raise HTTPException(status_code=404, detail=f"STL file '{safe_filename}' not found")
        p = found.resolve()
    if p.stat().st_size <= PREVIEW_MIN_BYTES:
        return FileResponse(path=p, media_type="application/octet-stream", filename=p.name)
    preview, info = await run_in_threadpool(_display_preview, p)
    headers = {"X-RapidFOAM-Preview": f"{info['triangles_out']} of {info['triangles_in']} triangles"} if info else {}
    return FileResponse(path=preview, media_type="application/octet-stream", filename=p.name, headers=headers)


# STLs above this size are sent to the telemetry views as a simplified display copy (DrivAer body: 650 MB
# of ASCII, which a browser cannot parse). Built once per file version and cached in the temp folder.
PREVIEW_MIN_BYTES = 40 * 1024 * 1024
_PREVIEW_DIR = Path(tempfile.gettempdir()) / "rapidfoam_stl_preview"
_preview_locks: dict[str, threading.Lock] = {}
_preview_locks_guard = threading.Lock()


def _display_preview(src: Path) -> tuple[Path, Optional[dict]]:
    st = src.stat()
    key = hashlib.sha1(f"{src}|{st.st_size}|{st.st_mtime_ns}".encode()).hexdigest()[:20]
    dst = _PREVIEW_DIR / f"{key}.stl"
    with _preview_locks_guard:
        lock = _preview_locks.setdefault(key, threading.Lock())
    with lock:  # the 2D and 3D views ask for the same file at once: build it only once
        if dst.is_file():
            return dst, None
        info = write_preview_stl(src, dst)
    return dst, info


@router.get("/api/stl/check-exists")
async def api_stl_check_exists(filename: str) -> dict[str, Any]:
    """Check if an STL file already exists locally or on remote cluster."""
    raw_name = Path(filename).name
    safe_name = raw_name if raw_name.lower().endswith(".stl") else f"{raw_name}.stl"

    stl_dir = (PROJECT_ROOT / "stl").resolve()
    local_exists = (stl_dir / safe_name).is_file()

    cluster_exists = False
    if ssh_client.is_connected:
        try:
            remote_path = f"{ssh_client.remote_repo_path}/stl/{safe_name}"
            cluster_exists = ssh_client.remote_file_exists(remote_path)
        except Exception:
            pass

    return {
        "filename": safe_name,
        "exists": local_exists or cluster_exists,
        "local_exists": local_exists,
        "cluster_exists": cluster_exists,
    }


@router.post("/api/stl/upload")
async def api_stl_upload(
    file: Annotated[UploadFile, File()],
    override_name: Annotated[Optional[str], Form()] = None,
) -> dict[str, Any]:
    """Upload an STL file to local stl/ directory and inspect its bounds."""
    chosen_name = (override_name.strip() if override_name else "") or file.filename or "uploaded.stl"
    safe_name = Path(chosen_name).name
    if not safe_name.lower().endswith(".stl"):
        safe_name = f"{safe_name}.stl"

    stl_dir = (PROJECT_ROOT / "stl").resolve()
    stl_dir.mkdir(exist_ok=True)

    dest = (stl_dir / safe_name).resolve()
    if not dest.is_relative_to(stl_dir):
        raise HTTPException(status_code=400, detail="Invalid destination path")

    content = await file.read()
    dest.write_bytes(content)

    try:
        solid_name, n_facets, bounds = stl_info(dest)
        (xmin, ymin, zmin), (xmax, ymax, zmax) = bounds
        dx, dy, dz = xmax - xmin, ymax - ymin, zmax - zmin
        return {
            "success": True,
            "filename": safe_name,
            "size_bytes": len(content),
            "format": "ASCII STL",
            "solid_name": solid_name,
            "triangles": n_facets,
            "bounds": {"min": [xmin, ymin, zmin], "max": [xmax, ymax, zmax]},
            "dimensions": [dx, dy, dz],
            "is_likely_mm": max(dx, dy, dz) > 20.0,
        }
    except Exception as exc:
        return {
            "success": True,
            "filename": safe_name,
            "size_bytes": len(content),
            "warning": f"Uploaded, but geometry inspection failed: {exc}",
        }
