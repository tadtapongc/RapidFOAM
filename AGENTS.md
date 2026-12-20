# AGENTS.md — RapidFOAM

Instructions for AI coding agents.

STL + JSON config → runnable OpenFOAM **v2606** external-aero case (snappyHexMesh +
simpleFoam, k-ω SST), plus post-processing and **RapidFOAM Studio** (FastAPI/JS web app and
standalone Windows/Linux desktop app packaged with PyInstaller + Velopack). Built for an
FSAE team.

Read, as needed:

1. [wiki/AGENTS.md](wiki/AGENTS.md) and [wiki/index.md](wiki/index.md) — compiled project
   knowledge: architecture, data flow, module contracts, domain conventions, gotchas, and
   how-tos. Read the relevant page before changing a module.
2. [README.md](README.md) — user docs and the full configuration table.
3. [CHANGELOG.md](CHANGELOG.md) `[Unreleased]` — what changed recently.
4. [benchmarks/README.md](benchmarks/README.md) — the validation suite, scoring method, and
   research rules. Validation benchmark reference data and tolerances are fixed before runs;
   recorded results are never rewritten. The mesh-setting study plan (revision 15, tag
   `mesh-setting-study-from-zero-v15`), its results log (`benchmarks/sensitivity/notes/mesh_setting_from_zero_results.md`),
   and finished studies in `benchmarks/sensitivity/archive/` are historical records; on
   2026-12-20 the owner relaxed the old research-method freeze rules, so read the newest handoff
   for current product-tuning work and owner-approved method. `benchmarks/check_plan.py` checks
   plan-artifact consistency.

The owner's live session state (running jobs, next steps) is kept outside git in dated handoffs:
`.handoffs/YYYY-MM-DD-<topic>.md`. Before starting, read the newest `.md` in `.handoffs/` (if
present) and `.opencode/BRIEF_FOR_OTHER_AI.md` (standing brief) if present, then check current
branch, job and remote state before acting on them.

## Commands (Windows dev box; use the project venv)

```bash
.venv/Scripts/python.exe -m unittest discover -s tests          # full suite, seconds
.venv/Scripts/python.exe -m unittest tests.test_layers          # one module
.venv/Scripts/python.exe -m ruff check src tests                # CI lint gate (pip install ruff if missing)
.venv/Scripts/python.exe benchmarks/check_plan.py               # active plan vs study artifacts
.venv/Scripts/python.exe setup_case.py configs/config.json -n   # dry-run generation
.venv/Scripts/python.exe tests/golden/regenerate.py             # ONLY after an intended output change
npm ci && npm test                                              # JSDOM front-end tests (needs Node >= 18)
```

- Shell-script tests skip on Windows ("Requires Linux bash"); CI runs them on Ubuntu. Run both
  full suites rather than relying on fixed test counts.
- OpenFOAM is not installed locally; nothing here can run a real mesh/solve. Verify
  generation with tests, dry runs and goldens; real runs happen on the SLURM cluster.

## Rules

- **Import boundaries are enforced** by `tests/test_architecture.py`: generation
  (`meshing`, `casegen`) never imports `postproc`, `postproc` never imports `meshing`,
  `core` imports nothing internal except `config`. Fix the dependency (move shared code
  to `core/`); never add entries to `KNOWN_DEBT`/`CONTEXT_DEBT`.
- **Single sources of truth** — change values only here:
  universal defaults → `config.DEFAULT_CONFIG`; fidelity presets → `meshing/presets.py`;
  mesh/domain/layer derivation defaults → `meshing/{domain,params,sizing,grading,ground_gap,layers}.py`;
  snappy quality limits → `meshing/quality.py`; case-config reading →
  `core/caseconfig.py` (never parse `case_config.json` ad hoc);
  monitor logic → `runtime/convergence_monitor.py`.
- **Golden files** (`tests/golden/`) pin generated output. A golden diff is a behaviour
  decision: say so, regenerate deliberately, and show the diff — never regenerate just to
  make a test pass.
- **Python 3.9 compatible** everywhere; `runtime/*.py` must also run on the cluster's
  Python 3.6 (no annotations, stdlib only). Core package has zero runtime dependencies.
