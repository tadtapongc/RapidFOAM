#!/usr/bin/env python3
"""snappyHexMesh layer fields -> first-layer coverage, and its small JSON summary.

snappyHexMesh's ``writeFlags layerFields`` writes ``nSurfaceLayers`` (the realised
layer count on every boundary face) next to the mesh. The generated pipeline
preserves those files into ``meshDiagnostics/`` before the processor directories
are removed. This module turns them into the metric that actually predicts the
near-wall y+ tail: the fraction of wetted faces that carry a prism layer at all
(the per-patch *average* in snappy's log cannot show that).

The fields hold a value for every cell (100-330 MB on fine and full-car meshes),
so the job runs this file once after meshing and writes the result to
``meshDiagnostics/first_layer.json`` (a few kB). The Studio and the evaluation
read that summary and only decode the fields when it is missing.

This file is the canonical kernel: it is copied verbatim into generated cases and
imported by ``rapidfoam.postproc.layerfields`` (and the domain-patch rule by
``rapidfoam.postproc.patchsets``), so the cluster and local results cannot drift.
It is deliberately dependency-free and annotation-free so it runs on the
cluster's Python (3.6+).

Files are OpenFOAM ``volScalarField`` dictionaries in the case's write format
(usually binary). The binary reader tries the two data offsets OpenFOAM can emit
and validates the decoded values against the declared count and a plausible
range, so an unexpected layout degrades to "unavailable" instead of returning
garbage.

Usage (in a case directory): ``python3 layer_summary.py [meshDiagnostics]``.
"""

import json
import math
import os
import re
import struct
import sys
from collections import Counter
from pathlib import Path

SUMMARY_NAME = "first_layer.json"
SUMMARY_SCHEMA = 1

# Boundary patches that belong to the wind-tunnel domain, not the body. A patch
# counts as a domain boundary when its name is a known domain patch or starts with
# a domain prefix (so a renamed ``inlet_2`` or ``ground_upstream`` still counts).
DOMAIN_PATCHES = frozenset({
    "symmetry", "inlet", "outlet", "ground", "farfield", "front", "back", ".*",
})
DOMAIN_PREFIXES = ("inlet", "outlet", "symmetry", "ground", "farfield")


def is_domain_patch(name):
    """True when a patch name is a domain boundary rather than a body surface."""
    key = name.strip('"').lower()
    return key in DOMAIN_PATCHES or key.startswith(DOMAIN_PREFIXES)


# nSurfaceLayers is a small non-negative count; the range also disambiguates the
# binary data offset (a one-byte shift produces implausible doubles).
_LAYER_BOUNDS = (-0.5, 1000.0)

_PATCH_HEADER_RE = re.compile(r'\s*"?([A-Za-z_][A-Za-z0-9_.()\-]*)"?\s*\{')
_ENTRY_RE = re.compile(r"\s*([A-Za-z_][A-Za-z0-9_]*)\s+")
_UNIFORM_RE = re.compile(r"([-+0-9.eE]+)\s*;")
# Non-empty list: `List<scalar> \nN\n(<data>)`. Empty list (no parens at all):
# `List<scalar> 0;` - snappy writes this for patches a processor does not own.
_NONUNIFORM_RE = re.compile(r"List<scalar>\s*\n\s*(\d+)\s*\n\s*\(")
_EMPTY_LIST_RE = re.compile(r"List<scalar>\s+0\s*;")
# Recovery when an unknown entry aborts a patch: jump to the next line-start
# patch header so one bad entry cannot drop every following patch.
_RECOVERY_RE = re.compile(r'\n[ \t]*"?[A-Za-z_][A-Za-z0-9_.()\-]*"?[ \t]*\n[ \t]*\{')
_CLOSE_RE = re.compile(r"\s*\}")
_ASCII_SCALAR_RE = re.compile(r"\s*([-+0-9.eE]+)")
_VALUE_KIND_RE = re.compile(r"(uniform|nonuniform)\s+")
_SEMI_RE = re.compile(r"\s*;")
_INTERNAL_RE = re.compile(r"internalField\s+")
_INTERNAL_LIST_RE = re.compile(r"nonuniform\s+List<scalar>\s*\n\s*(\d+)\s*\n\s*\(")


