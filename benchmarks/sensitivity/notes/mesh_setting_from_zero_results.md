# Mesh-setting study from zero: results log

Companion results log for the pre-registered plan
[`mesh_setting_from_zero.md`](mesh_setting_from_zero.md) (revision 15, tag
`mesh-setting-study-from-zero-v15`, 2026-12-18). The plan rules are not edited in this log.
Every result is recorded, pass or fail; machine-readable copies live in
[`../spaces/phase1_step1_results.json`](../spaces/phase1_step1_results.json),
[`../spaces/phase1_step2a_results.json`](../spaces/phase1_step2a_results.json) and
[`../spaces/phase1_step2a_extension_results.json`](../spaces/phase1_step2a_extension_results.json)
(step 2(b) specs: [`../spaces/phase1_step2b_specs.json`](../spaces/phase1_step2b_specs.json)).

## Owner decisions (dated, before the relevant runs)

- **2026-12-18 - Phase 1 step 2(b) `auto_gap`:** the owner decided by engineering decision to keep
  the current `auto_gap` setting with the extra gap-refinement level
  (`gapLevel (4 l0 min(l1 + 1, max_surface_level))`). Stated reason: owner preference to keep it on.
  The 24-run step-2(b) comparison against the no-extra-level arm will still be run and recorded; its
  pre-registered rule verdict will be recorded as it comes out. If the rule selects no-extra-level,
  this owner engineering decision takes precedence and will be recorded explicitly as an engineering
  judgement against the rule verdict, with the reason above. The pre-registered plan text is
  unchanged.
- **2026-12-19 - Phase 1 step 2(a) extension (declared before any extension runs):** the recorded
  step-2(a) plateau rule left three counts unsettled at the largest tested level: `nSolveIter`
  (300), `nFeatureSnapIter` (20) and layer `nRelaxIter` (60). The owner declares an extension with
  higher levels only, run before step 2(b): `nSolveIter` 400 and 500 at `nFeatureSnapIter` 20;
  `nFeatureSnapIter` 25 and 30 at `nSolveIter` 300; layer `nRelaxIter` 90 and 120 (other caps held
  at 200; point A with RapidFOAM anchor and ESI main gate; 72 mesh-only runs on all 12 geometries).
  After evaluation the step-2(a) plateau rule is applied unchanged (same step-1 point-A thresholds
  T, five metrics, 11 decision geometries) to the combined ordered levels (original + extension):
  choose the next higher tested level after the smallest settled level, or the largest tested
  level and record it if none settles. The original step-2(a) result and record are unchanged; the
  extension outcome and any resulting budget changes are recorded additionally. Generated specs:
  `sensitivity/spaces/phase1_step2a_extension_specs.json`; submission awaits the owner's go-ahead.
  The step-2(b) specs generated earlier are provisional until the extension is evaluated.

## Phase 1 step 1 — 2026-12-18

### Provenance

- Cases root (cluster): `/work/project/escience/tadtapongc/RapidFOAM-cases/phase1_step1_preflight_v2`
- Submission map: `/work/project/escience/tadtapongc/RapidFOAM-cases/phase1_step1_submission_2026-12-18.tsv`
  (168 jobs, IDs 339465–339632)
- Evaluation: `python3 benchmarks/phase1.py evaluate --step 1` on the cluster (login node,
  Python 3.10 module, `PYTHONPATH=src`), written to
  `/work/project/escience/tadtapongc/RapidFOAM-cases/phase1_step1_evaluation_2026-12-18.json`
- Machine-readable record: `benchmarks/sensitivity/spaces/phase1_step1_results.json`
  (full evaluation rows, job outcomes, anchor bar records, noise S/T, r boundary, early solves;
  built with `benchmarks/phase1_record.py`; input hashes in its `sources` block)
- EV car is private (half model, SHA-256
  `f2b1e28561b21689a8b0dbfe0e0357b29df48147aa70e79565b0b8d13087b2d5`); only measured numbers
  are stored.

### Job outcomes

