# Benchmarks and research

_Updated: 2026-12-20 · Sources: benchmarks/README.md, benchmarks/README-history.md, benchmarks/sensitivity/notes/mesh_setting_from_zero.md, benchmarks/sensitivity/notes/mesh_setting_from_zero_results.md, benchmarks/check_plan.py, benchmarks/sensitivity.py, benchmarks/phase1.py, benchmarks/phase1_rules.py, benchmarks/preset_space.py, benchmarks/sensitivity/spaces/product_followup_evaluation_2026-12-20.json, benchmarks/sensitivity/spaces/product_validation_evaluation_2026-12-20.json, benchmarks/sensitivity/spaces/product_forces_evaluation_2026-12-20.json, benchmarks/sensitivity/notes/product_mesh_tuning_2026-12-20.md, benchmarks/sensitivity/product/README.md, AGENTS.md, CHANGELOG.md, .opencode/BRIEF_FOR_OTHER_AI.md, .opencode/skills/study/SKILL.md_

## Validation benchmark suite

The `benchmarks/` directory holds wind-tunnel validation cases, reference data, and recorded
results; [benchmarks/README.md](../../benchmarks/README.md) is the authoritative report
(Part 1 overview, Part 2 details).

- Typical case: `benchmarks/<name>/config.json` (case setup) and `reference.json` (fixed
  tolerance/data; cost-only cases set `"cost_only": true` and have null Cd/Cl, e.g. `ev_car`,
  `motorbike`). The runner is `benchmarks/run_benchmark.py` (`list`, `generate`, `evaluate`,
  `--record`).
- Cases include Ahmed body angles, DrivAer notchback, Tyrrell 026 wing, Zerihan
  double-element wing, NACA 0012/4412 wings, Windsor body, plus cfMesh twin and cost-only
  cases. Geometry may be generated analytically or fetched/rebuilt by a case's
  `prepare_geometry.py`; external files are checked against a frozen SHA-256.
- **Privacy:** the team EV car is private. Its STL is never committed or published; only its
  SHA-256 and measured numbers are stored. Do not copy private geometry or datasets into the
  wiki. `.stl` and `datasets/` are gitignored; `ev_car.stl` / `EV_assem_openfoam*.STL` are
  explicitly private per AGENTS.md.
- **DrivAer reference notes:** retired as the study's budget case on 2026-12-16 (replaced by
  the team EV car and `motorBike`); reference `C_D = 0.255` ±10 % (Hupertz et al. 2021 via
  arXiv 2408.11969v2 Table 1), `C_L = 0.087` reported not scored (`cl_sim = -0.087` because
  downforce axis `-z` is opposite lift positive up); geometry lives only on the cluster at
  `~/drivaer_geometry/converted/drivaer_{body,wheels,plinths}.stl` (~2 GB, ~8.4 M triangles,
  symlinked, never committed); the workshop STL surface defect causes skewness > 6, so DrivAer
  forces are reported, not gated, in preset searches. Full data: `benchmarks/drivaer_notchback/reference.json`.
- **Current high-level findings** (details and caveats in `benchmarks/README.md`): car-body
  drag is generally good (Ahmed within about ±10 %, DrivAer `standard` Cd +8.8 % within ±10 %,
  but DrivAer's automated verdict is Fail/not usable because of mesh skewness 15.95 and 5,628
  self-intersections in the workshop STL). Ground-effect wing absolute downforce is about
  10 % low across heights, wing drag is over-predicted, and wing meshes need wall-resolved
  layers near the ground. The suite is steady RANS (`simpleFoam`, k-ω SST), OpenFOAM v2606
  only, and CI does not run OpenFOAM; real solves run on the cluster. See the README for the
  full results table, caveats (runs hitting iteration limits, unusable meshes), and limits.

## Research tooling and integrity rules

