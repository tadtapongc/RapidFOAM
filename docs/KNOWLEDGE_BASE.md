# RapidFOAM — Developer Knowledge Base

How the code is put together, why, and where to change things. User-facing
usage and the full config reference live in [README.md](../README.md);
release history in [CHANGELOG.md](../CHANGELOG.md); validation results in
[benchmarks/README.md](../benchmarks/README.md). This file deliberately avoids
line numbers and counts that go stale — read the code for exact values.

---

## 1. What it is

RapidFOAM turns **STL geometry (metres, ASCII or binary) + a small JSON config** into a
complete, runnable **OpenFOAM v2606 (ESI/OpenCFD)** external-aero case —
`blockMesh` + `snappyHexMesh` mesh, `simpleFoam` (SIMPLEC, k-ω SST) solver
setup, run scripts for local MPI and SLURM — and then **measures** the result:
forces/coefficients, convergence, mesh quality, surface integrity, near-wall y+.

It is the aero pipeline of the Rapidamente Formula Student team, so the
defaults assume an FSAE car: flow along `-z`, up `+y`, half-car symmetry at
`x = 0`, moving ground.

Two front ends share one engine:

| Front end | Entry point | Notes |
| --- | --- | --- |
| CLI | `rapidfoam.cli:setup_main` (`setup_case.py`, `rapidfoam-setup`) | generate / dry-run / `--init` / `--grid-refine` |
| Forces CLI | `rapidfoam.cli:forces_main` (`read_forces.py`, `rapidfoam-forces`) | `--plot --save --live --compare --check --yplus --mesh --surface --grid --json` |
| Monitor | `rapidfoam.postproc.convergence_monitor:main` (`rapidfoam-monitor`) | auto-stop / divergence guard |
| Web Studio | `rapidfoam.web.app:main` (`rapidfoam-studio`, `run_app.bat/.sh`) | FastAPI + vanilla JS, `http://127.0.0.1:8000` |

The `cfd-*` console scripts are backward-compatible aliases.

**Runtime dependencies: none** (stdlib only). Extras: `[web]` = fastapi,
uvicorn, paramiko, python-multipart, numpy; `[plot]` = matplotlib. Python ≥ 3.9 —
keep code 3.9-compatible (`from __future__ import annotations`, no `match`,
no `X | Y` at runtime).

---

## 2. Repository map

```text
src/rapidfoam/
  config.py         DEFAULT_CONFIG, deep_merge, effective_config, load_config, validate
  cli.py            argparse front ends (thin; delegates to casegen / postproc)
  core/             leaf primitives — axes, faces, fields, foam header, caseconfig reader,
                    SLURM host-list expansion (hostlist.py)
  geometry/stl.py   streaming STL I/O (ASCII + binary) + edge-length / dihedral-angle statistics
  meshing/          presets, domain, sizing, grading, layers, quality tiers, MeshPlan, writers/
  casegen/          builder (the generation pipeline) + constants/fields/solver/scripts writers
  runtime/          files copied verbatim into cases or uploaded to the cluster
  postproc/         read-only parsers + verdicts (forces, checkMesh, surfaceCheck, y+, grid study…)
  web/              FastAPI app, routers/, services/, state, ssh_client, static/ (JS front end)
tests/              unittest suite, golden snapshots, js/ JSDOM tests
benchmarks/         wind-tunnel validation cases (<name>/config.json + reference.json) + run_benchmark.py
  sensitivity.py    study tool: presets / variants / grid / mesh screens / preset searches
  sensitivity/      current study only: notes/mesh_setting_from_zero.md (plan), drafts/, spaces/, layer_map.py;
                    finished studies (specs, results/, notes/) in sensitivity/archive/ (still loadable by name)
  cfmesh/           cfMesh twin tool and wall_cells.py (first-cell heights); finished trial in cfmesh/archive/
  ev_car/, motorbike/  cost-only budget / reference cases (no tunnel data; prepare_geometry.py pins a SHA-256)
configs/config.json the documented example config the Studio loads first (other configs/ files are git-ignored);
                    ships with `stl_files: []` and a 5 L / 10 L domain
stl/, cases/        user geometry and generated cases (git-ignored)
```

---

## 3. Architecture

### 3.1 Bounded contexts and the import rule

`tests/test_architecture.py` walks the AST import graph and **fails on any
forbidden cross-context import**. Current rules (source → must not import):

| Context | Forbidden imports |
| --- | --- |
| `core` | geometry, meshing, postproc, casegen, runtime, web, cli |
| `config` | geometry, postproc, casegen, runtime, web, cli |
| `geometry` | meshing, postproc, casegen, web, cli |
| `meshing` | postproc, casegen, web, cli |
| `postproc` | meshing, casegen, web, cli |
| `casegen` | postproc, web, cli |
| `runtime` | every other context (stdlib only — it runs standalone on the cluster) |
| `web` | cli |

Relative imports are resolved and checked too, and a test fails if a rule names
a context that does not exist (the rules once named a phantom `writers` context,
which left `casegen` unprotected).

