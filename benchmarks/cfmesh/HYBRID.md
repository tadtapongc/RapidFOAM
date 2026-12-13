# Hybrid experiment: cfMesh volume mesh + snappyHexMesh layers

**Status: built 2026-12-13, not yet run.** `--variant hybrid` is in `cfmesh_twin.py`, with tests in
`tests/test_cfmesh_twin.py`. No case has been submitted. The rules below are
fixed now, before any case is generated. As in [README.md](README.md), any later change to them is
written down here with its reason before the affected cases are generated.

## Question

The cfMesh experiment ([README.md](README.md)) found two things:

- cfMesh's **volume mesh** is good: 26 × faster meshing on Ahmed 25°, and lower skewness
  (2.57 against 3.17).
- cfMesh's **boundary layers** are the problem. The first cell can't be set (5 × too thin on
  Ahmed), and stacks fold at concave junctions (15 k inverted cells at the Tyrrell
  wing–endplate corner).

snappy's layers have the opposite profile. They hit the requested first cell (Ahmed median
0.544 mm against a 0.544 mm target), but collapse where they cannot fit: the Tyrrell h/c 0.112
endplate is only 36.2 % near target, and the ground 4.7 %.

**Question.** If cfMesh builds the volume mesh *without* its own layers, and snappyHexMesh's
existing layering pass (`snappyHexMeshDict_layering`, `castellatedMesh false; snap false;
addLayers true`) adds the layers, is the result at least as good as snappy alone? Does it give
better layer coverage, a cheaper job, or both?

**Hypothesis.** snappy drops layers where the cells next to the wall are poor, and cfMesh's
near-wall cells are less skewed than snappy's snapped cells. So the same layer settings may
survive on more of the wall, especially at the endplate. This is a guess to test, not an
expectation: snappy's collapse at concave corners may be geometric and stay the same on any
volume mesh.

**What this experiment can't fix.** The layer algorithm is still snappy's. If the endplate
coverage does not improve here, the next step is a layer generator of our own, not more mesher
swaps.

## Why it is worth a run

The recorded Tyrrell h/c 0.112 benchmark (wall-resolved, 15 µm first layer) **fails C_L at
−10.8 %** against a ±10 % tolerance ([../README.md](../README.md)). Ahmed 25° passes at 0.9 %.
So Tyrrell is the case to win and Ahmed is the case not to lose.

## Method

`cfmesh_twin.py generate <benchmark> --variant hybrid` writes two cases from one RapidFOAM
generation:

| Case | Mesh step | Everything else |
| :--- | :--- | :--- |
| `hyb_<stage>_<bench>_snappy_<fidelity>` (control) | as generated: blockMesh + snappyHexMesh, two-pass | as generated |
| `hyb_<stage>_<bench>_hybrid_<fidelity>` (hybrid) | `cartesianMesh` with **no** `patchBoundaryLayers` → `decomposePar` → the control's own `snappyHexMeshDict_layering`, unchanged | identical: `0/`, schemes, solver, function objects, monitor, job script outside the MESH step |

Because the hybrid runs the control's layering dictionary byte for byte, the layer settings
(count, expansion, first-layer height, quality gate, `layering_relaxed` on Tyrrell) are the
same by construction. Only the mesh the layers grow on is different.

**Hybrid MESH section** (`hybrid_run_script()`): the control's MESH steps up to and including
snappy pass 1 are replaced; everything after pass 1 is the control's own text, byte for byte.

1. `surfaceFeatureExtract`, `checkSurfaceMesh`, then `cartesianMesh`, as in the cfMesh twin.
   `OMP_NUM_THREADS` is set for `cartesianMesh` only, not exported. The cfMesh twin exports it,
   so its MPI steps and solve ran with it set.
2. A guard that stops the job if `snappyHexMeshDict_layering` is missing. Without it the
   control's `if [ -f ... ]` would skip the layer pass silently.
3. `decomposePar`.
4. The control's text: the layering pass, parallel `checkMesh`, the `nSurfaceLayers` copy and
   `layer_summary.py`, the invalid-cell guard, `reconstructParMesh`, `renumberMesh`, then
   `wall_cells.py`.

Because the hybrid runs snappy's layer pass, it writes `nSurfaceLayers`. So both cases also
get snappy's own coverage numbers (`meshDiagnostics/first_layer.json`), next to the
`wall_cells.py` metric.

**Reused unchanged from the cfMesh twin:** the closed fluid surface (manifold3d boolean, `.fms`
at full precision), the 1.5 × level-size translation, `renameBoundary` (patch names must match
for the layering dict to find them), the unsupported-feature guard and the wall-cell metric.

**Known gaps, inherited:** no equivalent for snappy's curvature level `hi`, gap refinement or the
castellate/snap quality gates. The hybrid is therefore coarser than the control on curved
regions. This is reported, not corrected.

**Code (all outside `src/`):**
- `build_mesh_dict(..., layers=False)` leaves out `boundaryLayers`; the rest of the
  translation is identical (tested);
- `convert_to_hybrid()` keeps `snappyHexMeshDict_layering` and the part STLs, and removes the
  rest of the snappy inputs. It refuses a case without a layering dict;
- `mesher_of()` recognises the hybrid by `meshDict` plus the layering dict. Mesh time is
  `surfaceFeatureExtract` + `cartesianMesh` + `decomposePar` + the layering pass +
  `reconstructParMesh`;
- `hybrid_stage1_decision()` (applied by `evaluate` when the twin is a hybrid) and
  `hybrid_stage2_decision()` (the `decide2` subcommand) apply the rules below.
  `VERDICT_ORDER` is checked against `postproc.checkmesh` by a test.

