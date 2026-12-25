# Wiki log

## [2026-12-20] init | Initialized wiki

## [2026-12-20] auto | Fresh project exploration and initial wiki pages

Created six pages from current source, tests, configs, workflows, and benchmark docs: overview,
architecture, domain conventions, studio security, testing/release, benchmarks/research.
Replaced and deleted the stale `docs/KNOWLEDGE_BASE.md`; updated live references in `AGENTS.md`,
`README.md`, `.opencode/BRIEF_FOR_OTHER_AI.md`, and `benchmarks/cfmesh/archive/HYBRID.md`.

## [2026-12-20] auto | Refresh stale brief, benchmark README status, and study skill

Refreshed `.opencode/BRIEF_FOR_OTHER_AI.md` (removed nonexistent `slurm`/`verify` skill references
and old freeze-rule framing; points to newest handoff and historical plan records), updated
`.opencode/skills/study/SKILL.md` likewise, and added a 2026-12-20 current-status note to
`benchmarks/README.md` while marking stale running/awaiting status lines in §9–§10 historical.
Updated the benchmarks-and-research wiki page with 2026-12-20 product follow-up status.

## [2026-12-20] auto | Move benchmark history; trim always-loaded docs

Moved `benchmarks/README.md` §9–§10 to `benchmarks/README-history.md` (with the 2026-12-20 status
wording updates) and updated live
pointers (`README.md`, `AGENTS.md`, brief/study skill, `presets.py` source labels/comments,
`cfmesh_twin.py`, `sensitivity.py`, `cfmesh/README.md`); archived files kept unchanged. Trimmed
project `AGENTS.md` (Studio security/testing details point to wiki pages) and
`.opencode/BRIEF_FOR_OTHER_AI.md` (DrivAer facts now in this wiki's benchmarks page; brief keeps
status, integrity and privacy rules).

## [2026-12-20] auto | Record product follow-up evaluation and adopted layer settings

Evaluated the 110-case product follow-up batch (110 gated, 92 pass / 18 fail) and stored the
report in `benchmarks/sensitivity/spaces/product_followup_evaluation_2026-12-20.json`; adopted
`layers.featureAngle=60` and `layers.min_thickness_ratio=1.0` (fa60_mtr1, 10/11 pass) in
`config.DEFAULT_CONFIG` and the snappy writer fallback, regenerated goldens, and updated the
benchmarks-and-research page.

## [2026-12-20] auto | Record product validation batch on held-back geometries

Recorded the 29-case validation batch in
`benchmarks/sensitivity/spaces/product_validation_evaluation_2026-12-20.json`: `fa60_mtr1`
passed 4/6 held-back geometries vs baseline 1/6 with no losses (wheeled Windsor and DrivAer
still fail); `fa60_mtr1` + `detectExtrusionIsland=false` scored 10/11 on the decision
geometries and was not adopted.

## [2026-12-20] auto | Record product force validation

Recorded the 6-solve force validation in
`benchmarks/sensitivity/spaces/product_forces_evaluation_2026-12-20.json`: all runs completed or
converged and usable; `fa60_mtr1` lowered Cd on all three geometries (Ahmed 25°, Tyrrell ground
h0112, Zerihan datum h0395) with small Cl changes.

## [2026-12-20] auto | Commit product-tuning batch tooling and dated results note

Copied the product-tuning batch generators and submission helpers into
`benchmarks/sensitivity/product/` and wrote `benchmarks/sensitivity/notes/product_mesh_tuning_2026-12-20.md`
(summary of the five batches, adopted `fa60_mtr1` settings, force validation and remaining
failures); updated CHANGELOG `[Unreleased]` and the benchmarks-and-research page.

## [2026-12-20] lint | Fix stale status references and missing layer defaults

Approved lint fixes: updated `benchmarks-and-research` with v1.12.0 / tuning-round-2 status and
the `[1.12.0]` changelog reference, trimmed duplicated product numbers to link the product note,
added `layers.featureAngle=60` and `layers.min_thickness_ratio=1.0` to `domain-conventions`, and
refreshed the stale current-status note at the top of `benchmarks/README.md`.

## [2026-12-20] auto | Clarify that repo files count as wiki sources

Updated `wiki/AGENTS.md` (from the `llm-wiki` template): sources may be repo files (code, tests,
configs, README, AGENTS.md), `raw/...` paths, or URLs; `raw/` is for ingested external material.

## [2026-12-21] auto | Record product tuning round 2 evaluation

Copied the 36-case round-2 report to
`benchmarks/sensitivity/spaces/product_tuning_round2_evaluation_2026-12-20.json` (all jobs
`340629`–`340664` completed, 17 pass / 19 fail) and recorded the arm summary, per-geometry
findings and decision (keep v1.12.0 defaults, adopt no arm) in
`benchmarks/sensitivity/notes/product_mesh_tuning_2026-12-20.md`; updated the
benchmarks-and-research page status.

