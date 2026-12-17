# AGENTS.md — RapidFOAM

Instructions for AI coding agents (Codex, Gemini, Cursor, Claude and others).

**The rules live in [CLAUDE.md](CLAUDE.md); read it first and follow it as written.** It is not
Claude-specific: commands, import boundaries, single sources of truth, golden-file policy,
Python 3.9 / 3.6 limits, lint and test gates, and the config-option checklist all apply to
every agent. This file only adds what CLAUDE.md does not say.

Then read, as needed:

1. [docs/KNOWLEDGE_BASE.md](docs/KNOWLEDGE_BASE.md) — architecture, data flow, module contracts,
   gotchas, how-tos. Read the section for a module before changing it.
2. [README.md](README.md) — user docs and the full configuration table.
3. [CHANGELOG.md](CHANGELOG.md) `[Unreleased]` — what changed recently.
4. [benchmarks/README.md](benchmarks/README.md) and
   `benchmarks/sensitivity/notes/mesh_setting_from_zero.md` — the validation suite and the
   mesh-setting study (approved plan, pre-registered rules; do not edit reference values or pass rules
   after seeing a result). Plan revision 15 (2026-12-18), pre-registered at tag
   `mesh-setting-study-from-zero-v15`; Phase 1 step 1 was approved and submitted 2026-12-18 (168 jobs),
   later steps await their own go-aheads, and open decisions are listed in its §12. `benchmarks/check_plan.py`
   checks plan-artifact consistency. Finished studies are in `benchmarks/sensitivity/archive/`.

## Working agreements

- Commit only when the owner asks. A requested commit also pushes `main` and fast-forwards the
  cluster checkout — only when each is a clean fast-forward; otherwise stop and ask.
- Never commit `.claude/HANDOFF.md`, `.claude/BRIEF_FOR_OTHER_AI.md`, `.claude/worktrees/`,
  `.claude/launch.json`, `datasets/`, `docs/poster/`, `*.rapidfoam-cluster.json`, thesis PDFs,
  DrivAer geometry or secrets (committed agent skills live in `.claude/skills/`). The team EV car
  geometry (`ev_car.stl`, `EV_assem_openfoam*.STL`) is
  private: never commit, upload or publish it (Zenodo/paper carry only its SHA-256 and numbers).
- Ask before cancelling cluster jobs, deleting cases or folders, expensive submissions, downloads,
  and pushing tags or releases. Never ask for, type or store a password.
- Report honestly: say what was verified (tests, dry run, Studio check) and what was not
  (OpenFOAM is not installed locally; real meshes and solves run on the cluster).
- Give a clear recommendation for every decision you put to the owner.

The owner's live session state (running jobs, next steps) is kept outside git; if you have been
given `.claude/HANDOFF.md` (live state) and `.claude/BRIEF_FOR_OTHER_AI.md` (standing brief), read
them before starting.
