# Changelog

All notable changes to RapidFOAM will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [1.12.2] - 2026-12-22

### Fixed
- Studio telemetry on a slow connection: a cluster read that takes longer than 12 s goes on in the background
  instead of starting again from zero, so the case loads in the end. SSH traffic is compressed (about a
  quarter of the bytes).
- Studio: when the cluster cannot be read, the telemetry page says so and keeps the last data on screen. It
  showed "no data" with a hint to check the path, and the trust card could call a good case "Not usable".
- Studio: switching cases clears the surface report, per-part forces and run summary of the previous case.

## [1.12.1] - 2026-12-22

### Added
- Product mesh-tuning batch tooling and record: `benchmarks/sensitivity/product/` (batch
  generators and submission helpers for the 2026-12-20 auto-gap, layer-screen, follow-up,
  held-back validation, force validation and round-2 tuning runs) and the dated note
  `benchmarks/sensitivity/notes/product_mesh_tuning_2026-12-20.md`.
- Relaxed rev-15 empirical roadmap (`benchmarks/sensitivity/notes/relaxed_rev15_roadmap.md`) and
  Stage 1 batch tooling (`benchmarks/sensitivity/product/product_step7_batch.py`,
  `submit_product_batch.py`, and `tests/test_product_step7_batch.py`) for Step 7 (schemes × wall
  function, 20 solves) and Step 8 (broad robustness, 6 solves per arm), plus a `decayControl` test.

### Fixed
- Studio: a second update check within 10 minutes no longer hangs (and with it later update calls).
- Studio: cases that exist only on the cluster use their own reference values, STL list and vehicle
  data in the forces panel instead of the defaults.
- `flow.belt`: the belt patch is a `wall`; as a plain `patch` the solver stopped on its wall functions.
- `parallel.method` `hierarchical` and `simple` write the divisions per axis that `decomposePar` requires.
- Regenerating a case, or uploading it again to the cluster, removes the layering dictionary and STLs it
  no longer uses. Before, two-pass meshing kept running after `layers.two_pass` was turned off.
- `read_forces.py <case> --grid` finds the study written by `setup_case.py --grid-refine`, by study name,
  variant name or newest case.
- `setup_case.py --grid-refine` uses the config's `grid_study` levels, co-refinement and SLURM settings.
- SLURM fields and case names with a line break before or after the value are rejected; they could add
  lines to `run.sh`.
- `slurm` `qos`, `partition`, `time` and `mem_per_cpu` set to `null`, and `time` set to `"auto"`, use the
  preset or default. They were written to `run.sh` as `None` and `auto`.
- `mesh_params` keys set to `null` mean "not set", as validation already said. Some stopped generation and
  others changed the mesh.
- `ground_plane` no longer sets the domain floor when the bottom face is not a ground.
- The ground-layer clearance check measures to the domain floor. It was 10 mm too large, so ground layers
  (off by default) could stay on under a body touching the road.
- Meshing a case again removes the layer fields of the earlier mesh, which were mixed into the first-layer
  coverage. Coverage also counts body patches written as one uniform value (`run.sh`, `Allrun*` and
  `layer_summary.py` change in newly generated cases).
- A `log.surfaceCheck` that stops before its `End` line is reported as incomplete (verdict "Unknown", not
  usable) instead of "Good".
- Studio cluster case list: restarted runs drop the rows they re-ran, forces still in `processor*/` are
  found, and `monitor.rule: "blocks"` is followed.
- Studio residual plot: restarted cluster runs no longer keep the abandoned iterations.
- Studio "fits now": takes `slurm.nodes` and `slurm.exclusive` into account.
- Studio layer preview: uses the per-surface levels of `mesh_params.auto_size`, as generation does.
- Studio: an apostrophe in the remote repository path no longer breaks reading cluster results.
- `setup_case.py --grid-refine` validates the config first (so the STLs must be present), as normal
  generation does. A `case_name` with a path could write files outside `configs/`.
- `read_forces.py` and its case comparison judge convergence by each case's `monitor` settings, and name the
  averaging window used.
- The older `vehicle.front_pct` key is read again.
- `domain.bottom_factor` also applies when the ground is on the positive side.
- `field_outputs.inlet_probe`: without `symmetry_plane`, a half model's probe is on the symmetry face instead
  of the middle of the half body.
- Contact-plinth layers are capped at `layers.n_layers`, like the ground's.
- The generation report names `layers.max_stack_m` when that is what limits the first layer.
- A patch configured with 0 layers is not reported as boundary-layer dropout, and a `nan` average y+ is not
  reported as target met.
- Studio: the run recipe shows the base cell and the measured blockage; epsilon and nuTilda residuals keep
  their names; a renamed symmetry patch on the positive side shows the right half; the domain preview follows
  `overrides.domain_box`; per-surface levels are previewed from the size of all STLs together.
- Studio: pending jobs show their core count on older SLURM, and downloaded run scripts stay executable on
  Linux and macOS.

## [1.12.0] - 2026-12-20

### Added
- Benchmarks `ev_car` (the team's EV half car, private geometry pinned by SHA-256, cost-only budget
  case) and `motorbike` (OpenFOAM v2606 tutorial `motorBike`, converted from its OBJ, cost-only
  published reference). Both have `"cost_only": true` references (no experimental data).
- `benchmarks/sensitivity.py`: a `reference` search role, reported but never a gate.
- Phase 1 preset-study tooling: `benchmarks/phase1.py` (case generator/manifest/evaluator for smoke,
  steps 1–10, rotating-wheel stand-in), frozen 256-run resolution-V step-3 design
  (`sensitivity/spaces/phase1_step3_design.json`), thin-stack `r` boundary candidate artifact,
  and a rebuilt repeatability design on Ahmed 25° + EV (five repeats, tuning-group noise repeats,
  whole-node timing runs on both node types).
- `preset_space.py`: `fixed.max_face_thickness_ratio`, `fixed.bulk_level_offset`, added search
  dimensions with dotted config keys, `resolution-v`/`r-candidates`/`cap-check` CLI, pool default
  256; `sensitivity.mesh_metrics` now reports `thickness_built`, `skew_faces_gt4`, `wetted_faces`,
  `skew_faces_per_10k`; `postproc.yplus` reports per-patch and total `above_100_fraction` from
  per-patch `yPlusSurfaces` files; `postproc.checkmesh` parses skewness counts, snappy completion/
  illegal faces and iteration numbers; `monitor.tau_cap` with cap-acceptance/iterative-uncertainty
  reporting; `mesh_params.near_wake_start_factor`, `wake_padding_scale`, `auto_gap_extra_level`.
- Unit tests for all of the above (`tests/test_phase1.py`, `tests/test_phase1_tools.py` and
  additions to existing test modules).
- Phase 1 pre-step-1 tooling completion (revision 10): deterministic rule evaluators
  (`benchmarks/phase1_rules.py`: noise/force-noise, plateau, auto_gap, decision table, step-4
  ranking, step-7/8/9 rules), stagnation-line `inletProbe` function object + ASCII reader
  (`postproc/inlet.py`, reported by the Phase 1 evaluator), and `gapLevel` cell-level blow-up
  check (`postproc/gapcheck.py`, reading exported `cellLevel` and cell centres), and structured
  uncertainty/inlet-turbulence fields in every benchmark `reference.json` (with sources or null
  where the source states none).
- Pre-step-1 smoke/pilot results (`sensitivity/spaces/phase1_pilot_results.json`): EV/motorBike
  point A, EV point B re-pick (`surface_size` 0.0018, 14.31 M cells; 0.0016 gave 18.91 M before
  layering), rotating-wheel stand-in (later found to be a half-model bug; full-domain re-run completed, job 339394), four
  layer-setting candidates on Tyrrell/EV, and Windsor layer stacks. Plan revision 9 changed the
  hardest stack to y⁺ 46/12 layers/1.05 (y⁺ 51.8 fails the bar on Windsor). Plan revision 10 applies
  Audit 6 fixes: step-3 manifest applies all 256 factor rows, full-wheel smoke domain, final/
  convergence propagation into steps 6–10, feasibility-preserving mesh-stability refinement, V&V
  20 GCI/k95 conversion, front-confirmation count/cost, complete step-3/4 rules, distinct step-6
  core counts, 96 GB point-B memory floor, README §10 and pilot-record cleanup.

- Phase 1 step 1 results record (`sensitivity/spaces/phase1_step1_results.json`), the record builder
  (`benchmarks/phase1_record.py`) with tests, and a companion results log
  (`sensitivity/notes/mesh_setting_from_zero_results.md`): 168 jobs (164 completed, 4 failed mesh
  outcomes), evaluation summary, anchor bar outcomes, repeat noise S/T, thin-stack r = 0.17
  conservative fallback and early solves. No rule, threshold or reference value changed.
- Phase 1 step 2(a) results record (`sensitivity/spaces/phase1_step2a_results.json`), plateau
  record builder (`benchmarks/phase1_step2_record.py`) with tests, and generated step-2(b) specs
  (`sensitivity/spaces/phase1_step2b_specs.json`): 252/252 jobs completed; gated 95 pass / 136 fail;
  the pre-registered point-A plateau rule selected `nSolveIter` 300 / `nFeatureSnapIter` 20 / snap
  `nRelaxIter` 20 / layer `nRelaxIter` 60 / `nLayerIter` 75. Owner-declared step-2(a) extension
  specs (`sensitivity/spaces/phase1_step2a_extension_specs.json`,
  `phase1.step2a_extension_specs`) added higher levels for the three unsettled counts (72 runs,
  submitted and finished): 72/72 completed, gated 27 pass / 39 fail; combined-level rule still
  unsettled at the new largest levels and recorded final budgets `nSolveIter` 500 /
  `nFeatureSnapIter` 30 / snap `nRelaxIter` 20 / layer `nRelaxIter` 120 / `nLayerIter` 75
  (`sensitivity/spaces/phase1_step2a_extension_results.json`); step-2(b) specs regenerated with
  those budgets and not submitted. No rule, threshold or reference value changed.

### Changed
- Product mesh follow-up evaluated and adopted (owner decision): the 110-case follow-up batch
  (11 decision geometries at current product budgets) completed and was evaluated — 110 present,
  110 gated, 92 pass / 18 fail; baseline 8/11. `fa60_mtr1` (`layers.featureAngle` 60 and
  `layers.min_thickness_ratio` 1.0) selected: 10/11 pass, fixes `zerihan_double_datum_h0395`
  skewness (13.77 → 0 faces per 10k) and `zerihan_double_low_h0395` illegal faces with no pass
  losses (only `tyrrell026_freestream` still fails, 1 illegal face). `config.DEFAULT_CONFIG` and
  the snappy writer fallback updated; golden files regenerated (`case_config.golden.json`,
  `snappyHexMeshDict.golden`). Evaluation report stored at
  `benchmarks/sensitivity/spaces/product_followup_evaluation_2026-12-20.json`.
- Product follow-up validated on held-back geometries (29 mesh-only cases): on the six held-back
  geometries (tyrrell h0224/h0448, wheeled Windsor, NACA 0012, NACA 4412, DrivAer) the baseline
  passed 1/6 vs 4/6 for `fa60_mtr1` (gains on tyrrell h0224/h0448 and NACA 4412, no losses;
  wheeled Windsor and DrivAer still fail as at baseline). The untested combination
  `fa60_mtr1` + `detectExtrusionIsland=false` scored 10/11 on the decision geometries (still 1
  illegal face on `tyrrell026_freestream`; zerihan-low coverage 0.8004, borderline) so it was
  not adopted. Report: `benchmarks/sensitivity/spaces/product_validation_evaluation_2026-12-20.json`.
- Force validation of `fa60_mtr1` vs baseline (6 full solves at point A, fixed 1,600 iterations,
  `ahmed_25deg`, `tyrrell026_ground_h0112`, `zerihan_double_datum_h0395`): all runs completed or
  converged and usable. `fa60_mtr1` lowered Cd on all three (Ahmed 0.3159 → 0.3092,
  Tyrrell 0.07695 → 0.07544, Zerihan 0.2377 → 0.2237) and changed Cl only slightly (Ahmed
  −0.4159 → −0.3838, Tyrrell 1.1328 → 1.1292, Zerihan 1.8275 → 1.7822); baseline Zerihan
  remains the only mesh-bar failure. Report:
  `benchmarks/sensitivity/spaces/product_forces_evaluation_2026-12-20.json`.
- Mesh quality budgets updated from the study data (owner decision): `snap.nSolveIter` 300,
  `snap.nFeatureSnapIter` 20, `snap.nRelaxIter` 20, `layers.nRelaxIter` 15, `layers.nLayerIter` 75.
  `config.DEFAULT_CONFIG` and the `fast`/`standard` presets updated; `fine` already matched. Golden
  files regenerated (`case_config.golden.json`, `snappyHexMeshDict.golden`). Further study
  submissions stopped; existing study artifacts remain as the historical record.
- OpenCode harness cleanup: added repo-local slash commands for `release` and `study`
  (`.opencode/commands/`, un-ignored in `.gitignore`), and slimmed the local standing brief to
  research-integrity rules that point to `AGENTS.md` instead of duplicating it.
- Plan revision 15 (`benchmarks/sensitivity/notes/mesh_setting_from_zero.md`): status updated
  after Phase 1 step-1 submission; corrected the Phase-1 anchor decision wording, distance-shell
  tooling description, repeatability/step-6 status, motorBike solve scope and §12 item 4/5 overlap;
  no rule, threshold or reference value changed from revision 14.
- Synced agent guides, knowledge base and study metadata for the mesh-setting study revision 14
  (`AGENTS.md`, `docs/KNOWLEDGE_BASE.md`, `benchmarks/README.md`, study skill): Phase 1
  step 1 submitted 2026-12-18, plan/artifact checker documented; no code or rule change.
- Migrated the agent setup to OpenCode-native paths: merged all rules into `AGENTS.md`, moved
  committed skills to `.opencode/skills/`, added `.opencode/opencode.jsonc` with owner-approval
  permissions for pushes/tags/releases/SLURM/deletions, and removed `CLAUDE.md` and Claude Code
  config paths. No code, rule, threshold or reference value changed.
- Plan revision 14 (`benchmarks/sensitivity/notes/mesh_setting_from_zero.md`): corrected the last
  stale wording - step-3 agreed candidates now point to the frozen `phase1_step3_design.json`,
  and the repeatability bullet notes the 37-run design is rebuilt and awaits its runs; no rule or
  value changed.
- Plan revision 13 (`benchmarks/sensitivity/notes/mesh_setting_from_zero.md`): rewritten from
  zero with accurate §3 classification (fixed study-wide settings vs Phase-1-tested anchors vs
  Phase-2/3 search settings vs no-effect settings), all stale Phase-0/budget-case/tooling-status
  wording corrected, and all current rules/values preserved. Added `benchmarks/check_plan.py` and
  `tests/test_study_plan.py` to check plan-code/artifact consistency; metadata labels updated.
- Plan revision 12 (`benchmarks/sensitivity/notes/mesh_setting_from_zero.md`): clean rewrite
  containing only current rules and decisions; revision history, draft labels, superseded
  alternatives, old job/diagnostic logs and audit tables removed. Every current rule, threshold,
  value, formula and open item preserved (independent rule-equivalence audit); earlier revisions
  remain archived at tags `preset-from-zero-v10` and `mesh-setting-study-from-zero-v11`. Study
  metadata labels updated to revision 12; no code or generated output changed.
- Plan revision 11 (`benchmarks/sensitivity/notes/mesh_setting_from_zero.md`, renamed from
  `preset_from_zero.md`): the study/document is named a mesh-setting study rather than a preset
  rebuild; the accumulated revision/open-decision log is replaced by a concise current-decisions
  section. No rule, threshold, reference value or run result changed; revision 10 and Audits 1–6
  remain archived at annotated tag `preset-from-zero-v10` (commit `4f2cc3e`). Plan references and
  study metadata updated accordingly.
- Finished sensitivity studies (specs, results, notes) and the cfMesh trial results moved to
  `benchmarks/sensitivity/archive/` and `benchmarks/cfmesh/archive/`; `discover_studies()` still
  finds them by name and `--record` writes next to the spec. The `fast` preset's evidence path now
  points to `sensitivity/archive/results/search_fast_r2.json`.
- Preset rebuild plan (`sensitivity/notes/preset_from_zero.md`): DrivAer §3.2 check recorded; budget
  cases changed to the EV car (binding) and `motorBike` (reference); `auto_gap` kept on; Phase 1
  drafted as ten dependency-ordered steps testing every result-affecting fixed setting (mesh
  controls, both quality gates, two layer stacks, schemes, wall function, solver robustness,
  refinement geometry, benchmark assumptions). Revisions 5–8 (2026-12-16, pre-run): research
  core-hours unconstrained, 12 study geometries, three stacks, 256-run resolution-V screen, wider
  optimisation/robustness designs, whole-front search with preset chosen at the end (budget windows
  are reading bands only), fixed main gate ESI `minFaceWeight 0.05`, scalar cost axis, thin-stack
  candidate-point experiment, expanded front-confirmation/V&V rules. Draft study updated to
  revision 8; README §10 updated. No generated output changed (except opt-in yPlusSurfaces
  per-patch surfaces when `field_outputs.y_plus_distribution` is on).

## [1.11.10] - 2026-12-16

### Security

