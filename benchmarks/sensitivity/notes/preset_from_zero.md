# Preset rebuild from zero: study plan

*Earlier studies (2026-12-16):* the specs, results and notes of the studies before this plan
(`search_fast_r1`/`r2`, `search_standard_r1`, the screens, tet, wing, confirm, endplate and global
layer studies, the cfMesh trial) are in `benchmarks/sensitivity/archive/` and
`benchmarks/cfmesh/archive/`, unchanged. File names cited below without a path refer to them.

**Status: approved by the user 2026-12-14 (revision 4, after three independent audits, §14). Search
design and compute decided 2026-12-14 (one multi-objective search, §6 and §10). **Phase 0 under
way (2026-12-16):** the domain, grading, §3.2 DrivAer and window checks are run and recorded (§6);
the budget cases changed to the team's EV car and `motorBike` (§4); Phase 1 is drafted as ten
dependency-ordered steps with its bar adopted (§6, §12 item 10) and **awaits the user's approval to
run**; no Phase 1, 2 or later run has started. The remaining open decisions are listed in §12 and
are settled before the rules they feed are frozen.** **Revision 5 (2026-12-16, before any run):** the
user decided that core-hours spent finding the settings are not a constraint on the research; Phase 1
coverage and the Phase 2/3 search are widened accordingly (§6, §10, §12 item 10), while the
shipped-preset budget windows and cost model stay unchanged (preset selection is revised in
revision 6). No Phase 1 or later result existed when revision 5 was written. **Revision 6
(2026-12-16, before any run):** the search measures the
whole feasible Pareto front only — the cost-range pool filter, reserved window batches and
per-window finalist rule are removed; the preset(s) are chosen at the end from the measured front by
an explicit owner decision (accuracy, robustness, wall-time/cost), with the budget
windows kept as reporting bands (§6 Phases 2–3, §12 item 10). No Phase 1 or later result existed
when revision 6 was written. **Revision 7 (2026-12-16, before any run; independent audit fixes):**
the audit findings are applied: the step 3 screen is a 256-run regular resolution-V design (all main
effects and two-factor interactions estimable; design matrix and alias matrix to be generated and
frozen before step 3); held-out test cases are excluded from the
preset decision (the preset(s) are frozen before Phase 4/5); budget windows are reporting bands only
and no longer gates; one scalar cost axis is defined; the three stacks stay at point A's sizes with a
feasible hardest corner; the thin-stack-ratio experiment is added to step 1; noise threshold,
multiplicity, fallback ranking, cost/calendar arithmetic, stale text and tooling prerequisites are
fixed (§6, §10, §12 item 10). No Phase 1 or later result existed when revision 7 was written.
**Revision 8 (2026-12-16, before any run; second independent audit fixes):** the invalid
six-run point-A thin-stack r probe is replaced by a candidate-point boundary experiment (r is a
pool filter only, not a generator setting); force-noise S is defined for steps 7/9 and step 6 adds
repeats on the remaining tuning groups; the main gate `minFaceWeight` is fixed at the ESI 0.05;
bar rule 1's evaluator implementation is specified; step 3 follow-up is restricted to main effects
with an explicit decision table; step 2 sweeps all five iteration budgets; step 5 fallback triggers
at A or B with cost re-estimated from measured A/B mesh costs; isolated wheel is test-only with a
declared test-case contingency; §10 arithmetic/terminology and missing-cost/reference-point rules
are fixed; front confirmation and V&V operations are defined; step 9 tooling/saturated-factorial/
failed-level rules are fixed; stale Varney/plan/draft/README text is swept. No Phase 1 or later
result existed when revision 8 was written. **Revision 9 (2026-12-17, before step 1; pre-step-1
smoke/pilot decisions):** the hardest stack is y⁺ 46, 12 layers, 1.05 (was 51.8, which failed the
bar on Windsor in the pilot); point B on the EV car is re-picked to `surface_size` 0.0018 (0.0016
gave 18.91 M cells before layering, outside 8–18 M); the four layer-screening candidates stay as
declared; pilot and smoke results are recorded in §6. No Phase 1 or later result existed when
revision 9 was written (smoke/pilot numbers are tooling/feasibility only). **Revision 10 (2026-12-17, before step 1; independent Audit 6 fixes):** step-3 manifest applies the 256 design rows and the artifact now freezes factor→low/high level mapping; rotating-wheel smoke is a full-wheel domain (the earlier smoke was a half-model bug and must be re-run); solved steps 7–9 take the frozen final settings and convergence monitor/end-time (no hard-coded 800); mesh-stability refinement co-refines the y⁺ target/layer stack by the same factor and rejects infeasible refinements explicitly; V&V 20 conversion fixed (`u_num = GCI/k95`, k95 = 2; validation uses the matching 95% expanded `U_val = 2 u_val`); front-confirmation candidate count/cost fixed (k = 3 per cost level, up to 24, band tops are wall-time labels; §10 updated); owner may choose only confirmed, gate- and stability-passing candidates; noise fallback defined when anchors fail; Phase-2 pool filters (including `cells_per_length` 5–100) declared; full step-3 decision/step-4 objective/ties/caps/Phase-4 ladder/`u_input` rules defined; step-9 `l0=l1` levels and failed-level rule fixed; repeatability noise repeats use five distinct core counts 16/24/32/40/48; every point-B run has ≥96 GB; `auto_gap` opens only after the cluster-side cells-inside-`gapLevel` check; README §10 and stale text/pilot-record cleanup; §12 open items completed. It replaces the round 3 plan (`preset_bayes_search.md`), which
is kept as the record of what was planned before, with only a superseded note added at its top. `search_standard_r1` was stopped by
the user on 2026-12-14 at 9 of 210 runs (`search_standard_r1.md`); its runs are not used here
(§2).

This study is meant to be published (arXiv preprint + Zenodo archive, §11). Everything below is
written so that a reviewer can check every choice: each fixed value names its source and how
strong that source is, each searched value has a range set before any run, every outcome and
analysis is declared before the runs it depends on, and every rule is frozen before the runs it
governs.

## 1. Purpose and research questions

RapidFOAM ships three mesh presets (`fast`, `standard`, `fine`) that a Formula Student team runs
on its own cars without tuning. The study asks:

- **RQ1.** Across the cost range, which mesh settings give the most accurate forces across
  different kinds of body, judged against wind-tunnel data?
- **RQ2.** Which settings matter, and which can be left at best-practice values?
- **RQ3.** How accurate are the chosen presets on a kind of body they were not tuned on?

Cost/wall-time bands (approved 2026-12-08; revised 2026-12-16 in revision 6 to **reporting bands on
the front**, not search limits or gates; §6):

| Preset | Cells | Wall time | Accuracy aim |
| :--- | :--- | :--- | :--- |
| `fast` | 3–5 M | ≤ 1 h on 32 cores | trends and ranking right, about ±10–15 % |
| `standard` | 10–15 M | ≤ 4 h on 64 cores | C<sub>D</sub> about ±5 %, C<sub>L</sub> about ±10 % |
| `fine` | 30–40 M | ≤ 12 h on 128 cores | near tunnel scatter (later study) |

What a paper could claim, if the results support it: a documented, reproducible method for
choosing general-purpose RANS mesh settings against wind-tunnel data from several body
families, with verification and validation uncertainty reported in the standard way, and an
estimate of the error on unseen geometry. An informal web search (2026-12-13) found work tuning
snappyHexMesh against mesh quality, but none tuning a mesher against wind-tunnel forces across
many geometries. A structured literature review (AutoCFD / DrivAer mesh-sensitivity papers,
Ahmed-body mesh studies, automated meshing studies) is part of Phase 0 and replaces this claim.

**The central risk, and how the design meets it.** Tuning mesh settings against tunnel data
can let discretisation error cancel turbulence-model error: a mesh that is wrong in the right
direction scores well. The *J. Fluids Eng.* policy warns that agreement with experiment alone
does not justify a calculation, "especially if adjustable parameters are involved". The design
therefore (a) applies a mesh-stability gate to front confirmation candidates before the preset decision (§6, Phase 3), (b) estimates
numerical uncertainty for every chosen preset (Phase 4), (c) labels any agreement smaller than
the numerical uncertainty as such rather than as accuracy (§7), and (d) reports extrapolated
(fine-mesh limit) values next to the preset values.

## 2. What "from zero" means

