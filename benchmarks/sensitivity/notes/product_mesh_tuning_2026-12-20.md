# Product mesh tuning, 2026-12-20

Owner-approved product-focused mesh research, separate from the pre-registered mesh-setting
study plan (`mesh_setting_from_zero.md`, revision 15). On 2026-12-20 the owner relaxed the old
freeze rules and made product improvement the goal; recorded study artifacts remain historical
records. All runs are mesh-only at point-A resolution with the product budgets
(`snap.nSolveIter` 300, `nFeatureSnapIter` 20, `nRelaxIter` 20; `layers.nRelaxIter` 15,
`nLayerIter` 75) unless stated; 16 cores per job, SLURM partition `cpu`. Batch tooling:
`benchmarks/sensitivity/product/`.

## Batches and results

| Batch | Cases | Result | Report |
| :--- | ---: | :--- | :--- |
| Auto-gap check | 24 | 24 present; 22 gated (16 pass / 6 fail), 2 motorBike reference; `on` vs `noextra` metric-identical on all 12 geometries | `product_autogap_evaluation_2026-12-20.json` |
| Layer-control screen | 90 | 90 present; 67 pass / 23 fail; 5 hard geometries × 18 arms | `product_layer_screen_evaluation_2026-12-20.json` |
| Follow-up validation | 110 | 110 present; 92 pass / 18 fail; 11 geometries × 10 arms; baseline 8/11 | `product_followup_evaluation_2026-12-20.json` |
| Held-back validation | 29 | 29 present; 19 pass / 10 fail; baseline 1/6 vs `fa60_mtr1` 4/6 on held-back geometries | `product_validation_evaluation_2026-12-20.json` |
| Force validation | 6 | 6/6 completed or converged and usable; base vs `fa60_mtr1` full solves | `product_forces_evaluation_2026-12-20.json` |

### Layer-control screen findings
- Individual winners: `featureAngle=60`, `feature_angle_pair 30/150`,
  `min_thickness_ratio=1.0`, `detectExtrusionIsland=false`.
- Bad/harmful: `two_pass=false`, `nSmoothThickness` 10/5, `maxThicknessToMedialRatio=0.5`,
  `minMedialAxisAngle=130`, `nSmoothSurfaceNormals=1`, `nSmoothPatch=3`, `nSmoothNormals=10`.
- No effect: `implicitFeatureSnap`, relaxed tier, `maxFaceThicknessRatio`.

### Follow-up validation (11 decision geometries)
- `fa60_mtr1` (`layers.featureAngle=60`, `layers.min_thickness_ratio=1.0`): **10/11 pass**
  (baseline 8/11). Fixes `zerihan_double_datum_h0395` skewness (13.77 → 0 faces per 10k) and
  `zerihan_double_low_h0395` illegal faces with no pass losses; only `tyrrell026_freestream`
  still fails (1 illegal face).
- Also 10/11: `detectExtrusionIsland=false` and `min_thickness_ratio=1.0`, but both left
  `zerihan_double_low_h0395` failing and cost more coverage/thickness on Zerihan cases.
- `all_four` scored 9/11 (`zerihan_double_low_h0395` coverage 0.727 < 0.80).

### Held-back validation (6 geometries not used to pick the setting)
- Baseline 1/6 vs `fa60_mtr1` 4/6 vs `fa60_mtr1_dei0` 4/6.
- Gains: `tyrrell026_ground_h0224` (coverage 0.767 → 0.975, thickness 0.592 → 0.788),
  `tyrrell026_ground_h0448` (illegal faces cleared; coverage 0.816 → 0.924, thickness
  0.637 → 0.748), `naca4412_ground_h015` (illegal faces cleared; coverage 0.893 → 0.937);
  `naca0012_wing_a8` already passed and improved (coverage 0.970 → 0.998, max skew 2.35 → 1.01).
