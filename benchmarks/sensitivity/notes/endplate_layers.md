# Endplate layer study: why snappyHexMesh thins the Tyrrell endplate stack

**Status: plan written 2026-12-13; tooling built and Stage A submitted the same day (see *Run
log*); Stage B not yet defined.** The Stage B and Stage C
rules below are fixed before any of their cases is generated. Any later change is written down
here, with its reason, before the affected cases are generated.

## Question

On the wall-resolved Tyrrell 026 mesh at h/c 0.112, which snappyHexMesh layer setting, changed on
its own, gives the endplates a full prism stack without harming the wing's layers or the mesh?

## Why now

- **The endplates are the weakest walls on the one benchmark that fails.** Tyrrell h/c 0.112
  misses C_L by −10.8 % against a ±10 % tolerance. On its wall-resolved mesh the wing keeps 23.9
  of 26 layers on average and the endplates keep 13.1. Only 35 % of the endplate area has a first
  cell within 1.5 × the 15 µm target either way, against 89 % on the wing
  (`benchmarks/cfmesh/results/hybrid_stage1_tyrrell026_ground_h0112.json`, control).
- **The volume mesh is not the cause.** The hybrid experiment
  ([../../cfmesh/HYBRID.md](../../cfmesh/HYBRID.md), Stage 1) gave snappy's layer pass a cleaner
  cfMesh volume mesh. The endplates came out worse: 6.8 layers, 8 % in-band. That leaves snappy's
  own layer step and its settings.
- **This is not proven to explain the C_L shortfall.** The README lists other candidates:
  turbulence model, tunnel walls and endplate placement. The shortfall is also about 10 % in free
  air, where the endplate stack is less constrained. This study fixes a mesh defect we can measure;
  whether it moves C_L is what Stage C asks.

## What the control's log already shows

