# Relaxed rev-15 product roadmap (2026-12-21)

Owner-approved empirical roadmap adapting the structure and research questions of
`mesh_setting_from_zero.md` (revision 15) without its pre-registration freeze gates or
multi-thousand-run factorials. The pre-registered revision-15 plan (`mesh-setting-study-from-zero-v15`)
and its recorded Phase 1 step 1 / step 2(a) artifacts remain untouched as historical records.

**Goal:** Rebuild RapidFOAM's general-purpose mesh presets (`fast`, `standard`, `fine`) and settle
numerics, wall treatment, and refinement geometry across bluff-body, wing, and FSAE car families
with honest GCI verification and held-out validation, at ~10–30× lower compute than strict rev 15.

**Integrity rules kept from rev 15:**
- Benchmark reference data and tolerances (`benchmarks/*/reference.json`) stay fixed.
- Every completed run is recorded honestly (pass, fail, unconverged, or unusable).
- Mesh-changing product defaults are adopted only after checking guard/held-out geometries and forces.
- Private EV car geometry (`ev_car.stl`) stays local/cluster-only; only SHA-256 and metrics are stored.

---

## Stages

| Stage | Rev-15 counterpart | Scope | Exit criterion / decision |
| :--- | :--- | :--- | :--- |
| **0. Done** | Phase 1 Steps 1–5 | Closed empirically by Step 1, Step 2(a), and 265 product-tuning runs (`product_mesh_tuning_2026-12-20.md`) | Shipped v1.12.0 defaults: snap `300/20/20`, layers `15/75`, `featureAngle=60`, `min_thickness_ratio=1.0`. All 5 core geometries pass the mesh bar at point A. |
| **1. Numerics & robustness** | Steps 7 + 8 (Step 6 repeats skipped) | **Part A (Step 7):** 20 solves (2×2 schemes × wall function on 5 core geometries). **Part B (Step 8):** 6 solves on remaining 6 decision geometries under the Part A winner. | Lock scheme set and wall function; confirm solver stability, `y+ > 100` area share, and `inletProbe` decay (`decayControl` decision for 5 L open-road cases). |
| **2. Refinement geometry** | Step 9 (shrunk from 640 solves) | **40 solves (1-at-a-time, 8 arms)** or **80 solves (16-run fractional)** over the 7 rev-15 geometry knobs on the 5 core geometries. | Keep geometry knobs that meaningfully shift forces or cut cost cleanly; leave no-ops at defaults. |
| **3. Error–cost preset sweep** | Phases 2–3 (shrunk from 352 pts / BoTorch) | **24–36 Sobol/LHS points** on the 5 core geometries (~120–180 solves) spanning `fast` (3–5 M EV cells) to `standard` (10–15 M EV cells), plus an optional 8–12 point refinement wave around top candidates. | Empirical error–cost Pareto front; select candidate `fast` and `standard` presets (and `fine` scaling). |
| **4. Broad check & timing** | Front confirmation + Step 10(b) | Evaluate top candidates on all 10 tuning + held-out benchmarks + whole-node EV timing runs. | Confirm unseen-geometry generalisation and wall-time bands (`≤ 1 h / 32c` `fast`, `≤ 4 h / 64c` `standard`). |
| **5. Verification & ship** | Phases 4–5 | 3-mesh GCI ladder on the 4 family reps + comparison vs legacy `c09` / `standard` / `fine` + EV car cost. | Documented numerical uncertainty; update `meshing/presets.py`, goldens, docs, wiki, and release. |

---

## Core geometry set (Stages 1–3)

Matches `STEP9_BENCHMARKS` in `benchmarks/phase1.py` — one representative per scoring family plus
the team EV car, all verified passing the mesh bar under shipped v1.12.0 defaults
(`product_followup_evaluation_2026-12-20.json`):

1. `ahmed_25deg` — open-road bluff body (5 L upstream, 0.5% blockage, core grading).
2. `tyrrell026_ground_h0112` — single-element F1 wing at peak ground effect (`h/c = 0.112`).
3. `zerihan_double_datum_h0158` — two-element wing in tight ground effect (`h/c = 0.158`).
4. `windsor_squareback_nw` — in-tunnel bluff body (no wheels).
5. `ev_car` — team FSAE half car (cost, robustness, and 5 L upstream inlet-decay guard).

