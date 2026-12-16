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
_pending_velopack: Optional[tuple[Any, Any]] = None  # (UpdateManager, UpdateInfo)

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


def can_auto_update() -> bool:
    """True when running inside a frozen Velopack-managed installation."""
    if not web_state.is_frozen():
        return False
    vp = _velopack_module()
    if vp is None:
        return False
    try:
        mgr = vp.UpdateManager(VELOPACK_FEED_URL)
        return bool(getattr(mgr, "is_installed", True))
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


def _check_via_velopack() -> Optional[dict[str, Any]]:
    """Attempt an update check using Velopack when installed in a frozen app."""
    global _pending_velopack
    if not web_state.is_frozen():
        return None
    vp = _velopack_module()
    if vp is None:
        return None
    try:
        manager = vp.UpdateManager(VELOPACK_FEED_URL)
        info = manager.check_for_updates()
    except Exception as exc:
        log.debug("Velopack update check fell back to GitHub API: %s", exc)
        return None

    if info is None:
        with _lock:
            _pending_velopack = None
        return {
            "checked": True,
            "available": False,
            "current_version": __version__,
            "latest_version": __version__,
            "release_url": GITHUB_RELEASES_PAGE,
            "release_notes": "",
            "can_auto_install": False,
            "source": "velopack",
            "error": None,
        }

    target = getattr(info, "TargetFullRelease", None) or getattr(info, "target_full_release", None)
    latest = str(getattr(target, "Version", None) or getattr(target, "version", "") or "")
    notes = str(getattr(target, "NotesMarkdown", None) or getattr(target, "notes_markdown", "") or "")
    with _lock:
        _pending_velopack = (manager, info)
    return {
        "checked": True,
        "available": True,
        "current_version": __version__,
        "latest_version": latest.lstrip("v") or __version__,
        "release_url": f"{GITHUB_REPO_URL}/releases/tag/v{latest.lstrip('v')}" if latest else GITHUB_RELEASES_PAGE,
        "release_notes": notes[:1200],
        "can_auto_install": True,
        "source": "velopack",
        "error": None,
    }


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
            return {
                "checked": True,
                "available": False,
                "current_version": __version__,
                "latest_version": __version__,
                "release_url": GITHUB_RELEASES_PAGE,
                "release_notes": "",
                "can_auto_install": False,
                "source": "github",
                "error": None,
            }
        return {
            "checked": False,
            "available": False,
            "current_version": __version__,
            "latest_version": None,
            "release_url": GITHUB_RELEASES_PAGE,
            "release_notes": "",
            "can_auto_install": False,
            "source": "github",
            "error": f"GitHub HTTP {exc.code}",
        }
    except Exception as exc:
        return {
            "checked": False,
            "available": False,
            "current_version": __version__,
            "latest_version": None,
            "release_url": GITHUB_RELEASES_PAGE,
            "release_notes": "",
            "can_auto_install": False,
            "source": "github",
            "error": str(exc),
        }

    tag = str(payload.get("tag_name") or "").strip()
    latest = tag.lstrip("v") if tag else ""
    url = str(payload.get("html_url") or GITHUB_RELEASES_PAGE)
    notes = str(payload.get("body") or "")[:1200]
    available = bool(latest and is_newer_version(latest, __version__))
    return {
        "checked": True,
        "available": available,
        "current_version": __version__,
        "latest_version": latest or __version__,
        "release_url": url,
        "release_notes": notes,
        "can_auto_install": False,
        "source": "github",
        "error": None,
    }


def check_for_updates(force: bool = False) -> dict[str, Any]:
    """Check whether a newer RapidFOAM Studio release is available (cached 10 min)."""
    global _cached_result, _cached_at
    now = time.monotonic()
    with _lock:
        if not force and _cached_result is not None and (now - _cached_at) < _UPDATE_CACHE_TTL_S:
            return dict(_cached_result)

    result = _check_via_velopack()
    if result is None:
        result = _check_via_github_api()

    with _lock:
        _cached_result = dict(result)
        _cached_at = time.monotonic()
    return result


def clear_update_cache() -> None:
    """Clear cached update status (used by tests)."""
    global _cached_result, _cached_at, _pending_velopack
    with _lock:
        _cached_result = None
        _cached_at = 0.0
        _pending_velopack = None


def install_pending_update() -> dict[str, Any]:
    """Download and apply a pending Velopack update, then restart the desktop app."""
    with _lock:
        pending = _pending_velopack
    if pending is None:
        checked = _check_via_velopack()
        if not checked or not checked.get("can_auto_install"):
            return {
                "started": False,
                "reason": "Auto-install is only available in packaged Velopack releases.",
                "release_url": GITHUB_RELEASES_PAGE,
            }
        with _lock:
            pending = _pending_velopack
    if pending is None:
        return {
            "started": False,
            "reason": "No pending update found.",
            "release_url": GITHUB_RELEASES_PAGE,
        }

    manager, info = pending
    manager.download_updates(info)

    def _apply_later() -> None:
        time.sleep(0.4)
        try:
            manager.apply_updates_and_restart(info)
        except Exception as exc:
            log.error("Failed to apply Velopack update: %s", exc)

    threading.Thread(target=_apply_later, daemon=True).start()
    return {"started": True, "restarting": True}
