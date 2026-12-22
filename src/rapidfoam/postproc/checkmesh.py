"""Mesh-quality reading and verification.

Parses the ``checkMesh`` log (``log.checkMesh``) and the per-patch layer table
from the ``snappyHexMesh`` log (``log.snappyHexMesh``) so a generated mesh can
be *measured*, not just produced. Surfaces the metrics that actually limit
solution quality: non-orthogonality, skewness, aspect ratio, concave cells,
illegal faces and boundary-layer dropout.

Nothing here runs OpenFOAM; it reads the logs the run scripts already write.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from rapidfoam.config import DEFAULT_CONFIG
from rapidfoam.core import caseconfig
from rapidfoam.postproc import layerfields
from rapidfoam.postproc.patchsets import is_domain_patch

# --- checkMesh metric patterns (tolerant of spacing and exponent signs) ---
_CELLS_RE = re.compile(r"^\s*cells:\s+(\d+)", re.MULTILINE)
_POINTS_RE = re.compile(r"^\s*points:\s+(\d+)", re.MULTILINE)
_FACES_RE = re.compile(r"^\s*faces:\s+(\d+)", re.MULTILINE)
_ASPECT_RE = re.compile(r"Max aspect ratio = ([-+0-9.eE]+)")
_NONORTHO_RE = re.compile(
    r"Mesh non-orthogonality Max:\s*([-+0-9.eE]+)\s+average:\s*([-+0-9.eE]+)"
)
_SKEW_RE = re.compile(r"Max skewness = ([-+0-9.eE]+)")
_VOLUME_RE = re.compile(
    r"Min volume = ([-+0-9.eE]+)\.\s*Max volume = ([-+0-9.eE]+)\."
    r"\s*Total volume = ([-+0-9.eE]+)"
)
_CONCAVE_FACES_RE = re.compile(
    r"There are (\d+) faces with concave angles.*?Max concave angle = ([-+0-9.eE]+)"
)
_CONCAVE_CELLS_RE = re.compile(
    r"Concave cells \(using face planes\) found, number of cells:\s*(\d+)"
)
_WARPED_RE = re.compile(
    r"There are (\d+) faces with ratio between projected and actual area < 0\.8"
)
_FLATNESS_RE = re.compile(
    r"Face flatness \(1 = flat, 0 = butterfly\) : min = ([-+0-9.eE]+)\s+average = ([-+0-9.eE]+)"
)
_DETERMINANT_RE = re.compile(
    r"Cell determinant \(wellposedness\) : minimum:\s*([-+0-9.eE]+)\s+average:\s*([-+0-9.eE]+)"
)
_WEIGHT_RE = re.compile(
    r"Face interpolation weight : minimum:\s*([-+0-9.eE]+)\s+average:\s*([-+0-9.eE]+)"
)
_VOLRATIO_RE = re.compile(
    r"Face volume ratio : minimum:\s*([-+0-9.eE]+)\s+average:\s*([-+0-9.eE]+)"
)
_FAILED_RE = re.compile(r"Failed (\d+) mesh checks")
_MESH_OK_RE = re.compile(r"\bMesh OK\b")
# checkMesh's closing line. A parallel run prints "Finalising parallel run"
# after it, so it need not be the last line; a killed run (OOM) never prints it.
_END_RE = re.compile(r"^\s*End\s*$", re.MULTILINE)

# Individual failure reasons (the "***" lines), for a readable verdict.
_NONORTHO_ERRORS_RE = re.compile(r"Number of non-orthogonality errors:\s*(\d+)")
_FACE_PYRAMIDS_RE = re.compile(r"(\d+) faces are incorrectly oriented")
_FACE_TETS_RE = re.compile(r"(\d+) faces with low quality or negative volume decomposition tets")
_SMALL_DET_RE = re.compile(r"Cells with small determinant.*?number of cells:\s*(\d+)")
_SMALL_WEIGHT_RE = re.compile(r"Faces with small interpolation weight.*?number of faces:\s*(\d+)")
_SMALL_VOLRATIO_RE = re.compile(r"Faces with small volume ratio.*?number of faces:\s*(\d+)")
_HIGH_SKEW_RE = re.compile(r"(\d+) highly skew faces detected")

_FAILURE_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (_NONORTHO_ERRORS_RE, "non-orthogonality error(s)"),
    (_FACE_PYRAMIDS_RE, "face(s) incorrectly oriented"),
    (_FACE_TETS_RE, "face(s) with low-quality/negative-volume decomposition tets"),
    (_HIGH_SKEW_RE, "highly skew face(s)"),
    (_SMALL_DET_RE, "cell(s) with small determinant"),
    (_SMALL_WEIGHT_RE, "face(s) with small interpolation weight"),
    (_SMALL_VOLRATIO_RE, "face(s) with small volume ratio"),
)

# Cell-type breakdown block ("Overall number of cells of each type:").
_CELL_TYPE_RE = re.compile(
    r"^\s*(hexahedra|prisms|wedges|pyramids|tet wedges|tetrahedra|polyhedra):\s+(\d+)",
    re.MULTILINE,
)

# Boundary patch table row (after the "Checking patch topology" header):
#   patch  faces  points  ok (closed|non-closed singly connected) (bbox) (bbox)
_PATCH_ROW_RE = re.compile(
    r'^\s*"?([^"\s]+)"?\s+(\d+)\s+(\d+)\s+'
    r"(ok|failed|notOk)\s*\(([^)]*)\)"
)
# The two bounding-box corners that end a patch-table row: (x y z) (x y z).
_BBOX_RE = re.compile(r"\(([^()]+)\)\s*\(([^()]+)\)\s*$")

# snappyHexMesh's final layer table reports the *average* number of layers added
# per patch, which is routinely fractional (e.g. 2.84 of a 3-layer target) and
# rarely near 100% on complex geometry: a real multi-part car measures ~3.3-6.1
# of 8 (41-76%). Coverage is therefore tiered, not binary:
#   >= LAYER_COVERAGE_GOOD   full stack (healthy)
#   >= LAYER_COVERAGE_MIN    partial stack (warning — normal on hard geometry;
#                            the realised y+ is the authoritative near-wall check)
#   <  LAYER_COVERAGE_MIN    real dropout (hard issue)
# Both thresholds are tunable per case via
# mesh_quality.verdict_bands.layer_coverage.
LAYER_COVERAGE_GOOD = 0.9
LAYER_COVERAGE_MIN = 0.5

# CFD-practical quality bands, independent of snappy's give-up limits.
#
# snappyHexMesh's ``meshQualityControls`` are where it stops *trying*, not where
# a mesh becomes good: non-orthogonality 65 and skewness 4 are survivable, not
# desirable. Each entry is ``key -> (good, caution, kind, label)`` where the
# value is judged:
#   kind "max": good <= value <= caution ; fail > caution
#   kind "min": good >= value >= caution ; fail < caution
#   kind "zero": good == 0 ; caution when positive (counts)
# The checkMesh *configured* limits still trigger the hard ``ok`` failure; these
# bands drive the good/usable/marginal verdict shown to the user.
#
# ``concave_cells`` is judged as a FRACTION of all cells, not a count:
# ``checkMesh -allGeometry`` flags the split-face hexes snappyHexMesh creates at
# every 2:1 octree refinement transition as concave, so a healthy snappy mesh
# always has some (typically ~0.5-3% of cells). Only an unusually large share
# points at a real geometry or snapping problem.
QUALITY_TIERS: dict[str, tuple[float, float, str, str]] = {
    "max_non_ortho": (60.0, 70.0, "max", "Max non-orthogonality"),
    "max_skewness": (2.0, 4.0, "max", "Max skewness"),
    "max_aspect_ratio": (50.0, 100.0, "max", "Max aspect ratio"),
    "min_determinant": (0.05, 0.001, "min", "Min cell determinant"),
    "min_interp_weight": (0.1, 0.01, "min", "Min face interpolation weight"),
    "min_volume_ratio": (0.05, 0.01, "min", "Min face volume ratio"),
    "concave_cells": (0.03, 0.10, "max", "Concave cells"),
    "layer_coverage": (LAYER_COVERAGE_GOOD, LAYER_COVERAGE_MIN, "min", "Boundary-layer coverage"),
}

# checkMesh's own fixed thresholds for the "***" checks that the bands above
# already grade. A "Failed N mesh checks" count fully explained by these is
# not a hard failure: the metric's band decides how bad it is. Anything else
# (face pyramids, decomposition tets, non-orthogonality errors, …) is.
# Entries: (stats key, checkMesh threshold or None, failure label). A ``None``
# threshold counts the check only when checkMesh listed it (skewness is also
# compared against snappy's configured limit, so the value alone is ambiguous).
# Calibrated on 48 real RapidFOAM meshes (3-element wing, ~4.1 M cells): every
# one fails checkMesh on 2.2-2.5% concave cells and 11-92 small-determinant
# cells, and some on skewness just above 4 — all graded, none fatal.
_GRADED_CHECK_THRESHOLDS: tuple[tuple[str, float | None, str], ...] = (
    ("min_determinant", 0.001, "small determinant"),
    ("min_interp_weight", 0.05, "small interpolation weight"),
    ("min_volume_ratio", 0.01, "small volume ratio"),
    ("max_skewness", None, "highly skew face"),
)

# Verdict ordering, worst last: index is severity.
_VERDICT_ORDER = ["good", "usable", "marginal", "bad"]
_VERDICT_LABEL = {
    "good": "Good",
    "usable": "Usable",
    "marginal": "Marginal",
    "bad": "Bad",
    "unknown": "Unknown",
}

# A patch whose layers are all present (coverage at or above
# LAYER_COVERAGE_GOOD) but whose realised stack is below this fraction of the
# requested thickness is flagged as thin — a warning, not a hard failure: snappy
# thins the stack near features to protect quality, and the authoritative
# near-wall check is the realised y+ (read_forces.py --yplus).
LAYER_THICKNESS_MIN = 0.7


def resolve_bands(
    bands: dict[str, dict[str, float]] | None = None,
) -> dict[str, tuple[float, float, str, str]]:
    """Merge user-supplied good/caution bands over the built-in defaults.

    ``bands`` may override ``good``/``caution`` per metric key; the comparison
    kind and human label always come from the built-in table so a partial
    override cannot change a metric's meaning.
    """
    resolved = dict(QUALITY_TIERS)
    if not isinstance(bands, dict):
        return resolved
    for key, band in bands.items():
        tier = resolved.get(key)
        if tier is None or not isinstance(band, dict):
            continue
        good = band.get("good", tier[0])
        caution = band.get("caution", tier[1])
        if isinstance(good, (int, float)) and isinstance(caution, (int, float)) \
                and not isinstance(good, bool) and not isinstance(caution, bool) \
                and math.isfinite(good) and math.isfinite(caution):
            if key == "concave_cells" and good == 0 and caution == 0:
                # The pre-fraction default (a count band "any concave cell is a
                # concern"). Every case_config.json generated before the change
                # carries it, so honouring it would re-condemn normal snappy
                # meshes. Use the fraction default; for a strict gate set a tiny
                # positive caution, e.g. {"good": 0, "caution": 1e-6}.
                continue
            resolved[key] = (float(good), float(caution), tier[2], tier[3])
    return resolved


def classify_value(
    key: str,
    value: float,
    tiers: dict[str, tuple[float, float, str, str]] | None = None,
) -> str:
    """Return ``good``/``usable``/``marginal`` for a single metric value.

    Unknown keys are treated as ``good`` so adding a metric never downgrades a
    verdict by accident.
    """
    tier = (tiers or QUALITY_TIERS).get(key)
    if tier is None or not math.isfinite(value):
        return "good"
    good, caution, kind, _ = tier
    if kind == "max":
        if value <= good:
            return "good"
        return "usable" if value <= caution else "marginal"
    if kind == "min":
        if value >= good:
            return "good"
        return "usable" if value >= caution else "marginal"
    # zero: any positive count is a concern
    return "good" if value <= 0 else "marginal"


# snappy layer table rows come in two shapes:
#   mid-run:  patch  faces  layers  near-wall-thickness  overall-thickness
#   final:    patch  faces  target  mesh  overall-thickness  coverage-percent
# Capture the patch token plus the whitespace-separated numeric tail and let
# the token count disambiguate.
_LAYER_ROW_RE = re.compile(
    r'^\s*"?([^"\s]+)"?\s+([-+0-9.eE]+(?:\s+[-+0-9.eE]+)*)\s*$'
)


# ============================================================
# LOG DISCOVERY
# ============================================================

def _glob_logs(base: Path, name: str) -> list[Path]:
    logs = [p for p in sorted(base.glob(f"{name}*")) if p.is_file()]
    if logs:
        return logs
    # Parallel runs still write to the case root, but be tolerant of processor
    # directories in case a caller points at a decomposed case.
    for proc_dir in sorted(base.glob("processor*")):
        logs.extend(p for p in sorted(proc_dir.glob(f"{name}*")) if p.is_file())
    return logs


def find_checkmesh_logs(base_dir: str | Path | None = None) -> list[Path]:
    """Find ``log.checkMesh*`` files (newest/log order)."""
    base = Path(base_dir) if base_dir else Path(".")
    return _glob_logs(base, "log.checkMesh")


def find_snappy_logs(base_dir: str | Path | None = None) -> list[Path]:
    """Find ``log.snappyHexMesh*`` files (newest/log order)."""
    base = Path(base_dir) if base_dir else Path(".")
    return _glob_logs(base, "log.snappyHexMesh")


# ============================================================
# PARSERS
# ============================================================

def _num(token: str) -> float | None:
    try:
        value = float(token)
    except (TypeError, ValueError):
        return None
    return value if math.isfinite(value) else None


def parse_checkmesh(text: str) -> dict[str, Any]:
    """Parse a ``checkMesh`` log into a metrics dictionary.

    Returns an empty dict when the text carries no recognisable checkMesh
    output, so it is safe to call on the snappy log or an arbitrary file.
    """
    stats: dict[str, Any] = {}

    def _int(pattern: re.Pattern[str], key: str) -> None:
        match = pattern.search(text)
        if match:
            stats[key] = int(match.group(1))

    def _float(pattern: re.Pattern[str], key: str, group: int = 1) -> None:
        match = pattern.search(text)
        if match:
            value = _num(match.group(group))
            if value is not None:
                stats[key] = value

    _int(_POINTS_RE, "points")
    _int(_FACES_RE, "faces")
    _int(_CELLS_RE, "cells")
    _float(_ASPECT_RE, "max_aspect_ratio")

    match = _NONORTHO_RE.search(text)
    if match:
        stats["max_non_ortho"] = _num(match.group(1))
        stats["avg_non_ortho"] = _num(match.group(2))

    _float(_SKEW_RE, "max_skewness")

    match = _VOLUME_RE.search(text)
    if match:
        for group, key in (
            (1, "min_volume"), (2, "max_volume"), (3, "total_volume")
        ):
            value = _num(match.group(group))
            if value is not None:
                stats[key] = value

    match = _CONCAVE_FACES_RE.search(text)
    if match:
        stats["concave_faces"] = int(match.group(1))
        angle = _num(match.group(2))
        if angle is not None:
            stats["max_concave_angle"] = angle

    _int(_CONCAVE_CELLS_RE, "concave_cells")
    _int(_WARPED_RE, "warped_faces")

    match = _FLATNESS_RE.search(text)
    if match:
        stats["min_flatness"] = _num(match.group(1))
        stats["avg_flatness"] = _num(match.group(2))

    match = _DETERMINANT_RE.search(text)
    if match:
        stats["min_determinant"] = _num(match.group(1))
        stats["avg_determinant"] = _num(match.group(2))

    match = _WEIGHT_RE.search(text)
    if match:
        stats["min_interp_weight"] = _num(match.group(1))
        stats["avg_interp_weight"] = _num(match.group(2))

    match = _VOLRATIO_RE.search(text)
    if match:
        stats["min_volume_ratio"] = _num(match.group(1))
        stats["avg_volume_ratio"] = _num(match.group(2))

    cell_types = {name: int(count) for name, count in _CELL_TYPE_RE.findall(text)}
    if cell_types:
        stats["cell_types"] = cell_types

    patches = parse_boundary_patches(text)
    if patches:
        stats["patches"] = patches

    failed = _FAILED_RE.search(text)
    if failed:
        stats["failed_checks"] = int(failed.group(1))
        stats["ok"] = False
    elif _MESH_OK_RE.search(text):
        stats["failed_checks"] = 0
        stats["ok"] = True

    failures: list[str] = []
    for pattern, label in _FAILURE_PATTERNS:
        match = pattern.search(text)
        if match:
            count = int(match.group(1))
            if count > 0:
                failures.append(f"{count} {label}")
                if pattern is _HIGH_SKEW_RE:
                    stats["highly_skew_faces"] = count
    if failures:
        stats["failures"] = failures
    if "highly_skew_faces" not in stats:
        max_skew = stats.get("max_skewness")
        if isinstance(max_skew, (int, float)) and max_skew <= 4.0:
            stats["highly_skew_faces"] = 0

    # Only a log with recognisable checkMesh output is judged; ``complete`` is
    # False when the run stopped before its "End" line, so the checks it never
    # reached cannot be read as passed.
    if stats:
        stats["complete"] = bool(_END_RE.search(text))

    return stats


def _parse_bbox(tail: str) -> list[list[float]] | None:
    """The ``(x y z) (x y z)`` corners at the end of a patch-table row, or None."""
    match = _BBOX_RE.search(tail.strip())
    if not match:
        return None
    try:
        lo = [float(v) for v in match.group(1).split()]
        hi = [float(v) for v in match.group(2).split()]
    except ValueError:
        return None
    if len(lo) != 3 or len(hi) != 3:
        return None
    return [lo, hi]


def _boxes_touch(a: list[list[float]], b: list[list[float]], tol: float) -> bool:
    """True when two axis-aligned boxes overlap or touch (within ``tol``) on every axis."""
    return all(a[0][k] <= b[1][k] + tol and b[0][k] <= a[1][k] + tol for k in range(3))


def _box_encloses(outer: list[list[float]], inner: list[list[float]], tol: float) -> bool:
    """True when ``outer`` contains ``inner`` on every axis (within ``tol``)."""
    return all(outer[0][k] <= inner[0][k] + tol and inner[1][k] <= outer[1][k] + tol for k in range(3))


def _touching_patches(name: str, patch_info: dict[str, dict[str, Any]]) -> list[str] | None:
    """Patches whose bounding box touches ``name``'s, or None without box data.

    Patch groups and regex rows (names with ``*``) are left out, and so is any
    patch whose box encloses ``name``'s (a far field wrapping the whole domain
    says nothing about contact). The tolerance is
    1e-6 of the largest box extent, enough for the round-off in checkMesh's
    printed corners.
    """
    own = patch_info.get(name, {}).get("bbox")
    if own is None:
        return None
    boxes = {
        other: info["bbox"]
        for other, info in patch_info.items()
        if other != name and "*" not in other and info.get("bbox") is not None
    }
    extent = max(
        [hi - lo for box in [own, *boxes.values()] for lo, hi in zip(box[0], box[1])] or [0.0]
    )
    tol = 1e-6 * max(extent, 1.0)
    return sorted(
        other for other, box in boxes.items()
        if _boxes_touch(own, box, tol) and not _box_encloses(box, own, tol)
    )


def parse_boundary_patches(text: str) -> dict[str, dict[str, Any]]:
    """Parse the "Checking patch topology" table.

    Returns ``{patch: {faces, points, closure, closed}}``, plus ``bbox``
    (``[[xmin, ymin, zmin], [xmax, ymax, zmax]]``) when the row ends with the
    two bounding-box corners. ``closure`` is the raw status phrase (e.g.
    ``closed singly connected``); ``closed`` is True only for a closed surface.
    """
    patches: dict[str, dict[str, Any]] = {}
    lines = text.splitlines()
    index = 0
    while index < len(lines):
        header = lines[index].lower()
        if "checking patch topology" in header:
            cursor = index + 1
            while cursor < len(lines):
                stripped = lines[cursor].strip()
                if not stripped:
                    if patches:
                        break
                    cursor += 1
                    continue
                row = _PATCH_ROW_RE.match(lines[cursor])
                if not row:
                    if patches:
                        break
                    cursor += 1
                    continue
                patch = row.group(1)
                closure = row.group(5).strip()
                patches[patch] = {
                    "faces": int(row.group(2)),
                    "points": int(row.group(3)),
                    "closure": closure,
                    "closed": closure.lower().startswith("closed"),
                }
                bbox = _parse_bbox(lines[cursor][row.end():])
                if bbox is not None:
                    patches[patch]["bbox"] = bbox
                cursor += 1
            if patches:
                break
        index += 1
    return patches


def _parse_layer_row(line: str) -> tuple[str, dict[str, float | int]] | None:
    """Parse one snappy layer-table data row, or return None for any other line."""
    match = _LAYER_ROW_RE.match(line)
    if not match:
        return None
    patch = match.group(1)
    if set(patch) <= set("- "):
        return None
    tokens = match.group(2).split()
    try:
        values = [float(token) for token in tokens]
    except ValueError:
        return None

    if len(values) == 4:
        faces, layers, near, overall = values
        return patch, {
            "faces": int(faces),
            "layers": int(layers),
            "near_wall_thickness": near,
            "overall_thickness": overall,
        }
    if len(values) == 5:
        faces, target, mesh, overall, percent = values
        entry: dict[str, float | int] = {
            "faces": int(faces),
            # snappy reports the *average* layers achieved, which is fractional
            # (e.g. 2.84). Keep the fraction so coverage is not understated.
            "layers": mesh,
            "target_layers": int(target),
            "overall_thickness": overall,
            "percent": percent,
        }
        if target > 0:
            entry["coverage"] = mesh / target
        return patch, entry
    return None


def parse_layer_coverage(text: str) -> dict[str, dict[str, float | int]]:
    """Parse snappyHexMesh's per-patch layer tables.

    Handles both the mid-run table (patch, faces, layers, near-wall and overall
    thickness) and the richer final table (patch, faces, target layers, mesh
    layers, overall thickness, coverage %). Later tables override earlier ones,
    so the returned values are the final mesh state.
    """
    result: dict[str, dict[str, float | int]] = {}
    lines = text.splitlines()
    index = 0
    while index < len(lines):
        header = lines[index].strip().lower()
        if "patch" in header and "faces" in header and "layers" in header:
            cursor = index + 1
            # Skip the secondary header (e.g. "near-wall overall"/"target mesh")
            # and the dashes rule up to the first parseable data row.
            while cursor < len(lines) and _parse_layer_row(lines[cursor]) is None:
                cursor += 1
            while cursor < len(lines):
                row = _parse_layer_row(lines[cursor])
                if row is None:
                    break
                patch, entry = row
                result[patch] = entry
                cursor += 1
            index = cursor
        else:
            index += 1
    return result


def read_checkmesh(files: Iterable[Path]) -> dict[str, Any]:
    """Merge checkMesh logs, later files overriding earlier values."""
    merged: dict[str, Any] = {}
    for path in files:
        try:
            stats = parse_checkmesh(path.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            continue
        merged.update(stats)
    return merged


# snappyHexMesh prints this when refinement stops at castellatedMeshControls.maxGlobalCells.
_CELL_LIMIT_RE = re.compile(r"No cells marked for refinement since reached limit\s+(\d+)")
# Layering summary lines at the tail of log.snappyHexMesh(.layering).
_ILLEGAL_FACES_RE = re.compile(
    r"(?:Detected|Finished meshing with)\s+(\d+)\s+illegal faces", re.IGNORECASE
)
_SNAPPY_TIME_RE = re.compile(r"Finished meshing in\s*=\s*([\d.]+)\s*s")
_SNAPPY_FINISHED_RE = re.compile(r"Finished meshing in\s*=", re.IGNORECASE)
_SNAP_ITER_RE = re.compile(r"snapp(?:ing|ed)\s+iteration\s*[:#]?\s*(\d+)", re.IGNORECASE)
_LAYER_ITER_RE = re.compile(r"layer\s+iteration\s*[:#]?\s*(\d+)", re.IGNORECASE)


def parse_layering_diagnostics(text: str) -> dict[str, Any]:
    """Extract final illegal-face count, completion and meshing time from snappyHexMesh logs.

    Later matches win so two-pass concatenated logs report the layering pass outcome.
    """
    text = text or ""
    illegal_matches = _ILLEGAL_FACES_RE.findall(text)
    time_matches = _SNAPPY_TIME_RE.findall(text)
    illegal_faces = int(illegal_matches[-1]) if illegal_matches else None
    snappy_time_s = _num(time_matches[-1]) if time_matches else None
    if not text.strip():
        completed: bool | None = None
    elif _SNAPPY_FINISHED_RE.search(text) or _END_RE.search(text):
        completed = True
    elif "create mesh for time" in text.lower() or "create time" in text.lower():
        completed = False
    else:
        completed = None
    available = illegal_faces is not None or snappy_time_s is not None
    return {
        "available": available,
        "illegal_faces": illegal_faces,
        "has_illegal": bool(illegal_faces and illegal_faces > 0),
        "snappy_time_s": round(snappy_time_s, 1) if snappy_time_s is not None else None,
        "complete": completed,
    }


def parse_snappy_iterations(text: str) -> dict[str, int | None]:
    """Highest snapping and layer iteration numbers printed in a snappyHexMesh log.

    Missing iteration numbers return None (an unlogged count is unknown, not zero).
    """
    text = text or ""
    snaps = [int(v) for v in _SNAP_ITER_RE.findall(text)]
    layers = [int(v) for v in _LAYER_ITER_RE.findall(text)]
    return {
        "snap_iterations": max(snaps) if snaps else None,
        "layer_iterations": max(layers) if layers else None,
    }


def read_layering_diagnostics(files: Iterable[Path]) -> dict[str, Any]:
    """Merge :func:`parse_layering_diagnostics` over snappy logs, later values winning."""
    merged: dict[str, Any] = {
        "available": False, "illegal_faces": None, "has_illegal": False,
        "snappy_time_s": None, "complete": None,
    }
    complete_values: list[bool] = []
    for path in files:
        try:
            diag = parse_layering_diagnostics(path.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            continue
        for key in ("illegal_faces", "snappy_time_s"):
            if diag.get(key) is not None:
                merged[key] = diag[key]
        if diag.get("illegal_faces") is not None:
            merged["has_illegal"] = bool(diag["illegal_faces"] > 0)
        if diag.get("complete") is not None:
            complete_values.append(bool(diag["complete"]))
        merged["available"] = bool(merged["available"] or diag.get("available"))
    if complete_values:
        merged["complete"] = all(complete_values)
    return merged


def read_snappy_iterations(files: Iterable[Path]) -> dict[str, int | None]:
    """Largest snapping/layer iteration numbers over snappy logs."""
    merged: dict[str, int | None] = {"snap_iterations": None, "layer_iterations": None}
    for path in files:
        try:
            values = parse_snappy_iterations(path.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            continue
        for key, value in values.items():
            if value is not None:
                merged[key] = max(value, merged[key] or 0)
    return merged


def parse_refinement_cap(text: str) -> dict[str, Any]:
    """Whether snappyHexMesh stopped refining at ``maxGlobalCells``.

    Once the limit is reached snappy stops marking cells, so the remaining refinement
    (often shells or wake boxes) is left unfinished in an order-dependent way: the mesh
    is not the one the settings describe. The cell count can still overshoot the limit,
    because it is only checked before each refinement iteration.
    """
    limits = [int(m) for m in _CELL_LIMIT_RE.findall(text)]
    return {"reached": bool(limits), "limit": limits[-1] if limits else None, "count": len(limits)}


def read_refinement_cap(files: Iterable[Path]) -> dict[str, Any]:
    """Merge :func:`parse_refinement_cap` over snappyHexMesh logs: reached if any log reached it."""
    merged: dict[str, Any] = {"reached": False, "limit": None, "count": 0}
    for path in files:
        try:
            cap = parse_refinement_cap(path.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            continue
        if cap["reached"]:
            merged = {"reached": True, "limit": cap["limit"], "count": merged["count"] + cap["count"]}
    return merged


def read_layer_coverage(files: Iterable[Path]) -> dict[str, dict[str, float | int]]:
    """Merge layer tables from snappyHexMesh logs, later values winning."""
    merged: dict[str, dict[str, float | int]] = {}
    for path in files:
        try:
            coverage = parse_layer_coverage(
                path.read_text(encoding="utf-8", errors="replace")
            )
        except OSError:
            continue
        merged.update(coverage)
    return merged


# ============================================================
# VERIFICATION
# ============================================================

def check_mesh_quality(
    stats: dict[str, Any] | None,
    layers: dict[str, dict[str, Any]] | None = None,
    target_layers: int | None = None,
    *,
    max_non_ortho: float = 65.0,
    max_skewness: float = 4.0,
    max_aspect_ratio: float | None = None,
    min_determinant: float | None = None,
    min_interp_weight: float | None = None,
    min_volume_ratio: float | None = None,
    bands: dict[str, dict[str, float]] | None = None,
    has_symmetry: bool = False,
) -> dict[str, Any]:
    """Compare parsed mesh metrics against quality limits.

    ``max_non_ortho``/``max_skewness`` default to snappyHexMesh's configured
    ``meshQualityControls``. ``min_determinant``/``min_interp_weight``/
    ``min_volume_ratio`` are the snappy gate the mesh was built with (pass the
    case's values via :func:`gate_limits`); unset, they fall back to the default
    main gate. ``max_aspect_ratio`` has no snappy gate: unset, it is the
    aspect-ratio ``caution`` band, so a preset that widens that band (``fine``,
    for y+ ~ 1 prisms) widens the pass/fail limit with it.
    A missing layer target only reports coverage, it does not flag dropout.

    ``bands`` optionally overrides the good/caution verdict thresholds per
    metric (see :func:`resolve_bands`); the built-in defaults are used when a
    metric is not overridden.

    ``has_symmetry`` marks a half model cut on a symmetry plane. There, body and
    boundary patches are legitimately non-closed along the cut, so open-patch
    reports are suppressed (only a full model can leak).
    """
    stats = stats or {}
    layers = layers or {}
    issues: list[str] = []
    warnings: list[str] = []
    tiers = resolve_bands(bands)

    if not stats and not layers:
        return {
            "available": False,
            "verdict": "unknown",
            "verdict_label": "Unknown",
            "stats": {},
            "metrics": [],
            "layers": {},
            "patches": {},
            "open_patches": [],
            "open_contact_patches": {},
            "cell_types": {},
            "issues": [],
            "warnings": [],
            "ok": False,
            "note": "no checkMesh or snappyHexMesh log found",
        }

    # A checkMesh log cut off before "End" (e.g. an OOM-killed serial run)
    # still carries the header counts but not the checks it never reached, so
    # it must not be rated: the verdict is "unknown" and the summary flags it.
    check_incomplete = stats.get("complete") is False
    if check_incomplete:
        issues.append(
            "checkMesh did not finish (no 'End' line in log.checkMesh; the run was "
            "probably killed), so the mesh checks are incomplete"
        )

    def _finite(value: Any) -> float | None:
        if isinstance(value, (int, float)) and not isinstance(value, bool) \
                and math.isfinite(value):
            return float(value)
        return None

    # Per-metric evaluation table: value, limit, and pass/fail. ``kind`` selects
    # the comparison direction (``max`` = upper bound, ``min`` = lower bound,
    # ``positive`` = must be > 0).
    metrics: list[dict[str, Any]] = []

    def _metric(label: str, key: str, limit: float, kind: str) -> float | None:
        value = _finite(stats.get(key))
        if value is None:
            return None
        if kind == "max":
            passed = value <= limit
            limit_text = f"<= {limit:g}"
        elif kind == "min":
            passed = value >= limit
            limit_text = f">= {limit:g}"
        else:  # positive
            passed = value > 0.0
            limit_text = "> 0"
        level = classify_value(key, value, tiers)
        entry: dict[str, Any] = {
            "key": key,
            "label": label,
            "value": value,
            "limit": limit,
            "limit_text": limit_text,
            "pass": passed,
            "level": level,
        }
        tier = tiers.get(key)
        if tier is not None:
            good, caution, _, _ = tier
            entry["good"] = good
            entry["caution"] = caution
        metrics.append(entry)
        if not passed:
            issues.append(f"{label} {value:g} violates {limit_text}")
        return value

    _metric("Max non-orthogonality", "max_non_ortho", max_non_ortho, "max")
    _metric("Max skewness", "max_skewness", max_skewness, "max")
    if max_aspect_ratio is None:
        max_aspect_ratio = tiers["max_aspect_ratio"][1]
    if min_determinant is None:
        min_determinant = _MAIN_GATE["minDeterminant"]
    if min_interp_weight is None:
        min_interp_weight = _MAIN_GATE["minFaceWeight"]
    if min_volume_ratio is None:
        min_volume_ratio = _MAIN_GATE["minVolRatio"]
    _metric("Max aspect ratio", "max_aspect_ratio", max_aspect_ratio, "max")
    _metric("Min cell volume", "min_volume", 0.0, "positive")
    _metric("Min cell determinant", "min_determinant", min_determinant, "min")
    _metric("Min face interpolation weight", "min_interp_weight", min_interp_weight, "min")
    _metric("Min face volume ratio", "min_volume_ratio", min_volume_ratio, "min")

    # Failed checks that a graded metric already accounts for (see
    # _GRADED_CHECK_THRESHOLDS); only the remainder is a hard failure.
    graded_failures = 0
    concave_cells = stats.get("concave_cells")
    if isinstance(concave_cells, int) and not isinstance(concave_cells, bool):
        total_cells = stats.get("cells")
        good_frac, caution_frac = tiers["concave_cells"][:2]
        entry = {
            "key": "concave_cells",
            "label": "Concave cells",
            "value": float(concave_cells),
            "limit": caution_frac,
            "limit_text": f"<= {caution_frac * 100:g}% of cells",
            "good": good_frac,
            "caution": caution_frac,
            "integer": True,
        }
        if isinstance(total_cells, int) and not isinstance(total_cells, bool) and total_cells > 0:
            fraction = concave_cells / total_cells
            entry["fraction"] = round(fraction, 6)
            entry["level"] = classify_value("concave_cells", fraction, tiers)
            share = f"{fraction * 100:.2g}% of cells"
        else:
            # Without a cell count the share is unknown: flag for a look, but
            # do not condemn the mesh on a count that is normal for snappy.
            entry["level"] = "good" if concave_cells == 0 else "usable"
            share = "share of cells unknown"
        entry["pass"] = entry["level"] != "marginal"
        metrics.append(entry)
        if concave_cells > 0:
            graded_failures += 1
            if entry["level"] == "marginal":
                issues.append(f"{concave_cells} concave cells ({share})")
            elif entry["level"] == "usable":
                warnings.append(
                    f"{concave_cells} concave cells ({share}); expected at "
                    f"snappyHexMesh refinement transitions in moderation"
                )

    for key, threshold, label in _GRADED_CHECK_THRESHOLDS:
        value = _finite(stats.get(key))
        listed = any(label in str(f) for f in stats.get("failures", []) or [])
        below = threshold is not None and value is not None and value < threshold
        if listed or below:
            graded_failures += 1

    # A listed failure no band grades (face pyramids, decomposition tets,
    # non-orthogonality errors) is always hard, whatever the count arithmetic.
    graded_labels = tuple(label for _, _, label in _GRADED_CHECK_THRESHOLDS)
    ungraded_listed = [
        f for f in stats.get("failures", []) or []
        if not any(label in str(f) for label in graded_labels)
    ]
    failed = stats.get("failed_checks")
    hard_failed = len(ungraded_listed)
    if isinstance(failed, int) and not isinstance(failed, bool) and failed > 0:
        hard_failed = max(hard_failed, failed - graded_failures)
        if hard_failed:
            issues.append(f"{failed} failed mesh check(s)")

    # Open (non-closed) body patches can mean leaking geometry — the highest
    # severity meshing defect, but only a FULL model can leak: a half model cut
    # on a symmetry plane is legitimately open along the cut, as are the domain
    # boundary patches (symmetry/inlet/outlet/ground/farField, the catch-all
    # ".*"; see postproc.patchsets). So on a symmetry case we do not report open
    # patches at all.
    # A body patch is also open, legitimately, where it meets another patch:
    # a car split into body, wheels and plinths, or wheels resting on the
    # ground. When checkMesh's bounding boxes show the open patch touching
    # another patch, it is reported as a warning ("open where it meets ..."),
    # not a fatal leak. Box contact is necessary but not sufficient for real
    # contact, so this can miss a hole in a part that also touches another; the
    # input-surface check (surfaceCheck) remains the leak gate for the STL.
    # An open patch touching nothing, or a log without boxes, stays fatal.
    open_patches: list[str] = []
    open_contact_patches: dict[str, list[str]] = {}
    patch_info = stats.get("patches")
    if isinstance(patch_info, dict) and not has_symmetry:
        for name, info in patch_info.items():
            if is_domain_patch(name):
                continue
            if info.get("closed") is False:
                touching = _touching_patches(name, patch_info)
                if touching:
                    open_contact_patches[name] = touching
                    warnings.append(
                        f"surface patch '{name}' is open where it meets "
                        f"{', '.join(repr(t) for t in touching)} (expected for touching parts)"
                    )
                else:
                    open_patches.append(name)
                    issues.append(f"open (non-closed) surface patch '{name}'")

    layer_entries: dict[str, dict[str, Any]] = {}
    layer_dropout = False
    for patch, info in layers.items():
        achieved = _finite(info.get("layers"))
        entry: dict[str, Any] = dict(info)
        # A per-patch target from snappy's final table wins over the case-wide
        # config value; otherwise fall back to the configured layer count. A target
        # of 0 is a patch configured without layers: nothing to judge.
        patch_target = info.get("target_layers")
        effective_target = (
            int(patch_target)
            if isinstance(patch_target, int) and not isinstance(patch_target, bool) and patch_target >= 0
            else target_layers
        )
        # Prefer the coverage the parser already derived (a fractional average
        # layer count / target from snappy's final table). Only synthesise it
        # from an integer achieved count when no coverage was available, so a
        # fractional result like 2.84/3 is not truncated to 2/3.
        coverage = _finite(info.get("coverage"))
        if coverage is None and effective_target and effective_target > 0 and achieved is not None:
            coverage = achieved / effective_target
        coverage_level: str | None = None
        if coverage is not None:
            entry["coverage"] = coverage
            coverage_level = classify_value("layer_coverage", coverage, tiers)
            shown = f"{achieved:g}" if achieved is not None else "?"
            target_text = effective_target if effective_target else "?"
            if coverage_level == "marginal":
                # Below the caution band: a real dropout worth a hard failure.
                layer_dropout = True
                issues.append(
                    f"boundary-layer dropout on '{patch}': "
                    f"{shown} of {target_text} layers "
                    f"({coverage * 100:.0f}% coverage)"
                )
            elif coverage_level == "usable":
                # Partial stack: normal on complex geometry (snappy drops layers
                # at edges/gaps), so a warning — the realised y+ decides.
                warnings.append(
                    f"partial boundary layer on '{patch}': "
                    f"{shown} of {target_text} layers "
                    f"({coverage * 100:.0f}% coverage; realised y+ is authoritative)"
                )
        # Thickness coverage (snappy's [%] column) is reported whenever known.
        # Flag a much-thinner-than-requested stack only when the layers are all
        # present (dropout/partial is already reported); the realised y+ is
        # authoritative.
        thickness = _finite(info.get("percent"))
        if thickness is not None:
            entry["thickness_fraction"] = round(thickness / 100.0, 4)
            if (coverage_level == "good"
                    and entry["thickness_fraction"] < LAYER_THICKNESS_MIN):
                warnings.append(
                    f"thin boundary layer on '{patch}': "
                    f"{entry['thickness_fraction'] * 100:.0f}% of the "
                    f"requested thickness"
                )
        layer_entries[patch] = entry

    ok = not issues and bool(stats or layers)

    # Overall verdict: the worst tier across every metric, downgraded to "bad"
    # when an ungraded checkMesh failure, an open patch or layer dropout
    # occurred. Failed checks that a graded metric explains (concave cells,
    # small determinant/weight/volume ratio) are judged by that metric's band.
    verdict = "good"
    for entry in metrics:
        level = entry.get("level", "good")
        if _VERDICT_ORDER.index(level) > _VERDICT_ORDER.index(verdict):
            verdict = level
    hard_fail = bool(open_patches) or layer_dropout or hard_failed > 0
    if hard_fail:
        verdict = "bad"
    elif warnings and verdict == "good":
        verdict = "usable"
    if check_incomplete and not hard_fail:
        # What the cut-off log shows is not the whole mesh; a hard failure it
        # already shows still stands, but nothing short of that can be rated.
        verdict = "unknown"
    verdict_label = _VERDICT_LABEL[verdict]

    if ok and not warnings and verdict == "good":
        note = "mesh quality OK"
    elif ok:
        note = f"mesh quality {verdict_label.lower()} — no hard failures"
        if warnings:
            note += "; " + "; ".join(warnings)
    else:
        note = f"{len(issues)} mesh-quality concern(s): " + "; ".join(issues)
    if verdict != "good":
        note = f"[{verdict_label}] " + note

    cell_types = stats.get("cell_types")
    if isinstance(cell_types, dict) and cell_types:
        total = sum(v for v in cell_types.values() if isinstance(v, int)) or 1
        cell_types = {
            name: {
                "count": int(count),
                "fraction": round(int(count) / total, 4),
            }
            for name, count in cell_types.items()
            if isinstance(count, int)
        }

    return {
        "available": True,
        "verdict": verdict,
        "verdict_label": verdict_label,
        "stats": stats,
        "metrics": metrics,
        "layers": layer_entries,
        "patches": patch_info if isinstance(patch_info, dict) else {},
        "open_patches": open_patches,
        "open_contact_patches": open_contact_patches,
        "cell_types": cell_types if isinstance(cell_types, dict) else {},
        "target_layers": target_layers,
        "failures": stats.get("failures", []),
        "issues": issues,
        "warnings": warnings,
        "ok": ok,
        "check_incomplete": check_incomplete,
        "note": note,
    }


# The default (main) snappy gate, used when a case does not say which gate built it.
_MAIN_GATE: dict[str, Any] = DEFAULT_CONFIG["mesh_quality"]

_GATE_KWARGS = (
    "max_non_ortho", "max_skewness", "min_determinant", "min_interp_weight", "min_volume_ratio",
)


def gate_limits(targets: dict[str, float]) -> dict[str, float]:
    """Keyword limits for :func:`check_mesh_quality` from :func:`checkmesh_targets_from_dict`.

    Only limits the case config actually carries are returned, so the rest keep
    :func:`check_mesh_quality`'s defaults.
    """
    return {key: targets[key] for key in _GATE_KWARGS if key in targets}


def checkmesh_targets_from_dict(cfg: dict[str, Any] | None) -> dict[str, float]:
    """Extract layer/quality targets from an already-loaded case config."""
    return caseconfig.mesh_targets(cfg)


def verdict_bands_from_dict(cfg: dict[str, Any] | None) -> dict[str, dict[str, float]]:
    """Extract per-metric good/caution bands from a case config, if present."""
    return caseconfig.verdict_bands(cfg)


def _load_config_dict(
    config_path: str | Path | None = None,
    case_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Load the effective case config (override-aware; see core.caseconfig)."""
    return caseconfig.read_case_config(config_path=config_path, case_dir=case_dir)


def _config_has_symmetry(config_dict: dict[str, Any] | None) -> bool:
    """True when a case is a half model (delegates to core.caseconfig)."""
    return caseconfig.has_symmetry(config_dict)


def checkmesh_targets_from_case(
    config_path: str | Path | None = None,
    case_dir: str | Path | None = None,
) -> dict[str, float]:
    """Read the layer/quality targets a case was generated with."""
    return caseconfig.mesh_targets(
        caseconfig.read_case_config(config_path=config_path, case_dir=case_dir)
    )


def mesh_quality_report(
    case_dir: str | Path | None = None,
    config_path: str | Path | None = None,
) -> dict[str, Any]:
    """End-to-end mesh-quality report for a generated/run case directory."""
    base = Path(case_dir) if case_dir else Path(".")
    stats = read_checkmesh(find_checkmesh_logs(base))
    snappy_logs = find_snappy_logs(base)
    layers = read_layer_coverage(snappy_logs)
    config_dict = _load_config_dict(config_path, base)
    targets = checkmesh_targets_from_dict(config_dict)
    summary = check_mesh_quality(
        stats,
        layers,
        int(targets["target_layers"]) if "target_layers" in targets else None,
        **gate_limits(targets),
        bands=verdict_bands_from_dict(config_dict),
        has_symmetry=_config_has_symmetry(config_dict),
    )
    # First-layer coverage from snappy's preserved nSurfaceLayers field: the
    # per-patch average cannot show how many faces carry no prism layer at all.
    summary["first_layer"] = layerfields.case_first_layer_coverage(base)
    summary["layering"] = read_layering_diagnostics(snappy_logs)
    summary["iterations"] = read_snappy_iterations(snappy_logs)
    return apply_refinement_cap(summary, read_refinement_cap(snappy_logs))


def apply_refinement_cap(summary: dict[str, Any], cap: dict[str, Any]) -> dict[str, Any]:
    """Attach a refinement-cap result to a :func:`check_mesh_quality` summary (in place).

    A capped mesh gets an issue and ``ok = False``; ``summary.mesh_fatal_issues`` then marks
    the run not usable. The graded verdict is left alone: the cells themselves may be fine.
    """
    summary["refinement_cap"] = cap
    if cap.get("reached"):
        message = (
            f"mesh truncated: snappyHexMesh stopped refining at maxGlobalCells ({cap.get('limit')}), "
            "so part of the requested refinement was not built"
        )
        summary.setdefault("issues", []).append(message)
        summary["ok"] = False
    return summary