Remaining 6 decision geometries used in Stage 1 Part B (Step 8):
`ahmed_0deg`, `ahmed_12_5deg`, `ahmed_35deg`, `tyrrell026_freestream`,
`zerihan_double_datum_h0395`, `zerihan_double_low_h0395`.

---

## Stage 1 specification (Step 7 + Step 8)

Tooling: `benchmarks/sensitivity/product/product_step7_batch.py` (with `submit_product_batch.py`).

### Common settings
- **Base mesh:** v1.12.0 defaults (`fa60_mtr1` + budgets `snap 300/20/20`, `layers 15/75`), point-A
  stack (`surface_level [3, 4]`, 8 layers, `expansion_ratio 1.15`, `minFaceWeight 0.05`,
  `auto_gap true`).
- **Diagnostics:** `field_outputs.inlet_probe = True` on every solve.
- **Solve & monitor:** `16` cores/job (`partition=cpu`, `qos=cu_hpc`, `time=04:00:00`),
  `end_time = 2000`, `write_interval = 2000`, `reconstruct = "latest"`, convergence monitor active
  (`min_iters = 500`, `window = 200`, `threshold = 0.005`) so converged wings stop early while
  slower wakes get up to 2,000 iterations.

### Part A — Step 7 (`--part step7`, 20 solves)
Four arms (exact `STEP7_SCHEME_SETS` × `wall_functions` from `benchmarks/phase1.py`) × 5 core
geometries:

| Arm | Schemes | Wall function (`nut`) |
| :--- | :--- | :--- |
| `current_spalding` | `limitedLinear 1` (U/k/ω), `cellLimited` (U/k/ω), `limited corrected 0.5` | `nutUSpaldingWallFunction` *(v1.12.0 default)* |
| `current_nutk` | same as `current_spalding` | `nutkWallFunction` |
| `tutorial_spalding` | `linearUpwindV grad(U)`, `upwind` (k/ω), `Gauss linear` grad(k/ω), `corrected` laplacian/snGrad | `nutUSpaldingWallFunction` |
| `tutorial_nutk` | same as `tutorial_spalding` | `nutkWallFunction` |

### Part B — Step 8 (`--part step8 --arm <winner>`, 6 solves)
Run the remaining 6 decision geometries with the Part A winning arm to confirm broad solver
robustness, `y+ > 100` area share, and `inletProbe` turbulence decay.

### Prior signal to watch
In `product_forces_evaluation_2026-12-20.json`, `ahmed_25deg` already recorded
`inlet_turbulence.intensity_ratio = 0.448` (`below_half_inlet = True`) over the 5 L upstream
domain, whereas the compact tunnel wings stayed above `0.94`. Stage 1 Part A checks whether
`ev_car` shows the same 5 L decay; if both open-road cases drop below `0.5`, decide whether to
implement and test `kOmegaSST` `decayControl` before Stage 2.

### Decision rules
1. Exclude any arm that diverges or fails to run cleanly on the 5 core geometries.
2. Compare `Cd`, `Cl`, error vs wind-tunnel references, iteration count/convergence, `y+ > 100`
   share, and `inletProbe` ratio via `product_step7_batch.py summarize`.
3. Select the winning arm on robustness first, then accuracy/consistency across families; verify on
   Part B (6 solves); record results here and in `wiki/pages/benchmarks-and-research.md` before
   starting Stage 2.

---

## Stage 1 Part A results (evaluated 2026-12-22)

Jobs `340862`–`340881`: 20/20 completed (exit 0), none diverged, 20/20 pass the mesh bar. Source:
`../spaces/relaxed_rev15_step7_evaluation_2026-12-21.json`; the errors below come from
`run_benchmark.evaluate_benchmark` (the official force basis). Cells: signed error vs reference.