- **SLURM & cluster profile shell-injection validation.** Added `validate_slurm_fields()` in
  `config.py` (enforced in both `config.validate()` and `POST /api/cluster/save-profile-defaults`)
  and tightened `case_name` validation so untrusted `config.json` / `.rapidfoam-cluster.json` files
  cannot inject shell commands into generated `run.sh` scripts.
- **Per-launch desktop session token.** Desktop mode (`desktop.py` + `app.py`) now generates a
  256-bit in-memory session token, exchanges `/?rf_token=...` for an `HttpOnly; SameSite=Strict`
  cookie via `302 /`, and rejects unauthenticated `/api/*` requests from other local processes
  with `401`.

## [1.11.9] - 2026-12-16

### Security

- **Localhost DNS-rebinding & cross-site request guard.** Added `_LocalSecurityMiddleware` in
  `web/app.py` to reject non-local `Host` headers (`403`) and cross-origin / `Sec-Fetch-Site: cross-site`
  mutating requests (`403`), and set `X-Content-Type-Options: nosniff` + `Referrer-Policy: no-referrer`.
- **Locally bundled Three.js & Chart.js (offline & zero third-party JS).** Vendored `three.min.js`,
  `OrbitControls.js`, `STLLoader.js`, and `chart.umd.min.js` into `web/static/vendor/` and removed
  external CDN `<script>` tags from `index.html`.

## [1.11.8] - 2026-12-16

### Security

- **SSH host-key pinning (TOFU via `~/.ssh/known_hosts`).** Replaced `AutoAddPolicy()` in
  `web/ssh_client.py` with `_load_known_hosts` + `_make_tofu_policy`, automatically pinning new
  cluster fingerprints on first connect and blocking with a clear warning (`BadHostKeyException`)
  before credentials are sent if a known cluster's key changes.
- **Zero plaintext password storage on any OS.** Removed the non-Windows plaintext password
  fallback in `web/state.py` (Windows keeps DPAPI encryption; Linux/macOS keep passwords in
  memory only and recommend 1-click Ed25519 SSH key login). Updated `SECURITY.md`.

## [1.11.7] - 2026-12-16

### Changed

- **In-app confirmation modals instead of native browser popups.** Replaced all remaining
  `confirm()` dialogs (`Reset configuration`, `Stop SLURM job`, `Download case`, and `Delete case`)
  with Studio's themed `showConfirmDialog` modal (removing `127.0.0.1:8000 says` popups in the
  desktop app) and added `Escape`-key cancel support.

## [1.11.6] - 2026-12-16

### Fixed