- Ruff: E/W/F/I/B, line length 120. Keep imports sorted.
- Mesh-changing heuristics stay **off by default** unless the user decides otherwise.
- Web & Desktop: validate `case_name`/job ids with the regexes in `web/state.py` and SLURM/profile
  fields with `config.validate_slurm_fields()`, `shlex.quote` remote paths, keep CORS and the bind
  host local-only, and keep `_LocalSecurityMiddleware` (Host/Origin/Sec-Fetch-Site + desktop 256-bit
  session token) and local `static/vendor/` JS (no external CDN `<script>` tags). SSH uses TOFU
  host-key pinning (`~/.ssh/known_hosts`; never `AutoAddPolicy`) and never writes plaintext passwords
  to disk on any OS (Windows DPAPI only). Pass `creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)`
  on Windows `subprocess` calls in `web/` (windowed `console=False` builds). Use Studio's themed
  `showConfirmDialog()` instead of native browser `confirm()`/`alert()`/`prompt()`. In
  `web/services/updater.py`, always pass explicit `velopack.HttpSource(VELOPACK_FEED_URL)` and never
  spawn `wait_exit_then_apply_updates(..., restart=False)` during background download (apply-on-exit
  runs only from `desktop.py`'s normal-exit `finally` block).
- Every bug fix gets a regression test (`tests/test_regressions.py` or the module's test); Studio
  behaviour gets a JSDOM test in `tests/js/`.
- New config option checklist: default + `validate()` + consumer + test + README table +
  commented entry in `configs/config.json` + CHANGELOG `[Unreleased]`.

## Conventions

- Default frame: flow `-z`, downforce `-y` (up `+y`), symmetry at `x = 0`. Derive axes via
  `core.axes`; never hard-code indices.
- STL in metres, ASCII or binary; the STL stem is the OpenFOAM patch name. Binary input is read through
  `geometry.stl` (one part per file, name = stem); `copy_stl` keeps binary case copies binary while
  replacing the 80-byte header with a non-`solid` label (SolidWorks `solid ...` headers crash OpenFOAM v2606).
- Auto domain: built-in factors are 4 L upstream / 8 L downstream / 4 W / 4 H
  (`meshing/domain.py`). They move to 5 L / 10 L only together with the rebuilt presets;
  until then `configs/config.json` sets 5 / 10 itself. Blockage sizing stays opt-in.
- `configs/config.json` is the config the Studio loads first: keep its `stl_files` empty,
  Slurm settings generic (no institution-specific QoS/paths; club specifics live in `.rapidfoam-cluster.json`
  profiles), and every optional key either documented or `_`-prefixed (inactive).
- Benchmarks and research: validation benchmark reference data and tolerances are fixed before
  runs; record every outcome and never rewrite recorded results. The mesh-setting plan
  (revision 15) and results log are historical records; the owner relaxed the old
  research-method freeze rules on 2026-12-20, so follow the newest handoff for current work and
  owner-approved method. `benchmarks/check_plan.py` checks plan-code consistency. Finished
  studies live in `benchmarks/sensitivity/archive/` (still loadable by name). The team EV car (`benchmarks/ev_car`) is
  **private**: never commit or publish its STL — only its SHA-256 and measured numbers.
- Commits: conventional style (`feat(meshing): ...`, `fix(postproc): ...`, `docs: ...`). Releases ship
  from annotated `v*` tags on `main` (`.github/workflows/release.yml`; `dev` branch was retired 2026-12-16).

## Working agreements

- Commit only when the owner asks. A requested commit also pushes `main` and fast-forwards the
  cluster checkout — only when each is a clean fast-forward; otherwise stop and ask.
- Never commit `.handoffs/`, `.opencode/BRIEF_FOR_OTHER_AI.md`, `.opencode/worktrees/`,
  `datasets/`, `docs/poster/`, `*.rapidfoam-cluster.json`, thesis PDFs,
  DrivAer geometry or secrets (committed OpenCode config/skills live in `.opencode/opencode.jsonc`,
  `.opencode/skills/` and `.opencode/commands/`). The team EV car
  geometry (`ev_car.stl`, `EV_assem_openfoam*.STL`) is private: never commit, upload or publish it
  (Zenodo/paper carry only its SHA-256 and numbers).
- Ask before cancelling cluster jobs, deleting cases or folders, expensive submissions, downloads,
  and pushing tags or releases. Never ask for, type or store a password.
- Report honestly: say what was verified (tests, dry run, Studio check) and what was not
  (OpenFOAM is not installed locally; real meshes and solves run on the cluster).
- Give a clear recommendation for every decision you put to the owner.
