# cfMesh experiment: snappyHexMesh vs cfMesh on the same benchmark

**Question.** Given the same sizing, does cfMesh (`cartesianMesh`) give RapidFOAM's benchmark
cases a usable mesh with boundary layers closer to the requested first-layer thickness than
snappyHexMesh, and, if so, are the forces at least as close to the wind tunnel?

**Answer (2026-12-10): no. snappyHexMesh stays.** cfMesh failed Stage 1 on Tyrrell h/c 0.112:
its layer stacks fold where the wing meets the endplate. It passed Stage 1 on Ahmed 25° but was
*not better* in Stage 2: body C_d was 5.6 % off against snappy's 0.9 %, at 1.4 × the core-hours.

With our layer requirements, cfMesh's boundary layers are the problem:
- It builds the layer stack by splitting one cell about a surface cell thick, so the first cell
  can only be set within that cell. On Ahmed it came out about 5 × too thin (body y⁺ ≈ 5
  against a target of 30), in the buffer layer where wall functions are least accurate.
- It builds every requested layer, even where the stacks collide, so a thin 26-layer stack
  inverts at a concave junction instead of thinning out as snappy's does.

Its strengths, about 26 × faster meshing and lower skewness, were outweighed by a slower,
less converged solve. Details are under *Results*.

This is an experiment, not a feature. It lives outside `src/`; nothing in the package
depends on it, and no default changes. Plan and rule written 2026-12-09, before any run.

**Follow-up:** [HYBRID.md](HYBRID.md) tests cfMesh's volume mesh with snappyHexMesh's layering pass on top.

## Method

`cfmesh_twin.py generate <benchmark>` writes two cases from one RapidFOAM generation:

| Case | Mesh step | Everything else |
| :--- | :--- | :--- |
| `cfm_<stage>_<bench>_snappy_<fidelity>` (control) | RapidFOAM as generated: blockMesh + snappyHexMesh, two-pass | as generated |
| `cfm_<stage>_<bench>_cfmesh_<fidelity>` (twin) | `cartesianMesh` (OpenMP, all cores of the job) on a `meshDict` translated from the control's own `case_config.json` | identical: `0/`, schemes, solver, function objects, monitor, job script outside the MESH step |

Both run `wall_cells.py` after meshing (see *Layer metric*).

**Fluid surface.** cfMesh meshes the inside of one closed surface, so the twin needs the
fluid region as a single watertight surface: the domain box minus the union of the parts
(manifold3d, a local-only dependency of this script). That turns overlapping parts (Ahmed
stilts inside the body, the Tyrrell wing inside its endplate) and parts crossing the domain
(the full-width Ahmed body cut by the symmetry plane, stilts standing on the floor) into one
surface. Box triangles take the patch name of the domain face they lie on; part triangles
keep the part name, so forces per part are unchanged. A part face lying exactly in a domain
face is moved outside by 0.1 % of a base cell so the boolean is not coplanar. The surface is
written as cfMesh's native `.fms` in full double precision with feature edges at
180° − `includedAngle` (the same edges `surfaceFeatureEdges` finds: 143 on Ahmed, 716 on
Tyrrell). `surfaceFeatureEdges` itself writes 6-digit ASCII, which collapses the nearly flat
triangles the boolean leaves where the aerofoil section meets the symmetry plane and the
endplate, and `checkSurfaceMesh` then reports false self-intersections; with full precision
it reports none.

**Translation.**

| RapidFOAM plan (`case_config.json`) | cfMesh `meshDict` |
| :--- | :--- |
| `base_cell_size` | `maxCellSize` |
| surface level `[lo, hi]` | `localRefinement` per part at level lo |
| edge level | `edgeMeshRefinement` on the part's `.eMesh` (from `surfaceFeatureExtract`) |
| distance shells `(d, level)` | `surfaceMeshRefinement` on the part STL, `refinementThickness` d |
| refinement boxes (wake boxes) | `objectRefinements`, `type box` |
| layers `n_layers`, `expansion_ratio`, `first_layer_thickness`; ground layers | `boundaryLayers.patchBoundaryLayers`: `nLayers`, `thicknessRatio`, `maxFirstLayerThickness` |
| blockMesh patch types | `renameBoundary` (same names and types) |

