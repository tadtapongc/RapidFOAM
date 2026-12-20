# Benchmarks and research

_Updated: 2026-12-20 · Sources: benchmarks/README.md, benchmarks/sensitivity/notes/mesh_setting_from_zero.md, benchmarks/sensitivity/notes/mesh_setting_from_zero_results.md, benchmarks/check_plan.py, benchmarks/sensitivity.py, benchmarks/phase1.py, benchmarks/phase1_rules.py, benchmarks/preset_space.py, AGENTS.md, CHANGELOG.md_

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
  `sensitivity/archive/` (still discoverable by `discover_studies()`). Each study states its
  question, decision rule, and thresholds **before** any run, and they are not changed after
  results are seen.
- **Tools:** `benchmarks/sensitivity.py` (`plan` / `generate` / `evaluate <study>
  [--record]`), `benchmarks/preset_space.py` (search spaces, resolution-V/r-candidates/cap
  checks, dotted config keys), `benchmarks/phase1.py` (Phase 1 case generator/manifest/
  evaluator), `benchmarks/phase1_rules.py` (deterministic rule evaluators),
  `benchmarks/phase1_record.py` / `phase1_step2_record.py` (record builders),
  `benchmarks/check_plan.py` (plan vs artifact consistency). Search roles are `tuning`,
  `heldback`, `budget`, and `reference` (reported, never a gate).
- **Rules (from AGENTS.md / benchmarks/README):** record every result pass or fail; never
  change a reference value, threshold, or decision rule after seeing a result; benchmark
  studies are pre-registered; do not edit reference values or pass rules. Plan revision 15
  (2026-12-18) is pre-registered at annotated tag `mesh-setting-study-from-zero-v15`; earlier
  revisions are archived at tags (`preset-from-zero-v10`, `mesh-setting-study-from-zero-v11`,
  `-v12`, `-v14`).
- **Active plan:** `benchmarks/sensitivity/notes/mesh_setting_from_zero.md` — the
  mesh-setting study from zero, Phase 1 design and rules, open decisions in §12. Companion
  results log: `benchmarks/sensitivity/notes/mesh_setting_from_zero_results.md`. The plan's
  rules are unchanged from revision 14; revision 15 updated status/wording.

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
    log (submission awaits owner go-ahead). Owner decision (2026-12-18): keep `auto_gap` with
    the extra gap-refinement level as an engineering preference; the 2(b) comparison would be
    run/recorded, and if the rule selects no-extra-level the owner decision takes precedence
    and is recorded as an engineering judgement.
- **Current shipped budgets differ from rule-selected budgets:** `CHANGELOG.md [Unreleased]`
  records an owner decision updating `snap.nSolveIter=300`, `snap.nFeatureSnapIter=20`,
  `snap.nRelaxIter=20`, `layers.nRelaxIter=15`, `layers.nLayerIter=75` in `DEFAULT_CONFIG` and
  presets, regenerating goldens, and stopping further study submissions so existing study
  artifacts remain the historical record. The code in `config.py` and `presets.py` reflects
  those shipped values.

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
  `benchmarks/sensitivity/notes/<study>.md`.
