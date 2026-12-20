# RapidFOAM Validation Benchmarks - historical sections

Historical §9 (sensitivity studies) and §10 (preset-rebuild plan) moved from
[README.md](README.md) on 2026-12-20 (with the 2026-12-20 status wording updates below); they
are kept as the research record. Current validation report and status note: [README.md](README.md);
current product-tuning status and owner-approved method: the newest handoff in `.handoffs/`.

## 9. Sensitivity studies

These test how well the shipped presets work across geometries and how much results depend on mesh size and individual default settings. Each study starts from one benchmark and changes only the keys listed under `overrides` (`null` deletes a benchmark-specific override so the shipped preset applies). The question, thresholds and decision rule are written into each study file **before** any variant is run (`benchmarks/sensitivity/*.json`) and are not changed afterwards.

The studies follow a three-stage plan:

1. **Stage 1 (`kind: "presets"`):** run the shipped presets (`fast`, `standard`, `fine`) with **no** benchmark-specific `layers`, `mesh_quality`, cell-size or iteration overrides across four geometries (Ahmed 25°, Tyrrell 026 at h/c 0.112, Tyrrell 026 free air, DrivAer notchback). Each preset is scored against the benchmark's own fixed tolerance alongside cell count and wall-clock hours.
2. **Stage 2 (`kind: "variants"`):** test targeted candidate default changes only where Stage 1 shows a problem; any candidate proposed as a new default must then be checked across **all four** Stage 1 benchmarks (a default must help overall, not on one case). Candidates that change the mesh are screened first (`kind: "mesh"`): each is meshed next to an unchanged control from the same Stage 1 preset and the solve stops after one iteration, so only candidates that clearly improve the mesh go on to full solves.
3. **Stage 3 (`kind: "grid"`):** run three-mesh grid-independence ladders (observed order and GCI) on the chosen settings.

| Stage | Study | Benchmark | Variants | Question | Threshold (fixed in advance) |
| :---: | :--- | :--- | :--- | :--- | :--- |
| 1 | `presets_ahmed_25deg` | Ahmed 25° | `fast` / `standard` / `fine` as shipped | which preset passes and at what cost | benchmark tolerance: body C<sub>D</sub> ±15 % |
| 1 | `presets_tyrrell026_ground_h0112` | Tyrrell, h/c 0.112 | `fast` / `standard` / `fine` as shipped | which preset passes and at what cost | benchmark tolerance: C<sub>L</sub> ±10 %, C<sub>D</sub> ±20 % |
| 1 | `presets_tyrrell026_freestream` | Tyrrell, free air | `fast` / `standard` / `fine` as shipped | which preset passes and at what cost | benchmark tolerance: C<sub>L</sub> ±10 %, C<sub>D</sub> ±20 % |
| 1 | `presets_drivaer_notchback` | DrivAer notchback | `fast` / `standard` / `fine` as shipped | which preset passes and at what cost | benchmark tolerance: whole-car C<sub>D</sub> ±10 % |
| 2 | `layers_tyrrell026_h0112` | Tyrrell, h/c 0.112 | `fine` preset as shipped; `fine`'s 20-layer stack only; ground layers off only | is `fine` good enough near the ground, and which difference matters | C<sub>L</sub> within 2 %, C<sub>D</sub> within 5 % of the recorded run |
| 2 | `defaults_ahmed_25deg` | Ahmed 25° | y⁺ target 45 (`y_plus_fit`); `linearUpwind` for U; 8 layers on the floor | do these `standard` defaults move the drag | body C<sub>D</sub> within 2 % |
| 2 | `screen_ahmed_25deg`, `screen_tyrrell026_ground_h0112`, `screen_tyrrell026_freestream`, `screen_drivaer_notchback` | all four | per preset (`fast`, `standard`): control; layering gate `minTetQuality` −1e30; layering gate `maxNonOrtho` 70; `maxThicknessToMedialRatio` 0.5 (mesh only) | does one layer default give more prism layers without hurting the mesh | vs its control: stack fraction +10 points or first-layer coverage +5 points; no new fatal issue, no cap, verdict no worse, cells ≤ +25 %. Goes to full solves if no harm on any of 8 pairs and PASS on ≥ 4 pairs with room to gain (control stack fraction < 0.90) |
| 2 | `screen_drivaer_contact` | DrivAer notchback | `fast`: control; level-7 box (1.8 mm cells, 12.6 mm tall) over each tyre footprint; level-8 box (0.9 mm, 5 mm tall) (mesh only) | does refinement at the tyre contacts remove the extreme skewness | worst face skewness ≤ 6; no new fatal issue, no cap, verdict no worse, cells ≤ +60 % |
| 2 | `wing_tyrrell026_ground_h0112`, `wing_tyrrell026_freestream` | Tyrrell, h/c 0.112 and free air | per preset, against a control of the same preset: `linearUpwind` for U; ground layers (5 / 8); on `standard` also y⁺ 27 with `y_plus_fit` and `fine`'s y⁺ 1 stack | which single change reduces the wing lift error | vs the control: \|C<sub>L</sub> error\| down ≥ 3 points, \|C<sub>D</sub> error\| up ≤ 3 points, both runs usable; a proposed default must pass on both Tyrrell cases, then be checked on Ahmed and DrivAer |
| 2 | `confirm_tyrrell026_ground_h0224`, `confirm_tyrrell026_ground_h0448`, `confirm_ahmed_25deg`, `confirm_drivaer_notchback` | Tyrrell h/c 0.224 and 0.448 (targets), Ahmed 25° and DrivAer (checks) | `standard` as shipped (control); `standard` + `linearUpwind` for U | does `linearUpwind` improve accuracy, lift and drag weighed together, on cases not used to choose it | targets: ⅔ ΔC<sub>L</sub> + ⅓ ΔC<sub>D</sub> ≤ −3 points, neither \|error\| up > 5 points, both runs usable and converged, cells ≤ +25 %; checks: \|C<sub>D</sub> error\| up ≤ 3 points, cells ≤ +25 %, no new usability problem; DrivAer only after the other three PASS; default only if all four PASS |
| 2 | `tet_ahmed_25deg`, `tet_tyrrell026_ground_h0112`, `tet_tyrrell026_freestream`, `tet_drivaer_notchback` | all four | per preset (`fast`, `standard`), against a control of the same preset: layering gate `minTetQuality` −1e30 | do forces and convergence stay as good when the layers are built | per run: no scored \|error\| up > 3 points, status no worse than the control, usable whenever the control is; face-tet counts and cells reported, not judged; DrivAer `standard` only after all other runs PASS; default only if every run PASSES |
| 2 | `endplate_tyrrell026_h0112` | Tyrrell, h/c 0.112 (wall-resolved) | control; `minMedialAxisAngle` 130; `nMedialAxisIter` 3; `nSmoothThickness` 5; `featureAngle` 80; endplate surface level 6; endplate-only 20-layer stack (mesh only) | which setting gives the endplate in-band first cells without costing the wing | endplate in-band +10 points or +4 layers; wing in-band down at most 2 points; cells ≤ 1.25 × |
| 2 | `global_*` (7 studies) | Ahmed 25°, Tyrrell h/c 0.112 and free air, DrivAer, Zerihan h0158 (`fast`); Tyrrell free air and Zerihan h0158 (wall-resolved) | control; `minMedialAxisAngle` 130; `nSmoothThickness` 5; both (mesh only) | does a global layer setting help every geometry, not only the endplate | per part: in-band down at most 2 points; gain +5 points over all parts or +10 on any part; across pairs: no harm anywhere, PASS on at least half of the pairs with room |
| 3 | `grid_ahmed_25deg` | Ahmed 25° | coarse / medium / fine, `cells_per_length` 20 / 30 / 45 (ratio 1.5) | discretisation error of the standard mesh | GCI on C<sub>D</sub> ≤ 3 %, monotonic |
| 3 | `grid_tyrrell026_h0112` | Tyrrell, h/c 0.112 | coarse / fine background cell 0.06 / 0.0267 m around the recorded 0.04 m (ratio 1.5) | discretisation error of the wall-resolved mesh | GCI ≤ 3 % on C<sub>L</sub>, ≤ 5 % on C<sub>D</sub> |

