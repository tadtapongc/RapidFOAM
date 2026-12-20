# Project overview

_Updated: 2026-12-20 · Sources: README.md, AGENTS.md, pyproject.toml, src/rapidfoam/cli.py, src/rapidfoam/casegen/builder.py, src/rapidfoam/web/app.py, src/rapidfoam/web/desktop.py_

RapidFOAM turns **STL geometry (metres, ASCII or binary) + a small JSON config** into a
complete, runnable **OpenFOAM v2606 (ESI/OpenCFD)** external-aero case, then measures the
result. The case includes a `blockMesh` + `snappyHexMesh` mesh with prism layers, a
conservative `simpleFoam` (SIMPLEC, k-ω SST) setup, and run scripts for a workstation or a
SLURM cluster. Post-processing reports forces/coefficients, convergence, mesh quality,
surface integrity, and near-wall y+ so problems are surfaced instead of silently producing
wrong numbers. See [README.md](../../README.md) for the user guide and full config table.

It is the aerodynamics pipeline of **Rapidamente Formula Student**, so defaults assume an
FSAE car: flow along `-z`, up `+y`, half-car symmetry at `x = 0`, and a moving ground.
Two front ends share one engine: the CLI/monitor tools and **RapidFOAM Studio** (FastAPI/JS
web app and standalone Windows/Linux desktop app).

## Entry points

| Front end | Entry point | Notes |
| --- | --- | --- |
| Case CLI | `rapidfoam-setup` / `rapidfoam` (`rapidfoam.cli:setup_main`; `setup_case.py`) | generate a case, `--dry-run`/`-n`, `--init`, `--grid-refine [--run]` |
| Forces CLI | `rapidfoam-forces` (`rapidfoam.cli:forces_main`; `read_forces.py`) | `--plot`, `--save`, `--live`, `--compare`, `--check`, `--yplus`, `--mesh`, `--surface`, `--grid`, `--json` |
| Monitor | `rapidfoam-monitor` (`rapidfoam.postproc.convergence_monitor:main`) | standalone convergence auto-stop / divergence guard |
| Web Studio | `rapidfoam-studio` / `rapidfoam-web` (`rapidfoam.web.app:main`) | FastAPI UI, default `http://127.0.0.1:8000`; `run_app.bat` / `run_app.sh` bootstrap a venv |
| Desktop Studio | `rapidfoam-desktop` (`rapidfoam.web.desktop:main`) | packaged with PyInstaller + Velopack; optional `[desktop]` extra |

The `cfd-setup`, `cfd-forces`, `cfd-monitor`, and `cfd-web` console scripts are
backward-compatible aliases ([pyproject.toml](../../pyproject.toml)).

## Runtime and dependencies

- Core is **stdlib-only** and supports Python ≥ 3.9. Extras: `plot` = matplotlib; `web` =
  fastapi, uvicorn, paramiko, python-multipart, numpy; `desktop` adds pywebview and velopack
  ([pyproject.toml](../../pyproject.toml)).
- `src/rapidfoam/runtime/` holds scripts copied into cases or uploaded to the cluster. They
  must stay dependency-free, annotation-free, and **Python 3.6 compatible**; they are run
  outside this package ([tests/test_architecture.py](../../tests/test_architecture.py)).
- The packaged desktop app keeps a writable workspace separate from the installation:
  `~/Documents/RapidFOAM` on Windows and `~/RapidFOAM` on Linux/macOS, overridable with
  `RAPIDFOAM_DATA_DIR` ([src/rapidfoam/web/state.py](../../src/rapidfoam/web/state.py)).

## What generation produces

`casegen.builder.build_case()` writes `cases/<case_name>/` containing:

- `0/` and `0.orig/` — boundary/field files and their backup.
- `constant/triSurface/<stem>.stl` — copy of each input STL; ASCII stays ASCII, binary stays
  binary with a safe non-`solid` 80-byte header.
- `system/` — OpenFOAM dictionaries (`blockMeshDict`, `snappyHexMeshDict`, optional
  `snappyHexMeshDict_layering`, solver/control dictionaries, and split-ground dicts when used).
- `Allrun`, `Allrun.parallel`, `Allclean`, `run.sh` (SLURM), `convergence_monitor.py`.
- `case_config.json` — the fully derived effective config snapshot. Post-processing reads this
  snapshot, not the user's original config.
- At run time, `meshDiagnostics/first_layer.json` and `monitor_status.json` are written for
  post-processing.

Dry run (`-n`) stops after deriving the plan and prints the values; it writes nothing.

## Wiki map

- [Architecture](architecture.md) — import boundaries, config model, generation and
  measurement pipelines, module map.
- [Domain conventions and gotchas](domain-conventions.md) — axes, domain, presets, mesh/layer
  rules, ground/symmetry/wheels, quality verdicts, glossary.
- [Studio security](studio-security.md) — local API guard, credentials/SSH, desktop runtime,
  updater.
- [Testing and release](testing-and-release.md) — tests, golden policy, CI, release and
  commit workflow.
- [Benchmarks and research](benchmarks-and-research.md) — validation suite, mesh-setting
  study status, research tooling and privacy rules.
- [Wiki schema](../AGENTS.md) · [Wiki index](../index.md)