- Still failing, as at baseline: `windsor_squareback_ww` (coverage 0.578, thickness 0.433) and
  `drivaer_notchback` (extreme skewness 7.62, coverage 0.755, thickness 0.455).
- Untested `fa60_mtr1` + `detectExtrusionIsland=false` scored 10/11 on the decision geometries
  (still 1 illegal face on `tyrrell026_freestream`; zerihan-low coverage 0.8004) and was not
  adopted.

### Force validation (point A, fixed 1,600 iterations, no early stop)

| Geometry | Arm | Cd | Cl | Run status | Mesh bar |
| :--- | :--- | ---: | ---: | :--- | :--- |
| `ahmed_25deg` | base | 0.3159 | −0.4159 | completed, usable | pass |
| | `fa60_mtr1` | 0.3092 | −0.3838 | completed, usable | pass |
| `tyrrell026_ground_h0112` | base | 0.07695 | 1.1328 | converged, usable | pass |
| | `fa60_mtr1` | 0.07544 | 1.1292 | converged, usable | pass |
| `zerihan_double_datum_h0395` | base | 0.2377 | 1.8275 | converged, usable | fail (skew) |
| | `fa60_mtr1` | 0.2237 | 1.7822 | converged, usable | pass |

`fa60_mtr1` lowered Cd on all three and changed Cl slightly; the only mesh-bar failure is the
known baseline Zerihan case.

## Decision and shipped change
- Adopted `fa60_mtr1`: `layers.featureAngle` 60 and `layers.min_thickness_ratio` 1.0 in
  `config.DEFAULT_CONFIG` and the snappy writer fallback; goldens regenerated; shipped in
  `f62debc` and released as v1.12.0.
- Force validation recorded in `e6f74c4`.
- Known remaining mesh-bar failures: `tyrrell026_freestream` (1 illegal face),
  `windsor_squareback_ww` (coverage/thickness), `drivaer_notchback` (extreme skewness,
  coverage/thickness).

## Provenance
- Cluster cases and reports: `/work/project/escience/tadtapongc/RapidFOAM-cases/`
  (`product_*_2026-12-19/20`, `product_*_evaluation_2026-12-20.json`,
  `product_*_submission_2026-12-20.tsv`).
- Repo copies of the evaluation reports: `benchmarks/sensitivity/spaces/product_*_evaluation_2026-12-20.json`.
- Tuning round 2 (remaining failures + wing/team guard geometries, 36 mesh-only cases) was
  launched after this record; its manifest/report are separate from the results above.

## Product tuning round 2 (recorded 2026-12-21)

36 mesh-only jobs (6 arms × 6 geometries), SLURM jobs `340629`–`340664`, all 36/36
COMPLETED exit 0:0. Cases root:
`/work/project/escience/tadtapongc/RapidFOAM-cases/product_tuning_round2_2026-12-20/`;
evaluation report:
`/work/project/escience/tadtapongc/RapidFOAM-cases/product_tuning_round2_evaluation_2026-12-20.json`
(repo copy `benchmarks/sensitivity/spaces/product_tuning_round2_evaluation_2026-12-20.json`,
md5 `d9537cc5274cd8699e7142065758f940`). Arms are on top of the shipped v1.12.0 defaults
(`fa60_mtr1` + product budgets, called `base` here):

- `base`: shipped defaults (`fa60_mtr1` + product budgets).
- `dei0`: `layers.detectExtrusionIsland=false`.
- `rule_budgets`: snap 500/30/20, layers `nRelaxIter=120`, `nLayerIter=75`.
- `layer150`: layers `nRelaxIter=60`, `nLayerIter=150`.
- `mftr04`: `layers.maxFaceThicknessRatio=0.4`.
- `dei0_rule`: `detectExtrusionIsland=false` + snap 500/30/20.

Gated result: **17 pass / 19 fail** across 36 cases (all present). Means are over the 6
geometries; max y+>100 is the largest `yplus_above_100_sq`; snappy time is the sum over 6 jobs.