168 SLURM jobs finished with no jobs left in the queue: **164 COMPLETED** (exit `0:0`) and
**4 FAILED** (exit `1:0`), no timeouts, OOMs or cancellations. Total elapsed compute was
**433.14 core-hours** (from `sacct` elapsed × job cores; anchor repeats use the `16c`/`32c`/`48c`
suffix, r-boundary and early-solve jobs 16 cores per the manifest).

The four failed jobs are all tutorial-anchor cases aborted by `checkMesh` before the solver
(zero-/negative-volume cells; 9–10 failed mesh checks):

| Job ID | Case |
|---|---|
| 339596 | `p1_s1_solve_tutorial_tyrrell026_ground_h0112` |
| 339618 | `p1_s1_tutorial_tyrrell026_ground_h0112_16c` |
| 339624 | `p1_s1_tutorial_zerihan_double_datum_h0158_16c` |
| 339631 | `p1_s1_tutorial_zerihan_double_low_h0395_32c` |

These are mesh outcomes, not tooling reasons: they are recorded as failures and were not
re-run. No tooling deviation was needed.

### Bar outcomes

Evaluation summary (all 168 rows present): 156 gated cases, **51 pass** and **105 fail** the
pre-registered bar, 0 missing; the 12 `motorBike` reference cases **pass 0/12** (`motorBike`
never decides and is excluded from S/T).

| Group (gated) | Pass / Total |
|---|---|
| tutorial anchor, point A | 0 / 33 |
| RapidFOAM anchor, point A | 19 / 33 |
| RapidFOAM anchor, middle stack | 13 / 33 |
| RapidFOAM anchor, hardest stack | 14 / 33 |
| r-boundary candidates | 4 / 18 |
| early solves | 1 / 6 |

Anchor bar outcomes above use the complete-set reading: an anchor clears the bar on a geometry
only when all three core-count repeats (16/32/48) pass, because a complete anchor set fails the
bar if any repeat fails. Repeats passing (out of 3), by geometry:

| Benchmark | tutorial A | rapidfoam A | rapidfoam middle | rapidfoam hardest |
|---|---|---|---|---|
| ahmed_0deg | 0/3 | 3/3 | 3/3 | 3/3 |
| ahmed_12_5deg | 0/3 | 3/3 | 3/3 | 3/3 |
| ahmed_25deg | 0/3 | 3/3 | 1/3 | 3/3 |
| ahmed_35deg | 0/3 | 3/3 | 3/3 | 3/3 |
| tyrrell026_freestream | 0/3 | 2/3 | 0/3 | 0/3 |
| tyrrell026_ground_h0112 | 0/3 | 0/3 | 0/3 | 0/3 |
| zerihan_double_datum_h0158 | 0/3 | 0/3 | 0/3 | 0/3 |
| zerihan_double_datum_h0395 | 0/3 | 0/3 | 0/3 | 0/3 |
| zerihan_double_low_h0395 | 0/3 | 0/3 | 0/3 | 0/3 |
| windsor_squareback_nw | 0/3 | 3/3 | 3/3 | 2/3 |
| ev_car | 0/3 | 2/3 | 0/3 | 0/3 |
| motorbike (reference) | 0/3 | 0/3 | 0/3 | 0/3 |

Clear across all three repeats (decision geometries, 11): tutorial A 0/11; rapidfoam A 5/11
(Ahmed 0/12.5/25/35°, Windsor); rapidfoam middle 4/11 (Ahmed 0/12.5/35°, Windsor); rapidfoam
hardest 4/11 (Ahmed 0/12.5/25/35°). Failures and their exact messages are in the full rows of
the JSON record.

### Noise: repeat spread S and threshold T = 2 × S

For each decision geometry (10 tuning cases + EV car; `motorBike` excluded), metric and stack,
S = max − min over the 16/32/48-core repeats. At point A, S is the larger spread of the anchors
that clear the bar on that geometry; if one fails, the other is used; if both fail, S is the
larger of the two spreads and the entry is **flagged**. At middle/hardest, the RapidFOAM
spread is used when it clears the bar; otherwise the point-A S of the same geometry and metric
is used and the entry is flagged (`point_A_same_geometry_fallback`). Anchors clear the bar only
when all three repeats pass (see above).