## [2026-12-21] auto | Add relaxed rev-15 roadmap and Stage 1 (Step 7/8) batch tooling

Documented the owner-approved relaxed rev-15 empirical roadmap in
`benchmarks/sensitivity/notes/relaxed_rev15_roadmap.md`, updated the stale tuning-round-2 status
line in `benchmarks/README.md`, added Stage 1 batch tooling
(`benchmarks/sensitivity/product/product_step7_batch.py`, `submit_product_batch.py`) and tests
(`tests/test_product_step7_batch.py`), and updated `benchmarks-and-research.md` and `CHANGELOG.md`.

## [2026-12-21] lint | Fix bogus test name, deduplicate layer/agreement text, normalize paths

Approved lint fixes: replaced nonexistent `test_phase1_records` in `testing-and-release.md`
(added `test_product_step7_batch.py`) and trimmed its duplicated `AGENTS.md` working-agreements
copy to a link summary; deduplicated the repeated `featureAngle`/`min_thickness_ratio` note in
`domain-conventions.md`; normalized `benchmarks/sensitivity/...` prefixes in
`benchmarks-and-research.md`.

## [2026-12-22] auto | Record relaxed rev-15 Stage 1 Part A results

Copied the 20-case evaluation to
`benchmarks/sensitivity/spaces/relaxed_rev15_step7_evaluation_2026-12-21.json`, recorded official
scores, steadiness, inlet decay and two batch-tooling problems (monitor threshold units, Ahmed force
basis in `summarize`) in `benchmarks/sensitivity/notes/relaxed_rev15_roadmap.md`, and updated
`benchmarks-and-research.md`. The arm decision is open.

## [2026-12-22] auto | Fix eight bugs from the read-only audit

Fixed the update-check deadlock, cluster-only reference values, belt patch type, geometric
decomposition coefficients, stale layering dictionary/STLs on regeneration and upload, `--grid`
lookup, `grid_study` settings and SLURM line breaks, each with a regression test (see `CHANGELOG.md`).
The belt and decomposition fixes were checked in OpenFOAM v2606 on a background mesh. Submitted Stage 1
Part B (`340928`-`340939`) and the decay test (`340940`-`340941`); see the roadmap note.

## [2026-12-22] auto | Fix the 13 medium audit bugs

Fixed audit items 9-21, each with a regression test (see `CHANGELOG.md`): null and `auto` settings, stale
and uniform layer fields, restart and `blocks`-rule handling in the cluster case list, residual restarts,
node-fit for several or exclusive nodes, auto-size layer preview, ground plane and clearance, cut-off
`surfaceCheck` logs and remote-path quoting. Corrected the `GROUND_EMBED` text in `domain-conventions.md`.

## [2026-12-22] auto | Fix the 17 low audit bugs

Fixed audit items 22-38, each covered by a regression test (see `CHANGELOG.md`): `--grid-refine` validation,
monitor settings in the CLI reports, legacy and renamed config names, positive-side ground, inlet probe,
plinth layers, y+ and layer verdicts, and Studio previews and readouts.

## [2026-12-22] auto | Studio telemetry on a slow connection

A remote read that outlasts the 12 s request limit goes on in the background (60 s limit); failed reads are
marked `transient`, so the page keeps the last good data and the trust card gives no verdict. SSH is compressed.

## [2026-12-22] auto | Stage 1 Part B and decay results

Recorded 14 runs in the roadmap note and research page: wall functions tie on steadiness and split on accuracy,
`decayControl` removes inlet decay, and Ahmed 35° needs about 1,800 iterations. Specified Stage 2 (`nutk` with
`decayControl`, 40 solves) before running it.

## [2026-12-22] lint | Correct the fine tier, SSH facts and Stage 1 status

Approved lint fixes: `fine` is low-y+ with wall functions, not wall-resolved; `setup_passwordless_key`,
`CREATE_NO_WINDOW` as a rule and background telemetry reads in `studio-security.md`; the full-run median in the
divergence guard; finished Stage 1 status, the Part A source and cross-links in `benchmarks-and-research.md`; Stage 2
tooling in `testing-and-release.md`.

## [2026-12-23] auto | Stage 2 results

Recorded the 40 refinement-geometry runs in the roadmap note and research page: two factors join Stage 3 and five stay
at their current values (the owner decided the mesh bar must pass on all five geometries). Specified Stage 3 before
its runs: a 48-mesh EV car screen, then 24 points on the 5 core geometries.

## [2026-12-24] auto | Stage 3 first screen

Recorded the first Stage 3 mesh screen (6 of 48 points usable, 16 needed) and the owner-approved second screen in the
roadmap note and research page.

## [2026-12-25] auto | Stage 3 second screen

Recorded the second screen (23 of 32 pass, 29 usable points in total) and the start of the 120 solves in the roadmap note
and research page.