| Arm | Pass | Mean coverage | Mean thickness | Max skewness | Mean cells | Max y+>100 | Illegal faces | Snappy time (s) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `base` | 3/6 | 0.8394 | 0.5964 | 7.6185 | 2,015,384 | 0.3267 | 3 | 2456.2 |
| `dei0` | 3/6 | 0.8302 | 0.5955 | 7.6185 | 2,014,456 | 0.3313 | 1 | 2025.2 |
| `rule_budgets` | 3/6 | 0.7646 | 0.5302 | 10.1544 | 2,001,612 | 0.4241 | 2 | 7206.4 |
| `layer150` | 2/6 | 0.7766 | 0.5386 | 7.6185 | 1,989,180 | 0.3376 | 0 | 5041.4 |
| `mftr04` | 3/6 | 0.8394 | 0.5964 | 7.6185 | 2,015,384 | 0.3267 | 3 | 2019.4 |
| `dei0_rule` | 3/6 | 0.8087 | 0.5785 | 10.1544 | 2,009,054 | 0.3315 | 1 | 1905.8 |

### Per-geometry highlights
- `tyrrell026_freestream`: no arm passes. `base`, `dei0`, `mftr04` and `dei0_rule` keep 1
  illegal face (coverage 0.9664, 0.9556, 0.9664, 0.9209). `layer150` clears the illegal face
  but drops coverage to 0.7890 (<0.80) and thickness to 0.6173; `rule_budgets` also clears it
  but coverage is 0.5736 and thickness 0.4245.
- `windsor_squareback_ww`: no arm passes; failure is wheel-patch driven. Body patch thickness
  is 0.798–0.816 while front/rear wheel patches are 0.143–0.148 / 0.134–0.147, giving overall
  coverage 0.5726–0.5882 (best `dei0` 0.5882) and thickness 0.4303–0.4418 (best `layer150`
  0.4418).
- `drivaer_notchback`: no arm passes. Base max skewness is 7.6185 (>6) with coverage 0.7553
  and thickness 0.4550 (body 0.507, wheels 0.237, plinths 0.0). Snap 500/30/20 (`rule_budgets`
  and `dei0_rule`) worsens the snap-stage skew to 10.1544; `layer150` and `dei0` clear illegal
  faces but skew stays 7.6185 and coverage/thickness still fail.
- `zerihan_double_datum_h0395`: guard passes at `base` (coverage 0.8794, thickness 0.6221,
  skew 2.9271). `layer150` regresses it (coverage 0.6975, thickness 0.4615); `rule_budgets`
  improves it (coverage 0.9775, thickness 0.7192, skew 2.8226, max y+>100 0.0871 vs 0.1778).
- `ev_car`: all 6 arms pass. `rule_budgets` / `dei0_rule` lower max skewness 5.8070 → 3.6614
  and skew faces per 10k 0.16 → 0, but cost coverage/thickness (0.8541/0.506 and 0.8694/0.533
  vs base 0.8827/0.535).
- `tyrrell026_ground_h0112`: all 6 arms pass; `rule_budgets` / `dei0_rule` cost coverage
  (0.8584 / 0.8753 vs base 0.9749) and thickness (0.6366 / 0.6647 vs 0.7467).

### Mechanisms and decision
- `layer150` was the only arm with zero illegal faces across the batch: it clears
  `tyrrell026_freestream` at coverage 0.7890 (<0.80) and regresses the guard
  `zerihan_double_datum_h0395`. `mftr04` is a pure no-op: every metric is identical to `base`
  on all 6 geometries (only snappy time differs). `rule_budgets` costs about 3x snappy time
  (7206.4 s vs 2456.2 s total) and worsens DrivAer skewness.
- **Decision: keep shipped v1.12.0 defaults (`fa60_mtr1` + product budgets); adopt no round-2
  arm.** No force validation was run because nothing was adopted; the three remaining
  mesh-bar failures are unchanged.
