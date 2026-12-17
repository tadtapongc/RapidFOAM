"""Blow-up location and automatic-gap refinement diagnostics (Phase 1, revision 10).

The ``auto_gap`` reopen rule asks whether a diverging run's blow-up location lies
in cells inside ``gapLevel`` refinement. This module:

* reads the maxima of ``k``, ``omega`` and ``yPlus`` with their locations from
  ``fieldMinMax``;
* reads the ``gapLevel`` specifications from ``snappyHexMeshDict`` (and the
  layering dictionary when present);
* when the cluster mesh export is available (``constant/polyMesh/cellLevel`` and
  ASCII ``ccx/ccy/ccz`` fields written by ``postProcess -func writeCellCentres``),
  counts cells whose refinement level equals the ``gapLevel`` target and checks
  each blow-up location against the containing (nearest-centre) cell. The
  ``fieldMinMax`` location is the cell centre, so the nearest-centre match is exact
  for the recorded cell.

Nothing here runs OpenFOAM; the cluster-side fields are optional and the missing
data is reported as ``needs_cluster_check`` rather than guessed.
"""

from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Any, Sequence

from rapidfoam.core import caseconfig
from rapidfoam.postproc.fielddata import find_field_min_max_files, read_field_min_max

_GAP_LEVEL_RE = re.compile(r"gapLevel\s*\(\s*(\d+)\s+(\d+)\s+(\d+)\s*\)")


def blowup_locations(case_dir: str | Path) -> dict[str, dict[str, Any]]:
    """Latest max value and location of k, omega and yPlus from fieldMinMax, or {}."""
    base = Path(case_dir)
    data = read_field_min_max(find_field_min_max_files(base))
    out: dict[str, dict[str, Any]] = {}
    for field in ("k", "omega", "yPlus"):
        entry = data.get(field)
        if isinstance(entry, dict) and isinstance(entry.get("location"), list):
            out[field] = {"max": entry.get("max"), "location": entry["location"]}
    return out


def read_monitor_status_file(case_dir: str | Path) -> dict[str, Any] | None:
    path = Path(case_dir) / "monitor_status.json"
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def gap_level_specs(case_dir: str | Path) -> list[dict[str, int]]:
    """All ``gapLevel (cells minLevel maxLevel)`` entries in the snappy dictionaries."""
    base = Path(case_dir)
    specs: list[dict[str, int]] = []
    for name in ("snappyHexMeshDict", "snappyHexMeshDict_layering"):
        path = base / "system" / name
        if not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for match in _GAP_LEVEL_RE.finditer(text):
            spec = {"n_cells": int(match.group(1)), "min_level": int(match.group(2)),
                    "max_level": int(match.group(3)), "file": name}
            if spec not in specs:
                specs.append(spec)
    return specs


def _read_foam_list(path: Path) -> list[float] | None:
    """Read an ASCII OpenFOAM list/field internal list from ``path``; None if unreadable."""
    try:
        raw = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    if "format" in raw[:600] and re.search(r"format\s+binary\s*;", raw[:600]):
        return None
    # Strip C/C++ comments.
    raw = re.sub(r"/\*.*?\*/", " ", raw, flags=re.S)
    raw = re.sub(r"//[^\n]*", " ", raw)
    m = re.search(r"internalField\s+nonuniform\s+List<scalar>\s+(\d+)\s*\(", raw, re.S)
    if m:
        count = int(m.group(1))
        body = raw[m.end():]
    else:
        # polyMesh list: skip header and take the first parenthesised list.
        p = raw.find("(")
        if p < 0:
            return None
        before = raw[:p].strip().split()
        count = int(before[-1]) if before and before[-1].isdigit() else None
        body = raw[p + 1:]
    end = body.find(")")
    if count is None or end < 0:
        return None
    tokens = body[:end].replace("\n", " ").split()
    if len(tokens) != count:
        return None
    try:
        return [float(t) for t in tokens]
    except ValueError:
        return None


def read_cell_levels(case_dir: str | Path) -> list[float] | None:
    """Cell refinement levels from ``constant/polyMesh/cellLevel`` (ASCII), or None."""
    path = Path(case_dir) / "constant" / "polyMesh" / "cellLevel"
    if not path.is_file():
        return None
    return _read_foam_list(path)


def read_cell_centres(case_dir: str | Path) -> list[list[float]] | None:
    """Cell centres from ASCII ``ccx/ccy/ccz`` fields in the latest time dir, or None."""
    base = Path(case_dir)
    dirs = [p for p in base.iterdir() if p.is_dir() and p.name.replace(".", "", 1).isdigit()]
    dirs.sort(key=lambda p: float(p.name), reverse=True)
    for d in dirs:
        arrays = [_read_foam_list(d / f"cc{axis}") for axis in ("x", "y", "z")]
        if all(a is not None for a in arrays):
            if len({len(a) for a in arrays if a is not None}) != 1:
                return None
            n = len(arrays[0] or [])
            return [[float(arrays[0][i]), float(arrays[1][i]), float(arrays[2][i])] for i in range(n)]  # type: ignore[index]
    return None