def _valid(values, bounds):
    if not values:
        return True
    lo, hi = bounds
    # A NaN or inf anywhere makes the sum non-finite, so min/max (unreliable with
    # NaN) only run on finite data. The per-value loop is the fallback for the
    # rare sum that overflows on its own.
    if math.isfinite(sum(values)):
        return lo <= min(values) and max(values) <= hi
    return all(math.isfinite(v) and lo <= v <= hi for v in values)


def _read_binary_scalars(text, start, count, bounds):
    """Decode ``count`` float64 values at the first layout that validates.

    OpenFOAM emits either ``(<data>)`` or ``(\\n<data>)`` for a binary list, so
    try both offsets. A candidate must decode to finite, plausible values *and*
    be followed by the closing ``)`` - a one-byte shift of mostly-zero data can
    look plausible but never lands on the closing token. Returns
    ``(values, end_index)`` or ``(None, start)``.
    """
    candidates = [start]
    if text[start:start + 1] == "\n":
        candidates.append(start + 1)
    elif text[start:start + 2] == "\r\n":
        candidates.append(start + 2)
    for offset in candidates:
        blob = text[offset:offset + 8 * count]
        if len(blob) < 8 * count:
            continue
        after = text[offset + 8 * count:offset + 8 * count + 32].lstrip(" \t\r\n")
        if not after.startswith(")"):
            continue
        try:
            values = list(struct.unpack("<%dd" % count, blob.encode("latin-1")))
        except struct.error:
            continue
        if _valid(values, bounds):
            return values, offset + 8 * count
    return None, start


def _read_ascii_scalars(text, start, count, bounds):
    values = []
    cursor = start
    while len(values) < count:
        match = _ASCII_SCALAR_RE.match(text, cursor)
        if not match:
            return None, start
        try:
            values.append(float(match.group(1)))
        except ValueError:
            return None, start
        cursor = match.end()
    if not _valid(values, bounds):
        return None, start
    return values, cursor


def _parse_value(text, cursor, binary, bounds):
    """Parse a ``value`` entry (uniform or nonuniform) starting at ``cursor``."""
    kind = _VALUE_KIND_RE.match(text, cursor)
    if not kind:
        return None, cursor
    cursor = kind.end()
    if kind.group(1) == "uniform":
        match = _UNIFORM_RE.match(text, cursor)
        if not match:
            return None, cursor
        return {"uniform": float(match.group(1))}, match.end()

    empty = _EMPTY_LIST_RE.match(text, cursor)
    if empty:
        return {"values": []}, empty.end()

    header = _NONUNIFORM_RE.match(text, cursor)
    if not header:
        return None, cursor
    count = int(header.group(1))
    start = header.end()
    if binary:
        values, end = _read_binary_scalars(text, start, count, bounds)
    else:
        values, end = _read_ascii_scalars(text, start, count, bounds)
    if values is None:
        return None, cursor
    close = text.find(")", end)
    cursor = close + 1 if close != -1 else end
    semi = _SEMI_RE.match(text, cursor)
    if semi:
        cursor = semi.end()
    return {"values": values}, cursor


def _skip_entry(text, cursor):
    """Skip a non-``value`` entry (a ``;`` statement or a nested block)."""
    semi = text.find(";", cursor)
    brace = text.find("{", cursor)
    if brace != -1 and (semi == -1 or brace < semi):
        depth = 1
        pos = brace + 1
        while depth and pos < len(text):
            char = text[pos]
            if char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
            pos += 1
        return pos
    return semi + 1 if semi != -1 else len(text)


