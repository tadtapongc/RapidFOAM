# Preset rebuild, round 3: screen everything, then tune what matters (plan)

> **Superseded on 2026-12-14** by [`preset_from_zero.md`](../../notes/preset_from_zero.md), approved by the user
> the same day. Nothing in this plan was built or run. The text below is kept as written.

**Status: plan approved in principle by the user on 2026-12-13, with every recommendation taken
(see *Decisions*). Nothing is built, generated or run.** Cluster runs start only after
`search_standard_r1` and the global layer settings screen are recorded. This round covers `fast`
and `standard`; `fine` follows once the method has proved itself.

## Goal

Same goal as the rebuild so far: shipped `fast`, `standard` and `fine` presets that give
trustworthy results on any geometry, mainly Formula Student cars, with no per-case tuning, judged
against the wind tunnel. The approved budgets stay (half-car cells, hard limits):

| Preset | Cells | Wall time | Accuracy aim |
| :--- | :--- | :--- | :--- |
| `fast` | 3–5 M | ≤ 1 h on 32 cores | trends and ranking right, about ±10–15 % |
| `standard` | 10–15 M | ≤ 4 h on 64 cores | C<sub>D</sub> about ±5 %, C<sub>L</sub> about ±10 % |
| `fine` | 30–40 M | ≤ 12 h on 128 cores | near tunnel scatter, mesh-converged forces |

What changes from the earlier searches:

1. **Every setting that could matter is considered**, not only the 10 the searches varied. Each
   is either screened, tuned, or fixed with a written reason.
2. **Bayesian optimisation replaces the one-shot Latin sample.** Each batch is chosen from what
   the earlier runs showed, and all earlier compatible runs are reused.
3. **One search serves all presets.** Accuracy is mapped against cost, and each preset is the
   best point inside its budget.
4. **"Any geometry" is measured, not assumed.** Candidates are scored on benchmark families
   they were not tuned on.
5. **Settings are searched as what gets built**, such as the built y⁺, not as labels the
   generator may clamp (`search_standard_r1.md`, deviation 1).

## Why not literally every setting

- **Cost.** RapidFOAM has about 100 settings. One evaluation is a run on every tuning benchmark:
  measured at 75–130 core-hours per combination on `fast` (`search_fast_r1`/`r2` medians) and
  about 650 on `standard` (`search_standard_r1` estimate). Bayesian optimisation needs roughly
  10 evaluations per tuned setting, so 100 settings is out of reach.
- **Overfitting.** There are 10 tuning benchmarks in 4 families, and none is a Formula Student
  car. Each extra tuned setting gives the search more room to cancel one error with another. The
  Tyrrell wing's lift is 12–23 % low on the old `fast` and `standard` presets, in free air as well as in ground effect,
  which points away from the mesh and towards the turbulence model; enough freedom would "fix" it with a mesh setting that is wrong elsewhere.
- **Some settings must not be fitted to data** (Tier C below).

## Every setting, in four tiers

**Tier A: tuned (Phase 2).** Chosen from Phase 1's screen. Expected to include:
`mesh_params.cells_per_length`, `surface_level` (as the finest surface cell size),
`edge_level`, `near_wake_level`, `layers.n_layers`, the built first-layer y⁺,
`layers.expansion_ratio`, `layers.maxFaceThicknessRatio`, and `solver.end_time` (only for
`fast`, whose budget limits it).

The surface cell size, layer count, built y⁺, expansion ratio and `maxFaceThicknessRatio` go
straight into Tier A and are not screened. They interact strongly (the `fast` searches found the
layer stack works only when its thickness suits the surface cell), and a definitive screening
design cannot separate effects cleanly when many settings interact (see *Checked against
published sources*).

The built y⁺ is searched across its whole range, including 5–30. Common practice for k-ω SST is
either y⁺ below about 5 or wall functions at 30–300, with 5–30 treated as a grey zone. RapidFOAM's
Spalding wall function is designed to cover that band, and the guidance found is mostly from
practitioners, so the benchmarks decide rather than a ban. Each pick's built y⁺ is reported.

**Tier B: screened (Phase 1).** Kept if they move the score, otherwise fixed at the default:

- **Refinement:** `nCellsBetweenLevels`, `resolveFeatureAngle`, `feature_extract.includedAngle`,
  wake box length and level.
