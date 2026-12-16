"""Blow-up location and automatic-gap refinement diagnostics (Phase 1, revision 8).

The plan's ``auto_gap`` reopen rule asks whether a diverging run's blow-up location
lies in cells inside ``gapLevel`` refinement. The monitor / ``fieldMinMax`` function
object records the maxima of ``k``, ``omega`` and ``yPlus`` with their locations
(``postProcessing/fieldMinMax/<time>/fieldMinMax.dat``). This module reads those
locations, checks whether they fall inside any configured refinement region whose
name mentions a gap (e.g. the ground-gap box), and returns the data needed for the
cluster-side cell-set comparison against the actual ``gapLevel`` refinement.
Nothing here runs OpenFOAM; the cell-set count itself needs the mesh on the cluster.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from rapidfoam.core import caseconfig
from rapidfoam.postproc.fielddata import find_field_min_max_files, read_field_min_max


def blowup_locations(case_dir: str | Path) -> dict[str, dict[str, Any]]:
    """Latest max value and location of k, omega and yPlus from fieldMinMax, or {}."""
    base = Path(case_dir)
    data = read_field_min_max(find_field_min_max_files(base))
    out: dict[str, dict[str, Any]] = {}
    for field in ("k", "omega", "yPlus"):
        entry = data.get(field)
        if isinstance(entry, dict) and isinstance(entry.get("location"), list):
            out[field] = {
                "max": entry.get("max"),
                "location": entry.get("location"),
            }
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


def _inside_box(point: list[float], box_min: list[float], box_max: list[float]) -> bool:
    if len(point) < 3 or len(box_min) < 3 or len(box_max) < 3:
        return False
    return all(float(box_min[i]) <= float(point[i]) <= float(box_max[i]) for i in range(3))


def auto_gap_reopen_check(case_dir: str | Path) -> dict[str, Any]:
    """Data for the ``auto_gap`` reopen rule on a finished/diverged case.

    Returns the monitor status, the k/omega/yPlus maximum locations and which
    configured gap-named refinement regions contain them. On a diverged run,
    ``suspect`` is True when any recorded maximum location falls in a gap-named
    region; the definitive cells-inside-``gapLevel`` check is a cluster-side mesh
    operation and is recorded by the Phase 1 evaluator alongside this evidence.
    """
    base = Path(case_dir)
    status = read_monitor_status_file(base)
    locations = blowup_locations(base)
    cfg = caseconfig.read_case_config(case_dir=base)
    regions = (cfg.get("mesh_params") or {}).get("refinement_regions") or []
    region_hits: list[str] = []
    for name, entry in locations.items():
        loc = entry.get("location")
        if not isinstance(loc, list):
            continue
        for region in regions:
            if not isinstance(region, dict):
                continue
            rname = str(region.get("name", ""))
            if "gap" not in rname.lower():
                continue
            if _inside_box(loc, region.get("min", []), region.get("max", [])):
                label = f"{name}->{rname}"
                if label not in region_hits:
                    region_hits.append(label)
    diverged = bool(isinstance(status, dict) and status.get("status") == "diverged")
    return {
        "diverged": diverged,
        "monitor": status,
        "locations": locations,
        "gap_region_hits": region_hits,
        "suspect": bool(diverged and region_hits),
        "note": (
            "gap-named region hit by a recorded maximum location; confirm the cell is inside "
            "gapLevel refinement with the cluster mesh"
            if region_hits else
            "no recorded maximum location falls in a gap-named refinement region"
        ),
    }


__all__ = ["auto_gap_reopen_check", "blowup_locations", "read_monitor_status_file"]