def parse_layer_field(data, bounds=_LAYER_BOUNDS):
    """Parse a volScalarField (bytes) into ``{patch: {"values": [...]}}``.

    ``uniform`` patch values are reported as ``{"uniform": value}`` (their face
    count is not in the field file). Returns ``{}`` when the file cannot be
    parsed confidently.
    """
    text = data.decode("latin-1")  # 1:1 byte mapping keeps offsets exact
    binary = bool(re.search(r"^\s*format\s+binary\s*;", text[:2000], re.M))

    internal = _INTERNAL_RE.search(text)
    if not internal:
        return {}
    # The cell values are never used, only where they end: decoding and checking
    # millions of them was most of the cost. A binary list can contain any bytes,
    # so jump over its declared length before looking for boundaryField.
    cursor = internal.end()
    if binary:
        cell_list = _INTERNAL_LIST_RE.match(text, cursor)
        if cell_list:
            cursor = cell_list.end() + 8 * int(cell_list.group(1))

    boundary = text.find("boundaryField", cursor)
    if boundary == -1:
        return {}
    brace = text.find("{", boundary)
    if brace == -1:
        return {}
    cursor = brace + 1

    patches = {}
    while True:
        if _CLOSE_RE.match(text, cursor):
            break
        header = _PATCH_HEADER_RE.match(text, cursor)
        if header is None:
            # One unparseable entry must not drop every following patch: jump to
            # the next line-start patch header and carry on.
            recovery = _RECOVERY_RE.search(text, cursor)
            if recovery is None:
                break
            cursor = recovery.start() + 1
            continue
        name = header.group(1)
        cursor = header.end()
        entry = {}
        while True:
            close = _CLOSE_RE.match(text, cursor)
            if close:
                cursor = close.end()
                break
            key = _ENTRY_RE.match(text, cursor)
            if key is None:
                break
            if key.group(1) == "value":
                parsed, next_cursor = _parse_value(text, key.end(), binary, bounds)
                if parsed is None:
                    break
                entry.update(parsed)
                cursor = next_cursor
            else:
                cursor = _skip_entry(text, key.end())
        if entry:
            patches[name] = entry
    return patches


_BOUNDARY_PATCH_RE = re.compile(r"([^\s{}();]+)\s*\{[^{}]*?\bnFaces\s+(\d+)\s*;")


def read_face_counts(path):
    """``{patch: nFaces}`` from a ``polyMesh/boundary`` file (``{}`` when it is absent)."""
    try:
        text = Path(path).read_bytes().decode("latin-1")
    except OSError:
        return {}
    return {name: int(count) for name, count in _BOUNDARY_PATCH_RE.findall(text)}


def read_layer_fields(sources):
    """Merge layer fields from every processor into one per-patch view.

    ``sources`` may be file paths (a downloaded case) or raw bytes (a remote
    bundle entry), so the same aggregation serves both. A ``uniform`` patch value
    carries no face count: it is taken from the ``boundary`` file preserved next to
    the field, and a patch without one is marked ``uncounted``.
    """
    merged = {}
    for source in sources:
        counts = {} if isinstance(source, bytes) else read_face_counts(Path(source).with_name("boundary"))
        try:
            data = source if isinstance(source, bytes) else Path(source).read_bytes()
        except OSError:
            continue
        try:
            parsed = parse_layer_field(data)
        except (ValueError, struct.error):
            continue
        for name, entry in parsed.items():
            slot = merged.setdefault(name, {"values": [], "uniform": None})
            if "values" in entry:
                slot["values"].extend(entry["values"])
            elif "uniform" in entry:
                slot["uniform"] = entry["uniform"]
                if name in counts:
                    if not name.startswith("procBoundary"):  # not a real surface
                        slot["values"].extend([entry["uniform"]] * counts[name])
                else:
                    slot["uncounted"] = True
    return merged