Branch counts over the seven rule metrics (cells, max non-orthogonality, max skewness, coverage,
thickness built, skew faces > 4 count and per 10 000 wetted faces): point A 35/77 entries use a
bar-clearing anchor and 42/77 are flagged (both anchors fail the bar); middle and hardest each
have 28/77 un-flagged and 49/77 flagged fallbacks. `ev_car` coverage at point A gives
**S = 0.0019, T<sub>cover,EV</sub> = 0.0038** (source `rapidfoam`, flagged: both point-A anchors
fail the bar on the EV car). Full S, T, source, flag and per-repeat values are in the JSON
record; the threshold T tables below show the seven rule metrics.

**Point A (threshold T = 2 × S):**

| Geometry | cells | max_non_ortho | max_skewness | coverage | thickness_built | skew_faces_gt4 | skew_faces_per_10k |
|---|---|---|---|---|---|---|---|
| ahmed_0deg | 550 | 0.008106 | 0.07834 | 0.008 | 0 | 0 | 0 |
| ahmed_12_5deg | 182 | 1e-05 | 0.07834 | 0.0048 | 0.002 | 0 | 0 |
| ahmed_25deg | 1808 | 0.2401 | 9.88e-05 | 0.0196 | 0.0058 | 0 | 0 |
| ahmed_35deg | 1586 | 0.5494 | 0 | 0.0292 | 0.0044 | 0 | 0 |
| tyrrell026_freestream | 3.533e+04 | 0.4093 | 1.654 | 0.0828 | 0.0868 | 0 | 0 |
| tyrrell026_ground_h0112 | 4.336e+04 | 103.6 | 446.4 | 0.1326 | 0.174 | 88 | 29.1 |
| zerihan_double_datum_h0158 | 9.019e+04 | 138.2 | 23.65 | 0.0912 | 0.1064 | 14 | 1.96 |
| zerihan_double_datum_h0395 | 1.379e+05 | 0.1118 | 4.947 | 0.2022 | 0.2284 | 152 | 21.8 |
| zerihan_double_low_h0395 | 9.696e+04 | 205.3 | 5.609 | 0.2192 | 0.1586 | 12 | 1.64 |
| windsor_squareback_nw | 3.421e+04 | 0.04198 | 2.26e-05 | 0.03 | 0.0218 | 0 | 0 |
| ev_car | 4902 | 0.146 | 5.212 | 0.0038 | 0.006 | 14 | 1.12 |

**Middle stack (threshold T = 2 × S):**

| Geometry | cells | max_non_ortho | max_skewness | coverage | thickness_built | skew_faces_gt4 | skew_faces_per_10k |
|---|---|---|---|---|---|---|---|
| ahmed_0deg | 1816 | 6e-06 | 0 | 0.0116 | 0.0004 | 0 | 0 |
| ahmed_12_5deg | 9000 | 3.2e-05 | 0 | 0.0118 | 0.0078 | 0 | 0 |
| ahmed_25deg | 1808 | 0.2401 | 9.88e-05 | 0.0196 | 0.0058 | 0 | 0 |
| ahmed_35deg | 1866 | 0.00056 | 0.02848 | 0.0316 | 0.002 | 0 | 0 |
| tyrrell026_freestream | 3.533e+04 | 0.4093 | 1.654 | 0.0828 | 0.0868 | 0 | 0 |
| tyrrell026_ground_h0112 | 4.336e+04 | 103.6 | 446.4 | 0.1326 | 0.174 | 88 | 29.1 |
| zerihan_double_datum_h0158 | 9.019e+04 | 138.2 | 23.65 | 0.0912 | 0.1064 | 14 | 1.96 |
| zerihan_double_datum_h0395 | 1.379e+05 | 0.1118 | 4.947 | 0.2022 | 0.2284 | 152 | 21.8 |
| zerihan_double_low_h0395 | 9.696e+04 | 205.3 | 5.609 | 0.2192 | 0.1586 | 12 | 1.64 |
| windsor_squareback_nw | 7.405e+04 | 0.02577 | 0.503 | 0.0566 | 0.0398 | 2 | 0.14 |
| ev_car | 4902 | 0.146 | 5.212 | 0.0038 | 0.006 | 14 | 1.12 |

