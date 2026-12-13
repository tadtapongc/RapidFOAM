# search_fast_r2: run log and deviations

Study definition (question, decision rule, thresholds, seed): `../search_fast_r2.json`,
fixed on 2026-12-11 before any run. This log records what happened while the runs were
made, so the results file can be read with its context. Entries are factual and dated;
nothing here changes the decision rule. Cluster times are local (UTC+07).

Round 1 (`search_fast_r1`, its log in `search_fast_r1.md`) shipped no preset. Round 2's
changes from it, each set before any round-2 run, are listed in the study's `decision`:
lift-only scoring of the free-air Tyrrell case; two new budget gates (divergence, prism
layers on at least 50 % of the car's wall faces, combined over all parts); the fixed
reference combination `r1c20L`; the Windsor body with wheels as a held-back case; and
held-back scores compared family by family.

## Timeline

| Date (UTC+07) | Event |
| :--- | :--- |
| 2026-12-11 | Draft written after round 1's analysis (`benchmarks/sensitivity/drafts/`, not committed). Seed 20261211, 20 samples, `include_preset` true. |
| 2026-12-11 | Wheeled Windsor benchmark (`windsor_squareback_ww`, `f5c505e`) checked with the shipped fast preset before being added: job 338202, 1.93 h on 16 cores (`cpu-x3850x6-01`), 2500 iterations without meeting the convergence stop (drag ±1.0 %, lift ±5.6 % at the end). C_D 0.359 against 0.389 (−7.7 %, inside ±10 %); lift 0.089 against 0.1435 (reported only). 1.43 M cells; no fatal mesh defect (mesh rating "bad" on a min determinant of 1.9e-4 and wheel layer dropout); prism layers on 92 % of the body's faces but 34–36 % of the wheels'. Not part of this study's results. |
| 2026-12-11 | User agreed to keep the single combined 50 % layer gate (not a per-part check) for this round. |
| 2026-12-11 | `heldback_compare` ("family") added to `benchmarks/sensitivity.py` with tests; wheeled Windsor added as a held-back case (family windsor, 32 cores). Study approved by the user and frozen; moved to `benchmarks/sensitivity/search_fast_r2.json`. |
| 2026-12-11 | 220 tuning cases generated on the cluster at `dbb65c7` (`generate search_fast_r2 --role tuning`). Checked: every case has its `run.sh` (16 cores, 32 for Windsor, 4 h limit); `cells_per_length`, `near_wake_level` and `auto_size` appear resolved in `case_config.json` (base cell size, wake boxes, per-part levels), as in round 1; every surface or edge level that differs from its combination's value is in a case with `auto_size` on. The status note's claim that `max_surface_level` lowers a manual level is wrong; correction added to the study file before any run. |
| 2026-12-11 11:46 | Throttled submission started on the login node (`~/search_submit.sh search_fast_r2 c00 c01 … c20 r1c20L`, at most 20 jobs queued; log `~/search_submit_search_fast_r2.log`); first job 338220. The study file's correction was not yet committed at submission; the cases were generated at `dbb65c7` and the correction changes no setting. |
| 2026-12-12 08:20 | Submission finished (`DONE` in the submitter log); all 220 tuning jobs (338220–338449) COMPLETED: 125 converged, 95 ran to their end time, none cut short by the 4 h limit. |
| 2026-12-12 | Scored without recording (`evaluate_search` on the cluster at `278ee27`): four combinations out on extreme mesh skewness (c04 and c06 on tyrrell026_freestream, c13 on zerihan_double_low_h0395, c16 on zerihan_double_datum_h0395); best score c12 12.36; tie band c12, c14, c11, c15, c09, c08, c18; c09 leads on cost (115.8 core-hours). r1c20L scores 14.42 with the same family scores as its round-1 test runs (jobs 338089–338098), so the rerun reproduces them. c00 16.43. |
| 2026-12-12 | All 220 tuning cases thinned (`~/thin_case.sh`, the procedure of round 1's deviation 4): home 56 GB → 20 GB. |
| 2026-12-12 14:50–15:20 | Budget cases generated (`generate search_fast_r2 --role budget --combo …`) for the ten best-scoring combinations and the preset, as the decision rule says: c12, c14, c11, c15, c09, c08, c18, c05, c01, c07 (c01 and c07 tie at 14.34 for ninth and tenth; c02 at 14.40 is eleventh) and c00. Half model, 32 cores, 4 h limit. |
| 2026-12-12 | Budget jobs submitted directly with `sbatch`: 338505–338515 (logged in the submitter log with `budget`). |
| 2026-12-12 22:20 | Ten of eleven budget jobs finished (`c07`, job 338514, still running over 2.2 h and later hit its 4 h TIMEOUT at 3.89 h). Of the top ten, nine are out on budget (time, cells or divergence); **c09** passes every gate (1.66 M half-car cells, 0.74 h mesh+solve on 32 cores on `cpu-sr850-01`, 69.3 % prism-layer coverage, 1600 iterations completed, C_D 0.2990 against c00's 0.3057). c00 passes as baseline (1.08 M, 0.31 h, 54.3 %). |
| 2026-12-12 22:26 | Held-back step: `generate search_fast_r2 --combo c09 --role heldback` at `278ee27` (the sole post-budget contender); Tyrrell h/c 0.224 (job 338543, 16c), Tyrrell h/c 0.448 (job 338544, 16c) and wheeled Windsor (job 338545, 32c) submitted. |
| 2026-12-12 23:24 | All three c09 held-back jobs completed: `tyrrell026_ground_h0224` converged in 13m38s (0.77 M cells, 74.5 % layers, C_L 1.152 / −3.2 %, C_D +45.2 %, score 17.21), `tyrrell026_ground_h0448` converged in 15m17s (0.88 M cells, 95.9 % layers, C_L 0.852 / −6.4 %, C_D +49.8 %, score 20.86), `windsor_squareback_ww` completed in 57m57s (2.44 M cells, 68.6 % layers, C_D 0.3625 / −6.8 %, lift +0.105 vs +0.1435, score 6.82). |
| 2026-12-13 00:37 | Out-of-study real-car acceptance check (not part of the study's scoring): user's FSAE EV car (`EV_assem_openfoam.STL`, half model, 16.67 m/s, `cases/ev_car_c09`, job 338547, 16c on `cpu-x3850x6-01`, 1h06m total) run with pure c09 settings (`limitedLinear 1`, default relaxation, 1600 iters). Converged cleanly at iteration 998 (drag 208.32 N ±0.14 %, downforce 627.19 N ±0.49 %, L/D 3.01), 1.92 M cells, max skewness 4.18, 91.2 % prism-layer coverage (4.87/8 layers, avg y+ 49.9). By contrast, shipped c00 on the same STL (`cases/ev_car_fast`, job 338466) diverged under default `limitedLinear 1`. |
| 2026-12-13 07:27 | Round recorded on the cluster at `278ee27` (`evaluate search_fast_r2 --record`), results file copied back unchanged to `../results/search_fast_r2.json`. |

## Deviations and things a reader must know

1. **Two compute node types.** As in round 1, runs landed on both `cpu-sr850-01` (faster) and `cpu-x3850x6-01` (slower); each run's node is recorded in `runs[].provenance.node`. On the DrivAer budget case, c09 ran on `cpu-sr850-01` (0.74 h, 1.66 M cells) while c05 (1.18 h, 2.60 M) and c01 (1.17 h, 2.55 M) ran on `cpu-x3850x6-01`. Even normalizing for node speed, c09 has ~36 % fewer cells, scores 0.69 points better than c05 on tuning, and uses manual sizing rather than `auto_size`.
2. **Tuning meshes thinned before budget runs (2026-12-12).** Same procedure as round 1's deviation 4 (`~/thin_case.sh`, home 56 GB → 20 GB); logs, `postProcessing`, `case_config.json`, `boundary` and `first_layer.json` were kept, so scoring is unaffected.
3. **c07 budget job timed out at 4 h (job 338514).** Already far over the 1 h wall-time budget (3.89 h mesh+solve on 4.66 M cells); verdict unchanged.

## Outcome and decision (2026-12-13)

**What the rule gives** (`../results/search_fast_r2.json`, recorded at `278ee27`):

- **Uncontested leader: `c09`** (tuning **12.89**, 115.8 core-hours; sole survivor in the post-budget tie band, `leader_budget_checked: true`), beating shipped `c00` (16.43) by **3.54 points** and improving every family: Ahmed 17.35 vs 25.87, Tyrrell 15.06 vs 16.75, Zerihan 15.16 vs 18.26, Windsor 3.97 vs 4.83.
- **Budget check (DrivAer half-car, 32 cores):** `c09` passes every gate — 1.66 M cells (≤ 5 M), 0.74 h (≤ 1 h), 69.3 % prism-layer coverage (≥ 50 %), completed without divergence. All nine other top-ten combinations are out on time, cells or divergence.
- **Held-back check (family-matched, limit tuning + 5.0 pts):** overall **12.93**, **zero flagged families** (`heldback_flag: false`):
  - Tyrrell: 19.03 vs tuning 15.06 (+3.97 pts, pass; C_L −3.2 % at h/c 0.224 and −6.4 % at h/c 0.448).
  - Windsor (with wheels): 6.82 vs tuning 3.97 (+2.85 pts, pass; C_D −6.8 %).
- **Four tuning failures (`c04`, `c06`, `c13`, `c16`):** all four had `auto_size: true` with `max_surface_level: 4` and failed extreme skewness (> 6) on wings.

**Decision (shipped):**

- Ship **`c09`** as the rebuilt `fast` preset in `src/rapidfoam/meshing/presets.py`: `cells_per_length = 28`, `surface_level = [3, 4]`, `edge_level = 4`, `near_wake_level = 2`, `auto_size = false`, `n_layers = 8`, `y_plus_target = 30`, `expansion_ratio = 1.15`, `ground_layers = false`, `schemes.div_U = "bounded Gauss limitedLinear 1"` (unchanged default), `end_time = 1600`, `write_interval = 400`.