**Kept** (infrastructure, not results): the benchmarks and their reference values
(`benchmarks/README.md` §5), the case generator, the scoring code, the gates, the budget/reference
cases (the team's EV half-car and OpenFOAM `motorBike`; DrivAer retired), and the honesty rules
(rules fixed before runs, missing values fail, deviations logged).

**Not kept:**

- Earlier tuned values (`c09` for `fast`, the legacy `standard` and `fine`) are not starting
  points. They are run once in the final comparison as **baselines** (Phase 5). `c09` stays the
  shipped `fast` preset until a new preset beats it under this study's rules.
- Earlier search runs are not used as data. `search_fast_r1` and `search_fast_r2` predate the
  unified domain padding (`142af9e`). The 9 finished `search_standard_r1` runs mostly did not
  build the y⁺ they were labelled with (`search_standard_r1.md`, deviation 1).
- Earlier "lessons" (`linearUpwind` trapping Ahmed 35°, layer stack vs surface cell) are not
  constraints. They may be cited as prior evidence when a hypothesis is stated; the search must
  find them again on its own. The researchers have seen earlier results on every built
  benchmark; §4 says what that means for the test cases.

## 3. Every setting, in five groups

Strength of source:
**S** = published standard or peer-reviewed guidance;
**D** = the OpenFOAM developers' own tutorial (ESI v2606, `tutorials/incompressible/simpleFoam/motorBike`, read 2026-12-14 from gitlab.com/openfoam/core/openfoam); **D (weak)** where the tutorial never exercises the setting the way RapidFOAM uses it;
**V** = vendor or practitioner guidance;
**P** = project choice with no published source (declared as such).

A tutorial is weaker evidence than a guideline: it shows a working setup, not a tested optimum.
The motorBike tutorial adds a single layer at expansion ratio 1.0, so its layer count and
expansion ratio are not used, and its layer smoothing and iteration controls are only weak
evidence for multi-layer stacks (Phase 1 checks them).

### 3.1 Fixed by the benchmark (not a choice)

Free-stream velocity and Reynolds number, fluid properties, ground condition (moving, fixed or
none), reference area and length, the tunnel working section where it is modelled (Windsor;
Varney DrivAer if built), and the tunnel's inlet turbulence where the source publishes it. All
are recorded per benchmark in `benchmarks/<case>/reference.json`.

### 3.2 Fixed by best practice

| Setting | Value | Source | Strength |
| :--- | :--- | :--- | :--- |
| Turbulence model | k-ω SST: OpenFOAM v2606 `kOmegaSST` with its built-in coefficients, unchanged (checked 2026-12-16 in `kOmegaSSTBase.C`): α<sub>k1</sub> 0.85, α<sub>k2</sub> 1.0, α<sub>ω1</sub> 0.5, α<sub>ω2</sub> 0.856, γ<sub>1</sub> 5/9, γ<sub>2</sub> 0.44, β<sub>1</sub> 0.075, β<sub>2</sub> 0.0828, β* 0.09, a<sub>1</sub> 0.31, b<sub>1</sub> 1.0, production limiter c<sub>1</sub> 10, `F3` off, `decayControl` off (no ambient sustaining terms; see inlet turbulence, §3.3) | Common RANS choice for external aero (citation to find in the Phase 0 literature review; the coefficient set to be matched to its paper, e.g. Menter, Kuntz & Langtry 2003, and any difference stated). Physics is not fitted to data: calibrating a model to the data it is judged on hides its errors | P until cited |
| Wall treatment | `nutUSpaldingWallFunction`, `kqRWallFunction`, `omegaWallFunction` | Spalding's law covers the whole inner layer; buffer-layer advice: §3.4 | P Tested against `nutkWallFunction` in Phase 1 step 7 (added 2026-12-16). |
| Domain boundary conditions (declared 2026-12-16) | inlet: fixed U, zero-gradient p, fixed k and ω from the inlet intensity and viscosity ratio; outlet: fixed p = 0, `pressureInletOutletVelocity` for U, `inletOutlet` for k and ω; side and top far field: `slip`; moving ground: fixed U at the free-stream speed with wall functions; fixed floor: `noSlip` with wall functions; symmetry plane: `symmetry`; body walls: `noSlip` with the wall functions above (`casegen/fields.py`) | The tutorial's set-up for an open-road domain (its far-field faces are slip, its outlet fixes p); not tested, as no second sourced set exists. With 0.5 % blockage the far-field type has little effect (domain row, below) | D |
| Convection, k and ω | `bounded Gauss limitedLinear 1` | The JFE policy requires artificial viscosity to be "assessed and minimized"; the tutorial's first-order `upwind` is not followed. The same policy counts blended or limited schemes as first-order unless shown otherwise, so the policy supports the requirement, not this value: the observed order from Phase 4 is the demonstration | P (requirement S) |
| Gradient | `cellLimited Gauss linear 1` for U, k and ω | Tutorial limits `grad(U)` only; RapidFOAM also limits k and ω for robustness | D (U), P (k, ω) |
| Laplacian / snGrad | `Gauss linear limited corrected 0.5` / `limited corrected 0.5` | Tutorial uses `corrected`; the limiter is kept for meshes near 65° non-orthogonality | P |
| Linear solvers, SIMPLEC, relaxation, non-orthogonal correctors | current values: p GAMG (DICGaussSeidel, tol 1e-7, relTol 0.01); U PBiCGStab (DILU, tol 1e-8, relTol 0.01); SIMPLEC (`consistent` on); relaxation p 0.7, U 0.7, k 0.5, ω 0.5; 2 non-orthogonal correctors; `wallDist` meshWave; potentialFoam initialisation | Change run time and robustness, not the converged answer, if iterative convergence is shown (Celik et al. 2008 require it before any error estimate) | P (convergence requirement S) |
| Iterative convergence | block-average rule (§6, decided 2026-12-15; numbers frozen before Phase 2) | Celik et al. 2008; JFE policy | S |
| Mesh quality gate, main pass | ESI `etc/caseDicts/meshQualityDict`: maxNonOrtho 65, maxBoundarySkewness 20, maxInternalSkewness 4, maxConcave 80, minVol 1e-13, minTetQuality 1e-15, minDeterminant 0.001, **minFaceWeight 0.05 (ESI default; the tutorial's 0.02 override is not used in the study's fixed gate, revision 8; Phase 0 checks used 0.02 and are recorded as superseded)**, minVolRatio 0.01, minTwist 0.02; nSmoothScale 4, errorReduction 0.75 (tutorial) | ESI defaults and tutorial; study fixed gate uses ESI minFaceWeight 0.05 | D |
| snappyHexMesh snapping | nSmoothPatch 3, tolerance 2.0, nSolveIter 30, nRelaxIter 5, nFeatureSnapIter 10, explicitFeatureSnap true, implicitFeatureSnap false, multiRegionFeatureSnap false | Tutorial | D |
| snappyHexMesh refinement | nCellsBetweenLevels 3, resolveFeatureAngle 30, feature-edge includedAngle 150, minRefinementCells 10 | Tutorial. `nCellsBetweenLevels` (RapidFOAM agrees) is tested against 2 in Phase 1 step 9 and the feature pair in step 3 (added 2026-12-16) | D |
| Layer-addition controls | featureAngle 60, slipFeatureAngle 30, nGrow 0, nSmoothSurfaceNormals 1, nSmoothNormals 3, nSmoothThickness 10, maxFaceThicknessRatio 0.5, maxThicknessToMedialRatio 0.3, minMedialAxisAngle 90, nBufferCellsNoExtrude 0, nRelaxIter 3, nLayerIter 50 | Tutorial (its 1-layer, ER 1.0 stack never exercises these on a multi-layer stack) | D (weak) |
| Domain size, open-road bluff bodies and the car | about 5 L upstream, 10 L downstream, sides and top set so blockage ≤ 0.5 % | Autodesk (5–10 lengths upstream, 10–20 downstream); DrivAerML (blockage ≈ 0.25 %; a DDES study on a 160 M-cell ANSA mesh, so weaker evidence for a RANS preset); Altair (≈ 0.5 %, with 5 L upstream, 10 L downstream; the page moved and is live again at `help.altair.com/vwt/topics/solvers/ultraFluidX/bp_wind_tunnel_setup_r.htm`, found 2026-12-15); a general CFD manual (Dlubal: < 1 % for a single body, never above 2–3 %). **Done in code (2026-12-15):** `domain.blockage` 0.005 with `domain.upstream_factor` 5 and `downstream_factor` 10 (study `fixed_overrides`); the walls move out by the same clearance on each side and the top. The factor-sized domain it replaces blocked 3.5 % (Ahmed half model) and 3.0 % (DrivAer half car). To keep the far field affordable the background mesh is graded (below) | V |

The domain rule does not apply to benchmarks modelled in their tunnel (Windsor; Varney DrivAer is
out of scope, revision 7) or to the full-span tunnel wings, whose domains follow their experiments
(`benchmarks/README.md`).

**Ahmed stays under the open-road rule (decided 2026-12-15, user).** Its references come from
two different tunnels, so no single tunnel-matched domain fits both: Meile et al. (2011), scored
at 25° and 35°, used the 2 m × 1.46 m ISW Graz tunnel with a fixed floor (about 3.8 % blockage,
closed; the paper does not say whether drag was corrected for it), and Ahmed et al. (1984), at 0°
and 12.5°, a 3 m × 3 m open-jet tunnel (about 1.2 %). Matching only the cross-section with slip
walls would not model either tunnel (floor boundary layer, open-jet shear layers), and the presets
are for open-road cars. ERCOFTAC's Ahmed advice (AC1-05) puts the experiments near 4 % blockage,
gives a minimum CFD cross-section of 2 L × 1.35 L (about 3.8 %) and says the effect of a finite
domain is not known. The tunnels' blockage is therefore part of the experimental uncertainty, not
copied into the mesh, and its size is measured: Ahmed 25° at point A with 3.5 % blockage (batch 1,
job 339103) against 0.5 % (grading check, job 339113), otherwise identical, gives the domain's
effect on C<sub>D</sub> and C<sub>L</sub>, reported with the Ahmed comparisons.

**Generator overrides must not win.** `apply_fidelity_preset` writes nLayerIter, layer
nRelaxIter, snap nSolveIter and nFeatureSnapIter from the preset table unless the config sets
them (`meshing/presets.py:243–254`). Phase 0 sets every §3.2 value explicitly in the study
overrides and checks each one in a generated `snappyHexMeshDict` and `fvSchemes`.

Done (2026-12-15): the draft study sets them in `fixed_overrides`, merged after each case's own
overrides and before the searched settings, and lists the expected dictionary entries in
`fixed_expect`; generating a search or window case stops if any is missing or different, and a
test generates the Ahmed case to confirm all of them. **Without these overrides, 16 values were
generated differently** (the RapidFOAM defaults and the `standard` preset): includedAngle 140
(not 150), resolveFeatureAngle 35 (30), snapping nSmoothPatch 5 (3), nSolveIter 200 (30),
nRelaxIter 10 (5), nFeatureSnapIter 15 (10), implicitFeatureSnap on (off); main gate
maxNonOrtho 60 (65), maxInternalSkewness 3.5 (4), minFaceWeight 0.05 (0.02), nSmoothScale 6 (4);
layer controls featureAngle 170 (60), nSmoothSurfaceNormals 3 (1), nSmoothThickness 20 (10),
nRelaxIter 15 (3), nLayerIter 75 (50). The DrivAer window check (above) and every earlier round
ran with the RapidFOAM values, so their cell counts, times and layer coverage are not yet those
of the §3.2 settings; Phase 1 meshes with the §3.2 values. The solver settings already matched.

Not covered by §3.2, held at the current RapidFOAM values until Phase 1 decides them, and listed
in the study's `_fixed_not_from_3_2`: the main pass's in-iteration `relaxed` gate; the two-pass
layer pass and its whole quality gate (`layering_relaxed`, pinned so the main gate's §3.2 values
do not loosen it: its minFaceWeight stays 0.05, the limit behind the thin-stack failures, §3.4);
and the layer keys `min_thickness_ratio`, `nRelaxedIter`, `nMedialAxisIter`,
`nSmoothDisplacement`, `detectExtrusionIsland`. **Conflict:** §3.2 gives
`multiRegionFeatureSnap false` (the tutorial's single-region value), but the multi-part
benchmarks (Ahmed body and stilts, the wings) set it true, and the study leaves it to them;
**decided 2026-12-17 (revision 10):** each benchmark keeps its matching value (multi-region STL
cases true, single-region cases false), recorded in the benchmark configs.

**Check before these are frozen (Phase 1; superseded 2026-12-16 by the Phase 1 draft in §6, which tests
these values and RapidFOAM's own as equal candidates).** The §3.2 values are meshed once, without a solve,
on the **tuning** benchmarks, and the two budget cases, the team's EV car and OpenFOAM's `motorBike` (not on the test cases,
§4). A value is replaced only if a rule frozen before Phase 1 fails (for example a fatal mesh
error, or layer coverage below a set threshold on any of those geometries). The replaced
setting then joins §3.4 and the change is logged.

### 3.3 Project choices without a published source (fixed and declared)

| Setting | Value | Why |
| :--- | :--- | :--- |
| Two-pass meshing (`layers.two_pass`) | on | RapidFOAM-specific; no published equivalent Screened on/off in Phase 1 step 3 (added 2026-12-16). |
| Layering-pass quality gate | main gate (§3.2) overlaid with `LAYERING_LIMITS` (`meshing/quality.py:129`): maxNonOrtho 65 (no relaxation once the main gate is ESI's 65), maxBoundarySkewness 22, maxInternalSkewness 5, other keys as the main gate. The exact values are printed into the Phase 1 rules | Bounds the final mesh quality. Changing the main gate changes this tier, so the resulting values are stated rather than "current" This gate, not the main one, decides layer coverage in two-pass meshing; screened against the ESI gate in Phase 1 step 3 as a guard rail (added 2026-12-16). |
| Relaxed in-iteration tier | `RELAXED_LIMITS` (`meshing/quality.py:56–69`) | snappyHexMesh fallback during its quality loop Screened on/off (`nRelaxedIter` 20 / 0) in Phase 1 step 3 as a guard rail (added 2026-12-16). |
| `min_thickness_ratio` | 0.35 | Keeps partial layer stacks instead of dropping them (`config.py:230–233`). It is the main coverage lever, so Phase 1 reports coverage with it; if a Phase 1 rule fails, it moves to §3.4 |
| Other layer settings outside the tutorial | nRelaxedIter 20, nMedialAxisIter 10, nSmoothDisplacement 0, detectExtrusionIsland true, `y_plus_fit` off, ground layers off | Current values; `y_plus_fit` off because the search rejects infeasible y⁺ instead (§3.4) `detectExtrusionIsland` and `nRelaxedIter` screened in Phase 1 step 3 (added 2026-12-16); `nMedialAxisIter` and `nSmoothDisplacement` stay and are reported. |
| Automatic gap refinement (`auto_gap`) | on (default, `meshing/params.py:296`); settings `gapLevel (4 l0 min(l1 + 1, max_surface_level))`, `gapMode outside`, tested in Phase 1 step 2 | Resolves narrow gaps; mesh-changing, reported in Phase 1. **Kept on (decided 2026-12-16, user).** On the DrivAer half car at point A it made the §3.2 solve (339297) and its `upwind k/ω` variant (339302) diverge at one cell, and the same case with it off (339312) solved cleanly (§6, *§3.2 DrivAer solve check*); DrivAer is no longer the budget case (§4), and the failure is a known limit (§9). **Reopen rule, fixed now:** if any tuning or budget case diverges at a cell inside `gapLevel` refinement during Phase 1–3, `auto_gap` is reopened before the next phase's rules. Detection: the blow-up location written by the monitor/fieldMinMax is compared with the cells inside `gapLevel` refinement (counted in the case summary) |
| Distance shells, far-wake level and length | one frozen rule: shell distances in **bulk-surface cells** and shell levels as offsets from l0 (two shells, at l0 − 1 and l0 − 2), so they follow the searched sizes. The current code stores them as base-cell multiples at absolute levels (`meshing/presets.py`, applied at `meshing/params.py:106`), which do not follow a searched level depth, so Phase 0 changes this for the study. Far-wake length: one multiple of L<sub>f</sub> for every case (the benchmarks' own factors are stripped, §6). Shell distance, far-wake level and far-wake length are tested in Phase 1 step 9 (added 2026-12-16) | Not searched, to keep the space small, so RQ2 cannot test them (a stated limit, §9). On thin gaps (Tyrrell h/c 0.112, 25 mm) the shells already fill the gap, so the ground-gap box adds little there; that is a finding to report, not to tune. Car guidance (Altair) offsets about 4 surface cells around the body; for cars only, so not adopted as a value |
| Near-wake box start | 0.6 L<sub>f</sub> along the body (`meshing/params.py:214, 218`), hard-coded | RapidFOAM-specific; matters less once the ground-gap box (§3.4) refines the front of the gap. Declared Tested in Phase 1 step 9 (added 2026-12-16). |
| Floor refinement on fixed-ground benchmarks | **no separate floor refinement** (revision 10): fixed floors get only the background mesh, distance shells and ground-gap box (where applicable); the earlier claim of per-benchmark floor refinement was withdrawn because no such generator option existed | A fixed tunnel floor grows a boundary layer a moving ground does not; it would belong to the benchmark set-up (§3.1), not the preset. Reported as a known limit instead of an untested implicit feature |
| Wake-box side and top padding | `max(floor, fraction of the body)`, with the floors 0.10, 0.15, 0.20, 0.25 **× the flow-direction length** (`mesh_params.wake_padding_floors: "relative"`, decided 2026-12-15, user) | The metre floors (RapidFOAM's default) set the padding on every Ahmed case and never on DrivAer, so one preset meshed small and large models in different proportions. Relative floors keep Ahmed almost unchanged (L<sub>f</sub> 1.04 m) and widen DrivAer's boxes (near box sides 0.30 → 0.46 m, far box roof 0.57 → 1.15 m) Tested in Phase 1 step 9 (added 2026-12-16). |
| First-layer thickness from y⁺ | flat-plate estimate with Re on the **whole model's flow-direction length** (`meshing/layers.py:118–135, 231–235`); for the study the **turbulent branch** C<sub>f</sub> = 0.026 Re<sup>−1/7</sup> is used for every case | The code switches to the laminar Blasius mean C<sub>f</sub> below Re 5 × 10⁵. Tyrrell (Re ≈ 4.9 × 10⁵ on its 0.25 m length) would take that branch and Zerihan (≈ 7.5 × 10⁵) the other: C<sub>f</sub> jumps about 2× at the switch, so the same y⁺ target would mean a first layer about 1.4× thicker on Tyrrell, although every run is fully turbulent. Forcing the turbulent branch (a study option, off by default) makes the searched y⁺ mean the same thing in every family. The correlation is the 1/7-power-law skin friction (attribution to confirm, e.g. White, *Viscous Fluid Flow*). Using one length for the whole model is RapidFOAM's choice; the realised y⁺ (§3.4) shows its effect |
| Two reference lengths | sizes use the **longest extent L** (`cells_per_length`); the y⁺ estimate and the wake lengths use the **flow-direction length L<sub>f</sub>** of the combined bounding box | For a car both are the car length. For the half-span wings L is the span and L<sub>f</sub> the endplate length (0.25 m against a 0.2234 m chord on Tyrrell). Declared so a reader can reproduce both |
| Force-convergence stop and divergence guard | RapidFOAM's monitor (`runtime/convergence_monitor.py`): current values threshold 0.5 %, window 200, minimum 300 iterations; divergence guard ×50 over 50 iterations | RapidFOAM-specific. Earlier rounds found the lift test never passes on Ahmed 0° and 12.5° although the forces have settled (`search_fast_r2.md`, deviation 5), so the criterion is re-set and frozen before Phase 2 (§5, §6) |
| Wheel contact patch | RapidFOAM's optional contact plinth (`wheels.contact.plinth`, `config.py` wheels block) or none | Only for the isolated-wheel test case. Chosen from the reference paper's set-up when the case is built, before any run of it (test cases are never tuned, §4) |
| Background-mesh grading | **Open-road 0.5 %-blockage cases** (Ahmed ×4, EV car, motorBike): `grading: "core"`, `grading_ratio: 8` (cubic background cells over everything snappy refines plus 4 padding cells, graded outward on all three axes to 8× base cell, per-cell growth $\beta \le 1.11$, capped at $\le 1.20$). **Compact explicit-tunnel cases** (Tyrrell ×2, Zerihan ×3, Windsor): `grading: "off"` (uniform). **Decided 2026-12-16 (user)** after the full DrivAer, EV, Tyrrell and Ahmed grading checks (§6): cuts 61–72 % of final cells and 4.6× Ahmed solve core-hours against uniform on 0.5 % domains while keeping body cells cubic | P (cost) |
| RapidFOAM automations kept **off** | `auto_size` (feature-based surface levels), `auto_feature_angle`, per-surface level overrides, `y_plus_fit` | Off by default (`meshing/params.py:94, 119`); each would change the mesh in ways the search does not control. Listed so nothing is implicit |
| Inlet turbulence where a benchmark does not publish one | 0.5 % intensity, viscosity ratio 10 | Typical low-turbulence tunnel. Set at the inlet; without `decayControl` it decays on the way to the body, so the intensity the body sees is measured (Phase 1 step 8) and any change is decided before Phase 2. Exceptions kept from the existing benchmarks: Windsor uses 0.2 % (`benchmarks/README.md` §3.9); `motorBike` uses the tutorial's 2 % (`benchmarks/motorbike/config.json`); the EV car uses the 0.5 % default |
| Free-transition benchmarks (Zerihan wings) | run fully turbulent | RapidFOAM has no transition model; reported as model-form error, not tuned away |
| Symmetry plane for bodies and cars | half model where the geometry is symmetric (Phase 0 check) | Matches how the presets are used and halves the cost. A symmetry plane forces a symmetric mean flow while real bluff-body wakes can switch between asymmetric states, so its error is measured (Phase 5). Cases: Ahmed, Tyrrell and Zerihan half models; Windsor half model; EV full-width STL run on a half-domain symmetry cut at x = 0 (the STL itself is not cut); `motorBike` full model (not mirror-symmetric). Asymmetric geometry runs as a full model |

### 3.4 Searched (no source gives a number)

Ranges are provisional and frozen with the Phase 2 rules. **All sizes are relative to the
model's reference length L** (its longest extent, as `cells_per_length` uses today), so that a
preset carries over to a new geometry the same way the shipped presets do: a preset is applied
to a new model by multiplying its relative sizes by that model's L. For the half-domain wing cases
L is the **full-span STL extent** (Tyrrell/Zerihan L ≈ 1.106 m), not the half-span (≈ 0.553 m).

| Setting | Type, proposed range | Note |
| :--- | :--- | :--- |
| Finest surface cell size / L | continuous | snappyHexMesh halves cells per level, so surface size = base cell ÷ 2<sup>level</sup>. The search draws surface size and level depth and derives the base cell (`mesh_params.base_cell_size`), which is rounded to 0.1 mm and per block axis (`meshing/params.py:279`, `meshing/grading.py:94`): realised sizes are recorded |
| Level depth (base cell to finest surface cell) | integer, from the budgets | with the surface size it fixes the base cell and far field |
| Edge refinement level | integer, relative to the finest surface level l1 | |
| Near-wake level | integer, **levels relative to the bulk surface level l0** (0 to −2: wake cells 1×, 2× or 4× the bulk surface cell) | `surface_level` is a pair [l0, l1]; l1 is reached only where curvature exceeds `resolveFeatureAngle`, so most body faces sit at l0. The study fixes l0 = l1 − 1, as every shipped preset does, and states the offset against l0; the offset is tested against l0 = l1 in Phase 1 step 9 (added 2026-12-16) and joins the search if it matters. Altair's car guidance puts the wake about one level below its body-offset zone; its cells are far finer than `fast` affords, so the ratio is not assumed to carry over |
| Near-wake length / L<sub>f</sub> | continuous, about 0.5–3, as a multiple of the **flow-direction length L<sub>f</sub>** (what `near_wake_length_factor` multiplies, `meshing/params.py:192–193`), measured from the body's rear; the box itself starts at 0.6 L<sub>f</sub> along the body, so its total length is 0.4 L<sub>f</sub> + this | L<sub>f</sub>, not the longest extent L, because for the half-span wings L is the span and 0.5–2 L would be a different physical length per family. The only source found is car-specific (Altair ultraFluidX, 2022: the medium wake zone ends about one car length behind the vehicle, the finest about 0.3 car length); it does not cover wings, simple bluff bodies, the diffuser or the wheel, so it informs the range, not the value. The upper end of 3 covers the wing benchmarks' current set-ups (factor 2.5–3.0), which are stripped (§6), not used as starting points. Forces stop changing once the box is long enough, so the search is expected to find the shortest length that harms no family |
| Ground-gap level | ordinal: **off**, or a level relative to l0 of **0 or −1**; applied only on ground-effect cases (below) | a new refinement box under the body, defined in the next paragraph. Ground effect is the core physics of a Formula Student car (floor, diffuser, front wing), and today the front 60 % of the gap is refined only by the distance shells, because the near-wake box starts at 0.6 L<sub>f</sub> (`meshing/params.py:214, 218`) and the automatic gap refinement sees only gaps between refinement surfaces; the ground is a background-mesh patch. "Off" is a value, so the search and RQ2 can show whether the box helps at all (§2: nothing adopted untested). Car guidance (Altair) shifts its underbody wraps down to cover the underbody; for cars only, so it informs the range, not the value. New generator option, **off by default** in RapidFOAM (project rule for mesh-changing features) |
| First-layer y⁺ target (flat-plate estimate) | continuous, 30 to an upper bound | see below |
| Layer count | integer | with y⁺ and expansion ratio this sets the stack height |
| Expansion ratio | continuous, 1.05–1.3 | published car meshes: 1.05–1.5 (AutoCFD 1 committee meshes), 1.2 (Fotiadis et al., OpenFOAM), 1.2–1.4 (DrivAerML) |
| U convection scheme | categorical: `bounded Gauss linearUpwind grad(U)` or `bounded Gauss limitedLinear 1` | both bounded, nominally second-order; the tutorial uses `linearUpwindV` |

Ten settings: six integer, ordinal or categorical, four continuous.

**Ground-gap box, defined (frozen with the Phase 1 rules, checked in the Phase 1 mesh-only pass).**
The generator knows only the combined bounding box, whose lowest point is the ground on cases
with stilts, pins, wheels or plinths, so the box is defined from named parts:
- **Body parts:** each benchmark names its body parts in its set-up (§3.1); supports (Ahmed
  stilts, Windsor pins), wheels, plinths and wing endplates (revision 10: declared explicitly, so
  the box follows the wing elements' undersides) are excluded. Ahmed's stilts are already their own
  STL; Windsor's pins were split out in Phase 0, and its force still includes them. For the
  single-solid EV car (tyres included, no separate body part) the body part is the whole car: the
  smallest gap is 0, underside_low = 0 and the top cap gives a lower-car box to z ≈ 0.357 m over the
  footprint; this is a declared exception, reported with the EV mesh cost.
- **Applied when** the smallest body-to-ground gap divided by L<sub>f</sub> is below 0.5. This
  switches it on for Tyrrell h/c 0.112, Zerihan, Ahmed, Windsor, the diffuser body and the cars,
  and off for the Tyrrell freestream case (0.75 m above a moving ground, about 3 L<sub>f</sub>),
  where it would add millions of cells for no physical reason. Never applied on the isolated wheel.
- **Extent:** in the flow direction, the body parts' front to rear; laterally, their width plus
  15 % of it each side (no metre floor, unlike the wake boxes), clipped at the symmetry plane; vertically, from the ground (the
  wake boxes' existing `ground_z`) to the **highest point of the body's underside over its
  footprint**, so rakes, cambered wings and diffuser ramps stay inside, capped at the lowest
  underside point plus 30 % of the body height. The underside is sampled on a grid over the
  footprint from the body STL.
- **On fixed floors** (Ahmed, Windsor, the DrivAer cases) the box also refines the floor under
  the body, so floor resolution there is part of this setting, and its effect is reported with it.
- **Inactive cases:** where the box is not applied, the setting has no effect on that case. The
  model sees the aggregated search error, so this only dilutes the setting's measured effect;
  RQ2 reports its effect on the ground-effect cases separately.

**y⁺, stated precisely.** The generator sets the first layer from a flat-plate skin-friction
estimate; the code itself gives its accuracy against the local friction velocity as about
±30–40 % (`meshing/layers.py:118–135`). Local y⁺ at stagnation, separation and suction peaks
varies far more, so a target of 30 or more keeps the *design* first cell above the buffer
layer, not every face. Vendor and practitioner sources advise against first cells in the buffer
layer (roughly 5 < y⁺ < 30), even with blended wall treatments (SimScale; Flexcompute); Ansys
notes its blended ω treatment is "not entirely y⁺-insensitive". These describe other solvers'
wall treatments, not OpenFOAM's `nutUSpaldingWallFunction`; the advice is adopted as a project
choice. Every run reports its realised area-weighted y⁺ distribution and the fraction of wall
area with 5 < y⁺ < 30. **Upper bound: 80** (set 2026-12-15; the user left the value to Claude). On the
wings, the tuning cases with the thinnest boundary layers, the turbulent layer at the trailing edge
is about 6–7 mm thick (flat-plate estimate, Re<sub>c</sub> ≈ 5 × 10<sup>5</sup>), so δ⁺ ≈ 600 and the log
layer, where a wall function holds, ends near y⁺ ≈ 0.15 δ⁺ ≈ 90; a first cell at y⁺ ≤ 80 stays inside
it. The trial pool also found no point above y⁺ 82.5 buildable on the wings, so the range 30–80 drops
only candidates that are always rejected. The bodies and the car allow more, but one bound holds for
every case.

**Faces without layers (added 2026-12-16, user).** The bound applies to the *designed* first layer.
Where snappyHexMesh drops the stack (up to 20 % of wall faces under the Phase 1 bar), the first cell
is the whole surface cell and its realised y⁺ can be several hundred, past the end of the log layer
(about y⁺ 90 on the wings, above); those faces sit at trailing edges, corners and suction peaks,
where the forces come from. Every Phase 1 step 8 solve and every search run therefore also reports
the **fraction of wall area with realised y⁺ > 100**, per patch and in total (from the solved
`yPlus` field at the last written time, area-weighted). Whether a limit on it becomes
a gate (§5) is decided by the user **before Phase 2**, from the Phase 1 values; it is not set after
the search results are seen.

**Feasibility, not clamping.** With maxFaceThicknessRatio 0.5, some combinations of surface cell
and y⁺ cannot be built. Such combinations are rejected before they are run and counted, never
silently clamped (the failure behind `search_standard_r1` deviation 1). The rejection uses the
generator's own record (`layers._resolved.clamped`).

**Trial pool and the wing limit (2026-12-14; decision by the user, same day).** A trial pool was
drawn on the cluster with the draft ranges and a trial seed (20261214, not the frozen Phase 2
seed): 3,041 of 16,384 scrambled Sobol points (18.6 %) build their y⁺ on all ten tuning cases and
the DrivAer budget case. The binding cases are the small wings (Tyrrell and Zerihan, 30 m/s,
0.25–0.4 m chord): with the first layer at most half the finest surface cell, the largest buildable
y⁺ on them is 24 at a finest surface cell of 0.0010 L (about the shipped `standard` preset), 33 at
0.0014 L, 47 at 0.0020 L and 66 at 0.0028 L (L the longest model extent); Ahmed at 25° allows 27,
38, 54 and 76, and DrivAer 106, 148, 212 and 297. No point finer than 0.0010 L is feasible, and
0.6 % of those between 0.0010 and 0.0014 L. **Decision A:** keep y⁺ ≥ 30 on every case, so the
searched finest surface cell starts at about 0.0014 L (draft range 0.0014–0.0035 L). The
`standard` preset can therefore gain accuracy only from wake, edge and level-depth refinement,
not from finer surface cells; whether that reaches the `standard` budget window on DrivAer is a
Phase 0 check (gap table, §6), and if it cannot, that is reported as a finding about wall-function meshes on
these cases. Alternatives considered and not taken: searching y⁺ as a fraction of the largest
buildable value (fine surfaces allowed, but the wings' first cell falls into the buffer layer on
them), and a near-wall-resolved set-up for the wings only (presets would depend on geometry).
Re-drawn with the narrowed range (same trial seed): 5,314 of 16,384 points (32.4 %) are
feasible; by y⁺ band, 80 % of points with y⁺ 30–47.5, 40 % at 47.5–65, 10 % at 65–82.5 and none
above 82.5, so the draft upper bound of 100 is unreachable on the wings; this informs the y⁺ upper
bound, since set to 80 (§12, item 3, and the y⁺ paragraph above).

**`standard` window check (Phase 0 result, 2026-12-15).** Four points of the draft ranges
(`sensitivity/spaces/standard_window_check.json`) were meshed on the DrivAer half car, set up as
the draft study's budget case, on 64 cores of `cpu-x3850x6-01` (the slower node type, the proposed
reference, §6), with a one-iteration solve; SLURM jobs 338928–338931, all completed.

| Point | Cells | Job wall time | snappyHexMesh: refine and snap / layers | Car faces with layers | checkMesh |
| :--- | ---: | ---: | :--- | ---: | :--- |
| finest, level depth 3 | 23.9 M | 2 h 05 | 45 / 64 min | 69 % | 4 checks failed, max skewness 7.7 |
| finest, level depth 6 | 23.1 M | 1 h 51 | 38 / 59 min | 70 % | 4 failed, max skewness 17.5 |
| middle | 2.2 M | 14 min | 4.5 / 3.7 min | 74 % | 3 failed, max skewness 6.9 |
| coarsest | 1.3 M | 12 min | 3.9 / 2.4 min | 0 % | 4 failed, max skewness 4.2 |

Findings:
- **Decision A does not remove the `standard` window.** At y⁺ ≥ 30 the space spans about 1.3 M to
  24 M half-car cells, so the 10–15 M target lies inside it. The upper end is cut by wall time,
  not by y⁺: the finest corners use about 2 of the 4 hours on meshing and case preparation alone.
  Where the 4 h limit falls in cells needs solve timings (the cost model, §6); a one-iteration run
  does not give them.
- **No prism layers at the coarsest corner** (0 of 77,287 car faces; 3 layers, expansion 1.3, first
  layer 0.65 mm on 16 mm surface cells). Cause: the prism stack is too thin for the surface cell
  (diagnosis and rule below).
- **Shell-refinement iteration limit.** Both finest meshes ran snappyHexMesh's 100 shell-refinement
  iterations, still adding 2–10 cells per iteration at the end; the cell counts are effectively
  final, but the tail costs minutes per run.
- **Mesh quality.** Every case fails 3–4 checkMesh checks (concave cells, small-determinant cells,
  high skewness). The coarse background at level depth 6 gives a maximum skewness of 17.5. Mesh
  quality limits are fixed by best practice (§3.2); whether such cases pass the study's gates is
  settled with the Phase 1 rules.

**Thin prism stacks (diagnosis, 2026-12-15; rule decided by the user, same day).** At the coarsest
point the last prism layer is 1.10 mm on a 16.2 mm surface cell (0.07 of the cell; the whole stack
2.6 mm, 0.16 of it). The face between the last layer and the first ordinary cell then lies close
to one cell centre and far from the other, and fails snappyHexMesh's interpolation-weight check
(`minFaceWeight` 0.05, a fixed quality limit, §3.2): 10,308 faces failed it in the first layering
pass and 21,493 in the second, more than the 18,974 faces still extruded. Each pass removes the
extrusion around failed faces, so coverage fell from 64 % to 25, 9, 4, 1.6 % and to zero within
about ten passes. The other checks (non-orthogonality, determinant, tetrahedral quality) fail at
similar rates in the cases that kept their layers, so the weight check decides it. In the working
DrivAer cases the last layer is 0.17 of the surface cell (69–70 % coverage) and 0.23 (74 %).

The problem is specific to the car: among 4,000 random points feasible for y⁺, the last layer is
below 0.15 of the surface cell on DrivAer in 29 % of them, below 0.10 in 6 % and below 0.07 in
1 %, and never on Ahmed, Tyrrell or Windsor, whose lower Reynolds numbers give thicker first layers
for the same y⁺. The presets are built for cars, so this cannot be left to the budget case alone.

**Rule.** As for y⁺ (feasibility, not clamping), a point is rejected before it runs, and counted,
when on any tuning or budget case its last prism layer (first layer × expansion<sup>n−1</sup>) is
thinner than a fixed fraction r of the finest surface cell. The fraction lies between 0.07 (failed)
and 0.17 (worked). **r is only a pool-rejection threshold (clarified in revision 8): the mesh
generator does not read it and changing r does not change a mesh.** Because point A's own
last-layer/finest-cell ratios are ≈0.59–1.02 on the local geometries (EV ≈0.725), a point-A sweep
cannot probe 0.07–0.17. **r boundary experiment (revised 2026-12-16, revision 8, in Phase 1 step
1):** six candidate points chosen before the runs with `preset_space.py r-candidates` so that their
predicted last-layer/finest-cell ratios on the EV car span 0.07–0.17 on a declared grid **near/beyond
the search ranges** (surface size 0.85–1.45× the search maximum, y⁺ 0.5–1.33× the search minimum,
3–6 layers, expansion 1.0–1.12; other settings point-A-like), each meshed at point A on the EV half car and the two
binding wings (Zerihan datum h0158, Tyrrell h/c 0.112): 6 × 3 = 18 mesh runs, about 100 core-h,
with the bar (coverage ≥ 80 %, thickness built ≥ 50 %, no fatal mesh, ≤ 5 skewed faces per 10,000
wetted faces) applied. Candidates are ordered by their predicted EV-car ratio; r is frozen as the
smallest such ratio at which **all three geometries clear the bar** and the EV-car coverage is within
the EV point-A repeat threshold T<sub>cover,EV</sub> (2 × the step-1 EV coverage spread) **of the EV
point-A anchor coverage** (the top endpoint uses the same reference; there is no “next higher”
comparison); if no candidate below 0.17 clears, the conservative working bound **r = 0.17** is used
and the lack of a lower measured bound is recorded. Per-geometry ratios (which differ across the EV
car and wings) are reported alongside. Loosening `minFaceWeight`
instead was not taken: mesh-quality limits are fixed by best practice (§3.2).

**Initial-design spread (finding, trial pool).** The greedy maximin pick of 64 points from the
trial pool favours the ends of each range: level depth 3/4/5/6 got 25/13/5/21 points, layer counts
3, 11 and 12 got 13, 11 and 14 while 6 got 1. One-dimensional balance matters for the per-setting
effects of RQ2; a criterion that also spreads each projection, such as MaxPro (Joseph, Gul & Ba
2015), replaces it (decided 2026-12-15, §6 Phase 2).

### 3.5 No effect on the converged result (not part of the study)

Write interval and purge, field reconstruction, extra output fields (wall shear stress, y⁺,
vorticity), processor count and decomposition method (scotch), SLURM settings, monitor polling
interval; snappyHexMesh's `maxLocalCells` and `maxLoadUnbalance` (load balancing only),
`mergeTolerance` and `writeFlags`; linear-solver tolerances (no effect once iterative convergence is
shown, §6). **Ignored key (found 2026-12-16):** the generator writes `maxAlignedCells 200000` into
`addLayersControls` (`config.py`, `meshing/writers/snappy.py`), but no OpenFOAM v2606 source file reads
it (checked on the cluster), so it has no effect; it is listed so nobody mistakes it for a setting.
Removing it is a separate generator clean-up (it changes the golden files). Processor count and decomposition are recorded per run because they can change the
snappyHexMesh mesh slightly; their effect is what the repeatability runs (Phase 1 step 6, moved from Phase 0) measure.

## 4. Benchmarks

Three roles. **Tuning** cases are scored by the search. **Test** cases answer RQ3: no setting,
range, rule or decision in this study is based on any run of them before Phase 5, and they are
not meshed in Phase 1. **In-family checks** are extra cases of tuning families; they test
interpolation, not RQ3. The **budget** cases define the cost axis only (measured for every point;
not a gate). **Tuning set frozen (revision 7, before any run):** the 10 built tuning cases; the
Varney DrivAer rear shapes and a new wing family are out of scope for this study (future work).

| Role | Family / group | Cases | Status |
| :--- | :--- | :--- | :--- |
| Tuning | Ahmed body | 0°, 12.5°, 25°, 35° | built |
| Tuning | Single wing in ground effect (Tyrrell 026) | free air (scored on C<sub>L</sub> only), h/c 0.112 | built |
| Tuning | Double-element wing (Zerihan) | datum h/c 0.158 and 0.395, low flap h/c 0.395 | built |
| Tuning | Windsor body | square-back, no wheels | built |
| Tuning, out of scope this study (revision 7) | DrivAer, Varney 2020 (Loughborough, CC BY-NC 4.0) | up to three rear shapes | feasibility not pursued; future study (below) |
| Tuning, out of scope this study (revision 7) | a wing from a source other than the Tyrrell 026 section | — | future study; not counted |
| **Test** | Diffuser body in ground effect (Ruhrmann & Zhang 2003) | diffuser angles chosen from the paper before any run | to build |
| **Test** | Isolated wheel (Fackrell; McManus & Zhang 2006) | rotating wheel on a moving ground | **test-only, decided revision 8; never a tuning case.** To build if data and geometry can be obtained; RapidFOAM's rotating-wheel support to be checked on the case first. **Priority since 2026-12-16** (Phase 0 *Rotating wheels*): the only benchmark that would test a rotating wheel |
| In-family check (previously seen) | Tyrrell h/c 0.224 and 0.448; Windsor with wheels | — | built; used as held-back checks in `search_fast_r2` and `search_standard_r1`, so not untouched |
| Budget (binding) | The team's FSAE EV car, half car; private, frozen by SHA-256, geometry not published | — | built 2026-12-16 (grading check, §6); forces reported, not gated (no tunnel data) |
| Budget (published reference) | OpenFOAM v2606 tutorial `motorBike` (`tutorials/resources/geometry/motorBike.obj.gz`, distributed with OpenFOAM, GPL-3.0) | — | built 2026-12-16 |
| Former budget case (to 2026-12-16) | DrivAer notchback (AutoCFD5), half car | — | replaced (below); its Phase 0 records stand |

**Varney DrivAer feasibility (Phase 0, before it is costed or counted; out of scope this study by revision 7).** The dataset record
(figshare 12881213) states the model is not symmetric in the engine bay or underside, has an open
grille with a porous radiator, detailed wheels and drivetrain, was tested in a closed working
section on a fixed ground without blockage correction, and does not include the DrivAer CAD.
RapidFOAM has no porous-media model. The check settles: where the CAD comes from and whether it
matches the tested configuration, how the radiator is represented (closed grille only if the
dataset has a closed-cooling configuration), and the tunnel geometry for a working-section
domain. If any of these fails, the family is dropped and logged. Without it, the tuning set has
no car; the team's EV car is a budget case only, and its forces are not scored.

**Budget cases changed (decided 2026-12-16, user, before any Phase 1 rule was written).** The
binding budget case is now the team's FSAE EV half car, and OpenFOAM's `motorBike` is a published
cost reference. The AutoCFD5 DrivAer notchback is no longer a budget case. Reasons:
(1) the budget windows exist for the team's own turnaround, so the team's car gives the cost that
matters; (2) the DrivAer workshop STL was already `usable=False` (5,628 self-intersections, max
skewness 15.95, `benchmarks/README.md`), and at point A with `auto_gap` on it diverged twice
(339297, 339302; §6, *§3.2 DrivAer solve check*). A budget case that diverges gives missing or
noisy cost, and the user keeps `auto_gap` on (§3.3). **This change follows a failure of the
user's preferred setting on DrivAer; that is stated here and in §9.** (3) The team's car is not
published (user), so `motorBike`, which ships with every OpenFOAM installation, lets others
reproduce a cost measurement.

- **EV car (cost axis, binding measurement).** Every evaluated point is meshed on it (no solve) for
  its realised cell count; the scalar cost function and the reported cost/wall-time bands are
  defined on it; each front-confirmation candidate gets a full budget run on it. Its STLs stay
  private: the paper and Zenodo carry their SHA-256 hashes and every number measured on them
  (cells, layer coverage, stage times), not the geometry.
- **`motorBike` (published reference, not a gate).** Every evaluated point is also meshed on it
  (no solve), and its cells and mesh times are published. It is solved at the repeatability points
  and for each front-confirmation candidate, as a reproducible cost record and a check of
  `auto_gap` on a geometry with many narrow gaps. It gates nothing and is not part of the cost
  axis (no cost/wall-time band is defined for it).
- **DrivAer notchback (retired as budget case).** Its Phase 0 records (window check, repeatability
  step 0, grading check, §3.2 check) stand as history. The Phase 0 numbers measured on it are
  re-measured on the EV car before Phase 2, inside Phase 1 (order rewritten 2026-12-16): the
  `standard` window check and point B's cell count (14.85 M on DrivAer) in step 10, the repeatability
  runs in step 6, the thin-stack ratio in step 1, and the thin-stack pool filter (all 563 rejections
  were on DrivAer) and the cell-count model from them. Its Phase 5 symmetry run is committed
  (revision 8; geometry on cluster).

**Still to do before Phase 2:** the repeatability design with Ahmed 25° and the EV car as the small
and large cases is rebuilt and frozen in `spaces/repeatability.json` (revision 10: 37 runs, five
distinct core counts, point B surface_size 0.0018); the step-6 runs themselves await the final set;
re-run the thin-stack pool filter on all 12 study geometries with the frozen r from step 1 before
drawing the Phase 2 design.

**Done 2026-12-16 (not yet run on the cluster):** `benchmarks/ev_car` (prepare script accepts only the
frozen file, SHA-256 `f2b1e285…87b2d5`, 111,902 facets, full-width STL run on a half-domain symmetry
cut at x = 0, the STL itself not cut; `EV_assem_openfoam.STL`
and `_v2` are the same file; surfaceCheck/symmetry verified in the smoke test) and `benchmarks/motorbike` (OpenFOAM v2606 `motorBike.obj.gz`, SHA-256
`3e4033d0…08388f`; 331,653 triangles kept, including the 21 `*-shadow` groups, which are reversed
copies of thin sheets; body 230,820 / wheels 45,057 / rider 55,776; 2.04 m long, tyres on z = 0, full
model). The draft study now lists `ev_car` (role `budget`, half car) and `motorbike` (new role
`reference`: run and reported, never a gate) in place of DrivAer, and pins `mesh_params.auto_gap: true`
in `fixed_overrides`. All four `standard_window_check` points generate on both (blockage 0.5 %, `core`
R=8; the depth-4 middle point writes `gapLevel (4 3 5)`, the depth-3/6 points give other levels);
cell counts need the cluster.

**Not added:** DrivAer hp-F (the balance measures the body only, the strut CAD is missing, 9.6 %
blockage uncorrected), further Ahmed angles (same shape again).

**Independence.** The Zerihan main element is the Tyrrell 026 section
(`benchmarks/README.md` §3.4–3.5), so the two wing families are scored separately (single vs double
element) but form **one group** for leave-one-group-out. Tuning groups (frozen, revision 7):
Ahmed, Tyrrell-section wings, Windsor. The two budget/reference geometries (EV, motorBike) are
not scored tuning families. Varney DrivAer and a new wing are future work.

**Symmetry check (Phase 0).** Each body geometry is mirrored across its centre plane and the
distance between the two sides measured; the result decides half or full model (§3.3).

**Experimental uncertainty.** Each benchmark record gains: the source's stated measurement
uncertainty (for example Zerihan, thesis Appendix C), the read-off uncertainty where values come
from a plot, and the scatter between independent measurements where two exist (Ahmed vs Meile at
25° and 35°). Where a source gives none, that is stated.

*Implemented 2026-12-17 (revision 10):* every benchmark `reference.json` now has a structured
`uncertainty` block (per `cd`/`cl`: `source_stated`, `read_off`, `repeatability`,
`inter_source_scatter`, `note`) and `conditions.turbulence_intensity` with
`conditions.turbulence_intensity_source` for all 18 benchmark records; where the source states
no uncertainty, the field is null with the reason recorded. Values are transcribed from the
existing benchmark notes/sources (e.g. Zerihan thesis Appendix C, Ahmed/Meile scatter, plot
read-offs) without inventing new numbers.

## 5. Score and constraints

**Primary score** (as in the earlier searches): case error = wings ⅔ |C<sub>L</sub> error| +
⅓ |C<sub>D</sub> error|, bodies |C<sub>D</sub> error|, the free-air Tyrrell case |C<sub>L</sub>
error| only; score = mean over families, with a cap on the worst family (value frozen with the
Phase 2 rules). Errors are in **points of the reference**: each coefficient error is
100 × |S − D| / |D| (relative percent; the README convention), and a trend increment error is
100 × |(S₂ − S₁) − (D₂ − D₁)| / |D₂ − D₁| over a declared pair; a pair whose reference increment is
below a frozen floor is reported as an absolute point difference and excluded from the trend score.

**Trend score** (new, because `fast` promises trends and ranking): the error in increments
within a family, frozen with the Phase 2 rules: Ahmed ΔC<sub>D</sub> between slant angles,
Tyrrell ΔC<sub>L</sub> between heights and Zerihan ΔC<sub>L</sub> between heights and flap
settings (Varney rear shapes are out of scope, revision 7).

**Search error** (the error the search minimises and every preset is chosen on): primary score +
w × trend score, with w frozen before Phase 2. One definition for every preset keeps the search
objective and the selection criterion the same (audit 2, C3); the primary and trend scores are
also reported separately. The `c09`/legacy baseline runs (`1735`) are Phase 5 reporting only and
do not enter the Phase 3 front or the owner's end-of-study preset decision; the shipped presets
change only when the owner records a new decision from the front (revision 10).

**Weighting robustness (added 2026-12-16, user; no extra runs).** The weights above (⅔ C<sub>L</sub> /
⅓ C<sub>D</sub> on the wings, the mean over families, the worst-family cap, w) are project choices
(P), and the front is ranked by them, so an equally defensible weighting could rank points
differently. Before Phase 2, **two or three alternative weightings are declared** alongside the primary one
(for example: equal C<sub>L</sub>/C<sub>D</sub> weights on the wings; no worst-family cap; w halved
and doubled). They never choose anything by themselves. After Phase 3 every reported front point and
confirmation candidate is re-scored under each, and the write-up reports whether the chosen preset(s)
would change, and to what. If they would, the paper says so plainly: the choice then rests on the
declared weighting, not on the data alone.

**Gates:** no fatal mesh issue, not diverged, forces present, iteratively converged (§6), cell
cap not reached. Cost/wall-time bands are **not** gates; they are read on the reported front at the
end (§6 Phases 2–3).

**Non-converged runs.** A run that reaches its iteration cap passes only if its iterative
uncertainty is within the looser cap limit τ<sub>cap</sub> of the convergence rule (§6); that
uncertainty then enters its result. Otherwise it fails the gate. One rule covers every case, so
no benchmark needs to be listed in advance as known to oscillate (in earlier Ahmed 35° runs drag
settled within 0.5 % but lift swung about ±8 %, `benchmarks/README.md` §6).

## 6. Design

**Phase 0: code, preparation and literature (no search runs).**

- Search tooling: continuous, integer and categorical settings; non-dimensional sizes; the
  feasibility rejection; the per-run force-convergence criterion; Sobol design and Bayesian optimisation
  (BoTorch, §6 Phase 3, in an Apptainer container; development-only, never a dependency of the
  RapidFOAM package); fixed seeds for every random
  step; explicit §3.2 overrides with a check of the generated dictionaries; scripts that rebuild
  every table and figure from raw results.
- Benchmarks: build the new test benchmarks (diffuser, isolated wheel — test-only; see §4
  contingency if they cannot be built), symmetry check, experimental uncertainty records, y⁺ upper
  bound; EV budget geometry frozen and `motorBike` built 2026-12-16 (§4). Varney DrivAer feasibility
  is out of scope for this study (revision 7).
- **Rotating wheels (added 2026-12-16, user; priority).** The team runs a moving ground, and an FSAE
  car's open wheels carry a large share of its drag, yet no benchmark in the study has a rotating
  wheel: Ahmed, Windsor and the wings have none or a fixed floor, `windsor_squareback_ww` sets
  `"rotating": false` on both wheels (as its experiment), and the EV car is one STL solid, so its
  wheels cannot rotate without splitting the geometry. RapidFOAM has an opt-in `wheels` section
  (`core/wheels.py`, `casegen/wheels.py`: `rotatingWallVelocity` with ω = U / r, tyre contact plinths,
  `tests/test_wheels.py`), tested only in generation. Tasks, in order: (1) run one rotating-wheel case
  end to end on the cluster (mesh, solve, forces on the wheel patch, the wall velocity checked in the
  solved field), on the isolated-wheel geometry if obtained (§4, Fackrell; McManus & Zhang 2006),
  else a stand-in; (2) if it works, building the isolated-wheel case moves from "if data can be
  obtained" to a Phase 0 priority; (3) the EV car **stays one solid** with static wheels (decided 2026-12-16, user): the frozen
  file and hash do not change, and the budget case measures cost, which rotating wheels would barely
  move; rotating-wheel accuracy is left to the isolated wheel, and the static EV wheels are a stated
  limit (§9). **Isolated wheel role decided revision 8: test-only, never a tuning case**; it
  cannot change the frozen 10-case tuning set. **Test-case contingency:** RQ3 is answered on whatever
  test cases are built (diffuser and/or isolated wheel); if none can be built, RQ3 is reported as
  not answered and no tuning or held-back case is substituted for it.
- **`max_surface_level` cap (added 2026-12-16).** The generator caps the `auto_gap` level (and the
  feature-based `auto_size` levels, off in the study) at an absolute `max_surface_level` taken from the
  preset (6 / 7 / 8; 7 at the benchmarks' `standard` fidelity), which does not follow the searched level depth (the same kind of
  problem §3.3 fixes for the shells). Check with `preset_space.py` whether any point of the search
  space reaches the cap on any benchmark; if one does, the cap is raised or made relative for the study
  before Phase 2, as a declared change. No cluster runs needed. **Checked 2026-12-16 with
  `preset_space.py cap-check`:** depths 3–6 request `auto_gap` levels 4–7 at the `standard`-fidelity
  cap 7; depth 6 reaches the cap exactly (`l1 + 1 = 7`) and no point is clipped, so no change is
  needed (`auto_size` stays off).
- **Benchmark assumptions (added 2026-12-16, user; the list and the bracketing values here, the
  runs in Phase 1 step 10 (a), on the final settings).** List, for every tuning
  benchmark, each set-up value its source does not fix (from each `reference.json`; for example the
  Tyrrell endplate's lower edge assumed 2 mm below the wing's lowest point and the chord centred on
  the 250 mm endplate, Figure 1a being a sketch; the Windsor details assumed from the dataset's
  description). The search minimises the error against these set-ups, so a wrong assumption pulls the
  presets towards it. Each assumption that could plausibly move a scored force (the Tyrrell endplate
  gap first) is solved at point A at two values bracketing the plausible range, declared before the
  runs (Phase 1 step 10 (a)), and the spread is **added to that benchmark's experimental uncertainty**. Reported, never
  tuned: the assumed value stays.
- Literature review (§1) and the two unread guidelines (ERCOFTAC, SAE J2966).
- **Repeatability measurement** (**moved to Phase 1 step 6 on 2026-12-16**, so that it runs on the
  final mesh set; designed here, and its records below stand as history): two combinations × three repeats on a
  small and a large benchmark, varying the processor count and decomposition, to measure
  run-to-run noise in forces, cells and wall time. The noise sets the lower bound of the
  Gaussian-process noise and the tie band. The repeats run on both CPU node types, which gives
  the speed factor that converts slower-node wall times to the reference node (§6). The same runs, with the c09-era budget runs
  (`search_fast_r2.md`), fit the frozen cost function (below) and test whether each budget window
  is feasible (§12).

  **Design (DRAFT 2026-12-15, revised the same day; not approved; `sensitivity/spaces/repeatability.json`).**
  - *Points.* **A** = the window check's `middle` point (measured: 2.2 M DrivAer cells, 74 % layer
    coverage), the `fast`-size point. **B** (historical; point B was re-picked to `surface_size` 0.0018 in revision 9) = a new `standard`-size point: surface 0.0016 L,
    depth 4, edge +1, wake 0 at 2.5 L, ground gap 0, y⁺ 30, 10 layers at 1.1,
    `linearUpwind` (A uses `limitedLinear 1`, so both schemes are measured). B's DrivAer
    cell count is **not measured**: about 10–16 M by interpolating the window check, so a
    mesh-only DrivAer run of B comes first (step 0) and B is re-picked if it falls outside
    8–18 M. **Step 0 done (2026-12-15, jobs 339085 and 339086, 48 cores on
    `cpu-x3850x6-01`, cases built from the uncommitted `repeats`/design files with the §3.2
    fixed values; two earlier submissions, 339082–339083, failed in 3 s because the scratch
    copy lacked `configs/config.json` and so the module loads):** B 14.85 M cells (inside
    8–18 M and the 10–15 M target), layers on 80.5 % of wall faces, 5 checkMesh checks failed
    (max skewness 17.8), stage clock 41.5 min from job start to solver end (mesh 35.6 min);
    A 2.22 M cells (unchanged from the window check's 2.2 M under RapidFOAM's own values),
    81.5 % layers, 3 checks failed (max skewness 7.8), 12.9 min. B is kept. Both points pass the space limits, y⁺ and the thin-stack rule on both cases
    (last layer / finest cell: A 0.89 Ahmed, 0.23 DrivAer; B 0.81, 0.21).
  - *Cases.* Small: Ahmed 25° (known reference, converges). Large: the DrivAer half car (the
    budget case). Both set up exactly as the draft study's cases, with the §3.2 fixed values.
  - *Runs.* Every run uses the same STL, settings and binary; what changes is the core count
    (and so the scotch decomposition and snappyHexMesh's parallel mesh) and the node.
    **Revised 2026-12-15 (user, before any repeat run):** other users' long jobs hold part of
    both nodes (a 14-day 32-core job on `cpu-x3850x6-01`; `cpu-sr850-01` full), so a whole node
    may not come free until about 2026-12-29. Only wall time needs a whole node; forces, cells
    and force histories do not. So the runs split by purpose:
    - Batch 1, *shared* (10 runs, `slurm.exclusive` off, pinned to `cpu-x3850x6-01`, at core
      counts that fit its 48 free cores): Ahmed A and B at 16, 32 and 48 cores; DrivAer A and
      B at 32 and 48. These give the noise, the cell and layer spread and the histories. Their
      wall times are recorded but marked shared and **not used for cost**.
    - Batch 2, *whole node* (4 runs, `slurm.exclusive` on): DrivAer A at 32 and B at 64 cores
      on both node types. These give the cost fit at 32 and 64 cores, the speed factor (two
      matched pairs) and a third DrivAer repeat. They wait for whole nodes.
    Every run of B gets at least 96 GB (B meshed inside a 96 GB limit in step 0), so the
    16- and 32-core runs of B ask for more memory per core (`mem_per_cpu`).
    **Batch 1 submitted 2026-12-15 (user go-ahead), built at `a3abab3` in
    `/work/project/escience/tadtapongc/RapidFOAM-cases/repeatability` (linked into the
    checkout's `cases/`):** jobs 339101–339103 (Ahmed A, 16/32/48 cores), 339104–339105
    (DrivAer A, 32/48), 339106–339107 (DrivAer B, 48/32), 339108–339110 (Ahmed B, 48/32/16).
    At submission another user's higher-priority 64-core job was waiting for the same node
    (expected start 2026-12-29), so batch 1 runs in the gaps before it (backfill).
    **Results so far (2026-12-15):** 339101 (Ahmed A, 16 cores) and 339102 (Ahmed A, 32 cores)
    completed. **339104 (DrivAer A, 32 cores) diverged** at iteration 122 of 4,000: same mesh as
    step 0's A (2.22 M cells, layers on 82 % of wall faces, 3 checkMesh failures, max skewness 7.8);
    k grew from about iteration 100 (max 3 × 10⁶), the worst values on `drivaer_wheels` (wall
    shear about 10⁶, y⁺ up to 1.9 × 10⁵ near (0.27, 0.69, −0.17)); the divergence guard stopped
    it cleanly with fields written (downforce 4.6 × 10⁴ N against a median of 771 N). It is the
    first full solve of A on DrivAer (the window check ran one iteration). Kept as a diverged run,
    not resubmitted or tuned; 339105 (the same point at 48 cores) shows whether it depends on the
    decomposition.
    Batch 1 was built before the domain rule and grading (§3.2, decided after its submission):
    its domains block 3.5 % (Ahmed) and 3.0 % (DrivAer). Its noise and force histories stand for
    that domain. **Open:** batch 2 either keeps batch 1's domain (built from `a3abab3`, so its
    DrivAer runs stay repeats; the cost fit is per cell-iteration and carries over) or uses the
    new one (its runs then measure the study's real cost but are no longer repeats).
  - *Timing.* Wall time comes from the stage clock. Only batch 2's times enter the cost fit
    and the speed factor; batch 1's are reported as shared-node times.
  - *Solve.* A fixed 4,000 iterations with no early stop (monitor `min_iters` above the end
    time; the divergence guard stays on), so every repeat has a full force history for
    replaying candidate stop rules. Fields are kept (`reconstruct: latest`).
  - *What is measured.* Per combination and case: the spread of C<sub>D</sub>, C<sub>L</sub>
    (mean of the last 1,000 iterations), cells and layer coverage across the repeats (the GP
    noise floor and tie band); wall time by stage against core count and node (the cost fit
    at 32 and 64 cores and the speed factor); the convergence-rule numbers B, K, τ,
    τ<sub>cap</sub> and the iteration cap from the histories. Fixed now, before any run: the
    forces are compared only within a point (never to experiment), and every run is kept,
    including a failed or diverged one, which is reported as such.
  - *Cost (estimate).* From the measured 14.6 core-µs per cell-iteration on the reference node
    (c09, Ahmed 25°, 4,000 iterations, 16 cores), assumed 1.0–1.5× on the other node and
    slower again on a shared node, with Ahmed cells about 0.7× DrivAer's (B: about 10 M on
    Ahmed, 14.85 M measured on DrivAer): batch 1 about 1,300–2,000 core-hours, batch 2 about
    600–950 used (about 1,000–1,500 allocated, whole nodes). Calendar: batch 1 about 2–4 days
    (at most 48 cores free at once); batch 2 when the nodes are free.
- **Grading check** (asked 2026-12-15 by the user, before the grading setting is used): does
  the graded background (§3.2, ratio 3) give as good a mesh and the same answer as a uniform
  background in the same 0.5 % domain? Point A, the study's case set-up, 48 cores, shared node,
  built from the uncommitted working tree in
  `/work/project/escience/tadtapongc/RapidFOAM-cases/grading_check`.
  - *Runs.* Ahmed 25°: graded and uniform, 4,000 iterations each with no early stop (as the
    repeats). DrivAer half car: graded and uniform, mesh only. The old-domain reference is batch 1's
    Ahmed A at 48 cores (`repeat_A_ahmed_25deg_x3850x6_48c`, 3.5 % blockage, uniform).
  - *Pass rules, fixed before any run.* Mesh (each case, graded against uniform): no checkMesh
    check fails on the graded mesh that passes on the uniform one; the graded mesh's maximum
    non-orthogonality is at most 2° above the uniform one's and its maximum skewness at most 10 %
    above; layer coverage within 2 percentage points; the graded background cell count within
    2 % of the dry run's (Ahmed 50×52×455, DrivAer 455×49×50). Result (Ahmed, mean of the last
    1,000 iterations): |ΔC<sub>D</sub>| ≤ 1 % of the uniform C<sub>D</sub> and |ΔC<sub>L</sub>| ≤
    0.01, or within the spread of batch 1's three Ahmed A repeats if that is larger; neither run
    diverges; the graded run's force fluctuation (standard deviation over the last 1,000
    iterations) at most twice the uniform run's. A failure of any rule is reported as a failure,
    and grading is then reconsidered before batch 2 or Phase 1 uses it.
  - *Submitted 2026-12-15 (user go-ahead):* jobs 339112 (Ahmed graded), 339113 (Ahmed uniform),
    339114 (DrivAer graded, mesh only), 339115 (DrivAer uniform, mesh only); linked into the
    checkout's `cases/`. Background blocks as built: Ahmed 50×52×455 graded, 90×94×455 uniform;
    DrivAer 455×49×50 graded, 455×90×92 uniform.
  - *Third variant, added 2026-12-15 (user) after the first four were queued and before any
    ran:* `grading: "core"` (uniform cubic cells over everything refined plus 4 base cells,
    graded outward on all three axes, ratio 3). Today's `"auto"` grades from the ground and
    symmetry planes, so the background cells at the body are already 11–21 % stretched (side,
    roof) and snappy's refined cells keep that shape; best practice (OpenFOAM, Altair, Star-CCM+)
    keeps them cubic. Same cases, same pass rules (each graded variant against the uniform one);
    the study's fixed grading is chosen from the result: the cheaper variant if both pass, `core`
    if only it passes, no grading (level depth alone sets the far field) if neither does.
    Submitted 2026-12-15: jobs 339121 (Ahmed, core) and 339122 (DrivAer, core, mesh only);
    background blocks as built: Ahmed 56×61×318 (1.09 M), DrivAer 318×56×59 (1.05 M).
  - *Deviation, 2026-12-15 (user), before any grading-check run started:* the six jobs waited
    behind batch 1 (higher priority) and could not start at 48 cores (44 free on the node); the
    scheduler's first estimate was 2026-12-23. Cancelled (339112–339115, 339121, 339122) and
    resubmitted unchanged except for **32 cores** (`decomposeParDict`, `--ntasks`, `n_procs`),
    **3 GB per core** (96 GB, as before) and walltime ×1.5: jobs 339236 (DrivAer graded),
    339237 (DrivAer uniform), 339238 (DrivAer core), 339239 (Ahmed graded), 339240 (Ahmed
    uniform), 339241 (Ahmed core). All variants moved together, so the graded-against-uniform
    comparison and its rules are unchanged; wall times are again indicative only. Batch 1's
    pending jobs (339103, 339105–339110) are held (`scontrol hold`) so the grading check runs
    first; released by `scontrol release` afterwards.
    *Second change, same evening (user), still before any run:* the 32-core jobs were again
    estimated to start 2026-12-23 (both nodes nearly full), so the three DrivAer mesh-only jobs
    moved to **16 cores, 6 GB per core** (96 GB, as before), walltime 8 h: 339242 (graded),
    339243 (uniform), 339244 (core), replacing 339236–339238. 339242 started at once on
    `cpu-sr850-01`; the other two were estimated for 2026-12-16. The three DrivAer variants share
    the core count, so their comparison is unchanged; the Ahmed runs (339239–339241) stay at
    32 cores. Different nodes or core counts between the DrivAer runs and the Ahmed runs do not
    enter any rule (each rule compares variants of one case).
  - *Extra runs on the team's EV car, added 2026-12-15 (user) after the DrivAer mesh results were
    seen, informative only (not judged; they change no rule or decision):* the three backgrounds
    meshed on `EV_assem_openfoam.STL` (half car, 16.67 m/s, moving ground) as a scratch benchmark
    set up like the study's DrivAer case (point A, mesh only, 16 cores, 6 GB per core, 4 h),
    built by `grading_check/build_gradechk_ev.py` from commit 38dff94. Background blocks as built:
    graded 51×54×455, uniform 94×98×455, core 59×64×318, domain at 0.5 % blockage. Jobs 339245
    (graded), 339246 (uniform), 339247 (core). Added as informative only; they then informed the
    grading decision below (stated there), not the pass rules.
  - *DrivAer mesh results (jobs 339242–339244, all completed; judged by the rules above).*

    | | Uniform | Graded (auto) | Core |
    |---|---|---|---|
    | Background cells (dry run) | 3,767,400 | 1,114,750 (455×49×50, exact) | 1,050,672 (318×56×59, exact) |
    | Final cells | 5,656,777 | 2,662,191 | 2,885,913 |
    | Failed checkMesh checks | 3 (skewness, small determinant, concave cells) | the same 3 | the same 3 **and** face interpolation weight: 3 faces < 0.05 (min 0.0193; uniform 0.05001, graded 0.05001) |
    | Max non-orthogonality | 64.98° | 64.99° | 64.99° |
    | Max skewness | 10.57 | 9.19 | 9.72 |
    | First-layer coverage (body) | 80.65 % | 81.06 % | 82.40 % |
    | Wetted body faces | 197,226 | 170,169 (−13.7 %) | 185,898 (−5.7 %) |
    | Meshing (shared node, 16 cores, indicative) | 27 min | 13 min | 15 min |

    **Graded passes every mesh rule. Core fails one:** a checkMesh check (face interpolation weight)
    fails on it that passes on the uniform mesh, by 3 faces of about 9 million. snappyHexMesh's own
    limit (`minFaceWeight` 0.02) accepted the mesh; where the faces are was not found (the set is not
    kept in the case). Reported as a failure, as the rules require.
  - *EV car mesh results (jobs 339245–339247, completed; informative, not judged).*

    | | Uniform | Graded (auto) | Core |
    |---|---|---|---|
    | Background / final cells | 4,191,460 / 6,014,551 | 1,253,070 / 2,786,575 | 1,200,768 / 2,993,925 |
    | Failed checkMesh checks | 3 | 4: interpolation weight, 1 face (min 0.0365) | 3, as uniform (min weight 0.05005) |
    | Max non-orthogonality | 65.00° | 64.99° | 64.98° |
    | Max skewness | 4.48 | 4.35 | 6.40 (above uniform + 10 %) |
    | First-layer coverage (body) | 88.12 % | 87.04 % | 88.20 % |
    | Wetted body faces | 126,704 | 118,605 (−6.4 %) | 125,655 (−0.8 %) |
    | Meshing job (indicative) | 21 min | 14 min | 13 min |

    Under the DrivAer rules each graded variant would fail one single-face rule here: graded the
    interpolation-weight check, core the skewness limit.
  - *Decision, 2026-12-15 22:30 (user), after the DrivAer and EV mesh results and before any Ahmed
    force comparison (Ahmed graded 339239 had finished; its forces were not looked at):* **the
    study's fixed grading is `core`, chosen on engineering judgement, not as a test result.** By the
    rules as fixed, core failed (DrivAer interpolation weight) and would be out. Reasons for the
    judgement: (1) core keeps the background cubic over everything refined, the practice of the
    OpenFOAM, Altair and Star-CCM+ guidance, while auto leaves the cells at the body 11–21 %
    stretched; (2) on both cars core keeps the wetted surface resolution near the uniform mesh's
    (−5.7 % DrivAer, −0.8 % EV) where auto loses more (−13.7 %, −6.4 %), with layer coverage equal
    to or above uniform; (3) the failed check is 3 faces, accepted by snappy's own limit, and the
    single-face failures moved between variants on the EV car, so they did not separate the two
    gradings; (4) core costs about 8 % more cells than auto (2.89 M against 2.66 M on DrivAer),
    half the uniform mesh. The decision rule's cost tie-break ("the cheaper variant if both pass")
    is set aside with it. *What the Ahmed runs still decide:* core against uniform under the
    result rules above (|ΔC<sub>D</sub>| ≤ 1 % of the uniform C<sub>D</sub> and |ΔC<sub>L</sub>| ≤ 0.01,
    or batch 1's Ahmed A spread if larger; no divergence; force fluctuation at most twice uniform's).
    If core fails any of them, the decision falls back to the rules as written: auto if it passes
    them, otherwise no grading. Graded against uniform is still evaluated and reported.
  - *Wing check, added 2026-12-15 (user), before any Ahmed force comparison and before submitting:*
    `tyrrell026_ground_h0112` (half wing + endplate, moving ground, explicit tunnel domain), Point A,
    `core` against `uniform`, 4,000 iterations with no early stop, 16 cores, 3 GB per core, 8 h
    walltime, shared node, built by `grading_check/build_gradechk_tyrrell.py` from commit `7b7f491`
    (`gradechk_A_tyrrell026_ground_h0112_core` and `gradechk_A_tyrrell026_ground_h0112_uniform`;
    submitted 2026-12-15 as jobs 339250 and 339251).
    Why added: wings are 5 of the 10 tuning cases and are scored primarily on downforce (C<sub>L</sub>),
    where circulation extends upstream and above the wing into the region `core` grades on all three
    axes. Background blocks as built (`base_cell_size` 0.0389 m): `core` 40×25×89 (89,000 cells,
    −65 %; uniform core 27×9×42 incl. 4 padding cells), `uniform` 51×39×128 (254,592 cells).
    *Pass rules, fixed before submission:* Mesh (core against uniform): no checkMesh check fails on
    `core` that passes on `uniform`; max non-orthogonality at most 2° above uniform's and max
    skewness at most 10 % above; layer coverage within 2 percentage points; background cell count
    within 2 % of dry run (40×25×89). Result (wing + endplate, mean of the last 1,000 iterations):
    |ΔC<sub>L</sub>| ≤ 1 % of uniform C<sub>L</sub> and |ΔC<sub>D</sub>| ≤ 1 % of uniform
    C<sub>D</sub>; neither run diverges; `core`'s force fluctuation (standard deviation over the last
    1,000 iterations) at most twice uniform's. If `core` fails any result rule here, `core` is
    reconsidered before Phase 1 (fall back to testing `auto` on the wing or no grading); any mesh
    failure is reported verbatim alongside the result.
  - *Wing check results (2026-12-15/16, `cpu-sr850-01`, 16 cores).* Under the original §3.2 settings
    (`layers.nRelaxIter 3`, `nLayerIter 50`), `uniform` (339251) **failed `checkMesh`** in 1 min 58 s
    with **9 negative-volume cells** (66 illegal faces at layer iteration 32, `Removed extrusion at 0 faces`,
    max non-orthogonality 179.4°, max skewness 31.9; stopped before `simpleFoam`, kept intact on disk).
    Cause: at `displacementMedialAxis` iteration 3, `nRelaxIter 3` (a `D (weak)` single-layer tutorial value,
    §3.2) dropped displacement scaling abruptly to 0, inverting internal cells that snappy could not undo.
    `core` (339250) cleared on iteration 49 of `nLayerIter 50` and solved cleanly.
    *Deviation (2026-12-16, user):* to obtain a paired wing comparison without changing the failed `339251`
    case, `uniform` was retried in a new folder with `layers.nRelaxIter 15` (`gradechk_A_tyrrell026_ground_h0112_uniform_r15`,
    job 339253), followed by a matched `core` run at `layers.nRelaxIter 15` (`gradechk_A_tyrrell026_ground_h0112_core_r15`,
    job 339258; all other §3.2 values, including `nLayerIter 50`, unchanged).

    | | `core` (`339250`, `nRelax 3`) | `uniform` (`339251`, `nRelax 3`) | `core_r15` (`339258`, `nRelax 15`) | `uniform_r15` (`339253`, `nRelax 15`) |
    |---|---|---|---|---|
    | Background / final cells | 89,000 / 455,582 | 254,592 / 610,344 | 89,000 / 510,611 | 254,592 / 654,414 |
    | Snappy layering pass | 0 illegal (iter 49/50) | 66 illegal (stalled iter 32) | 2 illegal (hit `nLayerIter 50`) | 0 illegal (iter 19/50) |
    | Failed `checkMesh` checks | 2 (`usable: true`) | 10 (9 neg-vol; stopped) | 3 (2 face tets; `usable: false`) | 2 (`usable: true`) |
    | Max non-orthogonality / skewness | 64.99° / 1.79 | 179.4° / 31.9 | 78.30° / 2.03 | 65.00° / 2.77 |
    | First-layer coverage (snappy) | 86.26 % (wing 83.2 %) | 81.86 % (aborted) | 96.59 % (wing 97.7 %) | 91.22 % (wing 89.5 %) |
    | C<sub>L</sub> (last 1,000 its; std) | 1.2949 (0.00110) | — | 1.1540 (0.00014) | 1.1088 (0.00031) |
    | C<sub>D</sub> (last 1,000 its; std) | 0.08402 (0.000072) | — | 0.07694 (0.000047) | 0.07602 (0.000050) |
    | Area-weighted mean y⁺ / buffer (5–30) | 55.0 / 22.7 % | — | 38.6 / 39.6 % | 50.5 / 32.8 % |
    | Job wall time (16c, indicative) | 38 min 45 s | 1 min 58 s (failed) | 45 min 15 s | 57 min 54 s |

    **Verdict (`core_r15` vs `uniform_r15`): FAIL** on both mesh rules (`core_r15` hit `nLayerIter 50`
    leaving 2 illegal faces, 2 face-tet errors, max non-orthogonality +13.3° above uniform, and layer
    coverage +5.37 pp outside ±2 pp) and result rules (|ΔC<sub>L</sub>| = +4.07 % > 1 %, |ΔC<sub>D</sub>| =
    +1.22 % > 1 %; force std ratios passed at 0.46× and 0.95×). Note two separate findings: (1) both §3.2
    `D (weak)` tutorial layer caps (`nRelaxIter 3`, `nLayerIter 50`) proved too weak on multi-layer wing
    stacks (`nRelaxIter 3 → 15` alone shifted `core` C<sub>L</sub> by −10.9 %, 1.2949 → 1.1540, and broke
    `339251`; `nLayerIter 50` stopped `339258` 2 faces short of clean) — flagged for Phase 1; (2) on this
    compact explicit-tunnel domain, `uniform` adds only ~144 k cells over `core` while `core` shifts the
    vertical background spacing inside the 23 mm ground gap (38.93 mm vs 38.46 mm). Final grading decision
    waits for the Ahmed runs (339240, 339241), including the option of applying `core` only on open-road
    0.5 % blockage domains and keeping compact explicit-tunnel benchmarks uniform.
  - *Exploratory high-ratio addition (`core`, `grading_ratio: 8`), added 2026-12-16 (user) while Ahmed
    uniform (`339240`) was still running:* at ratio 3, per-cell growth on 0.5 % domains is only
    $\beta \approx 1.03$; raising the far/near ratio to 8 keeps $\beta \le 1.11$ (and far-field aspect
    ratio ≤ 8:1) while cutting 90 % of background cells. Built and submitted on 16 cores (6 GB/core,
    `cpu-sr850-01`, `gradechk_A_drivaer_notchback_core_r8` job `339259` mesh-only on the newly
    converted binary DrivAer STLs, and `gradechk_A_ahmed_25deg_core_r8` job `339260`, 4,000 iters).
    DrivAer `core R=8` (`339259`) finished in 11.0 min meshing (15 min 08 s total): background
    `241×37×41` = 365,597 cells (−90 % vs uniform), **2,199,819 final cells** (−61 % vs uniform,
    −24 % vs `core R=3`), **identical body mesh to `core R=3`** (max non-orthogonality 64.99°, max
    skewness `9.7233023` to 7 digits, same 3 faces < 0.05 weight min `0.01930`, body coverage 82.44 %
    on 185,800 wetted faces).
  - *Ahmed 25° results (jobs `339239–339241`, `339260`, all completed on `cpu-sr850-01`, mean of last
    1,000 of 4,000 iterations).* Reference: Meile et al. (2011) body-only C<sub>D</sub> = 0.299
    (Ahmed 1984: 0.285), C<sub>L</sub> = −0.345 (downforce sign). Batch 1's two completed old-domain
    (3.5 % blockage) Ahmed A repeats gave body C<sub>D</sub> 0.30261 / 0.31617 and C<sub>L</sub>
    −0.40540 / −0.38122 (2-repeat spread: 4.4 % C<sub>D</sub>, 0.0242 C<sub>L</sub>; `rep_48c`
    `339103` never ran). Moving from 3.5 % to 0.5 % blockage shifted uniform body C<sub>D</sub> from
    0.3026 to 0.2862 (−5.4 %).

    | | `uniform` (`339240`, 32c) | `graded / auto` (`339239`, 32c) | `core R=3` (`339241`, 32c) | `core R=8` (`339260`, 16c, expl.) |
    |---|---|---|---|---|
    | Background / final cells | 3.85 M / 4,817,581 | 1.18 M / 2,005,071 (−58 %) | 1.09 M / 2,067,230 (−57 %) | 0.37 M / 1,356,150 (−72 %) |
    | Wall time / core-hours | 5 h 10 m / 165 core-h | 2 h 03 m / 65 core-h | 2 h 14 m / 71 core-h | 2 h 15 m / 36 core-h |
    | Snappy layering pass | 11 illegal faces | 0 illegal | 0 illegal | 0 illegal |
    | Failed `checkMesh` checks | 3 (9 face tets) | 2 (0 face tets) | 2 (0 face tets) | 2 (0 face tets) |
    | Max non-ortho / skewness | 81.35° / 2.73 | 64.89° / 1.97 | 64.99° / 1.75 | 64.97° / 1.75 |
    | Body first-layer coverage / faces | 97.19 % / 42,742 | 97.25 % / 40,909 | 94.62 % / 45,071 | 94.54 % / 45,071 |
    | Body C<sub>D</sub> (vs uniform) | 0.28616 | 0.28938 (+1.12 %) | 0.28828 (+0.74 %) | 0.28939 (+1.13 %; +0.39 % vs R=3) |
    | Total C<sub>D</sub> (vs uniform) | 0.31184 | 0.31472 (+0.92 %) | 0.31372 (+0.60 %) | 0.31463 (+0.90 %; +0.29 % vs R=3) |
    | Body C<sub>L</sub> (vs uniform) | −0.38601 | −0.37557 (+0.0104) | −0.44297 (−0.0570) | −0.45105 (−0.0650; −0.0081 vs R=3) |
    | Front C<sub>L</sub>(f) / Rear C<sub>L</sub>(r) | −0.1084 / −0.2765 | −0.0915 / −0.2828 | −0.1137 / −0.3282 | −0.1160 / −0.3340 |
    | Body C<sub>D</sub> std / C<sub>L</sub> std | 0.00121 / 0.00616 | 0.00115 / 0.00615 (1.0×) | 0.00107 / 0.00477 (0.8×) | 0.00121 / 0.00590 (1.0×) |

    **Strict rule verdicts against `uniform` (`339240`):** `graded` (`auto`, R=3) **passes** every
    mesh rule (cleaner than `uniform`, which left 11 illegal faces, 9 face-tet errors and 81.35°
    non-orthogonality) and sits hairline above the raw 1 % / 0.01 force thresholds on body forces
    (+1.12 % C<sub>D</sub>, +0.0104 C<sub>L</sub>; total C<sub>D</sub> +0.92 %) while inside Batch 1's
    2-repeat Ahmed A spread (4.4 % C<sub>D</sub>, 0.0242 C<sub>L</sub>). **`core` (R=3) fails** layer
    coverage (−2.58 pp against ±2 pp; all other mesh checks beat `uniform`) and **fails** |ΔC<sub>L</sub>|
    (−0.0570, outside both 0.01 and 0.0242; |ΔC<sub>D</sub>| passed at +0.74 %).
    *Diagnosis:* comparing `core R=3` against `core R=8` isolates the outer grading effect cleanly:
    tripling far-field cell size (−711 k cells) kept the exact same 45,071 body faces and 1.75
    skewness and shifted body forces by only +0.39 % C<sub>D</sub> and −0.0081 C<sub>L</sub>. All of
    `core`'s −0.057 C<sub>L</sub> shift vs `uniform` lies in rear lift C<sub>L</sub>(r) (−0.2765 to
    −0.3282) on the critical 25° slant (front lift C<sub>L</sub>(f) matched `uniform` closer on `core`,
    −0.005, than on `auto`, +0.017), caused by `core`'s Z-core grid-phase alignment (45,071 vs 42,742
    body faces; `uniform` and `auto` share the 455-cell Z grid) against a `uniform` mesh that itself
    failed snappy layering with 11 illegal faces and 9 face-tet errors.
  - *Final grading decision, 2026-12-16 (user — declared engineering decision, departing from the
    strict fallback rule above):* **use `grading: "core"` with `grading_ratio: 8` on open-road
    0.5 %-blockage domains (Ahmed ×4, DrivAer) and `grading: "off"` (uniform) on compact
    explicit-tunnel domains (Tyrrell ×2, Zerihan ×3, Windsor).** Basis: (1) `core R=8` vs `core R=3`
    proved outer grading to ratio 8 keeps an identical body mesh on both DrivAer and Ahmed while
    staying within +0.39 % C<sub>D</sub> / −0.0081 C<sub>L</sub>; (2) it cuts 61–72 % of final cells
    and 4.6× Ahmed solve core-hours against uniform (36 vs 165 core-h); (3) body cells stay cubic
    (unlike `auto`, which stretches them 11–21 % and shifted Ahmed C<sub>L</sub>(f) by +0.017);
    (4) on compact tunnel domains uniform is already cheap (~650 k cells on Tyrrell) and avoids
    shifting vertical spacing inside narrow ground gaps. A per-cell growth cap ($\beta \le 1.20$,
    `MAX_CELL_GROWTH`) was added in `meshing/grading.py` so high ratios remain safe on narrow outer
    margins. The seven held old-domain Batch 1 repeatability jobs (`339103`, `339105–339110`) were
    cancelled (`scancel`, user go-ahead) so Repeatability Batch 1 and Batch 2 restart together on the
    finalized 0.5 % blockage + `core` R=8 setup.
  - *Also reported, not judged.* Cells, wall time (shared node, indicative only), and the change
    from the old domain (3.5 %) to the new one (0.5 %) in C<sub>D</sub> and C<sub>L</sub>.

- **§3.2 DrivAer solve check (2026-12-16; diagnostic, no rule was declared before these runs).**
  Batch 1's DrivAer A diverged (339104, above), so before rebuilding the repeatability runs we
  checked whether point A on the DrivAer half car solves at all with §3.2-style settings on the
  new domain (0.5 % blockage, `core` R=8). All cases in
  `/work/project/escience/tadtapongc/RapidFOAM-cases/sec32_check/`, 16 cores. Numbers below were
  re-read from each case's logs and `postProcessing` on 2026-12-16. They are diagnostics:
  forces are reported, not judged (DrivAer forces are not gated, §4), and no setting was chosen
  from them.
  - *Mesh-only ladder (jobs 339272–339276, 339280; one solver iteration each).* Every rung keeps
    the layer keys nSmoothSurfaceNormals 3, nSmoothThickness 20, layer nRelaxIter 15, nLayerIter 100
    and minMedialAxisAngle 90, so **none is the pure §3.2 layer set** (§3.2: 1 / 10 / 3 / 50). What
    each rung changes:

    | Case (job) | Layer featureAngle / maxThicknessToMedialRatio | Snap (nRelaxIter / nSolveIter, implicit) | Main gate (nonOrtho / intSkew / minFaceWeight / nSmoothScale) | Cells | Max skewness (faces > 4) | First-layer coverage |
    |---|---|---|---|---|---|---|
    | L1 relax (339272) | 60 / 0.3 | §3.2: 5 / 30, off | §3.2: 65 / 4 / 0.02 / 4 | 2,175,943 | 9.36 (50) | 75 % |
    | L2 feat170 (339273) | 170 / 0.3 | §3.2 | §3.2 | 2,213,091 | 9.36 (47) | 77 % |
    | L3 gate_snap (339274) | 170 / 0.3 | RapidFOAM: 10 / 200, on | 65 / 4 / **0.05** / 4 | 2,211,333 | 5.54 (10) | 76 % |
    | L4 rf_gate (339275) | 170 / 0.3 | RapidFOAM | RapidFOAM: 60 / 3.5 / 0.05 / 6 (resolveFeatureAngle 35) | 2,179,628 | 6.94 (5) | 76 % |
    | L5 medial05 (339276) | 170 / 0.5 | RapidFOAM | RapidFOAM (resolveFeatureAngle 35) | 2,196,844 | 6.96 (5) | 79 % |
    | L6 f130_m05 (339280) | 130 / 0.5 | RapidFOAM | 65 / 4 / 0.05 / 4 | 2,219,921 | 5.54 (9) | 79 % |
    | L3m05 (339297, meshed for the solve) | 170 / 0.5 | RapidFOAM | 65 / 4 / 0.05 / 4 | 2,228,318 | 5.54 (9) | 79 % |

    Every rung failed 3 `checkMesh` checks, had max non-orthogonality 64.99–65.00° and 0 illegal
    faces after layering. Coverage is of about 182–186 k wetted faces. Tightening
    minFaceWeight 0.02 → 0.05 with RapidFOAM snapping (L2 → L3) cut max skewness from 9.36 to 5.54.
    maxThicknessToMedialRatio 0.3 → 0.5 raised coverage by 2–3 points (L4 → L5, L3 → L3m05).
  - *Solves (2,500 iterations, `reconstruct: none`).* L3m05 is the base. 339302 and 339311 reuse
    339297's mesh (`constant/polyMesh` is a symlink to it). 339312 meshes again with only
    `auto_gap` changed. With `auto_gap` on, the generator writes `gapLevel (4 3 5)` on the body,
    wheels and plinths; with it off, there is no `gapLevel`. Forces are for the full car (the
    monitor and `forceCoeffs` double the half model; `Aref` 2.17 m², `magUInf` 38.889 m/s), and
    the mean is over the last 200 iterations.

    | Run (job) | Change from 339297 | Outcome | Full-car C<sub>D</sub> (range) | Full-car C<sub>L</sub> (range) | Body / wheel mean y⁺ | Wall time (job start → solver end) |
    |---|---|---|---|---|---|---|
    | L3m05_solve (339297) | — (default SIMPLEC: p 0.7, U 0.7, 2 non-orth. correctors, `limitedLinear 1` on U, k, ω) | **Diverged** at iteration 269. The guard stopped it cleanly with `writeNow` (downforce −16,150 N vs rolling median −279 N) | not usable | not usable | 58.5 / 232 at the stop; wheel y⁺ up to 1.05 × 10⁵ at (0.0322, 0.5851, 0.0128) | 29 min (mesh 11.4 min) |
    | L3m05_upwindkw (339302) | `div(phi,k)`, `div(phi,omega)` `bounded Gauss upwind` | Passed iteration 269 (C<sub>D</sub> 0.260 at it. 800), then **diverged slowly**: C<sub>D</sub> was already 0.345 at it. 1,500, 0.643 at 2,000 and 1.4 × 10⁴ at 2,500. Max y⁺ 2.3 × 10⁶ in **the same cell** as 339297's maximum. **The divergence guard never fired**: the rise was slow enough that the rolling median the guard compares against kept up with it | not usable | not usable | 1,333 / 8,454 at the end | 1 h 46 min (solve only) |
    | L3m05_cons_solve (339311) | Combined conservative SIMPLE: U 0.5, p 0.3, `consistent` off, 3 non-orth. correctors, `div(phi,U)` `linearUpwindV grad(U)`, k and ω `upwind` | Ran to 2,500. Monitor band at the end: drag ±0.80 %, downforce ±19.0 % | 0.27362 (0.26916–0.27662) | −0.05968 (−0.08938 to −0.03900) | 44.0 / 70.4 | 3 h 14 min (solve only; node `cpu-x3850x6-01`) |
    | nogap_solve (339312) | `mesh_params.auto_gap: false`; solver identical to 339297 | Ran to 2,500, no divergence. Monitor band at the end: drag ±0.47 %, downforce ±6.3 %. 2,211,953 cells, 78 % coverage, max skewness 6.40 | 0.27414 (0.27162–0.27662) | −0.05936 (−0.06596 to −0.04908) | 44.6 / 66.1 | 2 h 33 min (mesh 11.8 min; node `cpu-sr850-01`) |

    *Findings.* (1) **339297 → 339312 is the only one-variable comparison.** Turning `auto_gap`
    off alone removed the divergence: same settings, same solver, a new mesh. (2) Both
    `auto_gap`-on failures peaked in the same wheel cell, which points to the mesh at that spot and
    not to the turbulence-convection scheme. The `auto_gap` refinement is the only mesh setting that
    differs from 339312. A first-order k-ω scheme only delayed
    the blow-up. (3) The conservative solver set (339311) also kept the `auto_gap` mesh alive. Its
    C<sub>D</sub> lies within 0.2 % of 339312's. But it changes five solver settings at once, its
    downforce wanders three times as far (±19 % vs ±6.3 %), and it uses a different mesh. So it
    shows that the problem can be damped, not that the two set-ups give the same answer.
    (4) **Neither completed run meets the monitor's ±0.5 % rule on downforce** (339312 ±6.3 %,
    339311 ±19.0 %). Both stopped at the 2,500-iteration end time, so their forces are not
    iteratively converged by RapidFOAM's own rule. The study's block-average rule (§6) has not
    been applied to them. (5) Wall times are not comparable: the two runs used
    different node types, and 339311 skipped meshing.
    For reference only, not a score: the AutoCFD5 notchback C<sub>D</sub> 0.255 (known STL defect, §4).
  - *Consequences recorded.* The divergence guard missed a slow exponential rise (339302). Fixed the
    same day in `runtime/convergence_monitor.py`: `detect_blowup` now also checks against the
    full-run median, with a regression test. **Resolved the same day (user):** `auto_gap` stays on for the study with a reopen rule (§3.3), and
    the DrivAer notchback is replaced as the budget case by the team's EV car and `motorBike` (§4). The mesh-only ladder used layer keys outside §3.2, so
    it does not replace the Phase 1 mesh-only check of the pure §3.2 values.
- **Optimiser dry run**: the BoTorch pipeline is run on a synthetic two-objective test problem
  in the container, to check the failure-constraint route, the discrete-pool optimisation, the
  stop statistic and that a re-run on the same image and node type proposes the same batch.

Pipeline gaps (every fixed and searched setting is already configurable; the gaps are in the
study tooling):

| Need | Gap | Size |
| :--- | :--- | :--- |
| Non-dimensional surface size | search draws (surface size / L, level depth) and sets `mesh_params.cells_per_length` = 1 / (surface size × 2<sup>depth</sup>), which is relative to each model, so one point gives the same settings on every benchmark (done, `benchmarks/preset_space.py`) | small |
| Ground-gap box | `mesh_params.ground_gap` (done, off by default), defined from named body parts as in §3.4. Ahmed's stilts were already their own STL (`ahmed_stilts`); Windsor's four pins now are too (`windsor_nw_pins`, split by the prepare script, done) | medium |
| Relative levels and wake length | search sets `edge_level` from l1 and `near_wake_level` and the ground-gap level from l0 (l0 = l1 − 1), and the wake length through the existing `mesh_params.near_wake_length_factor` (`meshing/params.py:192`) (done, `preset_space.py`; draft ranges in `sensitivity/spaces/preset_from_zero.json`) | small |
| Benchmark mesh keys | strip per-benchmark mesh settings (Ahmed wake factors 1.5 / 4.0; wing `base_cell_size`, `surface_level`, `edge_level`, wake factors 2.5–3.0 / 6.0–7.0) so the study's values apply. Done: a study with `strip_benchmark_mesh: true` fails its check while any benchmark setting in `mesh_params`, `layers`, `mesh_regions` or `mesh_quality` is neither deleted nor searched, and generation stops if a case's `case_config.json` differs from a searched value | small |
| Distance shells and y⁺ branch | shell rule in bulk-surface cells and level offsets, written by the search tooling as metre-valued `distance_levels` (it sets the base cell, so no generator change); turbulent-branch y⁺ option `layers.y_plus_correlation` (done) | small |
| Budget-run protocol | below. Done in code (2026-12-15): `run.sh` writes a stage clock (`log.timing`: job start, mesh start and end, solver start and end) and the study reads a run's wall time as job start to solver end, with mesh and solve hours per run; older cases fall back to the OpenFOAM logs. `slurm.exclusive` requests the whole node (off by default): it makes a job wait for an empty node and may count every core of it against the 192-core QoS, so whether timed runs use it is decided with the repeatability runs | small |
| Reject infeasible y⁺ | `layers.y_plus_infeasible: "error"` refuses the case, also in a dry run (done) | small |
| §3.2 values not overridden | set explicitly; assert in generated dictionaries (`meshing/presets.py:243–254`). Done: study `fixed_overrides` and `fixed_expect`, checked at generation (§3.2) | small |
| Domain sized by blockage | Done (2026-12-15): `domain.blockage` rasterises the frontal area from the STLs (`geometry/frontal.py`) and moves the side and top walls out until the target holds; recorded per case as `domain_blockage` | small–medium |
| Wake-box padding floors in metres | Done (2026-12-15): `mesh_params.wake_padding_floors: "relative"` | small |
| Mixed-variable search, Sobol, Bayesian optimisation | search tool samples lists with a Latin hypercube. Done: a study can take its combinations from a design file (`design`), and the draft study `sensitivity/drafts/preset_from_zero.json` names the cases and each case's ground-gap body parts (endplates, stilts, pins, wheels and plinths excluded). A stand-in design of 8 points dry-ran on the five small tuning benchmarks (40 cases, all generated, every searched value applied). Still to do: draw the real pool and design on the cluster, and the Bayesian optimisation loop | medium |
| Feasible candidate pool | about 2<sup>14</sup> scrambled Sobol points, keeping those that build their y⁺ on every tuning case and both budget cases. A generator dry run takes about a minute on the large STLs, so the pool is filtered by the generator's own y⁺ functions on each benchmark's cached geometry facts (`preset_space.py facts`), tested to agree with `resolve_layers`; the chosen design points are then dry-run for real, which also refuses any infeasible y⁺ (`layers.y_plus_infeasible: "error"`). Pool and seeded maximin selection done; drawing the pool needs scipy | small–medium |
| Budget-case mesh per point | snappyHexMesh only (no solve) on the EV half car and on `motorBike` for every evaluated point, for their realised cell counts (DrivAer half car until 2026-12-16, §4) | small (adds cost, §10) |
| Optimiser container | Apptainer image with Python, PyTorch (CPU) and BoTorch at pinned versions, built from a definition file kept in the repository; the optimiser step runs as a short SLURM job inside it | small–medium |
| GCI per Celik et al. (2008) | `postproc/gridstudy.py` uses one ratio from background cells; needs h from realised cell counts, unequal ratios, oscillatory convergence | small–medium |
| Thin-stack feasibility rule | reject points whose last prism layer is thinner than r × the finest surface cell on any case (§3.4); computed in the pool check next to y⁺; r measured in Phase 1. Done: `fixed.min_last_layer_ratio` in the space file, provisional 0.1 until Phase 1; the pool counts rejections as "prism stack too thin: <case>"; the `window` command reports each point's ratio and does not apply the rule, since window runs were the earlier r probe (replaced in revision 8 by the candidate-point boundary experiment). On a 16,384-point stand-in pool it rejected 563 points, all on DrivAer (7,405 → 6,842 feasible) | small |
| `standard` window reachable at y⁺ ≥ 30 | decision A (§3.4) bounds the finest surface cell at about 0.0014 L; mesh-only DrivAer runs at that bound with the finest wake, edge and depth settings in range show whether the `standard` window (10–15 M cells target, ≤ 4 h on 64 cores) contains feasible points. **Done 2026-12-15:** 1.3–23.9 M cells across the four points, so the target lies inside the space (§3.4, `standard` window check); layer failure at the coarsest corner to diagnose in Phase 1. Set-up: four named points (finest corner at level depth 3 and 6, middle, coarsest) in `sensitivity/spaces/standard_window_check.json`, built by `preset_space.py window` with the draft study's DrivAer set-up (half model, ground-gap body parts) and a one-iteration solve; the far-wake level now follows l0 (l0 − 2, as the outer shell), where the presets set an absolute level. Runs need a go-ahead | small (cluster, mesh only) |
| Realised y⁺ distribution per run | area-weighted distribution and fraction of 5 < y⁺ < 30. Done in code (2026-12-15): `field_outputs.y_plus_distribution` samples y⁺ on the model walls (legacy ASCII VTK) and the case summary reports the area shares below 5, 5–30, 30–300 and above, and area-weighted percentiles; the draft study turns it on. Checked on the cluster (job 339080, Ahmed 25° `fast`, 40 iterations): the reader read all 44,257 wall faces (0.768 m², the half model); area-weighted mean y⁺ 38.8 against OpenFOAM's face average 40.7 on the body; 14.5 % of the wall area in 5–30. The sample is about 65 bytes per face for each write time | small |
| Fields kept on an early stop | a clean early stop with `reconstruct: none` deletes fields (forces survive). Done (2026-12-15): with `reconstruct: none` the scripts delete `processor*/` only when the run reached its end time or the convergence monitor stopped it; any other clean stop (a manual `writeNow`), or an unreadable end time, keeps them for a restart or reconstruction. Shell tests run on Linux (cluster login node) | small |

**Pre-registration (before Phase 1).** The plan, the Phase 1 rules and §7 are deposited as
Zenodo version 1. Later phases' rules are added as further versions before their runs.

**Phase 1: test the mesh-control settings (mostly mesh only).**

**DRAFT (2026-12-16, written at the user's request; nothing run).** The bar, noise rule, cap margin,
objective and screen levels were adopted by the user the same day, the solver, scheme, shell and
`auto_gap` checks were added the same day, and the steps were put in dependency order the same day
(§12 item 10); the design as a whole still needs approval to run, and each step's open values are
declared before that step. Steps 1–5 test the mesh controls; steps 6–10 measure noise and cost on
the final meshes and test the other foundations every search point stands on (the schemes, the
solver set, the distance shells and the budget window). Each step's rules
are frozen and deposited (above) before its runs, and each step needs its own go-ahead.

*Why it is redesigned.* The draft above meshed the §3.2 values once and replaced one only if it
failed. Two things changed on 2026-12-16 (user). (1) Neither candidate set is tested: the §3.2
values come from the motorBike tutorial, which adds **one** layer at expansion ratio 1.0 and so never
exercises the layer controls on a multi-layer stack, and RapidFOAM's own values come from the
project's earlier hand-tuning and one-change-at-a-time searches, used in every earlier run but never
compared setting by setting. Phase 1 therefore treats both as **candidates on equal footing**, judged
against one absolute bar. (2) The settings are the base of every search point, so a pick between two
untested lists is not enough: Phase 1 also looks for values outside both lists where it matters.

*Prior evidence (seen before this draft; it motivated the design and is not counted as a result).*
- Tyrrell wing, grading check (§6, 339250–339258): with the tutorial's layer `nRelaxIter 3` the
  uniform mesh failed with 9 negative-volume cells; `nRelaxIter 15` fixed it and moved C<sub>L</sub>
  by −10.9 %; `nLayerIter 50` ran out with 2 illegal faces left.
- DrivAer ladder (§6, *§3.2 DrivAer solve check*): tutorial snapping with the tutorial's gate gave max
  skewness 9.36 (50 faces > 4); RapidFOAM snapping with `minFaceWeight 0.05` gave 5.54 (10 faces);
  coverage 75–79 % on every rung.
- Mesh-only §3.2 check cases on Ahmed 25° and the Tyrrell wing (`sec32_check`, 2026-12-16, one
  iteration each; layer keys nSmoothSurfaceNormals 3, nSmoothThickness 20, nRelaxIter 15,
  nLayerIter 100; RapidFOAM snapping; gate 65 / 4 / minFaceWeight 0.05 / nSmoothScale 4):

  | Case | featureAngle / medial ratio | Cells | First-layer coverage | Layer iterations used | checkMesh |
  |---|---|---|---|---|---|
  | `sec32_ahmed_L3` | 170 / 0.3 | 1,414,436 | 95 % of 40,036 faces | 11 | 2 failed, max skewness 2.45 |
  | `sec32_tyrrell_L3` | 170 / 0.3 | 664,888 | 90 % of 27,091 faces | **70** (> the tutorial's 50) | 3 failed, max skewness 4.73 (5 faces) |
  | `sec32_tyrrell_L6_f130_m05` | 130 / 0.5 | 628,917 | 81 % of 30,232 faces | 66 | 3 failed, max skewness 4.22 (1 face) |

*Sources of the values (checked 2026-12-16 in the cluster's OpenFOAM v2606).* ESI's general gate
`etc/caseDicts/meshQualityDict`: maxNonOrtho 65, maxBoundarySkewness 20, maxInternalSkewness 4,
maxConcave 80, minVol 1e-13, minTetQuality 1e-15, minTwist 0.02, minDeterminant 0.001,
**minFaceWeight 0.05**, minVolRatio 0.01. The motorBike tutorial includes that file and overrides only
**minFaceWeight to 0.02**. Its snapping, refinement and layer values are those in §3.2. RapidFOAM's
values: `config.DEFAULT_CONFIG` (snapping, layers, `includedAngle`), `meshing/quality.py`
(`QUALITY_LIMITS`) and the preset table, which differs by preset (`nSolveIter` 100 / 200 / 300,
`nFeatureSnapIter` 10 / 15 / 20, `resolveFeatureAngle` 35 / 35 / 30, `nLayerIter` 75 for all). Every
value is labelled by origin in the write-up: tutorial (D), ESI default (D), RapidFOAM project value (P),
or earlier screening candidate.

*Three kinds of setting, three questions.*

| Kind | Settings | Question | How "best" is decided |
|---|---|---|---|
| **1. Iteration budgets** | snapping `nSolveIter`, `nFeatureSnapIter`, snap `nRelaxIter`; layer `nRelaxIter`, `nLayerIter` | How many are **enough**? More never makes a mesh worse, only slower, until nothing changes | A value safely past the plateau on every geometry, with a margin (not the cheapest; revised 2026-12-16, revision 7) |
| **2. Quality-gate limits** | main gate: `maxNonOrtho`, `maxInternalSkewness`, `minFaceWeight`, `nSmoothScale`; **layering-pass gate** (`LAYERING_LIMITS`, the gate that decides layer coverage in two-pass meshing) and the in-loop **relaxed tier** (`RELAXED_LIMITS`, `nRelaxedIter`), added 2026-12-16 | Guard rails for the solver, **not optimised**: loosening a gate always raises layer coverage, so optimising coverage would drive them loose | ESI's published gate (`minFaceWeight 0.05`, not the tutorial's 0.02) unless it makes a fatal mesh or blocks layers; judged by whether the final set solves |
| **3. Algorithm behaviour** | layer `featureAngle`, `nSmoothSurfaceNormals`, `nSmoothThickness`, `maxThicknessToMedialRatio`, `min_thickness_ratio`, `implicitFeatureSnap`, `nSmoothPatch`, and the feature-angle pair (`resolveFeatureAngle`, `includedAngle`); added 2026-12-16: two-pass meshing on/off, `detectExtrusionIsland`, and the four layer settings the tutorial and RapidFOAM agree on (`maxFaceThicknessRatio`, `slipFeatureAngle`, `minMedialAxisAngle`, `nSmoothNormals`) | Real trade-offs: **screen** which matter, then **optimise** those | Worst-geometry objective (below); settings that do not matter take their sourced value |

**Agreement is not a test (revised 2026-12-16, user).** Where the tutorial and RapidFOAM agree on a
setting that can change the mesh or the forces, it gets a second, declared candidate level and is
tested too: `maxFaceThicknessRatio`, `slipFeatureAngle`, `minMedialAxisAngle` and `nSmoothNormals`
in the step 3 screen, and `nCellsBetweenLevels` in step 9. Still fixed, because they cannot move the
result in any way that matters here: snap `tolerance`, `explicitFeatureSnap`, `minRefinementCells`,
`nGrow` (0, no layer growth at feature edges), `nBufferCellsNoExtrude` and the ESI gate keys the
gates do not reach in practice (`minVol`, `minTetQuality`, `minArea`, `minTriangleTwist`).
`multiRegionFeatureSnap` is fixed per benchmark (multi-region STL cases true, single-region false;
decided revision 10). Of the other
`_fixed_not_from_3_2` keys, two-pass meshing, its layering gate, the relaxed tier (`nRelaxedIter`)
and `detectExtrusionIsland` are now screened (step 3); `nMedialAxisIter` and `nSmoothDisplacement`
stay at their current values and are reported.

**Three layer stacks (revised 2026-12-16, revision 7, before any run; user).** Every earlier step
meshes one stack (point A: 8 layers at 1.15). The search varies the layer count, the expansion ratio
(1.05–1.3) and the y⁺ target (30–80), and layer settings interact strongly with the stack, so steps 3
and 4 run at **three stacks**, declared before step 1 with `preset_space.py`: point A's, a **middle
stack**, and the **hardest bar-clearing corner at point A's sizes** (revision 9: y⁺ 46, 12 layers,
expansion 1.05, chosen by the Windsor pilot from the revision-7 feasibility corner y⁺ 51.8). All three keep point A's sizes and
non-stack settings, so the layer stack is the only variable: point A (y⁺ 40, 8 layers, 1.15); middle
(y⁺ 46, 10 layers, 1.10); hardest (12 layers, expansion 1.05, **y⁺ 46 from revision 9**, 2026-12-17:
the revision 7/8 value y⁺ 51.8 was the highest value feasible by the y⁺ buildability rule on 12
geometries, but the pre-step-1 Windsor pilot showed it fails the bar on Windsor at the RapidFOAM
anchor — coverage 79.96 %, thickness built 46.81 % — while 12 layers at 1.05 with y⁺ 46 clears the
bar there with margin, 85.80 % and 54.97 %, and is still harder than middle: 12 layers at 1.05
against 10 at 1.10; y⁺ 48 passed only narrowly, 82.85 % and 51.18 %, and y⁺ 40 was easier, 88.20 %
and 59.26 %). Exact values are declared before step 1. The bar applies at all three. (Revision 6's
`surface_size` 0.0034 / y⁺ 80 hardest point is withdrawn: it changed the background resolution and
confounded stack with resolution.)

*Geometries (12, widened 2026-12-16 and frozen in revision 7).* Tuning: **all ten tuning cases** —
Ahmed 0°, 12.5°, 25° and 35°; Tyrrell 026 at h/c 0.112 and in free air; the three Zerihan cases;
Windsor square-back (no wheels). Budget: the team's EV car (half). Reference: `motorBike` (full). The
tuning set is frozen at these ten; Varney DrivAer and a new wing are future work (§4). All twelve
study geometries run. No test case is meshed (§4). Every run is set up as the draft study's case (§6,
the 0.5 % domain, grading per §3.3, `auto_gap` on) at **point A** (`repeatability.json`, the
`fast`-size point), 16 cores (step 1 also 32 and 48; more cores may shorten calendar time within the
192-CPU QoS cap), mesh only (one solver iteration) unless stated.

*Measured in every run.* Fatal outcome (below); illegal faces left after layering; layer iterations
used; snapping iterations to settle (from the snappyHexMesh log); first-layer coverage and mean layers
per patch (`meshDiagnostics/first_layer.json`, `log.layerSummary`); the **layer thickness built** as a
percentage of the target stack, per patch (snappyHexMesh's own "overall thickness [%]" table at the end
of the layer pass), and its face-weighted mean over the geometry's wall patches; max non-orthogonality; max
skewness and the count of faces with skewness > 4 and wetted-face denominator; each failed
`checkMesh` check; cells; mesh wall time (stage clock); in solved runs also the fraction of wall area
with realised y⁺ > 100 **per patch and in total** (§3.4; per-patch sampling required) and the
turbulence intensity reaching the body (step 8). The thin-stack ratio r (§3.4) is measured on the EV
car in step 1 at its declared ratio grid. Where a log does not
show how many iterations a capped loop used (snap `nRelaxIter` may not), that cap is swept with the
fixed counts in step 2 instead of being read.

*The bar every candidate must clear (proposed 2026-12-16, revised 2026-12-16 revision 7 before any
run).* On each tuning geometry and the EV car:
1. **No fatal mesh:** no negative-volume cells in `checkMesh`, no illegal faces left after layering,
   snappyHexMesh completes, cell cap not reached; and no existing evaluator-fatal issue: extreme
   skewness > 6, max non-orthogonality > 75°, open (non-touching) surface patch, face pyramids/tets, or
   incomplete `checkMesh` log.
2. **First-layer coverage ≥ 80 %** of wetted faces. (Every tuning case reached 81–97 % with the
   better settings so far; DrivAer, 75–79 %, is no longer a budget case.)
3. **Layer thickness built ≥ 50 % of the target stack**, face-weighted over the wall patches.
   Coverage alone can be raised by keeping very thin partial stacks (a low `min_thickness_ratio` or a
   loose gate does exactly that), so this rule stops a candidate from winning on collapsed prisms.
   Values from snappyHexMesh's table so far: Ahmed L3 about 89 % (body 90.4 %, stilts 48.2 %),
   Tyrrell L3 about 69 % (wing 71.6 %, endplate 60.2 %), DrivAer L3m05 about 55 % (body 60.2 %,
   wheels 30.4 %, mean layers 3.23 and 1.42 of 8).
4. **Faces with skewness > 4: at most 5 per 10,000 wetted faces.** Counts of a few faces are mostly
   noise (Tyrrell L3: 5 of 27,091, about 1.8 per 10,000; DrivAer with the tutorial's snapping and gate:
   50 of 185,796, about 2.7; with RapidFOAM's: 10 of 184,619, about 0.5), and whether a few skewed faces
   harm the solve is tested directly in steps 1 and 8. The rule catches gross failures only.

`motorBike` is measured against the bar and reported, but it never decides (it is a reference, §4).
**Noise (defined 2026-12-16, revision 7; fallback completed revision 10):** for a decision geometry
(the 10 tuning geometries + the EV car; `motorBike` is excluded from every S, T and effect
classification), metric and stack let the repeat spread **S** be max − min over three repeats in
step 1, following this hierarchy and recording which branch was used: (1) at point A, the larger
spread of the anchors that clear the bar on that geometry; if one anchor fails the bar, the other's
spread is used and recorded; if both fail the bar, S is the larger of their two spreads, recorded and
flagged; (2) at middle/hardest, the RapidFOAM anchor's spread measured there if it clears the bar;
if it fails, use the point-A S of the same geometry and metric (or, if none exists, the largest
point-A S over the decision geometries for that metric) and record the fallback. The **threshold is
T = 2 × S**; every rule that says "exceeds the threshold" uses T (never "2× noise"). A replicate
spread from three repeats is noisy, so step 3 is a screen, not a significance test: an effect is
*clear* only if it exceeds T in the same direction on at least two decision geometries or stacks and
is not contradicted by more than T elsewhere; every effect not clearly below T is carried to the
third-level follow-up. Multiplicity is handled by this consistency requirement plus the follow-up,
not by per-comparison significance claims.
**Force noise S<sub>force</sub> (defined 2026-12-16, revision 8):** for a geometry and force metric
(C<sub>D</sub> or C<sub>L</sub>), take the max − min over the repeats measured in step 6 with the
final set, using the larger of the point-A and point-B spreads where a geometry is repeated at both.
Step 6 measures five repeats on Ahmed 25° and the EV car at A/B (with the whole-node timing runs),
and **three repeats at point A on one case per remaining tuning group** (Tyrrell h/c 0.112, Zerihan
datum h0158, Windsor nw); each geometry's S<sub>force</sub> comes from its own repeats, and if a
geometry has none the largest measured S<sub>force</sub> for that force metric is used
(conservative, recorded). Steps 7 and 9 use **T<sub>force</sub> = 2 × S<sub>force</sub>**; the mesh
threshold T in steps 2–4 is T = 2 × S from step-1 mesh repeats.

*Order (rewritten 2026-12-16, user, before any run).* Each step runs only after the results it
depends on exist, so that no expensive step is built on a setting a later step could change: the
gate and solver set are solved early (step 1); `auto_gap` is fixed before the screen (step 2); the
repeatability runs, which set the force noise, the convergence numbers, the node speed factor and
the cost data, run on the final mesh set (step 6, moved from Phase 0); the scheme set is checked
before robustness is tested with it (steps 7–8); and the cost/band check runs last, with the
final settings (step 10, moved from Phase 0).

*Before step 1 (from Phase 0).* (a) Local: the Phase 1 case generator and evaluator, the explicit
anchor dictionaries, the readers and metric parsers listed below, the `max_surface_level` check and
the rotating-wheel case set-up (Phase 0). **Done 2026-12-16:** the face-weighted layer-thickness
reader (`sensitivity.mesh_metrics` `thickness_built`), the realised y⁺ > 100 total area share
(`postproc.yplus`), and the `max_surface_level` check (no point capped); the Phase 1 generator,
per-patch y⁺ > 100 sampling, skewness>4/iteration parsers, explicit anchor files and the
rotating-wheel case set-up remain. (b) The plan with these rules is deposited on Zenodo, or an
annotated git tag is pushed on the commit that holds them (user). (c) **Smoke tests** (a few
core-hours; tooling only, their numbers are not used by any rule): the EV car and `motorBike` meshed
once each at point A, the **EV car meshed once at point B** (about 40 core-hours), and one
rotating-wheel case run end to end (Phase 0 *Rotating wheels*). The wheel stand-in is a closed
procedural cylindrical wheel STL generated by the script (one STL = one rotating wheel), moving
ground, `rotatingWallVelocity`, 16 cores, short fixed solve; the smoke run verifies the mesh,
force on the wheel patch and wall velocity in the solved field. The isolated wheel's role is fixed:
test-only, never a tuning case (revision 8). **Point B on the EV car (order fix, 2026-12-16):** B was picked
for DrivAer's size (14.85 M cells), but steps 5 and 6 use it on the EV car; if the EV mesh at B falls
outside 8–18 M cells, B is re-picked by the Phase 0 rule before step 1, so that no later step runs
at an unchecked point. (d) The **three layer stacks** (below) and both **anchor sets** are frozen
before step 1 as explicit key→value dictionaries in the Phase 1 design file (no preset-name
shorthand): the tutorial anchor is the §3.2 tutorial set; the RapidFOAM anchor is the current `fast`
preset's mesh-control values (mesh_params, feature_extract, snap and layers) at point A, with the
study fixed ESI main gate (65/20/4/4, minFaceWeight 0.05) and the study fixed solver/BC set; both
anchors therefore share the fixed main gate and differ only in the screened mesh controls
(revision 10 clarification). Exact values are recorded, because step 1 measures noise at the middle and hardest
stacks. (e) **Tooling and document prerequisites before step 1/2/3 (revisions 7–8):** implement the
Phase 1 case generator/manifest/evaluator; parameterise `preset_space.py` from the frozen Phase 1
values (`maxFaceThicknessRatio`, shells, thin-stack r, any added search dimensions; CLI defaults 256
points and MaxPro; select the r-boundary candidate points with it); make coefficient averaging use
the block convergence rule with τ<sub>cap</sub> and u<sub>it</sub> stored; implement the full bar-1
predicate in the evaluator (illegal faces, snappy completion, negative/zero volume, face
pyramids/tets by parser label, non-orthogonality > 75°, skewness > 6, open patches, refinement cap,
incomplete checkMesh) with regression tests; add skewness>4 count / wetted-face / layer- and
snap-iteration parsers and per-patch y⁺ > 100 sampling; add blow-up cell-location logging and cells-
inside-`gapLevel` counting for the `auto_gap` reopen rule with a test; add step-9 config support
(near-wake start override, wake-padding-floor ×1.5 scale, `l0 = l1`/override path) with tests; update
the draft study (`minFaceWeight` 0.05 per §3.2 ESI main gate, stale status/thresholds/question),
`spaces/repeatability.json` (before step 6) and README §10 to the revised rules.

*Pre-step-1 smoke and pilot results (run 2026-12-17; tooling/feasibility only, their numbers are not
used by any scoring rule; machine-readable copy in `sensitivity/spaces/phase1_pilot_results.json`).*
All cases were generated by `benchmarks/phase1.py`, 16 cores unless stated, and evaluated with its
bar check.
- **Smoke A, EV car** (study case set-up): 2,210,644 cells, coverage 88.3 %, thickness built 54.8 %,
  0.08 skew faces per 10k, **bar pass**; realised y⁺ > 100 area share 36.0 % after the one-iteration
  solve (provisional, reported only).
- **Smoke A, `motorBike`** (reference, never decides): 5,022,271 cells, coverage 53.0 %, thickness
  built 13.5 %, extreme skewness 6.48 > 6 (0 illegal faces), **fails bar**; recorded as a reference
  geometry, as the plan allows.
- **Smoke B, EV car.** At the original point B (`surface_size` 0.0016) the main snappyHexMesh pass
  reached **18,914,882 cells** (before layering; the layer pass was already adding about 1.0 M
  cells when the job was stopped), outside the declared 8–18 M range, so B was re-picked by the
  Phase 0 rule: **`surface_size` 0.0018, other B values unchanged** (revision 9). At 0.0018 the
  meshed EV car has **14,310,594 cells** with layers (13,481,178 main + 829,416 layer cells),
  inside the 10–15 M target and the 8–18 M range (re-pick run at 32 cores; decomposition variation
  is far smaller than the margin to the range limits). At the smoke (tutorial weak caps, 50 layer
  iterations) set-up its bar result is coverage 70.4 %,
  thickness built 34.9 %, 3 illegal faces and 3 bad tets — the final set is tested at both A and B
  in step 5, and the caps are set in steps 2–5. Feasibility checks pass at 0.0018: y⁺ 30 buildable
  on all 12 geometries, last-layer/finest-surface-cell ratio ≥ 0.43 on every case (above the 0.17
  conservative bound), no space-limit problem.
- **Smoke, rotating-wheel case (re-run 2026-12-17 after the full-domain fix; job 339394, 16 cores,
  200 fixed iterations): 8,838,285 cells; mesh 1,104 s, solve 3,470 s; first-layer coverage 76.1 %
  of 154,269 wetted faces, layers 5.16 of 8 mean, thickness built 64.9 %; checkMesh fails 2 checks
  (24 small-determinant cells, 96,819 concave cells) and max skewness 1.53; forces present on the
  wheel patch (last Fx 0.007 N, Fy 8.409 N, Fz −20.927 N); `200/U` boundary `wheel_standin` solves
  `rotatingWallVelocity` with patch speed magnitude 0.126–19.997 m/s, mean 16.553 m/s (omega ×
  radius = 20 m/s) and max |Ux| 3.78 m/s, confirming the full-wheel rotation in the solved field;
  `inletProbe` at (0, 0.25, 0.75) gave k = 0.008924, ω = 61.30 at iteration 200 (intensity
  0.00386 against inlet 0.005, ratio 0.771, not below half). The earlier 2026-12-17 run (5,561,082
  cells, forces doubled) was a half-model bug: the pre-revision-10 config had no `domain_faces`, so
  the lateral face defaulted to symmetry; `rotating_wheel_config()` now sets all six full-domain
  faces and this re-run supersedes it. Smoke only; not a gate.
- **Windsor layer-stack pilot** (RapidFOAM anchor, 16 cores; coverage / thickness built / cells /
  bar): A (y⁺ 40, 8, 1.15) 91.81 % / 64.05 % / 2,276,592 / pass; middle (46, 10, 1.10) 88.35 % /
  57.15 % / 2,344,861 / pass; **hardest as declared in revision 8 (51.8, 12, 1.05) 79.96 % /
  46.81 % / 2,232,583 / FAIL** (coverage and thickness just below the 80 % and 50 % bars); 12
  layers / 1.05 at y⁺ 48: 82.85 % / 51.18 % / 2,300,875 / pass (narrow margin); at y⁺ 46:
  85.80 % / 54.97 % / 2,348,006 / pass; at y⁺ 40: 88.20 % / 59.26 % / 2,412,964 / pass.
  **Decision (revision 9, before step 1):** hardest stack = **y⁺ 46, 12 layers, expansion 1.05**,
  which clears the bar on Windsor with margin and stays harder than middle (12 vs 10 layers, 1.05
  vs 1.10).
- **Layer-setting screening pilot** (RapidFOAM anchor, point A, 16 cores; Tyrrell h/c 0.112 and EV
  car; coverage / thickness built / cells): baseline 89.23 % / 67.79 % / 664,500 (Tyrrell, bar pass)
  and 87.52 % / 53.40 % / 2,245,133 (EV, bar fail rule 1: extreme skewness 6.82, 3 illegal faces,
  2 misoriented faces, 6 bad tets — the RapidFOAM anchor itself fails the bar on the EV car at
  point A; step 1 measures it); `maxFaceThicknessRatio` 0.8 gave **identical** meshes to 0.5 on
  both cases (664,500 and 2,245,133 cells); `slipFeatureAngle` 45: 89.45 % / 67.79 % / 664,555
  (Tyrrell) and 87.56 % / 53.50 % / 2,247,091 (EV); `minMedialAxisAngle` 130: 78.94 % / 57.20 % /
  623,072 with 2 illegal faces (Tyrrell, fail) and 86.92 % / 57.00 % / 2,236,466 (EV); `nSmoothNormals`
  10: 86.14 % / 63.70 % / 655,051 (Tyrrell) and 87.96 % / 54.10 % / 2,251,794 (EV). All four
  candidate levels built; **kept as declared** for the step-3 screen (the screen will estimate their
  effects; the pilot already shows `maxFaceThicknessRatio` 0.8 is null on these two cases under the
  anchor and `slipFeatureAngle` 45 is nearly null).

*Steps.*

1. **Anchors, noise, thin-stack ratio and early solves (162 mesh runs and 6 solves, about 840
   core-hours).** The full tutorial set and the full current RapidFOAM set (the `fast` preset's
   values), frozen as explicit key→value dictionaries before step 1, each meshed **three times** per
   geometry (one run at each of 16, 32 and 48 cores; snappyHexMesh in parallel is not deterministic,
   and the decomposition changes with the core count) on all 12 geometries: 2 × 12 × 3 = 72 runs.
   **The RapidFOAM anchor is also meshed three times at the middle and hardest layer stacks**
   (12 × 2 × 3 = 72 runs, about 300 core-hours; revision 7), because steps 3–4 judge every effect at
   all three stacks against the threshold T = 2 × S of that geometry, metric and stack. Gives the
   noise, whether either complete set fails the bar anywhere, and the first counted meshes of the
   EV car and `motorBike` (the smoke tests before step 1 only check the tooling). Each set runs
   exactly as it is, caps included (the tutorial's layer `nRelaxIter 3` and `nLayerIter 50`), so a
   failure of a complete set is seen as such. If a run fails for a tooling reason (not a mesh
   outcome), it is fixed, logged as a deviation and re-run before step 2. **Thin-stack r boundary
   experiment (revised revision 8; 18 mesh runs, about 100 core-hours):** six declared candidate
   points chosen before the runs with `preset_space.py r-candidates` so their predicted
   last-layer/finest-cell ratios hit 0.07, 0.09, 0.11, 0.13, 0.15 and 0.17 on the EV car (declared
   grid near/beyond the search ranges, §3.4), each meshed at point A on the EV half car and the two
   binding wings (Zerihan datum h0158, Tyrrell h/c 0.112), 6 × 3 = 18 runs; r is fixed by the rule
   in §3.4. **Early
   solves (added 2026-12-16, about 150 core-hours):** one mesh of each anchor set is solved at point A
   on the Tyrrell wing at h/c 0.112, Ahmed 25° and the EV car with the §3.2 solver set and schemes
   (6 solves). A divergence
   here, before the expensive steps, means the gate or the solver set fails on a candidate set: it is
   investigated and recorded, and the user decides whether to change the gate or solver set (a declared
   deviation) before step 2. These solves use the current convergence monitor and a fixed end time
   (the frozen convergence numbers come from step 6), so their forces are provisional; the Tyrrell
   pair also gives the forces of both candidate sets for the write-up.
2. **Iteration budgets, then the `auto_gap` settings (276 runs, about 1,100 core-hours).** *(a) Budgets (252 runs).* All runs use **point A with the RapidFOAM anchor settings and the ESI main gate (`minFaceWeight` 0.05)**, with the caps raised to 200 so each run records how many iterations each geometry really uses. The two snapping counts are swept on all 12 geometries at the four paired levels (`nSolveIter`, `nFeatureSnapIter`) = (30, 10), (100, 10), (200, 15), (300, 20) — the tutorial's and the three presets' values — plus single-count sweeps to separate them: `nSolveIter` 30/100/200/300 at `nFeatureSnapIter` 20 (3 new combos) and `nFeatureSnapIter` 10/15/20 at `nSolveIter` 300 (2 new combos), nine combinations × 12 = 108 runs. **The three cap settings are also swept (added revision 8):** snap `nRelaxIter` 5/10/15/20 (4 × 12 = 48 runs), layer `nRelaxIter` 3/15/30/60 (4 × 12 = 48) and `nLayerIter` 50/75/150/200 (4 × 12 = 48); total 21 combinations × 12 = 252 runs. **Plateau rule (defined 2026-12-16, revision 7; made precise revision 10):** for each count, compare adjacent tested levels on the five mesh metrics (cells, max non-orthogonality, max skewness, first-layer coverage, thickness built) on every decision geometry at the point-A stack; level k is settled when every adjacent change from k upward through the largest tested level is ≤ the step-1 threshold T on every decision geometry and metric. Choose the next higher tested level after the smallest settled level (the one-level margin; if the largest level has not settled, use it and record that). The chosen values are fixed for Phases 2–3. **The caps (snap
   and layer `nRelaxIter`, `nLayerIter`) stay at 200 through steps 3–5** (order fix, 2026-12-16: the
   settings changed in steps 3–4 change how many iterations a mesh needs). **Final caps (defined revision 10):** for readable iteration counts (`nSolveIter`, `nFeatureSnapIter`, `nLayerIter`) the final cap is 1.5× the most iterations any geometry used in steps 2–5, rounded up to the next 10; if any run in steps 2–5 reaches the 200 cap, the cap is raised to 300 for that loop and the affected meshes are re-meshed at 300 before the step that needs them (recorded deviation), rather than treating a capped run as settled. Snap `nRelaxIter` is not readable from the log (§6 measured-in-every-run) and keeps its step-2 plateau value as the final cap. *(b) `auto_gap` (24 runs; added 2026-12-16, user; moved here from
   the end, because it changes every later mesh).* `auto_gap` stays on (§3.3), but its settings are
   project values hard-coded in the generator (`meshing/writers/snappy.py`): `gapLevel (4 l0
   min(l1 + 1, max_surface_level))`, that is 4 cells across a gap, refining up to **one level finer**
   than the finest surface level, capped at `max_surface_level` (6 / 7 / 8 in the `fast` / `standard`
   / `fine` presets; 7 for the benchmarks' `standard` fidelity), with `gapMode outside`. It is the one
   mesh setting linked to a divergence (DrivAer, §6), and it adds cells in the Zerihan slot and around
   the EV car. Mesh only, on all 12 geometries, with the budgets from (a) and the current set otherwise:
   the current setting against **no extra level** (`gapLevel (4 l0 l1)`), using the step-1 threshold
   T at the point-A stack as the noise source. **Rule (proposed):** the
   extra level stays if, on every tuning geometry and the EV car, it keeps the bar and does not add
   more than T in faces with skewness > 4; otherwise the no-extra-level setting is used; if neither
   clears the bar the result is recorded and the user decides before step 3. Its
   cell and time cost on the EV car is reported either way. **Cells inside `gapLevel` refinement are
   counted by the cluster-side check implemented in revision 10** (`postproc/gapcheck.py`): it
   parses all `gapLevel (cells minLevel maxLevel)` entries from the snappy dictionaries, counts
   cells whose `cellLevel` matches the gap-level target from the exported ASCII `cellLevel` and
   `ccx/ccy/ccz` cell-centre fields (`postProcess -func writeCellCentres`), and tests each
   `fieldMinMax` blow-up location against the containing (nearest-centre) cell. Missing cluster
   cell fields are reported as `needs_cluster_check` and are never guessed from the separate
   `groundGapBox` region; the evaluator attaches the summary when a case diverges or the cell
   fields exist.
3. **Screen the layer and snapping settings (about 9,216 runs, about 36,000 core-hours plus up to
   about 2,200 core-hours for the follow-up; revised 2026-12-16, revision 7, before any run).**
   **16 settings** (the feature angles as one pair) at two levels each in a **256-run** two-level
   design in which **every main effect and all 120 two-setting interactions are estimable**: the
   known regular `2^(16-8)` resolution-V design constructed from the optimal binary `[16,8,5]` code
   (web-verified in Audit 5: 256 runs is the minimum for a regular resolution-V design of 16 factors;
   rank 137 model matrix orthogonal; no main effect or 2FI is aliased with another main effect or 2FI;
   2FIs are aliased with 3FIs and with higher-order interactions, the frozen artifact storing the
   2FI→3FI subset); the generator matrix, design matrix, factor→low/high level mapping and alias table
   are generated and frozen in the Phase 1 rules before step 3 (`phase1_step3_design.json`; a
   D-optimal fallback is not needed; 64 runs are not claimed because 137 parameters need more than
   63 df). On all 12 geometries **at all three layer stacks** (256 × 12 × 3 = 9,216 runs),
   with the budgets and `auto_gap` setting from step 2 and the ESI main gate; the manifest applies
   every row's 16 factor levels on top of the stack and step-2 base settings. Levels: tutorial against RapidFOAM where they differ
   (`featureAngle` 60 / 170, `nSmoothSurfaceNormals` 1 / 3, `nSmoothThickness` 10 / 20,
   `implicitFeatureSnap` off / on, `nSmoothPatch` 3 / 5, feature pair 30 & 150 / 35 & 140);
   `maxThicknessToMedialRatio` 0.3 (both) / 0.5 (earlier screening candidate); `min_thickness_ratio`
   0.35 (current: snappy may keep a partial stack down to 0.35 of the first layer) / **1.0**
   (RapidFOAM's own neutral value, `meshing/layers.py`: a layer is kept only at the full first-layer
   thickness). No published value is known; the tutorial's `minThickness 0.1` is relative to the
   cell size, a setting of a different kind. With bar rule 3 in place, the low level cannot win on
   collapsed prisms. **Added 2026-12-16:** two-pass meshing on (current) / off (one pass, layers added
   with the main gate); the **layering-pass gate** `LAYERING_LIMITS` (current: maxNonOrtho 65,
   maxInternalSkewness 5, maxBoundarySkewness 22, maxConcave 82, minFaceWeight 0.05) / the ESI gate
   (65, 4, 20, 80, 0.05); the **relaxed tier** on (`nRelaxedIter` 20 with `RELAXED_LIMITS`) / off
   (`nRelaxedIter` 0); `detectExtrusionIsland` true (current) / false; and the four agreed layer
   settings against a declared screening candidate each (proposed, declared before step 3:
   `maxFaceThicknessRatio` 0.5 / 0.8, `slipFeatureAngle` 30 / 45, `minMedialAxisAngle` 90 / 130,
   `nSmoothNormals` 3 / 10). Every candidate level is labelled as such in the write-up.
   **Decision table (defined revision 8; completed revision 10).** For each main effect and each
   two-setting interaction, estimate its effect on coverage, thickness built and the skewness count
   (and whether it changes bar pass/fail) at every decision geometry and stack. Classify: **clear
   positive** = |effect| > T in the same direction on at least two decision geometries or stacks and
   not contradicted by > T elsewhere; **clear null** = |effect| ≤ T on every decision geometry, stack
   and metric; **borderline** = anything else. Actions:
   - **Clear-positive main effect, kind-3**: enter step 4 (continuous/ordinal range covering the two
     levels; categorical/binary settings enumerate their two declared levels on all 12 geometries and
     3 stacks, 2 × 36 = 72 runs each, no third level).
   - **Clear-positive 2FI**: every non-gate kind-3 setting in it enters step 4; a gate setting member
     stays a guard rail (kind 2) and is never optimised for coverage. Interactions are not followed up
     at a third level.
   - **Clear-null main effect or 2FI**: does not matter; it takes the sourced value (tutorial value
     where tutorial and RapidFOAM differ and it clears the bar, else the RapidFOAM value, else it
     moves to the search under the step-4 rule; a clear-null 2FI alone adds no setting to step 4).
   - **Borderline main effect**: continuous/ordinal settings get a third-level run at the declared
     midpoint (integer settings round the midpoint half-up, e.g. 3 and 10 → 7) on all 12 geometries
     and 3 stacks (36 runs per setting; upper bound 16 × 36 = 576 runs); the statistic is the
     quadratic contrast Q = (y_low + y_high)/2 − y_mid. If |Q| > T in the same direction on at least
     two decision geometries or stacks and not contradicted by > T elsewhere, the setting enters step
     4; otherwise it is declared not mattering and takes the sourced value. Categorical/binary
     borderline settings have no third level and enter step 4 (enumerated levels as above).
   - **Borderline 2FI**: no follow-up (restricted to main effects); it is reported and does not add a
     setting to step 4 by itself.
   - **Gate settings (kind 2)**: guard rails; effects are reported, never optimised for coverage; each
     keeps the ESI-sourced (or off) level unless that level fails the bar, and step 8 judges them by
     whether the meshes solve. If a gate level fails the bar, record it and keep the other level.
4. **Optimise the settings that matter (about 9,000 core-hours per searched setting; revised
   2026-12-16, before any run).** Every setting that matters is optimised (no cap at two to four);
   gate settings are excluded. Each is searched over a continuous or wide range declared before the
   step (for example `featureAngle` 60–180, medial ratio 0.3–0.6), with about 64 Sobol points on all
   12 geometries **at all three layer stacks** (2,304 mesh runs per setting); categorical/binary
   settings enumerate their two declared levels (72 runs at 2 × 36). **Objective (defined revision
   10):** maximise the lowest first-layer coverage over the 11 decision geometries (10 tuning
   geometries + the EV car; motorBike excluded) and over all three stacks, subject to the bar's
   rules 1, 3 and 4 on every one of them. Define **T<sub>cover</sub> = 2 × max<sub>decision
   geometries</sub> S(coverage, point A)** (the largest point-A coverage spread among the 11
   decision geometries). Call a point **near-best** if its worst-geometry coverage is within
   T<sub>cover</sub> of the best worst-geometry coverage (compare each point with the best, not
   pairwise). Rank near-best points by the unweighted arithmetic **mean coverage over the 11
   decision geometries × 3 stacks**; points whose mean coverage is within T<sub>cover</sub> of the
   highest near-best mean tie. A tie goes to the sourced value, else the cheaper mesh, defined at
   steps 4–5 as the lower **median measured mesh core-hours over the point's 36 runs** (snappy stage
   clock × cores, same 16 cores), else the earlier Sobol index. Settings that do
   not matter take the tutorial value where it clears the bar, else the RapidFOAM value, else the
   setting moves to the search (§3.4) with a range covering both. If no candidate reaches the bar,
   the "If no candidate clears the bar" rule at the end of this section applies (the bar is never
   lowered after the fact).
5. **Final set (mesh only, base 225 core-hours re-estimated from step 1/6 measured A/B mesh costs;
   fallback 3,000–14,000 core-hours provisional, only if triggered).** The chosen set is formed from
   each optimised setting's step-4 optimum (ties broken by sourced value, then lower measured mesh
   cost as defined in step 4) and
   meshed at **point A first, then at point B** on all 12 geometries (24 meshes when both pass; the
   base cost is recomputed from the measured point-A/B mesh costs before step 5). It must clear the
   bar on every tuning geometry and the EV car (settings can interact).
   **If it fails at point A or point B (revised 2026-12-16, revision 8):** the old undefined
   "next-ranked point of step 4" is removed. A pre-declared **joint 64-point Sobol design** over the
   optimised settings' step-4 ranges is run at the size point where the combined set failed (A or B)
   on all 12 geometries (768 mesh runs), ranked by the same worst-geometry objective under the bar;
   its top-ranked complete candidate is checked at A and B, then the next two in rank order, the
   first clearing the bar at both being the final set. The fallback cost is recomputed from the
   measured point-A/B mesh costs before step 5 (provisional 3,000–14,000 core-hours depending on the
   measured point-B/point-A cost ratio); the base plus any candidate re-check runs are included. If
   none clears, that is recorded and the user decides before step 6. The final iteration caps are set
   here (step 2).
6. **Repeatability (moved from Phase 0, 2026-12-16; about 3,200–4,200 core-hours, estimate; five
   repeats, revised 2026-12-16, revisions 7–8).** The design is rebuilt in
   `spaces/repeatability.json` before step 6 (the retired DrivAer 14-run design is replaced) on
   **Ahmed 25° (small) and the EV car (large)** with the final set: points A and B, **five repeats**
   each varying the processor count and decomposition — five distinct core counts **16/24/32/40/48**
   (revision 10; earlier 16/32/48/32/48 duplicated decompositions) — plus the whole-node timing
   runs on both node types for the cost fit and speed factor. Point-B runs request at least 96 GB. **Force-noise repeats on the remaining tuning groups
   (added revision 8):** three repeats at point A with the final set on Tyrrell h/c 0.112, Zerihan
   datum h0158 and Windsor nw. The design enumerates every run (benchmark, point, core count, node,
   whole-node flag, memory) before step 6, and the core-hour estimate is recomputed from the measured
   per-cell-iteration cost. It gives the force noise S<sub>force</sub> used by steps 7 and 9 and by
   the search (defined in §3.4), the iterative-convergence numbers (B, K, τ, τ<sub>cap</sub>, the
   iteration cap, §6), the node speed factor and the cost data. Measuring them on the final mesh set means none has to be
   re-measured when the settings change; Phase 0's rules stand.
7. **Numerical-scheme and wall-function check (about 2,650 core-hours; widened 2026-12-16, revision
   7, before any run).** The step 5 meshes of **all 12 study geometries at point A** are solved in a
   **2 × 2 design (48 solves)** with **exact scheme sets (defined revision 8; revised revision
   10)**: *current* = point A's `bounded Gauss limitedLinear 1` U convection scheme (the U scheme
   dimension remains searched between its two declared values if the current set stays); k and ω
   `bounded Gauss limitedLinear 1`; `cellLimited Gauss linear 1` for grad(U), grad(k) and grad(ω);
   `Gauss linear limited corrected 0.5` / `limited corrected 0.5` for laplacian/snGrad. *Tutorial* =
   `bounded Gauss linearUpwindV grad(U)`; k and ω `bounded Gauss upwind`; `cellLimited Gauss linear
   1` for grad(U) only (`Gauss linear` unrestricted for grad(k) and grad(ω)); `Gauss linear
   corrected` / `corrected` for laplacian/snGrad. If the tutorial scheme set is chosen after step 7,
   the U scheme dimension is fixed to `linearUpwindV grad(U)` and removed from the Phase 2 search;
   with the current set it stays as declared. Each × `nutUSpaldingWallFunction` vs
   `nutkWallFunction`. The 4th cell (tutorial schemes + `nutk`) measures the scheme × wall-function
   interaction. Our limiters (P)
   add numerical diffusion and drop half the non-orthogonal correction, exactly on the 60–65° meshes
   the gate allows, so they can change the converged forces the search scores, and the search would
   then tune mesh settings to offset scheme error. Phase 4's order-of-accuracy check sees only the
   total. **Rule (proposed, revised revision 7):** if C<sub>D</sub> or C<sub>L</sub> differs between
   variants by more than the threshold T<sub>force</sub> (2 × S<sub>force</sub> from step 6) on any
   tuning geometry or the EV car, the difference is reported as a modelling uncertainty; any variant
   that diverges is recorded as such, and the user chooses the scheme set and wall function **after
   step 7** on robustness (step 7 divergence evidence) and source, never on closeness to experiment;
   within T<sub>force</sub>, the current schemes and wall function stay. When variants differ by
   > T<sub>force</sub> but none diverges, the
   difference is reported as a modelling uncertainty and the current schemes stay unless the source
   and robustness evidence favour the tutorial set; the choice and reasons are recorded. motorBike
   is solved and reported only (not gated).
   **If the scheme set or the wall function changes (order fix, 2026-12-16; revised revision 7):**
   the full step 6 repeatability design (points A and B, both cases, five repeats, including the
   timing runs needed for the noise and cost numbers under the new numerics) is re-run before step 8
   (about 3,200–4,200 core-hours, only in that case), and all force noise and convergence numbers
   are taken from the re-run.
8. **Solver robustness (about 750 core-hours).** The step 5 meshes **solved at point A on all 12
   study geometries** with the scheme set from step 7 and the §3.2 solver set (relaxation p 0.7, U 0.7,
   k and ω 0.5; SIMPLEC `consistent` on; 2 non-orthogonal correctors), with the frozen convergence
   numbers from step 6: steps 7–9 manifests carry the step-6 end time and block-convergence monitor
   (rule `blocks`, B, K, τ, τ<sub>cap</sub>, iteration cap) and are not hard-coded to 800 iterations.
   The pass rule covers the tuning geometries and the EV car; `motorBike` is
   solved and reported, not gated. This checks the gate (kind 2) and the solver set, which §3.2 justifies only
   by "it does not change the converged answer". That is true of the answer, but the search **gates
   out diverged runs**, so a point lost to a fragile solver set, not to its mesh, silently drops off
   the Pareto front (DrivAer 339297 diverged at iteration 269 with this set; the conservative set ran
   2,500 iterations on the same mesh, §6 *§3.2 DrivAer solve check*). **Rule (proposed):** the solver
   set passes if every tuning geometry and the EV car runs to its end time without divergence and
   with the per-run convergence criterion met (§5). A divergence is investigated: if the mesh is at
   fault the gate (kind 2) is revisited as a declared deviation; if the same mesh runs with the
   conservative set, the solver set has failed and the divergence fallback below becomes mandatory for
   the search. Each solve also reports the fraction of wall area with realised y⁺ > 100 (§3.4) and
   the **inlet turbulence reaching the body** (added 2026-12-16, user; free): k and ω sampled at a
   probe on the stagnation line one body length L<sub>f</sub> upstream of the body's front, reported
   against the inlet value (§3.3). k-ω SST without ambient (sustaining) source terms lets free-stream
   turbulence decay over the 5 L upstream length, so the declared inlet intensity is not what the body
   sees, and the decay changed when the domain grew from 4 L to 5 L. **Tooling (implemented revision 10, before step 8):** the `inletProbe` probes function object
   (stagnation-line location one L<sub>f</sub> upstream of the body front), the ASCII probe reader
   (`postproc/inlet.py`) and its report in the Phase 1 evaluator rows (`inlet_turbulence`) are
   implemented and tested. Reported, not a rule; if the intensity at the body is below half the inlet value on any tuning case, the user
   decides before Phase 2 whether to keep the inlet values or adopt free-stream values with
   sustaining terms (Spalart & Rumsey 2007; `decayControl` in v2606's `kOmegaSST`), as a declared
   change.
9. **Fixed refinement-geometry check (640 solves, about 10,700 core-hours; widened 2026-12-16,
   revision 7, before any run).**
   Seven fixed resolution settings that set cells the way the searched ones do: the **shell distance**
   (§3.3; §9 admits the study cannot say whether it matters), the **bulk-level offset** (l0 = l1 − 1,
   §3.4), **`nCellsBetweenLevels`** (3, tutorial and RapidFOAM agree), the **far-wake level** (l0 − 2)
   and **far-wake length**, the **wake-box padding** floors (§3.3) and the **near-wake box start**
   (0.6 L<sub>f</sub>, §3.3). Each at its current value and a second level **declared before step 9**
   (proposed: shell distances doubled; l0 = l1, that is no bulk offset; `nCellsBetweenLevels` 2; far
   wake at l0 − 1; far-wake length ×1.5; padding floors ×1.5; near-wake start 0.3 L<sub>f</sub>), in a
   full 2^7 = 128-run factorial (all seven main effects and every interaction estimable; the 128
   runs saturate only the full 127-interaction model — the declared main-effects + 2FI analysis has
   29 parameters and 99 residual degrees of freedom — so inference relies on the external step-6
   noise estimates), meshed and solved at point A on **one case per scoring family plus the EV
   car**: Ahmed 25°, Tyrrell wing at h/c 0.112, Zerihan datum h/c 0.158,
   Windsor square-back, and the EV car (128 × 5 = 640 solves). **Generator support required before
   step 9 (revision 8):** near-wake start override, wake-padding-floor scale (×1.5), and `l0 = l1`
   support (or a documented `refinement_regions` override path) must be implemented and tested.
   **Rule (proposed, revised revisions 7–8):** a setting whose main effect **or two-setting
   interaction** moves C<sub>D</sub> or C<sub>L</sub> by more than the threshold T<sub>force</sub>
   (2 × force noise S<sub>force</sub> from step 6) on any of the five joins
   the search space (§3.4) with a range covering both levels, before Phase 2; otherwise it stays fixed
   at its current value and its measured effect is reported (for the shells, replacing the §9 limit).
   **Failed-level rule (defined revision 8; wording fixed revision 10):** a setting joins the
   search only if **both** levels pass the bar; if one level fails the bar, the setting is not added
   as a free search dimension — it stays fixed at the passing level (the current value if it passes,
   otherwise the other tested level) and the failure is reported; if both levels fail, the result is
   recorded and the current value is kept unless the user decides otherwise.
   Cell counts and times are reported for every run, and **every step 9 mesh is checked against the
   bar** (order fix, 2026-12-16). The forced-level coding for the `l0 = l1` bit is fixed in revision
   10: all relative levels (surface, near wake, far wake, distance shells and ground-gap box) follow
   the selected `l0`, and `bulk_level_offset` is frozen in the spec. The forces are compared with
   each other, not with experiment.
10. **Benchmark assumptions, cost/band check and cost function (about 300–800 core-hours; estimate;
   moved from Phase 0, 2026-12-16; revised revision 7).** *(a) Benchmark assumptions (part of the
   range; order fix, 2026-12-16).*
   The Phase 0 list of set-up values the sources do not fix is solved here, at its declared bracketing
   values, with the final meshes, schemes and convergence numbers, so the spread added to each
   benchmark's experimental uncertainty comes from the set-up the search will use; it is first used in
   Phase 2's scoring. Its cost is included in the range. *(b) Cost/band check (at least about 300
   core-hours for the four EV window points alone from the Phase 0 measurements).*
   The `standard` band points (§3.4, its four named points) and point B's cell count are redone on the
   **EV car** with the final settings, with `motorBike` meshed at the same points as the published
   reference, and the frozen scalar cost function (below) is fitted from them, step 6 and the
   declared prior/check runs. This replaces the pre-Phase-1 EV window check in §4: measured with the
   §3.2 values, its cell counts and times would not be those of the final settings. No point is
   rejected by a band.

*Divergence fallback for the search (proposed; adopted, changed or dropped before Phase 2).* A search
run that diverges is re-run **once**, on the same mesh, with the conservative solver set already run
on DrivAer (339311: relaxation U 0.5, p 0.3; `consistent` off; 3 non-orthogonal correctors;
`linearUpwindV grad(U)` for U, `upwind` for k and ω). The run is marked as a fallback, its cost counts
both attempts, and it is gated like any other run; a run that diverges twice stays out. The number of
fallback runs is reported per phase. Declaring this before Phase 2 means a fragile solver set cannot
quietly reshape the front, and the cost function sees the price of fragility. If step 8 (or the early
solves of step 1) shows the solver set fails, the fallback is mandatory; if step 8 passes, the user
decides whether to keep it.

*Forces are reported, never used to choose by closeness to experiment.* Steps 7–9 use force
differences only to trigger robustness/search-dimension decisions, never as an accuracy-to-experiment
selection criterion; picking mesh controls by closeness to experiment would
tune them to the data they are judged on (§1). Accuracy is left to the search (Phases 2–3).

*If no candidate clears the bar.* For a geometry where nothing in steps 1–4 reaches 80 % coverage
without fatal faces, the bar is not lowered after the fact: the result is recorded, the geometry's
coverage under the chosen set is reported with Phase 1, and the user decides whether that geometry
stays in the tuning set.

*Cost and calendar (revised 2026-12-16, revision 8; corrected arithmetic).* With the revision 5/8
widening (12 geometries, three stacks, 256-run screen, wider optimisation and robustness designs),
Phase 1 is estimated at about **74,000–95,000 core-hours** if two to four kind-3 settings matter and
the step-5 fallback is not triggered (steps 1–10: about 840, 1,100, 36,000–38,000 including the
follow-up, 9,000 per optimised setting — 18,000–36,000 for two to four, no cap if more matter —
225 base and, only if triggered, the joint fallback total of 3,000–14,000 (which already includes
the base; counted once, revision 10), 3,200–4,200, 2,650, 750, 10,700 and 300–800), plus about 40 for the EV point-B smoke test and a few core-hours for the rotating-wheel
smoke run, and about 3,200–4,200 more only if step 7 changes the schemes or the wall function.
With the worst-case fallback and step-7 re-run the upper bound is about 114,000 core-hours.
Core-hours are not a constraint
on the research (user, 2026-12-16, §12 item 10), so these figures are reported for planning and the
calendar becomes the practical limit: about 16–21 days at the full 192-CPU QoS cap before queueing
(74,000/192 ≈ 385 h; 95,000/192 ≈ 495 h) for the base range, up to about 25 days with both
contingencies; steps 3 and 4 alone (13,824–19,008 mesh runs including up to 576 follow-up runs)
need several weeks of queue, and
if many more settings matter step 4 adds 9,000 core-hours and 2,304 mesh runs per setting. The step 5
base/fallback and step 6 figures are estimates to be replaced from measured mesh costs and the rebuilt
repeatability design; run counts and core-hours are approximate ±10 %.

*Outputs into the search.* Every kind-1 and kind-2 value and every kind-3 value is fixed for
Phases 2–3 in `fixed_overrides` (replacing the §3.2 entries it changes) and checked in the generated
dictionaries; any kind-3 setting that fails in both candidates joins §3.4. The thin-stack ratio r is
set from the EV car (step 1) and applied to all 12 study geometries. The later steps also fix, before
Phase 2, the `auto_gap` setting (step 2), the noise, convergence numbers and speed factor (step 6),
the scheme set (step 7), the solver set or its fallback (step 8), whether the shell distance is
searched (step 9) and the cost function (step 10); and they give the values for the two decisions due
before Phase 2 (a realised-y⁺ gate, §3.4; the inlet turbulence, step 8). **Revision 7 tooling
prerequisites before Phase 2:** parameterise `preset_space.py` from the frozen Phase 1 values and any
added search dimensions; implement the block convergence rule in the evaluator (τ<sub>cap</sub>,
u<sub>it</sub> stored, ≤ comparison) and update README §5.1; align `mesh_fatal_issues` with bar rule
1; add the missing parsers and per-patch y⁺ sampling; update the draft study (`minFaceWeight` 0.05,
thresholds) and README §10; implement the Phase 2/3 Pareto evaluator and BoTorch pipeline with the
dry run.

**One multi-objective search (decided 2026-12-14, §10).** A single search covers the range
between the two budget windows, with two objectives: the search error (§5) and log cost. Its
result is the measured **Pareto front** of error against cost: the runs that no other run beats
on both. Preset(s) are chosen at the end from the measured front by owner decision (Phase 3,
revision 6); the budget windows are reporting bands on the front, not search constraints. The front
is a result in itself (RQ1, §7): how much accuracy each additional core-hour buys, and where returns
diminish. `fine` later extends the same front with the same code and rules.

**Cost/wall-time bands (formerly budget windows; reporting bands only, revisions 6–8).** In this
plan "budget window", "reporting band" and "reading band" mean the same thing: a labelled wall-time
band on the reported front, never a search constraint or gate. The bands are read
on wall time (mesh + solve) of the team's EV half car (the DrivAer half car until 2026-12-16, §4) on its core count: ≤ 1 h on 32 cores for
`fast`, ≤ 4 h on 64 cores for `standard`, measured on a fixed reference node type. The cell
ranges (3–5 M, 10–15 M) are targets that describe the presets, not limits; `maxGlobalCells`
remains a safety cap. **Reference node (decided 2026-12-15, user): the faster node type,
`cpu-sr850-01`.** Runs are not pinned to it (it is often busy); a run timed on the slower node type
(`cpu-x3850x6-01`) is converted with a measured speed factor, from the repeatability runs (Phase 1 step 6),
which run the same cases on both node types. Every reported wall time states its node and whether
it was converted. The node evidence behind the windows: the shipped `c09` passed at 1.66 M cells (below the 3 M lower target) in 0.74 h
**on the faster node** (`cpu-sr850-01`), while 2.55–2.60 M-cell runs took 1.17–1.18 h **on the
slower node** (`search_fast_r2.md`, line 30 and deviation 1), so that evidence is confounded by
node type. On the slower node, `fast` would fit only below about 2–2.5 M cells; on the faster
(reference) node more, which the speed factor quantifies. `c09` and the legacy baselines are
compared on reference-node time. Phase 0 checks that each band contains
feasible points (reported, not a constraint).

**Per-run convergence rule (decided 2026-12-15, user; numbers frozen with the Phase 2 rules).**
For drag and lift, the last K blocks of B iterations are averaged block by block; the
**iterative uncertainty** u<sub>it</sub> is half the range of those K block averages, as a
percentage of the force (lift's reference floored at a quarter of drag, as in the current
monitor). The run stops when u<sub>it</sub> ≤ τ for both forces, and the reported force is the
mean of the last K blocks. A run that reaches its iteration cap passes if u<sub>it</sub> ≤
τ<sub>cap</sub> (> τ), with u<sub>it</sub> carried into its result, and otherwise fails the gate
(§5). B, K, τ, τ<sub>cap</sub> and the cap are set from the repeatability runs (Phase 1 step 6), which
run to a long fixed cap with no early stop: each candidate rule is replayed on those histories,
and the chosen one is the cheapest whose stopped value stays within τ of the long-run mean in
every repeat.

The evidence behind the rule (force histories of 114 earlier runs, 28 of them ≥ 800
iterations; RapidFOAM settings, not §3.2):
- The current monitor rule (scatter and drift each < 0.5 % over 200 iterations) was met in 1 of
  the 28 long runs: lift on bluff bodies keeps oscillating after its average has settled.
- A drift-only rule (the two halves of the window agree within 0.5 %) stops falsely: on Ahmed
  35° it stopped at iteration 720 with lift far from its final value.
- Five 100-iteration block averages within 1 %: where met, the stopped value was within 0.72 %
  of the run's final value; median stop about 1,300 iterations. These runs cannot set the
  numbers: the long ones are exactly those that did not settle under the old rule, they used
  RapidFOAM's mesh values, and they mix many meshes.

At about 1,300 iterations instead of the 800 assumed in §10, solve cost rises by roughly 60 %;
the firm Phase 0 estimate includes it. In RapidFOAM the rule is an opt-in monitor rule
(`monitor.rule: "blocks"`); the default rule is unchanged.

**Budget-run protocol (Phase 0, frozen with the Phase 2 rules).** Wall time counts
snappyHexMesh (both passes), `decomposePar`, `potentialFoam` and `simpleFoam`, from job start to
the last solver iteration; queue wait, reconstruction and post-processing are excluded. Runs use
whole nodes exclusively, at the core count being timed (32 and 64 cores, the budget-band ends) for
both meshing and solving. Because the
budget case's forces are not gated (no tunnel data) and a fixed length keeps wall times comparable,
the solve runs a **fixed iteration count**, set from the repeatability runs (Phase 1 step 6). Cost is
fitted **per core count** (32 and 64), because parallel efficiency differs, and Phase 1 step 6/10
includes at least one `standard`-size EV-car run so the 64-core fit is not an extrapolation.
The protocol measures the cost axis of the front; no point is rejected by a window.

**Scalar cost axis (defined 2026-12-16, revision 7; frozen with the Phase 2 rules).** Every evaluated
point has one scalar **cost = estimated core-hours on the reference node (`cpu-sr850-01`) at 64 cores**
(meshing + fixed-iteration solve of the EV half car under the budget-run protocol), computed by a
frozen deterministic function of the realised EV cell count and U scheme. The 32-core wall time for
the `fast` reading band is reported from the companion 32-core fit (converted with the measured speed
factor); reported bands are wall times at 32 and 64 cores. The function form (per core count),
predictors, training set, fitting/validation procedure and uncertainty are frozen with the Phase 2
rules; it is fitted on the step 6 repeats and step 10(b) EV points, plus any declared prior/check runs
(domain-matched, listed in advance; mixed c09-era runs are not pooled into the fit unless explicitly
declared and checked); measured wall time of the front confirmation runs' full budget runs checks the
function. **Missing/failed cost (defined revision 8):** if the EV mesh fails or its cost
measurement is missing, the point has no cost, is excluded from the front like a gate failure, and is
recorded; a failed `motorBike` reference mesh is reported but does not remove the point (reference
only). The search uses log cost, because the range spans an order of magnitude and linear cost
would distort the hypervolume.

**Phase 2: initial design.** A scrambled Sobol sample of **256 points** (revised 2026-12-16, before
any run, from 96; user: research compute is not constrained by core-hours; `scipy.stats.qmc.Sobol`,
seed frozen), about 25 per searched setting (10 settings), comfortably above the rule of thumb of
Loeppky, Sacks & Welch (2009) of about 10 total runs per input dimension (10d = 100). It is drawn from
the feasible candidate pool: the pool
is itself a scrambled Sobol sample filtered for y⁺ feasibility, the thin-stack rule and the
generator's declared `cells_per_length` range 5–100 (revision 6 removed the predicted EV-car
cell-count cost filter; revision 10 declares the range filter: for the stated spec 21.9 % of the
uniform cube, all depth-6 points with `surface_size > 0.003125`, is removed by it and its rejection
share is reported next to y⁺ and thin-stack rejections; cost is measured on the EV car for every
evaluated point). Because filtering breaks
the Sobol balance, the 256 points are chosen from
the feasible pool by a seeded **greedy sequential MaxPro-criterion heuristic** (after Joseph, Gul &
Ba 2015 and the multi-type MaxPro extension Joseph, Gul & Ba 2019; a heuristic rather than the full
published global MaxPro optimisation, and the declared discrete smoothing `d² + δ` is a custom
variant, labelled as such in the write-up; its one-dimensional projection balance is validated and
reported; decided 2026-12-15, user) rather than taken in Sobol order: each next point minimises the sum, over the points already
chosen, of 1 / ∏<sub>l</sub> (d<sub>l</sub><sup>2</sup> + δ<sub>l</sub>), where d<sub>l</sub> is the
difference in setting l on the unit scale (for a setting with L levels, the level index / (L − 1);
for the scheme, 0 if equal and 1 if not), and δ<sub>l</sub> = 0 for continuous settings (a 10<sup>−9</sup>
guard) and 1 / (4 (L − 1)<sup>2</sup>) for discrete ones, so a shared level is penalised but not
forbidden. Because a small difference in any one setting makes the product small, this spreads
the points along each setting as well as in the full space, which the per-setting effects of RQ2
need; greedy maximin, used for the trial pool, crowded the ends of the ranges (§3.4). The share
rejected and the per-setting level counts are reported. Integer settings are ordinal, binned from the Sobol coordinate
by a fixed rule; the scheme is categorical. All points run on every tuning case.
**If steps 4 or 9 add settings to the searched space (revision 7):** the pool, the design size
(at least ~25 points per setting) and the MaxPro design are re-drawn and frozen with the Phase 2
rules; the candidate pool excludes points already evaluated.

