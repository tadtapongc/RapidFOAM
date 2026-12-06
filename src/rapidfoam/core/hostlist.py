"""SLURM host lists (``cpu-a-[01-02,05],cpu-b``): expansion shared by config validation and the Studio."""

from __future__ import annotations

import re
from typing import Any

_RANGE_PART_RE = re.compile(r"([^\[\]]*)\[([^\[\]]+)\]([^\[\]]*)")


def expand_hostlist(expr: Any) -> list[str]:
    """Expand a SLURM host list: ``"cpu-a-[01-02,05],cpu-b"`` -> ``["cpu-a-01", "cpu-a-02", "cpu-a-05", "cpu-b"]``.

    Accepts a string or a list of strings (``slurm.exclude`` / ``slurm.nodelist`` may be either). Zero padding
    follows the range's first number. A part that is not a plain ``[a-b,c]`` range is kept verbatim.
    """
    if not expr:
        return []
    items = expr if isinstance(expr, list) else [expr]
    hosts: list[str] = []
    for item in items:
        text = str(item).strip()
        depth, start, parts = 0, 0, []
        for i, ch in enumerate(text):  # split on commas outside brackets
            if ch == "[":
                depth += 1
            elif ch == "]":
                depth -= 1
            elif ch == "," and depth == 0:
                parts.append(text[start:i])
                start = i + 1
        parts.append(text[start:])
        for part in (p.strip() for p in parts):
            if not part:
                continue
            match = _RANGE_PART_RE.fullmatch(part)
            if not match:
                hosts.append(part)
                continue
            prefix, ranges, suffix = match.groups()
            for rng in ranges.split(","):
                lo, sep, hi = rng.partition("-")
                if sep and lo.isdigit() and hi.isdigit() and int(lo) <= int(hi):
                    width = len(lo)
                    hosts.extend(f"{prefix}{n:0{width}d}{suffix}" for n in range(int(lo), int(hi) + 1))
                else:
                    hosts.append(f"{prefix}{rng}{suffix}")
    return hosts


def hostlist_value(raw: Any) -> str:
    """The ``#SBATCH`` value for a str-or-list node setting (``""`` when unset): list items are comma-joined."""
    if isinstance(raw, list):
        return ",".join(str(x).strip() for x in raw if str(x).strip())
    if isinstance(raw, str):
        return raw.strip()
    return ""