### Stage 1 results so far

Scored with `sensitivity.py evaluate` against each benchmark's fixed tolerance. "Recorded" is the benchmark's own recorded run (§6), shown for comparison. DrivAer `fine` is deliberately not run in stage 1, and the Ahmed and Tyrrell free-air `fine` runs did not finish (see the notes under the table).

| Benchmark | Preset | Cells | Hours | C<sub>D</sub> error | C<sub>L</sub> error | Status | Verdict |
| :--- | :--- | ---: | ---: | :---: | :---: | :--- | :--- |
| Ahmed 25° (C<sub>D</sub> ±15 %) | `fast` | 0.56 M | 0.27 | +7.7 % | — | completed | PASS |
| | `standard` | — | — | — | — | not run as a plain preset | — |
| | recorded (`standard` + benchmark mesh settings) | 6.14 M | 4.49 | −0.9 % | — | converged | PASS |
| | `fine` | 85.5 M | 23.4 (972 of 2500 iterations) | — | — | stopped early, fields lost | not scored (see note) |
| Tyrrell h/c 0.112 (C<sub>L</sub> ±10 %, C<sub>D</sub> ±20 %) | `fast` | 0.34 M | 0.05 | +25.2 % | −13.3 % | converged | FAIL (C<sub>D</sub>, C<sub>L</sub>) |
| | `standard` | 3.52 M | 0.99 | +8.7 % | −22.8 % | converged | FAIL (C<sub>L</sub>) |
| | `fine` | 40.1 M | 10.9 | −2.4 % | −14.3 % | converged, mesh truncated | FAIL (mesh truncated, C<sub>L</sub>) |
| | recorded (15 µm first-layer stack) | 5.19 M | 1.88 | +3.6 % | −10.8 % | converged | FAIL (C<sub>L</sub>) |
| Tyrrell free air (same bands) | `fast` | 0.61 M | 0.07 | +85.4 % | −16.2 % | converged | FAIL (C<sub>D</sub>, C<sub>L</sub>) |
| | `standard` | 8.36 M | 2.07 | +56.2 % | −12.3 % | converged | FAIL (C<sub>D</sub>, C<sub>L</sub>) |
| | `fine` | — | — | — | — | out of memory in layering (128 GB) | not run (see note) |
| | recorded (15 µm first-layer stack) | 8.44 M | 3.78 | +55.3 % | −10.6 % | converged | FAIL (C<sub>D</sub>, C<sub>L</sub>) |
| DrivAer (C<sub>D</sub> ±10 %) | `fast` | 2.36 M | 0.79 | +13.5 % | lift +0.073 (meas. +0.087) | completed, not usable | FAIL (C<sub>D</sub>, mesh) |
| | `standard` (= recorded) | 21.8 M | 14.9 | +8.8 % | lift +0.074 | completed, not usable | FAIL (mesh) |
| | `fine` | — | — | — | — | not run (see note) | — |

**Why DrivAer `fine` is not run (decided 2026-12-06, before any `fine` result was known).** The `standard` run is already inside the drag band, and what makes it unusable would not be cured by a finer mesh: the workshop STL's 5,628 self-intersections do not depend on the preset (the per-part open-patch flag, the other early blocker, was a false alarm and has been fixed in the check). A `fine` run would need several times the cells of `standard` (21.8 M cells, 15 h on 32 cores) and a large-memory node, for a result that would still be marked not usable. Whether `fine` fixes wing lift is answered by the cheaper Tyrrell `fine` runs. The effort goes instead into the usability checks on `standard` and into prism-layer coverage on complex geometry (stage 2). If `fine` is later proposed for full cars, a mesh-only `fine` run (snappyHexMesh, no solve) will check its cell count and layer coverage first.

**Why the other two `fine` runs have no result (2026-12-07).** Ahmed `fine` built 85.5 M cells and ran at about 75 s per iteration on 32 cores, so 2500 iterations could not fit its 24 h limit. It was stopped cleanly (`stopAt writeNow`) at iteration 972 just before the limit; because the preset uses `solver.reconstruct = none`, the job then deleted all fields, so it cannot be restarted. Only its force history survives, and it was still moving (C<sub>D</sub> ±3.8 % over the averaging window), so it is not scored. Tyrrell free-air `fine` ran out of memory in the snappyHexMesh layering pass on 32 cores × 4 GB. Neither is being rerun for now: the team uses `fast` and `standard`, and the Tyrrell h/c 0.112 `fine` result already answers whether y⁺ ≈ 1 fixes wing lift. `fine` stays a shipped preset but is not validated.

**All three `fine` meshes hit the cell cap (found 2026-12-07, after the results above were recorded).** The `fine` preset sets `maxGlobalCells` to 32 M. In every `fine` log snappyHexMesh reports that it reached this limit and stopped marking cells, partway through the distance-shell refinement, yet the meshes still grew to or past it (snapped meshes before layers: 32.2 M on Tyrrell h/c 0.112, 64.1 M on Ahmed, 105.1 M on Tyrrell free air). So no `fine` run built the mesh the preset describes, and the Tyrrell h/c 0.112 `fine` row is not a valid `fine` result: its surface refinement and its 20-layer stack were complete, but its refinement shells were not. Since this was found, `evaluate` marks any run whose snappyHexMesh log shows the limit as not usable ("mesh truncated"), so it cannot pass. That row was re-scored with the check; no other recorded run in this file hit the limit (checked in the logs of every recorded case still on disk; the two NACA cases' logs are gone, but at 2.3 M and 2.9 M cells they are far below any preset's cap).

What it shows so far:

- **Car-type bodies:** `fast` is already inside the band on Ahmed and 13.5 % high on DrivAer; `standard` brings DrivAer inside ±10 %. On DrivAer both meshes fail the usability check (skewness, thin prism layers: on `standard` only 3.9 of 8 layers survive on the body and 1.6 of 8 on the wheels). Layer growth on complex geometry is the clearest Stage 2 candidate.
- **Wing in ground effect:** `standard` loses lift near the ground (−22.8 %; it reproduces a 1.77× rise from free air to h/c 0.112 against 2.01× measured), so the shipped wall-function presets are not enough for a wing close to the ground. The `fine` run (truncated mesh, see above) gives only an indication: with 19.7 of 20 layers on the wing and mean wing y⁺ 1.7 it brings C<sub>D</sub> to −2.4 %, but C<sub>L</sub> stays at −14.3 %, below even the recorded wall-resolved run (−10.8 %). Lift does not improve steadily with resolution (`fast` −13.3 %, `standard` −22.8 %, `fine` −14.3 %), which suggests the lift shortfall comes mainly from something other than the wing mesh: the turbulence model, the ground (no ground layers; mean ground y⁺ 24 on `fine`) or the setup. Stage 2 should test those rather than more cells.
- **Wing in free air:** drag is +55 % or more at every mesh, including the wall-resolved recorded run, so it does not improve with resolution. That points to the model (fully turbulent k-ω SST against a tripped wing) or the reference drag, not to the presets.

### Stage 2 plan: boundary-layer screen (written 2026-12-07, before any screen run)

Stage 1 shows thin prism layers wherever the geometry is complex: on DrivAer `standard` 3.9 of 8 layers survive on the body, 1.6 of 8 on the wheels and 0.7 on the plinths (`fast`: 1.8 / 0.7 / 0 of 5), and the Tyrrell endplates keep 42–52 % of the stack. Ahmed keeps 96 %. The snappyHexMesh layering logs give the reasons. On DrivAer `standard` the layering gate's tet-quality rule (`minTetQuality` 1e-15) rejects 376,962 faces, non-orthogonality above 65° rejects 10,685, and the medial-axis rule thins the stack at 523,821 points; in the end only 39 % of the layer cells are added. On Tyrrell `standard` non-orthogonality is the main reason (3,824 faces) ahead of tet quality (1,051). The recorded Tyrrell runs already use `minTetQuality` −1e30 in the layering gate.

The screen tests the three matching defaults one at a time, on `fast` and `standard` of all four geometries (8 pairs, 32 mesh-only jobs including the 8 controls). The controls are re-meshed with today's code, not taken from Stage 1, so a control and its candidates differ only in the one value. A candidate that clears the screen goes on to full solves on all four benchmarks (`kind: "variants"`), together with the solver candidates already written (`linearUpwind` for U, ground layers). DrivAer skewness (about 15 on both presets) is not in the screen: it does not depend on the preset and is probably caused by the geometry, so it needs its own diagnosis first.

### Stage 2 screen results (2026-12-07)

Recorded with `sensitivity.py evaluate screen_<geometry> --record` (`benchmarks/sensitivity/archive/results/screen_*.json`). Stack = achieved / target layers, face-weighted over the body patches; first layer = share of body faces with at least one layer; Δ in points against the control from the same preset.

| Geometry | Preset | Control stack / first layer | `tet` Δ stack / Δ first | `nonortho` Δ stack / Δ first | `medial` Δ stack / Δ first |
| :--- | :--- | :---: | :---: | :---: | :---: |
| Ahmed 25° | `fast` | 0.951 / 0.960 | +2.8 / +1.8 FAIL (verdict worse) | +0.0 / +0.5 FAIL | +0.2 / −3.8 FAIL |
| | `standard` | 0.875 / 0.932 | +4.8 / −0.1 FAIL | +1.1 / +1.7 FAIL | +0.0 / −1.0 FAIL |
| Tyrrell h/c 0.112 | `fast` | 0.498 / 0.649 | +11.4 / +7.8 **PASS** | +15.8 / +11.9 **PASS** | −0.6 / −0.6 FAIL |
| | `standard` | 0.725 / 0.834 | +2.1 / −1.7 FAIL (verdict worse) | −6.2 / −0.5 FAIL (verdict worse) | −9.4 / −2.5 FAIL (verdict worse) |
| Tyrrell free air | `fast` | 0.670 / 0.733 | +4.9 / +3.5 FAIL | −0.1 / +5.3 **PASS** | +2.5 / +1.3 FAIL |
| | `standard` | 0.758 / 0.717 | +3.5 / +4.7 FAIL | +1.0 / +5.0 FAIL | −11.0 / −0.4 FAIL |
| DrivAer | `fast` | 0.288 / 0.531 | +45.2 / +37.7 FAIL (cells +33 %) | +1.5 / +2.1 FAIL | +1.5 / +3.0 FAIL |
| | `standard` | — | not run (cancelled) | not run | not run |

**Verdict: no candidate goes on to full solves.** Under the rule fixed before the runs, a candidate must do no harm on any pair. Each one harmed at least one pair, so the four DrivAer `standard` jobs (about 450 core-hours) could no longer change the decision and were cancelled before they started. Findings:

- **`tet` (layering `minTetQuality` −1e30) is what DrivAer's layers need, at a price.** It nearly fills the DrivAer `fast` stack (0.29 → 0.74), but checkMesh then reports faces whose tet decomposition has low quality or negative volume, on every geometry: 97 (Ahmed `fast`), 251 (Tyrrell `standard`), 71,432 (DrivAer `fast`). That is exactly what the rule guards against. The +33 % cells that failed it on DrivAer are mostly the added layers; the cell limit is kept as written, and any looser limit would have to be fixed before a new screen. The recorded Tyrrell benchmark runs use the same −1e30 setting.
- **`nonortho` (layering `maxNonOrtho` 70) helps the coarse Tyrrell meshes only.** Tyrrell `fast` +16 points; almost nothing on DrivAer, and it worsens the Tyrrell `standard` verdict.
- **`medial` (`maxThicknessToMedialRatio` 0.5) does not help.** It gains nowhere and lowers the stack on both Tyrrell `standard` meshes.
- **The controls reproduce Stage 1 exactly** (DrivAer `fast` 2,355,359 cells, stack 0.288; Tyrrell `standard` 3,524,268 cells), so the comparisons are clean.

### DrivAer skewness diagnosis and contact screen (2026-12-07)

Both DrivAer meshes fail the usability check on skewness (15.4 on `fast`, 16.0 on `standard`, limit 6). A serial `checkMesh -writeSets vtk` on the `fast` screen control located the 71 highly skewed faces. 62 of them lie on the ground at the two front tyre contact patches (x ≈ −0.02…+0.04 m, |y| ≈ 0.827–0.830 m). There the tyre shoulder overhangs the 1 mm plinth edge (|y| ≈ 0.816 m) 2.0–2.5 mm above the ground, a gap that the level-5 (7.2 mm) cells cannot fill. The other 9 are single faces on the wheels, one body side and the underbody. The body STL's 5,628 self-intersections are mostly under the floor (z ≈ −0.1 m) and are not where the contact faces are. RapidFOAM has no contact-patch treatment, so every car resting on its wheels meets this.

