"""Cluster connection endpoints."""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, Body, HTTPException

from rapidfoam.config import validate_slurm_fields
from rapidfoam.web import state as _state
from rapidfoam.web.schemas import (
    SSHConnectRequest,
    SSHSetupKeyRequest,
    SSHSwitchWorkspaceRequest,
)
from rapidfoam.web.services import slurm
from rapidfoam.web.ssh_client import discover_local_ssh, normalize_member_name
from rapidfoam.web.state import get_saved_cluster_config, save_cluster_config, ssh_client

router = APIRouter()
_OPTIONAL_JSON_BODY = Body(default_factory=dict)
_OPTIONAL_SETUP_KEY_BODY = Body(default_factory=SSHSetupKeyRequest)


@router.get("/api/cluster/saved-config")
async def api_get_saved_config() -> dict[str, Any]:
    """Get cached connection settings without exposing password in plaintext."""
    cfg = get_saved_cluster_config()
    return {
        "host": cfg.get("host", ""),
        "port": cfg.get("port", 22),
        "username": cfg.get("username", ""),
        "remote_repo_path": cfg.get("remote_repo_path", ""),
        "remote_base_path": cfg.get("remote_base_path", ""),
        "member_name": cfg.get("member_name", ""),
        "profile_name": cfg.get("profile_name", ""),
        "auto_create_workspace": cfg.get("auto_create_workspace", True),
        "auto_connect": cfg.get("auto_connect", True),
        "slurm_defaults": cfg.get("slurm_defaults") if isinstance(cfg.get("slurm_defaults"), dict) else None,
        "has_saved_password": bool(cfg.get("password")),
        "key_path": cfg.get("key_path", ""),
    }


@router.get("/api/cluster/local-keys")
async def api_cluster_local_keys() -> dict[str, Any]:
    """Scan local ``~/.ssh/`` for private keys and ``~/.ssh/config`` host aliases."""
    return await asyncio.to_thread(discover_local_ssh)


@router.post("/api/cluster/save-profile-defaults")
async def api_cluster_save_profile_defaults(payload: dict[str, Any] = _OPTIONAL_JSON_BODY) -> dict[str, Any]:
    """Persist imported cluster profile defaults (name, base path, Slurm settings) immediately."""
    saved_cfg = get_saved_cluster_config()
    updated = dict(saved_cfg)
    for key in ("host", "username", "remote_base_path", "profile_name"):
        val = payload.get(key)
        if isinstance(val, str) and val.strip():
            updated[key] = val.strip()
    if payload.get("port"):
        try:
            updated["port"] = int(payload["port"])
        except (TypeError, ValueError):
            pass
    if isinstance(payload.get("slurm"), dict):
        slurm_errors = validate_slurm_fields(payload["slurm"])
        if slurm_errors:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid cluster profile SLURM settings: {'; '.join(slurm_errors)}",
            )
        updated["slurm_defaults"] = dict(payload["slurm"])
    await asyncio.to_thread(save_cluster_config, updated)
    return {"saved": True, "slurm_defaults": updated.get("slurm_defaults")}