## Stage 0: does it run at all? (not scored)

Two plumbing checks on Ahmed 25° at `fast`, mesh only, before anything else:

1. **Can cfMesh's own layer be turned off?** The cfMesh twin found that cfMesh "always adds one
   layer on every patch". Read `plugins/cfmesh` in the cluster's v2606 source for a switch.
   - If there is one, use it.
   - If not, keep the forced layer and say so. snappy then grows its layers on top of a
     one-cell prism layer, and Stage 1 measures whether that matters.
2. **Does the layering pass run on a cfMesh mesh?** Pass if snappy finishes, writes
   `nSurfaceLayers`, and its log reports added layers on the part patches.

If check 2 fails, the experiment stops here and the reason is recorded.

## Stage 1: mesh only

Benchmarks: `tyrrell026_ground_h0112` (the target) and `ahmed_25deg` (the guard). Both use
`standard`, `--stage mesh`, 16 cores, 6 GB per core (`cartesianMesh` peaked at 62 GB on Ahmed).

**Fresh controls.** The controls are regenerated from the same commit as the hybrids, rather
than reusing the `cf5c76c` controls. Those predate the in-band measure (their reports have
`in_band_area_fraction: null`), and one commit for both cases keeps the comparison clean.

**Rule (fixed 2026-12-13, before any run).** A benchmark goes to Stage 2 only if all five hold:

1. the hybrid meshes, its `checkMesh` log is complete, and it has no RapidFOAM fatal mesh issue;
2. the hybrid's cell count is within 0.5–2 × the control's;
3. the hybrid's mesh verdict is no worse than the control's;
4. the hybrid's **in-band** area fraction on the part walls is no more than 2 points below the
   control's. In-band means the first cell is within 1.5 × the target either way: the two-sided
   measure that the cfMesh experiment showed is needed;
5. at least one gain:
   - in-band share on the part walls at least 5 points above the control's, **or**
   - mesh core-hours at most 0.5 × the control's.

A missing value counts as a fail.

Reported alongside, not scored: in-band and near-target share per patch (endplate, wing, ground,
body, stilts), snappy's own `first_layer.json` coverage and average layer count per patch, max
non-orthogonality and skewness, concave-cell fraction, and peak memory.

## Stage 2: full solve (only for benchmarks that pass Stage 1)

Each case is solved as its benchmark normally is and scored with `run_benchmark.py evaluate`
against `reference.json`: C_L and C_D on Tyrrell (C_L is the primary quantity), body C_d on
Ahmed.

**Rule (fixed 2026-12-13, before any run).** The hybrid is *better* on a benchmark if all three
hold:

1. its run is usable;
2. on every scored quantity, its error is at most 1 point above the control's;
3. at least one gain:
   - its error on the primary quantity is at least 1 point lower than the control's, **or**
   - its whole-job core-hours (Elapsed × AllocCPUS from `sacct`) are at most 0.8 × the
     control's.

Otherwise the hybrid is *not better*, and any missing value means *not better*.

Reported alongside, not scored: whether the score passes the benchmark's own tolerance,
realised y⁺ per patch, convergence iteration, solve time and peak memory.

**What the outcomes mean:**
- *Better on both:* worth a wider test, starting with the other Tyrrell heights, then DrivAer.
  This still doesn't make it a default; RapidFOAM's mesher stays snappy until that wider test.
- *Better on Tyrrell only:* recorded as such. A hybrid that loses on Ahmed is not a candidate.
- *Not better, endplate coverage unchanged:* the collapse is in snappy's layer algorithm, not
  the volume mesh. That is the evidence for writing our own layer step.

## Cost

Stage 1: four mesh-only jobs. For scale, the earlier Stage 1 meshes took 5.6–11.6 core-hours
(snappy) and 0.4–6.1 (cfMesh).

Stage 2 on Ahmed: about 120–170 core-hours per case, from the cfMesh Stage 2. The Tyrrell
wall-resolved solve has no recorded core-hours in this folder. Read them from `sacct` for the
recorded run before submitting.

## Running

```bash
# Stage 0 (plumbing): Ahmed at fast, mesh only
.venv/Scripts/python.exe benchmarks/cfmesh/cfmesh_twin.py generate ahmed_25deg \
    --variant hybrid --stage mesh --fidelity fast
# Stage 1
.venv/Scripts/python.exe benchmarks/cfmesh/cfmesh_twin.py generate ahmed_25deg tyrrell026_ground_h0112 \
    --variant hybrid --stage mesh
# copy the cases to the cluster checkout's cases/, raise --mem-per-cpu to 6G in the hybrid's run.sh,
# and sbatch run.sh in each. evaluate picks the hybrid rule from the twin's mesher:
python3 benchmarks/cfmesh/cfmesh_twin.py evaluate \
    cases/hyb_mesh_tyrrell026_ground_h0112_snappy_standard \
    cases/hyb_mesh_tyrrell026_ground_h0112_hybrid_standard \
    --out benchmarks/cfmesh/results/hybrid_stage1_tyrrell026_ground_h0112.json
# Stage 2: score each case with run_benchmark.py evaluate --json, take core-hours from sacct, then
python3 benchmarks/cfmesh/cfmesh_twin.py decide2 control_eval.json hybrid_eval.json \
    --primary cl --core-hours <control> <hybrid> \
    --out benchmarks/cfmesh/results/hybrid_stage2_tyrrell026_ground_h0112.json
```

The memory setting is not part of either rule. Peak memory is reported as a cost.

## Results

None yet.