**Hardest stack (threshold T = 2 × S):**

| Geometry | cells | max_non_ortho | max_skewness | coverage | thickness_built | skew_faces_gt4 | skew_faces_per_10k |
|---|---|---|---|---|---|---|---|
| ahmed_0deg | 5314 | 4e-06 | 0 | 0.002 | 0.0028 | 0 | 0 |
| ahmed_12_5deg | 5338 | 0.1185 | 0 | 0.014 | 0.006 | 0 | 0 |
| ahmed_25deg | 3.048e+04 | 0.05328 | 0.8628 | 0.0548 | 0.0254 | 0 | 0 |
| ahmed_35deg | 1.098e+04 | 2e-05 | 0.02009 | 0.0126 | 0.0172 | 0 | 0 |
| tyrrell026_freestream | 3.533e+04 | 0.4093 | 1.654 | 0.0828 | 0.0868 | 0 | 0 |
| tyrrell026_ground_h0112 | 4.336e+04 | 103.6 | 446.4 | 0.1326 | 0.174 | 88 | 29.1 |
| zerihan_double_datum_h0158 | 9.019e+04 | 138.2 | 23.65 | 0.0912 | 0.1064 | 14 | 1.96 |
| zerihan_double_datum_h0395 | 1.379e+05 | 0.1118 | 4.947 | 0.2022 | 0.2284 | 152 | 21.8 |
| zerihan_double_low_h0395 | 9.696e+04 | 205.3 | 5.609 | 0.2192 | 0.1586 | 12 | 1.64 |
| windsor_squareback_nw | 3.421e+04 | 0.04198 | 2.26e-05 | 0.03 | 0.0218 | 0 | 0 |
| ev_car | 4902 | 0.146 | 5.212 | 0.0038 | 0.006 | 14 | 1.12 |

Supplementary metrics (illegal faces, snappy wall time, wetted faces) and the exact S values are
in the JSON record. Snap and layer iteration counts were not parsed by the evaluator (`null` in
all rows); as the plan states, those caps are swept in step 2 rather than read.

### Thin-stack ratio r boundary

All 18 runs are recorded in the JSON. r is only a pool-rejection threshold; it does not change a
mesh. The reference point-A anchor coverage is the RapidFOAM anchor at point A on the EV car
(`16c`/`32c`/`48c`: 0.8584 / 0.8580 / 0.8599; mean 0.8588; tutorial anchor 0.8925 / 0.8927 /
0.8922 recorded for context), with **T<sub>cover,EV</sub> = 0.0038**.

| r (predicted EV ratio) | EV car | Tyrrell h0112 | Zerihan datum h0158 | all 3 clear | EV coverage within T of RF anchor |
|---|---|---|---|---|---|
| 0.07 (0.0701) | fail (cov 0.3976, thick 0.3000) | fail | fail | no | no (Δ −0.4612) |
| 0.09 (0.0900) | fail (cov 0.4612, thick 0.3520) | fail | fail | no | no (Δ −0.3976) |
| 0.11 (0.1100) | fail (cov 0.6798, thick 0.5440) | fail | fail | no | no (Δ −0.1790) |
| 0.13 (0.1300) | fail (cov 0.5487, thick 0.4560) | **pass** | fail | no | no (Δ −0.3101) |
| 0.15 (0.1500) | fail (cov 0.6053, thick 0.4870) | **pass** | fail | no | no (Δ −0.2535) |
| **0.17 (0.1701)** | **pass** (cov 0.8613, thick 0.7010) | **pass** | fail (2 illegal faces) | no | yes (Δ +0.0025) |