`screen_drivaer_contact` (thresholds fixed before the run; `results/screen_drivaer_contact.json`):

| Variant | Cells | Max skewness | Highly skewed faces | Verdict |
| :--- | ---: | ---: | ---: | :--- |
| control (`fast` as shipped) | 2.36 M | 15.4 | 71 | control |
| level-7 contact boxes | 3.12 M (+33 %) | 7.3 | 5 | FAIL (max skewness 7.3 > 6) |
| level-8 contact boxes | 4.44 M (+88 %) | 7.3 | 5 | FAIL (cells +88 %; max skewness 7.3 > 6) |

Neither candidate passes: the car still has a face above 6. The boxes do remove every skewed face at the contact patches. The 5 that remain on the level-7 mesh are among the 9 non-contact faces of the control (two on the underbody, one on the body side, one on each rear wheel at hub height), which is why both boxes stop at the same 7.3. Level 8 adds 1.3 M cells and fixes nothing more than level 7. Two separate problems remain before DrivAer can be scored: an automatic contact-patch refinement (level 7 is enough here, for about a third more cells on `fast`) and the last few faces on the wheels and body, which are likely geometry defects (not yet confirmed).

**The faces left on the level-7 mesh (checked 2026-12-07).** Cell skewness written by `checkMesh -writeFields` shows that only two cells are above the limit of 6; the STL around each skewed face was probed for triangle quality, open edges and self-intersections:

| Location | Cell skewness | STL within 30 mm of the face |
| :--- | ---: | :--- |
| rear underbody, x 2.85 m (near the rear axle) | 7.33 | poor tessellation: 322 of 1,440 triangles are slivers (< 5°), edges down to 0.018 mm |
| body side, x 0.93 m, 1.06 m above the ground (probably the mirror) | 7.00 | clean: 1 sliver in 1,799 triangles, smallest edge 0.37 mm |
| underbody, x 1.12 m | 5.21 | clean triangles, but 8 body self-intersection points within 50 mm (nearest 9 mm) |
| rear wheels (both sides, rim) | 4.14 | 219 slivers in 617 triangles, min angle 0.5° |

No open edges lie within 100 mm of any of them. So one failing face is at a badly tessellated part of the workshop STL, and the other is at a small, cleanly tessellated detail that the `fast` surface cells (14–29 mm) resolve poorly; the self-intersections only produce a face below the limit. The second one is a meshing question that a preset setting might answer; the first needs a cleaner STL or a local fix.

### Stage 2 plan: wing lift (written 2026-12-07, before any wing-study run)

The presets miss lift on the Tyrrell wing (h/c 0.112: `fast` −13.3 %, `standard` −22.8 %; free air: `fast` −16.2 %, `standard` −12.3 %). Writing these studies showed why `standard` sits in the buffer layer. Its y⁺ 30 target is clamped to y⁺ 17.5, because the first layer may not exceed `maxFaceThicknessRatio` (0.5) × the 1.15 mm level-5 surface cell (0.58 mm); the generator warns about this. The realised mean wing y⁺ is about 22, against 68 on `fast` and 1.7 on `fine`. The thickest layer `layers.y_plus_fit` can build there (ratio cap 0.8) is y⁺ ≈ 27, so a y⁺ 60 variant cannot be built at all and the study tests y⁺ 27 instead. Each candidate is solved next to an unchanged control of the same preset (16 runs in all), and is scored on how much it shrinks the lift error.

Design notes:

- **Near-wall layers are pinned in each grid study**, so only the background density changes. On the Ahmed body the `standard` y⁺ 30 target is clamped differently at each mesh level (first layer 0.58 / 0.54 / 0.36 mm), which would mix a wall-treatment change into the ladder; the ladder therefore uses an absolute 0.36 mm first layer (y⁺ ≈ 19) at all three levels and runs its own medium mesh. The recorded run is shown next to it, which also measures the first-layer effect. The Tyrrell layers are already absolute (15 µm), so the recorded run is the medium level.
- **y⁺ 50 cannot be built on the Ahmed `standard` mesh**: the 1.09 mm surface cells cap the first layer at y⁺ ≈ 28 (`maxFaceThicknessRatio` 0.5). The variant uses y⁺ 45 with `layers.y_plus_fit`, which raises the ratio to 0.79; the result therefore also reflects that thicker layer cap.
- **Not covered:** the ω wall-function blending (not configurable in RapidFOAM yet), a transition model (needs `kOmegaSSTLM` support and a working y⁺ ≈ 1 preset first) and rotating wheels (not supported).

### Stage 2 wing-lift results (2026-12-07)

Recorded with `sensitivity.py evaluate wing_tyrrell026_<case> --record` (`benchmarks/sensitivity/archive/results/wing_*.json`). Errors are signed % of the benchmark reference; Δ is the change in |error| against the control of the same preset, in points (negative = closer to the measurement). A candidate passes a run when Δ C<sub>L</sub> ≤ −3 and Δ C<sub>D</sub> ≤ +3.

| Preset | Variant | h/c 0.112: C<sub>L</sub> err (Δ) | h/c 0.112: C<sub>D</sub> err (Δ) | Free air: C<sub>L</sub> err (Δ) | Free air: C<sub>D</sub> err (Δ) | Cells (h/c 0.112 / free air) | Verdict |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| `fast` | control | −13.4 % | +25.1 % | −16.2 % | +85.3 % | 0.34 M / 0.61 M | control |
| | `linearUpwind` | −25.5 % (+12.1) | +18.7 % (−6.4) | −16.1 % (−0.1) | +63.4 % (−21.9) | same | FAIL both (h/c 0.112 run completed, not converged) |
| | ground layers (5) | −35.0 % (+21.6) | +15.9 % (−9.3) | −16.2 % (0.0) | +85.3 % (0.0) | 0.38 M / 0.65 M | FAIL both |
| `standard` | control | −22.8 % | +8.6 % | −12.3 % | +56.2 % | 3.52 M / 8.36 M | control |
| | `linearUpwind` | −18.7 % (−4.1) | +4.2 % (−4.4) | −9.6 % (−2.8) | +48.8 % (−7.3) | same | PASS h/c 0.112, FAIL free air |
| | ground layers (8) | −24.0 % (+1.2) | +7.3 % (−1.4) | −12.5 % (+0.1) | +55.5 % (−0.6) | 3.77 M / 8.55 M | FAIL both |
| | y⁺ 27 (`y_plus_fit`) | −12.4 % (−10.4) | +12.5 % (+3.8) | −12.4 % (+0.1) | +60.4 % (+4.2) | 3.44 M / 8.07 M | FAIL both (C<sub>D</sub>) |
| | `fine`'s y⁺ 1 stack | −14.3 % (−8.5) | +4.6 % (−4.0) | −11.5 % (−0.8) | +52.5 % (−3.6) | 5.19 M / 9.97 M | PASS h/c 0.112, FAIL free air |

