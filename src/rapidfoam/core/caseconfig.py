"""Single, override-aware access to a case's effective configuration.

Everything that reads a case configuration (telemetry, mesh-quality, surface
checks, the forces CLI) used to roll its own "explicit path -> case_config.json
-> cwd" search and, worse, some of them read the raw user config without
applying its ``overrides`` block. This module is the one place that:

  * resolves the candidate config files, preferring the *effective*
    ``<case>/case_config.json`` over a raw ``configs/<case>.json``;
  * applies defaults + ``overrides`` via :func:`rapidfoam.config.effective_config`;
  * exposes small extractors for the values those callers need.

It only depends on ``rapidfoam.config`` (the defaults/merge layer).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

from rapidfoam.config import effective_config
from rapidfoam.core.axes import axis_index_sign

_SYMMETRY_PATCH_FALLBACK = "symmetry"


def _read_json_object(path: Path) -> Optional[dict[str, Any]]:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return None
    return raw if isinstance(raw, dict) else None


@dataclass(frozen=True)
class AxisConfig:
    """Resolved drag/downforce reporting axes (typed accessor for readers)."""

    drag_index: int
    drag_sign: int
    downforce_index: int
    downforce_sign: int
    drag_axis: str
    downforce_axis: str

    def as_tuple(self) -> tuple[int, int, int, int, str, str]:
        """Legacy 6-tuple (drag_idx, drag_sign, df_idx, df_sign, drag, df)."""
        return (self.drag_index, self.drag_sign, self.downforce_index,
                self.downforce_sign, self.drag_axis, self.downforce_axis)


def axis_config(cfg: dict[str, Any] | None) -> AxisConfig:
    """Resolve the reporting axes from an (effective) config mapping."""
    drag_axis = "-z"
    downforce_axis = "-y"
    if isinstance(cfg, dict):
        outputs = cfg.get("outputs", {})
        if not isinstance(outputs, dict):
            outputs = {}
        drag_axis = outputs.get("drag_axis") or cfg.get("drag_axis") or drag_axis
        downforce_axis = (
            outputs.get("downforce_axis") or cfg.get("downforce_axis") or downforce_axis
        )
    drag_idx, drag_sign = axis_index_sign(drag_axis)
    df_idx, df_sign = axis_index_sign(downforce_axis)
    return AxisConfig(drag_idx, drag_sign, df_idx, df_sign, drag_axis, downforce_axis)


def read_case_config(
    config_path: str | Path | None = None,
    case_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Return the effective configuration for a case, or ``{}`` if none found.

    Precedence: ``<case_dir>/case_config.json`` (the effective snapshot written
    by the generator) > an explicit ``config_path``. ``./case_config.json`` is
    only considered when neither ``case_dir`` nor ``config_path`` is given, so a
    case-scoped read cannot silently inherit the cwd config. The chosen file is
    always run through :func:`effective_config`, so a raw user config with an
    ``overrides`` block yields the same values the solver ran with.
    """
    candidates: list[Path] = []
    if case_dir is not None:
        candidates.append(Path(case_dir) / "case_config.json")
    if config_path is not None:
        candidates.append(Path(config_path))
    if case_dir is None and config_path is None:
        candidates.append(Path("case_config.json"))

    seen: set[str] = set()
    for path in candidates:
        key = str(path)
        if key in seen:
            continue
        seen.add(key)
        if not path.is_file():
            continue
        raw = _read_json_object(path)
        if raw is None:
            continue
        try:
            return effective_config(raw)
        except ValueError:
            # Already-effective config with a malformed/absent overrides key:
            # fall back to the raw mapping rather than failing the reader.
            return raw
    return {}