- **Snapping:** `snap.nSmoothPatch`, `tolerance`, `nSolveIter`, `nRelaxIter`, `nFeatureSnapIter`.
- **Layers:** `minMedialAxisAngle`, `nSmoothThickness`, `featureAngle`,
  `maxThicknessToMedialRatio`, `nRelaxIter`, `nLayerIter`, `min_thickness_ratio`.
  The first two come from the global layer settings screen's result.
- **Domain:** the padding factors (`4L / 8L / 4H / 4W` since `142af9e`).
- **Solver:** `simple.nNonOrthogonalCorrectors` 1 vs 2, for cost only.

**Tier C: fixed by best practice, not fitted.** Each has a reason, not a search:

- **Turbulence model (k-ω SST) and wall functions.** Changing physics to match data calibrates
  errors. A model change is a separate study with its own question, such as transition
  (`kOmegaSSTLM`), and needs code first.
- **`div_U` `limitedLinear 1`.** Already settled: `linearUpwind` trapped 6 of 10 `fast`
  combinations in the wrong flow state on Ahmed 35°, and the `standard` confirmation kept
  `limitedLinear 1`.
- **Gradient, Laplacian and snGrad schemes; linear solvers; relaxation.** They change robustness
  and run time, not the converged answer.
- **Mesh quality limits** (`meshing/quality.py`). These are constraints that keep runs from
  failing.
- **Settled by earlier studies:** ground layers off, layering tet-quality gate off,
  `auto_size` off.

**Tier D: no effect on results.** Write interval, reconstruction, core count, SLURM settings,
output fields.

## Design

### Phase 0: prerequisites (no cluster runs)

- **`search_standard_r1` and the global layer settings screen are recorded.**
- **Continuous settings.** The search code samples from lists. Add continuous and integer ranges,
  and search the built y⁺ and the finest surface cell size directly, so a clamp cannot relabel a
  combination.
- **Optimiser: scipy and scikit-learn** (decision 4), a development-only dependency of
  `benchmarks/`; the core package keeps zero runtime dependencies, and the optimiser runs only
  locally. scikit-learn fits the Gaussian processes; the batch choice and the accuracy-versus-cost
  trade-off are written in `benchmarks/` (a cost-penalised expected improvement per budget, with
  batches built by assuming each chosen point's predicted result, "kriging believer"). BoTorch,
  which does this out of the box, would bring PyTorch, a much heavier install.
- **Earlier runs as starting data.** About 900 runs exist (`search_fast_r1` 403, `search_fast_r2`
  308, `search_standard_r1` 210 tuning). Not all are comparable: the `fast` rounds predate the
  unified domain padding (`142af9e`), which moved Ahmed 25° C<sub>D</sub> by about 3 points. A
  few combinations are rerun with current code to measure that shift. Older runs enter the model
  with a code-version term, or are left out if the shift is large.
- **Rules fixed and written before any Phase 1 run**, as for every earlier study.

### Phase 1: screen (cheap)

- **Mesh-only screens, one solver iteration** (like the layer screens), for settings whose effect
  shows in the mesh: layer coverage, built y⁺, in-band first cells, skewness and cells.
- **A definitive screening design, solved**, for the settings whose effect only shows in the
  forces. With about 20 settings it needs about 41 combinations (2k + 1, Jones & Nachtsheim
  2011). Each setting's main effect is estimated, and so is whether it bends (a best value in the
  middle). The design assumes only a few settings matter; if many turn out to, its effects
  become muddled. That is why the interacting layer and surface settings skip it (Tier A).
- Run at `fast` resolution on the 10 tuning benchmarks: about 41 × 100 ≈ **4,000 core-hours**.
- **Output:** the 6–10 settings that go into Phase 2, and fixed values for the rest. A setting is
  kept if its effect on the score is larger than a threshold fixed in advance.

### Phase 2: Bayesian optimisation

- **Model:** a Gaussian process for the score, and one for cost (cells and core-hours), over the
  Tier A settings plus a resolution setting that spans `fast` to `standard`. It includes a noise
  term, because a small setting change can move the mesh in a jump.
