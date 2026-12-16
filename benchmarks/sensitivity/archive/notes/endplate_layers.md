# Endplate layer study: why snappyHexMesh thins the Tyrrell endplate stack

**Status: plan written 2026-12-13; tooling built, and Stages A and B run the same day. Four
Stage B candidates pass (see *Stage B results*). The Stage C candidate is not yet chosen.** The Stage B and Stage C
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
  ([../../cfmesh/HYBRID.md](../../../cfmesh/archive/HYBRID.md), Stage 1) gave snappy's layer pass a cleaner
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

## Stage A results (2026-12-13)

Job 338658, `cpu-x3850x6-01`, `COMPLETED` in 1 min 32 s (peak 0.6 GB). Reports:
`../results/endplate_stageA_snappy.json` (the control) and `../results/endplate_stageA_hybrid.json`.
The plate faces along x. "face −x" has its fluid toward the symmetry plane: the **inner side**,
facing the wing. "face +x" is the outer side. Target 15 µm; in-band means within 1.5 × either way.

| Snappy control, endplate | area | in-band | median first cell / target |
| :--- | ---: | ---: | ---: |
| < 2 mm from the wing | 1.9 % | 0.0 % | 18.9 × |
| 2–5 mm | 8.7 % | 23.6 % | 13.4 × |
| 5–10 mm | 14.5 % | 17.0 % | 11.1 × |
| 10–20 mm | 18.3 % | 22.2 % | 7.8 × |
| 20–50 mm | 34.2 % | 52.5 % | 1.4 × |
| ≥ 50 mm | 22.5 % | 38.0 % | 3.5 × |
| *inner side (face −x)* | 42.6 % | 26.7 % | 6.6 × |
| *outer side (face +x)* | 51.5 % | 45.4 % | 1.9 × |
| *rim, all four edges* | 5.9 % | 5.0 % | 1.8–47 × |
| **whole endplate** | 100 % | **35.1 %** | |

What it shows:
- **Within 20 mm of the wing, the endplate is much worse.** That band is 43 % of the endplate,
  and its in-band share is 20 %, against 47 % further out. The band is about five stack
  heights wide, not the two stack heights the plan expected. Within 2 mm nothing is in band.
- **The loss is not confined to the junction.** Faces 50 mm or more from the wing are only 38 %
  in band. The outer side, which never faces the wing, reaches only 45 %. The 4 mm rims have
  almost no layers (5 %), but they are only 6 % of the area.
- **Every failing face has a first cell that is too thick, not too thin.** Near-target and in-band
  shares are within 5 points everywhere except the top rim. Wherever layers are lost, the face has
  few or none, rather than a thin stack.
- **The hybrid shows the same junction pattern** (16 % in band within 20 mm), but it is near zero
  everywhere else (1.5 % beyond 20 mm). Its loss is broad, not at the corner.

**Reading against the plan's outcomes.** Neither written outcome fits cleanly:
- the junction effect is real, but it reaches about 20 mm rather than 8 mm;
- a broad deficit remains everywhere else, so the loss is not "spread evenly" either.

By the plan's rule, the candidate list is therefore revised, with reasons, before Stage B. The
list below was **signed off and fixed on 2026-12-13**, before any Stage B case was generated. It
is in `../endplate_tyrrell026_h0112.json`:
- **Keep `medial_angle` and `medial_iter`.** They act on the junction band.
- **Keep `smooth_thickness`.** Spreading from the junction and the rims is the simplest
  explanation for the broad deficit on the outer side.
- **Keep `endplate_level` and `endplate_stack`.** Both act on how a 3.7 mm stack wraps the 4 mm
  rims.
- **Add `feature_angle`: `featureAngle` 170 → 80.** Today layers try to wrap the rims' two 90°
  convex edges and the 90° concave junction. At 80° snappy stops extruding at those edges, which
  may stop them from dragging the faces' stacks down. It is a global setting: it also changes the
  wing's trailing edge and the ground. The wing in-band guard covers that.
- **The Stage B rule is unchanged.**

## Stage B results (2026-12-13)

Jobs 338659–338665 all `COMPLETED` with exit code 0, in 17–42 minutes each. Scored with
`sensitivity.py evaluate endplate_tyrrell026_h0112` on the cluster at `e472692`. Report:
`../results/endplate_tyrrell026_h0112.json`.

**The control reproduces the hybrid study's control exactly.** It has 5,193,600 cells, the
endplate is 35.1 % in-band with 13.1 layers, and the wing is 88.9 % in-band.