def has_symmetry(cfg: dict[str, Any] | None) -> bool:
    """Whether the case is a half model (a symmetry boundary is assigned).

    Mirrors the generator (``core.faces.face_assignments``): an explicit
    ``domain_faces`` assignment is authoritative, so a full-car config (the
    Studio still writes ``symmetry_plane``, but no face is symmetry) reports a
    full model. Without ``domain_faces`` the generator always puts the symmetry
    patch on the lateral-min face, whatever ``symmetry_plane`` says, so such a
    config is a half model. An empty / missing config is not.
    """
    if not isinstance(cfg, dict) or not cfg:
        return False
    faces = cfg.get("domain_faces")
    if not isinstance(faces, dict):
        # Regression: this used to fall back to symmetry_plane / centerline and
        # report a full car, while the generator built a half model -- so grid
        # studies on a raw config skipped the x2 full-car scaling.
        return True
    patches = cfg.get("patches")
    sym_name = _SYMMETRY_PATCH_FALLBACK
    if isinstance(patches, dict) and isinstance(patches.get("symmetry"), str):
        sym_name = patches["symmetry"]
    return any(str(v) == sym_name or "symmetry" in str(v).lower() for v in faces.values())


def symmetry_cut(cfg: dict[str, Any] | None, lateral_idx: int) -> dict[str, Any] | None:
    """Where a half model is cut, for display: ``{"axis", "coord", "keep"}`` or ``None``.

    ``axis`` is the lateral axis name, ``coord`` the symmetry-plane coordinate (``None`` when the config
    does not give one; the mesher then takes it from the geometry), and ``keep`` the meshed side:
    ``+1`` when the domain lies at coordinates >= the plane (symmetry on the ``-axis`` face, the
    default), ``-1`` when the symmetry patch is on the ``+axis`` face.
    """
    if not has_symmetry(cfg):
        return None
    assert isinstance(cfg, dict)
    axis = "xyz"[lateral_idx]
    faces = cfg.get("domain_faces") if isinstance(cfg.get("domain_faces"), dict) else {}

    patches = cfg.get("patches")
    sym_name = patches.get("symmetry") if isinstance(patches, dict) else None

    def is_sym(face: str) -> bool:
        name = str(faces.get(face, ""))
        return "symmetry" in name.lower() or (bool(sym_name) and name == sym_name)

    keep = -1 if is_sym(f"+{axis}") and not is_sym(f"-{axis}") else 1
    coord = None
    for key in ("symmetry_plane", "centerline"):
        value = cfg.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            coord = float(value)
            break
    return {"axis": axis, "coord": coord, "keep": keep}


def has_symmetry_for_case(
    config_path: str | Path | None = None,
    case_dir: str | Path | None = None,
) -> bool:
    """Config-based symmetry, with a ``constant/polyMesh/boundary`` fallback."""
    cfg = read_case_config(config_path=config_path, case_dir=case_dir)
    if has_symmetry(cfg):
        return True
    base = Path(case_dir) if case_dir else Path(".")
    boundary = base / "constant" / "polyMesh" / "boundary"
    if boundary.is_file():
        try:
            content = boundary.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return False
        return bool(re.search(r"\btype\s+symmetry(?:Plane)?\s*;", content))
    return False


def yplus_target(cfg: dict[str, Any] | None) -> Optional[float]:
    """Read ``layers.y_plus_target`` (or its resolved fallback) from a config."""
    if not isinstance(cfg, dict):
        return None
    layers = cfg.get("layers", {})
    if not isinstance(layers, dict):
        return None
    for source in (layers, layers.get("_resolved", {})):
        if not isinstance(source, dict):
            continue
        target = source.get("y_plus_target")
        if isinstance(target, (int, float)) and not isinstance(target, bool) and target > 0:
            return float(target)
    return None


def layer_resolution(cfg: dict[str, Any] | None) -> dict[str, Any]:
    """The generator's record of how the first layer was resolved (``layers._resolved``), or ``{}``.

    Holds the y+ target, the y+ actually built (``y_plus_effective``) and whether the first layer
    was clamped by ``maxFaceThicknessRatio`` (``clamped``) or fitted (``fit_applied``).
    """
    if not isinstance(cfg, dict):
        return {}
    layers = cfg.get("layers")
    resolved = layers.get("_resolved") if isinstance(layers, dict) else None
    return dict(resolved) if isinstance(resolved, dict) else {}


