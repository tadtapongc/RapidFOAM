"""Geometry preview helpers for the Web Studio."""

from __future__ import annotations

import copy
import threading
from pathlib import Path
from typing import Any

from rapidfoam.config import CASE_DIR, find_stl, user_set
from rapidfoam.core.wheels import wheel_stems
from rapidfoam.geometry.frontal import cached_frontal_area, lookup_frontal_area
from rapidfoam.geometry.preview import iter_triangles
from rapidfoam.meshing.plan import build_mesh_plan
from rapidfoam.meshing.presets import FIDELITY_PRESETS, apply_fidelity_preset
from rapidfoam.meshing.sizing import apply_mesh_regions, resolve_per_surface_levels
from rapidfoam.web.state import PROJECT_ROOT


def _local_stl_exists(name: str) -> bool:
    """True when the named STL resolves inside the project's local stl/ folder."""
    return find_stl(PROJECT_ROOT / "stl", name) is not None


def preview_plan(
    merged: dict[str, Any],
    raw_cfg: dict[str, Any],
    bounds: tuple,
    feature_stats: Any = None,
    angle_stats: Any = None,
    *,
    domain_box: dict[str, list[float]] | None = None,
    ground_gap_parts: Any = None,
    per_surface_stats: dict[str, Any] | None = None,
    per_surface_extents: dict[str, list[float]] | None = None,
) -> tuple[dict[str, Any], Any]:
    """The mesh plan case generation would build, for the Studio preview: ``(preview_cfg, plan)``.

    ``domain_box`` is the previewed domain (so the wake boxes are clipped as in the real case);
    ``ground_gap_parts`` the triangles the ground-gap box is built from, when it is enabled;
    ``per_surface_stats``/``per_surface_extents`` the per-STL edge statistics and sizes that
    ``mesh_params.auto_size`` sizes each surface (and so its layers) from.
    """
    preview_cfg = copy.deepcopy(merged)
    apply_fidelity_preset(preview_cfg, lambda section, key: user_set(raw_cfg, section, key))
    if domain_box is not None:
        preview_cfg["domain_box"] = domain_box
    plan = build_mesh_plan(
        preview_cfg,
        bounds,
        feature_stats=feature_stats,
        angle_stats=angle_stats,
        explicit_feature_angle=user_set(raw_cfg, "feature_extract", "includedAngle"),
        explicit_first_layer=user_set(raw_cfg, "layers", "first_layer_thickness"),
        explicit_min_thickness=user_set(raw_cfg, "layers", "min_thickness"),
        ground_gap_parts=ground_gap_parts,
        per_surface_stats=per_surface_stats,
        per_surface_extents=per_surface_extents,
    )
    return preview_cfg, plan


def layer_preview(
    merged: dict[str, Any],
    raw_cfg: dict[str, Any],
    bounds: tuple,
    feature_stats: Any = None,
    angle_stats: Any = None,
    *,
    planned: tuple[dict[str, Any], Any] | None = None,
) -> dict[str, Any]:
    """Resolve the near-wall layer spec for the Studio preview without mutating it.

    ``planned`` reuses a ``(preview_cfg, plan)`` from :func:`preview_plan`.
    """
    preview_cfg, plan = planned or preview_plan(merged, raw_cfg, bounds, feature_stats, angle_stats)
    resolved = dict(plan.layer_spec.resolved)
    resolved["auto_size"] = plan.mesh_params.get("auto_size")
    resolved["feature_angle"] = plan.mesh_params.get("feature_angle")
    resolved["surface_level"] = plan.mesh_params.get("surface_level")
    resolved["edge_level"] = plan.mesh_params.get("edge_level")
    # Effective layer controls the readout shows alongside the resolved spec.
    layers_cfg = preview_cfg.get("layers", {})
    resolved["n_layers"] = layers_cfg.get("n_layers")
    resolved["expansion_ratio"] = layers_cfg.get("expansion_ratio")
    resolved["two_pass"] = layers_cfg.get("two_pass")
    resolved["maxFaceThicknessRatio"] = layers_cfg.get("maxFaceThicknessRatio")
    resolved["min_thickness_ratio"] = layers_cfg.get("min_thickness_ratio")
    resolved["y_plus_fit"] = layers_cfg.get("y_plus_fit")
    return resolved


