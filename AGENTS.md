# AGENTS.md — RapidFOAM

Instructions for AI coding agents.

STL + JSON config → runnable OpenFOAM **v2606** external-aero case (snappyHexMesh +
simpleFoam, k-ω SST), plus post-processing and **RapidFOAM Studio** (FastAPI/JS web app and
standalone Windows/Linux desktop app packaged with PyInstaller + Velopack). Built for an
FSAE team.

Read as needed:

1. [wiki/AGENTS.md](wiki/AGENTS.md) and [wiki/index.md](wiki/index.md) — compiled project
   knowledge: architecture, module contracts, domain conventions, security/testing pages. Read
   the relevant page before changing a module.
2. [README.md](README.md) — user docs and the full configuration table.
3. [CHANGELOG.md](CHANGELOG.md) `[Unreleased]` — what changed recently.
4. [benchmarks/README.md](benchmarks/README.md) — validation suite and scoring (reference
   data/tolerances fixed before runs; results never rewritten). Plan rev 15, results log and
   §9–§10 history ([README-history.md](benchmarks/README-history.md)) are records; on 2026-12-20
   the owner relaxed the old freeze rules — follow the most recently modified handoff for
   current method.
   `benchmarks/check_plan.py` checks plan-code consistency.

Live session state is outside git in dated handoffs: `.handoffs/YYYY-MM-DD-<topic>.md`. Before
starting, read the most recently modified `.md` in `.handoffs/` (if present; "newest" means by
modification time, not filename) and `.opencode/BRIEF_FOR_OTHER_AI.md` (standing brief) if
present, then check current branch, job and remote state before acting.

## Commands (Windows dev box; use the project venv)

```bash
.venv/Scripts/python.exe -m unittest discover -s tests          # full suite, seconds
.venv/Scripts/python.exe -m ruff check src tests                # CI lint gate
.venv/Scripts/python.exe benchmarks/check_plan.py               # plan vs study artifacts
.venv/Scripts/python.exe setup_case.py configs/config.json -n   # dry-run generation
.venv/Scripts/python.exe tests/golden/regenerate.py             # ONLY after an intended output change
npm ci && npm test                                              # JSDOM front-end tests (Node >= 18)
```

- Shell-script tests skip on Windows ("Requires Linux bash"); CI runs them on Ubuntu. Run both
  full suites rather than relying on fixed test counts. OpenFOAM is not installed locally:
  verify generation with tests, dry runs and goldens (real runs happen on the SLURM cluster).

## Rules

- **Import boundaries** (`tests/test_architecture.py`): generation (`meshing`, `casegen`) never
  imports `postproc`; `postproc` never imports `meshing`; `core` imports nothing internal except
  `config`. Fix dependencies (move shared code to `core/`); never add entries to
  `KNOWN_DEBT`/`CONTEXT_DEBT`.
- **Single sources of truth**: universal defaults → `config.DEFAULT_CONFIG`; fidelity presets →
  `meshing/presets.py`; mesh/domain/layer derivation defaults →
  `meshing/{domain,params,sizing,grading,ground_gap,layers}.py`; snappy quality limits →
  `meshing/quality.py`; case-config reading → `core/caseconfig.py` (never parse
  `case_config.json` ad hoc); monitor logic → `runtime/convergence_monitor.py`.
- **Golden files** (`tests/golden/`) pin generated output. A golden diff is a behaviour
  decision: say so, regenerate deliberately, and show the diff — never regenerate just to make
  a test pass.
- **Python 3.9 compatible** everywhere; `runtime/*.py` must also run on the cluster's Python 3.6
  (no annotations, stdlib only). Core package has zero runtime dependencies. Ruff: E/W/F/I/B,
  line length 120; keep imports sorted.
- Mesh-changing heuristics stay **off by default** unless the user decides otherwise.
- **Web & Desktop security**: follow the invariants in
  [wiki/pages/studio-security.md](wiki/pages/studio-security.md) — local-only bind/CORS/middleware
  + desktop session token; validate names/job ids/SLURM fields and `shlex.quote` remote paths;
  no external CDN scripts; TOFU host-key pinning (never `AutoAddPolicy`); no plaintext passwords
  (Windows DPAPI only); `CREATE_NO_WINDOW` for Windows `web/` subprocesses; themed
  `showConfirmDialog()`; updater explicit `velopack.HttpSource(VELOPACK_FEED_URL)` and
  apply-on-exit only from `desktop.py`'s normal-exit `finally` block.
- Every bug fix gets a regression test (`tests/test_regressions.py` or module test); Studio
  behaviour gets a JSDOM test in `tests/js/`.
- New config option checklist: default + `validate()` + consumer + test + README table + commented
  entry in `configs/config.json` + CHANGELOG `[Unreleased]`.
- Benchmarks/research: record every result, never rewrite recorded results, keep archived studies
  unchanged; current method is in the most recently modified handoff.

## Conventions

- Default frame: flow `-z`, downforce `-y` (up `+y`), symmetry at `x = 0`; derive axes via
  `core.axes`, never hard-code indices. Domain sizing, presets, STL handling, layer rules and
  quality verdicts: [wiki/pages/domain-conventions.md](wiki/pages/domain-conventions.md).
- Auto-domain built-in factors stay 4 L / 8 L / 4 W / 4 H; `configs/config.json` sets 5 L / 10 L
  until rebuilt presets move with them; blockage sizing stays opt-in.
- `configs/config.json` is loaded first by Studio: keep `stl_files` empty, Slurm settings generic
  (club specifics in `.rapidfoam-cluster.json` profiles), optional keys documented or `_`-prefixed.
- Commits: conventional style (`feat(meshing): ...`, `fix(postproc): ...`, `docs: ...`).
  Releases ship from annotated `v*` tags on `main` (`.github/workflows/release.yml`).

## Working agreements

- Commit only when the owner asks. A requested commit also pushes `main` and fast-forwards the
  cluster checkout — only when each is a clean fast-forward; otherwise stop and ask.
- Never commit `.handoffs/`, `.opencode/BRIEF_FOR_OTHER_AI.md`, `.opencode/worktrees/`,
  `datasets/`, `docs/poster/`, `*.rapidfoam-cluster.json`, thesis PDFs, DrivAer geometry or
  secrets (committed OpenCode config/skills live in `.opencode/opencode.jsonc`,
  `.opencode/skills/` and `.opencode/commands/`). The team EV car geometry (`ev_car.stl`,
  `EV_assem_openfoam*.STL`) is **private**: never commit, upload or publish it (Zenodo/paper
  carry only its SHA-256 and numbers).
- Ask before cancelling cluster jobs, deleting cases or folders, expensive submissions, downloads,
  and pushing tags or releases. Never ask for, type or store a password.
- Report honestly: say what was verified (tests, dry run, Studio check) and what was not
  (OpenFOAM is not installed locally; real meshes and solves run on the cluster).
- Give a clear recommendation for every decision you put to the owner.