Practical consequences:

- **Generation never imports measurement and vice versa.** `meshing`/`casegen`
  derive and write; `postproc` only reads files OpenFOAM produced. Anything
  both need goes in `core`.
- `config.py` sits under everything (`core.caseconfig` imports it). It imports
  `meshing.quality` / `meshing.presets` for the limit and preset tables **on
  purpose**: those files are their single source of truth and are pure data.
  This is safe only while they (and `meshing/__init__.py`) import nothing from
  `rapidfoam`, so loading `config` never pulls in meshing logic or forms a
  cycle. `test_config_reaches_meshing_only_through_leaf_tables` enforces both
  that and that `config` reaches nothing else in `meshing`. Keep new tables
  there dependency-free rather than moving them.
- `core/foam.py` (OpenFOAM dictionary helpers) and `core/hostlist.py` (SLURM
  node lists) are in `core/` because several contexts share them — the rule
  above, not an oversight.
- The `KNOWN_DEBT` / `CONTEXT_DEBT` allow-lists are currently **empty** — keep
  them that way; fix the dependency instead of adding an exception.

### 3.2 Generation data flow

`casegen.builder.build_case()` is the single generation pipeline used by the
CLI, the Studio and external drivers (`build_case_from_dict`, the benchmarks):

1. **Load** — `effective_config(raw)` = `DEFAULT_CONFIG` ⊕ top-level user keys
   ⊕ `overrides` block. Keys starting with `_` are comments and are dropped.
2. **Validate** — `config.validate(cfg, project_dir)` → `(errors, warnings)`.
   Errors abort with `CaseGenerationError` (no `sys.exit` inside the library).
3. **Resolve STLs** — `find_stl` (case-insensitive extension) under `stl/`, or
   explicit `stl_paths`. The STL stem becomes the OpenFOAM patch name.
4. **Faces** — `core.faces.face_assignments` maps the 6 box faces to
   inlet/outlet/ground/farField/symmetry (explicit `domain_faces` wins,
   otherwise derived from flow/up axes).
5. **Analyse geometry** — one streaming pass per STL. With `mesh_params.auto_size` or
   `auto_feature_angle` (`meshing.plan.needs_stl_statistics`) the full analysis
   (`stl_analyze_full`: bbox, triangle count, `EdgeStats`, `FeatureAngleStats`, O(1) memory);
   otherwise only bbox and triangle count (`stl_info`), which nothing else reads, for the same case
   (DrivAer benchmark dry run 60 s → 14 s).
6. **Domain** — `meshing.domain.compute_domain_box`: wall distances are
   `DOMAIN_PADDING_FACTORS` (4 L up, 8 L down, 4 W lateral, 4 H top; the same
   for every preset) unless `domain.*_factor` is set; extents under 0.1 m count
   as 0.1 m. Opt-in `domain.blockage` then moves the side and top walls out
   (never in) by one equal clearance until frontal area / cross-section is at
   most the target (frontal area rasterised by `geometry/frontal.py`, clipped
   to the domain window; cached in `cases/.cache/frontal_area.json`). Ground,
   symmetry and free-air handling as before.
7. **Preset** — `meshing.presets.apply_fidelity_preset(cfg, is_set)` fills only
   fields the user did not set (`config.user_set` checks top level *and*
   `overrides`).
8. **Plan** — `meshing.plan.build_mesh_plan(...)` runs on a deep copy:
   `compute_mesh_params` → per-surface auto-size → `mesh_regions` overrides →
   `resolve_layers`. Returns an immutable `MeshPlan`.
9. **Apply** — `apply_plan_to_cfg` writes the plan back into `cfg`
   (compatibility shim — writers and `case_config.json` still read `cfg`).
10. **Write** — mesh dicts via `meshing.pipeline.emit_mesh_files`, then
    `casegen` writers: controlDict, fvSchemes, fvSolution, decomposeParDict,
    constant/, 0/ fields, scripts. `0/` is copied to `0.orig`.
11. **Snapshot** — the fully derived config is saved as
    `cases/<name>/case_config.json`. **Post-processing reads this snapshot,
    not the user's config.**

Dry run (`-n`) stops after step 9 and prints the derived values.

### 3.3 Measurement data flow

`postproc` modules parse what the run scripts leave behind; nothing there
runs OpenFOAM:

| Input file | Parser | Output |
| --- | --- | --- |
| `postProcessing/forces*/…/force.dat`, `moment.dat`, `coefficient.dat` | `forces.py` | force/coeff histories, per-part build-up, `check_convergence` |
| `postProcessing/solverInfo/…/solverInfo.dat` | `residuals.py` | residuals |
| `postProcessing/yPlus/…/yPlus.dat` | `yplus.py` | per-patch y+ vs target |
| `postProcessing/fieldMinMax/…/fieldMinMax.dat` | `fielddata.py` | max y+ value + location |
| `log.checkMesh*`, `log.snappyHexMesh*` | `checkmesh.py` | metrics, layer table, tiered verdict |
| `meshDiagnostics/first_layer.json` (else `meshDiagnostics/*/nSurfaceLayers`) | `layerfields.py` | first-layer coverage |
| `log.surfaceCheck*` | `surfacecheck.py` | surface-integrity verdict |
| `monitor_status.json` / `log.convergenceMonitor` | `summary.py` | converged / diverged outcome |