- **Study format:** sensitivity studies live as JSON specs under
  `benchmarks/sensitivity/`; active specs are directly in `sensitivity/`, finished studies in
  `sensitivity/archive/` (still discoverable by `discover_studies()`). A study's question,
  decision rule, and thresholds are written into its JSON before its runs; the owner relaxed
  the old research-method freeze rules on 2026-12-20, so current work follows the newest
  handoff.
- **Tools:** `benchmarks/sensitivity.py` (`plan` / `generate` / `evaluate <study>
  [--record]`), `benchmarks/preset_space.py` (search spaces, resolution-V/r-candidates/cap
  checks, dotted config keys), `benchmarks/phase1.py` (Phase 1 case generator/manifest/
  evaluator), `benchmarks/phase1_rules.py` (deterministic rule evaluators),
  `benchmarks/phase1_record.py` / `phase1_step2_record.py` (record builders),
  `benchmarks/check_plan.py` (plan vs artifact consistency), and
  `benchmarks/sensitivity/product/` (2026-12-20 product-tuning batch generators and submit
  helpers; summary in `benchmarks/sensitivity/notes/product_mesh_tuning_2026-12-20.md`).
  Search roles are `tuning`, `heldback`, `budget`, and `reference` (reported, never a gate).
- **Integrity rules (from AGENTS.md / benchmarks/README):** validation benchmark reference
  data and tolerances are fixed before runs; record every result pass or fail; never rewrite
  recorded results; do not edit reference values or pass rules. The mesh-setting plan revision
  15 (2026-12-18, pre-registered at annotated tag `mesh-setting-study-from-zero-v15`), its
  results log, and finished studies in `archive/` are historical records; earlier revisions
  are archived at tags (`preset-from-zero-v10`, `mesh-setting-study-from-zero-v11`, `-v12`,
  `-v14`). On 2026-12-20 the owner relaxed the old research-method freeze rules and asked for
  continued empirical research; the newest handoff records current product-tuning work and the
  owner-approved method.
- **Historical plan:** `benchmarks/sensitivity/notes/mesh_setting_from_zero.md` — the
  mesh-setting study from zero, Phase 1 design and rules, open decisions in §12. Companion
  results log: `benchmarks/sensitivity/notes/mesh_setting_from_zero_results.md`. The plan's
  rules are unchanged from revision 14; revision 15 updated status/wording.
  `benchmarks/README.md` has a 2026-12-20 current-status note at the top; historical §9–§10
  moved to `benchmarks/README-history.md` (kept as the research record).

## Mesh-setting study status (as of 2026-12-20)