Failures in the table are bar failures; Tyrrell and Zerihan failures are rule 1 illegal faces
after layering (counts in the JSON; Tyrrell passes at r = 0.13, 0.15, 0.17, Zerihan fails every
candidate). EV at r = 0.17 is the only candidate whose coverage is within T of the RapidFOAM
point-A anchor; it is outside the tutorial anchor reference (recorded for context).

**Decision (pre-registered fallback applied):** no declared candidate at or below r = 0.17
clears the bar on all three geometries (and r = 0.17 itself fails Zerihan by 2 illegal faces),
so **r = 0.17** is frozen as the conservative working bound and **no lower measured bound
exists**; this lack is recorded, as the plan requires. No threshold was changed after seeing
results.

### Early solves (6)

All six early solves are recorded; forces are provisional (current convergence monitor and
fixed `end_time = 800`; frozen convergence numbers come from step 6). No early solve reported a
divergent status (evaluator statuses: 4 `completed`, 1 `converged`, 1 `no_data`); the
`no_data` case is the tutorial Tyrrell solve whose mesh failed `checkMesh` (job 339596).

| Anchor | Geometry | Job | SLURM state | Bar | Run status | Usable | C<sub>D</sub> | C<sub>L</sub> | y⁺ > 100 wall share | Inlet turbulence ratio |
|---|---|---|---|---|---|---|---|---|---|---|
| rapidfoam | ahmed_25deg | 339591 | COMPLETED | **pass** | completed | true | 0.32218 | −0.41595 | 0.0735 | 0.448 |
| rapidfoam | ev_car | 339592 | COMPLETED | fail | completed | false | 1.29609 | 3.92070 | 0.1514 | 0.410 |
| rapidfoam | tyrrell026_ground_h0112 | 339593 | COMPLETED | fail | converged | false | 0.07961 | 1.24201 | 0.0768 | 0.943 |
| tutorial | ahmed_25deg | 339594 | COMPLETED | fail | completed | false | 0.30701 | −0.40350 | 0.0980 | 0.448 |
| tutorial | ev_car | 339595 | COMPLETED | fail | completed | false | 1.28732 | 3.73557 | 0.1847 | 0.410 |
| tutorial | tyrrell026_ground_h0112 | 339596 | FAILED | fail | no_data | false | — | — | — | — |

Bar failures of the early solves: RapidFOAM EV (extreme skewness 6.82 > 6, 3 illegal faces,
2 misoriented faces, 6 bad tets), RapidFOAM Tyrrell (3 illegal faces, 1 bad tet, coverage
0.7669 < 0.80), tutorial Ahmed 25° (1749 illegal faces), tutorial EV (2329 illegal faces),
tutorial Tyrrell (mesh check failure: extreme non-orthogonality 152.8, extreme skewness 225.9,
1029 illegal faces, 23 non-orthogonality errors, 46 misoriented faces, 121 bad tets).
Per-patch y⁺ > 100 fractions and turbulence intensities are in the JSON record. The low inlet
turbulence ratios (0.41–0.45 on Ahmed/EV) and the realised y⁺ > 100 shares are recorded
findings for open items §12 9/10; no gate or solver-set decision is made here.

### Record status

- Plan rules, thresholds and reference values are unchanged from revision 15
  (`mesh-setting-study-from-zero-v15`).
- No tooling deviations; the four failed jobs are mesh outcomes.
- At the time of step-1 recording (2026-12-18), Phase 1 step 2 had not started; step 2(a)
  was later submitted 2026-12-18 and is recorded below (2026-12-19).

## Phase 1 step 2(a) — 2026-12-19

Iteration-budget and cap sweeps (252 mesh-only runs, 21 combinations x 12 geometries at point A
with the RapidFOAM anchor settings and ESI main gate).

### Provenance

- Cases root (cluster): `/work/project/escience/tadtapongc/RapidFOAM-cases/phase1_step2a_preflight_v1`
- Submission map: `/work/project/escience/tadtapongc/RapidFOAM-cases/phase1_step2a_submission_2026-12-18.tsv`
  (252 jobs, IDs 339774-340025)
