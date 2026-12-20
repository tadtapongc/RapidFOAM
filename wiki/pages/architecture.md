# Architecture and module contracts

_Updated: 2026-12-20 · Sources: AGENTS.md, tests/test_architecture.py, src/rapidfoam/config.py, src/rapidfoam/meshing/plan.py, src/rapidfoam/casegen/builder.py, src/rapidfoam/postproc/summary.py, src/rapidfoam/core/caseconfig.py_

## Import boundaries

`tests/test_architecture.py` walks the AST import graph of `src/rapidfoam` (including relative
imports) and fails on forbidden cross-context imports. Current rules:

| Source context | Must not import |
| --- | --- |
| `core` | geometry, meshing, postproc, casegen, runtime, web, cli |
| `config` | geometry, postproc, casegen, runtime, web, cli |
| `geometry` | meshing, postproc, casegen, web, cli |
| `meshing` | postproc, casegen, web, cli |
| `postproc` | meshing, casegen, web, cli |
| `casegen` | postproc, web, cli |
| `runtime` | every other context (it is copied to the cluster and runs standalone, stdlib only) |
| `web` | cli |

- `KNOWN_DEBT` and `CONTEXT_DEBT` are currently **empty**. Fix the dependency (move shared
  code into `core/`) rather than adding an exception.
- `config.py` is allowed to reach `meshing` only through the pure data tables
  `meshing/quality.py` and `meshing/presets.py`; those files and `meshing/__init__.py` must not
  import other `rapidfoam` modules, and a dedicated test enforces this.
- The rules are also checked against real context names so a typo cannot silently disable one.

## Configuration model

- `effective_config(raw)` merges `DEFAULT_CONFIG` ← raw top-level keys ← `overrides` block,
  dropping `_`-prefixed comment keys. Legacy `flow.ground` booleans are mapped to
  `flow.ground_mode` (`true` → `moving`, `false` → `slip`).
- `DEFAULT_CONFIG` holds universal defaults (flow, fluid, turbulence, solver numerics,
  monitor, quality controls, `grid_study`, `potential_flow`, baseline layers/snap/solver/slurm).
  **Fidelity-dependent values are not all in `DEFAULT_CONFIG`**:
  - `FIDELITY_PRESETS` in [presets.py](../../src/rapidfoam/meshing/presets.py) holds the
    preset tables and `apply_fidelity_preset(cfg, is_set)` fills only fields the user did not
    set (checked through `config.user_set(raw, section, key)` across top level and overrides).
  - Mesh/domain/layer derivation defaults live in
    [domain.py](../../src/rapidfoam/meshing/domain.py),
    [params.py](../../src/rapidfoam/meshing/params.py),
    [sizing.py](../../src/rapidfoam/meshing/sizing.py),
    [grading.py](../../src/rapidfoam/meshing/grading.py),
    [ground_gap.py](../../src/rapidfoam/meshing/ground_gap.py), and
    [layers.py](../../src/rapidfoam/meshing/layers.py).
  - Optional blocks such as `mesh_params`, `domain`, `fidelity`, `wheels`, `mesh_regions`
    are validated when present rather than materialized in `DEFAULT_CONFIG`.
- `config.validate(cfg, project_dir, stl_paths=None)` returns `(errors, warnings)`; library
  code raises `CaseGenerationError` instead of exiting the process.
- `STL_DIR = "stl"` and `CASE_DIR = "cases"` are fixed project-relative paths (not
  configurable), which the web layer relies on for path-traversal checks.
- `core.caseconfig.read_case_config` is the single override-aware reader used by
  post-processing. It prefers `<case>/case_config.json`, applies `overrides`, and exposes
  extractors such as `axis_config`, `has_symmetry`, `yplus_target`, `mesh_targets`,
  `verdict_bands`, and `surface_policy`. Comment keys are dropped by `effective_config`, so
  generated resolution data such as `layers._resolved` must be read with
  `layer_resolution_from_case`.

## Generation pipeline

`casegen.builder.build_case()` is the single pipeline used by the CLI, Studio, and external
drivers (`build_case_from_dict`, `raw_config`, explicit `stl_paths`, optional `case_dir`):

1. **Load** the effective config and validate it.
2. **Resolve STL names** (case-insensitive extension lookup under `stl/`; explicit paths win).
   The STL stem becomes the OpenFOAM patch name.
3. **Assign boundary faces** through `core.faces.face_assignments` from flow direction, up axis,
   ground mode, and optional `domain_faces`/`symmetry_plane`.
4. **Analyze STLs** — one streaming pass per file. Full edge/crease statistics are collected
   only when `mesh_params.auto_size` or `auto_feature_angle` needs them
   (`meshing.plan.needs_stl_statistics`); otherwise only bounds and triangle count are read.
5. **Compute the domain box** (`meshing.domain.compute_domain_box`): uniform 4 L upstream,
   8 L downstream, 4 W lateral, 4 H top padding by default (`DOMAIN_PADDING_FACTORS`), with
   ground/free-air handling and optional `domain.blockage` wall expansion.
