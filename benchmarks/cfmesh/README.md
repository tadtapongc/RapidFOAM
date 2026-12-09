# cfMesh experiment: snappyHexMesh vs cfMesh on the same benchmark

**Question.** Given the same sizing, does cfMesh (`cartesianMesh`) give RapidFOAM's benchmark
cases a usable mesh with boundary layers closer to the requested first-layer thickness than
snappyHexMesh, and, if so, are the forces at least as close to the wind tunnel?

This is an experiment, not a feature. It lives outside `src/`; nothing in the package
depends on it, and no default changes. Plan and rule written 2026-12-09, before any run.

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
| surface level `[lo, hi]` | `localRefinement` per part, `cellSize` = base / 2^lo |
| edge level | `edgeMeshRefinement` on the part's `.eMesh` (from `surfaceFeatureExtract`) |
| distance shells `(d, level)` | `surfaceMeshRefinement` on the part STL, `refinementThickness` d |
| refinement boxes (wake boxes) | `objectRefinements`, `type box` |
| layers `n_layers`, `expansion_ratio`, `first_layer_thickness`; ground layers | `boundaryLayers.patchBoundaryLayers`: `nLayers`, `thicknessRatio`, `maxFirstLayerThickness` |
| blockMesh patch types | `renameBoundary` (same names and types) |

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
convention, `benchmarks/README.md` §9), 3 h walltime, 16 cores.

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

`--stage solve`: both cases solved as the benchmark is. Scored with
`run_benchmark.py evaluate` against `reference.json` as usual, and compared on: |error| of
the scored coefficient, run status and convergence, realised y⁺ on the parts, total
core-hours. Outline of the rule: cfMesh is better on a benchmark if its run is usable, its
scored error is no more than 1 point worse than the control's, and either its error is lower
or its layer metric is better at no more than 1.5 × the core-hours. The exact rule is fixed
here before any Stage 2 run.

## Running

```bash
.venv/Scripts/python.exe -m pip install manifold3d          # local only, generation needs it
.venv/Scripts/python.exe benchmarks/cfmesh/cfmesh_twin.py generate ahmed_25deg tyrrell026_ground_h0112 --stage mesh
# copy the four cases to the cluster checkout's cases/ and sbatch run.sh in each
python3 benchmarks/cfmesh/cfmesh_twin.py evaluate cases/cfm_mesh_ahmed_25deg_snappy_standard \
    cases/cfm_mesh_ahmed_25deg_cfmesh_standard --out benchmarks/cfmesh/results/stage1_ahmed_25deg.json
```

The cluster has no manifold3d, so cases are generated locally; `cfmesh_twin.json` in each
case records the commit, whether the tree was dirty, the patch triangle counts and the
feature-edge count. cfMesh is the open-source build in ESI OpenFOAM v2606
(`plugins/cfmesh`), compiled into the user's `platforms` directory on the cluster.

## Results

None yet.