def per_surface_preview(
    merged: dict[str, Any],
    raw_cfg: dict[str, Any],
    stats_by_stem: dict[str, Any],
    extents_by_stem: dict[str, list[float]],
    stl_names: list[str],
    base_cell_size: float | None = None,
) -> dict[str, Any]:
    """Effective per-surface refinement for each STL (for the Studio readout).

    Mirrors the builder: geometry-derived levels when ``auto_size`` is on, then
    manual ``mesh_regions`` overrides on top. Returns
    ``{stem: {surface_level, edge_level, n_layers, source}}``. ``base_cell_size`` is the
    previewed plan's, sized from all STLs together; without it the longest single STL is used.
    """
    preview_cfg = copy.deepcopy(merged)
    apply_fidelity_preset(preview_cfg, lambda section, key: user_set(raw_cfg, section, key))
    preset = FIDELITY_PRESETS.get(
        preview_cfg.get("fidelity", "standard"), FIDELITY_PRESETS["standard"]
    )
    mesh = preview_cfg.get("mesh_params", {})
    # Mirror the builder's per-part floor: the active preset (or an explicit
    # user override), not the standard preset.
    global_level = mesh.get("surface_level", preset["surface_level"])
    global_edge = mesh.get("edge_level", preset["edge_level"])
    n_layers = preview_cfg.get("layers", {}).get("n_layers")

    auto: dict[str, Any] = {}
    if mesh.get("auto_size"):
        base_cell = base_cell_size or mesh.get("base_cell_size")
        # The Studio preview runs before generation, so base_cell_size is usually
        # unset: derive it the same way the builder does (longest STL extent /
        # cells_per_length) so per-surface levels can be computed here too.
        if not (isinstance(base_cell, (int, float)) and base_cell > 0):
            cells_per_length = float(mesh.get("cells_per_length", preset.get("cells_per_length", 30)))
            model_length = max(
                (max(e) for e in extents_by_stem.values() if e), default=0.0
            )
            if model_length > 0:
                base_cell = model_length / max(cells_per_length, 1.0)
        if isinstance(base_cell, (int, float)) and base_cell > 0 and stats_by_stem:
            auto = resolve_per_surface_levels(
                mesh,
                preset,
                float(base_cell),
                list(global_level),
                int(global_edge),
                stats_by_stem,
                extents_by_stem,
            )
    preview_cfg.setdefault("mesh_params", {})["surface_levels"] = auto
    apply_mesh_regions(preview_cfg, stl_names)
    resolved = preview_cfg["mesh_params"].get("surface_levels", {})
    layer_overrides = preview_cfg["mesh_params"].get("layer_overrides", {})
    # A manual override is anything present in the effective mesh_regions (top
    # level or under overrides); effective_config has already merged both.
    manual_regions = preview_cfg.get("mesh_regions") if isinstance(preview_cfg.get("mesh_regions"), dict) else {}

    out: dict[str, Any] = {}
    for stem in stl_names:
        info = resolved.get(stem, {})
        has_auto = bool(auto.get(stem))
        has_manual = stem in manual_regions
        out[stem] = {
            "surface_level": info.get("surface_level", global_level),
            "edge_level": info.get("edge_level", global_edge),
            "n_layers": layer_overrides.get(stem, n_layers),
            "source": "manual" if has_manual else ("auto" if has_auto else "preset"),
        }
    return out


__all__ = ["layer_preview", "per_surface_preview", "_local_stl_exists"]


def regions_preview(plan: Any, raw_cfg: dict[str, Any]) -> dict[str, Any]:
    """The refinement boxes and distance shells of a preview plan, for the 3D viewer.

    Each box carries its cell size (base cell / 2^level) and whether the user added it
    (``mesh_params.extra_refinement_regions``) or RapidFOAM derived it (wake boxes, ground gap).
    """
    mesh = plan.mesh_params
    base = float(mesh.get("base_cell_size") or 0.0)
    user_mesh = {}
    for layer in (raw_cfg, raw_cfg.get("overrides") if isinstance(raw_cfg.get("overrides"), dict) else {}):
        if isinstance(layer.get("mesh_params"), dict):
            user_mesh.update(layer["mesh_params"])
    extra = user_mesh.get("extra_refinement_regions")
    user_names = {r.get("name") for r in extra if isinstance(r, dict)} if isinstance(extra, list) else set()
    regions = []
    for r in mesh.get("refinement_regions", []):
        box = isinstance(r, dict) and all(isinstance(r.get(k), (list, tuple)) for k in ("min", "max"))
        if not box:
            continue
        level = int(r.get("level", 0))
        regions.append({
            "name": r.get("name"),
            "min": [float(v) for v in r["min"]],
            "max": [float(v) for v in r["max"]],
            "level": level,
            "cell_size": round(base / 2 ** level, 6) if base else None,
            "source": "user" if r.get("name") in user_names else "auto",
        })
    shells = [{"distance": float(d), "level": int(lvl), "cell_size": round(base / 2 ** int(lvl), 6) if base else None}
              for d, lvl in mesh.get("distance_levels", [])]
    return {"base_cell_size": base or None, "regions": regions, "distance_shells": shells}


