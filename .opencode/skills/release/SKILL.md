---
name: release
description: Release a new RapidFOAM Studio version - bump __version__, promote CHANGELOG [Unreleased], verify checks, commit on main, create the annotated v* tag, and confirm the GitHub/PyInstaller/Velopack release workflow. Use when the user types /release or asks to release, tag, ship or publish a new version of RapidFOAM.
---

# Release RapidFOAM Studio

Owner approval is required before pushing a tag or publishing a release (AGENTS.md). Ask first
if it was not already given. Read `AGENTS.md` for repo rules.

## 1. Preconditions
- On `main` with a clean tree and in sync: `git status --short`, `git fetch origin`,
  `git branch -vv` (0 ahead / 0 behind). Do not release from another branch or a dirty tree.
- Confirm the target version (SemVer, current value in `src/rapidfoam/__init__.py`):
  patch for fixes, minor for features, major only on a real break.
- Read `CHANGELOG.md` `[Unreleased]`: it must describe the changes being released. If it is
  empty or seems to mix unreleased work, stop and ask.

## 2. Preflight checks (all green before touching anything)
```bash
.venv/Scripts/python.exe -m unittest discover -s tests
node --test --test-force-exit tests/js/app.test.mjs tests/js/viewer.test.mjs
.venv/Scripts/python.exe -m ruff check src tests
```
Baseline (2026-12-18): 1,153 Python tests OK (32 skipped on Windows), 182 JS pass, ruff clean.
Check `git diff --stat -- tests/golden` — no unintended golden changes. A real failure stops
the release; report the output.

## 3. Bump version and changelog
- Bump `__version__` in `src/rapidfoam/__init__.py` (hatch reads it dynamically — no
  `pyproject.toml` edit). Updater, User-Agent and packaging all read this constant.
- In `CHANGELOG.md`, rename `## [Unreleased]` to `## [X.Y.Z] - YYYY-MM-DD` (Keep a Changelog,
  today's date) and add a fresh empty `## [Unreleased]` section above it.
- Commit on `main` (conventional style; e.g. `chore(release): vX.Y.Z`). If the repo policy says a
  requested commit also pushes `main` and fast-forwards the cluster checkout, follow it only
  when clean and fast-forward; otherwise stop and ask.

## 4. Tag and publish (explicit owner approval)
```bash
git tag -a vX.Y.Z -m "RapidFOAM Studio vX.Y.Z"
git push origin vX.Y.Z
```
The tag triggers `.github/workflows/release.yml` (Windows + Linux build, tests, PyInstaller +
Velopack pack, GitHub Release with `RapidFOAMStudio-win-Setup.exe`, `RapidFOAMStudio-win-Portable.zip`,
`RapidFOAMStudio.AppImage`, `SHA256SUMS.txt`, auto-generated release notes).
- Watch: `gh run list --workflow "Build & Release Desktop App" --limit 3`, then
  `gh run watch <run-id>`.
- If a build fails, do not delete/re-tag silently — report and ask before any fix-forward.

## 5. Confirm and record
- `gh release view vX.Y.Z` — check every asset is present, including the full + delta `.nupkg`
  packages and `SHA256SUMS.txt`; tag and reported version match.
- Record the release result in the most recently modified handoff under `.handoffs/`.
- Report: tag, commit, workflow run URL, asset list, and anything not verified. Never push
  tags or releases without explicit approval.