From `log.snappyHexMesh.layering` of `hyb_mesh_tyrrell026_ground_h0112_snappy_standard` (the
benchmark's own config, re-meshed at `5387270`):

- **Faces are thinned, not dropped.** 92.3 % of boundary faces are extruded, but only 73.9 % of
  the requested layer cells are added. The quality gate removes extrusion at only 5,680 faces in
  the first iteration and fewer than 50 per iteration after that.
- **The medial-axis rule thins the stack at about 9,500–10,600 points in every iteration**
  ("Reducing layer thickness … where thickness to medial axis distance is large"). The stack is
  3.69 mm (26 layers, 15 µm, expansion 1.15). The endplate is a 4 mm plate meeting the wing at a
  concave 90° corner, where stacks from two walls meet within a few millimetres.
- **Feature-angle termination does not occur.** `featureAngle` is 170 and the log reports
  0 feature-edge points and 0 non-manifold points.

The working hypothesis is that the medial-axis rule thins the stack near the wing–endplate
corner, and thickness smoothing (`nSmoothThickness` 20) spreads that thinning over the rest of
the 250 × 100 mm endplate. Stage A checks this before any candidate is chosen.

## What has already been tried (do not repeat)

From the Stage 2 boundary-layer screen (`../README.md`, 2026-12-07). It used the shipped presets
(wall-function layers), not this wall-resolved config:

- `maxThicknessToMedialRatio` 0.3 → 0.5 gave no gain anywhere and lowered the stack on Tyrrell
  `standard` by 9.4 points.
- Layering `maxNonOrtho` 70 helped Tyrrell `fast` only and worsened the `standard` verdict.
- Layering `minTetQuality` −1e30 is already on in this benchmark's mesh.

## Stage A: locate the loss (diagnosis, not scored)

One short job on the existing control case. No re-mesh is needed: the layering pass already
wrote `nSurfaceLayers`, `thickness` and `thicknessFraction`.

1. Run `layer_map.py` (in this folder's parent) on the control in an sbatch job with 1 core and
   30 minutes. It takes each endplate face's first wall-cell height from `wall_cells.py`. Its
   groups are:
   - distance to the nearest wing face: < 2, 2–5, 5–10, 10–20, 20–50 and ≥ 50 mm;
   - side: the two plate faces, and the rim split by the direction it faces.

   For each group it reports the area share, the in-band share and the median first cell over the
   target. It runs on the hybrid case too, for comparison.

   *Changed while building:* the plan first used snappy's `nSurfaceLayers` field via
   `foamToVTK`. That field exists only per processor, before renumbering, so it cannot be matched
   to the reconstructed faces. The first-cell height is the measure Stage B scores anyway.
3. Read the outcome as follows:
   - **Loss concentrated within about 2 stack heights (8 mm) of the junction, with thinning
     elsewhere:** that is the medial-axis-plus-smoothing hypothesis. Go to Stage B as drafted.
   - **Loss spread evenly:** the medial axis is not the main cause. Revise the candidate list,
     writing down why, before Stage B.
   - **Loss on the 4 mm edge faces only:** a small area. Report the gain available, and stop if it
     cannot move the endplate in-band share by 10 points.

## Stage B: mesh-only screen (one change at a time)

Benchmark: `tyrrell026_ground_h0112`, the benchmark's own config (wall-resolved, `standard`),
16 cores, stopping after the mesh (`--stage mesh` style, as in `HYBRID.md`). The control is a
fresh re-mesh with no overrides, from the same commit as the candidates.

**Draft candidates.** Final once Stage A is read, and before any is generated:

| Name | Change | Why |
| :--- | :--- | :--- |
| `control` | none | same code, same commit |
| `medial_angle` | `minMedialAxisAngle` 90 → 130 | fewer points count as medial axis, so less thinning at the corner |
| `medial_iter` | `nMedialAxisIter` 10 → 3 | limits how far from the wall the medial axis is walked |
| `smooth_thickness` | `nSmoothThickness` 20 → 5 | keeps a local thinning local instead of spreading it over the endplate |
| `endplate_level` | endplate surface level 5 → 6 (0.63 mm faces) | finer faces at the corner; costs cells |
| `endplate_stack` | endplate only: 20 layers (1.5 mm stack) | a stack that fits the corner instead of one that is cut back |

`endplate_stack` changes what is asked of the endplate, not how snappy builds it. It is judged on
in-band share like the others. It is reported separately because a thinner stack is a different
mesh, not a fix.

**Rule (draft, to be fixed before any Stage B case is generated).** A candidate passes if all hold:

1. it meshes, its checkMesh log is complete, it has no new kind of fatal mesh issue, and the
   refinement cap is not reached;
2. its mesh verdict is no worse than the control's;
3. its cells are at most 1.25 × the control's;
4. its wing in-band share is no more than 2 points below the control's;
5. at least one gain on the endplate:
   - in-band share at least 10 points above the control's, **or**
   - average layers (snappy's table) at least 4 above the control's (of 26).

A missing value counts as a fail. Reported alongside, not scored:
- in-band and near-target share per patch;
- the medial-axis "reducing thickness" node count;
- extruded faces and added cells (%);
- checkMesh face-tet errors;
- max non-orthogonality and skewness;
- mesh core-hours.

## Stage C: full solve (only for Stage B passes)

The best Stage B pass is solved with a fresh control, as the benchmark normally runs, and scored
with `run_benchmark.py evaluate` against `reference.json`. The rule would be the same shape as
`HYBRID.md` Stage 2, with C_L primary:

- the run is usable;
- C_L and C_D errors are each at most 1 point above the control's;
- the C_L error is at least 1 point lower than the control's.

A Stage C win makes the setting a candidate, not a default. Becoming a default would need the
four-benchmark screen from `../README.md` Stage 2 (Ahmed, Tyrrell in ground effect and free air,
DrivAer), because a default must help overall. Until then it stays off, per the project rule for
mesh-changing heuristics.

## Needed before running

- **An in-band measure in the mesh screen: built 2026-12-13.** A `kind: "mesh"` study can now set
  `"wall_cells": true`, which makes each job run `benchmarks/cfmesh/wall_cells.py` after
  renumbering. In `thresholds` it can then set:
  - `focus_patches` with `focus_in_band_gain_pts` and/or `focus_layers_gain` (the gain arms);
  - `guard_patches` with `guard_in_band_drop_pts` (a harm).

  A missing value is never a gain, and a missing guard is a harm. Tests:
  `tests/test_endplate_layers.py`.
- **Per-patch settings are already there.** `mesh_regions.endplate` takes `surface_level` and
  `n_layers`, which covers `endplate_level` and `endplate_stack` with no new config option.

## Cost

- Stage A: one 1-core job, under 30 minutes.
- Stage B: six mesh-only jobs, each about 25 minutes on 16 cores, so about 40 core-hours. The
  `endplate_level` job could be up to 1.5 × that.
- Stage C: two full solves on 16 cores, with the benchmark's 16-hour walltime allowance.

## Run log

- **Stage A submitted 2026-12-13:** job 338657, from `cases/endplate_stageA/` on the cluster.
  `layer_map.py` and `wall_cells.py` were copied there from the local working tree, uncommitted
  at the time, so the cluster checkout was not touched. It maps the snappy control
  (`hyb_mesh_tyrrell026_ground_h0112_snappy_standard`) and the hybrid. Outputs:
  `meshDiagnostics/layer_map_endplate.json` in each case.