| Arm | Ahmed 25° Cd (body only) | Tyrrell h/c 0.112 Cd / Cl | Zerihan h/c 0.158 Cd / Cl | Windsor Cd | EV car Cd / Cl (no reference) |
| :--- | ---: | ---: | ---: | ---: | ---: |
| `current_spalding` (shipped) | -5.3% | +14.3% / -18.8% | +11.9% / -13.7% | -8.7% | 1.253 / 3.613 |
| `current_nutk` | -6.5% | +11.1% / -13.7% | +11.4% / -12.0% | **-10.4%** | 1.255 / 3.800 |
| `tutorial_spalding` | -6.6% | +16.2% / -18.2% | +13.0% / -13.1% | -9.7% | 1.305 / 3.964 |
| `tutorial_nutk` | -9.3% | +14.8% / -13.7% | +12.7% / -11.5% | **-11.6%** | 1.304 / 4.032 |
| Tolerance | 15% | 20% / 10% | 20% / 10% | 10% | - |

- **No arm brings either wing's Cl inside its 10% tolerance.** `nutk` cuts the Cl error on both
  wings (by about 4.5-5 points on Tyrrell, 1.7 on Zerihan) but lowers Cd on both bluff bodies, which
  takes Windsor just outside its 10% tolerance.
- **Steadiness** (drag / lift variation over the last 200 iterations): the `current` schemes are
  steadier on Ahmed (lift 1.3-1.5% vs 4.7-5.4%), the EV car (lift 0.09-0.16% vs 1.1%) and Tyrrell;
  the `tutorial` schemes settle further on Zerihan and Windsor.
- **Inlet decay:** the EV car's inlet intensity ratio is 0.410-0.422 and Ahmed's 0.448-0.471, all
  below 0.5. Both open-road cases therefore meet this note's trigger for deciding on `decayControl`
  before Stage 2.
- **`usable: false` on 8 runs** (all EV car and Windsor runs) comes from `surfaceCheck` on the input
  STLs (EV car: 31 illegal triangles, 27,243 self-intersections; Windsor: 1,374 and 45,286), the same
  in every arm. It is not a solver failure, but it means Windsor cannot score `passed`.

**Problems found in the batch tooling (results above are not affected except as stated):**
- `monitor.threshold` is in percent, so the batch's `0.005` meant 0.005%, not 0.5%. Only 3 of 20 runs
  stopped early and the other 17 ran to the 2,000-iteration cap. The forces have more iterations than
  intended, not fewer; the cost comparison between arms is not meaningful.
- `product_step7_batch.py summarize` compares Ahmed's total Cd, stilts included, with the body-only
  reference (it prints +3.4% for `current_spalding`; the official figure is -5.3%).

**Decision (owner, 2026-12-22):** the `tutorial` arms are dropped on steadiness. `current_spalding` vs
`current_nutk` is a trade-off (wing downforce vs bluff-body drag), so Part B runs both arms, and a
2-run `decayControl` test is added.

## Stage 1 Part B and decay test (submitted 2026-12-22)

| Batch | Jobs | Cases |
| :--- | :--- | :--- |
| Part B (`--part step8 --arm current_spalding,current_nutk`) | `340928`-`340939` | 2 arms x 6 remaining decision geometries |
| Decay test (`--part decay --arm current_spalding`) | `340940`-`340941` | `ahmed_25deg`, `ev_car` |

- **Part B monitor threshold is 0.1%.** Replayed on the Part A histories (window rule, from iteration
  500), 0.1% would have stopped within 0.3% of the final forces. The shipped 0.5% would have stopped up
  to 1.9% away (EV car: -1.4% drag / -1.9% downforce with `spalding`, +1.4% / +1.7% with `nutk`;
  Zerihan drag +1.3-1.5%). Worth reviewing the shipped default in a later stage.
- **Decay test** changes one thing against its Part A twin: `kOmegaSSTCoeffs` with `decayControl yes`
  and `kInf`/`omegaInf` equal to the inlet values. Monitor settings stay as in Part A.
- `summarize` now uses the official scored coefficients, so Ahmed is compared on the body alone.

## Stage 1 Part B and decay results (evaluated 2026-12-22)