- `benchmarks/check_plan.py` reports **OK: plan and study artifacts are consistent**.
- Results log records:
  - **Phase 1 step 1 (2026-12-18):** 168 SLURM jobs — 164 COMPLETED, 4 FAILED (all four
    tutorial-anchor mesh outcomes), 433.14 core-hours.
  - **Phase 1 step 2(a) (2026-12-19):** 252/252 jobs completed; 231 gated, 95 pass / 136
    fail; 1,271.12 core-hours. An owner-declared **extension** added higher levels for three
    unsettled counts: 72/72 completed; 66 gated, 27 pass / 39 fail; 492.47 core-hours.
    Combined plateau rule left `nSolveIter`, `nFeatureSnapIter`, and layer `nRelaxIter`
    unsettled at the largest tested levels; rule-selected budgets were `snap.nSolveIter=500`,
    `snap.nFeatureSnapIter=30`, `snap.nRelaxIter=20`, `layers.nRelaxIter=120`,
    `layers.nLayerIter=75`.
  - Step 2(b) specs were regenerated with final budgets but **not submitted** in the results
    log (submission awaited owner go-ahead). Owner decision (2026-12-18): keep `auto_gap` with
    the extra gap-refinement level as an engineering preference; the 2(b) comparison would be
    run/recorded, and if the rule selects no-extra-level the owner decision takes precedence
    and is recorded as an engineering judgement.
  - **Product-focused follow-up (2026-12-20):** the auto-gap batch (24 cases) completed and was
    evaluated — `on` vs `noextra` metric-identical on all 12 geometries; the layer-control screen
    (90 cases) completed and was evaluated (67 pass / 23 fail; individual winners
    `featureAngle=60`, `feature_angle_pair 30/150`, `min_thickness_ratio=1.0`,
    `detectExtrusionIsland=false`); the 110-case follow-up validation batch completed (110/110)
    and was evaluated (`sensitivity/spaces/product_followup_evaluation_2026-12-20.json`):
    110 gated, 92 pass / 18 fail, baseline 8/11. `fa60_mtr1` (`layers.featureAngle=60`,
    `layers.min_thickness_ratio=1.0`) selected — 10/11 pass, fixes `zerihan_double_datum_h0395`
    skewness (13.77 → 0) and `zerihan_double_low_h0395` illegal faces with no pass losses; only
    `tyrrell026_freestream` still fails (1 illegal face). Shipped in `config.DEFAULT_CONFIG`
    with goldens regenerated. Held-back validation (29 mesh-only cases,
    `sensitivity/spaces/product_validation_evaluation_2026-12-20.json`): baseline 1/6 vs
    `fa60_mtr1` 4/6 on six held-back geometries (tyrrell h0224/h0448, wheeled Windsor, NACA
    0012, NACA 4412, DrivAer) — gains on tyrrell h0224/h0448 and NACA 4412, no losses; wheeled
    Windsor and DrivAer still fail as at baseline. The untested `fa60_mtr1` +
    `detectExtrusionIsland=false` combination scored 10/11 (still 1 illegal face on tyrrell
    freestream) and was not adopted. Force validation (6 full solves, fixed 1,600 iterations,
    `sensitivity/spaces/product_forces_evaluation_2026-12-20.json`): all runs completed/converged
    and usable; `fa60_mtr1` lowered Cd on Ahmed 25° (0.3159 → 0.3092), Tyrrell ground h0112
    (0.07695 → 0.07544) and Zerihan datum h0395 (0.2377 → 0.2237), with small Cl changes
    (Ahmed −0.4159 → −0.3838, Tyrrell 1.1328 → 1.1292, Zerihan 1.8275 → 1.7822).
- **Current shipped budgets differ from rule-selected budgets:** `CHANGELOG.md [Unreleased]`
  records an owner decision updating `snap.nSolveIter=300`, `snap.nFeatureSnapIter=20`,
  `snap.nRelaxIter=20`, `layers.nRelaxIter=15`, `layers.nLayerIter=75` in `DEFAULT_CONFIG` and
  presets, regenerating goldens, and stopping further study submissions so existing study
  artifacts remain the historical record. The code in `config.py` and `presets.py` reflects
  those shipped values. The product follow-up decision additionally ships
  `layers.featureAngle=60` and `layers.min_thickness_ratio=1.0` in `config.DEFAULT_CONFIG`.

> Contradiction: the plan header still says "no Phase 1 steps 2-10 or Phase 2 or later
> production run has started" and only step 1 was submitted, while the results log and
> CHANGELOG record completed step 2(a)/extension runs. Treat the results log and code as the
> current record; update the plan header only through the study's documented change process,
> never by editing frozen rules.

## Research workflow notes

- `benchmarks/cfmesh/` holds the cfMesh twin tool and wall-cell (`in_band`) checks; finished
  trials live in `benchmarks/cfmesh/archive/`. `benchmarks/sensitivity/archive/` holds
  finished studies (specs, results, notes) and remains loadable by name; a current study of
  the same name wins.
- New benchmark: add `benchmarks/<name>/` with `config.json` and `reference.json` (cite
  sources; tolerance fixed before the first run), geometry generator or excluded dataset,
  generate/solve on HPC, evaluate with `--record`, and a row in `benchmarks/README.md`.
  Cost-only cases use `"cost_only": true`.
- A sensitivity study: write the JSON with question/decision rule/thresholds before running,
  then `sensitivity.py plan|generate|evaluate <study> [--record]`; keep dated notes in
  `benchmarks/sensitivity/notes/<study>.md`; current product-tuning procedure is in the newest
  handoff.
