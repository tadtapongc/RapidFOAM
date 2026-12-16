"""FastAPI application assembly for the Web Studio."""

from __future__ import annotations

import argparse
import hmac
import os
import re
import sys
import threading
import time
import urllib.parse
import webbrowser
from http.cookies import SimpleCookie
from pathlib import Path
from typing import Optional

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from starlette.middleware.gzip import GZipMiddleware
from starlette.responses import JSONResponse, RedirectResponse, Response
from starlette.types import ASGIApp, Receive, Scope, Send

from rapidfoam import __version__
from rapidfoam.web.routers import app_meta as _app_meta_router
from rapidfoam.web.routers import case as _case_router
from rapidfoam.web.routers import cases as _cases_router
from rapidfoam.web.routers import cluster as _cluster_router
from rapidfoam.web.routers import config as _config_router
from rapidfoam.web.routers import stl as _stl_router
from rapidfoam.web.routers import telemetry as _telemetry_router
from rapidfoam.web.state import bundled_root, get_saved_cluster_config

_ROUTERS = (
    _app_meta_router,
    _cluster_router,
    _config_router,
    _stl_router,
    _case_router,
    _cases_router,
    _telemetry_router,
)


# STL bodies are served as-is: up to 40 MB of ASCII or a binary preview, compressed for nothing on the
# local connection the Studio is bound to. Text (the front end, JSON, CSV) is gzipped.
_NO_GZIP_PREFIXES = ("/api/stl/file/", "/api/stl/case/")


