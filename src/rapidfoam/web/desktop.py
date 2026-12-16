"""Standalone desktop launcher for RapidFOAM Studio (Windows, Linux, macOS).

Runs FastAPI silently in-process (no terminal window) and opens Studio as a
standalone application:

- Windows / macOS: native desktop window via ``pywebview`` (Edge WebView2 /
  WKWebView), shutting down the backend cleanly when the window closes.
- Linux: standalone Chromium/Chrome ``--app=`` window (guaranteed WebGL across
  distros and Wayland/X11) with fallback to the system browser, or ``pywebview``
  when ``--window`` is passed.

When packaged with PyInstaller + Velopack, ``velopack.App().run()`` runs first
to handle install/uninstall/update lifecycle hooks automatically.
"""

from __future__ import annotations

import argparse
import logging
import multiprocessing
import os
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path
from typing import Optional

log = logging.getLogger("rapidfoam.desktop")


def _init_velopack_hooks() -> None:
    """Run Velopack lifecycle hooks when executing as a frozen binary."""
    if not getattr(sys, "frozen", False):
        return
    try:
        import velopack  # type: ignore[import-not-found]
        app_builder = velopack.App()
        if hasattr(app_builder, "set_auto_apply_on_startup"):
            app_builder = app_builder.set_auto_apply_on_startup(True)
        app_builder.run()
    except Exception:
        # Unpacked / non-Velopack frozen build: continue normal launch.
        pass


def pick_port(preferred: int = 8000, host: str = "127.0.0.1") -> int:
    """Return ``preferred`` if free on ``host``, otherwise an OS-assigned free port."""
    for candidate in (preferred, 0):
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
                sock.bind((host, candidate))
                return int(sock.getsockname()[1])
        except OSError:
            continue
    raise RuntimeError("Could not bind a local port for RapidFOAM Studio")