**Verdict: no candidate becomes a proposed default.** The rule fixed before the runs needs a PASS on both Tyrrell cases for the same preset; none has one, so nothing goes on to Ahmed and DrivAer. The controls reproduce Stage 1 (`standard` exactly; `fast` within 0.1 points), so the comparisons are clean. Findings:

- **Free-air lift does not respond to any of these changes.** Its error stays at −16 % (`fast`) and −9.6 to −12.5 % (`standard`) whatever the scheme, ground treatment or near-wall resolution, including the y⁺ 1 stack. Free-air drag stays 49–85 % high. As in Stage 1, the remaining free-air error does not come from these mesh or scheme defaults.
- **Near the ground, near-wall resolution matters for lift.** Moving `standard` out of the buffer layer, in either direction, recovers 8–10 points of lift (y⁺ 27: −12.4 %; y⁺ 1: −14.3 %). y⁺ 27 does so at a cost of 3.8 points of drag; the y⁺ 1 stack improves both but needs 47 % more cells. Neither helps in free air.
- **`linearUpwind` lowers the drag error in all four runs** (−4 to −22 points), and helps `standard` lift a little (−4.1 and −2.8 points; free air misses the bar by 0.2). On `fast` near the ground it costs 12 points of lift and the run does not converge, so it is not a candidate for `fast`.
- **Ground layers help nowhere** and cost `fast` 22 points of lift at h/c 0.112. In free air they change nothing, as expected (the ground is far away).
- **Not explained yet:** the y⁺ 1 variant has the same mesh size as the recorded wall-resolved benchmark run (5,189,509 cells) but gives −14.3 % lift against the recorded −10.8 %. The recorded run carries benchmark-specific settings that the preset-based variant does not, so the 3.5-point gap may come from those; this has not been checked.

### Stage 2 plan: confirming `linearUpwind` on `standard` (written 2026-12-07, before any confirmation run)

The wing rule above needs a 3-point lift gain on every case and allows no trade between lift and drag, so a change that improves both coefficients everywhere can still fail on one small number. `linearUpwind` on `standard` did exactly that: lift −4.1 and −2.8 points, drag −4.4 and −7.3 points, same mesh and cost, FAIL on the free-air lift (2.8 < 3). It is **not** re-scored with a looser rule: a rule written after seeing which candidate came close would be fitted to that result. Instead the wing studies count as exploratory, and the candidate is confirmed under a trade-off rule on four cases that played no part in choosing it (`confirm_*.json`, thresholds and decision fixed now):

- **Targets, Tyrrell h/c 0.224 and 0.448:** PASS when the weighted change ⅔ ΔC<sub>L</sub> + ⅓ ΔC<sub>D</sub> (in \|error\| points against the control) is −3 or better, neither coefficient's \|error\| grows by more than 5 points, both runs are usable and converged, and cells grow by at most 25 %. Lift carries more weight because downforce is what the team designs for.
- **Checks, Ahmed 25° and DrivAer (drag only):** PASS when \|C<sub>D</sub> error\| grows by at most 3 points, cells by at most 25 %, and the candidate is usable whenever the control is. DrivAer `standard` is unusable for reasons that do not depend on the scheme (tyre-contact skewness, the STL), so its two runs are compared do-no-harm only while they share the same fatal mesh issues and neither diverged; that is weaker evidence and the verdict says so.
- **Order and decision:** Tyrrell h/c 0.224, h/c 0.448 and Ahmed run first (6 runs, 16 cores each). DrivAer (2 runs, about 2,000 core-hours) runs only if all three PASS. `linearUpwind` becomes the proposed `standard` default only if all four PASS; one FAIL ends the confirmation. `fast` is not a candidate (it lost 12 points of lift at h/c 0.112 and did not converge).

### Stage 2 confirmation results (2026-12-08)

Recorded with `sensitivity.py evaluate confirm_<case> --record` (`benchmarks/sensitivity/archive/results/confirm_*.json`). Δ in \|error\| points against the control (negative = better); net = ⅔ ΔC<sub>L</sub> + ⅓ ΔC<sub>D</sub>. All six runs converged; the candidate's mesh is identical to its control's.

| Case | Role | C<sub>L</sub> error: control → candidate (Δ) | C<sub>D</sub> error: control → candidate (Δ) | Net | Cells | Hours (control / candidate) | Verdict |
| :--- | :--- | :---: | :---: | :---: | ---: | :---: | :--- |
| Tyrrell h/c 0.224 | target | −11.2 % → −8.7 % (−2.5) | +23.9 % → +17.7 % (−6.1) | −3.7 | 3.77 M | 1.90 / 0.90 | PASS |
| Tyrrell h/c 0.448 | target | −11.0 % → −3.4 % (−7.7) | +33.8 % → +25.0 % (−8.8) | −8.1 | 3.83 M | 1.60 / 1.28 | PASS |
| Ahmed 25° | check | not scored | −0.9 % → +4.0 % (+3.1) | — | 6.14 M | 4.46 / 6.47 | **FAIL** (C<sub>D</sub> error +3.1 pts > 3) |

**Verdict: the confirmation ends; `standard` keeps `limitedLinear 1` for U.** The rule fixed before the runs needs all four cases to PASS, and Ahmed fails, so the DrivAer check is not run. The Ahmed miss is small (3.14 points against a limit of 3, recomputed from the results file: body C<sub>D</sub> 0.2964 → 0.3110), but the rule is not changed after the result.

What it shows:

- **On the wing `linearUpwind` is better at every ground height tested.** It passed both fresh cases, and over all four `standard` Tyrrell runs (these two and the two exploratory ones) it lowered the drag error every time (−4.4 to −8.8 points) and the lift error every time (−2.5 to −7.7 points), at the same mesh and no extra solve time.
- **On the Ahmed body it moves drag 4.9 % up**, from almost exactly the measurement (−0.9 %) to +4.0 %, still well inside the benchmark's ±15 % band. It also needed 26 % more iterations to converge there (2,220 against 1,766) and 45 % more wall-clock time.
- **What this supports** is guidance, not a default: for wings and other aero devices, `schemes.div_U = "bounded Gauss linearUpwind grad(U)"` on `standard` is the better-tested choice; for bluff car bodies the shipped scheme is at least as good on the evidence so far.

### Stage 2 plan: the layering tet-quality gate in full solves (written 2026-12-08, before any run)

The mesh screen rejected `tet` (layering `minTetQuality` −1e30) on checkMesh face-tet errors and DrivAer cell growth, but it is the only candidate that builds the layers complex geometry is missing (DrivAer `fast` stack 0.29 → 0.74). OpenFOAM's own note on this setting is that a positive tet quality is needed for particle tracking; RapidFOAM generates no streamlines, probes or Lagrangian clouds, and the finite-volume solve does not use the tet decomposition. The `fine` preset and the recorded Tyrrell runs already use −1e30. So the screen judged a proxy. This study judges what matters for the team, forces and convergence, in full solves (`tet_*.json`). The screen is not re-scored.

