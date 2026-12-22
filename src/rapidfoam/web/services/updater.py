"""Desktop application metadata and GitHub Releases / Velopack auto-update service."""

from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
import urllib.error
import urllib.request
from typing import Any, Optional

from rapidfoam import __version__
from rapidfoam.web import state as web_state

log = logging.getLogger("rapidfoam.web")

GITHUB_REPO = "tadtapongc/RapidFOAM"
GITHUB_REPO_URL = f"https://github.com/{GITHUB_REPO}"
GITHUB_RELEASES_API = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
GITHUB_RELEASES_PAGE = f"{GITHUB_REPO_URL}/releases/latest"
VELOPACK_FEED_URL = f"{GITHUB_REPO_URL}/releases/latest/download"

_UPDATE_CACHE_TTL_S = 600.0
_lock = threading.Lock()
_cached_result: Optional[dict[str, Any]] = None
_cached_at: float = 0.0
_pending_velopack: Optional[tuple[Any, Any]] = None  # (UpdateManager, UpdateInfo | VelopackAsset)
_download_state: str = "idle"  # idle | downloading | ready | restarting | exiting | error
_download_progress: int = 0
_download_error: Optional[str] = None
_download_thread: Optional[threading.Thread] = None

_SEMVER_RE = re.compile(r"^\s*v?(\d+)(?:\.(\d+))?(?:\.(\d+))?")


def parse_semver(version: str) -> Optional[tuple[int, int, int]]:
    """Parse ``v1.9.0`` or ``1.9`` into a ``(major, minor, patch)`` tuple, or ``None``."""
    if not isinstance(version, str):
        return None
    match = _SEMVER_RE.match(version)
    if not match:
        return None
    return (
        int(match.group(1)),
        int(match.group(2) or 0),
        int(match.group(3) or 0),
    )


def is_newer_version(latest: str, current: str = __version__) -> bool:
    """True when ``latest`` is strictly greater than ``current`` by semantic version."""
    lat = parse_semver(latest)
    cur = parse_semver(current)
    if lat is None or cur is None:
        return False
    return lat > cur


def _velopack_module() -> Any:
    """Import ``velopack`` if installed, else ``None``."""
    try:
        import velopack  # type: ignore[import-not-found]
        return velopack
    except Exception:
        return None


def is_desktop_mode() -> bool:
    """True when launched via the desktop wrapper or packaged binary."""
    return web_state.is_frozen() or os.environ.get("RAPIDFOAM_DESKTOP") == "1"


def _velopack_source(vp: Any) -> Any:
    """Build an explicit ``HttpSource`` so Velopack doesn't mis-detect github.com URLs as GithubSource."""
    http_cls = getattr(vp, "HttpSource", None)
    if callable(http_cls):
        return http_cls(VELOPACK_FEED_URL)
    return VELOPACK_FEED_URL


def can_auto_update() -> bool:
    """True when running inside a frozen Velopack-managed installation."""
    if not web_state.is_frozen():
        return False
    vp = _velopack_module()
    if vp is None:
        return False
    try:
        mgr = vp.UpdateManager(_velopack_source(vp))
        app_id = mgr.get_app_id() if hasattr(mgr, "get_app_id") else getattr(mgr, "is_installed", True)
        return bool(app_id)
    except Exception:
        return False


def app_info() -> dict[str, Any]:
    """Runtime environment metadata exposed to Studio's About dialog and updater."""
    return {
        "version": __version__,
        "frozen": web_state.is_frozen(),
        "desktop": is_desktop_mode(),
        "data_dir": str(web_state.PROJECT_ROOT),
        "repo_url": GITHUB_REPO_URL,
        "releases_url": GITHUB_RELEASES_PAGE,
        "can_auto_update": can_auto_update(),
    }


def _decorate_status(result: dict[str, Any]) -> dict[str, Any]:
    """Attach live download/staging fields onto an update-check payload."""
    out = dict(result)
    with _lock:
        state = _download_state
        progress = _download_progress
        dl_error = _download_error
    if not out.get("available"):
        out["state"] = "up_to_date" if out.get("checked") else "error"
        out["progress"] = 0
        out["ready_to_restart"] = False
        return out
    if not out.get("can_auto_install"):
        out["state"] = "available"
        out["progress"] = 0
        out["ready_to_restart"] = False
        return out
    out["state"] = state if state != "idle" else "available"
    out["progress"] = progress
    out["ready_to_restart"] = state == "ready"
    if dl_error and not out.get("error"):
        out["error"] = dl_error
    return out