- Evaluation report: `/work/project/escience/tadtapongc/RapidFOAM-cases/phase1_step2a_evaluation_2026-12-19.json`
  (all 252 manifest entries evaluated on the cluster; one row per case). The step-2(a) subset was
  selected by a small cluster-side helper calling `phase1.evaluate_step` over the 252 entries,
  because the `evaluate --step` CLI selects the whole step 2 (including ungenerated 2(b) entries);
  the evaluator and bar are unchanged.
- Machine-readable record: `benchmarks/sensitivity/spaces/phase1_step2a_results.json`
  (full evaluation rows, job outcomes, plateau groups/outcomes and selected budgets; built with
  `benchmarks/phase1_step2_record.py`; input hashes in its `sources` block)
- Step 2(b) specs generated (not submitted): `benchmarks/sensitivity/spaces/phase1_step2b_specs.json`
  (24 mesh-only `auto_gap` extra-level vs no-extra-level runs; regenerated 2026-12-19 with the final
  budgets after the step-2(a) extension; see below)
- Step 2(a) extension specs and results: `benchmarks/sensitivity/spaces/phase1_step2a_extension_specs.json`
  and `benchmarks/sensitivity/spaces/phase1_step2a_extension_results.json` (72 mesh-only higher-level
  runs declared 2026-12-19, submitted, finished, evaluated and recorded; see below)
- EV car is private (half model, SHA-256
  `f2b1e28561b21689a8b0dbfe0e0357b29df48147aa70e79565b0b8d13087b2d5`); only measured numbers
  are stored.

### Job outcomes and evaluation

All **252 jobs COMPLETED** (exit `0:0`), no failures, timeouts, OOMs or cancellations; **1271.12
core-hours** (16 cores each). Evaluation summary: **252/252 present**, **231 gated**: **95 pass** /
**136 fail** the bar, 0 missing; **21 `motorBike` reference: 0 pass**. No rule, threshold or
reference value changed.

### Plateau rule and selected budgets

The pre-registered plateau rule was applied per count on the isolated single-count sweeps at the
point-A stack, using the step-1 thresholds T = 2 x S recorded above on the five metrics (cells,
max non-orthogonality, max skewness, first-layer coverage, thickness built) and all 11 decision
geometries (10 tuning cases + EV car; `motorBike` excluded). `nSolveIter` used its sweep at
`nFeatureSnapIter` 20; `nFeatureSnapIter` used its sweep at `nSolveIter` 300; each cap sweep held
the other caps at 200. Level k is settled when every adjacent change from k upward through the
largest tested level is <= T on every decision geometry and metric; choose the next higher tested
level after the smallest settled level, or the largest tested level (recorded) if none settled.

| Count | Tested levels | Smallest settled level | Chosen | Notes |
|---|---|---|---|---|
| `nSolveIter` | 30, 100, 200, 300 | none (largest not settled) | **300** | unsettled on at least one geometry; largest used and recorded |
| `nFeatureSnapIter` | 10, 15, 20 | none (largest not settled) | **20** | unsettled on at least one geometry; largest used and recorded |
| snap `nRelaxIter` | 5, 10, 15, 20 | 15 | **20** | one-level margin |
| layer `nRelaxIter` | 3, 15, 30, 60 | none (largest not settled) | **60** | unsettled on at least one geometry; largest used and recorded |
| `nLayerIter` | 50, 75, 150, 200 | 50 | **75** | one-level margin |

Per-geometry settled levels (`null` = never settled through the largest tested level) are in the
JSON record. Selected budgets frozen for step 2(b) and Phases 2-3:

```json
{"snap": {"nSolveIter": 300, "nFeatureSnapIter": 20, "nRelaxIter": 20},
 "layers": {"nRelaxIter": 60, "nLayerIter": 75}}
```

These were the budgets selected by the original step-2(a) grid before the extension below; three
counts were not settled at the largest tested level. Step 2(b)'s 24 specs were provisional on these
and are now regenerated with the final extension budgets below; submission awaits the owner's
go-ahead. The recorded owner decision (2026-12-18) to keep the current `auto_gap` extra level as an
engineering judgement still applies, while the 2(b) comparison is run and its rule verdict recorded
as it comes out.

