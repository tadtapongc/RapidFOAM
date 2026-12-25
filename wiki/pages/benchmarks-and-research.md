# Benchmarks and research

_Updated: 2026-12-25 · Sources: benchmarks/README.md, benchmarks/README-history.md, benchmarks/sensitivity/notes/mesh_setting_from_zero.md, benchmarks/sensitivity/notes/mesh_setting_from_zero_results.md, benchmarks/sensitivity/notes/relaxed_rev15_roadmap.md, benchmarks/check_plan.py, benchmarks/sensitivity.py, benchmarks/phase1.py, benchmarks/phase1_rules.py, benchmarks/preset_space.py, benchmarks/sensitivity/spaces/product_followup_evaluation_2026-12-20.json, benchmarks/sensitivity/spaces/product_validation_evaluation_2026-12-20.json, benchmarks/sensitivity/spaces/product_forces_evaluation_2026-12-20.json, benchmarks/sensitivity/spaces/product_tuning_round2_evaluation_2026-12-20.json, benchmarks/sensitivity/notes/product_mesh_tuning_2026-12-20.md, benchmarks/sensitivity/product/README.md, benchmarks/sensitivity/product/product_step7_batch.py, benchmarks/sensitivity/spaces/relaxed_rev15_step7_evaluation_2026-12-21.json, benchmarks/sensitivity/spaces/relaxed_rev15_step8_evaluation_2026-12-22.json, benchmarks/sensitivity/spaces/relaxed_rev15_decay_evaluation_2026-12-22.json, benchmarks/sensitivity/spaces/relaxed_rev15_step9_evaluation_2026-12-22.json, benchmarks/sensitivity/spaces/relaxed_rev15_stage3_screen_evaluation_2026-12-23.json, benchmarks/sensitivity/spaces/relaxed_rev15_stage3_screen2_evaluation_2026-12-24.json, AGENTS.md, CHANGELOG.md, .opencode/BRIEF_FOR_OTHER_AI.md, .opencode/skills/study/SKILL.md_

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