`postproc.summary.evaluate_case(case_dir)` aggregates all of it into one
JSON-serialisable dict (`read_forces.py --json`, the benchmark runner,
optimisation drivers).

**All config reads go through `core.caseconfig.read_case_config`.** It prefers
`<case>/case_config.json` over an explicit path, always applies `overrides`,
and only falls back to `./case_config.json` when neither a case dir nor a path
was given. Use its extractors (`axis_config`, `has_symmetry`, `yplus_target`,
`mesh_targets`, `verdict_bands`, `surface_policy`, …) instead of reading raw
JSON.

### 3.4 Run pipeline (generated `Allrun.parallel`)

`surfaceCheck` (report-only unless `surface_check.enforce`) →
`surfaceFeatureExtract` → `blockMesh` → `decomposePar` →
`snappyHexMesh` (pass 1) → `snappyHexMesh -dict system/snappyHexMeshDict_layering`
(pass 2, only if `layers.two_pass`) → `checkMesh` → copy `nSurfaceLayers` etc.
into `meshDiagnostics/` and summarise them into `meshDiagnostics/first_layer.json`
(`layer_summary.py`) → `reconstructParMesh` → `renumberMesh` →
`decomposePar` → `potentialFoam` → background `convergence_monitor.py` →
`simpleFoam` → exit 2 if the monitor recorded divergence
(`monitor.fail_on_divergence`) → `reconstructPar` (`solver.reconstruct`).

`Allrun` (serial), `Allclean` and `run.sh` (SLURM) are generated by
`casegen/scripts.py`. The exact text is pinned by golden files (§6).

---

## 4. Key modules and their contracts

### 4.1 `config.py`

- `DEFAULT_CONFIG` is the **single source of every default**. A new setting
  needs: a default here, validation in `validate()`, a consumer, a test, and
  usually a README row + a commented entry in `configs/config.json` (keep its
  `stl_files` empty: the Studio loads this file first).
- `STL_DIR = "stl"`, `CASE_DIR = "cases"` are fixed, not configurable; the web
  layer relies on them for path-traversal checks.
- `validate()` checks container types first, then ranges. Expert sections are
  validated even though the example config does not show them.

### 4.2 `meshing/`

| Module | Role |
| --- | --- |
| `presets.py` | `FIDELITY_PRESETS` (`fast` / `standard` / `fine`) + `apply_fidelity_preset` — the *only* preset application, shared by CLI and Studio preview |
| `domain.py` | domain box; `DOMAIN_PADDING_FACTORS`; opt-in blockage sizing (`blockage_clearance`, `_apply_blockage`); `GROUND_EMBED` (wake boxes reach 1 cm below the ground on purpose); ground vs free-air detection (from `"ground"` face presence in `face_assignments`) |
| `params.py` | `compute_mesh_params`: base cell = longest extent / `cells_per_length`, distance shells, wake boxes, gap refinement, grading |
| `sizing.py` | opt-in feature-based auto-size, feature-angle derivation, per-surface levels, `apply_mesh_regions` |
| `grading.py` | opt-in background grading (`mesh_params.grading`): `"auto"` grades from the ground/symmetry planes outward (`simpleGrading`); `"core"` keeps cubic cells over `refined_extent` + `CORE_PADDING_CELLS` (4) and grades outward on every axis (multi-grading); both off by default |
| `ground_gap.py` | opt-in `groundGapBox` (`mesh_params.ground_gap`): ground to the named parts' underside, found by vertical rays over a footprint grid; skipped when the gap / flow length ≥ `max_gap_ratio` |
| `layers.py` | y+ target → absolute first-layer height (flat-plate `u_tau`), clamp to `maxFaceThicknessRatio × finest layered cell`, optional `y_plus_fit`, optional `max_stack_m` stack cap, ground-layer policy |
| `quality.py` | `QUALITY_LIMITS` (main gate), `RELAXED_LIMITS`, `LAYERING_LIMITS` — **single tuning source** for snappy `meshQualityControls` |
| `plan.py` | `MeshPlan` / `LayerSpec` seam between derivation and emission |
| `context.py` | `MeshContext`: names/patches/axes the writers need, so writers don't index raw `cfg` |
| `writers/` | `block_mesh.py`, `snappy.py` (also writes the layering dict), `feature_extract.py`, `split_ground.py` (`topoSetDict`/`createPatchDict` for `flow.belt` / `flow.ground_no_slip_start`; writes nothing when neither is set) |
| `pipeline.py` | `emit_mesh_files` — the single entry point that runs all mesh writers |