def first_layer_coverage(sources):
    """Per-patch and wetted-body first-layer coverage from ``nSurfaceLayers``.

    ``sources`` are paths or raw field bytes. Returns ``available: False`` when no
    preserved field is found (cases generated before the pipeline preserved it, or
    a parser that declined).
    """
    merged = read_layer_fields(list(sources))
    if not merged:
        return {"available": False, "note": "no snappy layer field preserved"}

    patches = {}
    body_faces = 0
    body_layered = 0
    body_histogram = {}
    uncounted = sorted(name for name, entry in merged.items() if entry.get("uncounted")
                       and not is_domain_patch(name) and not name.startswith("procBoundary"))
    for name, entry in merged.items():
        values = entry.get("values") or []
        stats = {}
        if entry.get("uniform") is not None and not values:
            stats["uniform"] = entry["uniform"]
        if values:
            # Layer counts take a handful of distinct values: tally those once
            # instead of looping over millions of faces in Python.
            tally = Counter(values)
            layered = sum(n for value, n in tally.items() if value >= 0.5)
            histogram = {}
            for value, n in tally.items():
                key = int(round(value))
                histogram[key] = histogram.get(key, 0) + n
            stats.update({
                "faces": len(values),
                "layered": layered,
                "coverage": round(layered / len(values), 4),
                "mean": round(sum(values) / len(values), 3),
                "histogram": dict(sorted(histogram.items())),
            })
            if not is_domain_patch(name):
                body_faces += len(values)
                body_layered += layered
                for key, count in histogram.items():
                    body_histogram[key] = body_histogram.get(key, 0) + count
        patches[name] = stats

    uncounted_note = "" if not uncounted else (
        "; part of {} is not counted (uniform value, face count not preserved)".format(", ".join(uncounted)))
    if body_faces == 0:
        return {"available": False, "patches": patches,
                "note": "layer field found but no wetted patch values" + uncounted_note}

    body = {
        "faces": body_faces,
        "layered": body_layered,
        "coverage": round(body_layered / body_faces, 4),
        "histogram": dict(sorted(body_histogram.items())),
    }
    missing = body_faces - body_layered
    note = "first-layer coverage {:.0f}% of {:,} wetted faces ({:.0f}% carry no prism layer)".format(
        body["coverage"] * 100, body_faces, missing * 100.0 / body_faces) + uncounted_note
    return {"available": True, "patches": patches, "body": body, "note": note}


def find_layer_field_files(base_dir):
    """Preserved ``nSurfaceLayers`` files under ``meshDiagnostics/`` (sorted)."""
    return sorted(Path(base_dir).glob("*/nSurfaceLayers"))


def _int_keys(histogram):
    """JSON object keys are strings; layer counts are integers."""
    out = {}
    for key, count in (histogram or {}).items():
        try:
            out[int(key)] = int(count)
        except (TypeError, ValueError):
            continue
    return dict(sorted(out.items()))


def load_summary(path):
    """Read a ``first_layer.json`` written by :func:`write_summary`, or ``None``.

    Returns the same dict :func:`first_layer_coverage` returns (histogram keys as
    integers again). A file with another schema or unreadable JSON is ignored, so
    callers fall back to decoding the fields.
    """
    try:
        with open(str(path), "r", encoding="utf-8") as stream:
            raw = json.load(stream)
    except (OSError, ValueError):
        return None
    return summary_from_json(raw)


def summary_from_json(raw):
    """Validate a decoded summary object (see :func:`load_summary`)."""
    if not isinstance(raw, dict) or raw.get("schema") != SUMMARY_SCHEMA:
        return None
    coverage = raw.get("coverage")
    if not isinstance(coverage, dict) or not isinstance(coverage.get("available"), bool):
        return None
    for patch in (coverage.get("patches") or {}).values():
        if isinstance(patch, dict) and "histogram" in patch:
            patch["histogram"] = _int_keys(patch["histogram"])
    body = coverage.get("body")
    if isinstance(body, dict) and "histogram" in body:
        body["histogram"] = _int_keys(body["histogram"])
    return coverage


def write_summary(diag_dir):
    """Compute coverage from ``diag_dir/*/nSurfaceLayers`` and write ``diag_dir/first_layer.json``.

    Written atomically (temp file + rename). Returns the coverage dict.
    """
    diag = Path(diag_dir)
    files = find_layer_field_files(diag)
    coverage = first_layer_coverage(files)
    payload = {"schema": SUMMARY_SCHEMA, "source_files": len(files), "coverage": coverage}
    target = diag / SUMMARY_NAME
    tmp = diag / (SUMMARY_NAME + ".tmp")
    diag.mkdir(parents=True, exist_ok=True)
    with open(str(tmp), "w", encoding="utf-8") as stream:
        json.dump(payload, stream, indent=1, sort_keys=True)
        stream.write("\n")
    os.replace(str(tmp), str(target))
    return coverage


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    diag_dir = args[0] if args else "meshDiagnostics"
    try:
        coverage = write_summary(diag_dir)
    except Exception as exc:  # a summary must never fail the job
        print("layer summary failed: {}".format(exc))
        return 0
    print("{}: {}".format(os.path.join(diag_dir, SUMMARY_NAME), coverage.get("note", "")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
