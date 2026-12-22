"""Case generation shared by the CLI and the Web Studio.

``build_case`` holds the generation pipeline (previously ``cli._do_generate``)
so the transport layers no longer depend on each other. Console output goes
through a ``reporter`` callable; user-facing failures raise
:class:`CaseGenerationError` instead of calling ``sys.exit``.
"""

from __future__ import annotations

import copy
import dataclasses
import json
import shutil
from pathlib import Path
from typing import Any, Callable, Mapping

Reporter = Callable[[str], None]


class CaseGenerationError(Exception):
    """A user-facing case-generation failure (message ready to display)."""


def _default_reporter(message: str) -> None:
    """Print, degrading non-ASCII glyphs when stdout cannot encode them."""
    try:
        print(message)
    except UnicodeEncodeError:
        print(message.encode("ascii", "replace").decode("ascii"))


def build_case(
    cfg_path: Path | None,
    project_dir: Path,
    dry_run: bool = False,
    reporter: Reporter | None = None,
    *,
    raw_config: dict[str, Any] | None = None,
    stl_paths: Mapping[str, Path | str] | None = None,
    case_dir: Path | None = None,
) -> Path | None:
    """Generate a complete OpenFOAM case from ``cfg_path`` or an in-memory ``raw_config``.

    External drivers (such as parametric optimizers) can pass ``raw_config``
    directly, supply ``stl_paths`` mapping clean OpenFOAM patch stems (e.g.
    ``{"mainplane": Path(...), "flap1": Path(...)}``) to STL files anywhere on
    disk, and optionally override the output ``case_dir``.

    Returns the case directory, or ``None`` for a dry run. Raises
    :class:`CaseGenerationError` on a user-facing error.
    """
    report: Reporter = reporter if reporter is not None else _default_reporter

    from rapidfoam.casegen.inlet_probe import stagnation_probe
    from rapidfoam.casegen.wheels import (
        add_plinths_to_mesh,
        build_contact_plinths,
        plinth_summary,
        write_plinth_stls,
    )
    from rapidfoam.config import (
        CASE_DIR,
        STL_DIR,
        effective_config,
        find_stl,
        load_config,
        user_set,
        validate,
    )
    from rapidfoam.core.axes import flow_axis_index_sign, up_axis_index, vec_str
    from rapidfoam.core.faces import (
        face_assignments,
        face_role,
        ground_belt_box,
        ground_belt_patch,
        ground_no_slip_start,
        ground_upstream_patch,
    )
    from rapidfoam.core.fields import turbulence_values, velocity_vector
    from rapidfoam.core.wheels import include_wheels_in_forces, wheel_motion, wheel_parts, wheel_stems
    from rapidfoam.geometry.frontal import cached_frontal_area
    from rapidfoam.geometry.stl import EdgeStats, FeatureAngleStats, copy_stl, read_stl, stl_analyze_full, stl_info
    from rapidfoam.meshing.context import build_mesh_context
    from rapidfoam.meshing.domain import compute_domain_box
    from rapidfoam.meshing.pipeline import emit_mesh_files
    from rapidfoam.meshing.plan import apply_plan_to_cfg, build_mesh_plan, needs_stl_statistics
    from rapidfoam.meshing.presets import FIDELITY_PRESETS, apply_fidelity_preset

    explicit_stls: dict[str, Path] = {}
    if stl_paths:
        for raw_key, raw_path in stl_paths.items():
            key_stem = raw_key.rsplit(".", 1)[0] if "." in raw_key else raw_key
            explicit_stls[key_stem] = Path(raw_path)

    if raw_config is not None:
        raw_user = copy.deepcopy(raw_config)
        if explicit_stls and not raw_user.get("stl_files"):
            raw_user["stl_files"] = [f"{stem}.stl" for stem in explicit_stls]
        try:
            cfg = effective_config(raw_user)
        except ValueError as exc:
            raise CaseGenerationError(f"ERROR: {exc}") from exc
        report("  Config: <in-memory>")
    else:
        if cfg_path is None or not cfg_path.exists():
            raise CaseGenerationError(f"ERROR: {cfg_path} not found")
        try:
            cfg = load_config(cfg_path)
            with open(cfg_path, encoding="utf-8") as f:
                raw_user = json.load(f)
        except (OSError, ValueError) as exc:
            raise CaseGenerationError(f"ERROR: {exc}") from exc
        if explicit_stls and not cfg.get("stl_files"):
            cfg["stl_files"] = [f"{stem}.stl" for stem in explicit_stls]
        report(f"  Config: {cfg_path}")

    def _is_set(section: str, key: str) -> bool:
        return user_set(raw_user, section, key)

    errors, warnings = validate(cfg, project_dir, stl_paths=explicit_stls or None)
    for w in warnings:
        report(f"  ⚠  {w}")
    if errors:
        report("\n  ERRORS:")
        for e in errors:
            report(f"    ✗ {e}")
        raise CaseGenerationError("")

    # Resolve STL names (strip extensions for OpenFOAM patch names)
    stl_dir = project_dir / STL_DIR
    stl_pairs: list[tuple[str, Path]] = []
    for name in cfg["stl_files"]:
        stem = name.rsplit(".", 1)[0] if "." in name else name
        path = explicit_stls.get(stem) or find_stl(stl_dir, name)
        if path is None or not path.is_file():
            raise CaseGenerationError(f"ERROR: STL disappeared before generation: {name}")
        stl_pairs.append((stem, path))

    stl_names = [stem for stem, _ in stl_pairs]
    cfg["stl_names"] = stl_names
    cfg["domain_faces"] = face_assignments(cfg)

    # Compute combined STL bounds and edge statistics for feature-based sizing
    all_min = [float("inf")] * 3
    all_max = [float("-inf")] * 3
    stl_info_map: dict[str, tuple[str, int, tuple[tuple[float, float, float], tuple[float, float, float]]]] = {}
    edge_stats = EdgeStats()
    angle_stats = FeatureAngleStats()
    edge_stats_by_stem: dict[str, EdgeStats] = {}
    # The edge and crease-angle statistics feed only mesh_params.auto_size / auto_feature_angle: without
    # them read just the bounds and triangle count (650 MB DrivAer body: 4.9 s instead of 27 s), same case.
    full_analysis = needs_stl_statistics(cfg)
    for stem, path in stl_pairs:
        try:
            if full_analysis:
                solid_name, n_triangles, bbox, stats, angles = stl_analyze_full(path)
                edge_stats_by_stem[stem] = stats
                edge_stats.merge(stats)
                angle_stats.merge(angles)
            else:
                solid_name, n_triangles, bbox = stl_info(path)
            stl_info_map[stem] = (solid_name, n_triangles, bbox)
            smin, smax = bbox
        except (OSError, ValueError) as exc:
            raise CaseGenerationError(f"ERROR: {exc}") from exc
        for i in range(3):
            all_min[i] = min(all_min[i], smin[i])
            all_max[i] = max(all_max[i], smax[i])

    if all_min[0] == float("inf"):
        raise CaseGenerationError("ERROR: No valid STL files found — cannot compute domain")

    combined_bounds = ((all_min[0], all_min[1], all_min[2]),
                       (all_max[0], all_max[1], all_max[2]))

    # Auto-compute domain box if requested or missing
    if cfg.get("domain_box") in ("auto", None) or not isinstance(cfg.get("domain_box"), dict):
        cfg["domain_box"] = compute_domain_box(cfg, combined_bounds)
        blockage = cfg.get("domain", {}).get("blockage")
        if blockage:
            # Opt-in: widen the side/top padding until frontal area / cross-section <= blockage.
            # The area is the body's projection inside the factor-sized box (so a symmetry
            # plane or the ground clips it); the walls only ever move out.
            flow_idx, _ = flow_axis_index_sign(cfg)
            up_idx = up_axis_index(cfg)
            lat_idx = 3 - flow_idx - up_idx
            first = cfg["domain_box"]
            window = (max(all_min[lat_idx], first["min"][lat_idx]), min(all_max[lat_idx], first["max"][lat_idx]),
                      max(all_min[up_idx], first["min"][up_idx]), min(all_max[up_idx], first["max"][up_idx]))
            # Remembered per STL version under cases/.cache, so regenerating the same geometry
            # (a study builds dozens of cases from one car) skips the measurement.
            area = cached_frontal_area([path for _stem, path in stl_pairs], (lat_idx, up_idx), window,
                                       project_dir / CASE_DIR / ".cache" / "frontal_area.json")
            cfg["domain_box"] = compute_domain_box(cfg, combined_bounds, frontal_area=area)
            box = cfg["domain_box"]
            section = ((box["max"][lat_idx] - box["min"][lat_idx]) * (box["max"][up_idx] - box["min"][up_idx]))
            cfg["domain_blockage"] = {
                "target": float(blockage),
                "frontal_area": round(area, 6),
                "cross_section": round(section, 4),
                "blockage": round(area / section, 6) if section > 0 else None,
            }
            report(f"  Domain: frontal area {area:.4g} m² inside the domain, blockage "
                   f"{100 * area / section:.3g} % (target ≤ {100 * float(blockage):.3g} %)")
    if any(lo >= hi for lo, hi in zip(cfg["domain_box"]["min"], cfg["domain_box"]["max"])):
        raise CaseGenerationError(
            "ERROR: Derived domain has nonpositive dimensions; check ground and symmetry planes"
        )
    if (cfg.get("field_outputs") or {}).get("inlet_probe", False):
        cfg["inlet_probe"] = stagnation_probe(cfg, combined_bounds)

    split_start = ground_no_slip_start(cfg)
    if split_start is not None:
        flow_idx, _ = flow_axis_index_sign(cfg)
        dmin = float(cfg["domain_box"]["min"][flow_idx])
        dmax = float(cfg["domain_box"]["max"][flow_idx])
        if not (dmin < split_start < dmax):
            raise CaseGenerationError(
                f"ERROR: flow.ground_no_slip_start ({split_start:g}) must lie strictly "
                f"inside the domain along the {'xyz'[flow_idx]} axis ({dmin:g}, {dmax:g})"
            )

    # Rotating wheels (opt-in wheels section): rotatingWallVelocity settings
    # derived from each wheel STL's bounding box.
    wheel_bboxes = {stem: bbox for stem, (_solid, _n, bbox) in stl_info_map.items()}
    if wheel_parts(cfg):
        try:
            cfg["wheel_motion"] = wheel_motion(cfg, wheel_bboxes)
        except ValueError as exc:
            raise CaseGenerationError(f"ERROR: {exc}") from exc

    # Check STL clearance relative to domain boundaries
    box = cfg["domain_box"]
    domain_faces = {d: face_role(cfg, p) for d, p in cfg["domain_faces"].items()}
    axis_labels = ["x", "y", "z"]
    for i in range(3):
        clearance_min = all_min[i] - box["min"][i]
        clearance_max = box["max"][i] - all_max[i]
        stl_extent = all_max[i] - all_min[i]
        min_clearance = max(0.1, stl_extent * 0.1)  # at least 10% of geometry size

        min_face_type = domain_faces.get(f"-{axis_labels[i]}", "").lower()
        max_face_type = domain_faces.get(f"+{axis_labels[i]}", "").lower()

        if clearance_min < -1e-4:
            if min_face_type == "symmetry":
                report(f"  ℹ  STL crosses symmetry plane: {axis_labels[i]}_min "
                       f"({clearance_min:.3f} m) — geometry will be cut at symmetry boundary")
            else:
                report(f"  ⚠  STL penetrates outside domain: "
                       f"{axis_labels[i]}_min ({clearance_min:.3f} m)")
        elif min_face_type == "ground":
            report(f"  ℹ  Ground plane: {axis_labels[i]} = {box['min'][i]:.3f} m "
                   f"(ground clearance: {clearance_min * 1000:.1f} mm)")
        elif clearance_min < min_clearance and min_face_type != "symmetry":
            report(f"  ⚠  STL very close to domain boundary: "
                   f"{axis_labels[i]}_min (clearance: {clearance_min:.3f} m)")

        if clearance_max < -1e-4:
            report(f"  ⚠  STL penetrates outside domain: "
                   f"{axis_labels[i]}_max ({clearance_max:.3f} m)")
        elif clearance_max < min_clearance and max_face_type not in ("symmetry", "ground"):
            report(f"  ⚠  STL very close to domain boundary: "
                   f"{axis_labels[i]}_max (clearance: {clearance_max:.3f} m)")

    # Derive all mesh parameters through the shared plan seam, then apply the
    # result back to cfg (keeps case_config.json and writers unchanged).
    apply_fidelity_preset(cfg, _is_set)
    preset = FIDELITY_PRESETS.get(cfg.get("fidelity", "standard"), FIDELITY_PRESETS["standard"])
    # Per-part sizing starts from the preset (or an explicit user override) as a
    # floor, not from the already auto-raised global level: using the merged
    # auto-size as the floor lets one small part refine every part and defeats
    # per-surface sizing. Auto-size may still raise these (capped by
    # max_surface_level). Captured before apply_plan_to_cfg overwrites mesh_params.
    base_surface_level = list(
        cfg.get("mesh_params", {}).get("surface_level", preset["surface_level"])
    )
    base_edge_level = int(cfg.get("mesh_params", {}).get("edge_level", preset["edge_level"]))
    extents_by_stem = {
        stem: [bbox[1][i] - bbox[0][i] for i in range(3)]
        for stem, (_solid, _n, bbox) in stl_info_map.items()
    }
    # Opt-in ground-gap box: read the named body parts' triangles (wheels are
    # left out by default; supports are left out by not listing them).
    ground_gap_parts = None
    gg_raw = cfg.get("mesh_params", {}).get("ground_gap")
    if isinstance(gg_raw, dict) and gg_raw.get("enabled"):
        stl_by_stem = dict(stl_pairs)
        wanted = gg_raw.get("parts")
        if wanted is None:
            skip = set(wheel_stems(cfg))
            wanted = [stem for stem in stl_names if stem not in skip]
        missing = [p for p in wanted if p not in stl_by_stem]
        if missing:
            raise CaseGenerationError(
                f"ERROR: mesh_params.ground_gap.parts not found among the STLs: {', '.join(missing)}")
        try:
            ground_gap_parts = {stem: read_stl(stl_by_stem[stem])[1] for stem in wanted}
        except (OSError, ValueError) as exc:
            raise CaseGenerationError(f"ERROR: {exc}") from exc

    plan = build_mesh_plan(
        cfg,
        combined_bounds,
        feature_stats=edge_stats if full_analysis else None,
        angle_stats=angle_stats if full_analysis else None,
        explicit_feature_angle=_is_set("feature_extract", "includedAngle"),
        explicit_first_layer=_is_set("layers", "first_layer_thickness"),
        explicit_min_thickness=_is_set("layers", "min_thickness"),
        stl_names=stl_names,
        per_surface_stats=edge_stats_by_stem if full_analysis else None,
        per_surface_extents=extents_by_stem,
        base_surface_level=base_surface_level,
        base_edge_level=base_edge_level,
        ground_gap_parts=ground_gap_parts,
    )
    apply_plan_to_cfg(cfg, plan)

    # Tyre contact plinths (opt-in wheels.contact.plinth): a step under each tyre
    # footprint plus a refinement box around it, added to the derived mesh.
    plinths: list[dict[str, Any]] = []
    if wheel_parts(cfg):
        try:
            plinths, plinth_warnings = build_contact_plinths(
                cfg, dict(stl_pairs), wheel_bboxes, float(cfg["mesh_params"]["base_cell_size"])
            )
        except ValueError as exc:
            raise CaseGenerationError(f"ERROR: {exc}") from exc
        for w in plinth_warnings:
            report(f"  ⚠  {w}")
        if plinths:
            add_plinths_to_mesh(cfg, plinths)
            cfg["contact_plinths"] = plinth_summary(plinths)
            plan = dataclasses.replace(plan, mesh_params=copy.deepcopy(cfg["mesh_params"]))
    layer_resolution = dict(plan.layer_spec.resolved)
    if (layer_resolution.get("y_plus_infeasible")
            and cfg.get("layers", {}).get("y_plus_infeasible") == "error"):
        level = layer_resolution.get("clamp_level")
        cell_mm = float(layer_resolution.get("clamp_cell_m") or 0.0) * 1000.0
        raise CaseGenerationError(
            f"ERROR: y+ target {layer_resolution.get('y_plus_target')} cannot be built: "
            f"maxFaceThicknessRatio x the level-{level} surface cell ({cell_mm:.3f} mm) "
            f"caps the first layer at y+ {float(layer_resolution.get('y_plus_effective') or 0.0):.1f} "
            f"(layers.y_plus_infeasible = 'error')."
        )
    if layer_resolution.get("y_plus_target") is not None and _is_set("layers", "first_layer_thickness"):
        report("  ⚠  layers.first_layer_thickness overrides layers.y_plus_target")

    # Derived values for display
    k, omega, nut = turbulence_values(cfg)
    vel = velocity_vector(cfg)
    mesh = cfg["mesh_params"]
    end_time = cfg["solver"]["end_time"]

    report("\n  Geometry bounds:")
    report(f"    min: ({all_min[0]:.3f}, {all_min[1]:.3f}, {all_min[2]:.3f})")
    report(f"    max: ({all_max[0]:.3f}, {all_max[1]:.3f}, {all_max[2]:.3f})")
    report("  Domain box:")
    box = cfg["domain_box"]
    report(f"    min: ({box['min'][0]:.3f}, {box['min'][1]:.3f}, {box['min'][2]:.3f})")
    report(f"    max: ({box['max'][0]:.3f}, {box['max'][1]:.3f}, {box['max'][2]:.3f})")
    report("  Mesh:")
    report(f"    Base cell:      {mesh['base_cell_size']} m")
    report(f"    Surface level:  {mesh['surface_level']}")
    report(f"    Edge level:     {mesh['edge_level']}")
    dist_levels = mesh.get('distance_levels', [])
    if dist_levels:
        shells = ", ".join(f"{d*1000:.0f}mm→L{lvl}" for d, lvl in dist_levels)
        report(f"    Distance shells: {shells}")
    for r in mesh.get("refinement_regions", []):
        report(f"    Region {r['name']}: Level {r['level']}")

    grading = mesh.get("grading_info")
    if grading:
        mode = grading.get("mode", "off")
        cells = grading.get("block_cells")
        uniform = grading.get("uniform_cells")
        if mode == "core" and cells:
            reduction = grading.get("cell_reduction", 0.0) * 100.0
            core = " × ".join(str(a.get("core_cells")) for a in grading["axes"].values())
            pad = grading.get("padding_cells")
            report(f"    Block grading:  uniform core {core} cells (incl. {pad} cells of padding), "
                   f"graded to {grading.get('ratio'):g}× toward the walls")
            report(f"    Block cells:    {cells[0]}×{cells[1]}×{cells[2]} "
                   f"(uniform {uniform[0]}×{uniform[1]}×{uniform[2]}, {-reduction:.0f}% background cells)")
        elif mode == "auto" and cells:
            ratios = " ".join(f"{g:g}" for g in grading["grading"])
            reduction = grading.get("cell_reduction", 0.0) * 100.0
            report(f"    Block grading:  ({ratios})")
            report(f"    Block cells:    {cells[0]}×{cells[1]}×{cells[2]} "
                   f"(uniform {uniform[0]}×{uniform[1]}×{uniform[2]}, "
                   f"-{reduction:.0f}% background cells)")
        elif mode == "explicit":
            ratios = " ".join(f"{g:g}" for g in grading["grading"])
            report(f"    Block grading:  ({ratios}) (explicit)")

    sizing = mesh.get("auto_size")
    if sizing:
        small = sizing.get("small_feature_m")
        small_txt = f"{small * 1000:.2f} mm" if small else "n/a"
        report("  Auto-sizing (feature-based):")
        report(f"    small feature:  {small_txt} "
               f"({sizing['feature_percentile']:g}th pct edge)")
        report(f"    finest surface: {sizing['finest_surface_cell_m'] * 1000:.2f} mm "
               f"(level {sizing['surface_level'][1]})")
        if sizing.get("capped"):
            report(f"    ⚠  capped at max_surface_level {sizing['max_surface_level']} — "
                   f"smallest features may be under-resolved")

    if mesh.get("auto_gap"):
        report("    Auto-gap:       on (4 cells across narrow gaps, mode outside)")

    gg_info = mesh.get("ground_gap_info")
    if isinstance(gg_info, dict):
        if gg_info.get("applied"):
            report(f"    Ground gap:     level {gg_info['level']} box, ground to "
                   f"{gg_info['top']:.4g} (min gap {gg_info['min_gap'] * 1000:.1f} mm"
                   + (", height capped" if gg_info.get("capped") else "") + ")")
        else:
            report(f"    Ground gap:     not applied ({gg_info.get('reason', 'n/a')})")

    per_surface = mesh.get("surface_levels")
    if per_surface:
        report("  Per-surface levels (geometry-derived):")
        for stem in sorted(per_surface):
            info = per_surface[stem]
            surface = info.get("surface_level", mesh.get("surface_level"))
            edge = info.get("edge_level", mesh.get("edge_level"))
            report(f"    {stem}: surface {surface}, edge {edge}"
                   + (" (capped)" if info.get("capped") else ""))

    fangle = mesh.get("feature_angle")
    if fangle:
        report("  Feature angle (geometry-derived):")
        report(f"    sharpest crease: {fangle['sharpest_crease_normal_deg']:g}° normal angle "
               f"({fangle['crease_percentile']:g}th pct of {fangle['n_angles']:,} edges)")
        report(f"    resolveFeatureAngle: {fangle['resolveFeatureAngle']:g}°"
               + (f" (preset {fangle['preset_resolveFeatureAngle']:g}°)" if fangle.get("changed") else ""))

    if layer_resolution.get("first_layer_thickness") is not None:
        report("  Boundary layers:")
        if layer_resolution.get("u_tau"):
            report(f"    u_tau estimate: {layer_resolution['u_tau']:.3f} m/s")
        if layer_resolution.get("y_plus_target") is not None and layer_resolution.get("mode") == "absolute":
            report(f"    y+ target:      {layer_resolution['y_plus_target']:.3g} -> "
                   f"first layer {layer_resolution['first_layer_thickness'] * 1e6:.1f} um")
        else:
            report(f"    first layer:    {layer_resolution['first_layer_thickness'] * 1e6:.1f} um (absolute)")
        if layer_resolution.get("y_plus_effective") is not None:
            limits = [name for name, hit in (("maxFaceThicknessRatio", layer_resolution.get("y_plus_infeasible")),
                                             ("layers.max_stack_m", layer_resolution.get("gap_clamped"))) if hit]
            suffix = f" (clamped by {' and '.join(limits)})" if limits else ""
            report(f"    effective y+:   {layer_resolution['y_plus_effective']:.1f}{suffix}")
        if layer_resolution.get("fit_applied"):
            report(f"    y+ fit:         maxFaceThicknessRatio -> "
                   f"{layer_resolution.get('fit_ratio'):g} to reach y+ "
                   f"{layer_resolution.get('y_plus_target'):g}")
        # Only flag a *significant* shortfall: the flat-plate u_tau is itself
        # ~30-40% off, so a minor clamp is not worth alarming the user about.
        requested = layer_resolution.get("y_plus_target")
        effective = layer_resolution.get("y_plus_effective")
        if (layer_resolution.get("clamped") and requested is not None and effective is not None
                and effective < 0.75 * float(requested) and layer_resolution.get("gap_clamped")):
            report(f"    ⚠  y+ target {requested:g} not achievable: layers.max_stack_m "
                   f"({layer_resolution['max_stack_m'] * 1000:.2f} mm) limits the stack, giving "
                   f"y+ {effective:.1f}. Raise max_stack_m or use fewer layers.")
        elif (layer_resolution.get("clamped") and requested is not None and effective is not None
                and effective < 0.75 * float(requested)):
            level = layer_resolution.get("clamp_level")
            cell_mm = float(layer_resolution.get("clamp_cell_m") or 0.0) * 1000.0
            report(f"    ⚠  y+ target {requested:g} not achievable: the level-{level} "
                   f"surface cell ({cell_mm:.2f} mm) floors it at "
                   f"y+ {effective:.1f}. Defeature, lower "
                   f"surface_level, or raise maxFaceThicknessRatio.")
        if layer_resolution.get("stack") is not None:
            report(f"    {cfg['layers'].get('n_layers')} layers, expansion "
                   f"{cfg['layers'].get('expansion_ratio')}, "
                   f"stack {layer_resolution['stack'] * 1000:.3f} mm")
        ground_state = "on" if cfg["layers"].get("ground_layers") else "off"
        ground_note = layer_resolution.get("ground_layers_note")
        report(f"    ground layers:  {ground_state}" + (f" ({ground_note})" if ground_note else ""))
        if (layer_resolution.get("min_thickness") is not None
                and layer_resolution.get("stack") is not None
                and layer_resolution["min_thickness"] > layer_resolution["stack"]):
            report("    WARNING: min_thickness exceeds the layer stack — snappyHexMesh will add 0 layers")

    div_u_scheme = cfg.get("schemes", {}).get("div_U", "bounded Gauss limitedLinear 1")
    raw_ground_mode = cfg["flow"].get("ground_mode")
    ground_mode_label = (
        raw_ground_mode.strip().lower()
        if isinstance(raw_ground_mode, str) and raw_ground_mode.strip()
        else None
    )

    target_case_dir = Path(case_dir) if case_dir is not None else (project_dir / CASE_DIR / cfg["case_name"])
    upstream_patch = ground_upstream_patch(cfg)
    split_note = None
    if split_start is not None and upstream_patch:
        flow_idx, _ = flow_axis_index_sign(cfg)
        split_note = f"upstream slip before {'xyz'[flow_idx]} = {split_start:g} m (patch {upstream_patch})"
    belt_patch = ground_belt_patch(cfg)
    belt_box = ground_belt_box(cfg)
    belt_note = None
    if belt_patch and belt_box is not None:
        belt_note = (f"{vec_str(tuple(belt_box['min']))} to {vec_str(tuple(belt_box['max']))} "
                     f"(patch {belt_patch})")
    wheel_notes = [
        f"{w['patch']}: r = {w['radius'] * 1000:.1f} mm, omega = {w['omega']:.4g} rad/s, "
        f"origin {vec_str(tuple(w['origin']))}, axis {vec_str(tuple(w['axis']))}"
        for w in cfg.get("wheel_motion", [])
    ]
    plinth_notes = [
        f"{p['patch']}: {len(p['footprints'])} footprint(s), height {p['height'] * 1000:.2f} mm, "
        f"level {p['level']}, walls {p['mode']}"
        for p in plinths
    ]
    if wheel_parts(cfg) and not include_wheels_in_forces(cfg):
        wheel_notes.append("wheels left out of the total forces (per-part forces still written)")

    def _report_wheels(indent: str) -> None:
        if belt_note:
            report(f"{indent}Moving belt: {belt_note}")
        for note in wheel_notes:
            report(f"{indent}Wheel {note}")
        for note in plinth_notes:
            report(f"{indent}Contact plinth {note}")

    # Dry run — stop here
    if dry_run:
        report(f"\n  DRY RUN — would generate: {target_case_dir}")
        report(f"    Velocity:   {cfg['flow']['velocity']:.2f} m/s  U={vec_str(vel)}")
        if ground_mode_label:
            report(f"    Ground BC:  {ground_mode_label}")
        if split_note:
            report(f"    Ground split: {split_note}")
        _report_wheels("    ")
        report(f"    k={k:.5g}  ω={omega:.5g}  νt={nut:.5g}")
        report(f"    Surfaces:   {', '.join(stl_names)}")
        report(f"    Pipeline:   potentialFoam → simpleFoam ({end_time} iters, {div_u_scheme})")
        return None

    # Generate case
    report(f"\n{'='*60}")
    report(f"  Generating: {target_case_dir}")
    report(f"  Velocity: {cfg['flow']['velocity']:.2f} m/s | Cell: {mesh['base_cell_size']} m")
    if ground_mode_label:
        report(f"  Ground BC: {ground_mode_label}")
    if split_note:
        report(f"  Ground split: {split_note}")
    _report_wheels("  ")
    report(f"  Surfaces: {', '.join(stl_names)}")
    report(f"  Pipeline: potentialFoam → simpleFoam ({end_time} iters, {div_u_scheme})")
    report(f"{'='*60}")

    # Create directories
    for d in ("0", "constant/triSurface", "system"):
        (target_case_dir / d).mkdir(parents=True, exist_ok=True)

    # Copy STL files
    report("\n  STL files:")
    tri_dir = target_case_dir / "constant" / "triSurface"
    for stem, path in stl_pairs:
        try:
            info = stl_info_map.get(stem)
            n_tri = copy_stl(path, tri_dir / f"{stem}.stl", stem, info=info)
            report(f"    ✓ {stem} ({n_tri:,} triangles)")
        except ValueError as e:
            report(f"    ✗ {stem} ERROR: {e}")
            raise CaseGenerationError(f"ERROR: {stem}: {e}") from e
    if plinths:
        write_plinth_stls(plinths, tri_dir)
        for plinth in plinths:
            report(f"    ✓ {plinth['patch']} (generated contact plinth, {len(plinth['triangles']):,} triangles)")

    # Surfaces of an earlier generation would still be checked by surfaceCheck.
    current = {f"{stem}.stl" for stem, _path in stl_pairs} | {f"{plinth['patch']}.stl" for plinth in plinths or []}
    sources = {path.resolve() for _stem, path in stl_pairs}
    for old in tri_dir.glob("*.stl"):
        if old.name not in current and old.resolve() not in sources:
            old.unlink()

    # Write all OpenFOAM files
    from rapidfoam.casegen.constants import write_constant
    from rapidfoam.casegen.fields import write_fields
    from rapidfoam.casegen.scripts import write_scripts
    from rapidfoam.casegen.solver import (
        write_control_dict,
        write_decompose_par_dict,
        write_fv_schemes,
        write_fv_solution,
    )

    emit_mesh_files(plan, build_mesh_context(cfg), target_case_dir)
    write_control_dict(cfg, target_case_dir)
    write_fv_schemes(cfg, target_case_dir)
    write_fv_solution(cfg, target_case_dir)
    write_decompose_par_dict(cfg, target_case_dir)
    write_constant(cfg, target_case_dir)
    write_fields(cfg, target_case_dir)
    write_scripts(cfg, target_case_dir)

    # Backup 0/ as 0.orig
    orig_dir = target_case_dir / "0.orig"
    if orig_dir.exists():
        shutil.rmtree(orig_dir)
    shutil.copytree(target_case_dir / "0", orig_dir)

    # Save config snapshot (for post-processing)
    (target_case_dir / "case_config.json").write_text(json.dumps(cfg, indent=2) + "\n")

    report(f"\n  ✓ Case: {target_case_dir}")
    report(f'    cd "{target_case_dir}" && ./Allrun.parallel')
    report("")
    return target_case_dir


def build_case_from_dict(
    raw_config: dict[str, Any],
    project_dir: Path,
    *,
    stl_paths: Mapping[str, Path | str] | None = None,
    case_dir: Path | None = None,
    dry_run: bool = False,
    reporter: Reporter | None = None,
) -> Path | None:
    """Convenience wrapper around :func:`build_case` for programmatic callers."""
    return build_case(
        None,
        Path(project_dir),
        dry_run=dry_run,
        reporter=reporter,
        raw_config=raw_config,
        stl_paths=stl_paths,
        case_dir=case_dir,
    )


__all__ = ["build_case", "build_case_from_dict", "CaseGenerationError"]
