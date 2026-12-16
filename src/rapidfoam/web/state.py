"""Shared mutable web-layer state.

The SSH client singleton, credential file handling, project root, name
validators and the in-memory download-progress registry. Kept in one place so
the routers/services can share them without importing the server module.
"""

from __future__ import annotations

import base64
import json
import logging
import os
import re
import shutil
import sys
import threading
import time
from pathlib import Path
from typing import Any, Optional

from rapidfoam.web.ssh_client import ClusterSSHClient

log = logging.getLogger("rapidfoam.web")

ssh_client = ClusterSSHClient()
CREDENTIALS_FILE = Path.home() / ".rapidfoam_cluster.json"
# Backwards compatibility: migrate from old file if exists
_OLD_CREDENTIALS_FILE = Path.home() / ".cfd_gen_cluster.json"
if not CREDENTIALS_FILE.exists() and _OLD_CREDENTIALS_FILE.exists():
    try:
        shutil.copy2(_OLD_CREDENTIALS_FILE, CREDENTIALS_FILE)
    except Exception:
        pass
def is_frozen() -> bool:
    """True when running inside a packaged executable (PyInstaller / Velopack)."""
    return bool(getattr(sys, "frozen", False))


def bundled_root() -> Optional[Path]:
    """Read-only resource root of a packaged app (``sys._MEIPASS``), or ``None`` in dev mode."""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        return Path(meipass)
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return None


def default_data_dir() -> Path:
    """Writable workspace directory holding ``configs/``, ``stl/``, and ``cases/``.

    - ``RAPIDFOAM_DATA_DIR`` always wins when set.
    - Packaged desktop apps default to ``~/Documents/RapidFOAM`` on Windows and
      ``~/RapidFOAM`` on Linux/macOS so updates never overwrite user files.
    - Normal CLI / dev checkouts keep ``Path.cwd()``.
    """
    override = os.environ.get("RAPIDFOAM_DATA_DIR", "").strip()
    if override:
        return Path(override).expanduser().resolve()
    if is_frozen():
        if os.name == "nt":
            return Path.home() / "Documents" / "RapidFOAM"
        return Path.home() / "RapidFOAM"
    return Path.cwd()


def ensure_workspace(data_dir: Optional[Path] = None, seed_root: Optional[Path] = None) -> Path:
    """Create ``configs/``, ``stl/``, ``cases/`` and seed ``configs/config.json`` if absent."""
    root = Path(data_dir) if data_dir is not None else PROJECT_ROOT
    for sub in ("configs", "stl", "cases"):
        (root / sub).mkdir(parents=True, exist_ok=True)
    target_cfg = root / "configs" / "config.json"
    if not target_cfg.exists():
        src_root = seed_root if seed_root is not None else bundled_root()
        if src_root is not None:
            for candidate in (
                src_root / "defaults" / "configs" / "config.json",
                src_root / "configs" / "config.json",
            ):
                if candidate.is_file():
                    try:
                        shutil.copy2(candidate, target_cfg)
                    except OSError as exc:
                        log.warning("Could not seed default config.json: %s", exc)
                    break
    return root


PROJECT_ROOT = default_data_dir()

CASE_NAME_REGEX = re.compile(r"^[A-Za-z0-9_-]+$")
JOB_ID_REGEX = re.compile(r"^[0-9]+$")
# Every log the generated run scripts write (pinned by tests/test_web_api.py).
ALLOWED_LOG_TYPES = {
    "surfaceCheck",
    "surfaceFeatureExtract",
    "blockMesh",
    "decomposePar",
    "snappyHexMesh",
    "snappyHexMesh.layering",
    "checkMesh",
    "layerSummary",
    "reconstructParMesh",
    "topoSet",
    "createPatch",
    "renumberMesh",
    "timing",
    "decomposePar.solver",
    "potentialFoam",
    "simpleFoam",
    "convergenceMonitor",
    "reconstructPar",
}

# In-memory progress for case downloads (case_name -> snapshot). Finished
# entries are kept for a while so late pollers still see the completion, then
# pruned on the next update so the registry cannot grow without bound.
_DOWNLOAD_RETENTION_S = 900.0
_download_progress: dict[str, dict[str, Any]] = {}
_download_progress_lock = threading.Lock()


def _set_download_progress(case_name: str, **fields: Any) -> None:
    now = time.monotonic()
    with _download_progress_lock:
        entry = _download_progress.setdefault(case_name, {})
        entry.update(fields)
        entry["_updated"] = now
        cutoff = now - _DOWNLOAD_RETENTION_S
        stale = [
            name for name, state in _download_progress.items()
            if not state.get("active") and state.get("_updated", now) < cutoff
        ]
        for name in stale:
            del _download_progress[name]


def _get_download_progress(case_name: str) -> dict[str, Any]:
    with _download_progress_lock:
        state = dict(_download_progress.get(case_name, {"active": False}))
    state.pop("_updated", None)
    return state


def _list_download_progress(active_only: bool = False) -> list[dict[str, Any]]:
    with _download_progress_lock:
        items: list[dict[str, Any]] = []
        for name, state in _download_progress.items():
            entry = {"case_name": name, **{k: v for k, v in state.items() if k != "_updated"}}
            if active_only and not entry.get("active"):
                continue
            items.append(entry)
        return items