### Step 2(a) extension (declared 2026-12-19, before any extension runs)

Three counts were left unsettled at the largest tested level by the revision-15 grid (`nSolveIter`
300, `nFeatureSnapIter` 20, layer `nRelaxIter` 60). The owner declared a pre-run extension adding
higher levels only: `nSolveIter` 400 and 500 at `nFeatureSnapIter` 20; `nFeatureSnapIter` 25 and
30 at `nSolveIter` 300; layer `nRelaxIter` 90 and 120 (other caps at 200; point A with RapidFOAM
anchor and ESI main gate; 72 mesh-only runs on all 12 geometries). The extension rule is recorded in
the Owner decisions above before any run: apply the unchanged step-2(a) plateau rule (step-1 point-A
T, five metrics, 11 decision geometries) to the combined ordered levels, choose the next higher
level after the smallest settled level, or the largest tested level and record it if none settles.
The original step-2(a) result above is unchanged. No plan rule, threshold or reference value was
changed.

#### Provenance and job outcomes

- Cases root (cluster): `/work/project/escience/tadtapongc/RapidFOAM-cases/phase1_step2a_extension_preflight_v1`
- Submission map: `/work/project/escience/tadtapongc/RapidFOAM-cases/phase1_step2a_extension_submission_2026-12-19.tsv`
  (72 jobs, IDs 340249-340320)
- Evaluation report: `/work/project/escience/tadtapongc/RapidFOAM-cases/phase1_step2a_extension_evaluation_2026-12-19.json`
  (all 72 entries evaluated on the cluster with the same evaluator and bar)
- Machine-readable record: `benchmarks/sensitivity/spaces/phase1_step2a_extension_results.json`
  (72 extension rows, job outcomes, combined plateau groups/outcomes, budget changes and final budgets;
  built with `benchmarks/phase1_step2_record.py --extension-evaluation`; input hashes in `sources`)
- Generated specs: `benchmarks/sensitivity/spaces/phase1_step2a_extension_specs.json`

All **72 jobs COMPLETED** (exit `0:0`), no failures, timeouts, OOMs or cancellations; **492.47
core-hours** (16 cores each). Evaluation summary: **72/72 present**, **66 gated**: **27 pass** /
**39 fail** the bar, 0 missing; **6 `motorBike` reference: 0 pass**.

#### Combined plateau outcome and final budgets

The extension rule (declared before the runs) applied to the combined ordered levels: all three
extended counts still had no globally settled level through the new largest tested level, so the
rule takes the largest tested level for each and records that it was not settled.

| Count | Combined levels | Smallest settled level | Final chosen | Change from original |
|---|---|---|---|---|
| `nSolveIter` | 30, 100, 200, 300, 400, 500 | none (largest not settled) | **500** | 300 -> 500 |
| `nFeatureSnapIter` | 10, 15, 20, 25, 30 | none (largest not settled) | **30** | 20 -> 30 |
| snap `nRelaxIter` | 5, 10, 15, 20 | 15 | **20** | unchanged |
| layer `nRelaxIter` | 3, 15, 30, 60, 90, 120 | none (largest not settled) | **120** | 60 -> 120 |
| `nLayerIter` | 50, 75, 150, 200 | 50 | **75** | unchanged |

Per-geometry settled levels (`null` = never settled through the largest combined tested level) and
the exact combined row values are in `phase1_step2a_extension_results.json`. Final selected budgets:

```json
{"snap": {"nSolveIter": 500, "nFeatureSnapIter": 30, "nRelaxIter": 20},
 "layers": {"nRelaxIter": 120, "nLayerIter": 75}}
```

Still unsettled at the new largest levels is recorded as such (not a proven plateau); the original
step-2(a) record is unchanged. The 24 step-2(b) specs were regenerated with these final budgets
(`step2_specs(inputs, step2a_budgets=...)`, `benchmarks/sensitivity/spaces/phase1_step2b_specs.json`)
and are **not submitted**; submission awaits the owner's go-ahead.