- **Rule, per run against its control:** neither scored coefficient's \|error\| grows by more than 3 points (Tyrrell: lift and drag; Ahmed and DrivAer: drag), the run status is no worse than the control's (converged, completed, incomplete, diverged), and the run is usable whenever its control is. DrivAer is compared do-no-harm only while both runs share the same fatal mesh issue (tyre-contact skewness) and neither diverged.
- **Reported, not judged:** face-tet error counts, mesh verdicts and cells. The extra cells are the prism layers the preset specifies; the +33 % on DrivAer `fast` was already known from the screen, so a cell limit chosen now could not be neutral, and none is set.
- **Order and decision:** all `fast` runs and the Ahmed and Tyrrell `standard` runs first (14 runs); DrivAer `standard` (about 2,000 core-hours) only if all of those PASS. The setting becomes the proposed layering default for `fast` and `standard` only if every run PASSES; one FAIL ends it.

### Stage 2 tet-gate results (2026-12-08)

All 14 runs finished; scored with `evaluate --record` (`results/tet_*.json`). Changes are in \|error\| points against the control of the same preset.

| Case | `fast` | `standard` |
| :--- | :--- | :--- |
| Ahmed 25° | PASS (C<sub>D</sub> +7.7 % → +7.1 %, −0.6) | PASS (−0.9 % → −0.9 %, −0.0) |
| Tyrrell, h/c 0.112 | **FAIL**: C<sub>L</sub> −13.3 % → −25.6 % (+12.3) | PASS (C<sub>L</sub> +0.5, C<sub>D</sub> −0.5) |
| Tyrrell, free air | **FAIL**: C<sub>D</sub> +85.3 % → +93.1 % (+7.7) | PASS (C<sub>L</sub> −0.1, C<sub>D</sub> −0.1) |
| DrivAer | PASS, shared mesh issue (C<sub>D</sub> +13.5 % → +13.5 %) | not run |

Two `fast` runs fail, so under the rule fixed in advance the setting is not adopted and DrivAer `standard` was not run. On `standard` it changed the forces by at most 0.5 points either way. On DrivAer `fast` the layers were much more complete (stack 0.29 → 0.74 of target) and the drag did not move, so building the layers did not improve the forces anywhere it was measured. This closes Stage 2; the presets are now being rebuilt from scratch (section 10).

Commands:

```bash
python benchmarks/sensitivity.py list
python benchmarks/sensitivity.py generate <study>            # writes cases/sens_<study>_<variant>/
# solve each case (sbatch run.sh), then:
python benchmarks/sensitivity.py evaluate <study> --record   # writes sensitivity/results/<study>.json
```

The finished studies of sections 7–10 (specs, recorded results and notes) were moved to
`sensitivity/archive/` on 2026-12-16 so that `sensitivity/` holds only the current plan
(`notes/mesh_setting_from_zero.md`, `drafts/`, `spaces/`). They are kept unchanged as the record; to
re-run one, copy its spec back to `sensitivity/`.

### Prism layers at the endplate and across geometries (2026-12-13)

Full write-ups: [`sensitivity/archive/notes/endplate_layers.md`](sensitivity/archive/notes/endplate_layers.md) and [`sensitivity/archive/notes/global_layer_settings.md`](sensitivity/archive/notes/global_layer_settings.md). In-band means the first wall cell is within 1.5 × its target height either way (`cfmesh/wall_cells.py`).

- **Where the endplate loses its layers (Stage A, diagnosis).** On the wall-resolved Tyrrell mesh (h/c 0.112) only 35.1 % of the endplate area has an in-band first cell, against 88.9 % on the wing. The loss is worst within 20 mm of the wing (43 % of the endplate area, 19.8 % in-band); the failing first cells are too thick, not missing.
- **Mesh-only screen (Stage B).** Four settings pass: endplate surface level 6 (69.3 % in-band, +8 % cells), `minMedialAxisAngle` 130 (51.0 %), `nSmoothThickness` 5 (46.9 %), and an endplate-only 20-layer stack (77.9 %, reported separately because it changes the stack itself). `nMedialAxisIter` 3 fails: it halves the wing's first cells (wing in-band 2.4 %). `featureAngle` 80 fails on the wing guard. No force has been measured yet; the full-solve stage waits for the screen below.
- **Global layer settings screen (finished; see [`global_layer_settings.md`](sensitivity/archive/notes/global_layer_settings.md)).** The two global settings that passed, and both together, were screened on seven pairs of geometry and preset, with every part guarded on its own. A setting that passes still needs a force check before it can become a default.
- **A hybrid snappyHexMesh / cfMesh mesh** was tried as another way to keep the layers and failed its Stage 1 on both benchmarks (in-band fell 8.4 and 7.8 points); see [`cfmesh/archive/HYBRID.md`](cfmesh/archive/HYBRID.md).

## 10. Rebuilding the presets (historical plan fixed 2026-12-08; see README.md current status)

Stage 2 changed the old defaults one setting at a time and found no change that helped everywhere. The presets are now rebuilt from scratch: any setting may change, tested as widely as needed, judged against wind-tunnel data on more geometries. This section records the plan fixed before those rebuild runs; the owner relaxed the old research-method freeze rules on 2026-12-20, so current work follows the newest handoff and the current status at the top.

**Cost/wall-time bands.** Earlier rounds used these as hard limits; in the mesh-setting study they are **reporting/reading bands on the Pareto front only** — no point is rejected by a band, and the preset(s) are chosen at the end by owner decision. A setting that reaches its `maxGlobalCells` cap is still out (gate).

| Preset | Use | Cells (half car) | Wall time | Accuracy aimed for |
| :--- | :--- | :---: | :--- | :--- |
| `fast` | comparing design changes, many a day | 3–5 M | ≤ 1 h on 32 cores | direction and ranking of changes right; about ±10–15 % |
| `standard` | design decisions | 10–15 M | ≤ 4 h on 64 cores | C<sub>D</sub> about ±5 %, C<sub>L</sub> about ±10 % |
| `fine` | final numbers | 30–40 M | ≤ 12 h on 128 cores | close to the tunnel's own scatter; forces that stop changing with refinement |

Sources for the sizes: a Formula Student full car converged at about 20–25 M cells (whole car) [16]; on the DrivAer fastback, RANS drag error fell from 8.2 % at 6 M to 2.2 % at 24 M cells (whole car) [17]; our runs cost about 10 core-hours per million cells, meshing included. The accuracy column is reported, not a gate: if a preset cannot reach it within its budget, that is reported and the budget is not raised without a decision.

**Gates (every case, every candidate):** the mesh has no fatal issue, the run does not diverge, forces are present, the run is iteratively converged (or within the cap tolerance, plan §5), and the cell cap is not reached. The EV car is the binding budget case and is gated like any study geometry; `motorBike` is reported only. The fixed main gate uses ESI `minFaceWeight 0.05` (not the tutorial 0.02 override); the Phase 1 bar rules live in the mesh-setting study plan below.

