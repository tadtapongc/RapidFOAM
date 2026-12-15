"""STL upload / listing endpoints."""

from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
import threading
from pathlib import Path
from typing import Annotated, Any, Optional

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse

from rapidfoam.config import find_stl
from rapidfoam.geometry.preview import write_preview_stl
from rapidfoam.geometry.stl import is_binary_stl, stl_info
from rapidfoam.web.state import CASE_NAME_REGEX, PROJECT_ROOT, ssh_client

router = APIRouter()


@router.get("/api/stl/list")
async def api_stl_list() -> list[dict[str, Any]]:
    """List local STL files with geometric bounds and metadata."""
    stl_dir = PROJECT_ROOT / "stl"
    if not stl_dir.is_dir():
        return []
    paths = []
    seen_paths = set()
    # Deduplicate paths (prevent duplicates on case-insensitive filesystems like Windows)
    for p in sorted(stl_dir.glob("*.stl")) + sorted(stl_dir.glob("*.STL")):
        resolved = p.resolve()
        if resolved not in seen_paths:
            seen_paths.add(resolved)
            paths.append(p)
    return await run_in_threadpool(lambda: [_stl_entry(p) for p in paths])


@router.get("/api/stl/file/{filename}")
async def api_get_stl_file(filename: str):
    """Serve a local STL file by name."""
    safe_filename = Path(filename).name
    stl_dir = (PROJECT_ROOT / "stl").resolve()
    p = find_stl(stl_dir, safe_filename)
    if not p or not p.is_file() or not p.resolve().is_relative_to(stl_dir):
        raise HTTPException(status_code=404, detail=f"STL file '{safe_filename}' not found")
    return await _stl_display_response(p.resolve())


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
    return await _stl_display_response(p)


# STLs above this size are sent to the browser as a simplified display copy (DrivAer body: 650 MB of ASCII,
# which a browser cannot parse). Built once per file version and cached in the temp folder, with the exact
# bounds of the original beside it: the copy is only accurate to one grid cell, and Case setup sizes the
# domain and ground from the bounds.
PREVIEW_MIN_BYTES = 40 * 1024 * 1024
_PREVIEW_DIR = Path(tempfile.gettempdir()) / "rapidfoam_stl_preview"
_preview_locks: dict[str, threading.Lock] = {}
_preview_locks_guard = threading.Lock()


def _display_preview_key(src: Path) -> str:
    st = src.stat()
    return hashlib.sha1(f"{src}|{st.st_size}|{st.st_mtime_ns}".encode()).hexdigest()[:20]


def display_preview_ready(src: Path) -> bool:
    """True when the display copy of this file version is already built (no work to get it)."""
    key = _display_preview_key(src)
    return (_PREVIEW_DIR / f"{key}.stl").is_file() and (_PREVIEW_DIR / f"{key}.json").is_file()