def wait_for_server(url: str, timeout: float = 15.0, headers: Optional[dict[str, str]] = None) -> bool:
    """Poll ``url`` until it answers HTTP 200 or ``timeout`` seconds elapse."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            req = urllib.request.Request(url, headers=headers or {})
            with urllib.request.urlopen(req, timeout=1.0) as resp:
                if resp.status == 200:
                    return True
        except Exception:
            time.sleep(0.1)
    return False


def _find_chromium_app_browser() -> Optional[str]:
    """Return a Chromium-family browser executable supporting ``--app=<url>``."""
    candidates = (
        "google-chrome",
        "google-chrome-stable",
        "chromium",
        "chromium-browser",
        "microsoft-edge",
        "microsoft-edge-stable",
        "brave-browser",
    )
    for name in candidates:
        path = shutil.which(name)
        if path:
            return path
    return None


def _launch_native_window(url: str, storage_dir: Path) -> bool:
    """Open Studio in a native ``pywebview`` window; returns False if unavailable."""
    try:
        import webview  # type: ignore[import-not-found]
    except Exception as exc:
        log.info("pywebview unavailable (%s); falling back to browser launch", exc)
        return False

    storage_dir.mkdir(parents=True, exist_ok=True)
    try:
        webview.create_window(
            "RapidFOAM Studio",
            url,
            width=1440,
            height=900,
            min_size=(1024, 680),
            background_color="#08090a",
        )
        start_kwargs: dict[str, object] = {
            "private_mode": False,
            "storage_path": str(storage_dir),
        }
        if sys.platform == "win32":
            start_kwargs["gui"] = "edgechromium"
        webview.start(**start_kwargs)
        return True
    except Exception as exc:
        log.warning("Native window failed (%s); falling back to browser", exc)
        return False


def _launch_browser_mode(url: str, data_dir: Path, stop_event: threading.Event) -> None:
    """Launch Studio in a standalone Chromium ``--app`` window or system browser."""
    browser = _find_chromium_app_browser()
    if browser:
        profile_dir = data_dir / ".browser-profile"
        profile_dir.mkdir(parents=True, exist_ok=True)
        try:
            proc = subprocess.Popen(
                [
                    browser,
                    f"--app={url}",
                    f"--user-data-dir={profile_dir}",
                    "--window-size=1440,900",
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            while proc.poll() is None and not stop_event.is_set():
                time.sleep(0.3)
            return
        except Exception as exc:
            log.warning("Chromium --app launch failed (%s); using default browser", exc)

    webbrowser.open(url)
    # Keep serving until interrupted (Ctrl+C / SIGTERM).
    try:
        while not stop_event.is_set():
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass


def _configure_frozen_stdio() -> None:
    """Guard against ``sys.stdout``/``sys.stderr`` being ``None`` in ``--noconsole`` builds."""
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")


def main(argv: Optional[list[str]] = None) -> None:
    """Entry point for the standalone RapidFOAM Studio desktop application."""
    multiprocessing.freeze_support()
    _init_velopack_hooks()
    _configure_frozen_stdio()

    parser = argparse.ArgumentParser(description="Launch RapidFOAM Studio as a standalone desktop app.")
    parser.add_argument("--data-dir", default=None, help="Writable workspace directory for configs/, stl/, and cases/")
    parser.add_argument("--port", type=int, default=8000, help="Preferred local port (falls back to a free port)")
    parser.add_argument("--browser", action="store_true", help="Force browser / Chromium app-mode instead of pywebview")
    parser.add_argument("--window", action="store_true", help="Force pywebview native window (including on Linux)")
    parser.add_argument("--smoke-test", action="store_true", help="Verify server startup and static assets, then exit")
    args = parser.parse_args(argv)

    os.environ["RAPIDFOAM_DESKTOP"] = "1"
    session_token = secrets.token_urlsafe(32)
    os.environ["RAPIDFOAM_SESSION_TOKEN"] = session_token
    if args.data_dir:
        os.environ["RAPIDFOAM_DATA_DIR"] = str(Path(args.data_dir).expanduser().resolve())

    # Import after setting RAPIDFOAM_DATA_DIR so state.PROJECT_ROOT picks it up cleanly.
    import uvicorn

    from rapidfoam.web import state as web_state
    from rapidfoam.web.app import app

    data_dir = web_state.ensure_workspace(web_state.PROJECT_ROOT)
    os.chdir(data_dir)

    host = "127.0.0.1"
    port = pick_port(preferred=args.port, host=host)
    url = f"http://{host}:{port}"

    config = uvicorn.Config(
        app,
        host=host,
        port=port,
        log_level="warning",
        log_config=None,
        access_log=False,
    )
    server = uvicorn.Server(config)
    server_thread = threading.Thread(target=server.run, name="rapidfoam-uvicorn", daemon=True)
    server_thread.start()

    token_headers = {"X-RapidFOAM-Token": session_token}
    if not wait_for_server(f"{url}/api/app/info", timeout=15.0, headers=token_headers):
        server.should_exit = True
        raise SystemExit("RapidFOAM Studio backend failed to start within 15 seconds.")

    if args.smoke_test:
        log_file = data_dir / "smoke_test.log"
        try:
            import numpy as _np
            import python_multipart as _pm  # noqa: F401
            import velopack as _vp  # noqa: F401

            from rapidfoam.casegen import scripts as _scripts_mod
            from rapidfoam.web import ssh_client as _ssh_mod

            if float(_np.array([1.0, 2.0]).sum()) != 3.0:
                raise RuntimeError("numpy arithmetic check failed")
            if not _ssh_mod.PARAMIKO_AVAILABLE:
                msg = f"Smoke test failed: paramiko unavailable ({_ssh_mod.PARAMIKO_IMPORT_ERROR})"
                log_file.write_text(msg + "\n", encoding="utf-8")
                raise SystemExit(msg)
            if not _ssh_mod._runtime_script_path("remote_cases").is_file():
                msg = "Smoke test failed: rapidfoam.runtime.remote_cases.py missing"
                log_file.write_text(msg + "\n", encoding="utf-8")
                raise SystemExit(msg)
            for script_name in ("layer_summary.py", "convergence_monitor.py"):
                if not _scripts_mod._runtime_script_path(script_name).is_file():
                    msg = f"Smoke test failed: rapidfoam.runtime.{script_name} missing"
                    log_file.write_text(msg + "\n", encoding="utf-8")
                    raise SystemExit(msg)
            for endpoint in ("/", "/api/app/info", "/api/config/schema-defaults", "/api/stl/list"):
                req = urllib.request.Request(f"{url}{endpoint}", headers=token_headers)
                with urllib.request.urlopen(req, timeout=5.0) as resp:
                    if resp.status != 200:
                        msg = f"Smoke test failed for {endpoint}: HTTP {resp.status}"
                        log_file.write_text(msg + "\n", encoding="utf-8")
                        raise SystemExit(msg)
            if not (data_dir / "configs" / "config.json").is_file():
                msg = "Smoke test failed: starter configs/config.json was not seeded"
                log_file.write_text(msg + "\n", encoding="utf-8")
                raise SystemExit(msg)
            log_file.write_text("OK\n", encoding="utf-8")
        except BaseException as exc:
            if not log_file.exists():
                log_file.write_text(f"{type(exc).__name__}: {exc}\n", encoding="utf-8")
            raise
        finally:
            server.should_exit = True
            server_thread.join(timeout=3.0)
        return

    stop_event = threading.Event()

    def _handle_signal(_signum: int, _frame: object) -> None:
        stop_event.set()
        server.should_exit = True

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            signal.signal(sig, _handle_signal)
        except Exception:
            pass

    launch_url = f"{url}/?rf_token={session_token}"
    use_native = not args.browser and (args.window or sys.platform in ("win32", "darwin"))
    try:
        opened_native = _launch_native_window(launch_url, data_dir / ".webview") if use_native else False
        if not opened_native:
            _launch_browser_mode(launch_url, data_dir, stop_event)
    finally:
        server.should_exit = True
        server_thread.join(timeout=3.0)
        try:
            from rapidfoam.web.services.updater import apply_staged_update_on_exit

            apply_staged_update_on_exit()
        except Exception:
            pass


if __name__ == "__main__":
    main()
