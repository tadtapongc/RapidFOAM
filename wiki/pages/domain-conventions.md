# Domain conventions and gotchas

_Updated: 2026-12-22 · Sources: AGENTS.md, README.md, src/rapidfoam/meshing/presets.py, src/rapidfoam/meshing/quality.py, src/rapidfoam/meshing/domain.py, src/rapidfoam/meshing/params.py, src/rapidfoam/meshing/layers.py, src/rapidfoam/core/axes.py, src/rapidfoam/core/faces.py, src/rapidfoam/core/caseconfig.py, src/rapidfoam/casegen/builder.py, src/rapidfoam/casegen/scripts.py, src/rapidfoam/geometry/stl.py, src/rapidfoam/postproc/checkmesh.py, src/rapidfoam/runtime/convergence_monitor.py_

## Axes and boundary faces

- Default FSAE frame: **flow `-z`**, **drag `-z`**, **downforce `-y`** (so up is `+y`),
  **lateral `x`**, symmetry at `x = 0`.
- Axes are derived through `core.axes` from `flow.direction` and `outputs.downforce_axis`;
  never hard-code axis indices. `up_axis_index` uses the downforce axis index and ignores its
  sign (geometry always treats `+index` as up; the sign only affects reporting).
- `core.faces.face_assignments` assigns boundary roles: inlet/outlet from flow direction,
  ground on the `-up` face unless ground mode is `slip` (then walls), symmetry on the lateral
  `-` face, and `farField` walls elsewhere. An explicit `domain_faces` mapping wins.
- Half-model symmetry: `core.caseconfig.has_symmetry` treats explicit `domain_faces` as
  authoritative; when `domain_faces` is omitted the generator always puts symmetry on the
  lateral-min face, so such a config is a half model. A `symmetry_plane` value alone does not
  imply half model when explicit faces say otherwise. Post-processing multiplies half-model
  forces and coefficients by 2 for full-model reporting; monitor output records
  `symmetry_factor` (2 or 1).

## Domain sizing

- Default auto-domain padding is uniform across all presets:
  **4 L upstream, 8 L downstream, 4 W lateral, 4 H top** (`DOMAIN_PADDING_FACTORS`), with a
  minimum extent floor of 0.1 m. `domain.*_factor` overrides individual factors.
- Ground handling (bottom face is a ground): `ground_plane` wins; otherwise `ground_clearance` sits below the lowest
  STL point; otherwise the ground plane touches the lowest STL point. Free-air (`farField` on
  the bottom face) ignores `ground_plane` and uses `domain.bottom_factor` (defaults to top factor).
- The ground patch is the domain floor, exactly at the configured plane. `GROUND_EMBED = 0.01` m
  only lowers the refinement boxes below it, so the cells at the floor are refined too.
- **Blockage sizing is opt-in** (`domain.blockage`, default off): side and top walls move
  outward (never inward) to the same clearance until the body frontal area / domain
  cross-section ≤ target. Frontal area is computed from STLs (rasterised) and cached per STL
  version in `cases/.cache/frontal_area.json`; derived values are saved as `domain_blockage`.
  An explicit `domain_box` overrides auto sizing, so blockage is ignored (with a warning).
- `configs/config.json` sets its own domain factors (the source example config); generated
  defaults remain the values above unless the config overrides them.

## Fidelity presets

`FIDELITY_PRESETS` in [presets.py](../../src/rapidfoam/meshing/presets.py) is the single
preset table; `apply_fidelity_preset` fills only unset fields.

| Preset | cells_per_length | surface_level | edge_level | n_layers | expansion | y+ target | end_time | maxGlobalCells | Calibration status |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `fast` | 28 | `[3, 4]` | 4 | 8 | 1.15 | 30 | 1600 | 10,000,000 | Validated · `search_fast_r2` |
| `standard` | 30 | `[4, 5]` | 6 | 8 | 1.1 | 30 | 2500 | 20,000,000 | Legacy · rebuild pending |
| `fine` | 37.5 | `[4, 5]` | 7 | 20 | 1.1 | 1 | 2500 | 32,000,000 | Legacy · rebuild pending |