**Phase 3: multi-objective Bayesian optimisation (Pareto front).**

- Library: **BoTorch** (Balandat et al. 2020) on PyTorch (CPU, float64), run on the cluster in
  an Apptainer container (§8). It was chosen over a scikit-learn implementation of ParEGO
  (Knowles 2006), which the plan first used, because it implements the method below directly.
- Error model: a mixed-input Gaussian process (`MixedSingleTaskGP`: the scheme as a categorical
  dimension with its own kernel; integers as ordinal inputs in the continuous kernel), inputs
  normalised, outputs standardised. Observation noise is **learned**, with a lower bound set by
  the repeatability variance (Phase 1 step 6): small input changes can alter the mesh topology, so the
  noise is larger than repeat runs show. Leave-one-out calibration (standardised residuals) is
  reported after each batch.
- Cost: the frozen function above, passed to the acquisition as a known deterministic model.
- Failure: a point fails if any tuning case fails a gate; it then has no error value and is
  excluded from the error model. The probability of failure is modelled and used as a
  constraint. Two routes are tested in the Phase 0 dry run and one is frozen with the Phase 3
  rules: (a) a variational GP classifier whose probability enters the acquisition as a
  constraint; (b) the acquisition multiplied by an external probability of success. Its
  calibration is reported; with about 10–20 % failures and about 250 points it will be weak.