Every refinement `cellSize` is written as **1.5 × the snappy level size** (base / 2^level).
cfMesh turns a `cellSize` into an octree level in two ways (`plugins/cfmesh`, v2606):
- `objectRefinements`, `surfaceMeshRefinement` and `edgeMeshRefinement` add a level for every
  size from `maxCellSize` down that is still ≥ the request. An exact level size therefore lands
  one level finer than snappy's.
- `localRefinement` stops at the first size ≤ the request.

A size halfway between two levels gives snappy's level under both rules.
`test_cell_sizes_land_on_snappy_levels` replays both rules.

Gaps, stated rather than approximated:

- **Surface level `hi`** (snappy's curvature refinement) has no clean equivalent. cfMesh's
  automatic refinement (`minCellSize`) is advised against by its own `checkSurfaceMesh` on
  these surfaces (they hold sub-1° triangles, both in the analytic STLs and on the box faces
  around the holes), so it is left out: the twin is coarser than the control on curved
  regions that snappy takes to `hi`.
- **Gap refinement** (`auto_gap`) and the snappy quality gates have no counterpart.
- **cfMesh always adds one layer on every patch** (inlet, far field, symmetry included) and
  then splits the listed patches into `nLayers`.
- Not supported (the script refuses): wheels, contact plinths, `flow.belt`,
  `flow.ground_no_slip_start`, relative layer sizes.

**Layer metric** (`wall_cells.py`, stdlib, Python 3.6). snappy's `nSurfaceLayers` field
has no cfMesh counterpart, so both meshes are measured the same way: for each wall face,
the height of the cell on it, h = 2 (face centre − cell centre) · n, which is a prism's
wall-normal thickness. *Near-target area fraction* = wall area whose first cell is at most
1.5 × the requested first-layer thickness. Checked on a real snappy mesh
(`sens_search_fast_r1_c17_ahmed_0deg`, 240 k cells, 1.2 s): median first cell on the body
5.828e-4 m = the requested 5.828e-4 m; near-target area 91.5 % (body) and 51.0 % (stilts)
against snappy's own first-layer coverage of 94.5 % and 50.7 % of faces.

## Cases

| Benchmark | Why | Layers |
| :--- | :--- | :--- |
| `ahmed_25deg` | bluff body, plain `standard` preset, scored on C<sub>D</sub> | 8, y⁺ 30 wall functions |
| `tyrrell026_ground_h0112` | wing in ground effect, scored on C<sub>L</sub> | the benchmark's 26 layers from 15 µm, ground layers on: the y⁺ ≈ 1 case where cfMesh is expected to be weak |

## Stage 1: mesh only

`--stage mesh`: both cases stop after one solver iteration (the Stage 2 mesh-screen
convention, `benchmarks/README-history.md` §9), 3 h walltime, 16 cores.

Recorded per case: cells, mesh verdict and RapidFOAM fatal issues (`evaluate_case`), maximum
non-orthogonality and skewness, mesh wall time and core-hours, first-cell heights and the
near-target area fraction per wall patch.

**Rule (fixed before any run).** A benchmark goes to Stage 2 only if all three hold:

1. the twin meshes and has no RapidFOAM fatal mesh issue;
2. the twin's cell count is within 0.5–2 × the control's;
3. the twin's near-target area fraction on the part walls (area-weighted over the parts) is
   at least the control's.

A missing value counts as a fail. `cfmesh_twin.py evaluate <control> <twin> --out ...` applies
the rule and writes the report.

## Stage 2: full solve (only for benchmarks that pass Stage 1)

`--stage solve`: both cases are solved as the benchmark normally is, and each is scored with
`run_benchmark.py evaluate` against `reference.json`. Only Ahmed 25° reached this stage. It is
scored on body-only C_d (reference 0.299).

**Rule (fixed on 2026-12-09, before the Stage 2 cases were generated).** cfMesh is *better* on
the benchmark if all four hold:

1. the twin's run is usable (`usable: true` from `run_benchmark.py evaluate`);
2. the twin's scored error `cd_error_pct` is at most 1 percentage point above the control's;
3. the twin job's core-hours are at most 1.5 × the control's. Core-hours are the whole job
   (mesh + solve) from `sacct`, Elapsed × AllocCPUS.
4. either the twin's `cd_error_pct` is lower than the control's, or its **in-band** share on
   the part walls is higher. In-band means the first cell is within 1.5 × the target either
   way: `in_band_area_fraction` from `wall_cells.py`, area-weighted over the parts.

Otherwise cfMesh is *not better*, and any missing value means *not better*.

The in-band share replaces the outline's one-sided layer measure. Stage 1 showed that measure
counts cells that are too thin. Its addition was the only change to the outline, made before
any Stage 2 case was generated.

Reported alongside the verdict, but not scored: C_l, total C_d with the stilts, realised y⁺ on
the parts, convergence, meshing and solve time, and peak memory.

One benchmark cannot justify switching meshers. A *better* verdict here makes cfMesh worth a
wider test, not a replacement for snappy.

## Running

```bash
.venv/Scripts/python.exe -m pip install manifold3d          # local only, generation needs it
.venv/Scripts/python.exe benchmarks/cfmesh/cfmesh_twin.py generate ahmed_25deg tyrrell026_ground_h0112 --stage mesh
# copy the four cases to the cluster checkout's cases/ and sbatch run.sh in each
python3 benchmarks/cfmesh/cfmesh_twin.py evaluate cases/cfm_mesh_ahmed_25deg_snappy_standard \
    cases/cfm_mesh_ahmed_25deg_cfmesh_standard --out benchmarks/cfmesh/archive/results/stage1_ahmed_25deg.json
```

The cluster has no manifold3d, so cases are generated locally; `cfmesh_twin.json` in each
case records the commit, whether the tree was dirty, the patch triangle counts and the
feature-edge count. cfMesh is the open-source build in ESI OpenFOAM v2606
(`plugins/cfmesh`), compiled into the user's `platforms` directory on the cluster.

## Results

### Stage 1 verdicts (twins from `96f8fb9`, controls from `cf5c76c`)

| | Ahmed 25° snappy | Ahmed 25° cfMesh | Tyrrell 0.112 snappy | Tyrrell 0.112 cfMesh |
| :--- | ---: | ---: | ---: | ---: |
| cells | 6.14 M | 6.92 M (1.13 ×) | 5.19 M | 5.75 M (1.11 ×) |
| fatal mesh issues | none | none | none | **15 k negative-volume cells, skewness 1.5e5** |
| max non-orthogonality / skewness | 66.7 / 3.17 | 63.4 / 2.57 | 64.9 / 3.47 | 177 / 146 228 |
| mesh time (core-hours) | 2,612 s (11.6) | **92 s (0.41)** | 1,268 s (5.6) | 1,370 s (6.1) |
| peak memory of the job (Slurm MaxRSS) | 85 GB | 62 GB | 75 GB | 21 GB |
| near-target share on the parts | 95.5 % | 100 % | 81.3 % | n/a (stopped by the guard) |
| **Stage 1** | | **go** | | **no-go** |

Reports: `results/stage1_ahmed_25deg.json`, `results/stage1_tyrrell026_ground_h0112.json`.

- **Ahmed passes all three checks, and meshes about 28 × faster in core-hours.**
- **Caveat the rule does not catch: cfMesh's first layer is about 5 × too thin.** Its median
  first cell is 0.106 mm on the body (0.095 mm on the stilts), against the 0.544 mm target that
  snappy hits (median 0.544 mm). The near-target measure only bounds the height from above
  (h ≤ 1.5 × target), so cells that are too thin still count.
  - Why: cfMesh splits its one forced layer, about a surface cell thick, into the 8 layers
    with ratio 1.1. `maxFirstLayerThickness` only caps the first layer; it does not set it.
  - Effect: this case targets y⁺ ≈ 30 for wall functions, so a 5 × thinner first cell puts y⁺
    near 6, in the buffer layer where wall functions are least accurate.
- **Tyrrell fails check 1.** With the levels fixed, the cell count is fine (1.11 ×). But
  `cartesianMesh` left 15,144 negative-volume cells and 91 k wrongly oriented faces, and the
  invalid-cell guard stopped the job before the solver. This is cfMesh failing to build the
  26-layer, 15 µm stack on this geometry, not a translation error.

  **Cause: the layer stacks fold at the wing–endplate junction.**
  - *When it breaks:* the mesh was valid through every earlier step; cfMesh's own checks ended
    with 0 bad faces. When cfMesh split the one-cell boundary layer into 26 layers, about
    490 k bad faces appeared at once. Untangling then raised that to about 589 k.
  - *Where:* `checkMesh`'s cell sets were exported with `foamToVTK` and their cell centres
    located. 14,235 of the 15,144 negative-volume cells (94 %), and 88 % of the concave cells,
    sit within about 1.5 mm inboard of the endplate's inner face (x ≈ 0.548–0.550 m), inside
    the wing's thickness. They are densest near the leading edge (z ≈ +0.10 to +0.11 m) and
    the trailing edge (z < −0.09 m).
  - *Why there:* the wing runs about 1 mm into the endplate, so the fluid surface has a sharp,
    profile-shaped inside corner. Both walls carry the full 26-layer stack, and the two stacks
    run into each other in that corner. Where the profile curves tightly, near the leading and
    trailing edges, the split folds cells.
  - *What it isn't:* the ground has no negative cells. Its 50 k flagged cells are 15 µm
    layers under 40 mm cells: very thin, but valid.
  - *Contrast with snappy:* snappy collapses layers it cannot fit, which is why the control's
    endplate is only 36.2 % near target. cfMesh builds every requested layer, so the stack
    inverts instead.

### Stage 2 verdict: Ahmed 25° (cases from `2725756`)

| | snappy (control) | cfMesh (twin) |
| :--- | ---: | ---: |
| body C_d (reference 0.299) | 0.2964 | 0.3158 |
| `cd_error_pct` | **0.88** | **5.62** |
| body C_l (Meile et al. lift 0.345 up = −0.345 here) | −0.380 | −0.196 |
| total C_d with stilts | 0.323 | 0.343 |
| run status | converged at iteration 1,763 | `completed`: all 2,500 iterations, not converged (drag still drifting ±1.1 % over the monitor window) |
| average y⁺, body / stilts (target 30, band 15–45) | 30.7 / 38.6 | **5.1 / 4.4** |
| in-band first-cell share on the parts | 92.9 % | **0 %** |
| near-target (one-sided) share on the parts | 95.5 % | 100 % |
| meshing time | 2,671 s | 102 s |
| whole job, core-hours (Elapsed × 16) | 119.1 | 169.3 (1.42 ×) |
| peak memory of the job (Slurm MaxRSS) | 78 GB | 65 GB |

The rule, check by check:

1. Twin usable: **pass**.
2. Twin error at most 1 point above the control's (limit 1.88 %): **fail**, at 5.62 %.
3. Core-hours at most 1.5 ×: **pass**, at 1.42 ×.
4. Lower error, or higher in-band share: **fail** on both.

**Verdict: cfMesh is not better.**

Reports: `results/stage2_ahmed_25deg_snappy.json` and `results/stage2_ahmed_25deg_cfmesh.json`
(`run_benchmark.py evaluate --json`), plus `results/stage2_ahmed_25deg_twin.json`
(`cfmesh_twin.py evaluate`, for cells, mesh time and the layer shares). Their `git_sha` is the
cluster checkout at scoring time (`7b4540d`). The cases themselves record `2725756` in
`cfmesh_twin.json`.

The thin first layer flagged in Stage 1 explains the result. The body's average y⁺ is 5.1, as
predicted from the first-cell heights. The forces are worse: drag is 5.6 % high and lift is about
half the measured value. The solve is also harder: it did not converge in 2,500 iterations,
where snappy converged in 1,763. cfMesh's 26 × faster meshing does not make up for the longer
solve.

### Run log

All four Stage 1 cases were generated from commit `cf5c76c` with a clean tree and submitted
on 2026-12-09 (jobs 337783–337786, 16 cores, 2 GB per core, 3 h).

- **Ahmed 25°, cfMesh twin, attempt 1 (job 337783): ran out of memory.** `cartesianMesh`
  built the refined mesh and the forced first layer (about 1.33 M layer cells) and untangled
  it to zero bad faces. It then crashed with a bus error after 8.6 min, while splitting that
  layer into the 8 requested layers. Slurm recorded a peak of 67 GB for the single
  `cartesianMesh` process against the 32 GB the job requested. The snappy control meshed
  4.8 M cells before layers within the same 32 GB, spread over 16 MPI ranks. Its logs are
  kept in the case under `attempt1_337783/`.
- **Ahmed 25°, cfMesh twin, attempt 2 (job 337806):** the same case, with only
  `--mem-per-cpu` raised from 2 GB to 6 GB (96 GB) in `run.sh`. The cores, walltime, mesh
  settings and Stage 1 rule are unchanged. Re-running answers whether cfMesh's mesh passes;
  the comparison reports its peak memory beside the control's as a cost.
- **Tyrrell h/c 0.112, cfMesh twin (job 337785): no-go.** `cartesianMesh` finished in
  1,815 s (8.1 core-hours) with **32.5 M cells**, 6.3 × the snappy control's 5.19 M, so check 2
  fails. The layer split alone added about 13 M cells: cfMesh built the full 26-layer stack from
  15 µm on all 10 m² of ground, where the control has a near-target first cell on only 4.7 % of
  the ground. Untangling ended with about 60 k inverted faces, and the serial `checkMesh` was
  killed for running out of memory at 32 GB, so check 1 and check 3 have no value (each counts
  as a fail). Control on the part walls: 81.3 % of the area near target (wing 89.9 %,
  endplate 36.2 %); meshing time 1,268 s (5.6 core-hours).
- **Evaluator fixes made after the first Tyrrell evaluation, before Ahmed was scored.** The
  rule itself is unchanged; these make `evaluate` apply it as written.
  - Check 1 had passed on a `checkMesh` log that a kill cut short. It now counts as a missing
    value.
  - The near-target fraction had included the ground. It is now averaged over the part walls
    only, as the rule says.
  - snappy's meshing time had read 0 s because its logs carry no `ClockTime` lines. The time is
    now read from "Finished meshing in".
- **Both cfMesh twins above are void: the translation over-refined them.** The `meshDict` asked
  for exact level sizes, so cfMesh's wake boxes, distance shells and feature edges came out one
  level finer than snappy's. That means half the cell size and 8 × the cells in each region.
  - The Tyrrell log shows the near-wake box at level 12 (2.5 mm cells) where snappy uses level 11
    (5 mm). That is about 11 M cells instead of 1.4 M, and 18.35 M cells before any layers.
  - The extra wall faces also inflated the layer split.
  - The Ahmed out-of-memory crash almost certainly has the same cause.

  The Tyrrell no-go and the Ahmed memory failure therefore measure the translation, not
  cfMesh. Job 337806 was cancelled before it started. The old twin directories are kept on the
  cluster with a `_void_levels` suffix. The Stage 1 rule is unchanged.
- **Twins, attempt with the level fix.** Both twins were regenerated from the commit that fixes
  the translation. The snappy controls are reused: the fix does not touch them, and they were
  generated from `cf5c76c`. Each twin runs on 16 cores at 6 GB per core (96 GB), so a memory
  limit does not end the run early. Peak memory is reported as a cost.
- **Stage 2, Ahmed 25° (jobs 337866 snappy, 337867 cfMesh), submitted 2026-12-09.** Both
  were generated from `2725756` with a clean tree: 16 cores, 16 h walltime, 2,500 iterations.
  After generation, the twin's `--mem-per-cpu` was raised from 2 GB to 6 GB, because its Stage 1
  mesh peaked at 62 GB. Memory is not part of the rule. snappy finished in 7.4 h, converged at
  iteration 1,763; cfMesh finished in 10.6 h after all 2,500 iterations.