Shared current snap/layer budgets in `DEFAULT_CONFIG` and all presets: `snap.nSolveIter = 300`,
`snap.nFeatureSnapIter = 20`, `snap.nRelaxIter = 20`, `layers.nRelaxIter = 15`,
`layers.nLayerIter = 75`, `nCellsBetweenLevels = 3`; `resolveFeatureAngle` is 35° for `fast`/
`standard` and 30° for `fine` (shared layer-angle/thickness defaults are listed under
[Layers and y+](#layers-and-y)). `standard` is the default when `fidelity` is unset.

- `fine` is a low-y+ (**y+ ≈ 1**) tier that still uses Spalding wall functions, so it is not a classical
  wall-resolved setup. It relaxes the
  layering-pass gate only: `layering_relaxed` adds `minDeterminant 1e-6`, `minVol 1e-20`,
  `minTetQuality -1e30`; it also widens the aspect-ratio verdict band to good 500 / caution
  1000. User-set `mesh_quality` keys win.
- `fast` calibration source is
  `benchmarks/sensitivity/archive/results/search_fast_r2.json`; `standard` and `fine` still
  carry legacy calibration notes and target budgets in the preset comments. See
  [README.md](../../README.md) for the full preset commentary and measured-cell notes.

## Mesh parameters and defaults

- Base cell = longest STL extent ÷ `cells_per_length` unless `mesh_params.base_cell_size` is
  set. Surface and edge levels come from the preset or explicit `mesh_params`; per-surface
  overrides are `mesh_regions.<stem>`.
- Distance shells, near/far wake boxes, and padding defaults come from the preset and
  `meshing/params.py` (`WAKE_PADDING_FLOORS`, `near_wake_start_factor` default 0.6,
  `near_wake_length`, `far_wake_length`, `wake_padding_floors`, `wake_padding_scale`).
- `mesh_params.auto_size` (per-part feature sizing) and `auto_feature_angle` are **off by
  default**; when enabled they only widen refinement, never coarsen, and respect
  `max_surface_level`. Manual `mesh_regions` overrides win.
- `auto_gap` is **on by default** (4 cells across narrow gaps; `auto_gap_extra_level` defaults
  true in the writer). `ground_gap` is opt-in (`enabled: false`) and builds a ground-gap box
  from named parts; `extra_refinement_regions` adds custom boxes.
- Background `grading` is **off by default**; opt-in `"auto"` grades from the ground/symmetry
  planes, `"core"` keeps a uniform cubic core then grades outward, or explicit `[gx, gy, gz]`
  ratios can be set (`grading_ratio` default 8, capped growth at ≤ 1.20× per the config table).
- Mesh-changing heuristics **off by default**: `mesh_params.auto_size`, `auto_feature_angle`,
  `grading`, `layers.y_plus_fit`. **On by default**: `mesh_params.auto_gap`,
  `layers.two_pass`, `monitor.fail_on_divergence`. Safety checks `surface_check.enabled` and
  `mesh_check.stop_on_invalid_cells` are on by default; `surface_check.enforce` is off by
  default (report rather than abort). See README for the full table.

## Layers and y+

- Layer sizing starts from `layers.y_plus_target`: the generator estimates flat-plate friction
  velocity `u_tau`, converts to first-layer height `Δ₁ = 2 · y+ · ν / u_tau`, and lets snappy
  build the stack (`expansion_ratio`, `n_layers`). The estimate is typically 30–40 % off on a
  real car, so realised `yPlus` output is authoritative.
- `y_plus_correlation`: `"auto"` uses laminar Blasius below Re 5×10⁵ on flow length and
  turbulent above; `"turbulent"` uses turbulent at every Re.
- `maxFaceThicknessRatio` (default 0.5) clamps the first layer relative to the finest layered
  surface cell, so a y+ target can be unreachable; resolved data records `clamped`,
  `y_plus_effective`, etc. `layers.y_plus_fit: true` raises the ratio up to 0.8 to meet the
  target; `layers.y_plus_infeasible` is `"clamp"` (default) or `"error"`.
- `layers.ground_layers` is off by default (`ground_n_layers` 2); `layers.two_pass` is on by
  default: pass 1 castellates/snaps, pass 2 layers with a separate bounded gate
  (`system/snappyHexMeshDict_layering`) so the final mesh is judged against that gate.
- `layers.featureAngle` defaults to **60** (snappy tutorial value; changed from 170) and
  `layers.min_thickness_ratio` defaults to **1.0** (all-or-nothing full-first-layer gate;
  changed from 0.35) — adopted in the 2026-12-20 product follow-up (see
  [Benchmarks and research](benchmarks-and-research.md)).
- Layer coverage tiers: **≥ 90 % healthy**, **50–90 % partial** (normal on complex geometry),
  **< 50 % dropout**. A full stack below 70 % of requested thickness warns separately.
  `max_stack_m` caps total layer-stack thickness.

## Ground, wheels, and setup gotchas

- `flow.ground_mode`: `"moving"` (road moving at freestream), `"fixed"` (no-slip tunnel floor),
  `"slip"` (frictionless ground, no ground prism layers/grading). Legacy `flow.ground` booleans
  are mapped on load.
- `flow.ground_no_slip_start` splits upstream ground to slip via `topoSet` + `createPatch`
  after meshing; `flow.belt` creates a moving-belt patch `<ground>_belt` inside a box (only
  with `ground_mode: "fixed"`). Patch names are derived in `core.faces`.
- `wheels` is opt-in (`core.wheels`, `geometry.contact`, `casegen.wheels`): rotating parts get
  `rotatingWallVelocity` from derived `wheel_motion`; contact plinths generate
  `<ground>_plinth_<stem>` STLs that are meshed but excluded from car-part forces;
  `include_in_forces: false` leaves wheels out of total forces while per-part forces remain.
- `p` is kinematic (m²/s²): multiply by density for Pa. Coefficients use `force_refs`
  (`Aref`, `lRef`, `CofR`).
- Convergence monitor defaults: polling every 10 s, threshold 0.5 %, window 200 iterations,
  minimum 300 iterations; divergence guard triggers above 50× the 50-iteration rolling median
  (`blowup_window`) or the full-run median, and `fail_on_divergence: true` exits the run with code 2. `monitor.rule`
  is `"window"` (default) or `"blocks"` (`block_iters` 100, `n_blocks` 5).
- **STL handling**: geometry is in metres. ASCII and binary are read; binary files have no
  solid name, so one binary file is one part named by its file stem. `copy_stl` keeps binary
  inputs binary in `constant/triSurface/`, replacing only the 80-byte header with
  `RapidFOAM binary STL (<stem>)` because SolidWorks-style `solid ...` headers make OpenFOAM
  v2606 misread the file as ASCII; ASCII inputs stay ASCII.
- **OpenFOAM version is fixed to v2606 (ESI)** in generated headers and default
  `slurm.openfoam_source`.
- **Mesh verdict vs usable**: `postproc.checkmesh` grades metrics against `verdict_bands`
  (defaults: max non-ortho good 60 / caution 70; max skewness good 2 / caution 4; aspect ratio
  good 50 / caution 100; min determinant good 0.05 / caution 0.001; interpolation weight good
  0.1 / caution 0.01; volume ratio good 0.05 / caution 0.01; concave cells fraction good 0.03
  / caution 0.10; layer coverage good 0.9 / caution 0.5). "Failed N mesh checks" only makes
  the verdict Bad when a failure is not explained by a graded metric; concave cells are judged
  by fraction because snappy's 2:1 transitions always create some. Extreme non-orthogonality
  (> 75°), skewness (> 6), open patches, non-positive volume, bad decomposition tets, or a
  `maxGlobalCells`-truncated mesh are fatal for `usable` even if forces exist.
  `maxGlobalCells` reaching its cap means snappy stopped marking cells partway through
  refinement, so the mesh is not what the settings describe.

## Glossary

| Term | Meaning |
| --- | --- |
| fidelity / preset | `fast` / `standard` / `fine` bundle of mesh + solver settings |
| `cells_per_length` | base cell = longest STL extent ÷ this |
| surface / edge level | snappy refinement level; cell = base ÷ 2^level |
| two-pass | snap first, then add layers with a separate relaxed quality gate |
| layering gate | `mesh_quality.layering_relaxed` → `snappyHexMeshDict_layering` |
| first-layer coverage | share of wetted faces with ≥ 1 prism layer |
| `case_config.json` | derived effective config snapshot saved in each case |
| `overrides` | config block merged last; same as setting keys at top level |
| auto-stop | monitor writes `stopAt writeNow` once forces stabilise |
| divergence guard | monitor stops the solve when a force exceeds 50× its rolling or full-run median |
| grid study | refinement study varying `cells_per_length` (`--grid-refine`, `--grid`) |
| in-band | first wall cell within 1.5× its target height either way (`benchmarks/cfmesh/wall_cells.py`) |
| built y+ | actual generator-requested y+ after any clamp (`layers._resolved.y_plus_effective`) |
| mesh screen | sensitivity study that stops after one solver iteration and judges mesh only |
