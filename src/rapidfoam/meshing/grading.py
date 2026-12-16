"""Background blockMesh grading (moved from geometry.py, Phase 2)."""

from __future__ import annotations

import math
from typing import Any

from rapidfoam.core.axes import flow_axis_index_sign, up_axis_index
from rapidfoam.core.faces import effective_ground_mode, face_assignments, face_role
from rapidfoam.geometry.stl import BBox

# Far/near cell-size ratio for graded background meshes. Keeps near-body cells
# at the base cell size while coarsening the far field by this factor (cutting
# ~90% of background cells on 0.5%-blockage open-road domains with beta <= 1.11
# and an identical body mesh to ratio 3). Narrow outer margins are automatically
# capped by MAX_CELL_GROWTH below so cell-to-cell growth never exceeds 1.20x.
DEFAULT_GRADING_RATIO = 8.0

# Best-practice ceiling on the cell-to-cell geometric growth rate (beta) in any
# graded blockMesh section. Caps the effective far/near ratio on narrow outer
# margins (e.g. a compact domain with a high grading_ratio) so adjacent cells
# never jump sharply in size; large open-road domains stay well below this limit.
MAX_CELL_GROWTH = 1.20

# "core" mode: background cells kept uniform (cubic) this many base cells beyond the
# outermost refined region. snappyHexMesh refines every background cell a region touches
# (up to one cell past its edge) and nCellsBetweenLevels 3 spreads each level change
# outward by less than three background cells in total, so 4 keeps every refined cell,
# transitions included, inside cubic background cells.
CORE_PADDING_CELLS = 4


def _graded_axis(
    extent: float,
    base_cell: float,
    ratio: float,
    fine_at_start: bool = True,
    max_cell_growth: float = MAX_CELL_GROWTH,
) -> tuple[int, float]:
    """Cell count and ``simpleGrading`` scalar for one blockMesh axis.

    Keeps the cell at the fine end at ~``base_cell`` while cells grow toward the
    far end by ``ratio`` (end/start), capping the effective ratio on narrow spans
    so the cell-to-cell growth rate ``beta`` stays at or below ``max_cell_growth``.
    Because the near-body cell is preserved, the graded axis needs fewer cells
    than a uniform axis of the same near-body resolution, so this cuts the
    far-field count rather than just redistributing it. Returns ``(cells, grading)``;
    ``grading`` is ``eff_ratio`` when the fine end is the block start (+local)
    and its reciprocal when the fine end is the end.

    The number of cells ``n`` solves the geometric series for the fixed first
    cell; the count is small (tens), so a linear search is exact and cheap.
    """
    if base_cell <= 0:
        return 1, 1.0
    n_uniform = max(1, round(extent / base_cell))
    if ratio <= 1.0 or n_uniform <= 2:
        return n_uniform, 1.0

    best_n = n_uniform
    best_err = None
    for n in range(1, n_uniform + 1):
        if n == 1:
            first = extent
        else:
            beta = ratio ** (1.0 / (n - 1))
            first = extent * (beta - 1.0) / (beta ** n - 1.0)
        err = abs(first - base_cell)
        if best_err is None or err < best_err:
            best_err = err
            best_n = n

    eff_ratio = ratio
    if max_cell_growth > 1.0 and (best_n <= 1 or ratio ** (1.0 / (best_n - 1)) > max_cell_growth):
        span = extent / base_cell
        n_cap = math.ceil(math.log(1.0 + (max_cell_growth - 1.0) * span) / math.log(max_cell_growth))
        if n_cap >= n_uniform or n_cap < 2:
            return n_uniform, 1.0
        lo_b, hi_b = 1.0, max_cell_growth
        for _ in range(48):
            mid = 0.5 * (lo_b + hi_b)
            if (mid ** n_cap - 1.0) / (mid - 1.0) < span:
                lo_b = mid
            else:
                hi_b = mid
        beta_cap = 0.5 * (lo_b + hi_b)
        eff_ratio = min(ratio, beta_cap ** (n_cap - 1))
        if eff_ratio <= 1.0 + 1e-6:
            return n_uniform, 1.0
        best_n = n_cap

    return best_n, (eff_ratio if fine_at_start else 1.0 / eff_ratio)


def _prod(values: list[int]) -> int:
    result = 1
    for value in values:
        result *= int(value)
    return result


