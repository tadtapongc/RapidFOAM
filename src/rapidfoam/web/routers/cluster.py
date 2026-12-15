"""Cluster connection endpoints."""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, Body, HTTPException

from rapidfoam.web import state as _state
from rapidfoam.web.schemas import SSHConnectRequest
from rapidfoam.web.services import slurm
from rapidfoam.web.state import get_saved_cluster_config, save_cluster_config, ssh_client

router = APIRouter()
_OPTIONAL_JSON_BODY = Body(default_factory=dict)


@router.get("/api/cluster/saved-config")
async def api_get_saved_config() -> dict[str, Any]:
    """Get cached connection settings without exposing password in plaintext."""
    cfg = get_saved_cluster_config()
    return {
        "host": cfg.get("host", ""),
        "port": cfg.get("port", 22),
        "username": cfg.get("username", ""),
        "remote_repo_path": cfg.get("remote_repo_path", ""),
        "has_saved_password": bool(cfg.get("password")),
        "key_path": cfg.get("key_path", ""),
    }


@router.post("/api/cluster/connect")
async def api_cluster_connect(req: SSHConnectRequest) -> dict[str, Any]:
    """Connect to the remote HPC cluster and test the environment."""
    saved_cfg = get_saved_cluster_config()
    password_to_use = req.password
    # If no password was provided but one is stored locally for this host/user, use it
    if not password_to_use and saved_cfg.get("password"):
        host_matches = not req.host or req.host == saved_cfg.get("host")
        user_matches = not req.username or req.username == saved_cfg.get("username")
        if host_matches and user_matches:
            password_to_use = saved_cfg.get("password")

    try:
        res = await asyncio.to_thread(
            ssh_client.connect,
            host=req.host,
            username=req.username,
            password=password_to_use,
            key_path=req.key_path,
            port=req.port,
            remote_repo_path=req.remote_repo_path,
        )
        # Writes the file and, on Windows, runs icacls: keep it off the event loop.
        await asyncio.to_thread(save_cluster_config, {
            "host": req.host,
            "port": req.port,
            "username": req.username,
            "password": password_to_use if req.save_password else None,
            "key_path": req.key_path,
            "remote_repo_path": req.remote_repo_path,
            "save_password": req.save_password,
        })
        return res
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/api/cluster/status")
async def api_cluster_status() -> dict[str, Any]:
    """Get active SSH session and SLURM queue status.

    A dropped key-based session is reconnected here, so the Studio's queue poll brings it back.
    """
    connected = await asyncio.to_thread(ssh_client.ensure_connected)
    jobs = []
    if connected:
        try:
            jobs = await asyncio.to_thread(ssh_client.get_slurm_queue)
        except Exception:
            pass

    return {
        "connected": connected,
        "host": ssh_client.host,
        "username": ssh_client.username,
        "remote_repo_path": ssh_client.remote_repo_path,
        # True when a dropped session comes back by itself (key login); else the user reconnects.
        "auto_reconnect": ssh_client.can_auto_reconnect,
        "active_jobs": jobs,
    }


@router.post("/api/cluster/resources")
async def api_cluster_resources(payload: dict[str, Any] = _OPTIONAL_JSON_BODY) -> dict[str, Any]:
    """Cores and memory per job, the user's share of the QoS limit, and free cores and memory per node.

    ``payload["config"]`` is the active (raw) config: its SLURM request is resolved as generation would, to say
    whether that case would start now and where. One SSH round trip.
    """
    if not await asyncio.to_thread(ssh_client.ensure_connected):
        return {"connected": False}
    try:
        request = slurm.case_request(payload.get("config") if isinstance(payload, dict) else None)
        command = slurm.overview_command(ssh_client.username, request["qos"], request["partition"])
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    code, out, err = await asyncio.to_thread(ssh_client.run_command, command, 20)
    if code != 0 and not out.strip():
        raise HTTPException(status_code=502, detail=(err or "SLURM query failed").strip()[:300])
    overview = slurm.parse_overview(out, request)
    speeds = await asyncio.to_thread(slurm.node_speeds, _state.PROJECT_ROOT / "cases")
    for node in overview["nodes"]:
        node["speed"] = speeds.get(node["name"])
    return {"connected": True, **overview}


@router.post("/api/cluster/disconnect")
async def api_cluster_disconnect() -> dict[str, Any]:
    """Disconnect SSH session."""
    await asyncio.to_thread(ssh_client.disconnect)
    return {"connected": False}