- **Objective:** the same case and family scoring as `search_fast_r2` and `search_standard_r1`
  (wings ⅔ |C<sub>L</sub> error| + ⅓ |C<sub>D</sub> error|, bodies |C<sub>D</sub> error|, mean
  over families), plus a cap on the worst family (decision 2): a combination whose worst family
  scores more than a fixed number of points above its mean cannot be picked. The cap's value is
  fixed with the rest of the Phase 2 rules, before Phase 2 runs.
- **Constraints:** the existing gates (no fatal mesh issue, not diverged, forces present, cell
  cap not reached). The model also learns where combinations fail.
- **Batches:** about 8–12 combinations per batch, enough to fill the 192 cores. For each preset's
  budget, the next point is the one with the highest expected improvement per unit of predicted
  cost (the "EI per second" idea of Snoek et al. 2012). The rest of the batch is chosen by
  assuming each picked point returns its predicted score ("kriging believer", Ginsbourger et al.
  2010) and repeating.
- **Stopping:** a fixed maximum number of batches, or earlier if two batches in a row improve
  every preset's best predicted score by less than a threshold fixed in advance.
- **Picking the presets:** each preset is the best measured combination, not a model prediction,
  that meets its budget on the DrivAer half-car budget case, with the tie band and cheaper-wins
  rule as before.

### Phase 3: generalisation and confirmation

- **Leave-one-family-out.** For each family (Ahmed, Tyrrell, Zerihan, Windsor), the pick is
  redone without that family's runs and scored on it. This estimates the error on a geometry the
  tuning never saw. The plan fixes in advance how large that out-of-family error may be.
  With only 4–5 families, each test leaves out a large share of the data and the results are not
  independent, so this is a rough estimate: read it as a warning sign alongside the held-back
  cases, not as a precise error figure. The diffuser body makes a fifth family.
- **Held-back cases**, as before: Tyrrell h/c 0.224 and 0.448, and Windsor with wheels.
- **At least one benchmark closer to a Formula Student car**, added before Phase 2 so it can be
  held back. **The Ruhrmann & Zhang diffuser body is built first** (decision 5). Candidates from the saved list (`memory: public-aero-validation-datasets`):
  - **DrivAer hp-F rear wing sweep** (Cranfield). Downloaded; a wing on a body with a moving
    ground. The balance measures the body only, the wheels rotate (not yet supported) and the
    strut CAD is missing, so it is the most relevant but the hardest to build honestly.
  - **Ruhrmann & Zhang diffuser body** (Southampton; *J. Fluids Eng.* 125(2), 2003). Diffuser
    in ground effect, which matters for a Formula Student floor: a bluff body with diffuser angles
    of 5–20°, over a moving ground, with no wheels, so nothing RapidFOAM cannot model. The paper
    is open access; the geometry is most likely in Senior's open-access PhD thesis (2002), which
    has a test-model chapter. The exact dimensions are not yet confirmed.
  - **DrivAer, three rear shapes** (Varney 2020). Easy to add, but road-car bluff bodies again.
- **Real-car check:** the team's EV car under the chosen presets, as with `c09` (mesh quality,
  layers, convergence and run time; no tunnel data).

## Cost and time (rough)

| Phase | Core-hours |
| :--- | :--- |
| 0: reruns to measure the code shift | about 1,000 |
| 1: screen | about 4,000 |
| 2: about 6 batches of 10, `fast` and `standard` resolution | about 20,000–25,000 |
| 3: held-back, new benchmark, real car | about 3,000–5,000 |
| **Total** | **about 28,000–35,000** |

At the 192-core limit that is 6–8 days of continuous use; with a shared queue, expect 2–5
weeks. Phase 2's estimate assumes half its combinations at `fast` cost (about 100 core-hours)
and half at `standard` cost (about 650). `fine` is not in this round (decision 6).

## What stays the same

- The benchmark honesty rules: rules fixed before runs, missing values fail, changes recorded with
  reasons, mesh-changing heuristics off by default.
- The tuning benchmarks, family scoring, gates and budget case of `search_standard_r1`.
- Nothing ships from a model prediction alone. Every shipped number comes from runs.

## Checked against published sources (2026-12-13)

The method was checked by web search after the decisions were taken. It is consistent with the
literature found; the three cautions above (interacting settings skip screening, family
cross-validation is rough, the y⁺ grey zone) came from this check.

