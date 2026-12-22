# Studio security and runtime

_Updated: 2026-12-22 · Sources: SECURITY.md, AGENTS.md, src/rapidfoam/web/app.py, src/rapidfoam/web/state.py, src/rapidfoam/web/ssh_client.py, src/rapidfoam/web/desktop.py, src/rapidfoam/web/services/updater.py, src/rapidfoam/web/services/slurm.py, src/rapidfoam/web/services/telemetry.py, tests/test_web_stall_guardrails.py, tests/test_web_http.py, tests/test_web_api.py_

## Web Studio structure

- **App:** `web.app.create_app()` assembles the FastAPI app from seven routers (`app_meta`,
  `cluster`, `config`, `stl`, `case`, `cases`, `telemetry`), with `web/services/` holding
  FastAPI-free helpers (`geometry`, `telemetry`, `slurm`, `downloads`, `updater`).
- **Static UI:** vanilla JS/CSS/HTML in `web/static/`; Three.js, OrbitControls, STLLoader and
  Chart.js are vendored under `web/static/vendor/` with no external CDN `<script>` tags.
  UI confirmation uses the themed `showConfirmDialog()`, not native `confirm()`/`alert()`/
  `prompt()`.
- **Default binding:** `rapidfoam-studio` binds `127.0.0.1:8000` by default (`--host`, `--port`,
  `--no-browser`, `--restart`); launchers use port/reuse logic when already running.
- **Serving:** text responses (front end, JSON, CSV ≥ 1 KiB) are gzipped; STL routes
  (`/api/stl/file/`, `/api/stl/case/`) are not. Static files carry `Cache-Control: no-cache` so
  updated JS is revalidated instead of served stale.
- **Blocking work stays off the event loop:** wrap SSH, file parsing, `shutil.rmtree`,
  STL reads, and `icacls` calls in `asyncio.to_thread` (or time-bounded
  `asyncio.wait_for` for remote bundles). `tests/test_web_stall_guardrails.py` spies on these
  boundaries; log tails read backwards in 64 KiB blocks. Front-end config edits debounce domain
  preview requests.

## Web security invariants

1. **Local-only boundary** — `_LocalSecurityMiddleware` in `web/app.py` rejects non-local
   `Host` headers (DNS rebinding) with 403, rejects non-local `Origin` or
   `Sec-Fetch-Site: cross-site` on mutating methods with 403, and adds
   `X-Content-Type-Options: nosniff` and `Referrer-Policy: no-referrer`. CORS allows only
   localhost/127.0.0.1 origins with credentials; never widen CORS or the default bind host.
2. **Desktop session token** — desktop mode generates a random per-launch token
   (`RAPIDFOAM_SESSION_TOKEN`); `/?rf_token=...` sets an `HttpOnly; SameSite=Strict` cookie
   (`rf_session`), and `/api/*` requests must present the cookie or `X-RapidFOAM-Token` header
   (401 otherwise). Comparisons use `hmac.compare_digest`.
3. **Input and path validation** — `web/state.py` defines `CASE_NAME_REGEX`
   (`^[A-Za-z0-9_-]+$`), `JOB_ID_REGEX` (`^[0-9]+$`), and `ALLOWED_LOG_TYPES`. Validate every
   `case_name`, job id, and SLURM/profile field (`config.validate_slurm_fields()`) before disk
   or script work; quote remote paths with `shlex.quote`; keep `STL_DIR`/`CASE_DIR` fixed and
   never trust client paths.
4. **No third-party script execution** — keep bundled vendor JS/CSS; do not add CDN scripts.
5. **Domain-box preview parity** — `web/services/geometry.py` uses the same `build_mesh_plan`
   derivation as generation; preview must match generated output. Frontal-area computation is
   shared/cached so blockage sizing agrees between Studio and generator. Large STLs
   (> 40 MB) get a vertex-clustered display copy for drawing while areas are measured on the
   full files.

## SSH and credentials

