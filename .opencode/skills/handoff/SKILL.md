---
name: handoff
description: Compact the current conversation into .opencode/HANDOFF.md for the next RapidFOAM agent.
argument-hint: "What will the next session be used for?"
disable-model-invocation: true
---

# Handoff

Write or update the repo's live handoff document at `.opencode/HANDOFF.md` (repo root) so a fresh
agent can continue the work. Never commit it or `.opencode/BRIEF_FOR_OTHER_AI.md`; never put secrets,
passwords, tokens, private geometry, or never-commit data (`datasets/`, `docs/poster/`, STLs) in it.

## Steps

1. Read `.opencode/HANDOFF.md`, `AGENTS.md` and the active plan before editing, so current state is
   kept rather than duplicated. Preserve sections that are still true; update what moved on.
2. Put the current date and time at the top (Asia/Bangkok, `+07`) and tell the next agent that every
   claim was true then but may have moved on — check branches, cluster jobs, and remote state before
   acting on it.
3. Summarise this conversation: what was done, what was verified (tests, dry run, cluster check) and
   what was not, the current commit/branch and push state, active cluster jobs, pending steps and
   open owner decisions. Reference specs, plans, commits, result files, and URLs by path instead of
   copying their content.
4. Add a **Suggested skills** section naming the skill IDs the next agent should load for the work
   ahead (for example `study`, `release`, `code-review`).
5. If the user passed arguments, treat them as the next session's focus and tailor the document to
   it.
6. Keep the file concise and current: remove stale items that no longer apply.

## Rules

- Match the existing structure of `.opencode/HANDOFF.md`; edit in place rather than appending a
  second document.
- State only facts you checked in this session. Mark anything uncertain as unverified.
- Redact sensitive information before writing.
- Report where the handoff was saved and what changed.