- Acquisition: **qLogNEHVI**, the log form of parallel noisy expected hypervolume improvement
  (Daulton, Balandat & Bakshy 2021; log form, Ament et al. 2023), which has better numerics than
  the original. Optimised over the feasible candidate pool (discrete optimisation), so y⁺
  feasibility needs no constraint inside the optimiser. Batches of about 8, built by sequential
  greedy selection; settings (baseline pruning, Monte Carlo samples, restarts) frozen with the
  Phase 3 rules.
- **Reference point**, frozen before Phase 2 from domain values, not data: **proposed error = 15
  points on the search-error scale** (the `fast` accuracy aim, worst acceptable) and **proposed cost
  = log(256 core-h)** (4 h × 64 cores, the top of the `standard` reading band in scalar cost units);
  the numeric values are frozen with the Phase 2 rules. Points worse than either add nothing to the
  hypervolume.
- **Stop rule**: **12 batches of 8** maximum (revised 2026-12-16, before any run, from 6; no
  core-hour cap: decided 2026-12-15, user); or earlier if **two consecutive batches each** raise the
  hypervolume of the front (posterior mean at evaluated points) by less than the frozen threshold
  (not cumulative two-batch increase). The threshold is set against the spread that repeat noise
  alone produces (bootstrap of the step 6 repeats).