def apply_staged_update_on_exit() -> bool:
    """Apply an already-downloaded update silently when the user closes the window normally.

    Called only from ``desktop.py``'s shutdown path — never during background download — so
    no ``Update.exe --norestart`` helper can race with an explicit ``apply_updates_and_restart``.
    """
    global _download_state
    with _lock:
        if _download_state != "ready" or _pending_velopack is None:
            return False
        manager, target = _pending_velopack
        _download_state = "exiting"
    fn = getattr(manager, "wait_exit_then_apply_updates", None)
    if not callable(fn):
        return False
    try:
        try:
            fn(target, silent=True, restart=False)
        except TypeError:
            fn(target)
        return True
    except Exception as exc:
        log.debug("wait_exit_then_apply_updates on exit skipped: %s", exc)
        return False


def _download_with_progress(manager: Any, info: Any) -> None:
    """Download ``info`` via Velopack while updating module-level progress."""
    global _download_state, _download_progress, _download_error

    def _on_progress(pct: Any) -> None:
        global _download_progress
        try:
            val = max(0, min(100, int(pct)))
        except (TypeError, ValueError):
            return
        with _lock:
            _download_progress = val

    with _lock:
        _download_state = "downloading"
        _download_progress = 0
        _download_error = None
    try:
        try:
            manager.download_updates(info, _on_progress)
        except TypeError:
            manager.download_updates(info)
    except Exception as exc:
        with _lock:
            _download_state = "error"
            _download_error = str(exc)
        raise

    with _lock:
        _download_state = "ready"
        _download_progress = 100
        _download_error = None


def _start_background_download(manager: Any, info: Any) -> None:
    """Kick off a single silent background download (Antigravity / VS Code style)."""
    global _download_thread, _download_state, _download_progress, _download_error
    with _lock:
        if _download_state in ("downloading", "ready", "restarting"):
            return
        _download_state = "downloading"
        _download_progress = 0
        _download_error = None

    def _worker() -> None:
        try:
            _download_with_progress(manager, info)
        except Exception as exc:
            log.warning("Background Velopack update download failed: %s", exc)

    t = threading.Thread(target=_worker, name="rapidfoam-update-download", daemon=True)
    with _lock:
        _download_thread = t
    t.start()


def _check_via_velopack(auto_download: bool = True) -> Optional[dict[str, Any]]:
    """Attempt an update check using Velopack when installed in a frozen app."""
    global _pending_velopack, _download_state, _download_progress, _download_error
    if not web_state.is_frozen():
        return None
    vp = _velopack_module()
    if vp is None:
        return None
    try:
        manager = vp.UpdateManager(_velopack_source(vp))
        pending_restart = (
            manager.get_update_pending_restart()
            if hasattr(manager, "get_update_pending_restart")
            else None
        )
        info = manager.check_for_updates()
    except Exception as exc:
        log.debug("Velopack update check fell back to GitHub API: %s", exc)
        return None

    if info is None and pending_restart is None:
        with _lock:
            _pending_velopack = None
            _download_state = "idle"
            _download_progress = 0
            _download_error = None
        return _decorate_status({
            "checked": True,
            "available": False,
            "current_version": __version__,
            "latest_version": __version__,
            "release_url": GITHUB_RELEASES_PAGE,
            "release_notes": "",
            "can_auto_install": False,
            "source": "velopack",
            "error": None,
        })

    target = (
        getattr(info, "TargetFullRelease", None)
        or getattr(info, "target_full_release", None)
        or pending_restart
    )
    latest = str(getattr(target, "Version", None) or getattr(target, "version", "") or "").lstrip("v")
    notes = str(getattr(target, "NotesMarkdown", None) or getattr(target, "notes_markdown", "") or "")

    pending_ver = (
        str(getattr(pending_restart, "Version", None) or getattr(pending_restart, "version", "") or "").lstrip("v")
        if pending_restart is not None
        else ""
    )
    already_staged = bool(pending_restart is not None and (not latest or pending_ver == latest))

    with _lock:
        _pending_velopack = (manager, pending_restart if already_staged else info)
        if already_staged:
            _download_state = "ready"
            _download_progress = 100
            _download_error = None

    if not already_staged and auto_download and info is not None:
        _start_background_download(manager, info)

    return _decorate_status({
        "checked": True,
        "available": True,
        "current_version": __version__,
        "latest_version": latest or __version__,
        "release_url": f"{GITHUB_REPO_URL}/releases/tag/v{latest}" if latest else GITHUB_RELEASES_PAGE,
        "release_notes": notes[:1200],
        "can_auto_install": True,
        "source": "velopack",
        "error": None,
    })