Known transitional state: `compute_mesh_params` and `resolve_layers` still
mutate the `cfg` they receive; `build_mesh_plan` protects callers by running
them on a deep copy. Writers still accept the plan plus `cfg` via
`apply_plan_to_cfg`. New code should go through `build_mesh_plan`.

### 4.3 `casegen/`

`builder.py` (pipeline), `solver.py` (controlDict with force/forceCoeffs/
per-part `forces_<stem>`/yPlus/fieldMinMax/wallShearStress function objects,
fvSchemes, fvSolution, decomposeParDict), `fields.py` (0/ BCs, wall functions,
ground modes), `constants.py`, `scripts.py` (shell scripts; E501 is ignored
here because the shell text is emitted verbatim).

### 4.4 `runtime/`

Files that run **outside** this package, on the cluster:

- `convergence_monitor.py` is the canonical monitor kernel. It is copied into
  every case (with a generated constants header) and imported by
  `postproc/convergence_monitor.py` for the local CLI. **It must stay
  dependency-free, annotation-free and Python 3.6-compatible.** A parity test
  pins the generated copy to the kernel.
- `layer_summary.py` is the canonical first-layer coverage kernel (layer-field
  parser + domain-patch rule). It is copied verbatim into every case and run
  after meshing to write `meshDiagnostics/first_layer.json`; `postproc.layerfields`
  and `postproc.patchsets` import it. Same constraints as the monitor
  (Python 3.6, stdlib, no annotations), pinned by tests.
- `remote_cases.py` is uploaded and executed over SSH to inventory remote
  cases; it prints JSON between `__CASE_JSON_START__` / `__CASE_JSON_END__`.

### 4.5 `web/`

- `app.py` — `create_app()` mounts the routers and serves `static/` at `/`.
  CORS is restricted to localhost; the server binds `127.0.0.1` by default.
  Starting a second instance reuses the running one unless `--restart`.
  Text responses (front end, JSON, CSV ≥ 1 KiB) are gzipped; the STL routes
  (`/api/stl/file/`, `/api/stl/case/`) are not. Static files carry
  `Cache-Control: no-cache` because the script URLs have no version — the
  browser revalidates every load (304 when unchanged), so an updated Studio
  never runs a stale `app.js`.
- `routers/` — `app_meta` (desktop version/runtime info, Velopack/GitHub update status & install),
  `config` (schema defaults, templates), `stl` (list/upload),
  `case` (domain-box preview, generate-and-submit, refinement study,
  submit/cancel/download), `cases` (list/delete with own-workspace and running-job guards),
  `cluster` (SSH connect, auto-connect, 1-click Ed25519 key setup, member workspace switcher,
  cluster profile defaults, `POST /api/cluster/resources`), `telemetry` (forces, residuals, solver,
  mesh, surface, grid, logs, trust, export).
- `services/` — FastAPI-free helpers (geometry preview, telemetry parsing,
  download worker, `slurm`, `updater`). Put logic here, keep routers thin.
- `desktop.py` + `packaging/` — standalone zero-terminal launcher (`pywebview` on Windows/macOS,
  Chromium `--app=` / browser fallback on Linux), frozen writable workspace (`Documents/RapidFOAM`
  on Windows, `~/RapidFOAM` on Linux/macOS), PyInstaller `--onedir` spec (`rapidfoam_studio.spec`
  with Windows `VSVersionInfo`), and Velopack builder (`build_desktop.py`, `--packAuthors`,
  binary delta `.nupkg` patches via `.github/workflows/release.yml`). `services/updater.py` uses
  explicit `velopack.HttpSource(VELOPACK_FEED_URL)` for background downloads and defers
  `wait_exit_then_apply_updates(..., restart=False)` strictly to `desktop.py`'s normal-exit
  `finally` block so it never races with `apply_updates_and_restart`.
- `services/slurm.py` — the Cluster & jobs resource picture. Pure parsers:
  the router runs `overview_command` (one SSH round trip: running and pending
  jobs, QoS limits, partition nodes, per-node allocation) and passes the text
  to `parse_overview`, which returns per-job cores/memory/node, a plain-words
  reason for each pending job, the user's share of the QoS limit, and free
  cores **and free memory** per usable node. `case_request` resolves the
  active config's SLURM request the same way generation would (preset
  included), to say whether the case fits now and where; with
  `slurm.nodelist` set, only the pinned node is judged. `node_speeds` measures
  each node's solver cost from the `Host`/`ExecutionTime` lines of downloaded
  `log.simpleFoam` files (nodes with < 3 runs are left out).
- `state.py` — process-wide state: the `ClusterSSHClient` singleton,
  `PROJECT_ROOT = Path.cwd()`, `CASE_NAME_REGEX`, `JOB_ID_REGEX`,
  `ALLOWED_LOG_TYPES`, download-progress registry. Saved cluster credentials
  live in `~/.rapidfoam_cluster.json` (owner-only); on Windows the password is
  DPAPI-encrypted under `password_dpapi` (no plain `password` key), a format
  RapidWing's Studio also reads. A legacy plain `password` is still read and
  re-encrypted on the next save.