class _TextGZipMiddleware:
    """``GZipMiddleware`` for every response except the STL routes (by path, so it holds on any Starlette)."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app
        self.gzip = GZipMiddleware(app, minimum_size=1024, compresslevel=6)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and not scope["path"].startswith(_NO_GZIP_PREFIXES):
            await self.gzip(scope, receive, send)
        else:
            await self.app(scope, receive, send)


class _RevalidatedStaticFiles(StaticFiles):
    """The front end with ``Cache-Control: no-cache``.

    The scripts have no version in their URL, and without the header a browser may reuse a cached
    ``app.js`` for a while without asking, so a restarted, updated Studio could run stale code.
    ``no-cache`` still caches: the browser asks every time and an unchanged file is a 304.
    """

    async def get_response(self, path: str, scope: Scope) -> Response:
        response = await super().get_response(path, scope)
        response.headers.setdefault("Cache-Control", "no-cache")
        return response


_LOCAL_ORIGIN_RE = re.compile(r"^https?://(localhost|127\.0\.0\.1|\[::1\])(:\d+)?$", re.IGNORECASE)
_LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "[::1]", "testserver"})
_MUTATING_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def _extract_host_name(host_header: str) -> str:
    """Return the lowercased hostname from an HTTP ``Host`` header (preserving ``[::1]``)."""
    raw = host_header.strip().lower()
    if raw.startswith("["):
        end = raw.find("]")
        return raw[: end + 1] if end != -1 else raw
    return raw.split(":", 1)[0]


class _LocalSecurityMiddleware:
    """Protect the local Studio API against DNS rebinding, cross-site requests, and local processes."""

    _COOKIE_NAME = "rf_session"

    def __init__(self, app: ASGIApp, session_token: str = "") -> None:
        self.app = app
        self.session_token = session_token

    def _has_valid_token(self, headers: dict[str, str]) -> bool:
        if not self.session_token:
            return True
        header_tok = headers.get("x-rapidfoam-token", "").strip()
        if header_tok and hmac.compare_digest(header_tok, self.session_token):
            return True
        cookie_hdr = headers.get("cookie", "")
        if cookie_hdr:
            jar: SimpleCookie = SimpleCookie()
            try:
                jar.load(cookie_hdr)
            except Exception:
                return False
            morsel = jar.get(self._COOKIE_NAME)
            if morsel is not None and hmac.compare_digest(morsel.value, self.session_token):
                return True
        return False

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers", ())}
        host_hdr = headers.get("host", "")
        if host_hdr and _extract_host_name(host_hdr) not in _LOCAL_HOSTS:
            resp = JSONResponse({"detail": "Blocked non-local Host header"}, status_code=403)
            await resp(scope, receive, send)
            return

        path = str(scope.get("path", ""))
        if self.session_token:
            qs = scope.get("query_string", b"").decode("latin-1")
            if path == "/" and "rf_token=" in qs:
                params = urllib.parse.parse_qs(qs, keep_blank_values=False)
                candidate = (params.get("rf_token") or [""])[0]
                if candidate and hmac.compare_digest(candidate, self.session_token):
                    redir = RedirectResponse(url="/", status_code=302)
                    redir.set_cookie(
                        self._COOKIE_NAME,
                        self.session_token,
                        httponly=True,
                        samesite="strict",
                        path="/",
                    )
                    await redir(scope, receive, send)
                    return
            if path.startswith("/api/") and not self._has_valid_token(headers):
                resp = JSONResponse({"detail": "Unauthorized local session"}, status_code=401)
                await resp(scope, receive, send)
                return

        method = str(scope.get("method", "GET")).upper()
        if method in _MUTATING_METHODS:
            origin = headers.get("origin", "").strip()
            if origin and not _LOCAL_ORIGIN_RE.match(origin):
                resp = JSONResponse({"detail": "Blocked cross-origin request"}, status_code=403)
                await resp(scope, receive, send)
                return
            sec_fetch_site = headers.get("sec-fetch-site", "").strip().lower()
            if sec_fetch_site == "cross-site":
                resp = JSONResponse({"detail": "Blocked cross-site request"}, status_code=403)
                await resp(scope, receive, send)
                return

        async def _send_with_headers(message: dict) -> None:
            if message.get("type") == "http.response.start":
                hdrs = list(message.get("headers", ()))
                existing = {k.lower() for k, _ in hdrs}
                if b"x-content-type-options" not in existing:
                    hdrs.append((b"x-content-type-options", b"nosniff"))
                if b"referrer-policy" not in existing:
                    hdrs.append((b"referrer-policy", b"no-referrer"))
                message = {**message, "headers": hdrs}
            await send(message)

        await self.app(scope, receive, _send_with_headers)


def create_app(*, session_token: Optional[str] = None) -> FastAPI:
    """Assemble the FastAPI app: security guard, CORS, compression, routers and static UI."""
    application = FastAPI(title="RapidFOAM Studio", version=__version__)
    application.add_middleware(_TextGZipMiddleware)

    # Restrict CORS to local origins only to protect credentials and SSH operations
    application.add_middleware(
        CORSMiddleware,
        allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$",
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    resolved_token = (
        session_token
        if session_token is not None
        else os.environ.get("RAPIDFOAM_SESSION_TOKEN", "")
    )
    application.add_middleware(_LocalSecurityMiddleware, session_token=resolved_token)
    for module in _ROUTERS:
        application.include_router(module.router)

    static_dir = Path(__file__).parent / "static"
    if not static_dir.is_dir():
        root = bundled_root()
        if root is not None:
            static_dir = root / "rapidfoam" / "web" / "static"
    if static_dir.is_dir():
        application.mount("/", _RevalidatedStaticFiles(directory=str(static_dir), html=True), name="static")
    return application


app = create_app()


def main() -> None:
    """CLI launcher for the web server."""
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    if hasattr(sys.stderr, "reconfigure"):
        try:
            sys.stderr.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

    parser = argparse.ArgumentParser(description="Launch RapidFOAM Studio (Rapidamente Formula Student).")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8000, help="Bind port (default: 8000)")
    parser.add_argument("--no-browser", action="store_true", help="Do not open browser automatically")
    parser.add_argument("--restart", action="store_true", help="Restart server if an instance is already running")
    args = parser.parse_args()

    import socket
    import urllib.request

    def is_port_in_use(port: int, host: str = "127.0.0.1") -> bool:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(0.5)
            return s.connect_ex((host, port)) == 0

    def get_pid_on_port(port: int) -> Optional[int]:
        try:
            if sys.platform == "win32":
                import subprocess
                out = subprocess.check_output(
                    "netstat -ano -p tcp",
                    shell=True,
                    text=True,
                    errors="replace",
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                for line in out.splitlines():
                    parts = line.strip().split()
                    if len(parts) >= 5 and parts[1].endswith(f":{port}") and parts[3] == "LISTENING":
                        return int(parts[4])
            else:
                import subprocess
                out = subprocess.check_output(["lsof", "-t", f"-i:{port}"], text=True, errors="replace")
                pids = [int(p) for p in out.strip().splitlines() if p.strip().isdigit()]
                return pids[0] if pids else None
        except Exception:
            pass
        return None

    def kill_process_tree(pid: int) -> bool:
        try:
            if sys.platform == "win32":
                import subprocess
                subprocess.run(
                    f"taskkill /F /T /PID {pid}",
                    shell=True,
                    capture_output=True,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                return True
            else:
                os.kill(pid, 9)
                return True
        except Exception:
            return False

    target_port = args.port
    if is_port_in_use(target_port, args.host):
        is_cfd_studio = False
        try:
            req = urllib.request.urlopen(f"http://{args.host}:{target_port}/api/config/schema-defaults", timeout=1)
            if req.status == 200:
                is_cfd_studio = True
        except Exception:
            pass

        if is_cfd_studio and not args.restart:
            # An existing studio is already serving this port: reuse it.
            url = f"http://{args.host}:{target_port}"
            print(f"[*] RapidFOAM Studio is already running on {url}. Use --restart to force a restart.")
            if not args.no_browser:
                try:
                    webbrowser.open(url)
                except Exception:
                    pass
            return

        if is_cfd_studio and args.restart:
            old_pid = get_pid_on_port(target_port)
            print(f"[*] Found existing RapidFOAM Studio running on port {target_port} (PID {old_pid or 'unknown'}).")
            print("[*] Restarting server to ensure latest code is active...")
            if old_pid and old_pid != os.getpid():
                kill_process_tree(old_pid)
                time.sleep(1.0)

        # If port is still busy (e.g. by another application), find next available port
        while is_port_in_use(target_port, args.host):
            target_port += 1
        if target_port != args.port:
            print(f"[*] Port {args.port} was busy. Switched to next available port: {target_port}")
        args.port = target_port

    import uvicorn

    url = f"http://{args.host}:{args.port}"
    print("\n" + "=" * 60)
    cfg = get_saved_cluster_config()
    target = cfg.get("host") or "Not configured (set in Web UI)"
    print("  RapidFOAM Studio Web Server | Rapidamente Formula Student")
    print(f"  Cluster target: {target}")
    print(f"  Listening on:   {url}")
    print("=" * 60 + "\n")

    if not args.no_browser:
        def _open_browser() -> None:
            time.sleep(0.8)
            try:
                webbrowser.open(url)
            except Exception:
                pass

        threading.Thread(target=_open_browser, daemon=True).start()

    uvicorn.run(app, host=args.host, port=args.port)


__all__ = ["app", "create_app", "main"]


if __name__ == "__main__":
    main()