- **Front confirmation (revision 6; mechanics defined revision 8; count clarified revision 10):**
  **k = 3** evaluated points on the whole front with the lowest posterior-mean search error **at each
  of 8 log-spaced cost levels** spanning the evaluated front's cost range: a point is assigned to
  the cost level nearest its log scalar cost (half-spacing bins on the log scale; if a level holds
  fewer than 3 evaluated points, all are taken); candidates are deduplicated across levels keeping
  the lowest posterior-mean error. This is **at most 24 confirmation candidates** total (up to 3 × 8),
  not 3. The fast and standard band tops are wall-time reading labels marked on the front, **not**
  cost levels; no conversion of a 32-core wall-time band into the 64-core scalar cost axis is made
  for selecting levels. Each confirmation point is
  (a) the **full tuning-case set (all 10 tuning cases) re-run three fresh times** (30 fresh solves
  per candidate; fresh meshes and solves); candidate score = mean over the three fresh repeats of
  the case scores, family means, search error; any fresh repeat failing a gate excludes the
  candidate; **ties within T<sub>force</sub> are broken by lower scalar cost**; the original run is
  never used in the ranking (selection bias); (b) run on the EV budget case and on `motorBike`
  (full solves); (c) a **mesh-stability gate** on one case per scoring family (Ahmed 25°, Tyrrell
  h/c 0.112, Zerihan datum h0158, Windsor nw): the refined mesh is the **feasibility-preserving**
  refinement `mesh_stability_point`: `cells_per_length` × 1.3 (`surface_size / 1.3`) **and the y⁺
  target co-refined by /1.3** with layer count/expansion/offsets unchanged, because refining the
  mesh alone makes the face-thickness cap shrink while prism heights stay fixed (audit 6: about
  half the feasible pool would fail y⁺ buildability). The refined point must pass
  `point_problems`, `y_plus_check` and `last_layer_ratio` (`preset_space.py`); a candidate whose
  refined point is infeasible is reported and **fails the mesh-stability gate**. A feasible candidate
  whose forces change by more than T<sub>force</sub> on any of the four cases fails. The difference
  between original and fresh runs is reported as an estimate of selection bias. **No preset is
  selected here.**