def preview_stl_path(path: Path, *, build: bool = True) -> Path | None:
    """The file to read geometry from for a preview: itself when small, else its cached display copy.

    With ``build=False`` a large file whose copy is not built yet gives None instead of building it
    (minutes for a car body; the 3D viewer builds it when it loads the file).
    """
    from rapidfoam.web.routers.stl import PREVIEW_MIN_BYTES, _display_preview, display_preview_ready

    if path.stat().st_size <= PREVIEW_MIN_BYTES:
        return path
    if not build and not display_preview_ready(path):
        return None
    return _display_preview(path)[0]


# One measurement at a time per input set: a background one and a request that must wait for the
# same area share it instead of reading the files twice.
_measure_locks: dict[tuple, threading.Lock] = {}
_measure_guard = threading.Lock()
_measure_threads: list[threading.Thread] = []


def wait_for_background_measurements(timeout: float = 60.0) -> None:
    """Block until the background area measurements started so far are done (tests, shutdown)."""
    with _measure_guard:
        threads = list(_measure_threads)
    for t in threads:
        t.join(timeout)
    with _measure_guard:
        _measure_threads[:] = [t for t in _measure_threads if t.is_alive()]


def frontal_area_cache_file(project_root: Path) -> Path:
    """Case generation's frontal-area cache, shared with the Studio: one measurement per file version."""
    return project_root / CASE_DIR / ".cache" / "frontal_area.json"


def preview_frontal_area(
    paths: list[Path], axes: tuple[int, int], window: tuple[float, ...], cache_file: Path, *, wait: bool,
) -> float | None:
    """Exact frontal area of the full STLs, measured as case generation does and kept in its cache.

    A remembered value comes back at once, whatever the file size. Otherwise with ``wait`` it is
    measured now (a blockage target places the walls with it); without, it is measured in a background
    thread and None comes back: the Studio asks again and then reads it from the cache.
    """
    hit = lookup_frontal_area(paths, axes, window, cache_file)
    if hit is not None:
        return hit
    key = (tuple(str(Path(p).resolve()) for p in paths), tuple(axes),
           tuple(round(float(v), 6) for v in window), str(cache_file))
    with _measure_guard:
        lock = _measure_locks.setdefault(key, threading.Lock())
    if wait:
        with lock:  # a background measurement of the same area finishes first, then this reads its result
            return cached_frontal_area(paths, axes, window, cache_file)
    if lock.locked():
        return None  # already being measured

    def measure() -> None:
        with lock:
            try:
                cached_frontal_area(paths, axes, window, cache_file)
            except (OSError, ValueError):
                pass  # a file removed or broken meanwhile: the next request reports it

    thread = threading.Thread(target=measure, name="frontal-area", daemon=True)
    with _measure_guard:
        _measure_threads.append(thread)
    thread.start()
    return None


def preview_ground_gap_parts(
    merged: dict[str, Any], stl_by_stem: dict[str, Path],
) -> tuple[dict[str, list] | None, list[str]]:
    """``(triangles by part, missing part names)`` for the ground-gap box, from display copies.

    The triangles are None when the box is off. Missing names are listed parts with no loaded STL:
    case generation refuses them, so the Studio says so instead of silently drawing no box.
    """
    gg = merged.get("mesh_params", {}).get("ground_gap")
    if not (isinstance(gg, dict) and gg.get("enabled")):
        return None, []
    wanted = gg.get("parts")
    if wanted is None:
        skip = set(wheel_stems(merged))
        wanted = [stem for stem in stl_by_stem if stem not in skip]
    missing = [stem for stem in wanted if stem not in stl_by_stem] if stl_by_stem else []
    out = {}
    for stem in wanted:
        if stem in stl_by_stem:
            out[stem] = [((0.0, 0.0, 0.0), a, b, c) for a, b, c in iter_triangles(preview_stl_path(stl_by_stem[stem]))]
    return out or None, missing
