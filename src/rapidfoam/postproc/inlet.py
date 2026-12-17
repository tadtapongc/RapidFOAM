"""Read the stagnation-line inlet-turbulence probe (Phase 1 step 8).

The ``inletProbe`` probes function object writes
``postProcessing/inletProbe/<time>/inletProbe.dat`` (or ``probes.dat`` in some
builds) with one row per sampled time. This module reads the latest row and
compares the turbulence intensity at the probe with the inlet intensity.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

from rapidfoam.core import caseconfig


def find_probe_files(case_dir: str | Path, name: str = "inletProbe") -> list[Path]:
    base = Path(case_dir)
    root = base / "postProcessing" / name
    if not root.is_dir():
        return []
    files = [p for p in root.glob("*/*.dat") if p.is_file()]
    return sorted(files, key=lambda p: p.parent.name)


def parse_probe_dat(text: str) -> dict[str, Any]:
    """Parse the last numeric row of a probes.dat file into ``{field: value}``."""
    fields: list[str] | None = None
    rows: list[list[float]] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#"):
            tokens = line.lstrip("#").strip().split()
            if tokens and tokens[0].lower() == "time" and len(tokens) >= 2:
                fields = tokens
            continue
        parts = line.split()
        try:
            values = [float(v) for v in parts]
        except ValueError:
            continue
        if values:
            rows.append(values)
    if not rows:
        return {"available": False, "note": "no probe rows"}
    if fields is None:
        fields = ["Time"] + [f"field{i}" for i in range(1, len(rows[-1]))]
    row = rows[-1]
    data: dict[str, Any] = {"available": True, "time": row[0], "values": {}}
    for name, value in zip(fields[1:], row[1:]):
        data["values"][name] = value
    return data


def _parse_probe_field(text: str) -> dict[str, Any]:
    """Parse the v2606 per-field probes output (``probeLocations``/``k`` file)."""
    rows: list[list[float]] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        try:
            values = [float(v) for v in parts]
        except ValueError:
            continue
        if len(values) >= 2:
            rows.append(values)
    if not rows:
        return {"available": False}
    return {"available": True, "time": rows[-1][0], "value": rows[-1][1]}


def read_inlet_probe(case_dir: str | Path, name: str = "inletProbe") -> dict[str, Any]:
    base = Path(case_dir)
    files = find_probe_files(base, name)
    if files:
        data = parse_probe_dat(files[-1].read_text(encoding="utf-8", errors="replace"))
        if data.get("available"):
            data["file"] = str(files[-1])
        return data
    root = base / "postProcessing" / name
    if root.is_dir():
        dirs = sorted(
            (p for p in root.iterdir() if p.is_dir()),
            key=lambda p: float(p.name) if p.name.replace(".", "", 1).isdigit() else 0.0,
        )
        for d in reversed(dirs):
            fields: dict[str, float] = {}
            time = None
            for field in ("k", "omega"):
                path = d / field
                if not path.is_file():
                    continue
                parsed = _parse_probe_field(path.read_text(encoding="utf-8", errors="replace"))
                if parsed.get("available"):
                    fields[field] = float(parsed["value"])
                    time = parsed["time"]
            if fields:
                return {"available": True, "time": time, "values": fields, "file": str(d)}
    return {"available": False, "note": "no inletProbe output"}


def inlet_turbulence_summary(case_dir: str | Path, name: str = "inletProbe") -> dict[str, Any]:
    """Probe k/omega, turbulence intensity and the ratio to the inlet intensity."""
    base = Path(case_dir)
    probe = read_inlet_probe(base, name)
    cfg = caseconfig.read_case_config(case_dir=base)
    velocity = float((cfg.get("flow") or {}).get("velocity") or 0.0)
    inlet_i = (cfg.get("turbulence") or {}).get("intensity")
    inlet_i = float(inlet_i) if isinstance(inlet_i, (int, float)) else None
    if not probe.get("available"):
        return {"available": False, "note": probe.get("note", "no inletProbe output")}
    values = probe.get("values") or {}
    k = values.get("k")
    omega = values.get("omega")
    out: dict[str, Any] = {"available": True, "time": probe.get("time"), "k": k, "omega": omega,
                           "velocity": velocity, "inlet_intensity": inlet_i}
    if isinstance(k, (int, float)) and math.isfinite(k) and k >= 0 and velocity > 0:
        intensity = math.sqrt(2.0 * k / 3.0) / velocity
        out["intensity"] = intensity
        if inlet_i and inlet_i > 0:
            out["intensity_ratio"] = intensity / inlet_i
            out["below_half_inlet"] = bool(intensity < 0.5 * inlet_i)
    return out


__all__ = ["find_probe_files", "parse_probe_dat", "read_inlet_probe", "inlet_turbulence_summary"]