- **Fix "Restart to update" shutting down instead of relaunching.** Stopped spawning a premature
  `wait_exit_then_apply_updates(..., restart=False)` helper right after background download (which
  raced with `apply_updates_and_restart` for Velopack's lock and won with `Restart: false`).
  Moved silent apply-on-exit into `apply_staged_update_on_exit()` called only from `desktop.py`'s
  normal-exit `finally` block when not already restarting.

## [1.11.5] - 2026-12-16

### Fixed

- **Keep Cluster Connect modal open for Member workspace selection.** Stopped auto-closing the SSH
  modal 900 ms after connecting when a shared base folder (`remote_base_path`) is configured, scrolled
  the post-connect Member workspace switcher into view with a **Done** button, and cached the
  auto-connect / connect payload so clicking the green **Connected** pill immediately shows the
  Member workspace dropdown without reconnecting.

## [1.11.4] - 2026-12-16

### Fixed

- **Prevent flashing console window on Windows desktop app.** Passed `creationflags=subprocess.CREATE_NO_WINDOW`
  to the Windows `icacls`, `netstat`, and `taskkill` subprocess calls in `state.py`, `ssh_client.py`,
  and `app.py` so connecting to a cluster or saving credentials no longer briefly flashes a black
  terminal window in windowed (`console=False`) desktop builds.

## [1.11.3] - 2026-12-16

### Fixed

- **Cases Archive empty-state and header alignment.** Scoped `.archive-table td:last-child` with
  `:not([colspan])` so the empty/loading row is no longer right-aligned into the Actions column,
  added missing `.text-center` and `.data-table td.text-muted` rules, replaced the stark single-line
  empty state with a centered, borderless empty state distinguishing *"No simulation cases yet"*
  from *"No matching simulation cases"*, left-aligned the `Actions` header/buttons with `16px` outer
  padding matching the toolbar above, and shortened the Archive search placeholder so it does not
  clip.

### Changed

- **Windows desktop publisher & `.exe` version metadata.** Passed `--packAuthors "Tadtapong Chuenchumsaeng"`
  to Velopack (`packaging/build_desktop.py`) and embedded Windows `VSVersionInfo` (`CompanyName`,
  `ProductName`, `FileVersion`, `LegalCopyright`) in `packaging/rapidfoam_studio.spec` so Windows
  *Installed Apps*, Task Manager, and `.exe` Properties display the publisher and exact app version.

## [1.11.2] - 2026-12-16

### Changed

- **Security & release notes wording.** Updated `README.md`, `SECURITY.md`, and the GitHub Release
  template to accurately state that Windows installers are currently unsigned and verifiable via
  `SHA256SUMS.txt`, removing the premature SignPath Foundation signing notice.

## [1.11.1] - 2026-12-16

### Fixed

- **Velopack in-app updater feed URL (`HttpSource`).** Pass an explicit `velopack.HttpSource` for
  `releases/latest/download` instead of a raw string so Velopack does not mis-detect the `github.com`
  host as a `GithubSource` API URL (which caused a 404 and fell back to the manual Download link).

## [1.11.0] - 2026-12-16

### Added

- **Antigravity-style background in-app auto-updater & binary delta patches.** On startup, packaged
  Velopack desktop builds now silently download newer releases in the background with live percentage
  progress (`/api/app/update-status`), switch the navbar pill to one-click **Restart to update**, and
  stage downloaded updates to apply silently on exit / next launch (`wait_exit_then_apply_updates` +
  `set_auto_apply_on_startup(True)`). GitHub Actions (`.github/workflows/release.yml`) now fetches the
  previous release via `vpk download github` before `vpk pack` so releases automatically include small
  binary delta `.nupkg` patches.
- **Zero-terminal Club & HPC Cluster Onboarding.** Redesigned Studio's Connect dialog with **Password**
  and **Private Key** tabs, `~/.ssh/` key auto-discovery, browser key file picker (catching `.pub` and
  `.ppk` mistakes), passphrase input, `ssh user@host -p port` smart paste, plain-English error messages,
  post-connect health badges (`Connected`, `Workspace`, `Slurm`, `OpenFOAM`), 1-click per-device Ed25519
  **Enable passwordless login** (`POST /api/cluster/setup-key`), non-blocking **Auto-connect when Studio
  opens** (`POST /api/cluster/auto-connect`), and post-login **Member workspace** dropdown (pick existing
  nickname or **+ Create new member…**).
- **Shareable Cluster Profiles (`.rapidfoam-cluster.json`) & generic starter config.** Added Import /
  Export of credential-free cluster profiles carrying host, port, shared base folder, and cluster Slurm /
  OpenFOAM defaults (`POST /api/cluster/save-profile-defaults`), persisted locally and overlaid onto
  `configs/config.json` on startup. Made `configs/config.json` generic (`qos: "normal"`, Chula-specific
  `exclude` and `openfoam_module` commented as examples).
- **Zero-code cluster uploads with SHA-256 STL caching & atomic hardlinks.** Cases generated locally now
  upload directly via `upload_case_directory()` (no RapidFOAM git checkout required on the cluster).
  STLs are cached in `<workspace>/stl/` by SHA-256 sidecar (0 bytes transferred when unchanged), atomically
  replaced via temp file + `mv -f` so revised same-name STLs never mutate older cases, excluded from the
  ~23 KB case tarball, and hardlinked into `constant/triSurface/` on extract.
- **Safe own-workspace case deletion & shared-account job guards.** Added a right-aligned **Delete**
  button in **Cases Archive** (disabled while running), enforced own-member-workspace scoping and
  running-job refusal (`409`) in `DELETE /api/cases/{case_name}`, tagged Slurm queue rows as **Yours**
  vs **Teammate**, and added a confirmation warning before cancelling non-matching jobs.

### Fixed

- **Slow-exponential divergence guard in `convergence_monitor.py`.** `detect_blowup` now checks the
  latest force against **both** the 50-iter rolling median and the full-run median so smooth exponential
  runaways (e.g. `+2.3 %/iter`) can no longer drag their own rolling median upward without tripping.

## [1.10.0] - 2026-12-16

### Added

- **Standalone Desktop App & Auto-Updater (`rapidfoam-desktop`, PyInstaller + Velopack).** Added a
  zero-terminal desktop launcher (`src/rapidfoam/web/desktop.py`) opening Studio in a native `pywebview`
  window on Windows/macOS (Chromium `--app=` / browser fallback on Linux), a frozen-safe writable user
  workspace (`Documents/RapidFOAM` on Windows, `~/RapidFOAM` on Linux/macOS, seeded with starter
  `configs/config.json` without overwriting user files), non-blocking GitHub Releases / Velopack update
  checks (`/api/app/info`, `/api/app/update-check`, `/api/app/update-install`) surfaced in the navbar
  and About dialog, a PyInstaller `--onedir` spec + build script (`packaging/`), and a GitHub Actions
  release workflow (`.github/workflows/release.yml`) building Windows Setup + Linux AppImage on `v*` tags.
- **Web Studio Telemetry: run summary & timing strip, richer component build-up, and layering diagnostics.**
  Added a compact run-recipe and stage-timing strip (preset, cores, domain blockage/grading, base cell,
  target `y+`, scheme, mesh/solve wall durations and core-hours from `log.timing`, included in the shared
  remote bundle); expanded the **Build-up by component** table to full width with `% Drag`, `Drag P / V`
  (pressure vs viscous split), and `% DF` columns; and added inline monochrome per-patch layer-stack
  histogram bars plus Pass 2 illegal-face counts inside **Mesh quality**.
- **Web Studio: About RapidFOAM dialog.** Clicking the navbar brand title now opens a minimal About
  modal showing the live package version (served from `rapidfoam.__version__` via
  `/api/config/schema-defaults`), MIT license, author/team info, email contact, and GitHub/website/LinkedIn
  links.
- **Binary STL input and binary case copies.** Every STL reader (case generation, frontal area, ground
  gap, the Studio's library, upload, domain preview and display copy) now accepts binary STL as well as
  ASCII; it used to be rejected with "Convert to ASCII". Binary is what most CAD tools export by default,
  about 5× smaller, and much faster to read. A binary file has no solid name, so it holds one part and its
  patch name is the file name, as for ASCII. `copy_stl` keeps binary inputs binary in
  `constant/triSurface/` (5× smaller case folders and SSH uploads, streamed verbatim in milliseconds
  instead of expanding to ASCII), replacing only the 80-byte header with a non-`solid` label because
  SolidWorks-style `solid ...` headers make OpenFOAM v2606's `STLReader` segfault. Verified end-to-end on
  OpenFOAM v2606 (exact `<stem>` patch names, per-part forces and prism layers); ASCII inputs remain
  byte-for-byte unchanged.

### Changed

- **Web Studio: pro CAE workspace, hover tooltips & collapsible property inspector.** Added a subtle
  monochrome studio radial gradient behind the 3D viewport (keeping the original dark palette); added a
  draggable viewport/inspector splitter (persisted in `localStorage`, double-click to reset); replaced
  native viewport HUD checkboxes with compact monochrome toggle pills; added `scrollbar-gutter: stable`
  and slim 5 px graphite scrollbars on the configuration form to prevent accordion layout shift; fixed
  an overflow leak where the closed JSON drawer created a horizontal scroll area on Case setup; tucked static `.field-hint`
  paragraphs across Case configuration into compact `i` hover/focus tooltips (matching Telemetry's info
  style, keeping live readouts inline); added per-part visibility eye toggles on active STL chips (syncing mirrored half-model
  reflections); and organized the Overrides tab into collapsible `<details>` inspector accordions
  (collapsed at start) with live per-section modified counts and an Expand/Collapse all toggle.
- **Shipped config & grading default: 0.5 % blockage + `core` grading at ratio 8.** `configs/config.json`
  (the Studio's starting config) now enables `domain.blockage: 0.005` paired with
  `overrides.mesh_params.grading: "core"`, and `DEFAULT_GRADING_RATIO` in `meshing/grading.py` (with the
  Studio placeholder) is raised from `3.0` to `8.0` (verified on DrivAer and Ahmed Point A: identical body
  mesh to ratio 3, −61 % to −72 % final cells vs uniform, matching the old 3 % domain's cell count with 6×
  lower blockage). Built-in engine defaults remain `4 L / 8 L` uniform until the rebuilt presets ship.
- **Background grading: per-cell growth cap (`MAX_CELL_GROWTH = 1.20`).** `_graded_axis` in
  `src/rapidfoam/meshing/grading.py` now caps the effective far/near ratio on narrow outer spans so
  adjacent graded background cells never jump by more than 1.20×, keeping high `grading_ratio` values
  (such as `core` at ratio 8) safe on compact domains without changing wide open-road domains.
- **Web Studio: background grading dropdown simplified to Uniform and Core.** Replaced the four-way
  `Auto / On / Core / Off` selector with `Uniform (default)` and `Core (cubic around body, graded outside)`
  and updated the grading hints; legacy JSON configs using `"auto"` or explicit grading vectors remain
  supported by the generator and are preserved unless reset.
- **DrivAer and Windsor `prepare_geometry.py` write binary STL by default.** The three benchmark
  preparation scripts (`drivaer_notchback`, `windsor_squareback_nw`, `windsor_squareback_ww`) now output
  binary STLs with a non-`solid` 80-byte header by default (`--ascii` restores ASCII), shrinking the
  prepared DrivAer geometry from 2.0 GB to ~404 MB and Windsor no-wheels from 665 MB to ~119 MB.
- **Optional NumPy fast-path for binary STLs.** When NumPy is installed, binary STL bounds (`stl_info`),
  display copies (`write_preview_stl`) and frontal-area rasterisation (`frontal_mask`) now stream chunks
  through NumPy (O(1) memory) instead of per-triangle Python loops, with an automatic pure-Python
  fallback so the core package keeps zero runtime dependencies. `numpy>=1.21` is included in the `[web]`
  extra and checked by `run_app.bat`/`run_app.sh` so Studio users get it automatically. Results match pure
  Python (pixel-exact frontal masks, same preview clusters and exact bounds): on a 40.4 MB
  (848k-triangle) binary mesh, bounds drop from 0.50 s to 0.16 s (3.1×), display copy from 1.18 s to
  0.26 s (4.6×), and frontal area from 1.12 s to 0.29 s (3.8×); on a real binary FSAE car (112k large
  triangles), frontal area drops from 1.61 s to 0.53 s (3.0×).
- **Case generation reads the full STL statistics only when an option uses them.** Every generation ran
  the full analysis (edge lengths and crease angles) on every STL, although only `mesh_params.auto_size`
  and `auto_feature_angle` read it; without them it now reads just the bounds and triangle count, as the
  Studio preview already did (one rule for both, `meshing.plan.needs_stl_statistics`). Generated cases
  are byte-for-byte the same; generating the DrivAer benchmark (2 GB of ASCII STL) takes 14 s instead of
  60 s, before the STLs are copied into the case.
- **Web Studio: the frontal area is exact, shared with generation, and never holds the domain up.** The
  blockage readout and the blockage-sized domain used to measure the frontal area on the full STL for files
  up to 40 MB and on the simplified display copy above (thin parts such as a wing lost a few percent), kept
  it only in memory, and held the whole domain reply while measuring: 12-16 s for a 30 MB car with large
  triangles. The Studio now measures the full STLs the way generation does, with the server's exact bounds,
  and keeps the result in generation's cache (`cases/.cache/frontal_area.json`): each STL version is
  measured once for both, a blockage target gives exactly the walls generation will, and a restart keeps
  the numbers. Without a target the domain comes back at once and the readout says it is measuring until
  the number is in. `frontal_area` also fills each triangle by column strips instead of testing every
  pixel, with the same pixels: that 30 MB car takes 1.7 s instead of 11 s.
- **Web Studio: removing the last STL resets the 3D view.** The camera, zoom-out limit, flow arrow, origin
  axes (scaled up to the domain) and ground grid (moved to the domain floor) used to stay as the removed
  geometry left them; they now go back to the page-load view. The same happens when a config with no STLs
  replaces one that showed a model. It runs when the geometry is removed, not when its domain reply comes
  back, so removing an STL before a slow domain arrives still resets; moving the camera around the empty
  scene afterwards is left alone.
- **Web Studio: the domain preview no longer reads the whole STL unless it needs to.** Every new geometry
  used to wait for a full pass over each STL (8 s for a 223 MB file) to collect edge-length and crease-angle
  statistics, which only `mesh_params.auto_size` and `auto_feature_angle` read. With both off (the default)
  the preview now takes the exact bounds from the library cache; the result is identical and the domain
  appears in under a second. With either option on it still reads the full files. Generation is unchanged.
  A large STL (over 40 MB) now also asks for the domain as soon as its upload is saved, instead of after
  its display copy is built and drawn, so the domain shows first (about 1.3 s for a 93 MB file, against
  3.3 s for the model).


- **Shipped config: no example geometry.** `configs/config.json` now has `"stl_files": []` instead of the
  `geometry.stl` example, so the Studio opens with no geometry selected. An empty list stays empty (it used
  to fall back to the first STL in the library, which can be hundreds of MB), and with no STL and no explicit
  `domain_box` the Studio no longer draws a domain sized around a stand-in car. Add your STLs to `stl_files`
  before running `setup_case.py` on this config.


- **Shipped config: domain 5 L upstream, 10 L downstream.** `configs/config.json`, the config the Studio
  loads first, now sets `domain.upstream_factor: 5` and `downstream_factor: 10` (external-aero guidance and
  the preset study) in a real `domain` section, replacing the inactive `_domain` example; `_blockage: 0.005`
  is there to switch on. The built-in default stays 4 L / 8 L until the rebuilt presets ship; goldens are
  unchanged.

- **Web Studio: fast cluster commands and telemetry polls.** Every cluster command used to open its own SSH
  exec channel, whose login shell sourced `~/.bashrc` (OpenFOAM's bashrc and a `module load`): 1.33 s
  even for `true`. Commands now run through one persistent shell per session (`~/.bashrc` sourced once),
  each in a subshell with framed stdout, stderr and exit status: 0.10 s. A timeout or a dead shell closes it
  (the command is never replayed) and the next command starts a new one; a session that cannot run the
  shell falls back to one exec channel per command; a reconnect starts a new shell; downloads keep their own
  channel. Telemetry polls now ask the files a run appends to (force/moment/coefficient/solverInfo/residuals/
  yPlus/fieldMinMax `.dat`, `log.simpleFoam`) only for their new bytes, checked against a 1 kB overlap, and
  read a file whole again when it shrank or was replaced; consumers still see whole files and the solver log
  keeps its 20,000-line cap. Measured on the cluster with a 4,000-iteration case (5.5 MB of telemetry): a
  poll went from 1.7–2.8 s and 5.5 MB to 0.14–0.16 s and 14 kB after the first read.

- **Windsor benchmark: pins in their own STL.** `windsor_squareback_nw/prepare_geometry.py` now writes
  `windsor_nw_body.stl` and `windsor_nw_pins.stl` (the four shells reaching below the body's underside,
  checked: 4 pins, 5,760 of 2,498,748 facets) instead of one `windsor_nw.stl`, so a refinement under the
  body can leave the pins out. Same geometry; the scored force is still the total of both. Prepared
  geometry on the cluster must be regenerated with the script.
- **Preset rebuild plan replaced (docs only).** `benchmarks/sensitivity/notes/preset_from_zero.md`
  (approved 2026-12-14, three independent audits) replaces the round 3 plan (`preset_bayes_search.md`,
  marked superseded, never run): best-practice settings fixed, ten mesh and numerics settings searched from
  zero by one multi-objective Bayesian search with wall-time budgets, V&V 20 validation and pre-registration,
  for publication. `search_standard_r1` was stopped at 9 of 210 runs and records no result. No code changes yet.

- **Unified auto-domain padding (`4L / 8L / 4H / 4W`) across all fidelities.** Set `DOMAIN_PADDING_FACTORS` in
  `src/rapidfoam/meshing/domain.py` to `(4, 8, 4, 4)` for `fast`, `standard`, and `fine` (previously `3/6/3/3` on
  `fast` and `5/10/5/5` on `fine`), so switching presets solves the same virtual wind tunnel without blockage drift
  (still overridable via `domain.*_factor`). Verified A/B on `c09` (`cpu-sr850-01`): Ahmed 25° C<sub>D</sub> error
  fell from +8.48 % to **+5.57 %** (1.17 M → 1.38 M cells, 54 min on 16c); DrivAer half-car C<sub>D</sub> error
  fell from +17.27 % to **+12.72 %** (1.66 M → 2.01 M cells, 50 min → **53 min** on 32c, 68.3 % layers).
- **Rebuilt `fast` fidelity preset (`search_fast_r2` winner `c09`).** Updated `FIDELITY_PRESETS["fast"]` in
  `src/rapidfoam/meshing/presets.py` from `cells_per_length` 20 / `edge_level` 5 / 5 layers / y+ 50 / 800 iters to
  **`cells_per_length` 28 / `edge_level` 4 / 8 layers / y+ 30 / 1600 iters** (keeping `surface_level` [3, 4],
  `near_wake_level` 2, `expansion_ratio` 1.15, `ground_layers` false, `auto_size` false, `limitedLinear 1`).
  Recorded in `benchmarks/sensitivity/results/search_fast_r2.json`: cuts tuning error from 16.43 (`c00`) to
  **12.89** across all four geometry families, passes every half-car DrivAer budget gate (1.66 M cells, 0.74 h on
  32 cores, 69.3 % prism-layer coverage, no divergence), and passes all three held-back cases (12.93 overall, zero
  flagged families). Also converged cleanly out of the box on a real FSAE EV half-car STL (1.92 M cells, 91.2 %
  layers, converged at iteration 998).

### Added

- **Web Studio: refinement boxes in the 3D view, and your own boxes from the form.** The domain-box
  preview now returns the refinement boxes case generation would write (near and far wake, ground gap,
  `mesh_params.extra_refinement_regions`), each with its level and cell size, plus the distance shells.
  The viewer draws them see-through, coloured by level, with a "name · level · cell size" label and a
  **Boxes** toggle. A new **Refinement boxes** panel under Overrides lists every box and adds, edits
  (keeping any `gap_level`/`gap_mode` set in JSON) and removes the user's own, with a live draft while
  typing; names of RapidFOAM's own boxes, duplicates and inverted corners are refused.
  The same panel switches the ground-gap box on or off and sets its level and parts
  (`mesh_params.ground_gap`; other keys set in JSON are kept), and warns when a listed part is not among
  the loaded STLs, which generation would refuse.
- **Exact frontal area cached across generations.** With `domain.blockage` set, the measured area is
  remembered in `cases/.cache/frontal_area.json`, keyed by each STL's path, size and modification time and
  the projection window, so regenerating the same geometry (a study builds dozens of cases from one car)
  skips the measurement.

- **Background grading with a uniform core (opt-in).** `mesh_params.grading: "core"` keeps the background
  uniform and cubic over everything snappyHexMesh refines (the surfaces grown by the outermost distance shell,
  and every refinement box) plus 4 base cells, then grades outward to every domain face on all three axes,
  upstream and downstream included (blockMesh multi-grading in the one block), to `grading_ratio` × the base
  cell at the walls. `"auto"` grades from the ground and symmetry planes, so the cells around the body are
  already stretched (18–21 % at the roof of the Ahmed and DrivAer point-A cases); `"core"` stretches none
  and, by grading the flow axis too, uses fewer background cells (Ahmed: 1.29 M against 4.56 M uniform). The
  Studio's grading control offers it.

- **Domain sized by blockage (opt-in).** `domain.blockage` (e.g. `0.005`) moves the auto domain's side and
  top walls out, the same clearance from the body on each and never inward, until the body's frontal area
  inside the domain ÷ the domain cross-section is at most that fraction. The frontal area is rasterised from
  the STLs on the plane normal to the flow (streamed, overlapping parts counted once, clipped at a symmetry
  plane and the ground; `geometry/frontal.py`) and recorded in `case_config.json` as `domain_blockage`.
  Today's 4/8/4/4 padding blocks 3.5 % on the Ahmed half model and 3.0 % on the DrivAer half car. Off by
  default; ignored with an explicit `domain_box`.
- **Relative wake-box floors (opt-in).** `mesh_params.wake_padding_floors: "relative"` reads the wake boxes'
  smallest side/top padding (0.10, 0.15, 0.20, 0.25) as multiples of the model's flow-direction length
  instead of metres. The metre floors set the padding on every Ahmed case and never on a full-size car, so
  one preset meshed small and large models in different proportions. Default `"absolute"` (unchanged).

- **Ground-gap refinement box (`mesh_params.ground_gap`, off by default).** Refines the gap between a
  body's underside and the ground, which `auto_gap` cannot see (the ground is not a refinement surface)
  and the near-wake box covers only from 0.6 of the flow length. Built from named parts (supports and
  wheels left out), from the ground to the highest underside point over the footprint (capped), and only
  when the smallest gap is below `max_gap_ratio` of the flow length. The case snapshot records the
  decision in `mesh_params.ground_gap_info`. Phase 0 of `benchmarks/sensitivity/notes/preset_from_zero.md`.
- **`layers.y_plus_correlation`** (`"auto"` default, or `"turbulent"`): the y⁺ estimate otherwise switches to
  the laminar Blasius mean C<sub>f</sub> below Re 5×10⁵, so small models (the Tyrrell wing, Re ≈ 4.9×10⁵)
  got a first layer about 1.4× thicker than fully turbulent runs of larger ones for the same target.
- **`layers.y_plus_infeasible`** (`"clamp"` default, or `"error"`): refuse to generate a case whose y⁺
  target `maxFaceThicknessRatio` cannot build, instead of clamping it; a dry run refuses too, so a study
  can filter infeasible combinations before meshing. The snapshot's `layers._resolved` gains
  `y_plus_infeasible` and `y_plus_correlation`.
- **Search studies can require their own mesh settings (`strip_benchmark_mesh`).** With it set,
  `sensitivity.py check` lists every benchmark setting in `mesh_params`, `layers`, `mesh_regions` or
  `mesh_quality` the study neither deletes nor searches, and generation stops when a case's
  merged input config does not hold a searched value (checked before generating: the generated
  `case_config.json` keeps only derived values). Off for the existing studies.
- **Search space of the from-zero study (`benchmarks/preset_space.py`).** Decodes a unit-cube point into
  the ten searched settings and the config keys every case is generated with (relative sizes and levels,
  shells in bulk-surface cells, turbulent y⁺ law, infeasible y⁺ refused); checks y⁺ feasibility with the
  generator's own functions on cached geometry facts (`facts` command; tested to agree with
  `resolve_layers`); draws the scrambled Sobol pool (scipy, imported only there) and picks the initial
  design by a seeded maximin rule (`pool` command). Draft ranges in
  `benchmarks/sensitivity/spaces/preset_from_zero.json`.
- **Search studies from a design file.** A `search` study may name a `design` (written by
  `preset_space.py pool`, which now records the spec and benchmark facts it was drawn from) instead of a
  `space`; its points become the combinations, numbered from `c01`. Draft from-zero study in
  `benchmarks/sensitivity/drafts/preset_from_zero.json`: the ten tuning cases and the DrivAer budget case,
  ground-gap body parts per case, benchmark mesh settings removed. Not runnable until its design is drawn.
- **Budget-window check (`preset_space.py window`).** Mesh-only cases of named points on one benchmark,
  set up as a study's case (its overrides, then the point, then a one-iteration solve). Points for the
  `standard` window check on DrivAer in `benchmarks/sensitivity/spaces/standard_window_check.json`. The
  study space now sets the far-wake level relative to the surface levels (`fixed.far_wake_offset`), and
  the draft study's DrivAer case is a half model as in earlier rounds.
- **MaxPro design selection (`preset_space.py pool --select maxpro`, now the default).** Picks the initial
  design from the feasible pool by a greedy MaxPro criterion (Joseph, Gul & Ba 2015), which spreads the
  points along every single setting, not only in the full space; greedy maximin stays available. The
  design records its level counts. Default design size 96. The draft y⁺ range is now 30–80.
- **Thin-stack rule in the pool (`fixed.min_last_layer_ratio`).** The candidate pool rejects a point whose
  last prism layer is thinner than this fraction of the finest surface cell on any case, where snappyHexMesh
  drops the layers (the DrivAer window check). The draft space uses a provisional 0.1 until Phase 1 measures
  it; `window` prints each point's ratio without applying the rule.
- **Budget-run stage clock (`log.timing`) and `slurm.exclusive`.** `run.sh` records epoch marks for the job
  start, meshing, the solver start and end; `benchmarks/sensitivity.py` takes a run's wall time from them
  (job start to the end of the solver: queue wait, reconstruction and post-processing excluded) and reports
  mesh and solve hours per search run, falling back to the OpenFOAM logs for older cases. `slurm.exclusive`
  (off) requests the whole node for timed runs.
- **`solver.reconstruct: "none"` keeps the fields of a run stopped early.** The scripts now delete `processor*/`
  only when the run reached its end time or the convergence monitor stopped it. A manual `stopAt writeNow`
  used to delete them too, losing a restartable run (Ahmed `fine`, about 23 h of solve, 2026-12-07).
- **Area-weighted y⁺ distribution (`field_outputs.y_plus_distribution`, opt-in).** Samples y⁺ on the model
  walls with the face geometry (legacy ASCII VTK in `postProcessing/yPlusSurfaces/`); the case summary's y⁺
  block then reports the share of wall area per band (below 5, 5–30, 30–300, above), area-weighted
  percentiles and mean. Checked on an OpenFOAM v2606 run.
- **Block-average stop rule (`monitor.rule: "blocks"`, opt-in).** The convergence monitor can stop a run when
  half the range of the last `monitor.n_blocks` averages of `monitor.block_iters` iterations (default 5 × 100)
  is below `monitor.threshold` %, for drag and downforce. Bluff bodies whose lift keeps oscillating around a
  settled average now stop; the default `"window"` rule is unchanged. Also `rapidfoam-monitor --rule blocks`.
- **Fixed study values (`fixed_overrides`, `fixed_expect`).** A search study can hold settings fixed across
  every case (merged after the case's own overrides, before the searched settings) and list the dictionary
  entries they must produce; `generate_search` and `preset_space.py window` stop when one is missing or
  different. The from-zero draft study now sets the plan's best-practice values this way.

- **Built y⁺ in search reports.** `sensitivity.py evaluate` on a search study now lists, per
  combination, the y⁺ target and the range of y⁺ the tuning cases were actually generated with,
  plus how many were clamped by `maxFaceThicknessRatio` (reported, not scored;
  `benchmarks/sensitivity/notes/search_standard_r1.md`, deviation 1). New
  `core.caseconfig.layer_resolution_from_case` reads the generator's `layers._resolved` record,
  which `read_case_config` drops with the other `_`-prefixed keys.

- **Per-part judging in mesh screens (`benchmarks/sensitivity/notes/global_layer_settings.md`).** A mesh screen's
  `focus_patches` / `guard_patches` may be `"parts"` (every STL part of the case); `guard_each_patch: true` guards
  each patch on its own, so a small part's loss cannot hide behind a large part's gain; and
  `focus_any_patch_gain_pts` counts a gain on any single part. Used by the seven `global_*` layer-settings screens.
  Nothing in `src/` changes.
- **Endplate layer study tooling (`benchmarks/sensitivity/notes/endplate_layers.md`).** `layer_map.py` groups one
  patch's first wall-cell heights by distance to another patch and by side, to locate where the Tyrrell endplate
  loses its prism layers. Mesh screens (`kind: "mesh"`) can set `"wall_cells": true` to measure first-cell heights
  in the job, and judge named patches with `thresholds.focus_patches` (`focus_in_band_gain_pts`,
  `focus_layers_gain`) while guarding others with `guard_patches` / `guard_in_band_drop_pts`. `wall_cells.py` can
  also return face centres and normals. Nothing in `src/` changes.
- **Hybrid mesher experiment (`benchmarks/cfmesh/HYBRID.md`).** `cfmesh_twin.py generate --variant hybrid` writes
  a snappy control and a twin whose volume mesh comes from cfMesh's `cartesianMesh` without `boundaryLayers`, after
  which the control's own `snappyHexMeshDict_layering` adds the layers unchanged. Cases are prefixed `hyb_` so the
  fresh controls never collide with the cfMesh study's. `evaluate` applies the hybrid Stage 1 rule when the twin is a
  hybrid, and the new `decide2` subcommand applies the Stage 2 rule to two `run_benchmark.py evaluate --json`
  reports plus whole-job core-hours. Rules fixed 2026-12-13, before any run; nothing in `src/` changes.
- **Two optional budget gates for preset searches.** A `search` study may set
  `thresholds.budget_layer_coverage_min` (a fraction): a budget run whose snappyHexMesh kept prism layers on fewer
  wall faces than that (last `Extruding N out of M faces` line of the layer log) is out, and a run whose coverage
  cannot be read is not a pass. `thresholds.budget_gate_diverged: true` puts out a combination whose budget run
  diverged. Studies without the keys, round 1 included, keep their verdicts; each budget case now also reports its
  status and layer coverage. Found in round 1: c20's DrivAer kept layers on 0.1 % of the car, and c24's DrivAer
  diverged, and neither was a gate.
- **Lift-only cases in preset searches.** A case in a `search` study may set `"score": "lift"`: it is scored on its
  |C_L| error alone and its drag is still reported. Round 2's draft uses it for the free-air Tyrrell wing, whose
  reference drag is below the wing's own induced-drag estimate. Cases without it score as before.
- **Family-matched held-back check in preset searches.** `thresholds.heldback_compare: "family"` compares each
  held-back family with the same family's tuning score and flags the families more than `heldback_flag_pts`
  above it (`heldback_family_scores`, `heldback_flagged_families`). The default, `"overall"`, keeps the
  round-1 comparison of the held-back mean with the overall score.
- **Preset search round 2 completed and recorded** (`benchmarks/sensitivity/results/search_fast_r2.json`,
  `benchmarks/sensitivity/notes/search_fast_r2.md`).
- **Windsor body with wheels benchmark** (`windsor_squareback_ww`): the Loughborough Windsor square-back with
  stationary wheels, C<sub>D</sub> 0.389 ±10 % on body, pins and wheels, in the same tunnel set-up as the
  no-wheels case. Its prepare script splits the dataset's assembly into the body and the two +y wheels.
- **Fixed reference combinations in preset searches.** A `search` study may list `fixed_combos` (a name that is
  not `c<number>`, `settings`, and a `note` with the reason): they run after the sampled combinations and are
  scored by the same rule; the sample itself does not change. Round 2's draft uses one, round 1's c20 with the
  preset's layer settings.

### Fixed

- **Web Studio: the auto-domain label showed preset defaults.** It always read "4L upstream, 8L wake, 4H
  ceiling, 4W sides", even when the config set its own `domain.*_factor`. The domain options now show the
  factors in use (and the blockage target), and the hint says what L, H and W are measured from, including
  the 0.1 m minimum.

- **Web Studio: the domain preview ignored `domain.blockage`.** It drew the factor-sized domain while
  generation moved the walls out, so the Studio showed a smaller domain than the one meshed. The preview now
  applies the same rule, with the frontal area from the display copy (cached per file version), and shows
  the resulting blockage under the domain setting. The domain choice gains a third option, **Auto + blockage
  target** (a percent field, 0.5 % when first picked; sets `domain.blockage`), between Auto and Custom
  coordinates; switching to either removes the target. With plain Auto the readout shows the blockage of
  the factor-sized domain once the display copy exists.

- **Web Studio no longer loses the cluster connection when idle.** The SSH session now sends a keepalive every
  30 s (`SSH_KEEPALIVE_INTERVAL_S`), and a session that drops anyway is restored once, transparently, before
  the next cluster call if the last login used a key (parameters kept in memory only, retried at most every
  30 s). A password login (or a key with a passphrase) is never replayed: the user reconnects. The header
  now shows "Connection lost — reconnecting" / "Reconnect" instead of going quiet, keeps polling until the
  session is back, and rechecks the status when a hidden tab is shown again.
- **Divergence guard no longer stops a run whose lift swings through zero.** The guard compared lift with 50 ×
  its own rolling median (floored at 1 N); on a full car, lift crosses zero early in the run, its median is near
  zero, and an ordinary swing read as a blow-up. Three DrivAer runs (round-1 budget step) were stopped at about
  iteration 100 with drag steady near 950 N. Lift is now floored at 25 % of the drag median, as the convergence
  check already does; a real blow-up still trips on drag or on a lift far beyond the drag scale.

## [1.9.0] - 2026-12-10

> **Mesh output changes with unchanged configs.** `flow.ground_mode: "slip"` now writes the ground as a plain
> `patch` with no ground prism layers or ground-side grading, and floor vs free-air domain sizing follows
> `domain_faces`. Cases regenerated with 1.9.0 under those settings will not match their 1.8.0 meshes exactly;
> compare results across versions with that in mind. Configs and `case_config.json` files that still use
> `flow.ground` keep loading (it is mapped to `flow.ground_mode`).

### Changed
- **Single ground boundary setting (`flow.ground_mode`).** Replaced the overlapping `flow.ground` boolean and
  `flow.ground_mode` override with one canonical setting `flow.ground_mode` (`"moving"` | `"fixed"` | `"slip"`,
  default `"moving"`), and collapsed the Studio's `Moving ground wall` toggle + `Ground BC override` dropdown into
  a single `Ground boundary condition` dropdown. Decoupled floor vs free-air domain sizing (`meshing/domain.py`,
  `meshing/params.py`) so an explicit `"ground"` face snaps to the lowest STL / `ground_clearance` / `ground_plane`
  under any ground mode and switching that face to `farField` opens free-air bottom padding (while omitting
  `domain_faces` with `ground_mode: "slip"` still defaults `-up` to `farField` in `core/faces.py`). Under `slip`,
  the `ground` patch emits `type patch` in `blockMeshDict` (avoiding `kOmegaSST` `wallDist`/`yPlus` pollution) and
  skips ground prism layers and ground-side auto-grading. Existing on-disk `case_config.json` files that still
  contain `flow.ground` remain readable via a read-only load fallback.

### Added
- **cfMesh experiment (`benchmarks/cfmesh/`).** `cfmesh_twin.py` writes a benchmark twice from one generation:
  the snappyHexMesh case as generated and a twin whose mesh step runs cfMesh's `cartesianMesh` on a `meshDict`
  translated from the same derived mesh plan, with everything else identical. The twin's closed fluid surface
  (domain box minus the parts) is built with manifold3d, a local-only dependency of the script; nothing in `src/`
  changes. `wall_cells.py` measures the first wall-cell height of any mesh, so both meshers are compared on one layer
  metric. Stage 1 (mesh only, Ahmed 25° and Tyrrell h/c 0.112 at `standard`) and its go/no-go rule are fixed in
  `benchmarks/cfmesh/README.md` before any run.
- **Wheel modelling (opt-in `wheels` section and `flow.belt`).** Three options for cars on wheels, all off unless
  set, so generated output is unchanged by default:
  - *Rotating wheels* (`wheels.parts`): each listed wheel STL gets a `rotatingWallVelocity` boundary condition with
    ω = U / r and an axis (flow × up by default, or the given one with the sign chosen) so the tread at the contact
    moves with the ground. Centre and radius come from the STL bounding box unless given; an STL that does not look
    like one wheel is rejected for rotation. Works for half and full models and any flow axis.
  - *Tyre contact plinths* (`wheels.contact.plinth`): the wheel STL is sliced at the plinth height (default 2 % of
    the tyre radius), each footprint's convex hull is extruded into a closed prism from below the floor into the
    tyre (`constant/triSurface/<ground>_plinth_<stem>.stl`), and a refinement box at the derived level (≥ 3 cells
    across the plinth) is added around it. This replaces the vanishing tyre/ground wedge that gave skewness > 6 at
    the DrivAer contact patches with a step. Plinth walls take the BC of the floor under them; they are not car
    parts (left out of the forces). Works on an STL holding several static wheels.
  - *Partial-width moving belt* (`flow.belt`): ground faces inside a box move into `<ground>_belt` at the free-stream
    speed while the rest of the floor stays fixed no-slip, using the same `topoSet` + `createPatch` step as
    `flow.ground_no_slip_start` (both can be combined).
  - `wheels.include_in_forces: false` leaves the wheels out of the total `forces`/`forceCoeffs` (per-part
    `forces_<stem>` are still written), for balances that do not weigh independently supported wheels.
- **Invalid-cell guard (`mesh_check.stop_on_invalid_cells`, default `true`).** `Allrun`, `Allrun.parallel` and
  `run.sh` now stop with exit code 1 after `checkMesh` when it reports zero- or negative-volume cells, instead of
  starting `potentialFoam`/`simpleFoam` on a mesh that cannot give a valid result. The decomposed mesh is kept for
  inspection. Found on the Windsor `standard` baseline, where the layer pass left 62 negative-volume cells and the
  solver crashed on its first pressure solve after an hour of meshing. Set `false` to run the solve anyway.
- **Preset search (`search` study kind in `benchmarks/sensitivity.py`).** Samples many preset settings at once
  (a seeded Latin hypercube over discrete values; `c00` is the preset as shipped), runs each combination on every
  tuning benchmark with the benchmark-specific mesh settings removed, and scores it by the section 10 rules in
  `benchmarks/README.md`: gates, family-mean error to the wind tunnel, ties within 1 point decided by cost, the
  budget checked on a car and held-back cases flagged. New `plan` command; `generate --combo/--role`. Large STLs
  share one copy per benchmark through symlinks. Round 1 (`search_fast_r1`): `fast`, 31 combinations × 10 cases.
- **Provenance in sensitivity results.** `sensitivity.py evaluate` now records, for each search run, the SLURM
  job id(s), node, cores, start/end and the OpenFOAM build, read from the case's own job log and solver log; and
  for every results file the code commit (and whether the tree was dirty), RapidFOAM and Python versions and the
  host. Round 1's run log and deviations: `benchmarks/sensitivity/notes/search_fast_r1.md`.
- **Windsor body benchmark (`windsor_squareback_nw`) and the preset-rebuild plan.** A new validation case: the
  Loughborough Windsor body, square-back without wheels, in its tunnel's working section (half model, slip side
  and top walls, fixed floor from the end of the contraction), scored on C<sub>D</sub> 0.307 ±10 %. Its geometry is
  not stored in git (CC BY-NC); `prepare_geometry.py` converts the dataset's binary STL in mm to ASCII in metres
  after a SHA-256 check. `benchmarks/README.md` section 10 fixes the rules for rebuilding the presets (budgets,
  gates, score, held-back cases) before any rebuild run; `baseline_windsor_squareback_nw` measures where the
  shipped `fast` and `standard` start on Windsor. The tet-gate results close Stage 2 (setting not adopted).
- **Layering tet-quality study and a status rule.** Four `tet_*` sensitivity studies solve the layering gate `minTetQuality` −1e30 next to a control on `fast` and `standard`, judged on forces and convergence; the controlled-study judge gains `status_no_worse` (a candidate's run status may be no worse than its control's) for cases whose control does not converge (benchmarks/README.md §9).
- **Trade-off rule for controlled sensitivity studies.** `benchmarks/sensitivity.py` can judge a candidate on the weighted change of its lift and drag error (`net_gain_pts`, `cl_weight`), a cap on how much either may worsen (`max_loss_pts`), a cell-cost cap, converged runs only (`require_converged`) and, for a do-no-harm check on a case unusable for another reason, fatal mesh issues shared with the control (`shared_mesh_fatal_ok`). Four `confirm_*` studies use it to confirm `linearUpwind` on `standard` on cases not used to choose it (benchmarks/README.md §9).
- **Stage 2 mesh screen (`sensitivity.py`, `kind: "mesh"`).** A study can now judge candidate mesh
  defaults on the mesh alone: each candidate is a Stage 1 preset variant (`base: "<study>/<variant>"`)
  plus one change, meshed next to an unchanged control (`compare_to`) and stopped after one solver
  iteration (`common_overrides`). `evaluate` compares body layer stack fraction, first-layer coverage,
  mesh verdict, fatal issues, the cell cap and cell count against fixed thresholds. Four screen studies
  (Ahmed, Tyrrell h/c 0.112, Tyrrell free air, DrivAer; `fast` and `standard`) test the layering gate's
  `minTetQuality` and `maxNonOrtho` and the layers' `maxThicknessToMedialRatio`.
  `generate_benchmark_case(config_overrides=...)` also accepts a list, merged in order.
- **Controlled full-solve studies (`sensitivity.py`).** A `variants` study whose candidates name a
  `compare_to` control is judged per candidate against that control's error to the reference (C<sub>L</sub>
  error gain, C<sub>D</sub> error loss, in points) instead of against the recorded run. Mesh screens can
  also judge skewness (`max_skewness_at_most`). New studies: `screen_drivaer_contact` (tyre-contact
  refinement) and the wing-lift studies `wing_tyrrell026_ground_h0112` / `wing_tyrrell026_freestream`.
- **First-layer summary written at mesh time (`meshDiagnostics/first_layer.json`).** Right after the layer
  fields are preserved, the job runs `layer_summary.py` (copied into every case from the new runtime
  kernel `rapidfoam.runtime.layer_summary`, Python 3.6-compatible) and writes the first-layer coverage as
  a few-kB JSON file; output goes to `log.layerSummary` and a failure never stops the job. The evaluation
  (`read_forces.py --json`, benchmarks) and the Studio's Mesh panel read that file and only decode the
  100-330 MB `nSurfaceLayers` fields when it is missing, so cluster-only cases above the 8 MB live-fetch
  limit now show their coverage too. The result is identical to decoding the fields (checked on the
  Tyrrell `fine` case: 16.5 kB instead of 104 MB; the Ahmed `fine` fields, 326 MB, summarise in 2 s on
  the cluster's Python 3.6.8). `first_layer` now carries `source` (`summary` or `fields`). The layer-field
  parser and the domain-patch rule moved into the runtime kernel; `postproc.layerfields` and
  `postproc.patchsets` re-export them. Golden diff: 5 lines in `Allrun.parallel` and `run.sh`.
- **Mesh-truncation check: a run whose mesh hit `maxGlobalCells` is not usable.** When snappyHexMesh
  reports "No cells marked for refinement since reached limit N", part of the requested refinement was
  never built, so the mesh is not the one the settings describe. `evaluate_case` (and `read_forces.py
  --json`, the benchmark runner and the sensitivity studies) now lists it as a fatal mesh issue ("mesh
  truncated at maxGlobalCells (N)") and sets `usable` to false, so such a run cannot pass a benchmark; the
  mesh report and the Studio's Mesh panel carry `refinement_cap` and an issue saying so. The graded mesh
  verdict is unchanged. Benchmark results now also record `mesh_fatal`, and a sensitivity verdict names
  the reason ("FAIL (mesh truncated, Cl)") instead of the run status. Found on the stage 1 `fine` runs,
  which all hit the 32 M limit; the Tyrrell h/c 0.112 `fine` result was re-scored. For cluster-only cases
  the Studio reads only a 600-line tail of the snappyHexMesh log, which misses that line (it sits
  mid-log), so the telemetry bundle also greps the whole log for it (new `read_remote_bundle` mode
  `refinement_cap`, keyed `<path>::refinement_cap`, at most 3 short lines back). Checked live on the
  cluster-only Tyrrell free-air `fine` case: the tail alone missed the cap, the grep found it.
- **`slurm.nodelist`: pin a job to a node** (string or list, like `slurm.exclude`), written as
  `#SBATCH --nodelist=...`; unset by default, so existing `run.sh` files do not change. SLURM must use
  every listed node, so validation rejects a list longer than `slurm.nodes` (the job would never start)
  and a node that is also in `slurm.exclude`. The Studio has a "Pin to node" field, and the Cluster & jobs
  panel judges the case against the pinned node only (pending jobs' `ReqNodeList` too). Host-list
  expansion (`cpu-a-[01-02]`) moved to `rapidfoam.core.hostlist`, shared by validation and the Studio.
- **Cluster & jobs: where jobs run, why they wait, and room on each node** (`POST /api/cluster/resources`,
  one SSH round trip, refreshed every 30 s while the tab is open). The queue shows each job's cores and
  memory and the node it runs on; a pending job says in words what it waits for, with the numbers
  ("needs 16 cores · 32 GB; best is cpu-x3850x6-01 with 22 cores · 400 GB free"). A bar shows your running
  jobs against the QoS limit (e.g. 80 / 192 cores · 288 / 512 GB). A new panel lists free cores **and free
  memory** per usable node — memory SLURM has not given to jobs, which can run out while cores are idle —
  with each node's speed measured from your downloaded runs (cpu-x3850x6-01: 1.6× slower per iteration
  than cpu-sr850-01 over 36 runs), and whether the active case's request (resolved as `run.sh` would ask)
  fits now and where. The queue's state badges are now styled.
- **Studio "Can I trust this result?" card** (`/api/telemetry/trust`), above the telemetry KPIs: one
  verdict — usable, usable with warnings, running, or not usable — with the checks behind it, each
  with a text state (OK / INFO / WARN / FAIL / N/A). *Usable* and the run status use exactly the rule
  of the benchmark scoring (`evaluate_case`; the shared helpers `run_status`, `is_usable`,
  `mesh_fatal_issues`), tested to agree on converged, diverged, running, completed, bad-mesh and
  bad-surface cases. The monitor's own verdict (`monitor_status.json`, `log.convergenceMonitor`) is
  now part of the cluster telemetry read.
- **Drift and spread of the averaged forces** (`trend` in `/api/telemetry/forces`, shown under the
  drag and downforce KPIs). The ±% criterion only looks at the last 200 iterations; a run can pass
  it and still drift. The trend is a least-squares fit over the last 1000 iterations (at most half
  the run, so a run that converged early is not judged on its start-up), as a % of the average;
  0.5–2 % is shown as information, 2 % or more as a warning. The spread is half the range of the
  averages of four blocks of the window. On the recorded runs: Ahmed 0°/12.5°/25°/35° drag −1.1 to
  −1.8 % (info); Ahmed 0° and 35° downforce +4.3 % and +5.1 %, Tyrrell drag −2.3 % and +3.5 %,
  DrivAer lift −3.5 % with a ±5.4 % spread (warnings).
- **Turbulence clipping counter** (`bounding` in `/api/telemetry/solver`, shown in Solver Health):
  how often k-ω SST had to clip negative k/ω. The Ahmed runs clip only during start-up; the Tyrrell
  y+ 1 runs (h/c 0.224: 71 of the last 100 iterations) and DrivAer `standard` (every iteration to the end) still clip
  at the end, which is reported as a warning.

### Fixed
- **Studio showed an empty local folder instead of the live cluster run.** A case generated locally and then
  submitted was always read from its local copy, which has no solver output. A successful submit now writes
  `<case>/.cluster_run.json`; while the local copy has no `postProcessing/` or `log.simpleFoam`, telemetry reads
  the cluster. Local cases that were never submitted still stay off SSH. Cases submitted before this change have
  no marker and still show their local files until resubmitted.
- **Symmetry detection disagreed with the generator for configs without `domain_faces`.** The generator always
  builds a half model then, but `has_symmetry()` fell back to `symmetry_plane` and could report a full car, so
  e.g. a grid study on a raw config skipped the ×2 full-car scaling. Generated `case_config.json` snapshots
  always list `domain_faces` and are unaffected.
- **Studio: "Clear all overrides" left three mesh overrides set.** Background grading, grading ratio and the
  feature-edge angle survived the reset, so the next generated mesh still used them.
- **Web server no longer runs the cluster inventory script on import.** `runtime/remote_cases.py` now has a
  `__main__` guard, and `web/ssh_client.py` finds the file with `importlib.util.find_spec` instead of importing it,
  so listing cluster cases no longer scans the server's local `./cases` or prints the JSON markers to its stdout.
- **Studio: two error/help messages were inserted as raw HTML.** The archive load error and the "run command"
  hint are now escaped.
- **Architecture test protected a non-existent `writers` context.** The rules now name `casegen`, also cover
  `config.py` and `runtime/` (stdlib-only), resolve relative imports, and fail if a rule names an unknown context.
- **Every log the run scripts write can be opened in the Studio console.** `log.surfaceCheck`, `topoSet`,
  `createPatch`, `decomposePar`, `decomposePar.solver`, `layerSummary` and `reconstructPar` were rejected by the
  log API and missing from the console dropdown. A test now pins the allow-list and the dropdown to the logs
  `casegen/scripts.py` writes.
- **`run_app.bat` / `run_app.sh` check for `python-multipart`.** The launchers' dependency check skipped it, so a
  fresh install without it passed the check and the Studio then failed at startup.
- **Studio case lists show a divergence-guard stop as `Diverged`.** The guard stops the solver with
  `stopAt writeNow`, so `log.simpleFoam` still ends with `End` and both the local list and the cluster list
  (`runtime/remote_cases.py`) showed the run as `Completed`. They now read the monitor outcome
  (`monitor_status.json`, else `log.convergenceMonitor`); the Studio shows it with the failed badge and filter.
- **One non-finite force row no longer breaks the cluster case list.** `remote_cases.py` kept `nan`/`inf` force
  rows, so a blown-up run put `NaN` into the inventory JSON, which the Studio API cannot return. Such rows are
  now skipped, as `postproc.forces` already does.
- **Convergence is judged with the case's own monitor settings everywhere.** The local and cluster case lists and
  `read_forces.py --check` used a fixed 200-iteration window and 0.5 % threshold, and `evaluate_case` averaged
  Cd/Cl over 200 iterations while its forces used `monitor.window`. All now use the case's `monitor.window` /
  `monitor.threshold` (`overrides` included). Cases with the default settings are unchanged.
- **`fine` meshes are no longer failed by fixed checkMesh limits.** The mesh report judged aspect ratio against a
  fixed 100 and the determinant, interpolation weight and volume ratio against the default main gate, so a
  two-pass `fine` mesh (layering gate `minDeterminant` 1e-6, aspect-ratio caution band 1000) was always reported
  not ok. The limits now come from the case: `minDeterminant`/`minFaceWeight`/`minVolRatio` from the gate that
  built the final mesh (`core.caseconfig.mesh_targets`), and the aspect-ratio limit from its `caution` band.
  Default cases are judged exactly as before.
- **`surface_check.enforce` honours `max_illegal_triangles`.** The generated scripts aborted on any illegal
  triangle; they now abort only when the surfaces together have more than the configured limit (default 0,
  unchanged), the same total the surface report judges.
- **The surface report reads every surface in `log.surfaceCheck`.** With several STLs the parser took only the
  first match of each line in the shared log, so later surfaces' illegal triangles, self-intersection counts,
  inconsistent normals and triangle counts were dropped. Each `surfaceCheck: <stl>` block is now parsed and
  combined: counts are summed, closure and self-intersection fail if any surface does, and unconnected parts /
  normal zones take the worst single surface.
- **`mesh_params.crease_percentile` accepts the value the presets use.** Validation allowed `[0, 50]` while every
  preset uses 99; the range is now `[0, 100]`.
- **Studio no longer fills in cluster modules for `slurm.openfoam_module: null`.** Loading such a config put
  `GCC/11.3.0, OpenMPI/4.1.4-GCC-11.3.0` in the modules field, which was saved back; the field now stays empty
  and saves `null`.
- **A cut-off `log.checkMesh` is no longer rated a passed check.** A serial `checkMesh` OOM-killed partway (a
  32.5 M-cell mesh) left a log that stopped before its `End` line, yet the mesh summary read the header cell count
  and reported verdict `good` with no fatal issues. The parser now records `complete` (an `End` line anywhere in
  the log; a parallel run prints `Finalising parallel run` after it). An incomplete log gets verdict `unknown`
  (`bad` still stands if the partial log already shows a hard failure), an issue, `check_incomplete: true` in the
  mesh report and in `evaluate_case`, and the fatal issue "checkMesh incomplete", so the run is not `usable` in
  the Web Studio trust card, `run_benchmark.py evaluate` or the sensitivity tools.
- **An STL name with a hyphen no longer stops the run before meshing.** The `0/` field files match the
  body patches with a regex built by Python's `re.escape`, which wrote `car-body` as `car\-body`;
  OpenFOAM's (ECMAScript) regex rejects that escape, so `decomposePar` failed. Only regex syntax
  characters are escaped now.
- **The browser no longer runs a stale Studio after an update.** The scripts have no version in their
  URL and were sent without `Cache-Control`, so a browser could reuse its cached `app.js` without asking;
  STLs, served by file name, could likewise show the old geometry after a re-upload. Both now carry
  `Cache-Control: no-cache`: the browser asks every time, and an unchanged file is a 304.
- **Text responses are gzipped** (front end, JSON, CSV; 1 KiB and up, level 6). A page load moves about
  100 KB instead of 425 KB (`app.js`: 237 KB → 57 KB). STL routes are left uncompressed: the files are
  large, and the Studio only serves its own machine.
- **CI runs lint, type check, package build and the coverage gate once** (Linux, Python 3.12, with the
  plotting extra) instead of on all 12 OS/Python legs, which now install only `.[web]` and run the tests.
  pip and npm downloads are cached, and a new push to a pull request cancels its older run.
- **Studio requests no longer block each other on these calls.** Deleting a case (`shutil.rmtree`), the
  cluster check when uploading an STL (an SFTP round trip behind the shared SSH lock), saving cluster
  settings (`icacls` on Windows) and parsing `log.simpleFoam` for Solver Health ran on the server's event
  loop, so every other request waited. They now run in worker threads. Measured on the DrivAer case: the
  solver endpoint's longest stall went from 127 ms to 21–32 ms.
- **Logs are read from the end.** `/api/telemetry/logs` read the whole log on every 5 s poll, and the
  shared tail helper decoded the file from its first byte. It now reads backwards in 64 KiB blocks, with the
  same result as a full read: the 2000-line view of the 9 MB DrivAer `log.simpleFoam` takes 1–2 ms
  instead of 26 ms.
- **`/api/telemetry/trust` runs its four checks concurrently**, and its mesh check reads the layer
  fields about 6× faster (below): 1.7 s → 0.43 s on the DrivAer case.
- **First-layer coverage reads `nSurfaceLayers` without decoding the cell values.** Only the boundary
  patches are used, but the parser decoded and checked every cell value (16 M on DrivAer) just to find
  where they end; it now jumps over the declared length. Binary cell data that happens to contain the
  bytes `boundaryField` can no longer derail the parse. Patch scanning no longer copies the rest of the file
  for every entry (40,000 patches: 87 s → under 1 s). Same results on the recorded cases: DrivAer
  `standard` 1.70 s → 0.27 s, Zerihan 1.57 s → 0.12 s, Ahmed 0.26 s → 0.03 s.
- **`stl_info` no longer computes edge and feature-angle statistics it throws away**, so the Studio's STL
  library reads the DrivAer files in 17 s instead of 84 s (body: 26 s → 5 s), with identical name,
  triangle count and bounds. The display preview of a large STL reuses those cached bounds instead of
  reading the file twice (DrivAer body: 20.6 s → 11.1 s, byte-identical output; 15 s when the bounds are
  not known).
- **Cluster client.** Case downloads are compressed with gzip level 1 (`env GZIP=-1 tar -czf`; tar runs
  gzip, so a compression failure fails the download). Measured from the team's cluster on a 482 MB binary
  mesh file: 21.4 s → 10.8 s (199 MB on the wire). The default level 6 was no smaller and took 43 s, and
  `--use-compress-program='gzip -1'` does not work with the cluster's GNU tar 1.26. A
  disconnect during `is_connected` or just before a download no longer raises `AttributeError`.
  `ensure_remote_dir` checks the folder itself first, so an existing folder costs one SFTP round trip
  instead of one per path level.
- **The auto-stop monitor replaces `controlDict` atomically.** It rewrote the file in place while
  `simpleFoam` re-reads it (`runTimeModifiable`), so the solver could read a truncated file. It now
  writes a sibling file and renames it over `controlDict`.
- **Grid study fallback matches the `standard` preset.** `postproc/gridstudy.py` kept layer
  `expansion_ratio` 1.15 for `standard` after the preset moved to 1.1. Both real callers (CLI and Studio)
  pass the preset, so only callers without one were affected. A test now pins the fallback to
  `FIDELITY_PRESETS`.
- **Case archive cache.** `/api/cases` wrote cluster status into the cached local entries, so it carried
  over into the next request. A new, deleted or downloaded case folder could also stay unseen for up to
  3 s. Callers now get copies, and the cache refreshes when the `cases/` folder changes.
- **Studio config form sends one domain-box request per edit.** Each slider or input event rebuilt the
  config twice (the control's own listener and the form's) and posted to `/api/geometry/domain-box`
  without delay, plus a separate layer-preview post. Edits now share one 250 ms debounced request. Only
  the newest reply is drawn, so a slow older reply can no longer overwrite the preview of the current settings.
- **STLs load once.** Opening the Studio downloaded and parsed the selected STLs three times (twice in
  parallel), and a template switch twice. Two overlapping loads could also leave every body in the 3D view
  twice. Loads of the same set are now shared, a load that a newer selection replaced no longer touches
  the viewer, and the files download in parallel.
- **Telemetry 2D silhouette draws in batches.** It filled each projected triangle separately (hundreds
  of thousands of canvas calls on a full car) and rebuilt on every step of a window resize. Triangles are
  now turned to the same winding and filled 32 at a time. Measured on the DrivAer car (765k triangles,
  Chrome): 2.8 s → 0.3 s. Large batches were slower (4096: 4.5–5.6 s against 1.5 s at the same size)
  and left the seams between batches see-through, so the canvas is drawn onto itself twice to make
  them opaque. The resize redraw is debounced, and `destroy()` removes its listener.
- **Telemetry 2D and 3D views show the geometry of local cases.** They looked for the STL files only
  in the project `stl/` folder, so a case whose STLs are in its own `constant/triSurface/` (every
  benchmark case) showed "Geometry is not available locally (cluster-only case)". A new endpoint,
  `/api/stl/case/{case}/{file}`, serves the case's own copy (what was meshed) and falls back to `stl/`.
  When neither has the file, the message names both folders.
- **Large geometry no longer stalls the Telemetry views.** The DrivAer body STL is 650 MB of ASCII; the
  browser tried to download and parse it whole (over 1.4 GB of memory) and drew nothing. STLs over
  40 MB are now sent as a simplified display copy (`geometry/preview.py`: vertex clustering on a grid
  of 1/400 of the longest extent; DrivAer body 2.7 M → 0.48 M triangles, 24 MB). The copy is built once
  per file version (about 20 s for the DrivAer body) and cached in the system temp folder; it is never
  meshed or used for forces. The views say "Loading geometry" while they wait. The 3D force and moment
  labels are also smaller (a third of the model size instead of wider than it) and plain.
- **3D views follow the case's own axes.** The camera always assumed the default frame (flow −z, up +y),
  so a z-up case such as the DrivAer notchback (flow +x, downforce −z) was shown lying on its side. The
  Case setup and Telemetry viewers now take flow from the drag axis and up from the opposite of the
  downforce axis; the iso, side, top and front views and the ground grid use that frame. Dragging with
  the mouse turns the model about the case's up axis (the orbit controls are rebuilt when the frame
  changes, since three.js fixes their axis when they are created), and the top view no longer swaps
  the camera's up axis. Default-frame cases look as before.
- **Half models are drawn whole in Telemetry 3D.** A symmetry case was drawn from its raw STLs, so the
  Ahmed benchmarks showed the full body with only the two stilts of the meshed half. The view now clips
  every part to the meshed side of the symmetry plane and adds a darker mirror image of it: the full car
  the solver represents, matching the full-car forces Telemetry already reports. Nothing outside the
  domain is drawn. A note says "Half model: mirrored at x = 0.000 m for display". The telemetry
  payload has a new `symmetry` field (`axis`, `coord`, `keep`) from `core.caseconfig.symmetry_cut`.
- **Uploading a full-car STL no longer freezes the Studio.** Adding the DrivAer files in Case setup
  (body 650 MB, wheels 1.4 GB of ASCII) hung both the page and the server: the page parsed the whole
  file, the upload was read into memory and inspected inside the server's event loop, every STL
  library listing re-parsed every file there (84 s for these), and so did every domain-box preview,
  which Case setup requests on each geometry or config change. Now files over 40 MB are uploaded first
  and shown from the server's display copy, `/api/stl/file/…` sends that copy like the case endpoint,
  uploads stream to disk and are inspected in a worker thread, and the listing and the domain-box
  analysis are computed once per file version in a worker thread (concurrent requests share one parse;
  the listing result is also saved beside the display copies, so a restart does not re-parse). With the
  three DrivAer files the first Case setup load takes about 75 s while the Studio stays responsive, the
  next domain-box update 6 ms, and the page holds about 100 MB. A display copy carries the original's exact bounds
  (`X-RapidFOAM-Bounds`), which the viewers use, so the domain box and ground are sized from the real
  geometry, not the copy's slightly smaller box.
- **"Can I trust this result?" fills in first.** Its panel is at the top of Telemetry, but it was
  requested last, after the forces, residuals, solver, mesh and surface requests had each finished. It
  is now requested at the start of each refresh, alongside the forces (the server builds the verdict
  from its own reads), so it no longer waits for the panels below it. Still refreshed every third poll.
- **Lift is called lift.** The Telemetry 2D header and arrow showed the size of the up-axis force as
  "Downforce" even when the car made lift (DrivAer: "Downforce 145 N" for 145 N of lift). They now show
  the force along the downforce axis and say "Lift" when it is negative. The Archive pills said "Fy:" and
  "Fz:" for downforce and drag, which only matched the default frame; they now say "Downforce" and "Drag".
- **The Studio no longer says "Solving" for a finished run.** The status line and header pill looked
  only at whether the forces had converged, so a run that reached `endTime` without converging (the
  DrivAer `standard` run, 2500/2500) still read "Solving". They now show the run status by the rule of
  `evaluate_case` — converged, diverged, finished without converging, or solving — returned by
  `/api/telemetry/forces` as `run_status`. The pill also shows the case's own convergence threshold
  instead of a fixed ±0.5 %.
- **Studio ETA for cluster-only cases.** The solver panel read `end_time` only from a local config,
  so a case that lives only on the cluster showed no end time and no ETA. It now uses the case's
  `case_config.json` from the cluster.
- **The Studio's force ±% uses the case's monitor window and threshold** (`monitor.window`,
  `monitor.threshold`) like the monitor and `evaluate_case`, instead of always 200 iterations / 0.5 %.
- **Studio mesh panel no longer stalls on large local cases.** Every 5 s poll re-decoded all of
  snappy's layer fields to compute first-layer coverage (147 MB, 1.6–1.9 s on DrivAer), blocking the
  web server meanwhile. The result is now cached per set of files and recomputed only when a file's
  size or modification time changes (0.02 s per poll after the first), and the decoding runs off the
  server's event loop.
- **Studio telemetry no longer times out on large cluster cases** ("Cluster fetch failed: timed out
  after 12s"). Every telemetry poll fetched snappy's layer fields (`meshDiagnostics/*/nSurfaceLayers`,
  base64) along with the forces and residuals; they hold a value for every cell, reaching 100–330 MB
  on fine and full-car meshes. They are now left out of the shared read, which drops to about 1 MB
  (2 s on the cluster for the Ahmed `fine` case). The mesh panel fetches them separately after a size
  probe, only when under 8 MB, and caches the result; above that it says the first-layer coverage was
  not fetched and why (download the case to see it).
- **Benchmark results record the case path with forward slashes on every OS.** On Windows,
  `run_benchmark.py evaluate --record` and `sensitivity.py evaluate` wrote `cases\…`, which does not
  resolve on the Linux cluster or in CI.
- **Touching parts are no longer reported as leaking geometry.** On a full model, the mesh check
  flagged every body patch that checkMesh reports as non-closed as an open (leaking) patch, a fatal
  defect. A car split into body, wheels and plinths, or wheels resting on the ground, is open only
  where the parts meet, so the DrivAer run was condemned for a leak it does not have. The check now
  reads checkMesh's patch bounding boxes: an open patch whose box touches another patch's (other than
  one enclosing it, such as the far field) is reported as a warning, `open_contact_patches`, and an
  open patch touching nothing, or a log without boxes, is still fatal. Box contact cannot prove real
  contact, so a hole in a part that also touches another can be missed; the input-surface check
  (`surfaceCheck`) remains the leak gate for the STL.

### Changed
- **One set of fonts throughout the Studio.** Chart axis titles were in Helvetica/Arial (Chart.js's
  default) next to Inter legends, and the Case setup 3D labels used the system font; both are Inter
  now. The aero-balance row is Inter with tabular figures instead of monospace, the rename dialog lost
  a leftover uppercase label and uses the mono font token, and the Google Fonts request asks only for
  the weights that are used. "Rapidamente FSAE" is set in Inter (still uppercase), so the header uses
  two faces instead of three and Barlow Semi Condensed is no longer loaded. Text sizes follow one scale
  (11, 12, 13, 14, 16, 20, 26 px) with 11 px as the smallest, chart text included; semi-bold is kept for
  headings and key values, while labels, chips, pills and table headers use medium (500).
- **Near-black neutral greys instead of Tailwind slate.** Backgrounds, borders and text lost their
  blue tint, so the data colours stand out against them: page `#08090a`, panels `#111214`, cards and
  raised boxes `#191a1d`, borders `#272a2e`; primary text off-white `#f2f3f5`, secondary `#9699a0`,
  tertiary `#868990`. Tertiary text now meets WCAG AA on every surface (at least 4.5:1, was 3.9:1).
  The greys that were hard-coded in the CSS and scripts (charts, 3D, 2D canvas) follow the same ramp,
  chart gridlines sit one visible step above the chart panel (`#202226`), and the focus ring uses the
  data blue (`#338ced`). Data and status colours are unchanged.
- **One blue, graphite actions.** Primary buttons, the active filter pill, switches, sliders and
  selected cards were Tailwind blue; they are off-white with dark text now, as is the underline of
  the active main tab, and selected view buttons and the highlighted KPI card use a raised surface
  instead of a blue tint. Blue is kept for data, focus and the Z axis: info and "running" states use the data blue (`#338ced`), the 3D inlet
  and outlet use the data blue and orange, and the wind-tunnel volume is neutral grey.
- **Telemetry 2D view is hidden by default**, like the 3D view. "Show 2D" opens it (the choice is
  remembered in the browser); while hidden it downloads no geometry.
- **Studio header.** The main tabs are plain text next to the brand, with the active one underlined
  (no icons, no layout shift when switching), and `aria-selected` now follows the active tab. The
  cluster status and the "Cluster SSH" button are one control — "Disconnected · Connect", or
  "Connected to <host>" — that opens the connection dialog. Labels stay on one line in narrow windows.
- **Studio corners follow one rule:** outer boxes (panels, frames) are square and the cards inside them
  are round. The Telemetry KPI cards and the Archive stat cards now sit in a square frame, and the
  Archive table panel is square like the other panels.
- **Preset cards show the preset's settings, not cell or run-time estimates.** The cards read the base
  cell, layer count, y+ target and iteration count from the server presets. The old "~9-13M cells,
  ~1-2 hrs" estimates are no longer shown, because measured runs disagree with them (DrivAer `standard`:
  21.8 M cells, 15 h on 32 cores). A hint under the cards gives those measured figures.
- **Preset cost figures are measured, not guessed.** The cell and run-time figures in
  `meshing/presets.py` and the README fidelity table now come from the stage 1 preset runs
  (`benchmarks/README.md` §9): `standard` took 3.5–8.4 M cells and 1–2 h on 16 cores for the Tyrrell
  wing and 21.8 M cells and 14.9 h on 32 cores for DrivAer, against the old "~9–13 M, ~1–2 h". `fine`
  has no finished run, so it says "not measured yet". The unused `n_cells_target` values are removed
  from the presets and from `/api/config`.
- **Plainer Studio styling.** No emoji icons; no glow, pulse or blur effects; a solid download progress
  bar. The 3D viewer uses a grey grid and domain outline with small "Inlet", "Outlet" and "Symmetry"
  labels. Labels, headings and buttons use sentence case instead of uppercase or Title Case, and
  warnings no longer use "CRITICAL" or exclamation marks. The trust verdict and run-status pill read
  "Usable, with warnings" and "Diverged (iteration 812)". Monospace is kept for code, logs, paths and
  coordinates; numbers in tables and cards use tabular figures.
- **Studio colours.** Status colours have one shade each (green, amber, red, blue for running) and are
  used only for state. Decorative sky, indigo, violet and pink are gone: preset and location chips,
  force pills and "meshed"/"queued" badges are neutral, and a finished-but-not-converged run is amber.
  Charts, force arrows and STL files use one colour-blind-checked palette with fixed meanings in every
  view (downforce/lift blue, drag orange, side force aqua, pitch moment yellow) instead of neon cyan
  and pink.
- **DrivAer `fine` is not run in stage 1** of the sensitivity studies: what makes the `standard` run
  unusable does not depend on the preset, and the run would need a large-memory node. Recorded with
  the reason in `benchmarks/README.md` §9.

## [1.8.0] - 2026-12-06

### Security
- **Saved cluster password is encrypted at rest on Windows.** The Studio's
  `~/.rapidfoam_cluster.json` now stores the SSH password DPAPI-encrypted (current Windows
  user, `CRYPTPROTECT_UI_FORBIDDEN`) as base64 under `password_dpapi`, with no plain
  `password` key; RapidWing's Studio reads the same field. Existing plain passwords are still
  read and are re-encrypted on the next save (next successful connect). Other platforms keep
  the plain field in the owner-only file. `/api/cluster/saved-config` still exposes only
  `has_saved_password`.

### Added
- **Opt-in split floor (`flow.ground_no_slip_start`):** when set to a coordinate (m) along
  `flow.direction`, ground boundary faces upstream of that point are split after meshing via
  `topoSet` (`patchToFace` + `boxToFace`) and `createPatch` into a `patch`-type slip boundary
  (`<ground>_upstream`, with slip velocity / zero-gradient turbulence BCs and excluded from force,
  wall-shear and y+ reports). Off by default (existing output unchanged). Enabled at `x = -2.339`
  in `benchmarks/drivaer_notchback/config.json` to match the AutoCFD5 floor boundary-layer start.
- **Tyrrell 026 ground-effect benchmarks** (`tyrrell026_ground_h0448`, `_h0224`, `_h0112`): the
  race-car front wing of Zerihan (2001) / Zerihan & Zhang (2000) over a moving ground at three
  heights up to the downforce peak, scored against the measured transition-fixed CL and CD. The wing generator (`benchmarks/wing/generate_stl.py`) now also builds wings from
  tabulated profiles in `benchmarks/wing/profiles/`, spline-smoothed through the published points
  with a ladder-triangulated end cap. Not yet run on the cluster.
- **`tyrrell026_freestream` benchmark:** the same Tyrrell 026 wing in free air (750 mm above the floor,
  h/c = 3.36, as tested), scored against the thesis's transition-fixed lift curve and drag polar (Fig. 20):
  CL 0.69, CD 0.0285 at the reference incidence. It is the measured free-air partner of the ground-effect
  cases and is meant to replace the theory-estimate `naca0012_wing_a8`. Not yet run.
- **Double-element wing benchmarks** (`zerihan_double_datum_h0395`, `_datum_h0158`, `_low_h0395`):
  the Tyrrell 026 main element + flap of Zerihan (2001) in ground effect, from the published coordinates
  (Tables 3 and 4), scored on the measured downforce and drag with height (Figs. 36b and 38a). They test
  slot flow and narrow-gap meshing. The data are free-transition only, a known mismatch with fully
  turbulent k-omega SST. The wing generator now builds multi-element wings (`generator.elements`: one
  STL per element from profiles sharing one frame, optional flap deflection about a pivot, one
  ride height for the whole wing). Single-element output is unchanged. Not yet run.
- **`benchmarks/plot_benchmarks.py`** redraws each benchmark's `convergence.png` and
  `validation_summary.png` from the recorded `results.json` files and the cases' force histories,
  using the same reading, symmetry scaling, scored basis (`force_parts`) and averaging window as
  `evaluate`. The plots were previously drawn by a script outside the repository.

### Fixed
- **Benchmark scoring refuses a case run at other conditions.** `run_benchmark.py evaluate` forms
  coefficients from the reference's dynamic pressure, so a case generated before a benchmark's speed or
  viscosity changed would have been mis-scored silently. It now compares the case's `flow.velocity` and
  `fluid.nu` with the reference conditions and stops with an error (exit 2) on a mismatch.
- **Ahmed benchmark stilts were in the wrong place.** The rear pair sat 200 mm from the base instead
  of 372 mm (both Ahmed et al. 1984 and Meile et al. 2011, Fig. 1: 202 mm and 672 mm behind the nose),
  so the recorded Ahmed results came from the wrong geometry. `benchmarks/ahmed/generate_stl.py` now
  uses z = 0.372 / 0.842 m (regression test added); the four Ahmed cases are being re-run and their
  old `results.json` files are marked as superseded in the README.
- **Ahmed references corrected against the papers.** 35° was scored on 0.260, which is Ahmed's 30°
  low-drag value; 25° used an undisclosed average (0.292). Both are now scored on Meile et al. (2011)
  at the same 40 m/s (Cd 0.299 at 25°, 0.279 at 35°), with Ahmed's Fig. 4 readings (≈ 0.285, ≈ 0.258)
  kept as a range. 0° and 12.5° cite the exact figure/table. README claims with no source (RANS accuracy
  bands, base-pressure bias) were removed and the convergence wording now gives the real downforce swing.
- **Tyrrell 026 reference read-offs corrected**: CL 0.91 (was 0.92) at h/c 0.448 and 0.81 at h/c 0.671,
  re-checked against the thesis's Figure 21.

### Changed
- **Validation summary chart covers every scored benchmark** (`benchmarks/plot_benchmarks.py`): a
  2 × 3 layout. Top: Ahmed drag, Tyrrell downforce and, new, the Zerihan two-element wing's
  downforce against height (measured curves and bands for both flap settings, our runs as
  points). Bottom: drag of both wings, the DrivAer car (lift drawn hatched, reported not scored)
  and the NACA checks in their own panel. Bars now start at 0 % (they started at 55 %, which
  exaggerated differences); the NACA plausibility checks (found from their reference sources) are
  drawn grey with a lower-case verdict so they do not read as wind-tunnel validation. The Ahmed panel
  reads slant angles and sources from `reference.json`, draws each scored source and the runs scored
  against it as separate lines, and shows Ahmed 1984's unscored 25°/35° values as hollow points.
  The Tyrrell panel puts free air behind an axis break, not joined to the ground heights; the flap
  curve is broken at Zerihan's flow-regime jump and the runs are drawn as unjoined points. Labels
  are green only for PASS, and legends give the measured mean y⁺ instead of "y⁺ ~ 1". A value inside its band from a run that is not usable is labelled "in band, run not
  usable", never PASS. (A scorecard layout was tried in `e2d083e` and reverted to this style.)
  Convergence plots added for the four new benchmarks.
  `benchmarks/README.md` gains a Stage 1 results table (§9) and the DrivAer prism-layer depth.
- **Recorded the three Zerihan double-element wing benchmarks and DrivAer notchback (`standard`):**
  all three double-element wall-resolved runs converged (18.7–20.4 M cells, 777–1156 iters,
  `usable=True`) and each missed one tolerance band (`datum_h0395`: Cl −9.0 % pass, Cd +20.6 %
  fail; `datum_h0158`: Cl −12.2 % fail, Cd +11.4 % pass; `low_h0395`: Cl −4.4 % pass, Cd +31.0 %
  fail; height/flap Cl ratios match free-transition measurements within 3.5–4.8 %). DrivAer
  notchback (`standard` preset, split floor at `x = -2.339 m`, 21.8 M cells, 15.1 h) gave whole-car
  Cd = 0.2775 (+8.8 % vs 0.255, within ±10 %; unscored lift +0.074 vs +0.087) with drag settled
  (±0.35 %) and lift oscillating (±7.5 %, `completed`), but failed `usable` due to local skewness
  (15.95), open touching sub-assembly patches and 5,628 self-intersections in the workshop STL.
- **Ahmed 0° and 12.5° benchmarks run at their reference's conditions:** 60 m/s with ν = 1.46 × 10⁻⁵ m²/s
  (Re_L = 4.29 × 10⁶, as in Ahmed et al. 1984, their only source) instead of 40 m/s. 25° and 35° stay at
  40 m/s, the speed of their scored reference (Meile et al. 2011).
- **Ahmed 35° benchmark** may run up to 4500 iterations (was 3500) with a 20 h walltime.
- **`fine` preset grades aspect ratio for y+ ~ 1 stacks:** mesh-verdict band `max_aspect_ratio` good 500,
  caution 1000 (checkMesh's own limit) instead of 50/100, which a 15 µm layer on a 1.25 mm face already
  exceeds. Other bands are unchanged; a user-set `mesh_quality.verdict_bands` is left alone.
- **`fine` preset relaxes the layer-pass gate for thin prisms:** `minDeterminant 1e-6`, `minVol 1e-20`
  and `minTetQuality -1e30` in `mesh_quality.layering_relaxed`. The default checks rejected the flat
  y+ ~ 1 prisms (55 % of faces layered on a wing in ground effect, none on the ground, against 92 %).
  Only the layer pass changes; the castellate/snap pass and the angle and skewness limits keep their
  values, and keys the user sets win. `fast` and `standard` output is unchanged.
- **Tyrrell 026 benchmarks use a wall-resolved mesh:** 26 prism layers from a 15 µm first layer
  (expansion 1.15, mean y+ 1.5–2.0 on the wing) on wing and endplates, and on the moving ground in the three
  ground-effect cases, with the same thin-prism layer gate and a 16 h walltime. Diagnostic runs on
  this mesh reproduced the measured rise in downforce from h/c 0.224 to 0.112, which the
  wall-function mesh did not. The four cases are to be re-run; tolerances are unchanged.
- **Tyrrell 026 benchmarks re-run and recorded on the wall-resolved mesh** (generated at `8cedbc8`):
  CL 9.9–10.8 % low at all four heights including free air, while the lift rise with ground proximity
  matches the measured ratios within 0.7 %; h/c 0.224 passes (CL −9.9 %), the other three fail.
  The profile, incidence, heights and coefficient definitions were checked against the thesis.
  The README test-matrix rows for these four cases, overwritten by mistake in `8cedbc8`, are restored.
- **Ahmed 0°, 12.5° and 35° re-run and recorded** with the corrected stilt position (0° and 12.5° at
  60 m/s): body CD +7.3 %, +9.6 % and +1.0 %, all within tolerance. None met the convergence rule
  before its iteration cap (drag settled, downforce oscillating 1–4 %), so they are recorded as
  `completed`. 12.5° was a narrow fail at 40 m/s (+12.3 %); that value stays in the README.
- **`benchmarks/plot_benchmarks.py`** reads each run from the `case_dir` recorded in its `results.json`
  (re-runs live in folders such as `bench_ahmed_0deg_60ms`), adds a Tyrrell 026 panel (lift from free
  air into ground effect) to `validation_summary.png`, and labels errors with their sign: the Ahmed
  labels showed |error| as positive, so 25° read +0.9 % instead of −0.9 %. All plots redrawn.
- **Benchmark README split into two parts:** a plain-language overview (what is tested, results at a
  glance, what they mean, what is still open, a short glossary) followed by the unchanged detailed
  report. Section numbers and links are kept.
- **`drivaer_notchback` full-car benchmark** (AutoCFD5 case 2a: Ford Open Cooling DrivAer,
  closed cooling, static floor and wheels, full model): scored on whole-car Cd = 0.255 +-10 %
  (Hupertz et al. 2021, as quoted in DrivAerML Table 1); lift reported, not scored. The geometry
  is not in git: `benchmarks/drivaer_notchback/prepare_geometry.py` downloads and splits it into
  body, wheels and plinths. Benchmarks can now declare `"geometry": {"external": true, ...}`, and
  generation then names the prepare script when the files are missing. Not yet run.
- **Sensitivity studies on the benchmarks** (`benchmarks/sensitivity.py`, `benchmarks/sensitivity/*.json`),
  organised in three stages: Stage 1 (`kind: "presets"`) runs the shipped `fast` / `standard` /
  `fine` presets with no benchmark-specific layer or mesh-quality overrides across Ahmed 25°,
  Tyrrell h/c 0.112, Tyrrell free air and DrivAer notchback (scored against each benchmark's own
  tolerance alongside cells and wall-clock hours); Stage 2 (`kind: "variants"`) tests targeted
  candidate defaults (`layers_tyrrell026_h0112`, `defaults_ahmed_25deg`); Stage 3 (`kind: "grid"`)
  runs three-mesh Richardson/GCI studies (`grid_ahmed_25deg`, `grid_tyrrell026_h0112`). Questions
  and thresholds are fixed in each study file before running. `run_benchmark.generate_benchmark_case`
  gains `config_overrides` (`merge_config`; `null` deletes a key). Set up, not run yet.
- **Main README corrected after an independent audit:** no `test.foam` marker is written (open a
  case with `touch case.foam` or `paraFoam`); `case_name` defaults to `my_case`; `--json` covers
  forces, convergence, mesh, y+ and surface only; ground-effect trend "within 1 %"; Ahmed downforce
  ε 1.1–4.2 %; wall-resolved wing advice points to the tested benchmark layers rather than `fine`;
  the *Bad* Ahmed/4412 ratings are explained by layer coverage below 50 %; wake-length defaults,
  example-config scope and the Node version (20+) corrected. The configuration table gains the
  mesh-size, layer, y+ target, ground-layer, monitor, `write_interval` and `parallel.method` keys.
- **Double-element Zerihan benchmarks use the wall-resolved mesh** (`zerihan_double_datum_h0395`,
  `_h0158`, `zerihan_double_low_h0395`): the same 26 layers from a 15 µm first layer, ground layers
  and relaxed layer gate as the Tyrrell 026 cases, so single- and double-element results share one
  mesh recipe (a test now pins this). Not run yet; tolerances unchanged.
- **Main README validation section brought up to date:** all ten recorded benchmarks (the four
  wall-resolved Tyrrell 026 runs and the re-run Ahmed cases at their current references), the
  9.9–10.8 % Tyrrell lift shortfall with the matching ground-effect trend, and the mesh-quality
  limitation now covering nine of ten *Bad* meshes. It previously showed stale Ahmed values.
- **Benchmark README rewritten as a validation report** (`benchmarks/README.md`): scope and
  case classes (validation / theory estimate / regression check), a test matrix citing the figure
  or table behind each reference value, the experimental facilities and their stated measurement
  uncertainty, the numerical method as generated (schemes, solvers, boundary conditions, mesh), the
  convergence and scoring definitions, a results table, limitations (no grid study yet), and
  numbered references with DOIs checked against Crossref. Added `benchmarks/references.bib`
  and DOIs in the `reference.json` sources.
- **`naca4412_ground_h015` relabelled as a regression check.** Its reference (CL 1.25, ±25 %) is an
  estimate, not a measurement; `reference.json` no longer cites Zerihan & Zhang (2000), whose data
  is for a different wing, and the README says a pass does not show accuracy.
- **`naca0012_wing_a8` reference labelled as a theory estimate** (2D section data + lifting-line), not a
  3D measurement, with a note that its Cd reference (0.044) is probably high (≈ 0.030–0.035 estimated).
  Reference values, tolerances and the recorded result are unchanged.
- **Benchmarks re-run** at `31450a0` (16 h walltime) and re-recorded: NACA 0012, Ahmed 25° and
  NACA 4412 pass and converge; Ahmed 0° is within tolerance (+9.3 %), 12.5° (+12.4 %, ±12 %) and
  35° (+10.6 %, ±10 %) narrowly fail; all three stopped at `endTime` with settled drag but an
  oscillating downforce. Five of six meshes are rated Bad for local defects (thin-appendage layers,
  near-zero determinants); the README limitation now says so.
- **Ahmed benchmarks are scored on body-only forces.** Ahmed et al. (1984) and Meile et al.
  (2011) both subtracted the stilts' tare drag from their measurements, but `evaluate` compared
  them with the total (body + stilts), over-stating Cd by ≈ 0.026 (9–11 %). `reference.json`
  gains `reference.force_parts` (Ahmed: `["ahmed_body"]`); `evaluate_benchmark` then sums those
  per-part force objects for `cd_sim` / `cl_sim`, reports the total as `cd_total` and the basis as
  `force_basis`, and fails with `force_basis_error` if a listed part is missing instead of
  falling back to the total. The stilts are still meshed and solved. Corrected the Meile notes
  ("with stilts") and the 35° ground-plane note (the configs use a fixed floor).
- **Convergence monitor reports full-model forces.** On symmetry-plane cases the monitor used to
  print and save the raw half-model `force.dat` averages (e.g. downforce 211.0 N where the
  summary said 422.1 N). Its CONVERGED / DIVERGING / progress lines and `monitor_status.json`
  (`drag_N`, `downforce_N`, divergence `value` / `reference`) are now scaled with the same rule
  as `evaluate_case`, and the file gains `symmetry_factor`. Detection reads the case's
  `case_config.json` (mesh boundary fallback; 1.0 when unknown). Convergence and divergence
  decisions are unchanged. Only newly generated cases get the new monitor script.
- **Mesh-quality verdict no longer rates normal snappyHexMesh meshes "Bad".** Concave cells
  are now judged as a fraction of all cells (`mesh_quality.verdict_bands.concave_cells`
  default `good 0.03`, `caution 0.10`; previously any concave cell was a concern), because
  `checkMesh -allGeometry` always flags snappy's 2:1 refinement-transition cells. A
  "Failed N mesh checks" count only forces "Bad" when it is not explained by graded metrics
  (concave cells, small determinant / interpolation weight / volume ratio, highly skew faces);
  listed face-pyramid, decomposition-tet and non-orthogonality errors still do. Calibrated on
  48 real RapidFOAM meshes (3-element wing, ~4.1 M cells): 2.2–2.5 % concave cells on every one;
  verdicts went from 48 "Bad" to 44 "Marginal" (near-zero determinant in 11–92 cells, skewness
  just over 4) and 4 "Bad" (negative-volume decomposition tets). The checkMesh parser now also
  reports "highly skew face(s)" among the failure reasons. The old default band
  `{good: 0, caution: 0}` — present in every previously generated `case_config.json` — is
  treated as legacy and replaced by the fraction default, so existing cases are re-judged
  correctly; for a strict gate set a tiny positive caution, e.g. `{good: 0, caution: 1e-6}`.

## [1.7.1] - 2026-10-25

### Changed
- **Engineering baseline**: CI now gates ruff `E/W/F/I/B` (94 findings cleared), coverage
  (`coverage report --fail-under=65`, ~70% baseline) and runs an informational `mypy` pass
  (pinned `<2` for the py3.9 floor) over `core`/`meshing`/`casegen`; Python 3.14 joined the
  matrix; `tests/golden/regenerate.py` regenerates the snapshots byte-for-byte on demand.
- **Single config read path**: the force summary, `--compare`, symmetry detection and the
  monitor resolve case configs through `core.caseconfig` — `overrides` are applied and the
  effective `case_config.json` snapshot wins over an explicit path, matching the
  y+/mesh/surface readers. Adds the `caseconfig.AxisConfig` typed accessor.
- **Single convergence-monitor kernel**: `runtime/convergence_monitor.py` is the only copy of
  the force-parsing/convergence/divergence/stop logic; `postproc/convergence_monitor.py` is a
  thin CLI wrapper, and a parity test pins the generated cluster script to the kernel.

### Fixed
- Symmetry detection now resolves exactly one authoritative config: a raw config's
  `symmetry_plane` can no longer override a full-car `case_config.json` snapshot, and a
  symmetric `case_config.json` in the caller's cwd can no longer double an unrelated case's
  forces. Case-scoped config reads also stop falling back to `./case_config.json` when a
  case directory or explicit path was supplied.
- A running case's SLURM job no longer hijacks a finished sibling whose name starts with it
  (`alpha_run` vs `alpha_run_fast`): the archive pinned the finished case to "Solving" even
  though its log ended with `End` and its forces had converged, and `is_case_running` (the
  exists/running dialog) had the same prefix-match flaw.
- `mesh_regions` per-surface levels and layer overrides now actually reach the emitted
  `snappyHexMeshDict`; a layers-only region no longer raises `KeyError` during generation.
  Auto-sized per-part levels start from the preset (or an explicit user override) as a
  floor rather than the merged auto-raised level, so one small part no longer refines
  every part.
- `GET /api/case/check-exists` validates the case name like every other case endpoint.
- `mesh_quality.relaxed` overrides are validated as finite numbers.
- `fieldMinMax` reductions are ordered by numeric write time (was lexical, so `10` sorted
  before `2` and an older extremum could win).
- Finished download-progress entries are pruned after 15 minutes so the registry cannot grow
  without bound.

## [1.7.0] - 2026-10-15

### Added
- **First-layer coverage metric**: the pipeline now preserves snappyHexMesh's
  `nSurfaceLayers` field (into `meshDiagnostics/`, before the processor
  directories are removed) and `read_forces.py --mesh` plus the Studio mesh
  panel report the **fraction of wetted faces that carry a prism layer at all**
  — the number that predicts the y+ tail, which snappy's per-patch average
  cannot show. The parser handles the ASCII and binary field layouts (validated
  offsets, fails safe to "unavailable") and the remote telemetry bundle fetches
  the field base64-encoded. New cases get the metric; older cases show it as
  unavailable until re-meshed.
- **Studio telemetry surfacing**: data the backend already parsed but never
  showed is now rendered — the **per-equation solver table** (final residual,
  linear iterations, solver name, converged flag from `solverInfo.dat`), the
  **pressure-vs-viscous component history** chart (per-iteration force and
  moment contributions, the moments one legend click away), the per-patch
  **first-layer coverage** column plus the layer **histogram** and realised
  stack thickness in mm, and the quantitative `surfaceCheck` stats line
  (vertices, triangle quality, edge-length range).
- **Divergence guard**: the background convergence monitor now also detects
  blow-ups — when a force exceeds 50x the median of its trailing 50 iterations
  it writes `stopAt writeNow;` and lets the solver exit cleanly. Measured on the
  two crashed aero-map cases this triggers ~110–220 iterations before the
  floating-point exception, preserving the state for diagnosis instead of
  losing every result since the last write. Exposed as `--blowup-factor` on the
  standalone `rapidfoam-monitor`; the per-case generated monitor uses the
  rolling-median rule with the 50x default. The stop message prints the solver
  remediation ladder (correctors 3 → U 0.6 → upwind `div_U`), documented in a new
  README **Solver Stability & Divergence** section together with the
  restart-after-divergence caveat.

### Changed
- **Mesher robustness retune (stability-first)**: the two-pass layering gate
  (`mesh_quality.layering_relaxed`) is now a *bounded* relaxation of the main
  gate — default `{maxNonOrtho 65, maxBoundarySkewness 22, maxInternalSkewness
  5, maxConcave 82}` (was `{maxNonOrtho 80, maxInternalSkewness 8}`). Measured
  on a full aero-map (24 cases, ~10M cells each), the old gate pinned the final
  mesh at ~80° non-orthogonality with skewness up to ~14 and a "Bad" verdict on
  every case; the bounded gate keeps the final mesh around the practical
  good/caution bands while keeping as much layer coverage as quality allows.
- **Refinement-transition smoothing**: `nCellsBetweenLevels` is now 3 in every
  fidelity preset (was 2) so refinement-level jumps get an extra buffer cell —
  a measured mesh-quality comparison showed non-orthogonality drop from ~80 to
  ~70 at ~12% more cells.
- **Bounded layer thickness**: `layers.maxFaceThicknessRatio` default 0.7 → 0.5
  limits layer-induced skewness (a full car case measured max skewness 14.4 at
  0.7). The y+ ~30 first layer still builds at standard surface resolution, and
  `layers.y_plus_fit` can still raise the ratio (up to 0.8) when a case needs
  target matching.
- **Single tuning source**: the snappyHexMesh quality tiers now live in
  `meshing/quality.py` (`QUALITY_LIMITS`, `RELAXED_LIMITS`, `LAYERING_LIMITS`,
  `resolve_quality`). `DEFAULT_CONFIG` and the snappy writer consume the resolved
  profile instead of duplicating hard-coded fallbacks, so the emitted
  `meshQualityControls` can no longer drift from the documented defaults.
- **Backflow-robust outlet boundary conditions**: the outlet now uses
  `pressureInletOutletVelocity` for `U` (was `inletOutlet` with a dead-end zero
  velocity on backflow) and `inletOutlet` with the freestream value for `k` and
  `omega` (was `zeroGradient`). Large vehicle wakes routinely reverse the flow
  near the outlet during development; the new pair is the standard robust
  external-aero choice and cannot stall reverse flow at the boundary.
- **Physics guardrails**: validation now warns when `turbulence.model` is not
  kOmegaSST (the default wall functions and y+ presets assume k-omega) and when
  `turbulence.intensity` is written as a percentage (0.5) instead of a fraction
  (0.005).
- **Layer-coverage telemetry recalibrated**: coverage is now tiered instead of a
  binary "dropout at < 90%" hard failure. A real multi-part car measures ~3.3–6.1
  of 8 layers (41–76%): a full stack (≥ 90%) is healthy, a partial stack (50–90%)
  is a warning, and only below 50% is hard dropout. The realised y+ remains the
  authoritative near-wall check, and the bands are tunable per case with
  `mesh_quality.verdict_bands.layer_coverage` (`{good: 0.9, caution: 0.5}`).
- **Expert-settings guardrails**: validation now covers the numeric sections that
  were previously unchecked — `relaxation` factors (error ≤ 0, warn > 1),
  `simple.nNonOrthogonalCorrectors`/`consistent`, `linear_solvers` tolerance and
  `relTol`, `snap` ranges/flags, `parallel.method` (warn on non-standard names),
  `feature_extract.includedAngle`, `layers.featureAngle`/`slipFeatureAngle`,
  `potential_flow.nNonOrthogonalCorrectors`, the main `mesh_quality` limits (a
  typo used to fall back silently), `vehicle` ranges/consistency, and
  `grid_study` levels/thresholds/SLURM list lengths. `solver.write_interval >=
  end_time` now warns (no intermediate write, so a crash loses the whole run).
- **checkMesh targets for two-pass cases**: the mesh-quality report now judges the
  final mesh against the layering pass gate (`mesh_quality.layering_relaxed`)
  instead of the stricter main gate, because the second pass is what actually
  bounds the final mesh. A designed 65° final mesh no longer reads as
  "violates <= 60"; single-pass cases keep the main gate.
- **Studio ↔ backend sync**: the expert-override fallback map and the static
  hints now match the shipped presets — expansion 1.15/1.10/1.10 (was 1.2/1.2/
  1.10), the bounded 65/5 layering gate in the two-pass hint, `fine` described
  as low-y+ wall-function-bridged (not wall-resolved), and the mesh panel
  explains the coverage tiers plus the first-layer metric. New
  `test_studio_config_sync.py` cases lock the preset endpoint, the JS fallback
  map and the quoted hint values against `FIDELITY_PRESETS`.
- **Layer-coverage campaign result (same-geometry A/B, 9 full-car runs)**:
  `expansion_ratio` 1.15 → 1.1 in the `standard` preset is the only tested lever
  that lifts full-stack layer coverage (44% → 50%) at unchanged quality
  (skewness 4.94, non-ortho 65, y+ 32.1/404, no new failed checks). Falsified:
  `min_thickness_ratio` 0.30/0.25 (no gain), `maxThicknessToMedialRatio` 0.4
  (coverage *down*, y+ up), `maxFaceThicknessRatio` 0.8 (inert), and
  `nBufferCellsNoExtrude`/`nSmoothDisplacement` (silently doubled the first-layer
  y+ to 62 — keep both at 0). Measured acceptance criterion: full-stack coverage
  ≥ 50% removes a 2–4% downforce bias; the residual mesh-to-mesh scatter at
  standard fidelity is ~1.3%.

## [1.6.0] - 2026-09-29

### Added
- **Boundary-layer thickness coverage**: the mesh-quality report (`read_forces.py
  --mesh`, the Studio Mesh Quality panel) now shows snappy's realised layer
  *thickness* percentage alongside layer-count coverage, and flags a full-but-thin
  stack (count ≥ 90% but thickness < 70%) as a warning — realised y+ remains the
  authoritative near-wall check. The Studio mesh endpoint also now reads the
  two-pass `log.snappyHexMesh.layering` log (boundary-layer coverage was blank for
  two-pass cases).
- **Two-pass layering (opt-in)**: `layers.two_pass` runs `snappyHexMesh` twice —
  pass 1 castellates + snaps (no layers), pass 2 adds layers only with the quality
  gate relaxed (`system/snappyHexMeshDict_layering`), which avoids snappy's
  undo iterations stripping the prisms. Validated on a crude 144-triangle test
  body: `geometry` patch coverage **65% → 92.6%** (5/5 layers). The disabled gate
  is aggressive — it produced max non-orthogonality 115 and skewness 30 — so the
  layering limits must be tapered back toward the normal values with `checkMesh`
  before use. Described in the README Mesh Quality section.
- **Graded background mesh (opt-in)**: `mesh_params.grading` (default `"off"`)
  can derive a per-axis `blockMesh` `simpleGrading` toward the ground and
  symmetry planes — coarsening *away* from the body while keeping the near-body
  cell at the base cell size; the flow/wake axis stays uniform. `"auto"` uses
  `mesh_params.grading_ratio` (default 3.0) and `[gx, gy, gz]` sets explicit
  ratios, and the CLI dry-run reports the grading and cell reduction. It is
  **off by default**: validated on a real case (OpenFOAM v2606, local WSL), it
  trims ~10–30% of the final cells but raises non-orthogonality/aspect ratio
  (e.g. max non-ortho 64.5→68.3, aspect 26→45 at ratio 3.0), so it is opted into
  only when a cell budget matters more than mesh quality.
- **Surface-integrity reporting**: the generated `Allrun`, `Allrun.parallel` and
  `run.sh` run `surfaceCheck` on every STL *before* meshing and write
  `log.surfaceCheck`. `rapidfoam.postproc.surfacecheck` parses it (closure/open
  edges, self-intersection count, illegal triangles, unconnected parts,
  normal-orientation zones, triangle quality/edge lengths) into a
  Good/Concern/Bad verdict, shown in a new **Surface Integrity** Studio panel and
  via `read_forces.py --surface` (exit 0 ok, 2 concerns) and
  `GET /api/telemetry/surface`. A symmetry half model is open along the cut by
  construction and is exempt from the closure requirement.
- **Optional enforcement**: `surface_check.enforce` (default **false**) makes the
  pipeline *abort* on leaking/self-intersecting/illegal geometry. Off, the check is
  report-only and never stops the run; when enforcing, symmetry and
  `surface_check.allow_open` are exempt from the closure check.
- New `surface_check` config section (`enabled`, `enforce`, `check_self_intersection`,
  `allow_open`, `max_illegal_triangles`, `max_unconnected_parts`), validated and
  documented.

### Changed
- **Mesh auto-heuristics default off**: `mesh_params.auto_size` and
  `mesh_params.auto_feature_angle` now default to **false**, joining background
  `grading` (off). The generated mesh is the plain fidelity preset by default —
  predictable and quick to reason about — and the heuristics are opted into only
  when a geometry needs small-feature refinement or a derived feature angle.
- README gains a **Mesh Quality & Remediation** section mapping `checkMesh`
  findings to the single knob to adjust, plus the "never bad rather than always
  optimal" rationale.
- **Near-wall y+ presets retuned to best practice**: `fast` y+ ~50 / 5 layers,
  `standard` y+ ~30 / 8 layers (was y+ ~10, which sits in the buffer layer), and
  `fine` y+ ~1 / 20 layers at growth 1.1. Each preset now sits in a valid
  k-ω SST regime (log layer or viscous sublayer) rather than straddling the
  buffer layer.
- **`layers.min_thickness_ratio` removed**: `minThickness` is always the full
  first layer (the quality-gate behaviour the old default already used), dropping
  a fence-sitting knob.
- **Architecture refactor**: the package is now split into bounded contexts —
  `core/` (axes, faces, fields, FoamFile primitives, config, caseconfig),
  `geometry/` (STL I/O + stats), `meshing/` (presets, domain, sizing, grading,
  layers, `MeshPlan`, writers, pipeline), `casegen/` (builder + case writers),
  `runtime/` (scripts copied to cases/clusters), `postproc/` (measurement) and
  `web/` (app, routers, services). Config reads go through one override-aware
  `core.caseconfig`; mesh derivation goes through the immutable `MeshPlan`; the
  web server is split into routers/services. The old compatibility shims
  (`geometry.py`, `writers/*`, `web/server.py`) are removed and the
  `rapidfoam-studio`/`rapidfoam-web` entry points target `rapidfoam.web.app`.
- **Studio launcher module moved**: use `python -m rapidfoam.web.app`;
  `rapidfoam.web.server` no longer exists. The `rapidfoam-studio` /
  `rapidfoam-web` console scripts are unchanged.
- **SLURM walltime/memory follow the fidelity preset**: `time`/`mem_per_cpu` are
  applied from the preset unless set explicitly — in the CLI, the shipped
  config, and the Studio (which no longer emits defaults that overrode the
  preset). `standard` memory is now `2G`.
- **Full-car symmetry**: a config with an explicit non-symmetry face list is no
  longer treated as a half model just because `symmetry_plane` is present; the
  Studio omits `symmetry_plane` when the field is left blank.
- **New Studio controls**: boundary patch names, surface-integrity check,
  vehicle geometry (persisted to the case config), background grading and
  two-pass layering.

### Fixed
- The `surfaceCheck` enforce gate now recognises an explicit symmetry face (not
  only `symmetry_plane`), so a default half model is exempt from the closure
  check instead of aborting on its legitimate cut.
- Remote telemetry now fetches `log.surfaceCheck`, so the Surface Integrity
  panel populates for cluster cases.
- Telemetry reference values honour the `overrides` block, and the CSV export
  emits the full history instead of the downsampled UI series.

## [1.5.0] - 2026-09-28

### Added
- **Mesh-quality verification**: `rapidfoam.postproc.checkmesh` parses the `checkMesh` log and snappyHexMesh's per-patch layer tables, reporting non-orthogonality, skewness, aspect ratio, cell volumes, concave cells, cell types, boundary-patch closure and boundary-layer coverage. Exposed via `read_forces.py --mesh` (exit 0 ok, 2 concerns) and a Studio **Mesh Quality** panel.
- **Tiered mesh-quality verdict**: each metric is judged against CFD-practical good/caution bands (independent of snappy's give-up limits) and rolled up into a Good/Usable/Marginal/Bad verdict, downgraded to Bad on any hard failure. Configurable via `mesh_quality.verdict_bands`.
- **Realised y+ cross-reference**: the Studio mesh panel reads the `yPlus` function object and reports per-patch realised y+ against `layers.y_plus_target`, flagging dropout and missed targets in the same view as layer coverage.
- **Config-form merge**: the Studio now merges form edits over the loaded config instead of rebuilding it, so unknown/future fields and comment keys survive edits and JSON round-trips. Exposes `feature_extract.includedAngle` and `slurm.cpus_per_task`, and sources the fidelity-card cell/time text from the server presets.
- **Geometry-aligned feature extraction**: when the derived `resolveFeatureAngle` sharpens detection, `surfaceFeatureExtract`'s `includedAngle` is raised to match (`180 - resolve`) so explicit `.eMesh` edges and snappy's implicit snapping agree; an explicit `includedAngle` still wins.

### Changed
- **`stl/` and `cases/` are fixed project conventions**: the half-wired `stl_dir`/`case_dir` config fields (honoured by the CLI, ignored by every Studio endpoint) were removed.
- `nSmoothThickness` default raised 10 -> 15 for more stable layer thickness on curved surfaces.

### Fixed
- **Half-model patches no longer flagged as open leaks**: checkMesh reports a symmetry-cut body patch as "non-closed"; the report now suppresses open-patch findings on symmetry cases (only a full model can leak) and treats `ground`/`farField` as domain boundaries.
- **`min_thickness_ratio` default reverted to 1.0**: a measured before/after showed the 0.5 default kept poorly-conditioned partial prisms (layer coverage 2/2 -> 1/2, aspect ratio 20.8 -> 62.4, determinant -585x), so the all-or-nothing floor is restored as a quality gate; the knob remains for deliberate per-case use.

## [1.4.0] - 2026-09-26

### Added
- **Feature-based mesh auto-sizing**: STLs are analyzed in a streaming pass for triangle edge statistics (`EdgeStats`); `compute_mesh_params` widens snappy surface/edge refinement so the smallest geometry feature (robust low-percentile edge, or thinnest extent) is resolved with a configurable number of cells, capped by `max_surface_level` to bound the cell budget. Never coarsens the fidelity preset; toggle with `mesh_params.auto_size`, tune with `feature_percentile`, `feature_cells`, `max_surface_level`. The CLI reports the detected feature size and resulting finest surface cell, and the Studio layer preview reflects it live.
- **Geometry-derived `resolveFeatureAngle`**: a streaming dihedral (normal-angle) histogram (`FeatureAngleStats`) is built from each STL and used to derive the snappy feature threshold, so subtle creases are snapped while smooth tessellation is not. Only ever sharpens detection (never looser than the preset). Tune with `mesh_params.auto_feature_angle`, `crease_percentile`, `feature_angle_ratio`, `crease_angle_floor`.
- **Near-wall y+ verification**: `rapidfoam.postproc.yplus` reads the `yPlus` function object output and compares per-patch averages against `layers.y_plus_target`, regime-aware for wall-function vs. wall-resolved targets. Exposed via `read_forces.py --yplus` (exit 0 met, 2 missed) and summarised in the standard force output.
- **Studio auto-sizing controls**: Auto-Sizing On/Off, Cells Across Smallest Feature and Max Surface Level controls in the mesh override section, with the detected feature and derived feature angle shown next to the layer preview.
- `stl_analyze_full()` unified streaming inspector (solid name, triangle count, bounding box, edge and crease-angle statistics); `stl_info()` and `stl_analyze()` delegate to it.
- `mesh_params.auto_size`/`max_surface_level`/`feature_cells`/`feature_percentile` and `mesh_params.auto_feature_angle`/`crease_percentile`/`feature_angle_ratio`/`crease_angle_floor` documented in the config example and validated.

### Fixed
- **Missing STL before generate/submit**: the cluster upload path silently skipped STLs absent from local `stl/`, shipping a config with missing (or stale) geometry that only failed on the cluster. Every referenced STL is now validated up front with a clear 400, and the upload loop errors instead of skipping.
- **Auto-sizing preview stale on geometry change**: `updateDomainBoxVisualization` fetched the domain-box payload (which carries the layer/auto-size preview) but only updated the 3D viewer, so changing the STL left the preview stale; it is now rendered from the same response.
- **Ground-layer clearance consistency**: the guard measured clearance against the raw `ground_plane` while the mesh places the road at `ground_plane - GROUND_EMBED`; both now share the constant.
- **`potentialFoam` failure visibility**: a failed init is logged as a visible warning in `Allrun`, `Allrun.parallel` and `run.sh` instead of being silently swallowed.
- **Layer/cell size sanity**: validation warns when an absolute first-layer thickness exceeds half the finest surface cell (which makes snappy drop boundary layers silently).

### Changed
- **Wall-treatment labelling**: the `fine` preset targets y+ ~ 1 but uses Spalding-bridging wall functions, so it is now described as "wall-function-bridged at low y+" rather than wall-resolved. Added a README "Near-Wall y+ & Boundary Layers" section covering the sizing chain, wall-treatment tiers, and the flat-plate `u_tau` caveat.

## [1.3.0] - 2026-09-25

### Added
- **Front-end test harness**: JSDOM + `node:test` suite under `tests/js/` covering the Web Studio browser logic (`npm install && npm test`).
- **Telemetry error surfacing**: a visible banner and pill state now explain why telemetry is unavailable (e.g. HTTP 500) instead of silently showing an empty run.

### Fixed
- **Validate no longer mutates state**: the Studio "Validate" action sent no `generate_locally` flag, so the endpoint's `True` default silently overwrote `configs/<case>.json` and regenerated `cases/<case>/`. The request now sets `generate_locally: false` and the API model defaults to `false`, so a validation-only call can never write files.
- **Large (millimetre-scale) STL viewing**: the 3D viewer's fixed far plane (2000) and orbit `maxDistance` (1500) clipped models exported in mm. Both now scale with the loaded geometry bounds.
- **Telemetry auto-refresh stall**: switching the monitored case left `telemetryInFlight` set when a poll was in flight, permanently suppressing the 5 s interval; the flag is now cleared on case switch.
- **Solver-health badge false "Healthy"**: missing continuity was coerced by `Number(null) === 0` and shown as "Healthy"; the badge now requires real, finite continuity data.
- **Telemetry HTTP errors**: `pollTelemetry` ignored `res.ok` and rendered backend errors as a normal "no data" run; each fetch now rejects non-2xx responses.
- **3D flow-arrow GPU leak**: the previous arrow was removed without disposing its geometries/materials, leaking GL buffers on every parameter edit.
- **Stored XSS in the Studio**: filenames, case names and SLURM job fields were interpolated into `innerHTML` unescaped; all untrusted values are now escaped, with attributes set via `dataset`.
- **Concurrent case downloads**: the active-check and reservation were separate critical sections, so two requests could both start and corrupt `cases/<case>/`; reservation is now atomic under the progress lock.
- **Case downloads vs. SSH disconnect**: transfers now extract into a staging directory and publish atomically, so a mid-stream disconnect can no longer leave a partially written case.
- **3D viewer lifecycle**: the viewer now exposes an `available` flag (unavailable instances are treated as absent with a user-visible notice) and a `dispose()` that cancels its RAF loop, listeners, resize observer and WebGL context.
- **Symmetry telemetry on extended force files**: a non-`x/y/z` column (e.g. a magnitude) raised `ValueError` and returned HTTP 500; unknown columns now pass through.
- **`copy_stl` multi-solid merging**: the byte-copy fast path could skip rewriting all `solid`/`endsolid` lines when the first solid happened to match the target name; merging is now always honoured.
- **`iterations_per_second == 0`**: a legitimate zero rate was displayed and serialised as missing; explicit null checks now distinguish `0` from absent.

## [1.2.0] - 2026-09-18

### Added
- **y+ boundary-layer targeting**: fidelity presets carry a near-wall `y_plus_target` that is converted to an absolute first-layer thickness (flat-plate friction-velocity estimate) and written with `relativeSizes false`; `layers.relativeSizes` selects absolute metres versus fractions of the local cell size.
- **FSAE preset refresh**: geometry-relative base cell (`cells_per_length`), wall-function layer counts (fast 2, standard 3), wall-resolved fine tier (12 layers, y+ 1), distance shells as base-cell multiples, refreshed cell/runtime/SLURM estimates; ground layers are opt-in with a clearance guard and a two-layer cap.
- **Studio near-wall controls**: Auto (preset y+) mode with y+ target, ground-layer selector, live layer preview, and server-driven override placeholders.
- **Full aerodynamic telemetry**: force/moment component breakdown (total/pressure/viscous) and `Cd, Cl, Cs, CmPitch, CmRoll, CmYaw` (with Cd/Cl KPIs), coefficient chart, and CSV/JSON export.
- **Post-run reference editor**: recompute coefficients from raw forces with ad-hoc `Aref`, `lRef`, `rho`, `velocity` and `CofR` (parallel-axis shift) without re-running the solver.
- **Solver-health diagnostics**: continuity, linear-solver effort, execution time, iteration rate and ETA from `log.simpleFoam`, plus the ±0.5% convergence band on the force chart and per-panel help popovers.
- **3D aero-load view**: force/moment vectors (resultant and components) anchored at `CofR` on the geometry, with an `i/j/k` readout.
- **2D aero-load side view**: projected STL silhouette with drag/downforce arrows, pitch arc, per-element show/hide toggles and an optional center-of-pressure marker.
- **Aero balance / center of pressure**: front/rear aero load split and CoP location computed from wheelbase and static front weight percent.
- **Rapidamente branding**: team logo as the navbar mark and favicon, with Space Grotesk / Barlow Semi Condensed brand typography.

### Changed
- **Symmetry correctness**: half-model cases now project per-component (in-plane forces and the pitch moment double; side force and roll/yaw cancel) instead of a blanket ×2.
- **Representative values**: 2D/3D vectors, the breakdown table and aero balance use the trailing-window average, matching the KPI cards.
- **Cluster telemetry performance**: remote reads are batched into a single SSH command and shared through a short-lived cache.
- **Telemetry UX**: switching the monitored case clears and guards the view so stale data never appears.

### Fixed
- Boundary layers silently extruded at ~0 thickness when an absolute first-layer thickness was combined with snappy's default relative sizing; layer stack versus `minThickness` is now validated.
- Symmetry detection now treats a config without explicit `domain_faces` as a half-model (matching the generator) and falls back to the mesh boundary.

## [1.1.0] - 2026-09-17

### Added
- **Cluster Case Download**: Download finished cases from a remote SLURM cluster to the local machine, streamed as a remote `tar` archive.
- **Live Download Progress**: Per-case progress reporting with a live progress bar in the Web Studio, plus a guard against re-downloading completed cases.
- **Graceful Job Cancel**: Cancel remote jobs with an automatic write-and-reconstruct step so partial parallel results are preserved.

### Fixed
- Force coefficient parsing, cluster safety checks, and axis handling.
- Prevented progress regression during downloads and repaired Web Studio UI controls.
- 3D viewer now displays the real `geometry.stl` geometry.

## [1.0.0] - 2026-09-10

### Initial Public Release

#### Core CFD Automation Engine
- **Automated Case Generation**: Complete OpenFOAM case scaffolding (`0/`, `constant/`, `system/`) from a single JSON configuration.
- **Dynamic Wind Tunnel Derivation**: Computes virtual wind tunnel bounding boxes automatically from ASCII STL CAD bounds with upstream, downstream, roof, and lateral buffer ratios.
- **snappyHexMesh Refinement Heuristics**: Automated generation of surface refinements, explicit feature edge meshes (`surfaceFeatureExtract`), distance refinement shells, and two-stage wake refinement regions (`nearWakeBox`, `farWakeBox`).
- **Boundary Layer Inflation**: Automated prism layer extrusion settings targeting $y^+$ guidelines.
- **Mesh Fidelity Presets**: Built-in presets (`fast`, `standard`, `fine`) with predefined cell count budgets and refinement levels.
- **Symmetry Plane Support**: Half-car simulation support (e.g. `x = 0`) with automatic 2x force scaling across reports and comparisons.
- **Execution Pipeline Scripts**: Generates hardened POSIX execution scripts (`Allrun`, `Allrun.parallel`, `Allclean`, `run.sh`) with signal handling, background monitor termination, and interrupted parallel run reconstruction.
- **OpenFOAM Compatibility**: Developed and tested against ESI-OpenCFD OpenFOAM (`v2606`) only; other releases (older ESI versions, OpenFOAM Foundation) are untested and may require manual dictionary edits.

#### Real-Time Telemetry & Convergence Monitoring
- **Convergence Auto-Stop**: Live background monitor analyzing rolling window force variation ($\pm 0.5\%$) and gracefully signaling OpenFOAM solvers to stop via `stopAt writeNow;`.
- **Force Analysis CLI**: `rapidfoam-forces` tool for tabulating Drag, Downforce, and L/D ratios, live polling, and multi-case comparisons.

#### Interactive Web Studio
- **3D Viewport**: Real-time CAD and domain wireframe inspection using Three.js and OrbitControls.
- **Live Telemetry Charts**: Streaming force and residual curves powered by Chart.js.
- **Parameter & Preset Editor**: In-browser configuration manager with template presets.
- **Remote Cluster Execution**: SLURM cluster management over SSH/SFTP with job submission (`sbatch`), queue monitoring (`squeue`), and remote log inspection.

#### Packaging & Testing
- Pure zero-dependency core running on Python 3.9+ standard library.
- Comprehensive test suite covering regression checks, script synthesis, API security, and cluster telemetry.
