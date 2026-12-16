"""Application runtime info and auto-update endpoints."""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, HTTPException

from rapidfoam.web.services.updater import (
    app_info,
    check_for_updates,
    get_update_status,
    install_pending_update,
)

router = APIRouter()


@router.get("/api/app/info")
async def api_app_info() -> dict[str, Any]:
    """Return runtime metadata (version, desktop/frozen mode, workspace path)."""
    return app_info()


@router.get("/api/app/update-check")
async def api_app_update_check(force: bool = False) -> dict[str, Any]:
    """Check GitHub Releases / Velopack for a newer RapidFOAM Studio version."""
    return await asyncio.to_thread(check_for_updates, force)


@router.get("/api/app/update-status")
async def api_app_update_status() -> dict[str, Any]:
    """Return current in-app update download/staging status without network I/O."""
    return get_update_status()


@router.post("/api/app/update-install")
async def api_app_update_install() -> dict[str, Any]:
    """Apply a staged Velopack update (or download first) and restart the desktop app."""
    try:
        res = await asyncio.to_thread(install_pending_update)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Update install failed: {exc}") from None
    if not res.get("started"):
        raise HTTPException(status_code=400, detail=res.get("reason", "Update unavailable"))
    return res
