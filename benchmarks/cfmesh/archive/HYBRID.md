# Hybrid experiment: cfMesh volume mesh + snappyHexMesh layers

**Status: built 2026-12-13; Stage 0 run and passed the same day; Stage 1 run the same day and
failed on both benchmarks, so Stage 2 is not run (see *Results*).** `--variant hybrid` is in `cfmesh_twin.py`, with tests in `tests/test_cfmesh_twin.py`.
The rules below are
fixed now, before any case is generated. As in [README.md](../README.md), any later change to them is
written down here with its reason before the affected cases are generated.

## Question

The cfMesh experiment ([README.md](../README.md)) found two things:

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
−10.8 %** against a ±10 % tolerance ([../README.md](../../README.md)). Ahmed 25° passes at 0.9 %.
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

### Stage 0: Ahmed 25° at `fast`, mesh only (2026-12-13)

Jobs 338637 (control) and 338638 (hybrid), both on `cpu-sr850-01`, 16 cores, both `COMPLETED`
with exit code 0. Both cases were generated locally from `5387270`. `cfmesh_twin.json` records
`dirty: true`, but only because of untracked folders; no tracked file differed from the commit.
Report: `results/hybrid_stage0_ahmed_25deg_fast.json`.

**Check 1, can cfMesh's own layer be turned off: no.** In
`plugins/cfmesh/.../cartesianMeshGenerator.C` (v2606), the `boundaryLayerGeneration` step calls
`addLayerForAllPatches()` unconditionally. A `boundaryLayers` dictionary only controls the later
refinement step. The only way to skip it is `workflowControls { stopAfter edgeExtraction; }`, which
also skips cfMesh's final mesh optimisation, so it is not used. The forced layer stays:
`cartesianMesh` added 134,382 layer cells. snappy's layers grow on top of it.

**Check 2, does the layering pass run on a cfMesh mesh: pass.** snappy finished "without any
errors", wrote `nSurfaceLayers`, and reported layers on both part patches.