## Mesh-setting study status (as of 2026-12-22)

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
  - **Product-focused follow-up (2026-12-20):** see
    `benchmarks/sensitivity/notes/product_mesh_tuning_2026-12-20.md` for the batch summary and
    decisions (auto-gap 24, layer screen 90, follow-up 110, held-back validation 29, force
    validation 6; reports in `benchmarks/sensitivity/spaces/product_*_evaluation_2026-12-20.json`).
    `fa60_mtr1` (`layers.featureAngle=60`, `layers.min_thickness_ratio=1.0`) selected and
    shipped; released as v1.12.0 (tag `v1.12.0`, commit `b434812`). Tuning round 2 (36
    mesh-only cases = 6 arms × 6 remaining-failure and guard geometries, jobs `340629`–`340664`)
    completed 36/36 (17 pass / 19 fail); report in
    `benchmarks/sensitivity/spaces/product_tuning_round2_evaluation_2026-12-20.json`. No arm was
    adopted: shipped v1.12.0 defaults (`fa60_mtr1` + product budgets) were kept (see the product
    note, section "Product tuning round 2").
  - **Relaxed rev-15 empirical roadmap (2026-12-21):** owner approved adapting rev 15's
    structure without pre-registration freeze gates or full factorials
    (`benchmarks/sensitivity/notes/relaxed_rev15_roadmap.md`): Steps 1–5 closed by the shipped
    v1.12.0 results; Stage 1 (finished) ran Step 7 (20 solves: 4 scheme/wall-function arms × 5 core
    geometries) and Step 8 (12 solves: 2 arms × 6 remaining decision geometries) via
    `benchmarks/sensitivity/product/product_step7_batch.py` before shrunk Step 9 (Stage 2), a focused
    Phase 2–3 preset sweep, and Phase 4–5 GCI/validation. Note: `ahmed_25deg` already showed
    `inlet_turbulence.intensity_ratio = 0.448` (`< 0.5`) in the 2026-12-20 force batch while
    compact tunnel wings stayed `> 0.94`; Stage 1 confirmed the same 5 L decay on `ev_car`.
  - **Stage 1 Part A result (2026-12-22):** 20/20 runs completed without divergence. `nutk` wall
    functions lower the wing Cl error (Tyrrell h/c 0.112: -18.8% to -13.7%) but take Windsor Cd just
    outside its 10% tolerance (-10.4%); no arm meets the 10% Cl tolerance on either wing. The
    `tutorial` schemes are less steady on Ahmed and the EV car. `ev_car` shows the same inlet decay
    (ratio 0.41-0.42). The owner chose to run Part B with both `current` arms, plus a
    `decayControl` test (jobs `340928`-`340941`). `monitor.threshold` is in
    percent, so the batch's `0.005` was 100x stricter than intended. Details and evaluation JSON:
    `benchmarks/sensitivity/notes/relaxed_rev15_roadmap.md`.
  - **Stage 1 Part B and decay result (2026-12-22):** 14/14 runs completed; both `tyrrell026_freestream`
    runs fail the mesh bar (1 illegal face). Steadiness ties. `nutk` is closer on all five wings and on Ahmed
    0°/12.5°, further off on Ahmed 25°/35° and Windsor, so Stage 2 uses `nutk`
    with `decayControl` as a study setting (wings matter most; shipped defaults unchanged).
    `decayControl` restores the inlet intensity ratio to 1.000 with small force changes.
  - **Ahmed 35° needs about 1,800 iterations:** until about 1,000 its Cd is some 50% too high. The `fast` limit
    (1,600) leaves it 2-4% high; the other Stage 1 runs are within about 2% under the shipped stop rule.
  - **Stage 2 (2026-12-22):** 40 one-factor-at-a-time refinement-geometry solves; specification and decision
    rule in the roadmap note.
  - **Stage 2 result (2026-12-23):** 40/40 runs completed, 35/40 pass the mesh bar. Refining the whole surface
    (`bulk_l0_eq_l1`, 3.4x the cells) changes Cd by 3-6% on Ahmed, Tyrrell and Windsor and joins Stage 3, as does
    `shell_distance_x2` (EV car Cl only, a case whose forces still drift). `far_wake_l0_minus_1`,
    `padding_floors_x1p5` and `near_wake_start_0p3` stay at their current values.
    `n_cells_between_levels_2` (-14% cells, bar fails on 3 of 5) and `far_wake_length_x1p5` (fails on the EV car)
    also stay, because the owner decided (2026-12-23) that the bar must pass on all five geometries. `nutk` with
    `decayControl` works on all five core geometries.
  - **Stage 3 (started 2026-12-23):** 48 space-filling points are meshed on the EV car first, then 24 that pass the
    mesh bar with 2-15 M cells are solved on the 5 core geometries (`product_stage3_batch.py`; rules in the roadmap note).
    Only 6 of the 48 were usable. With no extra edge refinement and 5-7 layers 6 of 8 passed the mesh bar; every other
    combination passed 1 of 40 (seen after the runs, EV car only). A second screen of 32 points limited to those ranges
    then passed 23 of 32. Of the 29 usable points, 24 (2-15 M cells) are being solved since 2026-12-25.
- **Shipped budgets:** the owner stopped further formal-study submissions and set
  `snap.nSolveIter=300`, `snap.nFeatureSnapIter=20`, `snap.nRelaxIter=20`,
  `layers.nRelaxIter=15`, `layers.nLayerIter=75` in `DEFAULT_CONFIG` and presets (CHANGELOG
  `[1.12.0]`); existing study artifacts remain the historical record. The product follow-up
  additionally ships `layers.featureAngle=60` and `layers.min_thickness_ratio=1.0` in
  `config.DEFAULT_CONFIG`.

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

See [Domain conventions](domain-conventions.md) for presets and mesh rules, and
[Testing and release](testing-and-release.md) for the benchmark tooling tests.