@router.post("/api/cluster/connect")
async def api_cluster_connect(req: SSHConnectRequest) -> dict[str, Any]:
    """Connect to the remote HPC cluster and test the environment."""
    saved_cfg = get_saved_cluster_config()
    password_to_use = req.password
    # If no password or key was provided, reuse the locally encrypted saved password
    # when host and username match.
    if not password_to_use and not req.key_path and not req.key_data and saved_cfg.get("password"):
        host_matches = not req.host or req.host == saved_cfg.get("host")
        user_matches = not req.username or req.username == saved_cfg.get("username")
        if host_matches and user_matches:
            password_to_use = saved_cfg.get("password")

    member = normalize_member_name(req.member_name)
    try:
        res = await asyncio.to_thread(
            ssh_client.connect,
            host=req.host.strip(),
            username=req.username.strip(),
            password=password_to_use,
            passphrase=req.passphrase,
            key_path=req.key_path,
            key_data=req.key_data,
            port=req.port,
            remote_repo_path=req.remote_repo_path,
            remote_base_path=req.remote_base_path,
            member_name=member,
            auto_create_workspace=req.auto_create_workspace,
        )
        # Writes the file and, on Windows, runs icacls: keep it off the event loop.
        await asyncio.to_thread(save_cluster_config, {
            "host": req.host.strip(),
            "port": req.port,
            "username": req.username.strip(),
            "password": password_to_use if req.save_password else None,
            "key_path": req.key_path or "",
            "remote_repo_path": res.get("remote_repo_path") or req.remote_repo_path,
            "remote_base_path": res.get("remote_base_path") or req.remote_base_path,
            "member_name": res.get("member_name") or member,
            "profile_name": req.profile_name.strip(),
            "auto_create_workspace": req.auto_create_workspace,
            "auto_connect": req.auto_connect,
            "slurm_defaults": (
                req.slurm_defaults
                if isinstance(req.slurm_defaults, dict)
                else (saved_cfg.get("slurm_defaults") if isinstance(saved_cfg.get("slurm_defaults"), dict) else None)
            ),
            "save_password": req.save_password,
        })
        return res
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/api/cluster/setup-key")
async def api_cluster_setup_key(req: SSHSetupKeyRequest = _OPTIONAL_SETUP_KEY_BODY) -> dict[str, Any]:
    """Generate a per-device Ed25519 key, install it on the cluster, and switch saved config to key auth."""
    if not await asyncio.to_thread(ssh_client.ensure_connected):
        raise HTTPException(status_code=400, detail="Connect to the cluster first.")
    try:
        res = await asyncio.to_thread(ssh_client.setup_passwordless_key, req.member_name)
        saved_cfg = get_saved_cluster_config()
        await asyncio.to_thread(save_cluster_config, {
            **saved_cfg,
            "host": ssh_client.host,
            "port": ssh_client.port,
            "username": ssh_client.username,
            "password": None,
            "save_password": False,
            "key_path": res["key_path"],
            "remote_repo_path": ssh_client.remote_repo_path,
            "remote_base_path": ssh_client.remote_base_path,
            "member_name": ssh_client.member_name,
            "auto_connect": saved_cfg.get("auto_connect", True),
        })
        return res
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/api/cluster/auto-connect")
async def api_cluster_auto_connect() -> dict[str, Any]:
    """Best-effort silent reconnect on Studio startup using saved credentials.

    Always returns HTTP 200 (``connected: False`` when offline or not configured)
    so opening Studio off-campus / without VPN stays quiet and non-blocking.
    """
    if await asyncio.to_thread(ssh_client.ensure_connected):
        return {
            "connected": True,
            "attempted": False,
            "host": ssh_client.host,
            "username": ssh_client.username,
            "remote_repo_path": ssh_client.remote_repo_path,
            "remote_base_path": ssh_client.remote_base_path,
            "member_name": ssh_client.member_name,
            "auth_mode": ssh_client.auth_mode,
        }

    cfg = get_saved_cluster_config()
    if cfg.get("auto_connect") is False:
        return {"connected": False, "attempted": False, "reason": "auto_connect disabled"}
    host = str(cfg.get("host") or "").strip()
    username = str(cfg.get("username") or "").strip()
    key_path = str(cfg.get("key_path") or "").strip() or None
    password = cfg.get("password") or None
    if not host or not username or (not key_path and not password):
        return {"connected": False, "attempted": False, "reason": "no saved cluster credentials"}

    try:
        res = await asyncio.to_thread(
            ssh_client.connect,
            host=host,
            username=username,
            password=None if key_path else password,
            key_path=key_path,
            port=int(cfg.get("port") or 22),
            remote_repo_path=str(cfg.get("remote_repo_path") or ""),
            remote_base_path=str(cfg.get("remote_base_path") or ""),
            member_name=str(cfg.get("member_name") or ""),
            auto_create_workspace=bool(cfg.get("auto_create_workspace", True)),
            timeout=8.0,
        )
        return {"attempted": True, **res}
    except Exception as exc:
        return {"connected": False, "attempted": True, "reason": str(exc)}


@router.post("/api/cluster/switch-workspace")
async def api_cluster_switch_workspace(req: SSHSwitchWorkspaceRequest) -> dict[str, Any]:
    """Switch active workspace to a different member folder under the club base path."""
    if not await asyncio.to_thread(ssh_client.ensure_connected):
        raise HTTPException(status_code=400, detail="Not connected to cluster.")
    try:
        res = await asyncio.to_thread(
            ssh_client.switch_workspace,
            req.member_name,
            req.auto_create,
        )
        saved_cfg = get_saved_cluster_config()
        await asyncio.to_thread(save_cluster_config, {
            **saved_cfg,
            "remote_repo_path": res.get("remote_repo_path", ssh_client.remote_repo_path),
            "remote_base_path": res.get("remote_base_path", ssh_client.remote_base_path),
            "member_name": res.get("member_name", ssh_client.member_name),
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
        "port": ssh_client.port,
        "username": ssh_client.username,
        "remote_repo_path": ssh_client.remote_repo_path,
        "remote_base_path": ssh_client.remote_base_path,
        "member_name": ssh_client.member_name,
        "auth_mode": ssh_client.auth_mode,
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
