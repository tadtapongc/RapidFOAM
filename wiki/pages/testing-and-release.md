# Testing, CI, and release workflow

_Updated: 2026-12-22 · Sources: AGENTS.md, pyproject.toml, package.json, .github/workflows/ci.yml, .github/workflows/release.yml, tests/, SECURITY.md, CHANGELOG.md_

## Local checks

From the project `AGENTS.md` (use the project venv on Windows):

```bash
.venv/Scripts/python.exe -m unittest discover -s tests          # full Python suite
.venv/Scripts/python.exe -m unittest tests.test_layers          # one module
.venv/Scripts/python.exe -m ruff check src tests                # lint: E/W/F/I/B, line length 120
.venv/Scripts/python.exe benchmarks/check_plan.py               # plan vs study-artifact consistency
.venv/Scripts/python.exe setup_case.py configs/config.json -n   # dry-run generation
.venv/Scripts/python.exe tests/golden/regenerate.py             # ONLY after an intended output change
npm ci && npm test                                              # JSDOM front-end tests (CI uses Node 20)
```

- Shell-script tests skip on Windows (they require Linux bash); CI runs them on Ubuntu.
- OpenFOAM is not installed locally, so real meshes/solves run on the cluster; local
  verification is tests, dry runs, and goldens.
- Python tests import from `src/` directly; no install is needed for unit tests. Web tests need
  the web extras; the project venv has them.

## Test suites and golden policy

- **Architecture:** `tests/test_architecture.py` enforces import boundaries (see
  [Architecture](architecture.md)).
- **Golden snapshots:** `tests/golden/` pins `blockMeshDict`, `snappyHexMeshDict`,
  `surfaceFeatureExtractDict`, `Allrun.parallel`, `run.sh`, and `case_config.json` byte for
  byte (`test_casegen_golden.py`). A golden diff is a **behaviour decision**: state it,
  regenerate deliberately, review `git diff tests/golden`, and commit snapshots with the
  change; never regenerate just to make a test pass. `golden/regenerate.py` is the tool.
- **Regression tests:** every bug fix gets a regression test (`test_regressions.py` or the
  module's test); Studio behaviour gets a JSDOM test under `tests/js/`.
- **Equivalence and config sync:** `test_mesh_preview_equivalence.py` (preview ≡ generation),
  `test_studio_config_sync.py` (symmetry/preset values agree across Studio and
  post-processing), `test_optimization_hooks.py` (external driver hooks, custom `case_dir`,
  monitor status, ground modes, stack cap).
- **Binary STL:** `test_binary_stl.py` covers readers and case copies staying binary.
- **Web/security:** `test_web_api.py`, `test_web_http.py`, `test_web_slurm.py`,
  `test_web_stall_guardrails.py`; JSDOM tests load the real `web/static/js` via
  `tests/js/harness.mjs` (`app.test.mjs`, `viewer.test.mjs`).
- **Benchmarks and research:** `test_benchmarks.py` (dry checks, reference schema, scoring),
  `test_study_plan.py` (`check_plan.py` logic), `test_phase1*.py` (Phase 1 tooling, rules, and
  records), and `test_product_step7_batch.py` (relaxed rev-15 Stage 1 and 2 batch tooling). Real
  solves are recorded separately on HPC.

New config options need default + `validate()` + consumer + test + README table + commented
entry in `configs/config.json` + CHANGELOG `[Unreleased]` (AGENTS.md).

## CI

`.github/workflows/ci.yml` runs on pushes and pull requests to `main`; a new push to a PR
cancels its older run, while pushes to `main` are not cancelled.

- **checks** (Ubuntu, Python 3.12): installs `.[web,plot]` plus build/coverage/mypy/ruff, runs
  `ruff check src tests`, informational `mypy` (`continue-on-error: true`), the test suite with
  `coverage report --fail-under=65`, and `python -m build`.
- **test matrix** (Ubuntu + Windows, Python 3.9–3.14; Linux 3.9 runs on ubuntu-24.04 because
  ubuntu-latest lacks it): installs `.[web]` and runs `python -m unittest discover tests`.
- **frontend** (Ubuntu, Node 20): `npm ci && npm test` (Node test runner with JSDOM).

`pyproject.toml` sets ruff `target-version = "py39"` and `line-length = 120`, with per-file
`E501` ignores for `casegen/scripts.py` (verbatim shell text) and `tests/test_fielddata.py`.
Coverage uses branch coverage over `rapidfoam`; mypy baseline is informational and limited to
`core`, `meshing`, and `casegen`.

## Release pipeline

`.github/workflows/release.yml` builds desktop apps on annotated `v*` tag pushes on `main`
(and supports manual dispatch); the publish job runs only for tags.

- **Build matrix:** Windows (`win`) and Linux (`linux`) on Python 3.12 with `.NET 8` and
  Velopack `vpk`; installs `.[desktop]` + PyInstaller; runs the Python test suite; packages
  the standalone app with `packaging/build_desktop.py --pack --version <version>` and produces
  full + binary delta `.nupkg` packages. Old `.nupkg` files other than the new version are
  dropped before upload.
- **Publish:** downloads build artifacts, regenerates `SHA256SUMS.txt`, and creates a GitHub
  Release with Windows and Linux download names/notes. Windows installers are currently
  **unsigned** (SmartScreen warning; verify against `SHA256SUMS.txt`).
- **Versioning:** `__version__` in `src/rapidfoam/__init__.py` is the hatch dynamic version;
  bump it and move `CHANGELOG.md [Unreleased]` to a dated version. Changelog follows Keep a
  Changelog and Semantic Versioning conventions.
- **Desktop update path:** packaged apps use Velopack updates; updater rules are in
  [Studio security](studio-security.md).

## Working agreements

Authoritative operational, privacy, and git rules live in [AGENTS.md](../../AGENTS.md):

- Commit/push (and cluster fast-forward) only when the owner asks and only on clean
  fast-forwards; ask before cancelling cluster jobs, deleting cases/folders, expensive
  submissions, downloads, or pushing tags/releases.
- Keep private/local-only paths out of git (handoffs, standing brief, `datasets/`,
  `docs/poster/`, `*.rapidfoam-cluster.json`, thesis PDFs, DrivAer/EV car STLs, and secrets;
  see [Benchmarks and research](benchmarks-and-research.md) for geometry privacy details).
- Report honestly what was verified locally vs unverified (OpenFOAM runs on the cluster) and
  include a clear recommendation with every owner decision.