def refined_extent(
    combined_bounds: BBox,
    refinement_regions: list[Any] | None = None,
    shell_distance: float = 0.0,
) -> tuple[list[float], list[float]]:
    """Bounding box of everything snappyHexMesh refines: the surfaces grown by the
    outermost distance shell, and every box refinement region."""
    lo = [float(v) - shell_distance for v in combined_bounds[0]]
    hi = [float(v) + shell_distance for v in combined_bounds[1]]
    for region in refinement_regions or []:
        if isinstance(region, dict) and isinstance(region.get("min"), (list, tuple)) \
                and isinstance(region.get("max"), (list, tuple)):
            for i in range(3):
                lo[i] = min(lo[i], float(region["min"][i]))
                hi[i] = max(hi[i], float(region["max"][i]))
    return lo, hi


def _core_axis(lo: float, hi: float, core_lo: float, core_hi: float, base: float,
               ratio: float) -> tuple[int, Any, dict[str, Any]]:
    """Cells and blockMesh grading for one axis: graded, uniform core, graded.

    The core holds a whole number of base cells (cubic); each outer section grows
    geometrically from about the base cell at the core to ``ratio`` × base at the wall.
    Returns ``(cells, grading, info)``: grading is 1 when the core spans the axis, else a
    list of ``[length fraction, cell fraction, expansion]`` sections (blockMesh
    multi-grading).
    """
    extent = hi - lo
    n_core = max(1, math.ceil((min(core_hi, hi) - max(core_lo, lo)) / base - 1e-9))
    core_len = n_core * base
    if core_len >= extent - 1e-9:
        n = max(1, round(extent / base))
        return n, 1.0, {"core_cells": n, "sections": [[extent, n, 1.0]]}
    start = max(lo, core_lo)
    if start + core_len > hi:
        start = hi - core_len
    sections = []
    low, high = start - lo, hi - (start + core_len)
    if low > 1e-9:
        n, g = _graded_axis(low, base, ratio, fine_at_start=False)
        sections.append([low, n, g])
    sections.append([core_len, n_core, 1.0])
    if high > 1e-9:
        n, g = _graded_axis(high, base, ratio, fine_at_start=True)
        sections.append([high, n, g])
    total = sum(sec[1] for sec in sections)
    if len(sections) == 1:
        return total, 1.0, {"core_cells": n_core, "sections": sections}
    grading = [[round(length / extent, 6), round(cells / total, 6), round(g, 6)] for length, cells, g in sections]
    info = {"core_cells": n_core, "core": [round(start, 6), round(start + core_len, 6)],
            "sections": [[round(length, 6), cells, round(g, 6)] for length, cells, g in sections]}
    return total, grading, info


