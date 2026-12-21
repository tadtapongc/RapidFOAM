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
