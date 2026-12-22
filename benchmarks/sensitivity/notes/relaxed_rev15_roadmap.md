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
