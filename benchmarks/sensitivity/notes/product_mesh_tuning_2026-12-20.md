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
