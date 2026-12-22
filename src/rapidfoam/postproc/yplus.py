"""Near-wall y+ reading and target verification.

Parses the ``yPlus`` function object output (``postProcessing/yPlus/<time>/yPlus.dat``)
which has the columns ``Time  patch  min  max  average``. Used to check that a
mesh's realised y+ matches the layer sizing target; a mismatch is the most
common cause of poor near-wall forces that is invisible in the force history.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Iterable

from rapidfoam.postproc.forces import _dir_time


def find_yplus_files(base_dir: str | Path | None = None) -> list[Path]:
    """Find yPlus.dat files, newest time directory last (handles parallel runs)."""
    base = Path(base_dir) if base_dir else Path(".")
    all_files: list[Path] = []

    yp_dir = base / "postProcessing" / "yPlus"
    if yp_dir.exists():
        for d in sorted(yp_dir.glob("*/"), key=_dir_time):
            f = d / "yPlus.dat"
            if f.exists():
                all_files.append(f)

    if not all_files:
        for proc_dir in sorted(base.glob("processor*")):
            pr = proc_dir / "postProcessing" / "yPlus"
            if pr.exists():
                for d in sorted(pr.glob("*/"), key=_dir_time):
                    f = d / "yPlus.dat"
                    if f.exists():
                        all_files.append(f)
                if all_files:
                    break

    return all_files


def read_yplus(files: Iterable[Path]) -> dict[str, dict[str, float]]:
    """Read yPlus.dat files into ``{patch: {min, max, average, time}}``.

    Later time directories override earlier ones, so the returned values are
    the most recent per patch. Malformed rows are skipped.
    """
    result: dict[str, dict[str, float]] = {}
    for path in files:
        try:
            with open(path, encoding="utf-8", errors="replace") as handle:
                for line in handle:
                    line = line.strip()
                    if not line or line.startswith("#"):
                        continue
                    parts = line.split()
                    if len(parts) < 5:
                        continue
                    try:
                        time = float(parts[0])
                        lo = float(parts[2])
                        hi = float(parts[3])
                        avg = float(parts[4])
                    except ValueError:
                        continue
                    patch = parts[1]
                    prev = result.get(patch)
                    if prev is None or time >= prev.get("time", -math.inf):
                        result[patch] = {"min": lo, "max": hi, "average": avg, "time": time}
        except OSError:
            continue
    return result


Y_PLUS_BANDS = ((0.0, 5.0), (5.0, 30.0), (30.0, 300.0), (300.0, math.inf))
"""y+ bands of the distribution: viscous sublayer, buffer layer, log layer, above it."""


def read_vtk_polydata(path: str | Path, field: str = "yPlus") -> tuple[list[float], list[float]]:
    """Face areas and face values of ``field`` from a legacy ASCII VTK polydata file.

    Reads ``POINTS``, ``POLYGONS`` (classic layout, or ``OFFSETS``/``CONNECTIVITY``
    of VTK 5.1) and the cell data, written either as ``SCALARS`` or as a ``FIELD``
    array. A polygon's area is the magnitude of half the sum of its edge cross
    products, exact for planar polygons. Raises ``ValueError`` when the file is not
    legacy ASCII polydata or the field is missing.
    """
    tokens = Path(path).read_text(encoding="utf-8", errors="replace").split()
    upper = [t.upper() for t in tokens]
    if "ASCII" not in upper[:40] or "POLYDATA" not in upper[:60]:
        raise ValueError(f"{path}: not legacy ASCII VTK polydata")

    def find(word: str, start: int = 0) -> int:
        try:
            return upper.index(word, start)
        except ValueError:
            raise ValueError(f"{path}: no {word} section") from None

    i = find("POINTS")
    n_points = int(tokens[i + 1])
    coords = [float(v) for v in tokens[i + 3:i + 3 + 3 * n_points]]
    points = [coords[3 * k:3 * k + 3] for k in range(n_points)]

    i = find("POLYGONS")
    n_faces = int(tokens[i + 1])
    faces: list[list[int]] = []
    if upper[i + 3] == "OFFSETS":
        n_off = n_faces  # VTK 5.1: the count is offsets, one more than faces
        offsets = [int(v) for v in tokens[i + 5:i + 5 + n_off]]
        j = find("CONNECTIVITY", i + 5 + n_off)
        conn = [int(v) for v in tokens[j + 2:j + 2 + offsets[-1]]]
        faces = [conn[offsets[k]:offsets[k + 1]] for k in range(n_off - 1)]
        n_faces = len(faces)
    else:
        j = i + 3
        for _ in range(n_faces):
            size = int(tokens[j])
            faces.append([int(v) for v in tokens[j + 1:j + 1 + size]])
            j += size + 1

    areas: list[float] = []
    for face in faces:
        sx = sy = sz = 0.0
        for a, b in zip(face, face[1:] + face[:1]):
            p, q = points[a], points[b]
            sx += p[1] * q[2] - p[2] * q[1]
            sy += p[2] * q[0] - p[0] * q[2]
            sz += p[0] * q[1] - p[1] * q[0]
        areas.append(0.5 * math.sqrt(sx * sx + sy * sy + sz * sz))

    i = find("CELL_DATA")
    k = i + 2
    while k < len(tokens):
        if upper[k] == "SCALARS" and tokens[k + 1] == field:
            start = k + 4 if upper[k + 4] == "LOOKUP_TABLE" else k + 3
            if upper[start] == "LOOKUP_TABLE":
                start += 2
            values = [float(v) for v in tokens[start:start + n_faces]]
            break
        if tokens[k] == field and k + 3 < len(tokens) and upper[k - 1] != "SCALARS":
            n_comp, n_tuples = int(tokens[k + 1]), int(tokens[k + 2])
            if n_comp == 1 and n_tuples == n_faces:
                values = [float(v) for v in tokens[k + 4:k + 4 + n_faces]]
                break
        k += 1
    else:
        raise ValueError(f"{path}: no cell field {field!r}")
    if len(values) != n_faces:
        raise ValueError(f"{path}: {field!r} has {len(values)} values for {n_faces} faces")
    return areas, values


def yplus_distribution(areas: list[float], values: list[float]) -> dict[str, object]:
    """Area-weighted y+ distribution: total area, mean, percentiles and band shares.

    ``bands`` maps ``"0-5"``, ``"5-30"``, ``"30-300"``, ``"300+"`` to the share of
    wall area (0-1) whose face y+ lies in that band (lower bound inclusive).
    ``buffer_fraction`` is the 5-30 share the from-zero plan reports.
    ``above_100_fraction`` is the share of wall area with realised y+ > 100, the
    tail reported by every Phase 1 solve and search run (plan §3.4).
    """
    pairs = [(v, a) for v, a in zip(values, areas) if math.isfinite(v) and a > 0]
    total = sum(a for _, a in pairs)
    if not pairs or total <= 0:
        return {"available": False, "note": "no wall faces with a finite y+"}
    pairs.sort()
    mean = sum(v * a for v, a in pairs) / total

    def percentile(q: float) -> float:
        target, run = q * total, 0.0
        for v, a in pairs:
            run += a
            if run >= target:
                return v
        return pairs[-1][0]

    bands = {}
    for lo, hi in Y_PLUS_BANDS:
        name = f"{lo:g}-{hi:g}" if math.isfinite(hi) else f"{lo:g}+"
        bands[name] = round(sum(a for v, a in pairs if lo <= v < hi) / total, 4)
    return {
        "available": True,
        "faces": len(pairs),
        "area_m2": total,
        "mean": round(mean, 2),
        "percentiles": {f"p{int(q * 100)}": round(percentile(q), 2) for q in (0.01, 0.05, 0.5, 0.95, 0.99)},
        "bands": bands,
        "buffer_fraction": bands["5-30"],
        "above_100_fraction": round(sum(a for v, a in pairs if v > 100.0) / total, 4),
    }


def find_yplus_surfaces(base_dir: str | Path | None = None) -> list[Path]:
    """All wall y+ samples of the newest time (one file per patch, or one combined file)."""
    root = (Path(base_dir) if base_dir else Path(".")) / "postProcessing" / "yPlusSurfaces"
    if not root.is_dir():
        return []
    for d in sorted(root.glob("*/"), key=_dir_time, reverse=True):
        files = sorted(d.glob("*.vtk"))
        if files:
            return files
    return []


def find_yplus_surface(base_dir: str | Path | None = None) -> Path | None:
    """The newest wall y+ sample (``postProcessing/yPlusSurfaces/<time>/*.vtk``), or None."""
    files = find_yplus_surfaces(base_dir)
    return files[0] if files else None


def read_yplus_distribution(base_dir: str | Path | None = None) -> dict[str, object]:
    """The case's area-weighted wall y+ distribution, from its newest y+ samples.

    Reads every ``*.vtk`` of the newest time: per-patch files from the per-patch
    surface objects (``yplus_<patch>``) give a per-patch breakdown, and their areas
    and values are combined for the total distribution. A single combined file still
    works (no per-patch breakdown). Written when ``field_outputs.y_plus_distribution``
    is on; returns ``{"available": False, "note": ...}`` when there is no readable sample.
    """
    paths = find_yplus_surfaces(base_dir)
    if not paths:
        return {"available": False, "note": "no y+ surface sample (field_outputs.y_plus_distribution off?)"}
    all_areas: list[float] = []
    all_values: list[float] = []
    patches: dict[str, dict[str, object]] = {}
    for path in paths:
        try:
            areas, values = read_vtk_polydata(path)
        except (OSError, ValueError, IndexError) as exc:
            return {"available": False, "note": f"y+ surface sample unreadable: {exc}"}
        all_areas.extend(areas)
        all_values.extend(values)
        patch = path.stem
        if patch.startswith("yplus_"):
            patch = patch[len("yplus_"):]
        patch_dist = yplus_distribution(areas, values)
        if patch_dist.get("available"):
            patches[patch] = patch_dist
    result = yplus_distribution(all_areas, all_values)
    result["time"] = _dir_time(paths[0].parent)
    result["file"] = str(paths[0])
    if patches:
        result["patches"] = patches
    return result


def check_yplus_target(
    data: dict[str, dict[str, float]],
    target: float | None,
    wall_function_tiers: tuple[float, float] = (30.0, 300.0),
    tolerance: float = 0.5,
    wall_resolved_max: float = 5.0,
) -> dict[str, object]:
    """Compare realised y+ against the sizing target.

    ``target`` is the requested y+ for the near-wall cell centre. A patch is
    "on target" when its average y+ is within +/-``tolerance`` (fraction) of the
    target.

    The "acceptable" fallback is regime-aware: a wall-function target (y+ >= 30)
    tolerates anything in ``wall_function_tiers``, while a wall-resolved target
    (y+ <= 5) tolerates only ``wall_resolved_max``. A low target realised far
    above its band is off-target, not acceptable.
    """
    if not data:
        return {"available": False, "note": "no yPlus output found"}

    lo_tier, hi_tier = wall_function_tiers
    per_patch: dict[str, dict[str, object]] = {}
    worst: tuple[float, str] | None = None

    def _acceptable(avg: float) -> bool:
        if target and 0 < target <= wall_resolved_max:
            return avg <= wall_resolved_max
        return lo_tier <= avg <= hi_tier

    for patch, stats in data.items():
        avg = stats.get("average")
        if avg is None or not math.isfinite(avg):
            status = "unknown"
        elif target and target > 0:
            ratio = avg / target
            if abs(ratio - 1.0) <= tolerance:
                status = "on_target"
            elif _acceptable(avg):
                status = "acceptable"
            else:
                status = "off_target"
        else:
            status = "on_target" if _acceptable(avg) else "off_target"

        per_patch[patch] = {**stats, "status": status}
        if status == "off_target" and (worst is None or (avg or 0) > worst[0]):
            worst = (avg or 0.0, patch)

    if target is None or target <= 0:
        return {
            "available": True,
            "target": None,
            "patches": per_patch,
            "off_target": [p for p, s in per_patch.items() if s["status"] == "off_target"],
            "note": "no y+ target configured; showing realised values only",
        }

    band_lo = target * (1.0 - tolerance)
    band_hi = target * (1.0 + tolerance)
    off_target = [p for p, s in per_patch.items() if s["status"] == "off_target"]
    unknown = [p for p, s in per_patch.items() if s["status"] == "unknown"]
    if off_target:
        note = (
            f"y+ target {target:g} missed on {len(off_target)} patch(es): "
            + ", ".join(
                f"{p} avg {per_patch[p]['average']:.1f}" for p in off_target
            )
            + f" (target band {band_lo:.1f}-{band_hi:.1f})"
        )
    elif len(unknown) == len(per_patch):
        note = f"y+ target {target:g} not checked"
    elif unknown:
        note = f"y+ target {target:g} met on {len(per_patch) - len(unknown)} of {len(per_patch)} patch(es)"
    else:
        note = f"y+ target {target:g} met on all {len(per_patch)} patch(es)"
    if unknown:
        note += f"; no valid average y+ on {', '.join(unknown)}"

    return {
        "available": True,
        "target": target,
        "band": [round(band_lo, 2), round(band_hi, 2)],
        "patches": per_patch,
        "off_target": off_target,
        "worst_patch": worst[1] if worst else None,
        "note": note,
    }