def gap_level_cell_summary(
    cell_centres: Sequence[Sequence[float]] | None,
    cell_levels: Sequence[float] | None,
    specs: Sequence[dict[str, Any]],
    locations: dict[str, dict[str, Any]],
    *,
    other_levels: Sequence[int] = (),
) -> dict[str, Any]:
    """Count gap-level cells and classify blow-up locations by containing cell level."""
    if not specs:
        return {"available": False, "note": "no gapLevel configured", "gap_level_cells": 0,
                "blowup_in_gap_level": [], "blowup_locations": {}}
    gap_max = sorted({int(s["max_level"]) for s in specs})
    gap_set = set(gap_max)
    shared = [int(lv) for lv in other_levels if int(lv) in gap_set]
    out: dict[str, Any] = {
        "available": cell_centres is not None and cell_levels is not None,
        "gap_level_specs": [dict(s) for s in specs],
        "gap_max_levels": gap_max,
        "level_shared_with_other_regions": shared,
        "blowup_in_gap_level": [],
        "blowup_locations": {},
    }
    if cell_centres is None or cell_levels is None:
        out["note"] = ("cluster cellLevel / cell-centre fields not available; export "
                       "constant/polyMesh/cellLevel and ASCII ccx/ccy/ccz with "
                       "postProcess -func writeCellCentres to count gapLevel cells")
        return out
    if len(cell_centres) != len(cell_levels):
        out["note"] = "cellLevel and cell-centre counts differ"
        return out
    levels = [int(round(v)) for v in cell_levels]
    gap_cells = sum(1 for v in levels if v in gap_set)
    out["cell_count"] = len(levels)
    out["gap_level_cells"] = gap_cells
    # Nearest-cell match: fieldMinMax writes the cell centre as the location.
    for field, entry in locations.items():
        loc = entry.get("location")
        if not isinstance(loc, (list, tuple)) or len(loc) < 3:
            continue
        best_i = -1
        best_d2 = math.inf
        lx, ly, lz = float(loc[0]), float(loc[1]), float(loc[2])
        for i, c in enumerate(cell_centres):
            dx, dy, dz = float(c[0]) - lx, float(c[1]) - ly, float(c[2]) - lz
            d2 = dx * dx + dy * dy + dz * dz
            if d2 < best_d2:
                best_d2, best_i = d2, i
        if best_i >= 0:
            lv = levels[best_i]
            inside = lv in gap_set
            out["blowup_locations"][field] = {
                "cell": best_i, "cell_level": lv, "distance": round(math.sqrt(best_d2), 6),
                "inside_gap_level": inside, "location": [lx, ly, lz],
            }
            if inside:
                out["blowup_in_gap_level"].append(field)
    return out


def _other_refinement_levels(case_dir: Path) -> list[int]:
    cfg = caseconfig.read_case_config(case_dir=case_dir)
    mesh = cfg.get("mesh_params") or {}
    levels: list[int] = []
    surface = mesh.get("surface_level")
    if isinstance(surface, (list, tuple)):
        levels.extend(int(v) for v in surface if isinstance(v, (int, float)))
    for key in ("edge_level", "near_wake_level", "far_wake_level"):
        v = mesh.get(key)
        if isinstance(v, (int, float)):
            levels.append(int(v))
    gg = mesh.get("ground_gap")
    if isinstance(gg, dict) and isinstance(gg.get("level"), (int, float)):
        levels.append(int(gg["level"]))
    return levels


def auto_gap_reopen_check(
    case_dir: str | Path,
    *,
    cell_centres: Sequence[Sequence[float]] | None = None,
    cell_levels: Sequence[float] | None = None,
) -> dict[str, Any]:
    """Check whether a divergent run's blow-up location is in ``gapLevel`` cells.

    When the cluster mesh export is present, the cell-level test is authoritative;
    otherwise the result says ``needs_cluster_check: True`` and does not guess from
    the separate ground-gap box. ``suspect`` is True only when a diverged run has a
    recorded maximum in a cell whose level matches the ``gapLevel`` target.
    """
    base = Path(case_dir)
    status = read_monitor_status_file(base)
    locations = blowup_locations(base)
    specs = gap_level_specs(base)
    centres = cell_centres if cell_centres is not None else read_cell_centres(base)
    levels = cell_levels if cell_levels is not None else read_cell_levels(base)
    summary = gap_level_cell_summary(
        centres, levels, specs, locations, other_levels=_other_refinement_levels(base)
    )
    diverged = bool(isinstance(status, dict) and status.get("status") == "diverged")
    hits = list(summary.get("blowup_in_gap_level", []))
    out = {
        "diverged": diverged,
        "monitor": status,
        "locations": locations,
        "gap_level_specs": specs,
        "gap_level_cells": summary.get("gap_level_cells"),
        "blowup_in_gap_level": hits,
        "blowup_locations": summary.get("blowup_locations", {}),
        "level_shared_with_other_regions": summary.get("level_shared_with_other_regions", []),
        "cell_check_available": bool(summary.get("available")),
        "suspect": bool(diverged and hits),
        "needs_cluster_check": bool(diverged and summary.get("gap_level_cells") is None),
        "note": summary.get("note") or (
            "blow-up location is in gapLevel cells" if hits else
            "no blow-up location is in gapLevel cells"
        ),
    }
    return out


__all__ = [
    "auto_gap_reopen_check",
    "blowup_locations",
    "gap_level_cell_summary",
    "gap_level_specs",
    "read_cell_centres",
    "read_cell_levels",
    "read_monitor_status_file",
]