- **Preset decision (at the end, revision 6; corrected revision 7; restricted revision 10):** after
  Phase 3 and the front confirmation, the measured Pareto front — gated runs, confirmation results
  and uncertainty — is reported in full. **Every shipped preset must be one of the confirmation
  candidates that passed all fresh repeats, gates and the mesh-stability gate**; if the owner wants
  any other front point, it must first undergo the same confirmation and mesh-stability gate and be
  recorded before selection. The owner chooses among eligible candidates by an explicit, recorded
  engineering judgement on **accuracy on the tuning front and fresh confirmation runs, robustness
  (steps 7–8), mesh stability and wall time/cost on the EV car**; the budget windows are reading
  bands on the reported front. **Held-out and test cases are NOT used in this decision** (they are
  run only in Phase 4/5 for RQ3/V&V 20); the preset(s) are frozen before Phase 4. **Decision-record
  template (revision 8):** chosen point(s); search, fresh-confirmation and family scores; steps 7–8
  robustness results; mesh-stability result; EV/motorBike cost and wall time against the reading
  bands; held-out validation left blank at this point (reported later, not used); and the owner's
  written reasons. This procedure is declared before any run, so the choice is not hidden behind an
  automatic rule; the reasons and the front are recorded together.
- **Phase 2/3 mechanics frozen before their runs (revision 7 list, extended revision 8):** how the
  step 6 repeatability variance maps to the GP noise lower bound in search-error units; that the
  candidate pool excludes already-evaluated points and is expanded/redrawn if added dimensions leave
  fewer feasible points than the design needs; handling of any added search dimensions from steps
  4/9 (design re-drawn at ≥25 points per setting); the failure-model route (a/b) and its reported
  calibration; cost-function form/predictors/training and prior-run list, missing-cost rule, numeric
  reference point; front confirmation cost levels, k, repeat aggregation, ranking/tie/gate rule,
  refined-mesh recipe and mesh-stability threshold (all fixed above in revision 8 as proposed
  values); all GP/acquisition settings and seeds; and the stop threshold. All are frozen with the
  Phase 2/3 rules before their runs.