Jobs `340928`-`340941`: 14/14 completed, none diverged. Sources:
`../spaces/relaxed_rev15_step8_evaluation_2026-12-22.json`,
`../spaces/relaxed_rev15_decay_evaluation_2026-12-22.json` and the force histories on the cluster.
Errors use the official force basis, as in Part A.

| Geometry | `current_spalding` Cd / Cl | `current_nutk` Cd / Cl | `y+ > 100` area share (spalding / nutk) |
| :--- | ---: | ---: | ---: |
| Ahmed 0° | +4.3% / - | +3.4% / - | 4.2% / 2.5% |
| Ahmed 12.5° | +6.8% / - | +5.4% / - | 5.5% / 3.3% |
| Ahmed 35° | -2.2% / - | -2.4% / - | 7.4% / 2.9% |
| Tyrrell freestream (mesh bar failed) | **+81.2%** / -3.1% | **+76.5%** / -0.8% | 3.0% / 0.2% |
| Zerihan datum h/c 0.395 | +12.8% / **-16.1%** | +11.2% / **-14.2%** | 15.0% / 0.8% |
| Zerihan low flap h/c 0.395 | **+24.5%** / **-13.3%** | **+20.1%** / **-11.5%** | 15.5% / 0.6% |

Bold is outside tolerance (Cd: Ahmed 0° 12%, Ahmed 35° 10%, wings 20%; wing Cl 10%).

- **Mesh bar: 10/12 pass.** Both Tyrrell freestream runs share one mesh with 1 illegal face left after
  layering, so they count as unusable. That is 2/12 (17%), below the 20% stop limit. The large Cd
  error there is on a small reference (0.0285) and its cause was not investigated.
- **Steadiness is a tie.** Half-range over the last 200 iterations differs between the two arms by at most
  0.09 points in Cd and 0.5 points in Cl over all 11 geometries, with no consistent winner.
- **Accuracy is split over the 11 geometries.** `nutk` is closer on Cd and Cl for all five wing cases and on
  Cd for Ahmed 0° and 12.5°. It is further off on Cd for Ahmed 25° (1.2 points), Ahmed 35° (0.2) and
  Windsor (1.7), and Windsor is the only case where the choice changes a pass to a fail (-10.4%, limit 10%).
  No arm brings a ground-effect wing's Cl inside 10%.
- These are single-mesh comparisons, so mesh and model errors may be cancelling each other.

**Decay test** (`decayControl yes`, `current_spalding`, against the Part A twin):

| Geometry | Inlet intensity ratio | Cd | Cl |
| :--- | ---: | ---: | ---: |
| Ahmed 25° | 0.448 -> 1.000 | -5.3% -> -6.6% error | -0.390 (not scored) |
| EV car | 0.410 -> 1.000 | 1.253 -> 1.277 (+1.9%) | 3.613 -> 3.705 (+2.6%) |

It removes the inlet decay completely. The EV car force change is about the size of that case's own slow
wander (the last-200 mean moved up to 2.3% between iterations 1,000 and 2,000), so treat it as "small", not
as a measured effect.

**Iteration limits of the shipped presets.** Ahmed 35° stays in a high-drag state (Cd about 50% too high) until
about iteration 1,000 and settles near 1,800 (still drifting under 1% per 200 iterations at 2,000). Replaying
the shipped 0.5% stop rule on the 24 `current` histories, against each run's own final 200-iteration mean:
- `fast` limit (1,600): Ahmed 35° Cd +2.4-3.8%; every other run within 2.1% in Cd and 1.9% in Cl.
- Limit 2,000 (the histories end there, so `standard`/`fine` at 2,500 are not covered): all within 2.1%.
- The 800 in `DEFAULT_CONFIG` never reaches a case, because every fidelity preset replaces it. The shipped
  limits need no change; runs shorter than about 1,800 iterations are risky for Ahmed 35° type flow.

**Decision (2026-12-22, delegated by the owner):** Stage 2 uses `current_nutk` with `decayControl`. Wings matter
most for the FSAE goal, and `nutk` is closer on all five. This is a study setting; shipped defaults are unchanged.