- `web/ssh_client.py` is a Paramiko wrapper serialized by a lock (Paramiko is not thread-safe);
  keep SSH calls short. A telemetry read that outlasts the 12 s request limit goes on in the background
  for up to 60 s, and other cluster actions may wait for it. SSH traffic is compressed.
- **Host-key pinning (TOFU):** `_load_known_hosts` + `_make_tofu_policy` use
  `~/.ssh/known_hosts`. Unknown hosts are pinned on first connect; a changed key raises
  `BadHostKeyException` and blocks before credentials are sent. Never use `AutoAddPolicy`.
- **Saved credentials:** `~/.rapidfoam_cluster.json` is owner-only. On Windows passwords are
  stored only as `password_dpapi` (DPAPI-encrypted); plaintext passwords are never written on
  any OS. Linux/macOS keep passwords in memory only and support 1-click Ed25519 key setup
  (`setup_passwordless_key`) for auto-connect. Legacy plain `password` keys are read and
  re-encrypted on the next save where applicable.
- **Cluster operations:** direct case upload with SHA-256 STL caching (no RapidFOAM install
  needed on the cluster); SLURM submission, graceful cancel (`stopAt writeNow`), atomic
  downloads, and a resource overview parsed in `services/slurm.py` (`POST
  /api/cluster/resources`). Shared club profiles (`.rapidfoam-cluster.json`) never contain
  credentials.
- **Privacy:** local-first; no analytics or usage tracking. Geometry, configs, and cases stay
  local or on an explicitly connected cluster. The only automatic outbound internet request is
  the optional read-only GitHub Releases check (plus update downloads when the desktop updater
  is used). See [SECURITY.md](../../SECURITY.md).

## Desktop runtime and updates

- `web/desktop.py` runs FastAPI in-process, then opens a standalone window: `pywebview`
  (Edge WebView2 / WKWebView) on Windows/macOS, Chromium `--app=` window or system browser on
  Linux (or `--window` for pywebview). It handles `--data-dir`, `--port`, `--browser`,
  `--window`, `--smoke-test`.
- Workspace resolution (`web/state.py`): `RAPIDFOAM_DATA_DIR` wins; packaged desktop defaults
  to `~/Documents/RapidFOAM` on Windows and `~/RapidFOAM` on Linux/macOS; dev/CLI uses cwd.
  `ensure_workspace` creates `configs/`, `stl/`, `cases/` and seeds `configs/config.json` when
  missing.
- Packaged builds run Velopack lifecycle hooks (`velopack.App().run()`) and are built with
  PyInstaller (`packaging/rapidfoam_studio.spec`) + Velopack
  (`packaging/build_desktop.py`).
- **Updater contract:** `services/updater.py` uses an explicit
  `velopack.HttpSource(VELOPACK_FEED_URL)` where
  `VELOPACK_FEED_URL = https://github.com/tadtapongc/RapidFOAM/releases/latest/download`.
  Background update downloads must not call `wait_exit_then_apply_updates(..., restart=False)`;
  staged updates are applied only from `desktop.py`'s normal-exit `finally` block through
  `apply_staged_update_on_exit()`, avoiding races with `apply_updates_and_restart`.
- Windows `subprocess` calls in `web/` must use `CREATE_NO_WINDOW` (AGENTS.md rule) to avoid
  console flashes in windowed PyInstaller builds.

## Security/verification notes

- `SECURITY.md` documents private vulnerability reporting (email in the file), the release
  verification path (`SHA256SUMS.txt`), unsigned Windows builds (SmartScreen warning), and
  local-first privacy.
- Tests with security coverage include `tests/test_web_api.py` (middleware, token, DPAPI,
  TOFU, validation), `tests/test_web_http.py` (compression/caching), and
  `tests/test_web_stall_guardrails.py` (event-loop blocking).

See [Architecture](architecture.md) for the module map and [Testing and release](testing-and-release.md)
for the release pipeline.
