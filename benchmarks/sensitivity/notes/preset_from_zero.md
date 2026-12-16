# Preset rebuild from zero: study plan

**Status: approved by the user 2026-12-14 (revision 4, after three independent audits, §14). Search
design and compute decided 2026-12-14 (one multi-objective search, §6 and §10). Nothing is built,
generated or run. Decisions 2–7 in §12 are still open and are settled before the rules they feed are
frozen.** It replaces the round 3 plan (`preset_bayes_search.md`), which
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

- **RQ1.** For a fixed cost budget, which mesh settings give the most accurate forces across
  different kinds of body, judged against wind-tunnel data?
- **RQ2.** Which settings matter, and which can be left at best-practice values?
- **RQ3.** How accurate are the chosen presets on a kind of body they were not tuned on?

Budgets (approved 2026-12-08; on 2026-12-14 the user decided that **wall time is the hard limit**
and the cell ranges are targets, §6):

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
therefore (a) gates finalists on mesh stability before selection (§6, Phase 3), (b) estimates
numerical uncertainty for every chosen preset (Phase 4), (c) labels any agreement smaller than
the numerical uncertainty as such rather than as accuracy (§7), and (d) reports extrapolated
(fine-mesh limit) values next to the preset values.

## 2. What "from zero" means

**Kept** (infrastructure, not results): the benchmarks and their reference values
(`benchmarks/README.md` §5), the case generator, the scoring code, the gates, the budget case
(DrivAer half-car), and the honesty rules (rules fixed before runs, missing values fail,
deviations logged).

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
| Turbulence model | k-ω SST | Common RANS choice for external aero (citation to find in the Phase 0 literature review). Physics is not fitted to data: calibrating a model to the data it is judged on hides its errors | P until cited |
| Wall treatment | `nutUSpaldingWallFunction`, `kqRWallFunction`, `omegaWallFunction` | Spalding's law covers the whole inner layer; buffer-layer advice: §3.4 | P |
| Convection, k and ω | `bounded Gauss limitedLinear 1` | The JFE policy requires artificial viscosity to be "assessed and minimized"; the tutorial's first-order `upwind` is not followed. The same policy counts blended or limited schemes as first-order unless shown otherwise, so the policy supports the requirement, not this value: the observed order from Phase 4 is the demonstration | P (requirement S) |
| Gradient | `cellLimited Gauss linear 1` for U, k and ω | Tutorial limits `grad(U)` only; RapidFOAM also limits k and ω for robustness | D (U), P (k, ω) |
| Laplacian / snGrad | `Gauss linear limited corrected 0.5` / `limited corrected 0.5` | Tutorial uses `corrected`; the limiter is kept for meshes near 65° non-orthogonality | P |
| Linear solvers, SIMPLEC, relaxation, non-orthogonal correctors | current values: p GAMG (DICGaussSeidel, tol 1e-7, relTol 0.01); U PBiCGStab (DILU, tol 1e-8, relTol 0.01); SIMPLEC (`consistent` on); relaxation p 0.7, U 0.7, k 0.5, ω 0.5; 2 non-orthogonal correctors; `wallDist` meshWave; potentialFoam initialisation | Change run time and robustness, not the converged answer, if iterative convergence is shown (Celik et al. 2008 require it before any error estimate) | P (convergence requirement S) |
| Iterative convergence | block-average rule (§6, decided 2026-12-15; numbers frozen before Phase 2) | Celik et al. 2008; JFE policy | S |
| Mesh quality gate, main pass | ESI `etc/caseDicts/meshQualityDict`: maxNonOrtho 65, maxBoundarySkewness 20, maxInternalSkewness 4, maxConcave 80, minVol 1e-13, minTetQuality 1e-15, minDeterminant 0.001, minFaceWeight 0.02 (tutorial override), minVolRatio 0.01, minTwist 0.02; nSmoothScale 4, errorReduction 0.75 (tutorial) | ESI defaults and tutorial | D |
| snappyHexMesh snapping | nSmoothPatch 3, tolerance 2.0, nSolveIter 30, nRelaxIter 5, nFeatureSnapIter 10, explicitFeatureSnap true, implicitFeatureSnap false, multiRegionFeatureSnap false | Tutorial | D |
| snappyHexMesh refinement | nCellsBetweenLevels 3, resolveFeatureAngle 30, feature-edge includedAngle 150, minRefinementCells 10 | Tutorial | D |
| Layer-addition controls | featureAngle 60, slipFeatureAngle 30, nGrow 0, nSmoothSurfaceNormals 1, nSmoothNormals 3, nSmoothThickness 10, maxFaceThicknessRatio 0.5, maxThicknessToMedialRatio 0.3, minMedialAxisAngle 90, nBufferCellsNoExtrude 0, nRelaxIter 3, nLayerIter 50 | Tutorial (its 1-layer, ER 1.0 stack never exercises these on a multi-layer stack) | D (weak) |
| Domain size, open-road bluff bodies and the car | about 5 L upstream, 10 L downstream, sides and top set so blockage ≤ 0.5 % | Autodesk (5–10 lengths upstream, 10–20 downstream); DrivAerML (blockage ≈ 0.25 %; a DDES study on a 160 M-cell ANSA mesh, so weaker evidence for a RANS preset); Altair (≈ 0.5 %, with 5 L upstream, 10 L downstream; the page moved and is live again at `help.altair.com/vwt/topics/solvers/ultraFluidX/bp_wind_tunnel_setup_r.htm`, found 2026-12-15); a general CFD manual (Dlubal: < 1 % for a single body, never above 2–3 %). **Done in code (2026-12-15):** `domain.blockage` 0.005 with `domain.upstream_factor` 5 and `downstream_factor` 10 (study `fixed_overrides`); the walls move out by the same clearance on each side and the top. The factor-sized domain it replaces blocked 3.5 % (Ahmed half model) and 3.0 % (DrivAer half car). To keep the far field affordable the background mesh is graded (below) | V |

