#!/usr/bin/env python3
"""Submit a product-batch case directory to SLURM with idempotent retry against timeouts.

Usage:
  submit_product_batch.py --prefix p1_rel_s7_ CASES_ROOT MAP_TSV [--user USER] [--since YYYY-MM-DD]
"""

from __future__ import annotations

import argparse
import datetime
import os
import re
import subprocess
import time
from pathlib import Path


def _write_lf(path: Path, text: str) -> None:
    with Path(path).open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def _run(cmd: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, cwd=cwd, text=True, capture_output=True)


def read_existing(out: Path, prefix: str, user: str) -> dict[str, str]:
    existing: dict[str, str] = {}
    if out.is_file():
        for line in out.read_text(encoding="utf-8").splitlines():
            if "\t" in line:
                name, jid = line.split("\t", 1)
                if name.startswith(prefix):
                    existing[name] = jid
    sq = _run(["squeue", "-u", user, "-h", "-o", "%i\t%j"])
    for line in sq.stdout.splitlines():
        parts = line.split("\t")
        if len(parts) == 2 and parts[1].startswith(prefix):
            existing.setdefault(parts[1], parts[0])
    return existing


def write_map(out: Path, existing: dict[str, str]) -> None:
    lines = [f"{name}\t{jid}" for name, jid in sorted(existing.items())]
    _write_lf(out, "\n".join(lines) + ("\n" if lines else ""))


def find_existing(name: str, user: str, since: str) -> str | None:
    sq = _run(["squeue", "-u", user, "-h", "-o", "%i\t%j"])
    for line in sq.stdout.splitlines():
        parts = line.split("\t")
        if len(parts) == 2 and parts[1] == name:
            return parts[0]
    sa = _run(["sacct", "-u", user, "-S", since, "-h", "-o", "JobID,JobName%70"])
    for line in sa.stdout.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[1] == name and re.fullmatch(r"\d+", parts[0]):
            return parts[0]
    return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--prefix", required=True, help="Case directory name prefix (e.g. p1_rel_s7_)")
    parser.add_argument("--user", default=os.environ.get("USER", "tadtapongc"))
    parser.add_argument("--since", default=datetime.date.today().isoformat())
    parser.add_argument("cases_root", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args(argv)

    existing = read_existing(args.out, args.prefix, args.user)
    write_map(args.out, existing)
    print(f"already submitted: {len(existing)}", flush=True)
    dirs = sorted(d for d in args.cases_root.iterdir() if d.is_dir() and d.name.startswith(args.prefix))
    for d in dirs:
        if d.name in existing:
            continue
        submitted = False
        last_err = ""
        for _attempt in range(1, 7):
            proc = _run(["sbatch", "--parsable", "run.sh"], cwd=d)
            if proc.returncode == 0:
                jid = proc.stdout.strip().split(";")[0]
                if re.fullmatch(r"\d+", jid):
                    existing[d.name] = jid
                    write_map(args.out, existing)
                    print(f"[{len(existing)}/{len(dirs)}] {d.name} -> {jid}", flush=True)
                    submitted = True
                    break
            last_err = (proc.stderr or proc.stdout).strip().replace("\n", " ")[:200]
            time.sleep(3)
            found = find_existing(d.name, args.user, args.since)
            if found:
                existing[d.name] = found
                write_map(args.out, existing)
                print(f"[{len(existing)}/{len(dirs)}] {d.name} -> {found} (recovered)", flush=True)
                submitted = True
                break
            time.sleep(5)
        if not submitted:
            raise RuntimeError(f"failed to submit {d.name}: {last_err}")
    print(f"done: {len(existing)} jobs recorded in {args.out}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