| Variant | Endplate in-band (Δ) | Endplate layers (Δ) | Wing in-band (Δ) | Cells | Max skew | Face-tet errors | Screen |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | :--- |
| `control` | 35.1 % | 13.1 of 26 | 88.9 % | 5.19 M | 3.47 | 4,020 | control |
| `medial_angle` | 51.0 % (+15.9) | 17.2 (+4.1) | 88.5 % (−0.4) | +4 % | 4.27 | 4,176 | **PASS** |
| `medial_iter` | 8.0 % (−27.1) | 20.8 (+7.7) | 2.4 % (−86.5) | +6 % | 3.06 | 7,162 | FAIL (wing guard) |
| `smooth_thickness` | 46.9 % (+11.8) | 16.6 (+3.5) | 89.8 % (+0.8) | +4 % | 3.87 | 4,557 | **PASS** |
| `feature_angle` | 25.6 % (−9.5) | 11.0 (−2.1) | 80.7 % (−8.2) | −9 % | 2.45 | 3,850 | FAIL (wing guard; no gain) |
| `endplate_level` | 69.3 % (+34.3) | 21.3 (+8.2) | 88.7 % (−0.3) | +8 % | 4.06 | 4,554 | **PASS** |
| `endplate_stack` | 77.9 % (+42.9) | 16.9 of 20 (+3.8) | 88.9 % (−0.1) | +3 % | 3.31 | 3,931 | **PASS** (separate) |

Every mesh verdict is *bad*, the control's included, so check 2 holds for all. No candidate adds
a new kind of fatal issue or reaches the refinement cap.

What it shows:
- **`endplate_level` is the strongest fix that keeps the full stack.** A finer endplate surface
  (level (5 6)) roughly doubles the in-band share (35 → 69 %) and lifts the endplate to 21.3 of 26
  layers. The wing is unchanged and cells rise by 8 %. Max skewness rises from 3.47 to 4.06, just
  past checkMesh's limit of 4. This is reported only; the verdict was already *bad*.
- **The medial-axis rule and thickness smoothing each explain part of the loss.**
  `medial_angle` gains 16 points and `smooth_thickness` gains 12. That fits the Stage A picture:
  a junction effect plus spreading.
- **`medial_iter` is the case the two-sided measure was built for.** Its layer count rises to
  20.8, but snappy halves the stack thickness on both the wing (46 % of target) and the endplate,
  so every first cell is about half the 15 µm target. Snappy's layer table alone would have scored
  it a gain; the in-band measure and the wing guard reject it.
- **`featureAngle` 80 makes things worse.** It stops layers at the rims and the junction, as
  intended, but the wing and endplate both lose layers.
- **`endplate_stack` gets the highest in-band share (78 %)** by asking for a stack that fits:
  20 layers, 1.46 mm, built to 95 % of its thickness. It changes the requested mesh rather than
  how snappy builds the requested one, so, as fixed beforehand, it is reported separately.

**Which pass goes to Stage C is still to be chosen.** The rule says "the best PASS" but does not
rank the passes, so the choice is recorded here before any Stage C case is generated.

## Run log

- **Stage A submitted 2026-12-13:** job 338657, from `cases/endplate_stageA/` on the cluster.
  `layer_map.py` and `wall_cells.py` were copied there from the local working tree, uncommitted
  at the time, so the cluster checkout was not touched. It maps the snappy control
  (`hyb_mesh_tyrrell026_ground_h0112_snappy_standard`) and the hybrid. Outputs:
  `meshDiagnostics/layer_map_endplate.json` in each case.
- **338657 failed in 1 s without reading any mesh.** Its `cd "$SLURM_SUBMIT_DIR"` landed in the
  job's scratch folder (`/work/scratch/<user>/<jobid>`) on this cluster, so `layer_map.py` was not
  found. RapidFOAM's own `run.sh` never changes directory. The job script now changes to the
  absolute folder `$HOME/Rapidamente/cfd/RapidFOAM/cases/endplate_stageA`, with nothing else
  changed, and was resubmitted the same day as **338658**.
- **Stage B fixed and submitted 2026-12-13.** The study file is `../endplate_tyrrell026_h0112.json`
  (`kind: "mesh"`, no base, so the benchmark's own wall-resolved config is used), with the rule
  written above. The cases were generated locally from `96a08da`; the study file, this note and
  two test relaxations were uncommitted, but no generation code differed.
  - **Control check:** the control's `snappyHexMeshDict`, `snappyHexMeshDict_layering`,
    `blockMeshDict` and `wall_cell_targets.json` are byte-identical to the hybrid study's control.
  - **Candidate check:** each candidate's dictionaries differ from the control's only in its own
    setting. The one exception is `endplate_level`, where RapidFOAM's derived endplate `gapLevel`
    also moves from (4 4 6) to (4 5 7).
  - **Cluster sync:** the cluster checkout was fast-forwarded to `96a08da` first.
  - **Jobs:**

    | Job | Variant |
    | :--- | :--- |
    | 338659 | `control` |
    | 338660 | `medial_angle` |
    | 338661 | `medial_iter` |
    | 338662 | `smooth_thickness` |
    | 338663 | `feature_angle` |
    | 338664 | `endplate_level` |
    | 338665 | `endplate_stack` |

  - **Resources:** each job has 16 cores and 3 h, at 2 GB per core. `endplate_level` has 3 GB per
    core (set on the cluster copy only) for its extra cells. Memory is not part of the rule.
  - **Evaluation:** `sensitivity.py evaluate endplate_tyrrell026_h0112` on the cluster, once the
    study file is there.