**Score.** For each scored case, the error is in points of the reference: wings ⅔ |C<sub>L</sub> error| + ⅓ |C<sub>D</sub> error|, bodies |C<sub>D</sub> error| (plus lift where a case scores it); errors are relative percent of the reference. A preset's score is the mean over geometry families; trend scores are reported separately. **Selection is not a hard threshold or "lowest score within budget":** the search reports the whole feasible error-versus-cost Pareto front and the owner chooses the shipped preset(s) at the end by explicit recorded decision (accuracy, robustness, mesh stability, wall time/cost); the budget windows are reading bands only. The Zerihan two-element cases are free-transition data scored with a fully turbulent model; they stay in the score but their family is flagged.

**Tuning and test cases (current plan).** Tuning: the 10 frozen cases — Ahmed 0°, 12.5°, 25°, 35°; Tyrrell h/c 0.112 and free air; the three Zerihan cases; Windsor without wheels. Budget: the team's EV half car (binding, private); reference: OpenFOAM `motorBike` (reported, never a gate). Test-only (never tuned; used only in Phase 4/5 if built): Ruhrmann & Zhang diffuser body and an isolated wheel. Varney's DrivAer and a new wing family are out of scope; held-out/test cases never enter the preset decision.

**New cases.** Each new benchmark gets its reference and tolerance written before its first run. The old held-back/new-car plans (Tyrrell h/c 0.224/0.448, Windsor in yaw, DrivAer hp-F, Loughborough rear shapes) are withdrawn from the current selection flow; Varney DrivAer is out of scope.

**Decisions.** The owner chooses the shipped preset(s) after Phase 3 and the front confirmation from the measured front (confirmed, gate-passing and mesh-stability-passing candidates only) and records the reasons in the decision template; `c09`/legacy baselines are Phase 5 reporting only.

**First step:** Phase 1 step 1 (anchors, noise, thin-stack ratio and early solves) was approved and submitted 2026-12-18 and finished/evaluated the same day (168 jobs: 164 completed, 4 failed mesh outcomes; results in `sensitivity/spaces/phase1_step1_results.json` and the companion [`sensitivity/notes/mesh_setting_from_zero_results.md`](sensitivity/notes/mesh_setting_from_zero_results.md), including the conservative r = 0.17 fallback). Phase 1 step 2(a) (iteration budgets and cap sweeps, 252 runs) was submitted 2026-12-18 and finished/evaluated 2026-12-19 (252 jobs completed; gated 95 pass / 136 fail; results in `sensitivity/spaces/phase1_step2a_results.json`) and the pre-registered point-A plateau rule selected `nSolveIter` 300 / `nFeatureSnapIter` 20 / snap `nRelaxIter` 20 / layer `nRelaxIter` 60 / `nLayerIter` 75. Because three counts (`nSolveIter`, `nFeatureSnapIter`, layer `nRelaxIter`) did not settle, an owner-declared pre-run extension (higher levels only, 72 mesh-only runs; specs in `sensitivity/spaces/phase1_step2a_extension_specs.json`) was submitted and finished/evaluated 2026-12-19 (72 jobs completed; gated 27 pass / 39 fail; results in `sensitivity/spaces/phase1_step2a_extension_results.json`); the combined-level rule still found them unsettled at the new largest levels and recorded the final budgets `nSolveIter` 500 / `nFeatureSnapIter` 30 / snap `nRelaxIter` 20 / layer `nRelaxIter` 120 / `nLayerIter` 75. The step 2(b) (`auto_gap`, 24 runs) specs were regenerated with those final budgets (`sensitivity/spaces/phase1_step2b_specs.json`); the owner recorded an engineering decision to keep the current auto_gap extra-level setting while still running the 2(b) check. On 2026-12-20 the owner updated the shipped product budgets to `nSolveIter` 300 / `nFeatureSnapIter` 20 / snap `nRelaxIter` 20 / layer `nRelaxIter` 15 / `nLayerIter` 75 (commit `a87f208`), relaxed the old research-method freeze rules, and product-focused mesh-only batches were run (see Current status at top and the newest handoff). See the mesh-setting study plan.

**Search tool.** A study of kind `search` (`benchmarks/sensitivity.py`) holds a `space` of settings, each with a list of values, and samples `n_samples` combinations from it with a seeded Latin hypercube: every value of a setting appears about equally often, and the seed is fixed in the study file before any run. Combination `c00` is the preset as shipped. Every combination runs on every tuning case, with the benchmark-specific mesh, layer and solver settings removed first (`common_overrides`), so each run is "the preset plus this combination". `evaluate` applies the gates and the score above, ranks the combinations, breaks ties within `tie_pts` on core-hours, and checks the leaders against the budget on a car (`--role budget`: DrivAer as a half model, wall time scaled linearly to the budget's cores; a full-model budget case, `full_model: true`, has its cells halved). *Correction, 2026-12-10:* round 1 first ran the budget case as the full car and halved only its cells, so its 1 h check was about twice as strict as the half-car budget; it now runs as a half model, the leaders already checked are rerun that way, and the study file records the change (`corrections`). Two budget gates are optional per study: `thresholds.budget_layer_coverage_min` (a combination is out when its budget run kept prism layers on less than that fraction of the wall faces, from snappyHexMesh's last `Extruding N out of M faces` line; coverage that cannot be read is not a pass) and `thresholds.budget_gate_diverged` (out when the budget run diverged); round 1 uses neither. A case may set `"score": "lift"` to be scored on its |C_L| error alone (drag still reported). `fixed_combos` adds named reference combinations (chosen before the round, with a `note` saying why) after the sample; they are scored like the rest. `thresholds.heldback_compare` set to `"family"` compares each held-back family with the same family's tuning score instead of the held-back mean with the overall score (the default, `"overall"`). Held-back cases run with `--role heldback`. Large geometry files are symlinked into the cases rather than copied. Instead of a `space`, a study may name a `design` file (a path relative to the study folder, written by `benchmarks/preset_space.py pool`): its points become the combinations in their order, numbered from `c01`, and their settings may be nested dotted keys such as `mesh_params.ground_gap.level`. `strip_benchmark_mesh: true` makes `check` list any benchmark setting under `mesh_params`, `layers`, `mesh_regions` or `mesh_quality` that the study neither removes nor searches, and generation stop when a case's merged config does not hold a searched value. The from-zero study's draft is `sensitivity/drafts/preset_from_zero.json`; the `drafts/` folder is not read as studies. The ranking/budget-gate behaviour described here is the legacy round 1/2 study evaluator; the from-zero study follows the plan's Pareto-front and owner-decision rules in §6 and `benchmarks/phase1.py`.

```bash
python benchmarks/sensitivity.py plan search_fast_r1                  # the combinations and run count
python benchmarks/sensitivity.py generate search_fast_r1 [--combo c07] [--role tuning|heldback|budget]
python benchmarks/sensitivity.py evaluate search_fast_r1 --record
```

