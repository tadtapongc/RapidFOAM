---
name: study
description: Run or evaluate RapidFOAM benchmark and mesh-setting studies — plan, generate, submit with owner approval, evaluate with --record, keep dated notes, and follow the current owner-approved method in the most recently modified handoff. Use when the user types /study or asks to run/evaluate a benchmark, plan or submit work in the mesh-setting study, record sensitivity results, or check a study.
---

# Study: benchmarks and mesh-setting studies

Scope: RapidFOAM research workflow (`benchmarks/`). Every cluster submission needs the owner's
go-ahead. This skill follows the rules in `AGENTS.md` and `.opencode/BRIEF_FOR_OTHER_AI.md`; read
them plus the most recently modified handoff before acting.

## 0. Read first (always)
- `AGENTS.md` (code and safety rules), `.opencode/BRIEF_FOR_OTHER_AI.md` (research integrity),
  newest `.handoffs/YYYY-MM-DD-<topic>.md` handoff (active jobs, next step, open owner decisions,
  current owner-approved method).
- `benchmarks/README.md` §5 (evaluation method); §9 (sensitivity studies) and §10 (preset-rebuild
  plan) are historical records in `benchmarks/README-history.md`. The plan revision 15
  (`benchmarks/sensitivity/notes/mesh_setting_from_zero.md`) and its results log are historical
  records too; on 2026-12-20 the owner relaxed the old research-method freeze rules and the
  most recently modified handoff records current product-tuning work.
- Before changing anything in a study spec, re-read its question, decision rule and thresholds.

## 1. Research integrity
- Validation benchmark reference data and tolerances are fixed before runs; recorded results
  are never rewritten. Before recording any benchmark/reference value in `reference.json`,
  confirm it verbatim in the cited source (paper/table/URL) and note the source; never invent
  citations, authors or values — say in notes when a value cannot be checked.
- Record every result, pass or fail (`--record`). Never call a failure a pass; say
  "unconverged" when a run hit its time/iteration limit, and "in band, run not usable" when
  `usable: false`.
- Follow the current owner-approved method recorded in the most recently modified handoff; do not apply old
  freeze-rule gates as blockers. New study rules and thresholds are written into the study JSON
  before its runs; record owner decisions explicitly as engineering judgements with reasons.
- Keep research-grade provenance: dated notes in `benchmarks/sensitivity/notes/<study>.md`
  and `--record` output next to the spec. Finished studies live in
  `benchmarks/sensitivity/archive/` unchanged as the record.
- Private geometry: the team EV car (`benchmarks/ev_car`, `ev_car.stl`) is never committed,
  uploaded or published — only SHA-256 and numbers. DrivAer geometry stays cluster-only.

## 2. Choose the workflow

**A. Benchmark case (`benchmarks/<name>/`)**
1. Generate locally: `.venv/Scripts/python.exe benchmarks/run_benchmark.py generate <name>`
   (writes `cases/bench_<name>/`; `--dry-run`, `--fidelity fast|standard|fine`, `--n-procs`
   exist). OpenFOAM is not installed locally — a solve cannot be verified here.
2. Submit on the cluster (`cd <case> && sbatch run.sh`) after checking the script header and the
   most recently modified handoff's cluster procedure; get owner approval for expensive runs and record job ID ↔ case.
3. Evaluate on the cluster with the loaded Python 3.10 module and `PYTHONPATH=src`:
   `python3 benchmarks/run_benchmark.py evaluate <name> cases/bench_<name> --record`
   (add `--json` for the full report). Pull back only small results/logs.
4. Update `benchmarks/README.md` results only from recorded numbers; run `tests/test_benchmarks.py`.

**B. Sensitivity / preset search (`benchmarks/sensitivity/<study>.json`)**
1. `python3 benchmarks/sensitivity.py plan <study>` — read the question, thresholds and roles
   (`tuning`, `heldback`, `budget`, `reference`) before generating anything.
2. `generate <study> [--combo cXX] [--role tuning|heldback|budget|reference] [--cases-root ...]`
   — small sets locally; large studies on the cluster login node with `--cases-root`.
3. Submit on the cluster with owner approval and a capacity check in `squeue` (use the scripts
   and procedure in the most recently modified handoff).
4. `evaluate <study> [--cases-root ...] --record`; append dated entries to
   `benchmarks/sensitivity/notes/<study>.md`.
5. Finished studies move spec/results/notes to `benchmarks/sensitivity/archive/` (kept
   unchanged as the record; `discover_studies()` still finds archived names).

## 3. Before reporting (and before any commit)
- Run the `AGENTS.md` checks: full Python and JS test suites, ruff, `benchmarks/check_plan.py`,
  confirm no unintended golden changes, no edits to reference values/tolerances, and no private
  geometry staged.
- Report real numbers only: cells, wall-clock hours, status (`converged` / `completed` /
  `TIMEOUT` / `unconverged`), verdict (`PASS` / `FAIL` / not scored), the recorded file path,
  and what remains unverified. Do not commit, edit rules or push results unless the owner asks.