def _check_via_github_api(timeout: float = 5.0) -> dict[str, Any]:
    """Query GitHub's public latest-release endpoint (no auth, fails cleanly offline)."""
    req = urllib.request.Request(
        GITHUB_RELEASES_API,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": f"RapidFOAM-Studio/{__version__}",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            # Repository has no published GitHub Release yet — not an error.
            return _decorate_status({
                "checked": True,
                "available": False,
                "current_version": __version__,
                "latest_version": __version__,
                "release_url": GITHUB_RELEASES_PAGE,
                "release_notes": "",
                "can_auto_install": False,
                "source": "github",
                "error": None,
            })
        return _decorate_status({
            "checked": False,
            "available": False,
            "current_version": __version__,
            "latest_version": None,
            "release_url": GITHUB_RELEASES_PAGE,
            "release_notes": "",
            "can_auto_install": False,
            "source": "github",
            "error": f"GitHub HTTP {exc.code}",
        })
    except Exception as exc:
        return _decorate_status({
            "checked": False,
            "available": False,
            "current_version": __version__,
            "latest_version": None,
            "release_url": GITHUB_RELEASES_PAGE,
            "release_notes": "",
            "can_auto_install": False,
            "source": "github",
            "error": str(exc),
        })

    tag = str(payload.get("tag_name") or "").strip()
    latest = tag.lstrip("v") if tag else ""
    url = str(payload.get("html_url") or GITHUB_RELEASES_PAGE)
    notes = str(payload.get("body") or "")[:1200]
    available = bool(latest and is_newer_version(latest, __version__))
    return _decorate_status({
        "checked": True,
        "available": available,
        "current_version": __version__,
        "latest_version": latest or __version__,
        "release_url": url,
        "release_notes": notes,
        "can_auto_install": False,
        "source": "github",
        "error": None,
    })


def check_for_updates(force: bool = False) -> dict[str, Any]:
    """Check whether a newer RapidFOAM Studio release is available (cached 10 min)."""
    global _cached_result, _cached_at
    now = time.monotonic()
    with _lock:
        if not force and _cached_result is not None and (now - _cached_at) < _UPDATE_CACHE_TTL_S:
            cached = dict(_cached_result)
        else:
            cached = None
    if cached is not None:  # outside the lock: _decorate_status takes it again
        return _decorate_status(cached)

    result = _check_via_velopack(auto_download=True)
    if result is None:
        result = _check_via_github_api()

    with _lock:
        _cached_result = dict(result)
        _cached_at = time.monotonic()
    return _decorate_status(result)


def get_update_status() -> dict[str, Any]:
    """Return the latest cached update payload merged with live download progress."""
    with _lock:
        cached = dict(_cached_result) if _cached_result is not None else None
    if cached is None:
        return {
            "checked": False,
            "available": False,
            "current_version": __version__,
            "latest_version": None,
            "release_url": GITHUB_RELEASES_PAGE,
            "release_notes": "",
            "can_auto_install": False,
            "source": None,
            "error": None,
            "state": "idle",
            "progress": 0,
            "ready_to_restart": False,
        }
    return _decorate_status(cached)


def clear_update_cache() -> None:
    """Clear cached update status (used by tests)."""
    global _cached_result, _cached_at, _pending_velopack
    global _download_state, _download_progress, _download_error, _download_thread
    with _lock:
        _cached_result = None
        _cached_at = 0.0
        _pending_velopack = None
        _download_state = "idle"
        _download_progress = 0
        _download_error = None
        _download_thread = None


def install_pending_update() -> dict[str, Any]:
    """Apply a staged Velopack update (downloading first if needed), then restart."""
    global _download_state
    with _lock:
        pending = _pending_velopack
        state = _download_state
        dl_thread = _download_thread
    if pending is None:
        checked = _check_via_velopack(auto_download=False)
        if not checked or not checked.get("can_auto_install"):
            return {
                "started": False,
                "reason": "Auto-install is only available in packaged Velopack releases.",
                "release_url": GITHUB_RELEASES_PAGE,
            }
        with _lock:
            pending = _pending_velopack
            state = _download_state
            dl_thread = _download_thread
    if pending is None:
        return {
            "started": False,
            "reason": "No pending update found.",
            "release_url": GITHUB_RELEASES_PAGE,
        }

    manager, info = pending
    if state == "downloading" and dl_thread is not None and dl_thread.is_alive():
        dl_thread.join()
        with _lock:
            state = _download_state
            dl_error = _download_error
        if state != "ready":
            raise RuntimeError(dl_error or "Background update download did not complete")
    elif state != "ready":
        _download_with_progress(manager, info)

    with _lock:
        _download_state = "restarting"

    def _apply_later() -> None:
        time.sleep(0.3)
        try:
            manager.apply_updates_and_restart(info)
        except Exception as exc:
            log.error("Failed to apply Velopack update: %s", exc)

    threading.Thread(target=_apply_later, daemon=True).start()
    return {"started": True, "restarting": True}