def _display_preview(src: Path) -> tuple[Path, dict]:
    key = _display_preview_key(src)
    dst = _PREVIEW_DIR / f"{key}.stl"
    meta_path = _PREVIEW_DIR / f"{key}.json"
    with _preview_locks_guard:
        lock = _preview_locks.setdefault(key, threading.Lock())
    with lock:  # the 2D and 3D views ask for the same file at once: build it only once
        if dst.is_file() and meta_path.is_file():
            try:
                return dst, json.loads(meta_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                pass  # unreadable sidecar: rebuild both
        # The library listing has usually cached the bounds already (in memory or on disk): reuse them
        # instead of reading the whole file a second time.
        try:
            bounds = _stl_info_cached(src)[2]
        except (OSError, ValueError):
            bounds = None
        info = write_preview_stl(src, dst, bounds=bounds)
        meta_path.write_text(json.dumps(info), encoding="utf-8")
    return dst, info


async def _stl_display_response(p: Path) -> FileResponse:
    """The file itself when small; otherwise its display copy, with the original's exact bounds.

    ``no-cache``: the URL is the file name, so a browser reusing its copy unasked could show the old
    geometry after an STL is uploaded again under the same name.
    """
    if p.stat().st_size <= PREVIEW_MIN_BYTES:
        return FileResponse(path=p, media_type="application/octet-stream", filename=p.name,
                            headers={"Cache-Control": "no-cache"})
    preview, info = await run_in_threadpool(_display_preview, p)
    headers = {
        "Cache-Control": "no-cache",
        "X-RapidFOAM-Preview": f"{info['triangles_out']} of {info['triangles_in']} triangles",
    }
    bounds = info.get("bounds")
    if bounds:
        headers["X-RapidFOAM-Bounds"] = ",".join(repr(float(v)) for v in [*bounds["min"], *bounds["max"]])
    return FileResponse(path=preview, media_type="application/octet-stream", filename=p.name, headers=headers)


# stl_info streams the whole file (5 s for the 650 MB DrivAer body). The library listing used to run it
# for every file on every call, inside the event loop, which stalled the whole server. Results are cached
# per file version, and the parsing runs in a worker thread.
_info_cache: dict[tuple[str, int, int], tuple[str, int, Any]] = {}
_info_cache_guard = threading.Lock()


_info_locks: dict[tuple[str, int, int], threading.Lock] = {}


def _stl_info_cached(p: Path) -> tuple[str, int, Any]:
    st = p.stat()
    key = (str(p.resolve()), st.st_size, st.st_mtime_ns)
    with _info_cache_guard:
        hit = _info_cache.get(key)
        lock = _info_locks.setdefault(key, threading.Lock())
    if hit is not None:
        return hit
    with lock:  # the page lists the library from several places at once: parse each file only once
        with _info_cache_guard:
            hit = _info_cache.get(key)
        if hit is None:
            # Also kept on disk beside the display copies, so a server restart does not re-parse
            # (17 s for the DrivAer files).
            disk = _PREVIEW_DIR / ("info-" + hashlib.sha1(repr(key).encode()).hexdigest()[:20] + ".json")
            try:
                name, n, (lo, hi) = json.loads(disk.read_text(encoding="utf-8"))
                hit = (name, n, (tuple(lo), tuple(hi)))
            except (OSError, ValueError, TypeError):
                hit = stl_info(p)
                try:
                    disk.parent.mkdir(parents=True, exist_ok=True)
                    disk.write_text(json.dumps([hit[0], hit[1], [list(hit[2][0]), list(hit[2][1])]]), encoding="utf-8")
                except OSError:
                    pass  # the in-memory cache still works
            with _info_cache_guard:
                _info_cache[key] = hit
    return hit


def _stl_entry(p: Path) -> dict[str, Any]:
    """Library / upload description of one STL (bounds, size, likely units)."""
    size = p.stat().st_size
    try:
        solid_name, n_facets, bounds = _stl_info_cached(p)
    except Exception as exc:
        return {"filename": p.name, "size_bytes": size, "error": str(exc)}
    (xmin, ymin, zmin), (xmax, ymax, zmax) = bounds
    dx, dy, dz = xmax - xmin, ymax - ymin, zmax - zmin
    return {
        "filename": p.name,
        "size_bytes": size,
        "format": "binary STL" if is_binary_stl(p) else "ASCII STL",
        "solid_name": solid_name,
        "triangles": n_facets,
        "bounds": {"min": [xmin, ymin, zmin], "max": [xmax, ymax, zmax]},
        "dimensions": [dx, dy, dz],
        "is_likely_mm": max(dx, dy, dz) > 20.0,
    }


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
            # An SFTP round trip (and the shared SSH lock): never on the event loop.
            cluster_exists = await run_in_threadpool(ssh_client.remote_file_exists, remote_path)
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

    # Stream to disk and inspect in a worker thread: a 650 MB file read whole and parsed in the event loop
    # held every other request of the Studio until it finished.
    def save_and_inspect() -> dict[str, Any]:
        tmp = dest.with_name(dest.name + ".part")
        with open(tmp, "wb") as out:
            shutil.copyfileobj(file.file, out, 8 * 1024 * 1024)
        tmp.replace(dest)
        return _stl_entry(dest)

    entry = await run_in_threadpool(save_and_inspect)
    if "error" in entry:
        return {
            "success": True,
            "filename": safe_name,
            "size_bytes": entry["size_bytes"],
            "warning": f"Uploaded, but geometry inspection failed: {entry['error']}",
        }
    entry["filename"] = safe_name
    return {"success": True, **entry}