- `ssh_client.py` — Paramiko wrapper; every method is serialised by a lock
  (Paramiko is not thread-safe). SLURM submit / graceful cancel
  (`stopAt writeNow`, then wait) / atomic directory download / zero-code direct case upload
  (`upload_case_directory()` with SHA-256 STL caching in `<workspace>/stl/` and atomic temp-file
  `mv -f` + hardlinks into `constant/triSurface/`, requiring no RapidFOAM checkout on the cluster) /
  per-device Ed25519 key setup (`setup_device_key()`). Downloads use
  `env GZIP=-1 tar -czf` — gzip level 1 halves the transfer, and the cluster's
  tar 1.26 cannot take `--use-compress-program` options. All Windows `subprocess` calls (`icacls`,
  `netstat`, `taskkill`) must pass `CREATE_NO_WINDOW`. Because of the lock,
  any SSH call blocks every other SSH call; keep them short.
- `static/js/` — plain browser scripts, no bundler: `app.js` (main
  controller `CFDApp`, themed `showConfirmDialog()` — never raw browser `confirm()`/`alert()`),
  `viewer.js` (`STLViewer`, Three.js r128),
  `charts.js` (Chart.js), `telemetry2d.js`, `telemetry3d.js`. Classes attach
  to `window`.

**Web security invariants:** validate every `case_name` with
`CASE_NAME_REGEX`, every job id with `JOB_ID_REGEX`, and every SLURM/profile field with
`config.validate_slurm_fields()` before touching disk or generating scripts; only serve logs in
`ALLOWED_LOG_TYPES`; quote remote paths with `shlex.quote`; keep `_LocalSecurityMiddleware`
(rejecting non-local `Host`, cross-origin/cross-site mutating requests, and unauthenticated desktop
`/api/*` requests via per-launch `HttpOnly; SameSite=Strict` cookie / `X-RapidFOAM-Token` header);
keep Three.js/Chart.js bundled in `static/vendor/` (zero third-party CDN scripts); use SSH TOFU
host-key pinning (`~/.ssh/known_hosts`, never `AutoAddPolicy`) and never persist plaintext passwords
on any OS (Windows DPAPI only); never widen CORS or the default bind host.

**Keep blocking work off the event loop.** The Studio is one async process:
an SSH call, a file parse, `shutil.rmtree`, an STL read or `icacls` run inside
an `async def` route stalls every other request. Wrap them in
`await asyncio.to_thread(...)` (independent checks can run concurrently, as
`/api/telemetry/trust` does). `tests/test_web_stall_guardrails.py` spies on
`asyncio.to_thread` to pin each known case — add one when you add a blocking
route. Related: log tails read backwards in 64 KiB blocks rather than the
whole file, and the front end debounces config edits into one 250 ms
domain-box request and shares concurrent STL loads.

**The domain-box preview is the mesh plan.** `/api/geometry/domain-box` builds the same
`build_mesh_plan` as generation (`web/services/geometry.preview_plan`, once per request) and returns
its refinement boxes (`regions_preview`) next to the layer and per-surface readouts, so the viewer
cannot disagree with the mesh. The ground-gap parts read the cached display copy (`preview_stl_path`)
instead of a large STL; generation always reads the full files. The frontal area does not: the Studio
measures the full STLs with `cached_frontal_area` and generation's cache (`frontal_area_cache_file`:
`cases/.cache/frontal_area.json`), with the window from the server's exact bounds, so a blockage target
gives exactly the walls generation will, and each STL version is measured once for both. Without a target
an area not yet cached is measured in a background thread (`preview_frontal_area(wait=False)`, one per
input set) and the reply says `domain_blockage.pending`; the Studio asks again every 1.5 s
(`_scheduleBlockageRecheck`). `frontal_area` fills each triangle by column strips (`_fill_triangle`), the
same pixels as the per-pixel test (`StripRasterTest` keeps that test as the reference): a 30 MB car with
large triangles takes 1.7 s instead of 11 s. The preview reads the full STLs only when `mesh_params.auto_size` or
`auto_feature_angle` needs their edge or angle statistics (`meshing.plan.needs_stl_statistics`, the rule
generation uses too); otherwise it takes
the exact bounds from the library cache (`routers/stl._stl_info_cached`, kept on disk). A large upload
asks for the domain as soon as the file is saved, before its display copy is drawn.

**Studio geometry and domain panel (2026-12-15).** STLs over 40 MB get a vertex-clustered display copy
(`routers/stl._display_preview`, cached in the temp folder) for drawing; areas are measured on the full
files (above). The viewer draws the plan's refinement boxes (`viewer.updateRefinementRegions`, labels sized in
screen pixels, clamped 9–14 px); the Refinement boxes panel edits `mesh_params.extra_refinement_regions`
and the ground-gap override (auto/on/off, level, parts). The domain dropdown is Auto / Auto + blockage
target / Custom coordinates (`updateDomainModeUI`; option labels from the factors in use,
`updateAutoDomainLabel`). A config with an empty `stl_files` stays empty, and with no STL and no explicit
`domain_box` the viewer draws no domain (the server would size one around a stand-in car).