The domain rule does not apply to benchmarks modelled in their tunnel (Windsor, Varney DrivAer)
or to the full-span tunnel wings, whose domains follow their experiments (`benchmarks/README.md`).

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
benchmarks (Ahmed body and stilts, the wings) set it true, and the study leaves it to them; this
is for the user to decide with the Phase 1 rules.

**Check before these are frozen (Phase 1).** The §3.2 values are meshed once, without a solve,
on the **tuning** benchmarks, the DrivAer budget case and the team's car (not on the test cases,
§4). A value is replaced only if a rule frozen before Phase 1 fails (for example a fatal mesh
error, or layer coverage below a set threshold on any of those geometries). The replaced
setting then joins §3.4 and the change is logged.

### 3.3 Project choices without a published source (fixed and declared)

| Setting | Value | Why |
| :--- | :--- | :--- |
| Two-pass meshing (`layers.two_pass`) | on | RapidFOAM-specific; no published equivalent |
| Layering-pass quality gate | main gate (§3.2) overlaid with `LAYERING_LIMITS` (`meshing/quality.py:129`): maxNonOrtho 65 (no relaxation once the main gate is ESI's 65), maxBoundarySkewness 22, maxInternalSkewness 5, other keys as the main gate. The exact values are printed into the Phase 1 rules | Bounds the final mesh quality. Changing the main gate changes this tier, so the resulting values are stated rather than "current" |
| Relaxed in-iteration tier | `RELAXED_LIMITS` (`meshing/quality.py:56–69`) | snappyHexMesh fallback during its quality loop |
| `min_thickness_ratio` | 0.35 | Keeps partial layer stacks instead of dropping them (`config.py:230–233`). It is the main coverage lever, so Phase 1 reports coverage with it; if a Phase 1 rule fails, it moves to §3.4 |
| Other layer settings outside the tutorial | nRelaxedIter 20, nMedialAxisIter 10, nSmoothDisplacement 0, detectExtrusionIsland true, `y_plus_fit` off, ground layers off | Current values; `y_plus_fit` off because the search rejects infeasible y⁺ instead (§3.4) |
| Automatic gap refinement (`auto_gap`) | on (default, `meshing/params.py:296`) | Resolves narrow gaps; mesh-changing, reported in Phase 1 |
| Distance shells, far-wake level and length | one frozen rule: shell distances in **bulk-surface cells** and shell levels as offsets from l0 (two shells, at l0 − 1 and l0 − 2), so they follow the searched sizes. The current code stores them as base-cell multiples at absolute levels (`meshing/presets.py`, applied at `meshing/params.py:106`), which do not follow a searched level depth, so Phase 0 changes this for the study. Far-wake length: one multiple of L<sub>f</sub> for every case (the benchmarks' own factors are stripped, §6) | Not searched, to keep the space small, so RQ2 cannot test them (a stated limit, §9). On thin gaps (Tyrrell h/c 0.112, 25 mm) the shells already fill the gap, so the ground-gap box adds little there; that is a finding to report, not to tune. Car guidance (Altair) offsets about 4 surface cells around the body; for cars only, so not adopted as a value |
| Near-wake box start | 0.6 L<sub>f</sub> along the body (`meshing/params.py:214, 218`), hard-coded | RapidFOAM-specific; matters less once the ground-gap box (§3.4) refines the front of the gap. Declared |
| Floor refinement on fixed-ground benchmarks | defined per benchmark (Ahmed ×4, Windsor, Varney DrivAer, DrivAer budget case), identical for every combination except where the ground-gap box covers it (§3.4) | A fixed tunnel floor grows a boundary layer a moving ground does not. It belongs to the benchmark set-up (§3.1), not the preset, because the team runs with a moving ground. Set when each benchmark is built, before Phase 2 |
| Wake-box side and top padding | `max(floor, fraction of the body)`, with the floors 0.10, 0.15, 0.20, 0.25 **× the flow-direction length** (`mesh_params.wake_padding_floors: "relative"`, decided 2026-12-15, user) | The metre floors (RapidFOAM's default) set the padding on every Ahmed case and never on DrivAer, so one preset meshed small and large models in different proportions. Relative floors keep Ahmed almost unchanged (L<sub>f</sub> 1.04 m) and widen DrivAer's boxes (near box sides 0.30 → 0.46 m, far box roof 0.57 → 1.15 m) |
| First-layer thickness from y⁺ | flat-plate estimate with Re on the **whole model's flow-direction length** (`meshing/layers.py:118–135, 231–235`); for the study the **turbulent branch** C<sub>f</sub> = 0.026 Re<sup>−1/7</sup> is used for every case | The code switches to the laminar Blasius mean C<sub>f</sub> below Re 5 × 10⁵. Tyrrell (Re ≈ 4.9 × 10⁵ on its 0.25 m length) would take that branch and Zerihan (≈ 7.5 × 10⁵) the other: C<sub>f</sub> jumps about 2× at the switch, so the same y⁺ target would mean a first layer about 1.4× thicker on Tyrrell, although every run is fully turbulent. Forcing the turbulent branch (a study option, off by default) makes the searched y⁺ mean the same thing in every family. The correlation is the 1/7-power-law skin friction (attribution to confirm, e.g. White, *Viscous Fluid Flow*). Using one length for the whole model is RapidFOAM's choice; the realised y⁺ (§3.4) shows its effect |
| Two reference lengths | sizes use the **longest extent L** (`cells_per_length`); the y⁺ estimate and the wake lengths use the **flow-direction length L<sub>f</sub>** of the combined bounding box | For a car both are the car length. For the half-span wings L is the span and L<sub>f</sub> the endplate length (0.25 m against a 0.2234 m chord on Tyrrell). Declared so a reader can reproduce both |
| Force-convergence stop and divergence guard | RapidFOAM's monitor (`runtime/convergence_monitor.py`): current values threshold 0.5 %, window 200, minimum 300 iterations; divergence guard ×50 over 50 iterations | RapidFOAM-specific. Earlier rounds found the lift test never passes on Ahmed 0° and 12.5° although the forces have settled (`search_fast_r2.md`, deviation 5), so the criterion is re-set and frozen before Phase 2 (§5, §6) |
| Wheel contact patch | RapidFOAM's optional contact plinth (`wheels.contact.plinth`, `config.py` wheels block) or none | Only for the isolated-wheel test case. Chosen from the reference paper's set-up when the case is built, before any run of it (test cases are never tuned, §4) |
| Background-mesh grading | **Open-road 0.5 %-blockage cases** (Ahmed ×4, DrivAer): `grading: "core"`, `grading_ratio: 8` (cubic background cells over everything snappy refines plus 4 padding cells, graded outward on all three axes to 8× base cell, per-cell growth $\beta \le 1.11$, capped at $\le 1.20$). **Compact explicit-tunnel cases** (Tyrrell ×2, Zerihan ×3, Windsor): `grading: "off"` (uniform). **Decided 2026-12-16 (user)** after the full DrivAer, EV, Tyrrell and Ahmed grading checks (§6): cuts 61–72 % of final cells and 4.6× Ahmed solve core-hours against uniform on 0.5 % domains while keeping body cells cubic | P (cost) |
| RapidFOAM automations kept **off** | `auto_size` (feature-based surface levels), `auto_feature_angle`, per-surface level overrides, `y_plus_fit` | Off by default (`meshing/params.py:94, 119`); each would change the mesh in ways the search does not control. Listed so nothing is implicit |
| Inlet turbulence where a benchmark does not publish one | 0.5 % intensity, viscosity ratio 10 | Typical low-turbulence tunnel. Exception kept from the existing benchmark: Windsor uses 0.2 % (`benchmarks/README.md` §3.9) |
| Free-transition benchmarks (Zerihan wings) | run fully turbulent | RapidFOAM has no transition model; reported as model-form error, not tuned away |
| Symmetry plane for bodies and cars | half model where the geometry is symmetric (Phase 0 check) | Matches how the presets are used and halves the cost. A symmetry plane forces a symmetric mean flow while real bluff-body wakes can switch between asymmetric states, so its error is measured (Phase 5). Asymmetric geometry (for example Varney's DrivAer underside) runs as a full model |

### 3.4 Searched (no source gives a number)

Ranges are provisional and frozen with the Phase 2 rules. **All sizes are relative to the
model's reference length L** (its longest extent, as `cells_per_length` uses today), so that a
preset carries over to a new geometry the same way the shipped presets do: a preset is applied
to a new model by multiplying its relative sizes by that model's L.

| Setting | Type, proposed range | Note |
| :--- | :--- | :--- |
| Finest surface cell size / L | continuous | snappyHexMesh halves cells per level, so surface size = base cell ÷ 2<sup>level</sup>. The search draws surface size and level depth and derives the base cell (`mesh_params.base_cell_size`), which is rounded to 0.1 mm and per block axis (`meshing/params.py:279`, `meshing/grading.py:94`): realised sizes are recorded |
| Level depth (base cell to finest surface cell) | integer, from the budgets | with the surface size it fixes the base cell and far field |
| Edge refinement level | integer, relative to the finest surface level l1 | |
| Near-wake level | integer, **levels relative to the bulk surface level l0** (0 to −2: wake cells 1×, 2× or 4× the bulk surface cell) | `surface_level` is a pair [l0, l1]; l1 is reached only where curvature exceeds `resolveFeatureAngle`, so most body faces sit at l0. The study fixes l0 = l1 − 1, as every shipped preset does, and states the offset against l0. Altair's car guidance puts the wake about one level below its body-offset zone; its cells are far finer than `fast` affords, so the ratio is not assumed to carry over |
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
  stilts, Windsor pins), wheels and plinths are excluded. Ahmed's stilts are already their own STL;
  Windsor's pins were split out in Phase 0, and its force still includes them.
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
and 0.17 (worked); it is measured in Phase 1 with mesh-only DrivAer runs at ratios across that
interval, holding the other settings of a working point, and frozen with the Phase 1 rules as the
smallest ratio at which layer coverage stays near the working cases'. Loosening `minFaceWeight`
instead was not taken: mesh-quality limits are fixed by best practice (§3.2).

**Initial-design spread (finding, trial pool).** The greedy maximin pick of 64 points from the
trial pool favours the ends of each range: level depth 3/4/5/6 got 25/13/5/21 points, layer counts
3, 11 and 12 got 13, 11 and 14 while 6 got 1. One-dimensional balance matters for the per-setting
effects of RQ2; a criterion that also spreads each projection, such as MaxPro (Joseph, Gul & Ba
2015), replaces it (decided 2026-12-15, §6 Phase 2).

### 3.5 No effect on the converged result (not part of the study)

Write interval and purge, field reconstruction, extra output fields (wall shear stress, y⁺,
vorticity), processor count and decomposition method (scotch), SLURM settings, monitor polling
interval. Processor count and decomposition are recorded per run because they can change the
snappyHexMesh mesh slightly; their effect is what the Phase 0 repeatability runs measure.

## 4. Benchmarks

Three roles. **Tuning** cases are scored by the search. **Test** cases answer RQ3: no setting,
range, rule or decision in this study is based on any run of them before Phase 5, and they are
not meshed in Phase 1. **In-family checks** are extra cases of tuning families; they test
interpolation, not RQ3. The **budget** case only checks cost.

| Role | Family / group | Cases | Status |
| :--- | :--- | :--- | :--- |
| Tuning | Ahmed body | 0°, 12.5°, 25°, 35° | built |
| Tuning | Single wing in ground effect (Tyrrell 026) | free air (scored on C<sub>L</sub> only), h/c 0.112 | built |
| Tuning | Double-element wing (Zerihan) | datum h/c 0.158 and 0.395, low flap h/c 0.395 | built |
| Tuning | Windsor body | square-back, no wheels | built |
| Tuning, pending feasibility | DrivAer, Varney 2020 (Loughborough, CC BY-NC 4.0) | up to three rear shapes | **feasibility check first** (below) |
| Tuning, pending search | a wing from a source other than the Tyrrell 026 section | — | to search for; if none has usable geometry and data, logged and dropped |
| **Test** | Diffuser body in ground effect (Ruhrmann & Zhang 2003) | diffuser angles chosen from the paper before any run | to build |
| **Test** | Isolated wheel (Fackrell; McManus & Zhang 2006) | rotating wheel on a moving ground | to build if data and geometry can be obtained; RapidFOAM's rotating-wheel support to be checked on the case first |
| In-family check (previously seen) | Tyrrell h/c 0.224 and 0.448; Windsor with wheels | — | built; used as held-back checks in `search_fast_r2` and `search_standard_r1`, so not untouched |
| Budget | DrivAer notchback (AutoCFD5), half car | — | built; forces reported, not gated (known STL defect) |

**Varney DrivAer feasibility (Phase 0, before it is costed or counted).** The dataset record
(figshare 12881213) states the model is not symmetric in the engine bay or underside, has an open
grille with a porous radiator, detailed wheels and drivetrain, was tested in a closed working
section on a fixed ground without blockage correction, and does not include the DrivAer CAD.
RapidFOAM has no porous-media model. The check settles: where the CAD comes from and whether it
matches the tested configuration, how the radiator is represented (closed grille only if the
dataset has a closed-cooling configuration), and the tunnel geometry for a working-section
domain. If any of these fails, the family is dropped and logged. Without it, the tuning set has
no car; the AutoCFD5 notchback remains only the budget case.

**Not added:** DrivAer hp-F (the balance measures the body only, the strut CAD is missing, 9.6 %
blockage uncorrected), further Ahmed angles (same shape again).

**Independence.** The Zerihan main element is the Tyrrell 026 section
(`benchmarks/README.md` §3.4–3.5), so the two wing families are scored separately (single vs double
element) but form **one group** for leave-one-group-out. Tuning groups: Ahmed, Tyrrell-section
wings, Windsor, plus Varney DrivAer and a new wing if they pass.

**Symmetry check (Phase 0).** Each body geometry is mirrored across its centre plane and the
distance between the two sides measured; the result decides half or full model (§3.3).

**Experimental uncertainty.** Each benchmark record gains: the source's stated measurement
uncertainty (for example Zerihan, thesis Appendix C), the read-off uncertainty where values come
from a plot, and the scatter between independent measurements where two exist (Ahmed vs Meile at
25° and 35°). Where a source gives none, that is stated.

## 5. Score and constraints

**Primary score** (as in the earlier searches): case error = wings ⅔ |C<sub>L</sub> error| +
⅓ |C<sub>D</sub> error|, bodies |C<sub>D</sub> error|, the free-air Tyrrell case |C<sub>L</sub>
error| only; score = mean over families, with a cap on the worst family (value frozen with the
Phase 2 rules).

**Trend score** (new, because `fast` promises trends and ranking): the error in increments
within a family, frozen with the Phase 2 rules: Ahmed ΔC<sub>D</sub> between slant angles,
Tyrrell ΔC<sub>L</sub> between heights, Zerihan ΔC<sub>L</sub> between heights and flap
settings, and ΔC<sub>D</sub> between Varney rear shapes if that family is built.

**Search error** (the error the search minimises and every preset is chosen on): primary score +
w × trend score, with w frozen before Phase 2. One definition for every preset keeps the search
objective and the selection criterion the same (audit 2, C3); the primary and trend scores are
also reported separately.

**Gates:** no fatal mesh issue, not diverged, forces present, iteratively converged (§6), cell
cap not reached, budget met on the DrivAer half car (§6, Phase 3).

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
- Benchmarks: Varney feasibility check, build the new benchmarks, symmetry check, experimental
  uncertainty records, y⁺ upper bound.
- Literature review (§1) and the two unread guidelines (ERCOFTAC, SAE J2966).
- **Repeatability measurement** (a few cluster runs): two combinations × three repeats on a
  small and a large benchmark, varying the processor count and decomposition, to measure
  run-to-run noise in forces, cells and wall time. The noise sets the lower bound of the
  Gaussian-process noise and the tie band. The repeats run on both CPU node types, which gives
  the speed factor that converts slower-node wall times to the reference node (§6). The same runs, with the c09-era budget runs
  (`search_fast_r2.md`), fit the frozen cost function (below) and test whether each budget window
  is feasible (§12).

  **Design (DRAFT 2026-12-15, revised the same day; not approved; `sensitivity/spaces/repeatability.json`).**
  - *Points.* **A** = the window check's `middle` point (measured: 2.2 M DrivAer cells, 74 % layer
    coverage), the `fast`-size point. **B** = a new `standard`-size point: surface 0.0016 L,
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
| Feasible candidate pool | about 2<sup>14</sup> scrambled Sobol points, keeping those that build their y⁺ on every tuning case and the budget case. A generator dry run takes about a minute on the large STLs, so the pool is filtered by the generator's own y⁺ functions on each benchmark's cached geometry facts (`preset_space.py facts`), tested to agree with `resolve_layers`; the chosen design points are then dry-run for real, which also refuses any infeasible y⁺ (`layers.y_plus_infeasible: "error"`). Pool and seeded maximin selection done; drawing the pool needs scipy | small–medium |
| DrivAer mesh per point | snappyHexMesh only (no solve) on the DrivAer half car for every evaluated point, for its realised cell count | small (adds cost, §10) |
| Optimiser container | Apptainer image with Python, PyTorch (CPU) and BoTorch at pinned versions, built from a definition file kept in the repository; the optimiser step runs as a short SLURM job inside it | small–medium |
| GCI per Celik et al. (2008) | `postproc/gridstudy.py` uses one ratio from background cells; needs h from realised cell counts, unequal ratios, oscillatory convergence | small–medium |
| Thin-stack feasibility rule | reject points whose last prism layer is thinner than r × the finest surface cell on any case (§3.4); computed in the pool check next to y⁺; r measured in Phase 1. Done: `fixed.min_last_layer_ratio` in the space file, provisional 0.1 until Phase 1; the pool counts rejections as "prism stack too thin: <case>"; the `window` command reports each point's ratio and does not apply the rule, since window runs measure r. On a 16,384-point stand-in pool it rejected 563 points, all on DrivAer (7,405 → 6,842 feasible) | small |
| `standard` window reachable at y⁺ ≥ 30 | decision A (§3.4) bounds the finest surface cell at about 0.0014 L; mesh-only DrivAer runs at that bound with the finest wake, edge and depth settings in range show whether the `standard` window (10–15 M cells target, ≤ 4 h on 64 cores) contains feasible points. **Done 2026-12-15:** 1.3–23.9 M cells across the four points, so the target lies inside the space (§3.4, `standard` window check); layer failure at the coarsest corner to diagnose in Phase 1. Set-up: four named points (finest corner at level depth 3 and 6, middle, coarsest) in `sensitivity/spaces/standard_window_check.json`, built by `preset_space.py window` with the draft study's DrivAer set-up (half model, ground-gap body parts) and a one-iteration solve; the far-wake level now follows l0 (l0 − 2, as the outer shell), where the presets set an absolute level. Runs need a go-ahead | small (cluster, mesh only) |
| Realised y⁺ distribution per run | area-weighted distribution and fraction of 5 < y⁺ < 30. Done in code (2026-12-15): `field_outputs.y_plus_distribution` samples y⁺ on the model walls (legacy ASCII VTK) and the case summary reports the area shares below 5, 5–30, 30–300 and above, and area-weighted percentiles; the draft study turns it on. Checked on the cluster (job 339080, Ahmed 25° `fast`, 40 iterations): the reader read all 44,257 wall faces (0.768 m², the half model); area-weighted mean y⁺ 38.8 against OpenFOAM's face average 40.7 on the body; 14.5 % of the wall area in 5–30. The sample is about 65 bytes per face for each write time | small |
| Fields kept on an early stop | a clean early stop with `reconstruct: none` deletes fields (forces survive). Done (2026-12-15): with `reconstruct: none` the scripts delete `processor*/` only when the run reached its end time or the convergence monitor stopped it; any other clean stop (a manual `writeNow`), or an unreadable end time, keeps them for a restart or reconstruction. Shell tests run on Linux (cluster login node) | small |

**Pre-registration (before Phase 1).** The plan, the Phase 1 rules and §7 are deposited as
Zenodo version 1. Later phases' rules are added as further versions before their runs.

**Phase 1: check the best-practice values (mesh only).** §3.2; tuning, budget and team-car
geometries only. Minutes per case. Also measures the thin-stack fraction r (§3.4) on DrivAer.

**One multi-objective search (decided 2026-12-14, §10).** A single search covers the range
between the two budget windows, with two objectives: the search error (§5) and log cost. Its
result is the measured **Pareto front** of error against cost: the runs that no other run beats
on both. Each preset is chosen from the front inside its budget window (Phase 3). The front is a
result in itself (RQ1, §7): how much accuracy each additional core-hour buys, and where returns
diminish. `fine` later extends the same front with the same code and rules.

**Budget windows (decided 2026-12-14, user): wall time binds.** A preset's hard limit is the
wall time (mesh + solve) of the DrivAer half car on its core count: ≤ 1 h on 32 cores for
`fast`, ≤ 4 h on 64 cores for `standard`, measured on a fixed reference node type. The cell
ranges (3–5 M, 10–15 M) are targets that describe the presets, not limits; `maxGlobalCells`
remains a safety cap. **Reference node (decided 2026-12-15, user): the faster node type,
`cpu-sr850-01`.** Runs are not pinned to it (it is often busy); a run timed on the slower node type
(`cpu-x3850x6-01`) is converted with a measured speed factor, from the Phase 0 repeatability runs,
which run the same cases on both node types. Every reported wall time states its node and whether
it was converted. The node evidence behind the windows: the shipped `c09` passed at 1.66 M cells (below the 3 M lower target) in 0.74 h
**on the faster node** (`cpu-sr850-01`), while 2.55–2.60 M-cell runs took 1.17–1.18 h **on the
slower node** (`search_fast_r2.md`, line 30 and deviation 1), so that evidence is confounded by
node type. On the slower node, `fast` would fit only below about 2–2.5 M cells; on the faster
(reference) node more, which the speed factor quantifies. `c09` and the legacy baselines are
compared on reference-node time. Phase 0 checks that each window contains
feasible points.

**Per-run convergence rule (decided 2026-12-15, user; numbers frozen with the Phase 2 rules).**
For drag and lift, the last K blocks of B iterations are averaged block by block; the
**iterative uncertainty** u<sub>it</sub> is half the range of those K block averages, as a
percentage of the force (lift's reference floored at a quarter of drag, as in the current
monitor). The run stops when u<sub>it</sub> ≤ τ for both forces, and the reported force is the
mean of the last K blocks. A run that reaches its iteration cap passes if u<sub>it</sub> ≤
τ<sub>cap</sub> (> τ), with u<sub>it</sub> carried into its result, and otherwise fails the gate
(§5). B, K, τ, τ<sub>cap</sub> and the cap are set from the Phase 0 repeatability runs, which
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
whole nodes exclusively, at the window's core count for both meshing and solving. Because the
DrivAer forces are not gated (known STL defect) and the convergence stop is unreliable on it,
the solve runs a **fixed iteration count**, set in Phase 0 from the repeatability runs. Cost is
fitted **per core count** (32 and 64), because parallel efficiency differs, and Phase 0 includes
at least one `standard`-size DrivAer run so the 64-core fit is not an extrapolation.
If no finalist meets a window, the next front point inside it is tried; if none exists, "no
feasible preset in this window" is reported.

**Cost objective.** Cost = a **frozen, deterministic** function of the DrivAer half car's
realised cell count and the U scheme (core-hours on the reference node under the budget-run
protocol), fitted per core count on the Phase 0 runs and frozen with the Phase 2 rules. The cell count
comes from meshing the DrivAer half car for every evaluated point (no solve), so cost is
measured, not predicted from other geometries. The search uses log cost, because the range spans
an order of magnitude and linear cost would distort the hypervolume. Measured wall time of the
finalists' full budget runs checks the function.

**Phase 2: initial design.** A scrambled Sobol sample of **96 points** (decided 2026-12-15, user;
`scipy.stats.qmc.Sobol`, seed frozen), about 10 per searched setting (10 settings), the common
10-per-input rule of thumb of Loeppky, Sacks & Welch (2009). It is drawn from the feasible candidate pool: the pool
is itself a scrambled Sobol sample filtered for y⁺ feasibility and for a predicted DrivAer cell
count inside a range slightly wider than the two windows' cost limits. The prediction is a frozen
cell-count model (in surface size / L, level depth, wake level and length, ground-gap level and
layer settings) fitted on the Phase 0 and Phase 1 DrivAer snappy-only meshes; a dry run alone
gives no cell count. Because filtering breaks the Sobol balance, the 96 points are chosen from
the feasible pool by a seeded greedy **MaxPro** rule (Joseph, Gul & Ba 2015; decided 2026-12-15,
user) rather than taken in Sobol order: each next point minimises the sum, over the points already
chosen, of 1 / ∏<sub>l</sub> (d<sub>l</sub><sup>2</sup> + δ<sub>l</sub>), where d<sub>l</sub> is the
difference in setting l on the unit scale (for a setting with L levels, the level index / (L − 1);
for the scheme, 0 if equal and 1 if not), and δ<sub>l</sub> = 0 for continuous settings (a 10<sup>−9</sup>
guard) and 1 / (4 (L − 1)<sup>2</sup>) for discrete ones, so a shared level is penalised but not
forbidden. Because a small difference in any one setting makes the product small, this spreads
the points along each setting as well as in the full space, which the per-setting effects of RQ2
need; greedy maximin, used for the trial pool, crowded the ends of the ranges (§3.4). The share
rejected and the per-setting level counts are reported. Integer settings are ordinal, binned from the Sobol coordinate
by a fixed rule; the scheme is categorical. All points run on every tuning case.

**Phase 3: multi-objective Bayesian optimisation and selection.**

- Library: **BoTorch** (Balandat et al. 2020) on PyTorch (CPU, float64), run on the cluster in
  an Apptainer container (§8). It was chosen over a scikit-learn implementation of ParEGO
  (Knowles 2006), which the plan first used, because it implements the method below directly.
- Error model: a mixed-input Gaussian process (`MixedSingleTaskGP`: the scheme as a categorical
  dimension with its own kernel; integers as ordinal inputs in the continuous kernel), inputs
  normalised, outputs standardised. Observation noise is **learned**, with a lower bound set by
  the Phase 0 repeatability variance: small input changes can alter the mesh topology, so the
  noise is larger than repeat runs show. Leave-one-out calibration (standardised residuals) is
  reported after each batch.
- Cost: the frozen function above, passed to the acquisition as a known deterministic model.
- Failure: a point fails if any tuning case fails a gate; it then has no error value and is
  excluded from the error model. The probability of failure is modelled and used as a
  constraint. Two routes are tested in the Phase 0 dry run and one is frozen with the Phase 3
  rules: (a) a variational GP classifier whose probability enters the acquisition as a
  constraint; (b) the acquisition multiplied by an external probability of success. Its
  calibration is reported; with about 10–20 % failures and about 110 points it will be weak.
- Acquisition: **qLogNEHVI**, the log form of parallel noisy expected hypervolume improvement
  (Daulton, Balandat & Bakshy 2021; log form, Ament et al. 2023), which has better numerics than
  the original. Optimised over the feasible candidate pool (discrete optimisation), so y⁺
  feasibility needs no constraint inside the optimiser. Batches of about 8, built by sequential
  greedy selection; settings (baseline pruning, Monte Carlo samples, restarts) frozen with the
  Phase 3 rules.
- **Reference point**, frozen before Phase 2 from domain values, not data: error = a frozen
  "worst acceptable" search error (the `fast` accuracy aim on the score scale); cost = log of the
  cost at the top of the `standard` window. Points worse than either add nothing to the
  hypervolume.
- **Window batches.** The last two batches are reserved, one per budget window: in each,
  log noisy expected improvement on the search error with cost constrained to that window, so
  finalists are resolved where presets are chosen. The number of evaluated points per window is
  reported.
- **Stop rule**: a maximum of about 6 batches (no core-hour cap: decided 2026-12-15, user); or earlier if
  two batches in a row raise the hypervolume of the front by less than a frozen threshold. The
  hypervolume is computed on the model's posterior mean at evaluated points, not on raw
  observations (raw values are inflated by lucky noise), and the threshold is set against the
  spread that repeat noise alone produces (bootstrap of the Phase 0 repeats).
- **Finalists:** for each window, the k evaluated points with the lowest posterior-mean search
  error inside the window (k frozen in advance). Each finalist is (a) **re-run twice**, and
  ranked on the fresh runs only, never on the run that made it a finalist (the original run was
  selected for being low; including it keeps the bias); (b) run on the DrivAer budget case
  (full solve); (c) run once on a mesh refined by r ≈ 1.3 on one case per group
  (**mesh-stability gate**: a finalist whose forces change by more than a frozen threshold
  fails). The preset is the finalist with the best fresh-run mean; finalists within a tie band of
  a frozen multiple of the repeat standard deviation tie, and the cheaper wins. The difference
  between original and fresh runs is reported as an estimate of selection bias.
- No claim is made that the optimiser beats the Sobol design: a fair comparison needs repeated
  independent runs this budget cannot afford. If reported at all, it is an in-silico replay on a
  surrogate fitted to all runs, with many seeds, labelled as such.

**Phase 4: verification (numerical uncertainty).** For each chosen preset, on one case per
tuning group and on every test case: a three-mesh ladder **coarsened from the preset** (so the
preset is the finest, feasible rung; each rung checked for layer feasibility before running),
refinement ratio above 1.3 from realised cell counts, near-wall layers (y⁺ target) held fixed as
is usual with wall functions. Discretisation uncertainty by the procedure of Celik et al.
(2008), including oscillatory convergence; where the observed order is unreliable that is
reported, with the GCI's known weaknesses (Xing & Stern 2010). The GCI is an expanded
uncertainty; the standard uncertainty u<sub>num</sub> for V&V 20 is obtained by the conversion
the standard gives (to confirm when V&V 20 is read in Phase 0). Iterative uncertainty from the
force history.

**Phase 5: validation and generalisation.**

- **Validation (ASME V&V 20)** on the test cases: comparison error E = S − D against
  u<sub>val</sub> from u<sub>num</sub> (Phase 4), u<sub>input</sub> and u<sub>D</sub> (§4).
  u<sub>input</sub>: one-at-a-time perturbation runs of the stated input uncertainties (inlet
  velocity, turbulence intensity where not published, ride height or h/c, reference area) on
  each test case. On tuning cases the same comparison is reported as **fit**, not validation,
  because the presets were selected on them.
- **Leave-one-group-out**, selection-only: each preset re-selected from the existing runs
  without one group's scores (the search error, the front, the models and the window assignment
  all re-derived without that group) and scored on that group. It is optimistic (the sampling and the
  ranges saw every group) and is reported as such; the threshold for an acceptable out-of-group
  error is frozen with the Phase 3 rules.
- In-family checks (§4) and the symmetry error: DrivAer notchback run once as a full model and
  once as a half model for each chosen preset; the AutoCFD5 reference is a full-model
  measurement.
- Baselines in the same setup: `c09`, legacy `standard`, legacy `fine` where affordable.
- The team's EV car: mesh quality, layers, convergence and cost only (no tunnel data).

## 7. Outcomes and analysis (declared before Phase 1)

| Question | Primary outcome | Analysis |
| :--- | :--- | :--- |
| RQ1 | the Pareto front of search error against cost; each preset's search, primary and trend scores from its fresh runs, with their spread | front from all gated runs (posterior mean and raw), with its hypervolume history and points per window; presets per §6 Phase 3, with the selection-bias estimate and the mesh-stability result |
| RQ2 | share of search-error variance explained by each setting, **within each budget window** | over the whole range resolution would trivially dominate, so indices are computed with inputs restricted to each window's cost. The feasible set is not a product space (y⁺ × surface size), so Shapley effects are used, which allow dependent inputs. Intervals from GP posterior sample paths combined with a bootstrap over training points. Checked against a fit to the 64 Sobol points alone. Settings below a frozen threshold are reported as not mattering in that window |
| RQ3 | comparison error E and u<sub>val</sub> on each test case; leave-one-group-out error | V&V 20 (§6, Phase 5). A test case is "validated at the level of u<sub>val</sub>" when \|E\| ≤ u<sub>val</sub>. Where \|E\| < u<sub>num</sub> or E changes sign across the Phase 4 ladder, agreement is reported as within numerical error, not as accuracy |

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
  The budget gate uses wall time on the reference node type under the budget-run protocol (§6),
  both frozen with the Phase 2 rules.
- **Archive**: a tagged code release, generated case configurations, raw force histories, mesh
  statistics and the scripts that rebuild every figure and table, with a DOI. Software versions
  recorded (OpenFOAM v2606 build, Python, cluster).
- **Licences**: the Windsor, Varney and AutoCFD5 DrivAer data are non-commercial (CC BY-NC) or
  of unclear licence. The archive ships preparation scripts and checksums, not their geometry;
  results derived from NC data may have to carry an NC licence. Every source's licence is
  checked before release.
- **Negative results are reported**: settings that did not matter, groups the presets fail,
  runs that failed gates, dropped benchmarks.

## 9. Known limits (threats to validity)

- Few independent geometries (three to five tuning groups) and no Formula Student car with
  tunnel data.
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
- Distance shells are fixed, not searched, so the study cannot say whether they matter.
- The initial design has about 6 points per searched setting, below the usual rule of thumb of 10,
  and RQ2's Shapley effects per budget window rest on part of about 110 points in 10 dimensions,
  so their intervals may be wide (§12 offers a larger initial design).
- The ground-gap setting acts only on ground-effect cases and the near-wake length is expected to
  plateau, so both may show small effects that are real but hard to resolve.
- The Pareto front is built from tuning scores, which selection biases low; test-case errors are
  plotted with it (§7). Regions the search sampled sparsely are marked as unexplored.

## 10. Cost

Assumptions, from earlier rounds: one combination on the 10 current tuning cases costs about
100 core-hours at `fast` resolution and about 650 at `standard` (`preset_bayes_search.md`); a
DrivAer half-car budget run about 28 core-hours at `fast` (53 min on 32 cores) and up to 256 at
`standard` (4 h on 64 cores). Varney DrivAer full models in a tunnel domain are not yet costed.

| Item | `fast` | `standard` |
| :--- | :--- | :--- |
| Phase 2 (96 points) + Phase 3 (about 6 batches of 8) = about 144 combinations, 10 cases | about 14,000 if all at `fast` cost | about 94,000 if all at `standard` cost |
| Finalists: two fresh runs, budget run, refined mesh (k = 3 per preset) | about 1,000 | about 5,000–8,000 |
| DrivAer half-car mesh (no solve) for every evaluated point | about 1,300 | up to about 9,000 (Phase 0 check: 0.2–2.1 h on 64 cores per point on the slower node, about 13–134 core-hours) |
| Phase 4 ladders (coarsened from the preset) and Phase 5 runs | about 1,000–2,000 | about 5,000–10,000 |

A single search across the whole range puts the total between these columns: roughly
**55,000–115,000 core-hours** with the 96-point design (45,000–90,000 with 64) without Varney DrivAer (each Varney shape adds to every
combination), against the 28,000–35,000 approved for round 3. The options considered on
2026-12-14:

1. **One multi-objective search over the whole range** (chosen): a sampled Pareto front of
   error against cost, no narrowing, and `fine` later extends the same front.
2. **Two smaller searches**, `fast` then `standard` in a narrowed space: about 55,000; chosen
   first, then replaced by option 1 the same day.
3. **Cut tuning cases** to lower the per-combination cost, at some loss of coverage.

**Decision (user, 2026-12-14): option 1**, with the 45,000–90,000 core-hour estimate shown.
Because the acquisition decides where runs land, the spend was to be held by a core-hour cap;
**the user decided on 2026-12-15 that the search has no core-hour cap**, so it stops on the batch
limit and the hypervolume rule (§6 Phase 3), and the spend per batch and in total is reported. The
firm figure after Phase 0 is shown to the user before Phase 2 is approved; if it falls outside
this range, the user decides again.

A firm estimate replaces this table after Phase 0 (Varney feasibility, repeatability runs).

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
6. ~~Initial design size~~ — 96 points (user, 2026-12-15, §6 Phase 2).
7. ~~The initial-design selection rule~~ — greedy MaxPro (user, 2026-12-15, §6 Phase 2).
8. Shipping (open until results exist, Phase 3): if the chosen presets use the ground-gap box (or the study's shell rule or y⁺
   branch), whether the shipped presets turn those options on. Project rule: mesh-changing
   features stay off by default unless the user decides otherwise.

Every later phase still needs its own go-ahead after its rules are written.

## 13. Sources

- OpenFOAM v2606 (ESI), `tutorials/incompressible/simpleFoam/motorBike/system/` (`snappyHexMeshDict`, `meshQualityDict`, `fvSchemes`, `surfaceFeatureExtractDict`) and `etc/caseDicts/meshQualityDict`, gitlab.com/openfoam/core/openfoam, branch master, read 2026-12-14.
- Celik, I. B., Ghia, U., Roache, P. J., Freitas, C. J., et al. (2008). Procedure for estimation and reporting of uncertainty due to discretization in CFD applications. *J. Fluids Eng.* 130(7). doi:10.1115/1.2960953.
- ASME V&V 20-2009, Standard for Verification and Validation in Computational Fluid Dynamics and Heat Transfer (not yet read in full). <https://www.asme.org/getmedia/692ee706-d396-49fd-b62c-d8e3de655a27/21356.pdf>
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
| Selection bias and run noise | major | repeatability runs (Phase 0), GP noise term, finalist repeats, tie band, node-normalised budget (§6, §8) |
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
| `fast` window may be empty; cells alone do not predict wall time | critical | user decided wall time binds, cells are targets; reference node; feasibility tested in Phase 0 (§6); fallback when no finalist fits |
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
| 10 dimensions, 64 points; Sobol order lost after filtering | major | maximin selection from the pool; limit stated (§9); 96-point option in §12 |
| Wrong line cites for the 0.6 start; "full-span wing"; Altair wording; shipping decision; freeze points; ground_z reuse | minor | fixed (§3.3, §3.4, §12) |