## Stage 2 specification (written before the runs, 2026-12-22)

`product_step7_batch.py --part step9 --arm current_nutk`: 40 solves, a baseline plus one arm per factor of
`STEP9_FACTORS` in `benchmarks/phase1.py`, on the 5 core geometries. Each arm changes one factor. Cap 2,000
iterations, monitor 0.1%, 16 cores, 12 h limit (4 GB per core for `bulk_l0_eq_l1`, which refines the whole surface).
The baseline differs from its Part A `nutk` twin only in `decayControl`, the monitor threshold and the time
limit, so it is also the first test of `nutk` and `decayControl` together. `shell_distance_x2`,
`far_wake_length_x1.5` and `padding_floors_x1.5` can also shift the graded background mesh, because its fine
core follows the refinement regions (seen on the EV car); their effect includes that shift.

Submitted 2026-12-22 as jobs `340961`-`341000`, after `verify` passed on all 40 cases.

Decision rule, against the baseline of the same geometry:
1. A change counts as real above 2% in Cd (all) or Cl (wings), and above 3% for either on the EV car, whose
   forces wander by about 2%. Bluff-body Cl is reported only. These limits come from the variation seen in
   Stage 1, not from repeat runs.
2. A factor with a real effect on any geometry, and a passing mesh bar, joins the Stage 3 sweep.
3. A factor with no real effect takes the cheaper level if that saves at least 5% of cells summed over the
   five geometries and passes the mesh bar; otherwise it stays at its current value.
4. A smaller error against experiment alone is not a reason to pick a level: it can be error cancellation.
5. One-at-a-time runs cannot show interactions between factors; Stage 3 covers those.

## Stage 2 results (evaluated 2026-12-23)

Jobs `340961`-`341000`: 40/40 completed, none diverged, 35/40 pass the mesh bar (5 failures, 12.5%). Source:
`../spaces/relaxed_rev15_step9_evaluation_2026-12-22.json` and the force histories on the cluster. Changes are
against the baseline of the same geometry, Cd / Cl in %. Bold is a real effect under rule 1; `F` marks a failed bar.

| Factor | Ahmed 25° Cd | Tyrrell h/c 0.112 | Zerihan h/c 0.158 | Windsor Cd | EV car | Cells, five cases |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| `shell_distance_x2` | +0.2 | +0.1 / +0.0 | +0.1 / +0.6 | -0.2 | -2.1 / **+3.3** | -0.1% |
| `bulk_l0_eq_l1` | **-3.4** | **-5.8** / **-5.4** | -1.4 / +0.6 | **-4.7** | -2.8 / -0.3 | +239% |
| `n_cells_between_levels_2` | +0.3 | **+4.0** / **+2.4** | +1.4 / +0.9 F | +1.5 F | -0.4 / **+4.6** F | -13.9% |
| `far_wake_l0_minus_1` | -0.3 | +0.0 / -0.1 | -0.1 / +0.6 | +0.0 | -2.2 / +2.6 | +42.4% |
| `far_wake_length_x1p5` | -0.4 | +0.7 / **+2.3** | -0.1 / +0.1 | -0.1 | **-4.0** / +1.7 F | +4.9% |
| `padding_floors_x1p5` | -1.4 | -0.3 / -0.2 | -0.1 / -0.1 | -0.0 | -0.9 / +1.9 F | +9.0% |
| `near_wake_start_0p3` | +0.0 | +0.1 / +0.9 | -0.3 / +0.2 | -0.1 | -2.7 / -1.1 | +1.7% |

- **Bar failures:** `n_cells_between_levels_2` on Zerihan (coverage 0.548, thickness 0.365), Windsor (coverage
  0.798, limit 0.80) and the EV car (thickness 0.476, limit 0.50); `far_wake_length_x1p5` on the EV car (skewness
  7.49, limit 6); `padding_floors_x1p5` on the EV car (thickness 0.491).