---

## 5. Domain conventions and gotchas

- **Axes.** Default FSAE frame: flow `-z`, drag axis `-z`, downforce axis
  `-y` (so up is `+y`), lateral `x`. Everything is derived from
  `flow.direction` and `outputs.downforce_axis` via `core.axes`; never
  hard-code an axis index.
- **`read_case_config` drops `_`-prefixed keys.** It runs the snapshot
  through `effective_config`, whose defaults merge strips comment keys at
  every level, including `layers._resolved` (the generator's record of the
  y+ target, the built y+ and whether the first layer was clamped). Read that
  record with `caseconfig.layer_resolution_from_case`.
- **The first layer can be clamped.** `meshing/layers.py` caps it at
  `maxFaceThicknessRatio` × the finest layered surface cell, so a y+ target
  can be silently unreachable (`_resolved.clamped`; the CLI warns). Studies
  should report the built y+, not the target.
- **Symmetry.** `has_symmetry` mirrors the generator: an explicit
  `domain_faces` decides (a symmetry face means half model), and
  `symmetry_plane` alone never does (the Studio always writes it). With no
  `domain_faces` the generator always puts the symmetry patch on the
  lateral-min face, so such a config *is* a half model. Half-model forces are
  reported ×2 as full-car values.
- **Telemetry source.** A case that exists locally is read from local files
  even while connected (no SSH on every poll). The exception is a local case
  the Studio submitted to the cluster: the submit writes
  `<case>/.cluster_run.json`, and while the local copy has no solver output
  (`postProcessing/` or `log.simpleFoam`) telemetry reads the cluster
  (`web/services/telemetry.should_read_remote`). Regenerating the case locally
  from the Studio removes the marker.
- **Ground modes.** `flow.ground_mode` (default `moving`) controls only the
  boundary condition on any `"ground"` face: `moving` (road), `fixed` (no-slip
  tunnel floor — Ahmed and Windsor), or `slip` (frictionless floor; written as
  `type patch` in `blockMeshDict` so `wallDist`/`yPlus` ignore it, skipping
  ground prism layers and ground-side auto-grading). Floor vs free-air domain
  sizing is governed by `domain_faces`: a `"ground"` face snaps to the lowest
  STL / `ground_clearance` / `ground_plane`, while setting that face to
  `farField` opens free-air bottom padding (`bottom_factor`). When
  `domain_faces` is omitted, `face_assignments` defaults the `-up` face to
  `farField` under `slip`. Legacy `flow.ground` booleans on old
  `case_config.json` files are read-only mapped (`true` → `moving`,
  `false` → `slip`) on load.
- **Ground splits.** `flow.ground_no_slip_start` (upstream slip) and `flow.belt`
  (partial-width moving belt, `<ground>_belt`) are applied after meshing by
  `topoSet` + `createPatch` (`meshing/writers/split_ground.py`); upstream comes
  first, and validation keeps the belt downstream of it.
- **Wheels** (opt-in `wheels` section; pure math in `core/wheels.py`, STL slicing in
  `geometry/contact.py`, orchestration in `casegen/wheels.py`). Rotating parts
  get `rotatingWallVelocity` blocks in `0/U` (a literal patch name overrides the
  body regex) from the derived `cfg["wheel_motion"]`. Contact plinths are
  generated STLs named `<ground>_plinth_<stem>` that are meshed (they are added
  to `MeshContext.stl_names` from `cfg["contact_plinths"]`) but are **not** in
  `cfg["stl_names"]`, so they are not car parts: no forces, ground BCs, and the
  `ground` prefix makes post-processing treat them as floor.
- **`p` is kinematic** (m²/s²); multiply by ρ for Pa.
- **y+ sizing is an estimate.** The flat-plate `u_tau` is typically 30–40 % off
  on a real car; the realised `yPlus` output is authoritative.
- **Two-pass meshing.** The final mesh is bounded by the *layering* gate
  (`mesh_quality.layering_relaxed`), so `checkmesh` judges a two-pass case
  against that gate, not the stricter main gate.
- **Layer coverage tiers:** ≥ 90 % healthy, 50–90 % partial (normal on
  complex geometry), < 50 % dropout.
- **Mesh verdict = worst graded metric, plus hard failures.** Concave cells are
  graded as a *fraction* of cells (default good ≤ 3 %, caution ≤ 10 %)
  because snappy's 2:1 refinement transitions always create some. A
  "Failed N mesh checks" count only forces *Bad* when it is not explained by
  graded metrics (concave cells, small determinant / interpolation weight /
  volume ratio, highly skew faces — `_GRADED_CHECK_THRESHOLDS` in
  `postproc/checkmesh.py`); a listed face-pyramid, decomposition-tet or
  non-orthogonality error always does. Calibration data: 48 real cluster
  meshes (3-element wing, ~4.1 M cells) all had 2.2–2.5 % concave cells and a
  near-zero min determinant in 11–92 cells, so a typical real mesh is
  *Marginal*, not *Good*. `postproc.summary`'s `usable` flag is a separate, coarser
  "is this mesh solvable at all" check.