**Round 1 (`search_fast_r1`, fixed 2026-12-08, run and recorded 2026-12-11; outcome in `sensitivity/archive/notes/search_fast_r1.md`, no preset shipped):** `fast` only; 30 sampled combinations plus `c00` on the ten tuning cases (310 runs). Settings searched: `cells_per_length` 14–28, `surface_level` [2,3] to [4,5], `edge_level` 4–6, `near_wake_level` 1–3, 3/5/8 layers, y<sup>+</sup> 30/50/100, expansion ratio 1.1/1.2, ground layers off/on, `limitedLinear` or `linearUpwind` for U, 500/800/1200 iterations, and `auto_size` off/on (a heuristic; making it a default stays a team decision). Round 1 narrows the space for a second, focused round; it does not ship a preset by itself.

**Round 2 (`search_fast_r2`, fixed 2026-12-11, run and recorded 2026-12-13; outcome in `sensitivity/archive/notes/search_fast_r2.md`, `c09` shipped as `fast`):** `fast` only; 20 sampled combinations, `c00` and the fixed reference `r1c20L` on the same ten tuning cases (220 runs). Settings searched: `cells_per_length` 20–32, `surface_level` [3,4]/[3,5]/[4,5], `edge_level` 4/5, `near_wake_level` 1/2, `auto_size` off/on with `max_surface_level` 4/5, 5/6/8 layers, y<sup>+</sup> 30/40/50, expansion ratio 1.15/1.2, ground layers off, `limitedLinear` or `linearUpwind`, 1200/1600/2000 iterations. Changes from round 1: the free-air Tyrrell case is scored on lift only; the car budget run is also out if it diverges or keeps prism layers on less than 50 % of the car's wall faces; the held-back cases add the Windsor body with wheels, and each held-back family is compared with its own tuning score. Outcome (`sensitivity/results/search_fast_r2.json`): **`c09`** is the sole post-budget survivor and uncontested leader — tuning 12.89 vs `c00`'s 16.43 (improving all four families), DrivAer half-car 1.66 M cells / 0.74 h on 32 cores / 69.3 % layers, and held-back 12.93 with zero flagged families (Tyrrell 19.03 vs 15.06, wheeled Windsor 6.82 vs 3.97). Shipped as the new `fast` preset (`cells_per_length` 28, `surface_level` [3, 4], `edge_level` 4, `near_wake_level` 2, 8 layers, y<sup>+</sup> 30, expansion 1.15, `end_time` 1600).

**`standard` round 1 (`search_standard_r1`, fixed and submitted 2026-12-13; **stopped by the user 2026-12-14 at 9 of 210 runs, no result recorded**; log in [`sensitivity/archive/notes/search_standard_r1.md`](sensitivity/archive/notes/search_standard_r1.md)):** 20 sampled combinations plus `c00` on the ten tuning cases (210 runs, cases in the cluster's project space). Settings searched: `cells_per_length` 24–36, `surface_level` [3,5]/[4,5]/[4,6], `edge_level` 5–7, `near_wake_level` 2/3, 5/8/10 layers, y<sup>+</sup> 20/30/40, expansion 1.1/1.15/1.2, U convection `limitedLinear 1` / `linearUpwind`. End time is fixed at 2500 (Ahmed 35° 4500), not searched. Budget case: DrivAer half car on 64 cores, out above 15 M cells or 4 h. **Found before any result:** the first layer is capped at `maxFaceThicknessRatio` × the finest surface cell, and the cap cut it in 131 of the 210 cases, often into y<sup>+</sup> 5–30. Most combinations therefore do not build the y<sup>+</sup> they are labelled with; the search still scores what each builds, and its report now gives the built y<sup>+</sup> next to the target.

**Mesh-setting study from zero (historical plan record; approved 2026-12-14, revision 15 of 2026-12-18, pre-registered at tag `mesh-setting-study-from-zero-v15`; Phase 1 step 1 finished and recorded 2026-12-18, step 2(a) finished/recorded 2026-12-19 with its pre-declared 72-run higher-level extension finished/evaluated the same day (plan-selected budgets 500/30/20/120/75; three counts still unsettled at the largest level and recorded); the step-2(b) auto-gap batch and later product-focused work are recorded in the newest handoff - see README.md current status at top; [`sensitivity/notes/mesh_setting_from_zero.md`](sensitivity/notes/mesh_setting_from_zero.md), results log [`sensitivity/notes/mesh_setting_from_zero_results.md`](sensitivity/notes/mesh_setting_from_zero_results.md)):** replaces round 3 ([`preset_bayes_search.md`](sensitivity/archive/notes/preset_bayes_search.md), superseded, never run). Settings with a published best practice are fixed to it (fixed main gate ESI `minFaceWeight 0.05`); the other ten (surface size, level depth, edge, near-wake and new ground-gap refinement, wake length, y<sup>+</sup>, layer count, expansion ratio, U scheme) are searched from zero, without earlier tuned values or runs. **The search measures the whole feasible Pareto front only** (one multi-objective BoTorch search in an Apptainer container; 256-point initial design, up to 12 batches); preset(s) are chosen **at the end** from the measured front by an explicit owner decision — the cost/wall-time bands (EV half car: `fast` ≤ 1 h on 32 cores, `standard` ≤ 4 h on 64; OpenFOAM's `motorBike` is the published reference) are reading bands, not gates. Research core-hours are unconstrained. Phase 1 covers 12 study geometries (10 frozen tuning cases + EV + motorBike), three layer stacks at point A sizes (y⁺ 40/8/1.15, y⁺ 46/10/1.10, hardest y⁺ 46/12/1.05 from the pre-step-1 Windsor pilot), a 256-run resolution-V screen of 16 settings, a thin-stack ratio boundary experiment, a 2×2 scheme/wall-function check, solver robustness, a 2<sup>7</sup> refinement-geometry factorial and cost/band checks; its case generator/evaluator is `benchmarks/phase1.py`, the step-3 design is `sensitivity/spaces/phase1_step3_design.json`, the pre-step-1 pilot results are `sensitivity/spaces/phase1_pilot_results.json`, the step-1 results record is `sensitivity/spaces/phase1_step1_results.json`, the step-2(a) results record and plateau budgets are `sensitivity/spaces/phase1_step2a_results.json`, the extension results record and final combined budgets are `sensitivity/spaces/phase1_step2a_extension_results.json`, the generated step-2(b) specs are `sensitivity/spaces/phase1_step2b_specs.json`, the pre-declared step-2(a) extension specs are `sensitivity/spaces/phase1_step2a_extension_specs.json`, point B is re-picked to `surface_size` 0.0018 on the EV car (14.31 M cells), and the repeatability design is rebuilt on Ahmed 25° + EV. Validation follows ASME V&V 20 with GCI mesh-error estimates; held-out/test cases are untouched until Phase 4/5. Varney's DrivAer and a new wing family are out of scope; the Ruhrmann & Zhang diffuser body and an isolated wheel are test-only (isolated wheel test-only). `fine` follows in a later study.