- **Ahmed Cl** (reported only): -16.2% with `n_cells_between_levels_2`, -11.8% with `padding_floors_x1p5`.
- **Steadiness:** every wing run stopped on the monitor, all others ran to 2,000. Outside the EV car, Cd half-range
  over the last 200 iterations is at most 0.83%. The EV car still drifts: its baseline mean rose 1.4% (Cd) and
  2.5% (Cl) over the last 200 iterations, and `bulk_l0_eq_l1` was still falling about 1.6% per 200.
- **The EV car verdicts depend on the averaging window.** Averaged over the last 600 iterations instead of 200, the
  Cl change is about +4.3% for `shell_distance_x2`, but also about +3.9% for `far_wake_l0_minus_1` and +3.6% for
  `padding_floors_x1p5`, which would cross the 3% limit. The rule was applied with the scored 200-iteration mean.
- **Baseline vs its Part A `nutk` twin** (same cell counts): Ahmed total Cd -0.7%, Tyrrell +0.0 / -0.2%, Zerihan
  +0.2 / +0.3%, Windsor Cd -0.0%, EV car +2.7 / -1.0% (within its wander). The inlet intensity ratio is 1.000-1.001 on all
  five. `nutk` and `decayControl` work together.

**Rule applied:**
- Joins Stage 3: `bulk_l0_eq_l1` and `shell_distance_x2` (the latter on one EV car value only).
- Stays at the current value: `far_wake_l0_minus_1`, `padding_floors_x1p5`, `near_wake_start_0p3` (no real effect, no
  cell saving).
- **Undecided:** `n_cells_between_levels_2` and `far_wake_length_x1p5`. Both have a real effect on Tyrrell, where the bar
  passes, and fail the bar elsewhere. Rule 2 asks for "a passing mesh bar" without saying whether that means that
  geometry or all five. It was not reinterpreted after seeing the results; the autopilot is paused for the owner.

**Decision (owner, 2026-12-23):** the mesh bar must pass on all five geometries. `n_cells_between_levels_2` and
`far_wake_length_x1p5` therefore stay at their current values.

## Stage 3 specification (written before the runs, 2026-12-23)

Tooling: `../product/product_stage3_batch.py`; the points are in `../spaces/relaxed_rev15_stage3_design_2026-12-23.json`.
Numerics as Stage 2 (`current_nutk` with `decayControl`, monitor 0.1%, cap 2,000 iterations).

**Searched settings (10):** finest surface cell / L 0.0014-0.0030; bulk level l0 = l1 - 1 or l1 (from Stage 2); edge level
l1 + 0..2; near-wake level l0 - 2..0; near-wake length 0.5-3; ground-gap level l0 - 1..0; shell distances x1 or x2
(from Stage 2); y+ 30-60; 5-10 layers; expansion 1.10-1.25. The level depth is fixed at 4. All else keeps its current value.

1. **Screen:** 48 space-filling points, meshed on the EV car only (the geometry closest to the mesh-bar limits and the
   one that sets cost). Points were drawn with a rough cell estimate of 1.5-20 M.
2. **Select:** a point is usable if it passes the mesh bar with 2-15 M cells. Take up to 8 points in each of 2-5, 5-10
   and 10-15 M, topped up to 24 from the other usable points. Fewer than 16 usable points: stop and ask the owner.
3. **Solve:** the 24 points on the 5 core geometries (120 solves). 16 cores below 5 M EV cells, otherwise 32.

Screen submitted 2026-12-23 as jobs `341240`-`341287`, after `verify` passed on all 48 cases.

Decision rule:
1. A point is eligible if all five geometries pass the mesh bar, none diverges, and the half-range over the last 200
   iterations is at most 2% in Cd (all) and Cl (wings), 3% on the EV car.
2. Error score, as in the revision-15 plan section 5: wings 2/3 |Cl error| + 1/3 |Cd error|, bodies |Cd error|, in % of the
   reference, averaged over the four scored geometries. The worst geometry is reported beside it. Cost is EV car cells;
   core-hours are reported.
3. The front is every eligible point that no other beats on both score and cost. The Stage 2 baseline,
   `bulk_l0_eq_l1` and `shell_distance_x2` runs are on the same basis and compete too.