- No claim is made that the optimiser beats the Sobol design: a fair comparison needs repeated
  independent runs; with core-hours unconstrained this is not a budget limit, but if reported it is
  an in-silico replay on a surrogate fitted to all runs, with many seeds, labelled as such.

**Phase 4: verification (numerical uncertainty; operations defined revision 8; feasibility and V&V
conversion corrected revision 10).** For each chosen preset, on one case per **scoring family** —
the same four named cases as steps 9 and front confirmation (Ahmed 25°, Tyrrell h/c 0.112, Zerihan
datum h0158, Windsor nw) — and on every test case: a three-mesh ladder **coarsened from the preset**
(preset is the finest rung; the other two rungs scale `cells_per_length` down by a factor 1.3 then
1.69 relative to the preset, i.e. `surface_size` × 1.3, × 1.69, holding surface/edge/wake offsets
and the near-wall y⁺ target/layer stack fixed as the primary recipe). Each rung is generated and
checked: it must clear bar rules 1–3. If a coarser rung fails bar rules 2–3 because the prism stack
becomes thin relative to the larger surface cells, regenerate that rung with the y⁺ target scaled by
the same cell-size factor (layers and expansion fixed), record which rungs used this fallback, and
it must still clear bar rules 1–3. Choose scale factors by meshing and computing h = (V/N)<sup>1/3</sup>
from realised cells N and mesh volume V; if a realised successive-h ratio is < 1.3, increase that
rung's coarsening factor in steps of 1.1 and re-mesh (at most 3 attempts), recording the realised
ratios; if it still cannot reach 1.3 it is reported and that rung is excluded from the GCI. All
three rungs must derive from one declared mesh family; the realised r values and any fallback are
reported. Discretisation uncertainty by the procedure of Celik et al. (2008), including oscillatory
convergence; where the observed order is unreliable that is reported, with the GCI's known
weaknesses (Xing & Stern 2010). The GCI (Fs = 1.25) is an ostensible ~95 % expanded-type estimate;
the standard uncertainty for ASME V&V 20 is **u<sub>num</sub> = GCI / k<sub>95</sub> with
k<sub>95</sub> = 2** (Gaussian 95 % coverage; NIST IR 8298 / ASME V&V 20 convention — the earlier
`GCI/Fs` was withdrawn in revision 10). Report both GCI and u<sub>num</sub>;
u<sub>val</sub> = √(u<sub>num</sub>² + u<sub>input</sub>² + u<sub>D</sub>²) is the standard validation
uncertainty and the reported expanded validation uncertainty is **U<sub>val</sub> = 2
u<sub>val</sub>** (95 %, k = 2). Iterative uncertainty comes from the force history. **Test-case
status:** Phase 4 verification on the four tuning families is always run; Phase 4/5 test-case
validation is conditional on at least one test case being built; if none is available, RQ3 is
reported as not answered (no hold-out substitution).

**Phase 5: validation and generalisation.**

- **Validation (ASME V&V 20)** on the test cases: comparison error E = S − D; standard validation
  uncertainty u<sub>val</sub> from u<sub>num</sub> (Phase 4), u<sub>input</sub> and u<sub>D</sub>
  (§4); a test case is validated at 95 % when **|E| ≤ U<sub>val</sub> = 2 u<sub>val</sub>** (both
  u<sub>val</sub> and U<sub>val</sub> reported). u<sub>input</sub>: before Phase 4, declare the
  input list, lower/upper bounds and source for each test case (inlet velocity, turbulence
  intensity where not published, ride height or h/c, reference area). For each input run
  one-at-a-time perturbation cases at its two bounds (except reference area, which is analytic:
  S ∝ 1/A<sub>ref</sub>, so c = −S/A<sub>ref</sub> with no CFD run); take the central sensitivity
  c<sub>i</sub> = (S<sub>hi</sub> − S<sub>lo</sub>)/(hi − lo), treat the input as uniform on
  [lo, hi] with standard uncertainty u<sub>i</sub> = (hi − lo)/(2√3), and combine
  u<sub>input</sub> = √Σ(c<sub>i</sub> u<sub>i</sub>)² (distribution assumption stated). Test-case
  setup assumptions are recorded separately and enter u<sub>D</sub>, not u<sub>input</sub>; their
  treatment is declared before Phase 4. On tuning cases the same comparison is reported as **fit**,
  not validation, because the presets were selected on them.