- **`maxGlobalCells` is a stop, not a budget.** When snappyHexMesh reaches it,
  it stops marking cells partway through refinement (and can still overshoot:
  the stage 1 `fine` meshes reached 32–105 M against a 32 M cap). The mesh is then
  not the one the settings describe, so `checkmesh.read_refinement_cap` flags it
  and `mesh_fatal_issues` makes the run not usable ("mesh truncated"). Size a
  preset so the cap is never reached.
- **Defaults policy:** heuristics that change the mesh (`auto_size`,
  `auto_feature_angle`, `grading`, `y_plus_fit`) are **off by default** so the
  mesh is predictable; `auto_gap`, `two_pass` and `fail_on_divergence` are on.
  Turning a heuristic on by default is a deliberate, tested decision.
- **SLURM node lists.** `slurm.exclude` and `slurm.nodelist` take a string or
  a list in SLURM host-list syntax (`cpu-a-[01-02,05]`), expanded by
  `core.hostlist.expand_hostlist`. `nodelist` (unset by default) pins the job:
  SLURM must use *every* listed node, so validation rejects a list longer
  than `slurm.nodes` (the job would never start) and any node also in
  `exclude`.
- **"Free memory" on a node** in the Studio means memory SLURM has not
  allocated (`RealMemory − AllocMem`), not the OS's free memory. A node can
  have idle cores and still not fit a job's memory request.
- **STL** must be in metres. ASCII and binary are both read (`_iter_binary_facets` in `geometry/stl.py`
  is the pure-Python binary reader; `iter_triangles` in `preview.py` uses it; when NumPy is installed,
  `_iter_binary_vert_chunks_np` accelerates binary `stl_info`, `write_preview_stl`, and pixel-exact
  `frontal_mask` in bounded chunks with automatic fallback to pure Python so core stays zero-dependency).
  A binary file has no solid name: its name is the file stem, so one binary file is one part. `copy_stl`
  keeps binary inputs binary in `constant/triSurface/` (5× smaller and streamed verbatim), replacing only
  the 80-byte header with a non-`solid` label (`RapidFOAM binary STL (<name>)`) because SolidWorks-style
  `solid ...` headers make OpenFOAM v2606's `STLReader` misdetect the file as ASCII and segfault; verified
  end-to-end on OpenFOAM v2606 (`snappyHexMesh` names patches `<stem>`, `forces_<stem>` and layers match;
  `tests/test_binary_stl.py`). ASCII inputs stay ASCII.
- **OpenFOAM version** is hard-coded as v2606 in `core/foam.py` headers and
  the default `slurm.openfoam_source`.

---

## 6. Testing

| Suite | Command | Notes |
| --- | --- | --- |
| Python | `python -m unittest discover -s tests` | ~1,153 tests, a few seconds. Use the project `.venv` — the web tests fail to import without fastapi. Shell-script tests skip on Windows ("Requires Linux bash"); a plot test skips without matplotlib |
| Coverage (CI gate) | `coverage run -m unittest discover tests && coverage report --fail-under=65` | |
| Lint (CI gate) | `ruff check src tests` | rules E, W, F, I, B; line length 120; target py39 |
| Types (informational) | `mypy` | `core`, `meshing`, `casegen` only; not blocking |
| Front end | `npm ci && npm test` | Node ≥ 18; 182 JSDOM tests loading real `static/js` files via `tests/js/harness.mjs` |

CI (`.github/workflows/ci.yml`), on pushes and PRs to `main` (and `.github/workflows/release.yml` on `v*` tags):
one Linux / Python 3.12 job runs lint, mypy, the coverage gate and the
package build (with the `plot` extra); the Ubuntu + Windows × Python 3.9–3.14
matrix installs only `.[web]` and runs the tests; a separate Node 20 job runs
the front-end tests. pip and npm downloads are cached, and a new push to a PR
cancels its older run.

Tests to know about:

- **Golden snapshots** (`tests/golden/`, `test_casegen_golden.py`) pin the
  exact generated `blockMeshDict`, `snappyHexMeshDict`,
  `surfaceFeatureExtractDict`, `Allrun.parallel`, `run.sh` and
  `case_config.json`. A golden diff is a *behaviour change decision*: if it
  is intended, run `python tests/golden/regenerate.py`, review
  `git diff tests/golden`, and commit the snapshots with the change.
- **Architecture** (`test_architecture.py`) — §3.1.
- **Preview ≡ generation** (`test_mesh_preview_equivalence.py`) — the Studio
  layer preview must match what `build_case` generates.
- **Studio config sync** (`test_studio_config_sync.py`) — symmetry and preset
  values agree across Studio and post-processing.
- **Regressions** (`test_regressions.py`) — pinned past bugs; add one per fix.
- **Stall guardrails** (`test_web_stall_guardrails.py`) — blocking work in
  Studio routes runs in `asyncio.to_thread` (§4.5).