# --- Saved-password protection -------------------------------------------------
# On Windows the saved SSH password is encrypted with DPAPI (tied to the current
# Windows user) and stored base64-encoded under ``password_dpapi``; elsewhere it
# stays a plain ``password`` in the owner-only file. RapidWing's Studio decodes
# the same ``password_dpapi`` field when it falls back to this file, so keep the
# key name and encoding in step with ``rapidwing.web.credentials``.
_PASSWORD_DPAPI_KEY = "password_dpapi"
_CRYPTPROTECT_UI_FORBIDDEN = 0x1


def _dpapi_available() -> bool:
    return os.name == "nt"


def _dpapi(data: bytes, protect: bool) -> bytes:
    """Encrypt (``protect``) or decrypt ``data`` with the Windows user's DPAPI key."""
    import ctypes
    from ctypes import wintypes

    class _Blob(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    crypt32 = ctypes.windll.crypt32  # type: ignore[attr-defined]
    kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p

    buf = ctypes.create_string_buffer(data, len(data))
    blob_in = _Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    blob_out = _Blob()
    fn = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
    ok = fn(
        ctypes.byref(blob_in), None, None, None, None,
        _CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(blob_out),
    )
    if not ok:
        raise OSError("DPAPI %s failed" % ("encrypt" if protect else "decrypt"))
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        kernel32.LocalFree(ctypes.cast(blob_out.pbData, ctypes.c_void_p))


def _encode_password(password: str) -> dict[str, str]:
    """Fields that store ``password`` at rest (Windows DPAPI only; never plain text)."""
    if _dpapi_available():
        token = _dpapi(password.encode("utf-8"), protect=True)
        return {_PASSWORD_DPAPI_KEY: base64.b64encode(token).decode("ascii")}
    log.info(
        "Skipping disk persistence of cluster password on non-Windows OS to avoid plaintext storage; "
        "use 1-click SSH key login for passwordless reconnect."
    )
    return {}


def _decode_password(stored: dict[str, Any]) -> str | None:
    """The saved password in either form, or None if absent or undecryptable."""
    token = stored.get(_PASSWORD_DPAPI_KEY)
    if isinstance(token, str) and token and _dpapi_available():
        try:
            return _dpapi(base64.b64decode(token), protect=False).decode("utf-8")
        except (OSError, ValueError):
            log.warning("Saved cluster password could not be decrypted (another user or machine?)")
            return None
    plain = stored.get("password")
    return plain if isinstance(plain, str) and plain else None


def get_saved_cluster_config() -> dict[str, Any]:
    """Load cached cluster credentials if available.

    The returned dict carries the decrypted password under ``password`` (in
    memory only) whether it was saved encrypted or, by an older version, in
    plain text; :func:`save_cluster_config` re-encrypts it on the next save.
    """
    if CREDENTIALS_FILE.exists():
        try:
            stored = json.loads(CREDENTIALS_FILE.read_text(encoding="utf-8"))
        except Exception:
            stored = None
        if isinstance(stored, dict):
            cfg = {k: v for k, v in stored.items() if k not in ("password", _PASSWORD_DPAPI_KEY)}
            password = _decode_password(stored)
            if password:
                cfg["password"] = password
            return cfg
    return {
        "host": "",
        "port": 22,
        "username": "",
        "remote_repo_path": "",
        "save_password": True,
    }


def _restrict_file_access(path: Path) -> None:
    """Best-effort restriction of a credential file to the current user."""
    try:
        path.chmod(0o600)
    except Exception:
        pass
    if os.name == "nt":
        try:
            import getpass
            import subprocess

            user = getpass.getuser()
            subprocess.run(
                ["icacls", str(path), "/inheritance:r", "/grant:r", f"{user}:F"],
                capture_output=True,
                check=False,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except Exception:
            pass


def save_cluster_config(cfg: dict[str, Any]) -> None:
    """Save cluster credentials safely on user machine."""
    try:
        CREDENTIALS_FILE.parent.mkdir(parents=True, exist_ok=True)
        to_save = {k: v for k, v in cfg.items() if k not in ("password", _PASSWORD_DPAPI_KEY)}
        password = cfg.get("password")
        if to_save.get("save_password") and isinstance(password, str) and password:
            try:
                to_save.update(_encode_password(password))
            except Exception as exc:
                # Never fall back to plain text where encryption is expected.
                log.warning("Could not encrypt the cluster password; not saving it: %s", exc)
        CREDENTIALS_FILE.write_text(json.dumps(to_save, indent=2), encoding="utf-8")
        _restrict_file_access(CREDENTIALS_FILE)
    except Exception as exc:
        log.warning("Could not persist cluster credentials: %s", exc)


__all__ = [
    "ssh_client",
    "CREDENTIALS_FILE",
    "PROJECT_ROOT",
    "is_frozen",
    "bundled_root",
    "default_data_dir",
    "ensure_workspace",
    "CASE_NAME_REGEX",
    "JOB_ID_REGEX",
    "ALLOWED_LOG_TYPES",
    "_download_progress",
    "_download_progress_lock",
    "_set_download_progress",
    "_get_download_progress",
    "_list_download_progress",
    "get_saved_cluster_config",
    "save_cluster_config",
]