def layer_resolution_from_case(case_dir: str | Path) -> dict[str, Any]:
    """:func:`layer_resolution` of a generated case's ``case_config.json`` snapshot, or ``{}``.

    Reads the snapshot as written, not through :func:`read_case_config`: the defaults merge drops
    ``_``-prefixed keys, and ``_resolved`` is the generator's record, not a setting.
    """
    return layer_resolution(_read_json_object(Path(case_dir) / "case_config.json"))


def yplus_target_from_case(
    config_path: str | Path | None = None,
    case_dir: str | Path | None = None,
) -> Optional[float]:
    return yplus_target(read_case_config(config_path=config_path, case_dir=case_dir))


def solver_end_time(cfg: dict[str, Any] | None) -> Optional[float]:
    if not isinstance(cfg, dict):
        return None
    solver = cfg.get("solver", {})
    if not isinstance(solver, dict):
        return None
    value = solver.get("end_time")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    return None


def monitor_rule(cfg: dict[str, Any] | None) -> dict[str, Any]:
    """The monitor's stop rule as keyword arguments: ``rule``, ``block_iters``, ``n_blocks``.

    Defaults ``"window"``, 100, 5. Pass them to ``postproc.forces.check_convergence`` so a
    post-run check judges a case by the rule its monitor used.
    """
    out: dict[str, Any] = {"rule": "window", "block_iters": 100, "n_blocks": 5}
    mon = cfg.get("monitor") if isinstance(cfg, dict) else None
    if isinstance(mon, dict):
        if mon.get("rule") in ("window", "blocks"):
            out["rule"] = mon["rule"]
        for key in ("block_iters", "n_blocks"):
            try:
                out[key] = int(mon.get(key, out[key]))
            except (TypeError, ValueError):
                pass
    return out


def monitor_tau_cap(cfg: dict[str, Any] | None) -> float | None:
    """Optional looser iterative-uncertainty limit accepted at the iteration cap."""
    mon = cfg.get("monitor") if isinstance(cfg, dict) else None
    if isinstance(mon, dict):
        tau = mon.get("tau_cap")
        if isinstance(tau, (int, float)) and not isinstance(tau, bool) and tau > 0:
            return float(tau)
    return None


def monitor_settings(cfg: dict[str, Any] | None) -> tuple[int, float]:
    """Convergence-monitor ``(window, threshold %)`` from a case config (defaults 200, 0.5).

    ``window`` is the averaging window of the active rule: with ``monitor.rule`` "blocks"
    it is ``block_iters * n_blocks``, the span the reported forces are averaged over.
    """
    window, threshold = 200, 0.5
    mon = cfg.get("monitor") if isinstance(cfg, dict) else None
    if isinstance(mon, dict):
        try:
            window = int(mon.get("window", window))
        except (TypeError, ValueError):
            pass
        try:
            threshold = float(mon.get("threshold", threshold))
        except (TypeError, ValueError):
            pass
    rule = monitor_rule(cfg)
    if rule["rule"] == "blocks":
        window = rule["block_iters"] * rule["n_blocks"]
    return window, threshold


def solver_end_time_from_case(
    config_path: str | Path | None = None,
    case_dir: str | Path | None = None,
) -> Optional[float]:
    return solver_end_time(read_case_config(config_path=config_path, case_dir=case_dir))


def stl_files(cfg: dict[str, Any] | None) -> list[str]:
    """STL basenames referenced by a case config (for 3D telemetry)."""
    if not isinstance(cfg, dict):
        return []
    files = cfg.get("stl_files")
    if isinstance(files, (list, tuple)) and files:
        return [Path(str(name)).name for name in files]
    return []