4. Candidates for Stage 4: the best two scores with 2-5 M EV cells (`fast`) and with 10-15 M (`standard`). Scores within
   1 point count as equal, and the cheaper point wins. The 1 point is a judgement from the 2% limit of Stage 2, not a
   measured noise level.
5. If the best `standard` candidate is not at least 1 point better than the best `fast` one, or a range has no eligible
   point, stop and ask the owner.
6. A low score on one mesh can be error cancellation. Report how far each candidate's forces are from those of the
   finest eligible points; Stage 5 checks mesh convergence.

### Stage 3 screen results (2026-12-24): stopped, too few usable points

Data: `../spaces/relaxed_rev15_stage3_screen_evaluation_2026-12-23.json`; the selection block is in the design file.
Jobs `341240`-`341287`: 43 completed, 4 timed out (`d01`, `d13`, `d19`, `d27`), 1 ran out of memory (`d48`); about 970
core-hours. Of the five without a result, `d13`, `d19`, `d27` and `d48` already had 23-42 M cells before layers. `d01` had
8.4 M with 29% of its faces still extruding when it was cut off.

7 of 48 points pass the mesh bar and 6 are usable (2-15 M cells): `d03`, `d15`, `d30`, `d39` in 2-5 M, `d06`, `d36` in
5-10 M, none in 10-15 M. The specification needs 16, so no solve was generated or submitted.

Passes by edge level and layer count:

| Edge level | 5-7 layers | 8-10 layers |
|---|---|---|
| l1 + 0 | 6 of 8 | 0 of 9 |
| l1 + 1 | 1 of 10 | 0 of 7 |
| l1 + 2 | 0 of 6 | 0 of 8 |

The most common failures are layer thickness built below 0.50 (30 points), illegal faces (28) and first-layer coverage below
0.80 (26). The split was seen after the runs and on one geometry, so it is a pattern to test, not a designed comparison.
The owner approved a second screen on 2026-12-24.

### Stage 3 second screen specification (written before the runs, 2026-12-24)

1. 32 new points (`e01`-`e32`) in the same ranges as before, except edge level l1 + 0 only and 5-7 layers only. EV car, mesh
   only, same numerics, mesh bar, cores and limits as the first screen.
2. Cells are predicted with an additive model fitted to 46 meshes of the first screen (rms error 7%, largest 19%, each mesh
   left out of its own fit). Points are chosen by predicted cells: 7 in 2.3-4.6 M, 10 in 5.4-9.2 M and 15 in 10.8-13.7 M, so
   that the empty 10-15 M range is filled. Only measured cells count for the selection.
3. The selection rule is unchanged and uses both screens together: up to 8 usable points in each of 2-5, 5-10 and 10-15 M,
   topped up to 24. Fewer than 16 usable points: stop and ask the owner.
4. The 120 solves and the decision rule of Stage 3 are unchanged. Because of the narrowed ranges, Stage 3 says nothing about
   the accuracy of extra edge refinement or of 8-10 layers.

Submitted 2026-12-24 as jobs `342186`-`342217`, after `verify` passed on all 32 cases.

### Stage 3 second screen results (2026-12-25): enough usable points

Data: `../spaces/relaxed_rev15_stage3_screen2_evaluation_2026-12-24.json`. All 32 jobs completed, about 465 core-hours. 23 of
32 pass the mesh bar and all 23 have 2-15 M cells. Of the 9 failures, 8 exceed the skewness limit of 6 (one of them also has
illegal faces, one also misses layer thickness) and `e04` misses layer thickness only (0.475). The cell model's rms error on
these new points is 6%, the largest 23%.

Both screens together give 29 usable points: 10 in 2-5 M, 7 in 5-10 M, 12 in 10-15 M. The fixed selection rule took 8, 7 and
9 of them: `d06`, `d15`, `d36`, `d39`, `e01`-`e03`, `e05`-`e08`, `e10`, `e13`-`e15`, `e19`, `e20`, `e23`-`e27`, `e31`, `e32`.

The 120 solves were submitted 2026-12-25 as jobs `342569`-`342688`, after `verify` passed on all 120 cases.
