"""snappyHexMesh layer fields -> first-layer coverage.

The parsing and coverage logic lives in the runtime kernel
``rapidfoam.runtime.layer_summary``, which the generated job also runs on the
cluster to write ``meshDiagnostics/first_layer.json``. This module re-exports it
for local callers and adds the case-level lookup: read the small summary when the
job wrote one, and decode the (large) ``nSurfaceLayers`` fields only when it did
not, e.g. cases meshed before the summary existed.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from rapidfoam.runtime.layer_summary import (
    _LAYER_BOUNDS,
    SUMMARY_NAME,
    _valid,
    first_layer_coverage,
    load_summary,
    parse_layer_field,
    read_layer_fields,
    summary_from_json,
)


def find_layer_field_files(base_dir: str | Path | None = None) -> list[Path]:
    """Locate preserved ``nSurfaceLayers`` files (meshDiagnostics first)."""
    base = Path(base_dir) if base_dir else Path(".")
    files = sorted((base / "meshDiagnostics").glob("*/nSurfaceLayers"))
    if files:
        return files
    for candidate in (base / "constant" / "nSurfaceLayers", base / "0" / "nSurfaceLayers"):
        if candidate.is_file():
            files.append(candidate)
    return files


def summary_path(base_dir: str | Path | None = None) -> Path:
    """Where the job writes the first-layer summary for a case."""
    base = Path(base_dir) if base_dir else Path(".")
    return base / "meshDiagnostics" / SUMMARY_NAME


def case_first_layer_coverage(base_dir: str | Path | None = None) -> dict[str, Any]:
    """First-layer coverage for a case: the job's summary if present, else the decoded fields.

    The result carries ``source``: ``"summary"`` or ``"fields"``.
    """
    summary = load_summary(summary_path(base_dir))
    if summary is not None:
        summary["source"] = "summary"
        return summary
    coverage = first_layer_coverage(find_layer_field_files(base_dir))
    coverage["source"] = "fields"
    return coverage


__all__ = [
    "_LAYER_BOUNDS",
    "_valid",
    "case_first_layer_coverage",
    "find_layer_field_files",
    "first_layer_coverage",
    "load_summary",
    "parse_layer_field",
    "read_layer_fields",
    "summary_from_json",
    "summary_path",
]