| | snappy (control) | hybrid |
| :--- | ---: | ---: |
| cells | 1.38 M | 1.46 M (1.06 ×) |
| mesh verdict | bad | marginal |
| concave cells (checkMesh) | 24,788 | 3,298 |
| max non-orthogonality / skewness | 64.6 / 3.33 | 65.0 / 3.95 |
| average layers, body / stilts (of 8, snappy's table) | 7.54 / 3.22 | 7.73 / 6.20 |
| in-band first cell, body / stilts | 95.8 % / 32.2 % | 97.8 % / 72.2 % |
| in-band on the parts, area-weighted | 95.0 % | 97.5 % |
| mesh time (core-hours) | 119 s (0.53) | 36 s (0.16) |
| whole job elapsed | 2 min 46 s | 1 min 25 s |

Stage 0 is not scored. The Stage 1 rule, applied to this pair only to show how it reads, gives
*go*: every check holds, and the gain comes from the core-hours arm (0.30 ×). The in-band gain is
+2.5 points, short of the +5 needed for that arm. This is `fast` on Ahmed, so it says nothing
about Stage 1 at `standard` or about Tyrrell.

What stands out:
- The **stilts**, where snappy's layers collapse, get nearly twice the layers (6.2 against 3.2),
  and their in-band share rises from 32 % to 72 %. The body, already near target, barely changes.
- **Concave cells fall by 7.5 ×.** snappy's 2:1 refinement steps are the usual source of these
  ([domain conventions](../../../wiki/pages/domain-conventions.md)).
- **Max skewness is higher** (3.95 against 3.33). Both are below checkMesh's limit of 4.

### Stage 1: Tyrrell h/c 0.112 and Ahmed 25° at `standard`, mesh only (2026-12-13)

Jobs 338642–338645, all on `cpu-sr850-01`, 16 cores, all `COMPLETED` with exit code 0. Reports:
`results/hybrid_stage1_tyrrell026_ground_h0112.json` and `results/hybrid_stage1_ahmed_25deg.json`,
both written by `cfmesh_twin.py evaluate` on the cluster.

**Verdict: no go on both benchmarks.** Neither goes to Stage 2.

| Check | Tyrrell | Ahmed |
| :--- | :---: | :---: |
| 1. meshes, checkMesh complete, no fatal issue | pass | pass |
| 2. cells within 0.5–2 × | pass (0.80 ×) | pass (1.06 ×) |
| 3. verdict no worse | pass (bad / bad) | pass (bad / bad) |
| 4. in-band at most 2 points below | **fail** (−8.4 points) | **fail** (−7.8 points) |
| 5. a gain (+5 points in-band, or ≤ 0.5 × core-hours) | **fail** (0.85 ×) | pass (0.16 ×) |

| Tyrrell h/c 0.112 | snappy (control) | hybrid |
| :--- | ---: | ---: |
| cells | 5.19 M | 4.16 M |
| concave cells (checkMesh) | 98,742 | 47,378 |
| max non-orthogonality / skewness | 64.9 / 3.47 | 65.0 / 3.06 |
| average layers, endplate / wing / ground (of 26) | 13.1 / 23.9 / 16.5 | 6.8 / 22.6 / 15.9 |
| in-band first cell, endplate / wing | 35.1 % / 88.9 % | 7.8 % / 84.2 % |
| in-band on the parts, area-weighted | 80.3 % | 71.9 % |
| endplate first cell, median / target | 4.1 × | 10.0 × |
| mesh time (core-hours) | 1,319 s (5.86) | 1,126 s (5.00) |

| Ahmed 25° | snappy (control) | hybrid |
| :--- | ---: | ---: |
| cells | 6.14 M | 6.53 M |
| concave cells (checkMesh) | 98,617 | 17,264 |
| max non-orthogonality / skewness | 66.7 / 3.17 | 64.9 / 4.85 |
| average layers, body / stilts (of 8) | 7.10 / 2.19 | 7.17 / 5.93 |
| in-band first cell, body / stilts | 93.4 % / 54.5 % | 85.9 % / 15.0 % |
| near-target first cell, body / stilts | 95.9 % / 65.7 % | 97.0 % / 97.6 % |
| in-band on the parts, area-weighted | 92.9 % | 85.1 % |
| stilts first cell, median / target | 1.25 × | 0.52 × |
| mesh time (core-hours) | 2,278 s (10.1) | 376 s (1.67) |

What it shows:
- **The endplate gets worse, not better.** It was the reason for the experiment. Its average layer
  count halves (13.1 to 6.8) and its in-band share falls from 35 % to 8 %. A cleaner volume mesh
  around the wing–endplate corner did not stop snappy's layers collapsing there. By the outcome
  list under Stage 2, that points at snappy's layer algorithm rather than the volume mesh, though
  this is Stage 1 evidence only, with no solve behind it.
- **On Ahmed the hybrid's first cells are too thin, not too thick.** Near-target (one-sided) share
  rises everywhere, but in-band (two-sided) falls: the stilts' median first cell is half the
  target, and the body's 10th percentile is 0.32 mm against 0.54 mm. The likely cause is cfMesh's
  forced one-cell layer (Check 1 above) being left as the wall cell where snappy's layers do not
  sit on top of it. At `fast` (Stage 0) this did not show.
- **What the hybrid does do well:** far fewer concave cells (2 × fewer on Tyrrell, 5.7 × on Ahmed)
  and a 6 × cheaper Ahmed mesh. Skewness on Ahmed rises to 4.85, past checkMesh's limit of 4.
- Peak memory from `sacct` (batch-step MaxRSS) was 48–94 GB, above what the controls were
  allocated, so it is not a reliable per-job figure and is not used here.

### Run log

- **Stage 1 submitted 2026-12-13:** jobs 338642 (Ahmed control), 338643 (Ahmed hybrid), 338644
  (Tyrrell control) and 338645 (Tyrrell hybrid). All four were generated locally from `5387270`.
  `dirty: true` comes only from the uncommitted Stage 0 notes and report; no code differed. Each
  job has 16 cores and 3 h walltime; the hybrids have 6 GB per core, the controls 2 GB.