- **How many settings Bayesian optimisation can tune:** standard Gaussian-process BO is usually
  held to work up to about 15–20 settings; recent papers argue for more with better defaults, but
  that is contested. 6–10 is well inside. ([arXiv 2502.09198](https://arxiv.org/html/2502.09198v2),
  [arXiv 2402.02229](https://arxiv.org/html/2402.02229v5),
  [arXiv 2402.02746](https://arxiv.org/pdf/2402.02746))
- **Runs per setting:** about 10 per input for a computer experiment (Loeppky, Sacks & Welch 2009,
  [UBC](https://www.stat.ubc.ca/node/3744)); 60–100 for 6–10 settings, matching Phase 2 plus the
  reused runs.
- **Screening design:** 2k + 1 runs, main effects separated from curvature
  ([Jones & Nachtsheim 2011](https://cours.polymtl.ca/mth6301/WEB-mth8301/D/Jones-Definitive_Screening_Designs.pdf));
  limits when many effects are active
  ([JMP](https://community.jmp.com/t5/JMP-Blog/Proper-and-improper-use-of-Definitive-Screening-Designs-DSDs/bc-p/46527)).
- **Batches and cost:** kriging believer
  ([Ginsbourger et al. 2010](https://cs.ubc.ca/labs/algorithms/EARG/stack/2010_CI_Ginsbourger-ParallelKriging.pdf));
  expected improvement per unit cost ([Snoek et al. 2012](https://arxiv.org/abs/1206.2944)).
- **Unseen geometry:** holding out whole groups is the standard estimate for new groups,
  recommended when groups are few, with correlated fold scores
  ([scikit-learn](https://scikit-learn.org/1.10/modules/generated/sklearn.model_selection.LeaveOneGroupOut.html),
  [arXiv 2210.04482](https://arxiv.org/pdf/2210.04482),
  [guide](https://heliopais.github.io/interlace/cross-validation.html)).
- **Fixed physics, held-out data:** calibration studies guard against overfitting by holding out
  data ([Sandia](https://www.osti.gov/servlets/purl/1411312);
  [NASA NPARC V&V](https://www.grc.nasa.gov/WWW/wind/valid/tutorial/overview.html)). No source
  found gives a limit on how many settings may safely be tuned.
- **y⁺ for k-ω SST:** below about 5, or 30–300 with wall functions; 5–30 a grey zone. Practitioner
  sources only ([CFD Online](https://cfd-online.com/Forums/main/232317-turbulence-model-should-used-car-aerodynamics-simulation.html),
  [SimScale forum](https://www.simscale.com/forum/t/mesh-study-external-aerodynamics-problem/85030/9)).
- **Prior work:** snappyHexMesh settings have been tuned as an optimisation problem against mesh
  quality ([OFW13](https://dcwan.sjtu.edu.cn/OpenFOAM2018/wp-content/uploads/2018/06/OFW13-15-083.pdf));
  nothing found tunes a mesher against wind-tunnel forces across many geometries.
- **Diffuser benchmark:** [Ruhrmann & Zhang 2003](https://eprints.soton.ac.uk/22607/),
  [Senior thesis](https://eprints.soton.ac.uk/47113/).
- **Libraries:** PyPI has Python 3.15 Windows packages for scikit-learn 1.10.0, scipy 1.18.1 and
  numpy 2.5.5 (checked 2026-12-13; [scikit-learn](https://pypi.org/project/scikit-learn/),
  [scipy](https://pypi.org/project/scipy/)).

## Decisions (user, 2026-12-13)

The user took every recommendation:

1. **Go ahead**, with cluster runs after `search_standard_r1` and the layer screen are recorded.
2. **Objective:** family mean as before, plus a cap on the worst family.
3. **Tier C is fixed, not tuned:** turbulence model, schemes, solver numerics, quality limits.
4. **Optimiser: scipy and scikit-learn**, development-only, in `benchmarks/`. The draft offered
   this or BoTorch without a recommendation; scikit-learn was recommended when the decisions were
   taken, as the lighter install, and BoTorch would bring PyTorch.
5. **First new benchmark: the Ruhrmann & Zhang diffuser body.**
6. **`fine` later**, after `fast` and `standard` are rebuilt with this method.
7. **Compute approved** for this round, about 28,000–35,000 core-hours without `fine`. Each
   phase's cluster runs still need the user's go-ahead after its rules are written.