- **Leave-one-group-out (LOGO)**, selection-only (proxy defined in revision 7): each preset is
  re-selected from the existing runs without one group's scores (the search error, the front and the
  models all re-derived without that group) by a **frozen surrogate selection rule** declared with
  the Phase 3 rules (for example, the gated front point with the lowest primary score at the chosen
  preset's declared cost level), labelled as a proxy distinct from the owner's end decision, and
  scored on that group. It is optimistic (the sampling and the ranges saw every group) and is
  reported as such; the threshold for an acceptable out-of-group error is frozen with the Phase 3
  rules.
- In-family checks (§4) and the symmetry error: DrivAer notchback run once as a full model and
  once as a half model for each chosen preset; the AutoCFD5 reference is a full-model
  measurement.
- Baselines in the same setup: `c09`, legacy `standard`, legacy `fine`.
- The team's EV car: mesh quality, layers, convergence and cost only (no tunnel data).

## 7. Outcomes and analysis (declared before Phase 1)

| Question | Primary outcome | Analysis |
| :--- | :--- | :--- |
| RQ1 | the Pareto front of search error against cost; each chosen preset's search, primary and trend scores from its fresh runs, with their spread | front from all gated runs (posterior mean and raw), with its hypervolume history; the chosen preset(s) marked on the reported front with the decision record (accuracy, robustness, cost — held-out validation is reported in Phase 5, not used for selection), selection-bias estimate and mesh-stability result |
| RQ2 | share of search-error variance explained by each setting, **within each reported cost band** | over the whole range resolution would trivially dominate, so indices are computed with inputs restricted to each band's cost. The feasible set is not a product space (y⁺ × surface size), so Shapley effects are used, which allow dependent inputs. Intervals from GP posterior sample paths combined with a bootstrap over training points. Checked against a fit to the frozen 256-point design alone. Settings below a frozen threshold are reported as not mattering in that band; the Shapley estimator, input distribution and threshold are frozen with the Phase 2 rules, and small per-band sample sizes are reported |
| RQ3 | comparison error E, standard u<sub>val</sub> and expanded U<sub>val</sub> = 2 u<sub>val</sub> on each test case; leave-one-group-out error | V&V 20 (§6, Phase 5). A test case is "validated at 95 %" when \|E\| ≤ U<sub>val</sub>. Where \|E\| < u<sub>num</sub> or E changes sign across the Phase 4 ladder, agreement is reported as within numerical error, not as accuracy |

Secondary: realised y⁺ distributions, layer coverage, cost, baselines, symmetry error, and the
expected accuracy quoted to users, which comes only from test-case and leave-one-group-out
errors, never from the tuning score (it is biased low by selection).

## 8. Reproducibility

- **Frozen rules** per phase, committed and deposited on Zenodo before that phase's runs (§6).
- **Everything logged**: a run log per phase in the style of `search_standard_r1.md`, including
  every deviation, failed run and stopped study (`search_standard_r1` stopped at 9 of 210).
- **Run environment**: processor count, decomposition and node type recorded for every run.
- **Optimiser container**: the Apptainer definition file, the pinned package versions and the
  image's SHA-256 are committed and archived. Each batch's training data, model state, all seeds
  and the proposed points are saved, so the record of what the optimiser proposed is complete.
  Torch is run with fixed seeds, deterministic algorithms and a fixed thread count on one node
  type; a re-run on the same image and node type is expected to give the same batch (tested once
  in Phase 0), but floating-point libraries can differ between CPU types, so exact replay on other
  hardware is not claimed.
  Wall time on the reference node type is measured under the budget-run protocol (§6), frozen with
  the Phase 2 rules; it is the cost axis of the front, not a preset gate.
- **Archive**: a tagged code release, generated case configurations, raw force histories, mesh
  statistics and the scripts that rebuild every figure and table, with a DOI. Software versions
  recorded (OpenFOAM v2606 build, Python, cluster).
- **Licences**: the Windsor and AutoCFD5 DrivAer data are non-commercial (CC BY-NC) or of unclear
  licence (Varney DrivAer is not used, revision 7). The archive ships preparation scripts and checksums, not their geometry;
  results derived from NC data may have to carry an NC licence. Every source's licence is
  checked before release.
- **Negative results are reported**: settings that did not matter, groups the presets fail,
  runs that failed gates, dropped benchmarks.

## 9. Known limits (threats to validity)

- Few independent geometries (three tuning groups: Ahmed, Tyrrell-section wings, Windsor) and no
  Formula Student car with tunnel data.
- RANS model-form error: Tyrrell wing lift is low in free air as well as near the ground, which
  points at the turbulence model, not the mesh. The study does not tune it away and guards
  against mesh error compensating for it (§1).
- **Reynolds number**: tuning is at model scale (about 4 × 10⁵ to 4 × 10⁶), use is at
  full-scale car Reynolds numbers; sizes are relative to L, but y⁺ and boundary-layer thickness
  scale differently.
- Component benchmarks (wings) are sized relative to their own length L; on a car the same
  preset sizes a wing relative to the car's length.
- Free-transition experiments compared with fully turbulent runs.
- Some reference values were read off plots.
- The y⁺ target is a flat-plate estimate (±30–40 % locally, more at stagnation and separation).
- Grid ladders keep the near-wall layers fixed, so the GCI excludes near-wall refinement.
- Mesh sizes are linked by powers of 2 (§3.4), so the searched space is only partly continuous.
- Half-model symmetry and steady RANS for flows that are unsteady in reality.
- Leave-one-group-out is selection-only and optimistic (§6).
- The EV budget case keeps static wheels (one STL solid, decided 2026-12-16), so its cost is measured
  without rotating-wheel boundary conditions; rotating wheels are tested only on the isolated wheel.
- Distance shells are fixed, not searched, so the study cannot say whether they matter. (Phase 1
  step 9, revised 2026-12-16, checks this and six other fixed refinement settings on one case per
  tuning group plus the EV car — five geometries; any that matters joins the search.)
- The initial design has about 25 points per searched setting (256 points, revision 5/7) in 10
  dimensions; RQ2's Shapley effects per reported cost band rest on part of those points, so their
  intervals may still be wide. Step 9 tests only one geometry per tuning group, so a family-specific
  effect on the omitted cases can be missed.
- The ground-gap setting acts only on ground-effect cases and the near-wake length is expected to
  plateau, so both may show small effects that are real but hard to resolve.
- **Budget case chosen after a failure.** The DrivAer budget case was replaced (§4) after `auto_gap`, which
  the user keeps on, diverged on it; its STL was already flagged. The binding budget case, the team's car,
  is private, so its cost can be checked only through the published hashes and numbers; `motorBike`
  gives a public cost record but no window. `auto_gap` is not tested on a clean full car with tunnel data.
- The Pareto front is built from tuning scores, which selection biases low; test-case errors are
  plotted with it (§7). Regions the search sampled sparsely are marked as unexplored.

## 10. Cost

Assumptions, from earlier rounds: one combination on the 10 current tuning cases costs about
100 core-hours at `fast` resolution and about 650 at `standard` (`preset_bayes_search.md`); a
DrivAer half-car budget run about 28 core-hours at `fast` (53 min on 32 cores) and up to 256 at
`standard` (4 h on 64 cores). Varney DrivAer is out of scope (revision 7). From 2026-12-16 the budget
cases are the EV half car and `motorBike` (§4); the DrivAer figures remain the basis of this
estimate until Phase 1 step 6/10 re-measures them. Every evaluated point is meshed on both the EV
half car and the full `motorBike` (no solve), so the per-point mesh cost is being re-estimated after
step 6/10; the earlier DrivAer half-car-only line (about 1,300 at `fast`, up to about 9,000 at
`standard`) is not the current cost.

| Item | `fast` | `standard` |
| :--- | :--- | :--- |
| Phase 2 (256 points) + Phase 3 (up to about 12 batches of 8) = up to about 352 combinations, 10 cases | about 35,000 if all at `fast` cost | about 229,000 if all at `standard` cost |
| Front confirmation: up to 24 candidates (k = 3 at each of 8 cost levels; revision 10) × three fresh tuning sets, EV + motorBike full budget solves, refined mesh | 7,200 for three fresh tuning sets (24 × 3 × 100 core-h); EV/motorBike/refined to be re-estimated | 46,800 for three fresh tuning sets (24 × 3 × 650 core-h); EV/motorBike/refined to be re-estimated |
| EV half-car and `motorBike` meshes (no solve) for every evaluated point; full confirmation solves | re-estimated after step 6/10; previous DrivAer half-car per-point basis 13–134 core-h/point × 352 = 4,576–47,168 (old 1,300 figure for a different run set withdrawn) | re-estimated after step 6/10; previous DrivAer half-car per-point basis 13–134 core-h/point × 352 = 4,576–47,168 (old 9,000 figure withdrawn) |
| Phase 4 ladders (coarsened from the preset) and Phase 5 runs | about 1,000–2,000 | about 5,000–10,000 |

The search-row cost alone spans about **35,000 core-hours** if every point were at `fast` cost to
about **229,000** if every point were at `standard` cost (352 combinations × 100 or 650 core-h). With
the front-confirmation three-fresh-run row and the Phase 4/5 row the provisional total is roughly
**43,000–286,000 core-hours** excluding the still-to-be-re-estimated EV/motorBike mesh/solve row,
with the 256-point design and up to 12 Phase 3 batches, excluding Varney DrivAer (out of scope,
revision 7), against the 28,000–35,000 approved for round 3; the earlier 80,000 lower bound was not
supported by the `fast` column and is withdrawn. The EV/motorBike row is re-estimated after Phase 1
step 6/10 before Phase 2 is approved. The options considered on
2026-12-14:

1. **One multi-objective search over the whole range** (chosen): a sampled Pareto front of
   error against cost, no narrowing, and `fine` later extends the same front.
2. **Two smaller searches**, `fast` then `standard` in a narrowed space: about 55,000; chosen
   first, then replaced by option 1 the same day.
3. **Cut tuning cases** to lower the per-combination cost, at some loss of coverage.

**Decision (user, 2026-12-14): option 1**, with the 45,000–90,000 core-hour estimate shown.
Because the acquisition decides where runs land, the spend was to be held by a core-hour cap;
**the user decided on 2026-12-15 that the search has no core-hour cap**, and on 2026-12-16 (revision 5,
before any run) that core-hours spent finding the settings are not a constraint on the research: the
search stops on the batch limit and the hypervolume rule (§6 Phase 3), and the spend per batch and in
total is reported. The shipped-preset budget windows and cost model remain as reporting bands
(revisions 6–7); preset selection is made at the end from the front (§6 Phase 3). The firm figure
after Phase 1 step 6/10 is shown to the user before Phase 2 is approved; it is reported for planning
and is not a cap.

A firm estimate replaces this table after Phase 1 (repeatability runs, step 6, and cost/band check,
step 10); Varney DrivAer is out of scope (revision 7).

## 11. Publication route (decided 2026-12-14)

**arXiv preprint + Zenodo archive** (user decision).

- **No journal peer review**, so the study carries its own checks: rules frozen before runs,
  everything reproducible from the archive, and an informal review of the draft by at least one
  person outside the project before posting. The standard aimed for is that of *J. Fluids Eng.*
  (verification, V&V 20), so the preprint could later go to a journal unchanged in substance.
- **arXiv:** category `physics.flu-dyn` (cross-list `cs.CE` possible). A first-time submitter
  in a category may need an endorsement. Reviewer of the draft and endorser: the user's professor
  (decided 2026-12-15); whether the professor has arXiv papers that allow endorsing in this
  category is to be confirmed before the write-up, and authorship is agreed with them.
- **Zenodo:** one concept DOI with versions: version 1 = plan and Phase 1 rules
  (pre-registration, before Phase 1); later versions add each phase's rules before its runs;
  the final version holds the code release, configurations, raw results and figure scripts.
- **Licences:** code MIT (repository `LICENSE`); data and text CC BY 4.0 where the sources
  allow, otherwise as §8.
- **Citation:** a `CITATION.cff` in the repository pointing at the DOI.

## 12. Open decisions (user)

1. ~~Approve this plan as the replacement for round 3~~ — approved 2026-12-14.
2. ~~The core-hour cap for the search~~ — none (user, 2026-12-15, §10).
3. ~~The upper bound for the built y⁺~~ — 80 (set 2026-12-15 at the user's request, §3.4).
4. ~~Who reviews the draft and endorses the arXiv submission~~ — the user's professor
   (2026-12-15; endorsement eligibility to confirm before the write-up, §11).
5. ~~The reference node type~~ — the faster node type, `cpu-sr850-01`, with slower-node times
   converted by a measured speed factor (user, 2026-12-15, §6).
6. ~~Initial design size~~ — 96 points (user, 2026-12-15, §6 Phase 2); revised to **256 points** in
   revision 5 (2026-12-16, §12 item 10).
7. ~~The initial-design selection rule~~ — greedy MaxPro (user, 2026-12-15, §6 Phase 2).
8. Shipping (open until results exist, Phase 3): if the chosen presets use the ground-gap box (or the study's shell rule or y⁺
   branch), whether the shipped presets turn those options on. Project rule: mesh-changing
   features stay off by default unless the user decides otherwise.
9. ~~Budget case~~ — the team's EV half car (binding, private) with OpenFOAM `motorBike` as a
   published reference; the DrivAer notchback retired from the role; `auto_gap` stays on with a
   reopen rule (user, 2026-12-16, §4, §3.3).
10. Phase 1 (draft 2026-12-16, §6). **Adopted by the user 2026-12-16, before any run:** the bar
    (no fatal mesh; coverage ≥ 80 %; layer thickness built ≥ 50 % of target, face-weighted; at most
    5 faces with skewness > 4 per 10,000 wetted faces), noise from three repeats per anchor (2× the
    spread), the 1.5× cap margin, the worst-geometry objective with mean coverage as tie-break, and
    `min_thickness_ratio` 0.35 / 1.0 in the screen. **Added by the user 2026-12-16, before any run:**
    the numerical-scheme check (step 7), solver robustness solved on all study geometries (12 from
    revision 5; step 8), the
    distance-shell check (step 9), the divergence fallback proposal, and the Phase 0 rotating-wheel
    task; then the weighting-robustness check (§5; the alternative weightings declared before
    Phase 2), the realised-y⁺ > 100 report (§3.4; whether it becomes a gate, before Phase 2), the
    `auto_gap` settings check (step 2 (b)), the inlet-turbulence probe (step 8; any change before
    Phase 2), and **the dependency order of the ten steps** (early solves in step 1, `auto_gap` in step
    2, repeatability moved from Phase 0 to step 6, scheme choice before robustness, the EV window check
    moved from Phase 0 to step 10); and, after the full settings audit, **seven more**: the widened step 3
    screen (16 settings in 32 runs, superseded by the 256-run design in revisions 7–8: two-pass on/off, layering gate, relaxed tier,
    `detectExtrusionIsland` and the four agreed layer settings added), layer stacks in steps 3–4
    (three from revision 5),
    the step 5 point-B rule, the wall function in step 7, the seven-setting step 9, the benchmark
    assumptions (listed in Phase 0, run in step 10 (a)) and the ignored `maxAlignedCells` key (§3.5);
    then **the order fixes**: point B confirmed on the EV car in the smoke tests, the hardest stack
    declared before step 1 with its noise measured there, final iteration caps set in step 5, step 6
    re-run if step 7 changes the numerics, the step 9 meshes checked against the bar, and the
    benchmark-assumption runs moved to step 10 (a). **Revision 5 (decided by the user 2026-12-16,
    before any run):** core-hours spent finding the settings are not a constraint on the research
    (preset budget windows, cost model and Pareto selection unchanged): Phase 1 covers all 12 study
    geometries and three layer stacks (point A, middle, hardest) with the hardest stack declared before
    step 1; 64-run screen (step 3; superseded by the 256-run design in revision 7) with a third-level follow-up for non-trivial effects;
    every setting that matters optimised (step 4) at 64 Sobol points on all 12 geometries and three
    stacks; step 6 five repeats (timing/cost kept); step 7 schemes/wall function on all 12 study
    geometries; step 8 robustness on all 12; step 9 full 2^7 factorial; Phase 2 initial design 256
    points, Phase 3 up to 12 batches and three finalist re-runs; step 2 budgets chosen safely past the
    plateau. The `max_surface_level` check is done (no point capped, §6 Phase 0); the layer-thickness
    reader and realised y⁺ > 100 share are implemented. **Revision 6 (decided by the user 2026-12-16,
    before any run):** the search measures the whole feasible Pareto front only — the predicted
    EV-car cost-range pool filter (Phase 2), the reserved window batches and the per-window finalist
    rule (Phase 3) are removed; front confirmation spans reported cost levels; the preset(s) are
    chosen at the end from the measured front by an explicit recorded owner decision (accuracy,
    robustness, wall-time/cost), with the budget windows kept as reporting bands. **Revision 7
    (2026-12-16, before any run; independent audit fixes):** step 3 is a 256-run design with all main
    effects and 120 two-factor interactions estimable and a frozen alias matrix (no 64-run
    resolution-V claim); held-out test cases removed from the preset decision and the preset(s)
    frozen before Phase 4; budget windows removed from the gates; scalar cost axis defined
    (64-core reference-node core-hours, frozen with Phase 2 rules); three stacks at point A sizes
    with hardest feasible y⁺ 51.8, 12 layers, 1.05 (surface_size unchanged); middle y⁺ 46, 10 layers,
    1.10; thin-stack-ratio experiment in step 1 at EV ratio grid 0.07–0.17; noise threshold T = 2×S
    with consistency rule and third-level follow-up; joint 64-point fallback for step 5; step 2
    plateau rule with single-count sweeps; step 6 rebuilt five-repeat design (cost 3,000–4,000
    core-h); step 7 2×2 scheme/wall-function design on 12 geometries; step 9 five geometries,
    640 solves, interactions in rule; LOGO proxy selection rule; Phase 2/3 mechanics list; tuning
    set frozen at 10 cases (Varney/new wing out of scope); cost/calendar arithmetic corrected
    (73,000–97,000 core-h Phase 1; 15–21 days at the full cap); bar rule 1 aligned with evaluator;
    tooling prerequisites listed; stale text swept. **Revision 8 (2026-12-16, before any run; second
    independent audit fixes):** r is confirmed as a pool filter only; the invalid point-A six-run
    probe is replaced by six candidate points spanning r 0.07–0.17 on EV + Zerihan + Tyrrell
    (18 mesh runs, ~100 core-h); force-noise S<sub>force</sub> defined from step 6 (five repeats on
    Ahmed 25° + EV at A/B, three repeats at point A on Tyrrell h/c 0.112, Zerihan datum h0158,
    Windsor nw), T<sub>force</sub> = 2×S<sub>force</sub>; main gate fixed at ESI minFaceWeight 0.05
    (Phase 0 checks used 0.02, recorded); step 3 follow-up restricted to main effects with a
    clear-positive/clear-null/borderline decision table; step 2 sweeps all five iteration budgets
    (276 runs, ~1,100 core-h); step 5 fallback triggers at A or B, cost 3,000–14,000 core-h
    re-estimated from measured A/B costs; isolated wheel test-only with RQ3 contingency; phase-4/5
    V&V operations defined (h=(V/N)^(1/3), u_num=GCI/Fs, u_input half-range/√3); front-confirmation
    mechanics and decision-record template defined; step 9 generator support, saturated factorial and
    failed-level rule defined; scalar-cost missing/failed rule and proposed numeric reference point
    (15 points, log 256 core-h); cost/calendar 74,000–95,000 core-h base, ~16–21 days at full cap;
    stale Varney/plan/draft/README text swept; tooling prerequisites updated. **Revision 9 (2026-12-17,
    before step 1; pre-step-1 pilot decisions from real runs):** the smoke and pilot cases listed in
    §6 *Pre-step-1 pilot* were run on the cluster (tooling/feasibility only; numbers not used by any
    scoring rule). Decisions before step 1: the **hardest stack** is changed from y⁺ 51.8 to **y⁺ 46,
    12 layers, expansion 1.05** (Windsor pilot: y⁺ 51.8 fails the bar there, 79.96 % coverage and
    46.81 % thickness built; y⁺ 46 clears it with margin, 85.80 % and 54.97 %, and remains harder
    than middle); **point B is re-picked** from `surface_size` 0.0016 to **0.0018** (EV car at the
    original B reached 18,914,882 cells before layering, outside the declared 8–18 M range; at 0.0018
    the EV car is inside the 10–15 M target and 8–18 M range, exact count in §6); the **four layer
    screening candidates are kept as declared** (0.5/0.8, 30/45, 90/130, 3/10: all built in the
    Tyrrell and EV pilot; `maxFaceThicknessRatio` 0.8 gave a mesh identical to 0.5 on both cases and
    `slipFeatureAngle` 45 a near-identical one, while `minMedialAxisAngle` 130 lost coverage and
    `nSmoothNormals` 10 raised EV coverage but lowered Tyrrell coverage and thickness — the screen
    decides their effects). Smoke results are recorded in §6. **Revision 10 (2026-12-17, before
    step 1; Audit 6 fixes):** step-3 manifest applies the 256 design rows and the artifact freezes
    factor→low/high levels; rotating-wheel smoke is a full-wheel domain and must be re-run; steps
    7–9 carry the frozen final settings and convergence monitor/end-time; mesh-stability refinement
    co-refines y⁺/stack (feasibility-preserving); V&V 20 conversion changed to `u_num = GCI/2` and
    validation criterion `|E| ≤ U_val = 2 u_val`; front confirmation is up to k = 3 × 8 = 24
    candidates with §10 cost updated; shipped presets must be confirmed/stable; noise fallback
    completed; Phase-2 pool filters declared; step-3/4 rules, caps/plateau, Phase-4 ladder, u_input,
    step-9 levels/failed rule, repeatability five distinct core counts, 96 GB point-B floor,
    README §10 and pilot-record cleanup fixed. **Still open:** approval of the design as a whole for
    running; the step 4 ranges (before step 4); the step 2(b) rules and step 7–9 second-level values
    (before their steps); the seven second levels of step 9 (before step 9); the scheme set and
    wall function (after step 7 and before step 8); the bracketing values of each benchmark
    assumption (before step 10); keeping or dropping the divergence fallback (before Phase 2, unless
    step 1 or 8 makes it mandatory); whether the realised y⁺ > 100 share becomes a gate (before
    Phase 2); the inlet-turbulence choice if the step-8 probe is below half the inlet value (before
    Phase 2); the two or three alternative weightings (before Phase 2); and running the
    cluster-side cells-inside-`gapLevel` check on real meshes (exporting `cellLevel` and ASCII
    `ccx/ccy/ccz` when a case diverges). The step-8 probe, the deterministic Phase-1 rule
    evaluators (`benchmarks/phase1_rules.py`), the `gapLevel` checker and the benchmark
    uncertainty/inlet-turbulence fields are implemented and tested in revision 10.
    `multiRegionFeatureSnap` is
    fixed per benchmark (multi-region STL cases true, single-region false, recorded; decided
    revision 10); the k-ω SST coefficients and §3.2 boundary conditions are fixed as declared in
    §3.2 (not open). The isolated wheel is test-only (decided revision 8; the EV car stays one
    solid, decided 2026-12-16); the Phase 2/3 mechanics are frozen with the Phase 2/3 rules; and
    the Zenodo deposit of the plan with these rules before step 1 (user's step; fallback: an
    annotated git tag on the commit holding them).

Every later phase still needs its own go-ahead after its rules are written.

## 13. Sources

- OpenFOAM v2606 (ESI), `tutorials/incompressible/simpleFoam/motorBike/system/` (`snappyHexMeshDict`, `meshQualityDict`, `fvSchemes`, `surfaceFeatureExtractDict`) and `etc/caseDicts/meshQualityDict`, gitlab.com/openfoam/core/openfoam, branch master, read 2026-12-14.
- Celik, I. B., Ghia, U., Roache, P. J., Freitas, C. J., et al. (2008). Procedure for estimation and reporting of uncertainty due to discretization in CFD applications. *J. Fluids Eng.* 130(7). doi:10.1115/1.2960953.
- ASME V&V 20-2009, Standard for Verification and Validation in Computational Fluid Dynamics and Heat Transfer (not yet read in full). <https://www.asme.org/getmedia/692ee706-d396-49fd-b62c-d8e3de655a27/21356.pdf>
- NIST IR 8298 (2020), *A Summary of Industrial Verification, Validation, and Uncertainty Quantification Procedures in Computational Fluid Dynamics* (standard-uncertainty conversion `u_h = GCI/k%`, k = 2 for 95 % Gaussian; checked 2026-12-17). <https://nvlpubs.nist.gov/nistpubs/ir/2020/NIST.IR.8298.pdf>
- *J. Fluids Eng.* editorial policy on the control of numerical accuracy (Roache, Ghia & White 1986, and later revisions). <https://qa12.asme.org/wwwasmeorg/media/ResourceFiles/Shop/Journals/JFENumAccuracy.pdf>
- Xing, T., & Stern, F. (2010). Factors of safety for Richardson extrapolation. *J. Fluids Eng.* 132(6) (details to confirm when read).
- Ashton, N., et al. (2024). DrivAerML. arXiv:2408.11969. <https://arxiv.org/abs/2408.11969>
- BETA CAE, AutoCFD 1 Case 2a meshing. <https://autocfd1.s3.eu-west-1.amazonaws.com/Presentations/BETA-CAE-Case2aMeshing.pdf>
- Fotiadis et al., BETA CAE OpenFOAM DrivAer study. <https://www.beta-cae.com/events/c6pdf/3B_2_Fotiadis.pdf>
- Altair ultraFluidX best practice, refinement zones for passenger vehicles, 2022 documentation (read 2026-12-14). <https://2022.help.altair.com/2022/vwt/topics/solvers/ultraFluidX/bp_refinement_zones_passenger_vehicles_r.htm>
- Altair ultraFluidX best practice, wind tunnel setup (returned 404 on 2026-12-14; value unverified). <https://help.altair.com/vwt/topics/solvers/ultraFluidX/bp_wind_tunnel_setup_r.htm>
- Autodesk CFD, external incompressible flow. <https://help.autodesk.com/cloudhelp/2023/ENU/SimCFD-UsersGuide/files/GUID-4EED9E6E-A694-4505-9502-8D9CC42A5EC2.htm>
- Ansys Fluent theory guide, y⁺-insensitive wall treatment for ω-based models. <https://ansyshelp.ansys.com/public/Views/Secured/corp/v251/en/flu_th/section_kbf_dl4_vvb.html>
- SimScale forum, buffer-layer y⁺. <https://www.simscale.com/forum/t/can-i-expect-accurate-turbulence-modelling-if-my-y-is-in-the-buffer-layer/96852>
- Flexcompute Flow360, wall model case study. <https://docs.flexcompute.com/projects/flow360/en/beta-v2.0/caseStudies/WallModel/WallModel.html>
- Balandat, M., et al. (2020). BoTorch: a framework for efficient Monte-Carlo Bayesian optimization. *NeurIPS 2020*.
- Daulton, S., Balandat, M., & Bakshy, E. (2021). Parallel Bayesian optimization of multiple noisy objectives with expected hypervolume improvement. *NeurIPS 2021*.
- Knowles, J. (2006). ParEGO: a hybrid algorithm with on-line landscape approximation for expensive multiobjective optimization problems. *IEEE Trans. Evol. Comput.* 10(1), 50–66.
- Ament, S., Daulton, S., Eriksson, D., Balandat, M., & Bakshy, E. (2023). Unexpected improvements to expected improvement for Bayesian optimization. *NeurIPS 2023*.
- Joseph, V. R., Gul, E., & Ba, S. (2015). Maximum projection designs for computer experiments. *Biometrika* 102(2), 371–380.
- Joseph, V. R., Gul, E., & Ba, S. (2019). Designing computer experiments with multiple types of factors: The MaxPro approach. *Journal of Quality Technology*, doi:10.1080/00224065.2019.1611351 (multi-type criterion; checked 2026-12-17).
- Loeppky, Sacks & Welch (2009) — as cited in `preset_bayes_search.md`. Snoek et al. (2012) and Ginsbourger et al. (2010) were considered in earlier drafts and are no longer used.
- Ruhrmann & Zhang (2003); Senior (2002) — as cited in `preset_bayes_search.md`.
- Varney, M., Passmore, M., Wittmeier, F., & Kuthada, T. (2020). DrivAer experimental aerodynamic dataset, Loughborough University, CC BY-NC 4.0. <https://figshare.com/articles/dataset/DrivAer_Experimental_Aerodynamic_Dataset/12881213>
- McManus, J., & Zhang, X. (2006). *J. Fluids Eng.*, doi:10.1115/1.2175158 (compares with the Fackrell wheel data; title and volume to confirm when read).
- Not yet obtained, to read in Phase 0: ERCOFTAC Best Practice Guidelines (Casey & Wintergerste 2000; sold by ERCOFTAC) and SAE J2966.

## 14. Audit record

**Audit 1 (2026-12-14).** An independent reviewer (a fresh agent with no context from the
planning conversation, read-only) checked the revision-1 draft against the repository and the
cited sources. Its repository claims were re-checked before any change (presets override,
layering-gate overlay, metre-floored wake padding, `auto_gap` default, grid-study ratio from
background cells, no porous-media support: all confirmed). Findings and what changed:

| Finding | Severity | Change in revision 2 |
| :--- | :--- | :--- |
| Mesh error can cancel turbulence-model error when tuning against data | critical | §1 risk statement; mesh-stability gate on finalists (§6 Ph3); numerical-error labelling (§7); extrapolated values reported |
| Surface size in metres is not portable across model scales | critical | all sizes relative to L (§3.4); Reynolds-number and component-scaling limits (§9) |
| Cost 3–5× the approved budget | critical | §10 rewritten with assumptions and options; user decision required |
| "Test" cases were seen before or are in-family | critical | test set = diffuser and wheel only; others relabelled in-family; Phase 1 excludes test geometries (§4, §3.2) |
| Varney DrivAer: asymmetric, porous radiator, no CAD, tunnel domain | major | feasibility check before costing or counting (§4); full model if built |
| V&V 20 incomplete (u<sub>input</sub>, standard vs expanded uncertainty, fit vs validation) | major | §6 Ph4–5 |
| Selection bias and run noise | major | repeatability runs (Phase 1 step 6), GP noise term, finalist repeats, tie band, node-normalised budget (§6, §8) |
| Bayesian optimisation vs Sobol claim unsound | major | claim dropped; optional labelled in-silico replay (§6 Ph3) |
| Leave-one-group-out optimistic, threshold missing | major | described as selection-only; threshold frozen with Phase 3 rules (§6 Ph5) |
| No outcomes or analysis plan; pre-registration after Phase 1 | major | §7 added; deposit before Phase 1 (§6, §11) |
| Score ignores `fast`'s trend promise; Tyrrell C<sub>L</sub>-only rule and non-converged runs undefined | major | trend score, C<sub>L</sub>-only note, non-converged rule (§5) |
| Settings missing from the four groups | major | §3.2 and §3.3 completed |
| Preset table silently overrides tutorial values | major | explicit overrides and dictionary check (§3.2, §6 Ph0) |
| Layering gate no longer relaxes non-orthogonality | major | stated explicitly (§3.3) |
| y⁺ claims overstated; Ansys misattributed | major | §3.4 reworded; realised y⁺ distribution reported |
| Grid ladder infeasible near the y⁺ edge; ratio from background cells | major | ladder coarsened from the preset, per-rung feasibility, h from realised cells (§6 Ph4) |
| Strength labels too strong | major | relabelled (§3.2) |
| Mixed-variable GP and Sobol details | major | §6 Ph2–3 |
| Minor: §13 missing, Windsor TI exception, discard reasons per round, domain rule scope, base-cell rounding, stop rule on predicted score, citations, literature review, symmetry reference, NC licences | minor | all fixed in place |

**After the audit (2026-12-14):** the user chose one multi-objective search with a Pareto front
(§6, §10) over the two-search design; the hypervolume stop rule and qNEHVI acquisition (BoTorch, in an Apptainer
container on the cluster, also decided that day) replace the
single-objective rules. That design was audited separately (audit 2, below).

Not adopted as written: the reviewer's suggestion of a numerical-error penalty in the objective
itself is replaced by the finalist mesh-stability gate, which costs less and is simpler to
pre-register.

**Audit 2 (2026-12-14), the multi-objective search design.** A second fresh, read-only
reviewer checked the design added after audit 1, against the plan, the earlier run logs and
BoTorch's source and documentation. The budget evidence was re-checked before any change
(`search_fast_r2.md`: `c09` 1.66 M cells, 0.74 h; c05 and c01 2.55–2.60 M cells, 1.17–1.18 h on
the slower node; confirmed). The BoTorch API findings were taken from the reviewer's reading of
the library source and are to be confirmed in the Phase 0 dry run.

| Finding | Severity | Change in revision 3 |
| :--- | :--- | :--- |
| `fast` window may be empty; cells alone do not predict wall time | critical | wall-time/cost bands reported on the front (revisions 6–7); reference node; bands not gates; preset chosen at the end |
| Cost was a prediction from other geometries | critical | DrivAer meshed for every point; cost a frozen deterministic function; log cost (§6) |
| Search error and `fast` selection score differed | critical | one search error (primary + w × trend) for all presets (§5) |
| Infeasible y⁺ cannot be excluded inside BoTorch's mixed optimiser | major | feasible candidate pool, discrete optimisation (§6) |
| Linear-cost hypervolume misplaces samples | major | log cost, bounded cell range, one reserved batch per window (§6) |
| Noise fixed to repeat variance understates mesh jumps | major | learned noise with that variance as lower bound; LOO calibration (§6) |
| qNEHVI superseded by its log form | major | qLogNEHVI, Ament et al. 2023 (§6, §13) |
| No native classifier for the failure constraint | major | two routes tested in Phase 0, one frozen; failure defined per point (§6) |
| Reference point and stop rule unreliable under noise | major | domain-based reference point; posterior-mean hypervolume; noise-based threshold; core-hour cap (§6) |
| Spend not controlled by the acquisition | major | frozen core-hour cap, spend per batch (§10) |
| Averaging with one repeat keeps the winner's curse | major | rank on two fresh runs only; tie band from repeat SD; bias estimate reported (§6) |
| RQ2 indices trivial over the whole range; inputs dependent | major | indices per window, Shapley effects, posterior-sample intervals (§7) |
| Minor: integer handling, Sobol replacement, "jointly" wording, reproducibility claim, stale text, leave-one-group-out re-derivation, tuning set frozen before Phase 2 | minor | fixed in place (§6, §8, §13); the tuning set, including the Varney decision, is frozen before the Sobol design |

**After audit 2 (2026-12-14), audited in audit 3 below:** budget windows decided (wall time binds, §6);
near-wake level and length made relative, the length searched over about 0.5–2 L (§3.4);
RapidFOAM-only settings declared (§3.3); the ground-gap box added as a 10th searched setting
(§3.4), with distance shells, the wake-box start and fixed-floor refinement declared (§3.3).

**Audit 3 (2026-12-14, clean subagent, changes since audit 2 only).** 2 critical, 12 major,
7 minor. Repo and geometry claims re-checked before fixing.

| Finding | Severity | Fix |
| :--- | :--- | :--- |
| Ground-gap box undefined where the lowest point is the ground (stilts, pins, wheels, plinths) | critical | box defined from named body parts; supports split into own STLs; not applied on the wheel (§3.4) |
| Box would switch on for Tyrrell freestream (0.75 m above a moving ground), adding millions of cells | critical | applied only when min gap / L<sub>f</sub> < 0.5 (§3.4) |
| Wake length "/ L" does not match the code, which multiplies L<sub>f</sub> | major | stated in L<sub>f</sub>, range 0.5–3, total box length stated (§3.4) |
| Benchmarks carry tuned mesh keys that would override the search | major | stripped in Phase 0, override asserted (§6) |
| Distance-shell row mixed two rules | major | one rule in bulk-surface cells and level offsets (§3.3) |
| Floor refinement: Ahmed missing; ground-gap box changes floor cells | major | Ahmed added; floor under the body declared part of the setting (§3.3, §3.4) |
| y⁺ estimate switches to laminar Blasius on Tyrrell only | major | turbulent branch forced for the study; attribution marked to confirm (§3.3) |
| Budget evidence confounded by node type; `fast` 3–5 M target unreachable on the slower node | major | nodes stated, target expectation revised, reference node added to §12 (§6) |
| Wall time not measurable as written; §6 and §8 freeze points disagree; one cost fit for two core counts | major | budget-run protocol; one freeze point (Phase 2); cost fitted per core count with a standard-size run (§6, §8) |
| Pool filtered on undefined "predicted cells" | major | frozen cell-count model from DrivAer snappy-only meshes (§6) |
| Ground-gap range had no "off" | major | "off" added as a value (§3.4) |
| Offsets "below the finest level" ambiguous; most faces sit at l0 | major | l0 = l1 − 1 fixed; wake and ground-gap offsets from l0, edge from l1 (§3.4) |
| Underside varies along the body; one box from the lowest point misses ramps | major | box top at the highest underside point, capped (§3.4) |
| 10 dimensions, 64 points; Sobol order lost after filtering | major | MaxPro selection from the 256-point pool (revisions 5/7); limit stated (§9) |
| Wrong line cites for the 0.6 start; "full-span wing"; Altair wording; shipping decision; freeze points; ground_z reuse | minor | fixed (§3.3, §3.4, §12) |

**Audit 4 (2026-12-16, independent research-methodology audit subagent, read-only; revision 5–6 plan).**
2 critical, 18 major, 6 minor findings, all applied in revision 7 before any Phase 1/2 result. The
critical findings were the impossible 64-run resolution-V 16-factor claim (replaced by a 256-run
resolution-V design, matrix and alias matrix to be frozen before step 3) and the use of held-out test cases in the end-of-study preset
decision (removed; the preset(s) are frozen before Phase 4). Major findings fixed in revision 7:
budget-window/gate contradiction, undefined scalar cost axis, hardest-stack confounding by
`surface_size`, missing thin-stack-ratio experiment design, undefined step 5 fallback, noise/
multiplicity definitions, stale repeatability design/cost, Phase 1 and §10 arithmetic/units,
tuning-set not frozen (Varney/new wing made future work), step 9 on only three geometries,
undefined LOGO proxy, Phase 2/3 mechanics list, code-plan gaps, bar rule 1 vs evaluator,
anchor ambiguity, stale revision-4/5 text. Verified independently: `max_surface_level` check, the
thickness and y⁺>100 readers, feasibility of point A/B/middle stacks and of the hardest corner
(`surface_size` 0.0034 / y⁺ 80, withdrawn as a stack), EV/motorBike geometry facts.

**Audit 5 (2026-12-16, fresh independent research-methodology audit subagent, read-only, web search
allowed; revision 7 plan + code).** 1 critical, 15 major, 2 minor findings, all applied in revision
8 before any Phase 1/2 result. Critical: the r experiment could not work (r is a pool filter, not a
generator setting; six point-A runs identical and ratios outside 0.07–0.17) — replaced by the
candidate-point boundary experiment. Major: force-noise S undefined for steps 7/9 (defined with
additional step-6 repeats); minFaceWeight contradiction (fixed at ESI 0.05); bar rule 1 evaluator
implementation gap (specified as prerequisite with tests); step-3 follow-up cost omitted interactions
(follow-up restricted to main effects with decision table); step 2 missing cap sweeps (added);
step 5 fallback/cost gaps (trigger A or B, re-estimate from measured costs); tuning/test-case
conflict (isolated wheel test-only, RQ3 contingency); §10 arithmetic/terminology/missing-cost
(arithmetic corrected, missing-cost rule, numeric reference point); front-confirmation mechanics
(defined); step 9 missing generator options/saturated design/failed-level rule (defined);
V&V definitions (defined); stale text/data (swept or listed as prerequisites); auto_gap detection
implementation (prerequisite); step 2/4/7 operational ambiguities (specified). Web-verified: a
regular 256-run resolution-V design for 16 factors exists (optimal binary [16,8,5] code; rank 137
orthogonal model matrix) and 256 is the minimum regular run count; BoTorch MixedSingleTaskGP and
qLogNEHVI, Daulton 2021, Ament 2023, MaxPro 2015, Loeppky 2009, Celik 2008, ASME V&V 20 conventions,
OpenFOAM v2606 tutorial values/ESI gate/k-omega SST coefficients/Spalding wall function; MaxPro
implementation is a greedy heuristic (labelled).

**Audit 6 (2026-12-17, fresh independent three-reviewer audit, read-only, plus online source
verification and local code/arithmetic checks; revision 9 plan + code + pilot artifacts).** Four
critical, major and minor findings, all applied in revision 10 before step 1 (no Phase 1 result
existed; pilot numbers only). Critical: step-3 manifest ignored the 256 design rows and the artifact
lacked factor→level mapping; rotating-wheel smoke was generated as a half model (symmetry on the
lateral face; forces doubled; must be re-run); solved steps 7–9 ignored the frozen convergence
numbers/final settings and hard-coded 800 iterations; mesh-stability refinement made about half the
feasible pool fail y⁺ buildability (now co-refines y⁺/stack and rejects infeasible refinements).
Major fixes: manifest propagation of step-2/3/final settings; step-5 point-B fallback uses B; step-7
separate grad(U)/grad(k)/grad(ω) schemes and defined current U scheme; step-9 l0=l1 levels,
far-wake bit and bulk_level_offset frozen; V&V 20 conversion `u_num = GCI/k95` (k95=2) and validation
`|E| ≤ U_val = 2 u_val`; front confirmation k=3 per cost level (up to 24) and §10 arithmetic;
shipped presets restricted to confirmed/stable candidates; noise fallback hierarchy; Phase-2 pool
`cells_per_length` filter declared (21.9 % of cube); complete step-3 decision table and step-4
objective/ties; cap/plateau rules; Phase-4 ladder feasibility/fallback and `u_input` propagation;
repeatability five distinct core counts 16/24/32/40/48; 96 GB point-B memory floor; draft layering
nSmoothScale 4; EV prepare script checksum enforced; `auto_gap` gapLevel caveat, step-8 probe and
benchmark reference uncertainty fields listed as prerequisites; README §10 and stale
documentation/pilot-JSON cleanup. Web-verified: OpenFOAM v2606 `minMedialAxisAngle` and ESI
`meshQualityDict` (65/20/4/80, minFaceWeight 0.05), `motorBike` tutorial layer values, BoTorch
`MixedSingleTaskGP`/`qLogNEHVI`, MaxPro criterion, Celik et al. (2008), NIST IR 8298 `u_h = GCI/k`
with k=2. Local verification: step-3 artifact rank 137 orthogonal, min defining-word weight 5;
manifest counts; pilot JSON numbers; no private geometry tracked. Revision 10 also implements and
tests the step-8 inlet-turbulence probe, the deterministic Phase-1 rule evaluators
(`benchmarks/phase1_rules.py`) and the `gapLevel` cell-level checker (accepting the cluster
`cellLevel` / ASCII `ccx/ccy/ccz` export; missing export reports `needs_cluster_check`), and the
structured benchmark uncertainty and inlet-turbulence fields in every `reference.json`. Remaining
items before their steps: running the gap-level export/check on real diverged meshes; floor
refinement claim withdrawn.