6. **Derive wheels/plinths** if the opt-in `wheels` section is present.
7. **Apply fidelity preset** (`apply_fidelity_preset`, only for unset fields).
8. **Build the mesh plan** (`meshing.plan.build_mesh_plan`): on a deep copy of `cfg`, run
   `compute_mesh_params` (base cell, surface/edge levels, distance shells, wake boxes, gap
   refinement, grading), per-surface auto-sizing, manual `mesh_regions` overrides, and
   `resolve_layers`. The result is an immutable `MeshPlan`.
9. **Apply the plan back** (`apply_plan_to_cfg`) for compatibility with config-based writers
   and the `case_config.json` snapshot.
10. **Dry run stops here.** Otherwise write the case: copy STLs, emit mesh dictionaries via
    `meshing.pipeline.emit_mesh_files` (using `MeshContext`), write solver/field/script files,
    copy `0/` to `0.orig/`, and save `case_config.json`.

The `MeshPlan` seam is the intended path for new derivation code; `compute_mesh_params` and
`resolve_layers` still mutate the private copy they receive inside `build_mesh_plan`.
`writers/` are plan-based; `pipeline.emit_mesh_files` is the single entry point that runs
them.

## Measurement pipeline

Post-processing is read-only: it parses files OpenFOAM produced. Key parsers:

| Input / concern | Module | Output |
| --- | --- | --- |
| `postProcessing/forces*`, `moment.dat`, `coefficient.dat` | `postproc.forces` | force/coefficient histories, per-part build-up, convergence check |
| `postProcessing/solverInfo/...` | `postproc.residuals` | residuals |
| `postProcessing/yPlus...`, `yPlusSurfaces/` | `postproc.yplus` | per-patch y+ vs target; optional area-weighted distribution |
| `postProcessing/fieldMinMax/...` | `postproc.fielddata` | max y+ and location |
| `log.checkMesh*`, `log.snappyHexMesh*` | `postproc.checkmesh` | mesh metrics, layers, refinement cap, verdict |
| `meshDiagnostics/first_layer.json` / layer fields | `postproc.layerfields`, `runtime/layer_summary.py` | first-layer coverage |
| `log.surfaceCheck*` | `postproc.surfacecheck` | surface-integrity verdict |
| `monitor_status.json` / `log.convergenceMonitor` | `postproc.summary` | run outcome |
| inlet probe / gap diagnostics | `postproc.inlet`, `postproc.gapcheck` | Phase 1 study diagnostics |

`postproc.summary.evaluate_case(case_dir)` aggregates these into one JSON-serialisable dict:
`status` (`diverged` / `converged` / `completed` / `incomplete` / `no_data`), `usable`,
`symmetric`/`symmetry_factor`, `axes`, `monitor`, `forces`, `mesh`, `yplus`, and `surface`.
`usable` requires non-diverged status with forces present, no fatal mesh defects, and no failed
surface check.

## Runtime assets

- `runtime/convergence_monitor.py` — canonical monitor kernel copied into every case; imported
  by `postproc/convergence_monitor.py` for the local CLI. A parity test pins the generated copy
  to the kernel.
- `runtime/layer_summary.py` — canonical first-layer coverage kernel copied verbatim into
  cases; writes `meshDiagnostics/first_layer.json` after meshing.
- `runtime/remote_cases.py` — uploaded and executed over SSH to inventory remote cases as JSON
  between `__CASE_JSON_START__` and `__CASE_JSON_END__`.

All three must remain stdlib-only and Python 3.6 compatible. The same compatibility rule
applies to the generated monitor and layer summary.

## Package map

- `core/` — leaf primitives: axes, boundary faces, fields, foam header/footer primitives,
  SLURM host-list expansion, case-config reader, wheel math. No internal dependencies.
- `geometry/` — streaming STL I/O and statistics (`stl.py`), frontal-area rasterisation for
  blockage (`frontal.py`), tyre contact plinths (`contact.py`), display previews (`preview.py`).
- `meshing/` — presets, domain, parameters, sizing, grading, ground gap, layers, quality
  limits/tiers, `MeshPlan`, mesh writers and split-ground post-mesh dictionaries.
- `casegen/` — builder pipeline, constant/field writers, solver dictionaries, scripts, wheel
  plinths, inlet-probe location.
- `postproc/` — parsers, verdicts, convergence analysis, grid study, comparison, plotting.
- `web/` — app assembly, routers (`app_meta`, `config`, `stl`, `case`, `cases`, `cluster`,
  `telemetry`), FastAPI-free services (`geometry`, `telemetry`, `slurm`, `downloads`,
  `updater`), shared state, SSH client, desktop launcher, static JS/CSS.
- `runtime/` — copied/standalone runtime kernels (see above).

See [Studio security](studio-security.md) for web/desktop invariants, [Domain conventions](domain-conventions.md)
for mesh rules, and [Testing and release](testing-and-release.md) for verification.