def compute_block_grading(
    cfg: dict[str, Any],
    domain_box: dict[str, list[float]],
    combined_bounds: BBox,
    base_cell: float,
    refined: tuple[list[float], list[float]] | None = None,
) -> dict[str, Any]:
    """Derive the background ``simpleGrading`` and block cell counts.

    Grading is only applied on axes with an unambiguous fine side: the up axis
    toward the ground (or its positive-face variant when ground is ``+up``), and
    the lateral axis toward a symmetry plane. The flow axis is left uniform — the
    body sits mid-axis upstream/downstream, which a single block cannot
    centre-refine, and the wake boxes already resolve the downstream region.

    ``mesh_params.grading`` selects the mode:
        - ``"off"`` (default) / ``null`` / ``false``: uniform (1 1 1)
        - ``"auto"``: derive as above using ``grading_ratio``
        - ``"core"``: keep the background uniform (cubic) over ``refined`` (the extent of
          everything snappy refines, see :func:`refined_extent`) plus
          ``CORE_PADDING_CELLS`` base cells, and grade outward from there to every domain
          face on all three axes (blockMesh multi-grading), reaching ``grading_ratio`` ×
          the base cell at the walls. Unlike ``"auto"`` no refined cell is stretched.
        - ``[gx, gy, gz]``: explicit expansion ratios, uniform cell counts

    Grading is opt-in: measured on a real case it trims ~10–30% of the final
    cells but raises non-orthogonality/aspect ratio, so the quality-first default
    keeps the background uniform.
    """
    user_mesh = cfg.get("mesh_params", {})
    if not isinstance(user_mesh, dict):
        user_mesh = {}

    extents = [domain_box["max"][i] - domain_box["min"][i] for i in range(3)]
    uniform = [
        max(1, round(extents[i] / base_cell)) if base_cell and base_cell > 0 else 1
        for i in range(3)
    ]

    def _result(mode_name: str, grading: list[float], cells: list[int], ratio, axes):
        return {
            "mode": mode_name,
            "grading": [round(float(g), 6) for g in grading],
            "block_cells": [int(c) for c in cells],
            "uniform_cells": [int(c) for c in uniform],
            "ratio": ratio,
            "axes": axes,
            "cell_reduction": round(1.0 - _prod(cells) / max(_prod(uniform), 1), 4),
        }

    # Recomputing from an already-computed mesh_params dict (which carries a
    # `grading_info` provenance block) must honour the recorded mode rather than
    # mistaking the computed `grading` list for an explicit user override.
    prior = user_mesh.get("grading_info")
    if isinstance(prior, dict) and "mode" in prior:
        mode = prior.get("mode")
        if mode == "explicit" and isinstance(prior.get("grading"), (list, tuple)):
            return _result("explicit", [float(v) for v in prior["grading"]], uniform, None, {})
        mode = mode if mode in ("off", "core") else "auto"
    else:
        mode = user_mesh.get("grading", "off")

    if isinstance(mode, (list, tuple)):
        return _result("explicit", [float(v) for v in mode], uniform, None, {})
    if mode is None or mode is False or (isinstance(mode, str)
                                         and mode.strip().lower() in ("off", "none", "uniform")):
        return _result("off", [1.0, 1.0, 1.0], uniform, None, {})

    # --- auto ---
    try:
        ratio = float(user_mesh.get("grading_ratio", DEFAULT_GRADING_RATIO))
    except (TypeError, ValueError):
        ratio = DEFAULT_GRADING_RATIO
    if not math.isfinite(ratio) or ratio <= 1.0:
        return _result("off", [1.0, 1.0, 1.0], uniform, None, {})

    if isinstance(mode, str) and mode.strip().lower() == "core":
        if refined is None or not base_cell or base_cell <= 0:
            return _result("off", [1.0, 1.0, 1.0], uniform, None, {})
        pad = CORE_PADDING_CELLS * base_cell
        grading_core: list[Any] = []
        cells_core: list[int] = []
        core_axes: dict[str, Any] = {}
        for i in range(3):
            n, g, info = _core_axis(domain_box["min"][i], domain_box["max"][i],
                                    refined[0][i] - pad, refined[1][i] + pad, base_cell, ratio)
            cells_core.append(n)
            grading_core.append(g)
            core_axes["xyz"[i]] = dict(info, cells=n, uniform_cells=uniform[i])
        out = _result("core", [1.0, 1.0, 1.0], cells_core, round(ratio, 4), core_axes)
        out["grading"] = grading_core
        out["padding_cells"] = CORE_PADDING_CELLS
        return out

    flow_idx, _ = flow_axis_index_sign(cfg)
    up_idx = up_axis_index(cfg)
    lateral_idx = next(i for i in range(3) if i not in (flow_idx, up_idx))
    domain_faces = {d: face_role(cfg, name) for d, name in face_assignments(cfg).items()}

    def _role(idx: int, sign: str) -> str:
        return domain_faces.get(f"{sign}{'xyz'[idx]}", "")

    fine_side: dict[int, bool] = {}
    if effective_ground_mode(cfg) != "slip":
        if _role(up_idx, "-") == "ground":
            fine_side[up_idx] = True
        elif _role(up_idx, "+") == "ground":
            fine_side[up_idx] = False
    if _role(lateral_idx, "-") == "symmetry":
        fine_side[lateral_idx] = True
    elif _role(lateral_idx, "+") == "symmetry":
        fine_side[lateral_idx] = False

    grading = [1.0, 1.0, 1.0]
    cells = list(uniform)
    axes: dict[str, Any] = {}
    for idx, fine_at_start in fine_side.items():
        n, g = _graded_axis(extents[idx], base_cell, ratio, fine_at_start)
        if n == cells[idx] and g == 1.0:
            continue
        cells[idx] = n
        grading[idx] = g
        eff_ratio = g if g >= 1.0 else 1.0 / g
        axes["xyz"[idx]] = {
            "role": "ground" if idx == up_idx else "symmetry",
            "fine_side": "min" if fine_at_start else "max",
            "uniform_cells": uniform[idx],
            "cells": n,
            "grading": round(g, 6),
            "near_cell_m": round(base_cell, 6),
            "far_cell_m": round(base_cell * eff_ratio, 6),
        }
    return _result("auto", grading, cells, round(ratio, 4), axes)


__all__ = ["CORE_PADDING_CELLS", "DEFAULT_GRADING_RATIO", "MAX_CELL_GROWTH", "_graded_axis", "_prod",
           "compute_block_grading", "refined_extent"]
