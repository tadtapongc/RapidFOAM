#!/usr/bin/env python3
"""Submit product research cases with retry/idempotence against Slurm timeouts."""

from __future__ import annotations

import re
import subprocess
import sys
import time
from pathlib import Path


def _write_lf(path, text):
    with Path(path).open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


PREFIX = "p1_prod_follow_"


def run(cmd, cwd=None):
    return subprocess.run(cmd, cwd=cwd, text=True, capture_output=True)


def read_existing(out: Path) -> dict[str, str]:
    existing: dict[str, str] = {}
    if out.is_file():
        for line in out.read_text(encoding="utf-8").splitlines():
            if "\t" in line:
                name, jid = line.split("\t", 1)
                if name.startswith(PREFIX):
                    existing[name] = jid
    # Repair any submissions that succeeded despite a client timeout.
    sq = run(["squeue", "-u", "tadtapongc", "-h", "-o", "%i\t%j"])
    for line in sq.stdout.splitlines():
        parts = line.split("\t")
        if len(parts) == 2 and parts[1].startswith(PREFIX):
            existing.setdefault(parts[1], parts[0])
    return existing


def write_map(out: Path, existing: dict[str, str]) -> None:
    lines = [f"{name}\t{jid}" for name, jid in sorted(existing.items())]
    _write_lf(out, "\n".join(lines) + ("\n" if lines else ""))


def find_existing(name: str) -> str | None:
    sq = run(["squeue", "-u", "tadtapongc", "-h", "-o", "%i\t%j"])
    for line in sq.stdout.splitlines():
        parts = line.split("\t")
        if len(parts) == 2 and parts[1] == name:
            return parts[0]
    sa = run(["sacct", "-u", "tadtapongc", "-S", "2026-12-20", "-h", "-o", "JobID,JobName%60"])
    for line in sa.stdout.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[1] == name and re.fullmatch(r"\d+", parts[0]):
            return parts[0]
    return None


def main() -> int:
    cases_root = Path(sys.argv[1])
    out = Path(sys.argv[2])
    existing = read_existing(out)
    write_map(out, existing)
    print(f"already submitted: {len(existing)}", flush=True)
    dirs = sorted(d for d in cases_root.iterdir() if d.is_dir() and d.name.startswith(PREFIX))
    for index, d in enumerate(dirs, 1):
        if d.name in existing:
            continue
        submitted = False
        last_err = ""
        for attempt in range(1, 7):
            proc = run(["sbatch", "--parsable", "run.sh"], cwd=d)
            if proc.returncode == 0:
                jid = proc.stdout.strip().split(";")[0]
                if re.fullmatch(r"\d+", jid):
                    existing[d.name] = jid
                    write_map(out, existing)
                    print(f"[{len(existing)}/{len(dirs)}] {d.name} -> {jid}", flush=True)
                    submitted = True
                    break
            last_err = (proc.stderr or proc.stdout).strip().replace("\n", " ")[:200]
            time.sleep(3)
            found = find_existing(d.name)
            if found:
                existing[d.name] = found
                write_map(out, existing)
                print(f"[{len(existing)}/{len(dirs)}] {d.name} -> {found} (recovered)", flush=True)
                submitted = True
                break
            time.sleep(5)
        if not submitted:
            raise RuntimeError(f"failed to submit {d.name}: {last_err}")
    print(f"done: {len(existing)} jobs recorded in {out}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