def vehicle_geometry(cfg: dict[str, Any] | None) -> dict[str, Optional[float]]:
    """Vehicle geometry used for aero-balance (wheelbase + static front weight %)."""
    wheelbase: Optional[float] = None
    front_pct: Optional[float] = None
    if isinstance(cfg, dict):
        vehicle = cfg.get("vehicle") or {}
        if isinstance(vehicle, dict):
            try:
                if vehicle.get("wheelbase") is not None:
                    wheelbase = float(vehicle["wheelbase"])
                # The merged defaults carry front_weight_pct: None, so the legacy key needs a None test.
                fp = vehicle.get("front_weight_pct")
                if fp is None:
                    fp = vehicle.get("front_pct")
                if fp is not None:
                    front_pct = float(fp)
            except (TypeError, ValueError):
                pass
    return {"wheelbase": wheelbase, "front_weight_pct": front_pct}


def mesh_targets(cfg: dict[str, Any] | None) -> dict[str, float]:
    """Layer/quality targets a case was generated with (see checkMesh verdict).

    A two-pass case's *final* mesh is bounded by the layering pass gate
    (``mesh_quality.layering_relaxed``), not the stricter main gate the first
    pass uses, so the report judges the final mesh against the gate that
    actually produced it. Missing layering keys fall back to the main gate.
    """
    if not isinstance(cfg, dict):
        return {}
    targets: dict[str, float] = {}
    layers = cfg.get("layers", {})
    two_pass = isinstance(layers, dict) and layers.get("two_pass") is True
    if isinstance(layers, dict):
        n_layers = layers.get("n_layers")
        if isinstance(n_layers, int) and not isinstance(n_layers, bool) and n_layers > 0:
            targets["target_layers"] = float(n_layers)
    quality = cfg.get("mesh_quality", {})
    if isinstance(quality, dict):
        source = quality
        layering = quality.get("layering_relaxed")
        if two_pass and isinstance(layering, dict):
            source = {**quality, **layering}
        for key, target in (
            ("maxNonOrtho", "max_non_ortho"),
            ("maxInternalSkewness", "max_skewness"),
            ("minDeterminant", "min_determinant"),
            ("minFaceWeight", "min_interp_weight"),
            ("minVolRatio", "min_volume_ratio"),
        ):
            value = source.get(key)
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                targets[target] = float(value)
    return targets


def verdict_bands(cfg: dict[str, Any] | None) -> dict[str, dict[str, float]]:
    """Per-metric good/caution bands from a case config, if present."""
    if not isinstance(cfg, dict):
        return {}
    quality = cfg.get("mesh_quality", {})
    if not isinstance(quality, dict):
        return {}
    bands = quality.get("verdict_bands")
    if not isinstance(bands, dict):
        return {}
    result: dict[str, dict[str, float]] = {}
    for metric, band in bands.items():
        if not isinstance(band, dict):
            continue
        good = band.get("good")
        caution = band.get("caution")
        if isinstance(good, (int, float)) and not isinstance(good, bool) \
                and isinstance(caution, (int, float)) and not isinstance(caution, bool):
            result[metric] = {"good": float(good), "caution": float(caution)}
    return result


def surface_policy(cfg: dict[str, Any] | None) -> dict[str, Any]:
    """Extract surface_check thresholds from a case config, if present."""
    if not isinstance(cfg, dict):
        return {}
    section = cfg.get("surface_check", {})
    if not isinstance(section, dict):
        return {}
    policy: dict[str, Any] = {}
    if "allow_open" in section:
        policy["allow_open"] = bool(section["allow_open"])
    for key in ("max_illegal_triangles", "max_unconnected_parts"):
        value = section.get(key)
        if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
            policy[key] = value
    return policy


__all__ = [
    "AxisConfig",
    "axis_config",
    "read_case_config",
    "has_symmetry",
    "has_symmetry_for_case",
    "yplus_target",
    "yplus_target_from_case",
    "layer_resolution",
    "layer_resolution_from_case",
    "solver_end_time",
    "solver_end_time_from_case",
    "stl_files",
    "vehicle_geometry",
    "mesh_targets",
    "verdict_bands",
    "surface_policy",
]