- **SLURM resources** (`test_web_slurm.py`) — overview parsing, pending
  reasons, free cores/memory, `case_request`, node speeds and the
  `/api/cluster/resources` endpoint, on sample SLURM output (no cluster needed).
- **HTTP behaviour** (`test_web_http.py`) — gzip and `Cache-Control` headers.
- **Optimisation hooks** (`test_optimization_hooks.py`) — `build_case` with
  external `stl_paths` / custom `case_dir`, `evaluate_case`, monitor status,
  ground modes, `max_stack_m`.
- **Benchmarks** (`test_benchmarks.py`) — dry checks only: STLs watertight,
  `reference.json` schema, cases generate, scoring works. Real solves run on
  HPC and are recorded with `run_benchmark.py evaluate … --record`.

Tests import from `src/` by inserting it on `sys.path`; no install is needed
to run them.

---

## 7. Common tasks

**Add a config option**
1. Default in `DEFAULT_CONFIG`; validation in `validate()`.
2. Consume it in the right layer (derivation in `meshing`, file text in
   `casegen`/`meshing/writers`, reading in `postproc` via `core.caseconfig`).
3. If the Studio should expose it: form control in `static/index.html` +
   `app.js`, and a JSDOM test.
4. Tests; regenerate goldens only if output changed on purpose.
5. README config table, commented example in `configs/config.json`,
   CHANGELOG `[Unreleased]`.

**Change a preset or quality limit** — edit `meshing/presets.py` or
`meshing/quality.py` only (single sources). Expect golden diffs. Back
changes with a measured case; the comments in those files record past A/B
evidence.

**Add a telemetry metric** — parser in `postproc/` (pure, file-in/dict-out),
summarise in `web/services/telemetry.py`, expose in
`web/routers/telemetry.py`, render in `app.js`/`charts.js`; tests on both
sides.

**Add a benchmark** — new `benchmarks/<name>/` with `config.json` and
`reference.json` (cite sources; tolerance fixed before the first run), the
geometry (an analytic STL generator, or a dataset STL kept out of git when its
licence requires), then `run_benchmark.py generate`, solve on HPC,
`evaluate --record`, and a row in `benchmarks/README.md`. A case with no
experimental data sets `"cost_only": true` (null `cd`/`cl`; it measures cells and
time only, e.g. `ev_car`, `motorbike`). External geometry is rebuilt by the
case's `prepare_geometry.py`, which refuses any file whose SHA-256 differs from
the frozen one. The team EV car is **private**: its STL is never committed or
published (only its hash and measured numbers).

**Run a sensitivity study or preset search** — write
`benchmarks/sensitivity/<study>.json` with its question, decision rule and
thresholds fixed before any run, then `sensitivity.py plan|generate|evaluate
<study> [--record]` (generation of large studies on the cluster, with
`--cases-root`). Keep a dated log in `sensitivity/notes/<study>.md`; the
rules are in `benchmarks/README.md` §9–10. Search studies give each case a
role: `tuning`, `heldback`, `budget` (gates cost) or `reference` (reported,
never a gate). `discover_studies()` also finds `sensitivity/archive/*.json`
(a current study of the same name wins); `--record` writes next to the spec.
The active mesh-setting study is `sensitivity/notes/mesh_setting_from_zero.md` (revision 14,
2026-12-18; pre-registered at tag `mesh-setting-study-from-zero-v14`): Phase 1 step 1 was submitted
2026-12-18, later steps await go-ahead, and its rules must be followed as written; `benchmarks/check_plan.py`
checks plan-artifact consistency.

**Release** — bump `__version__` in `src/rapidfoam/__init__.py` (hatch reads
it), move `[Unreleased]` in CHANGELOG to a dated version.

---

## 8. Glossary

| Term | Meaning |
| --- | --- |
| fidelity / preset | `fast` / `standard` / `fine` bundles of mesh + solver settings |
| `cells_per_length` | base cell = longest STL extent ÷ this |
| surface / edge level | snappy refinement level; cell = base ÷ 2^level |
| two-pass | snap first, then add layers with a separate, relaxed quality gate |
| layering gate | `mesh_quality.layering_relaxed` → `snappyHexMeshDict_layering` |
| first-layer coverage | fraction of wetted faces with ≥ 1 prism layer (`nSurfaceLayers`) |
| `case_config.json` | the effective, fully derived config snapshot saved in each case |
| `overrides` | config block merged last; same as setting the keys at top level |
| auto-stop | monitor writes `stopAt writeNow` once forces are stable |
| divergence guard | monitor stops the solve when a force exceeds 50 × its rolling median |
| grid study | three cases differing only in `cells_per_length` (`--grid-refine`, `--grid`) |
| in-band | first wall cell within 1.5 × its target height either way (`benchmarks/cfmesh/wall_cells.py`) |
| built y+ | the y+ the generator actually requested after any clamp (`layers._resolved.y_plus_effective`) |
| mesh screen | sensitivity study that stops after one solver iteration and judges the mesh only |
