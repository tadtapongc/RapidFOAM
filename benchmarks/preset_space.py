#!/usr/bin/env python3
"""Search space of the from-zero preset study (sensitivity/notes/preset_from_zero.md).

A *space spec* (JSON) names the ten searched settings of plan §3.4 with their ranges,
plus the fixed study settings. This module turns a point of the unit hypercube into
those settings, and those settings into the config keys every case is generated with:

* sizes are relative to each model, so one point gives the same settings for every
  benchmark: the finest surface cell ``surface_size`` x L and the level depth ``d``
  give ``cells_per_length = 1 / (surface_size * 2**d)`` and ``surface_level
  [d - 1, d]`` (the bulk level l0 = l1 - 1, as every shipped preset);
* the edge level is an offset from l1, the near-wake and ground-gap levels offsets
  from l0, and the distance shells are given in bulk-surface cells and written as
  base-cell multiples at levels below l0;
* the y+ estimate uses the turbulent law for every case, and a case whose y+ cannot be
  built is refused (``layers.y_plus_infeasible``), never clamped.

It also checks y+ feasibility the way the generator does (``meshing.layers``, on the
geometry facts of each benchmark), draws the scrambled Sobol candidate pool (scipy,
imported only when a pool is drawn) and picks the initial design from the feasible pool
by a seeded maximin rule, because filtering breaks the Sobol balance.
"""

from __future__ import annotations

import json
import math
import random
import sys
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
for _path in (REPO_ROOT / "src", REPO_ROOT):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from rapidfoam.config import DEFAULT_CONFIG  # noqa: E402
from rapidfoam.meshing.layers import estimate_friction_velocity, first_layer_height  # noqa: E402

# The ten searched settings of plan §3.4, in the order of the unit-cube coordinates.
DIM_NAMES = (
    "surface_size",   # finest surface cell / L (log scale)
    "depth",          # level depth: refinement levels from the base cell to the finest surface cell
    "edge_offset",    # edge level - l1
    "wake_offset",    # near-wake level - l0
    "wake_length",    # near-wake length / flow-direction length
    "ground_gap",     # "off", or the ground-gap level - l0
    "y_plus",         # first-layer y+ target (flat-plate estimate)
    "n_layers",       # prism layer count
    "expansion",      # layer expansion ratio
    "u_scheme",       # div(phi,U) scheme
)
DIM_TYPES = ("log", "float", "int", "ordinal", "categorical")

# Generator limits a point must respect (config.validate).
CELLS_PER_LENGTH_RANGE = (5.0, 100.0)
# maxFaceThicknessRatio is fixed (plan §3.2), so the y+ check uses the default.
MAX_FACE_THICKNESS_RATIO = 0.5


def load_spec(path: Path) -> dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def check_spec(spec: Mapping[str, Any]) -> list[str]:
    """Problems with a space spec (empty when valid)."""
    problems: list[str] = []
    dims = spec.get("dims")
    if not isinstance(dims, list):
        return ["'dims' must be a list"]
    names = [d.get("name") for d in dims if isinstance(d, dict)]
    if tuple(names) != DIM_NAMES:
        problems.append(f"dims must be, in order: {', '.join(DIM_NAMES)}")
    for d in dims:
        if not isinstance(d, dict):
            problems.append("each dim must be an object")
            continue
        kind = d.get("type")
        if kind not in DIM_TYPES:
            problems.append(f"{d.get('name')}: type must be one of {DIM_TYPES}")
        elif kind in ("ordinal", "categorical"):
            if not isinstance(d.get("values"), list) or len(d["values"]) < 2:
                problems.append(f"{d.get('name')}: needs at least two 'values'")
        else:
            lo, hi = d.get("low"), d.get("high")
            if not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in (lo, hi)) or lo >= hi:
                problems.append(f"{d.get('name')}: needs numeric low < high")
            elif kind == "log" and lo <= 0:
                problems.append(f"{d.get('name')}: a log range must be positive")
            elif kind == "int" and not (float(lo).is_integer() and float(hi).is_integer()):
                problems.append(f"{d.get('name')}: an int range needs integer bounds")
    fixed = spec.get("fixed") if isinstance(spec.get("fixed"), dict) else {}
    shells = fixed.get("shells")
    if not isinstance(shells, list) or not all(
            isinstance(s, list) and len(s) == 2 and isinstance(s[0], (int, float)) and s[0] > 0
            and isinstance(s[1], int) and s[1] < 0 for s in shells):
        problems.append("fixed.shells must be [[bulk-surface cells > 0, level offset from l0 < 0], ...]")
    far = fixed.get("far_wake_length_factor")
    if not isinstance(far, (int, float)) or isinstance(far, bool) or far <= 0:
        problems.append("fixed.far_wake_length_factor must be a positive number")
    far_offset = fixed.get("far_wake_offset")
    if not isinstance(far_offset, int) or isinstance(far_offset, bool) or far_offset > 0:
        problems.append("fixed.far_wake_offset must be an integer level offset from l0, at most 0")
    ratio = fixed.get("min_last_layer_ratio")
    if ratio is not None and (not isinstance(ratio, (int, float)) or isinstance(ratio, bool) or not 0 < ratio < 1):
        problems.append("fixed.min_last_layer_ratio must be null or a fraction between 0 and 1")
    return problems


def _round(name: str, value: float) -> float:
    """Round continuous values so a point and its settings are stable in JSON."""
    if name == "surface_size":
        return float(f"{value:.4g}")
    if name == "expansion":
        return round(value, 3)
    return round(value, 2)


def unit_to_point(u: Sequence[float], spec: Mapping[str, Any]) -> dict[str, Any]:
    """Map unit-cube coordinates (one per dim, in [0, 1)) to setting values."""
    dims = spec["dims"]
    if len(u) != len(dims):
        raise ValueError(f"expected {len(dims)} coordinates, got {len(u)}")
    point: dict[str, Any] = {}
    for d, x in zip(dims, u):
        x = min(max(float(x), 0.0), 1.0 - 1e-12)
        kind, name = d["type"], d["name"]
        if kind == "log":
            lo, hi = float(d["low"]), float(d["high"])
            point[name] = _round(name, lo * (hi / lo) ** x)
        elif kind == "float":
            lo, hi = float(d["low"]), float(d["high"])
            point[name] = _round(name, lo + x * (hi - lo))
        elif kind == "int":
            lo, hi = int(d["low"]), int(d["high"])
            point[name] = lo + int(x * (hi - lo + 1))
        else:
            values = d["values"]
            point[name] = values[int(x * len(values))]
    return point


def cells_per_length(point: Mapping[str, Any]) -> float:
    return 1.0 / (float(point["surface_size"]) * 2 ** int(point["depth"]))


def point_to_settings(point: Mapping[str, Any], spec: Mapping[str, Any]) -> dict[str, Any]:
    """Dotted config keys (``section.key``) one point is generated with, the same for every case."""
    d = int(point["depth"])
    l0 = d - 1
    fixed = spec["fixed"]
    shells = [[round(float(cells) / 2 ** l0, 6), l0 + int(offset)] for cells, offset in fixed["shells"]]
    settings: dict[str, Any] = {
        "mesh_params.cells_per_length": round(cells_per_length(point), 4),
        "mesh_params.surface_level": [l0, d],
        "mesh_params.edge_level": d + int(point["edge_offset"]),
        "mesh_params.near_wake_level": l0 + int(point["wake_offset"]),
        "mesh_params.near_wake_length_factor": float(point["wake_length"]),
        "mesh_params.far_wake_length_factor": float(fixed["far_wake_length_factor"]),
        "mesh_params.far_wake_level": l0 + int(fixed["far_wake_offset"]),
        "mesh_params.distance_shells": shells,
        "mesh_params.ground_gap.enabled": point["ground_gap"] != "off",
        "layers.y_plus_target": float(point["y_plus"]),
        "layers.n_layers": int(point["n_layers"]),
        "layers.expansion_ratio": float(point["expansion"]),
        "layers.y_plus_correlation": "turbulent",
        "layers.y_plus_infeasible": "error",
        "schemes.div_U": point["u_scheme"],
    }
    if point["ground_gap"] != "off":
        settings["mesh_params.ground_gap.level"] = l0 + int(point["ground_gap"])
    return settings


def point_problems(point: Mapping[str, Any], spec: Mapping[str, Any] | None = None) -> list[str]:
    """Reasons a point cannot be generated on any geometry (empty when it can).

    With ``spec``, the fixed far-wake and shell levels (offsets from l0) are checked too.
    """
    problems: list[str] = []
    cpl = cells_per_length(point)
    lo, hi = CELLS_PER_LENGTH_RANGE
    if not lo <= round(cpl, 4) <= hi:
        problems.append(f"cells_per_length outside {lo:g}-{hi:g}")
    d = int(point["depth"])
    if d - 1 + int(point["wake_offset"]) < 0:
        problems.append("near-wake level below 0")
    if point["ground_gap"] != "off" and d - 1 + int(point["ground_gap"]) < 0:
        problems.append("ground-gap level below 0")
    if spec is not None:
        fixed = spec["fixed"]
        offsets = [int(fixed["far_wake_offset"])] + [int(o) for _c, o in fixed["shells"]]
        if d - 1 + min(offsets) < 0:
            problems.append("far-wake or shell level below 0")
    return problems


def y_plus_check(point: Mapping[str, Any], facts: Mapping[str, Any]) -> dict[str, Any]:
    """Whether the point's y+ target can be built on one benchmark, as ``resolve_layers`` decides.

    ``facts``: ``longest_extent`` and ``flow_length`` of the combined STL bounds (m),
    ``velocity`` (m/s) and ``nu`` (m2/s). Returns the requested and largest buildable
    first layer and the y+ the generator would build if it clamped.
    """
    base = round(float(facts["longest_extent"]) / round(cells_per_length(point), 4), 4)
    finest = base / 2 ** int(point["depth"])
    thickness_max = MAX_FACE_THICKNESS_RATIO * finest
    nu = float(facts["nu"])
    u_tau = estimate_friction_velocity(float(facts["velocity"]), nu, float(facts["flow_length"]), "turbulent")
    requested = first_layer_height(float(point["y_plus"]), u_tau, nu)
    buildable = requested <= thickness_max
    built = min(requested, thickness_max)
    return {
        "feasible": buildable,
        "requested_m": requested,
        "max_m": thickness_max,
        "finest_m": finest,
        "built_y_plus": built * u_tau / (2.0 * nu) if u_tau > 0 else None,
    }


def last_layer_ratio(point: Mapping[str, Any], facts: Mapping[str, Any]) -> float:
    """The last prism layer's thickness over the finest surface cell on one benchmark.

    Last layer = first layer x expansion ** (n_layers - 1), with the first layer the
    point's y+ target needs (plan §3.4, thin prism stacks). Below a fraction of about
    0.07-0.17 the face to the first ordinary cell fails snappyHexMesh's interpolation-
    weight check and the layers peel away (the DrivAer window check).
    """
    res = y_plus_check(point, facts)
    last = res["requested_m"] * float(point["expansion"]) ** (int(point["n_layers"]) - 1)
    return last / res["finest_m"]


def benchmark_facts(name: str) -> dict[str, Any]:
    """Geometry and flow facts of one benchmark, from its STLs (large ones are slow to read)."""
    import tempfile

    from benchmarks.run_benchmark import _build_stls_for_benchmark, load_benchmark_spec
    from rapidfoam.core.axes import flow_axis_index_sign
    from rapidfoam.geometry.stl import stl_bounds

    ref, cfg, bench_dir = load_benchmark_spec(name)
    with tempfile.TemporaryDirectory() as tmp:
        stls = _build_stls_for_benchmark(ref, bench_dir, Path(tmp))
        bounds = [stl_bounds(p) for p in stls.values()]
    lo = [min(b[0][i] for b in bounds) for i in range(3)]
    hi = [max(b[1][i] for b in bounds) for i in range(3)]
    flow_idx, _ = flow_axis_index_sign(cfg)
    return {
        "longest_extent": round(max(top - bottom for bottom, top in zip(lo, hi)), 6),
        "flow_length": round(hi[flow_idx] - lo[flow_idx], 6),
        "velocity": float(cfg["flow"]["velocity"]),
        "nu": float(cfg.get("fluid", {}).get("nu", DEFAULT_CONFIG["fluid"]["nu"])),
    }


def sobol_unit(n_log2: int, dims: int, seed: int) -> list[list[float]]:
    """``2**n_log2`` scrambled Sobol points in the unit cube (scipy.stats.qmc, imported here only)."""
    try:
        from scipy.stats import qmc
    except ImportError as exc:  # pragma: no cover - depends on the environment
        raise RuntimeError("drawing the Sobol pool needs scipy (scipy.stats.qmc)") from exc
    sampler = qmc.Sobol(d=dims, scramble=True, seed=seed)
    return [list(map(float, row)) for row in sampler.random_base2(m=n_log2)]


def build_pool(
    unit_points: Iterable[Sequence[float]],
    spec: Mapping[str, Any],
    facts: Mapping[str, Mapping[str, Any]],
) -> dict[str, Any]:
    """Decode every unit point and keep those buildable on every benchmark in ``facts``.

    Returns ``{"feasible": [...], "rejected": {reason: count}, "total": n}``; each feasible
    entry holds its unit coordinates, point and settings, in the input order. With
    ``fixed.min_last_layer_ratio`` set, a point whose last prism layer is thinner than that
    fraction of the finest surface cell on any benchmark is rejected too (plan §3.4).
    """
    min_ratio = spec.get("fixed", {}).get("min_last_layer_ratio")
    feasible: list[dict[str, Any]] = []
    rejected: dict[str, int] = {}
    total = 0
    for u in unit_points:
        total += 1
        point = unit_to_point(u, spec)
        reasons = point_problems(point, spec)
        if not reasons:
            for bench in sorted(facts):
                if not y_plus_check(point, facts[bench])["feasible"]:
                    reasons.append(f"y+ not buildable: {bench}")
                elif min_ratio is not None and last_layer_ratio(point, facts[bench]) < min_ratio:
                    reasons.append(f"prism stack too thin: {bench}")
        if reasons:
            for r in reasons:
                rejected[r] = rejected.get(r, 0) + 1
            continue
        feasible.append({"unit": [round(float(x), 9) for x in u], "point": point,
                         "settings": point_to_settings(point, spec)})
    return {"feasible": feasible, "rejected": dict(sorted(rejected.items())), "total": total}


def _levels(dim: Mapping[str, Any]) -> int | None:
    """Number of levels of a discrete setting, None for a continuous one."""
    if dim["type"] == "int":
        return int(dim["high"]) - int(dim["low"]) + 1
    if dim["type"] in ("ordinal", "categorical"):
        return len(dim["values"])
    return None


def design_coords(unit: Sequence[float], spec: Mapping[str, Any]) -> list[float]:
    """A point's coordinates for design selection: the unit coordinate for a continuous setting,
    the level index / (L - 1) for a discrete one (binned exactly as :func:`unit_to_point` bins)."""
    coords: list[float] = []
    for dim, x in zip(spec["dims"], unit):
        x = min(max(float(x), 0.0), 1.0 - 1e-12)
        levels = _levels(dim)
        coords.append(x if levels is None else int(x * levels) / (levels - 1))
    return coords


def maxpro_terms(spec: Mapping[str, Any]) -> tuple[list[bool], list[float]]:
    """Per setting: whether it is nominal (the scheme), and the MaxPro floor delta_l.

    delta_l is 1 / (4 (L - 1)**2) for a discrete setting with L levels (a shared level is
    penalised but not forbidden) and a 1e-9 guard for a continuous one.
    """
    nominal = [dim["type"] == "categorical" for dim in spec["dims"]]
    deltas = []
    for dim in spec["dims"]:
        levels = _levels(dim)
        deltas.append(1e-9 if levels is None else 1.0 / (4.0 * (levels - 1) ** 2))
    return nominal, deltas


def maxpro_select(
    coords: Sequence[Sequence[float]],
    k: int,
    seed: int,
    nominal: Sequence[bool],
    deltas: Sequence[float],
) -> list[int]:
    """Indices of ``k`` points chosen greedily by the MaxPro criterion (Joseph, Gul & Ba 2015).

    Each next point minimises the sum, over the points already chosen, of
    ``1 / prod_l (d_l**2 + delta_l)``: a small difference in any single setting makes the
    product small and the term large, so the points spread along every setting, not only in
    the full space. ``d_l`` is the coordinate difference (0 or 1 for a nominal setting). The
    first point is drawn with ``seed``; ties go to the lower index, so the result is
    deterministic.
    """
    n = len(coords)
    if k > n:
        raise ValueError(f"asked for {k} points from a pool of {n}")
    if k <= 0:
        return []
    pts = [list(map(float, p)) for p in coords]
    dims = range(len(deltas))

    def term(a: list[float], b: list[float]) -> float:
        prod = 1.0
        for i in dims:
            d = (0.0 if a[i] == b[i] else 1.0) if nominal[i] else a[i] - b[i]
            prod *= d * d + deltas[i]
        return 1.0 / prod

    chosen = [random.Random(seed).randrange(n)]
    taken = {chosen[0]}
    score = [term(p, pts[chosen[0]]) for p in pts]
    while len(chosen) < k:
        best = min((i for i in range(n) if i not in taken), key=lambda i: (score[i], i))
        chosen.append(best)
        taken.add(best)
        for i, p in enumerate(pts):
            if i not in taken:
                score[i] += term(p, pts[best])
    return chosen


def level_counts(points: Sequence[Mapping[str, Any]], spec: Mapping[str, Any]) -> dict[str, dict[str, int]]:
    """How often each level of every discrete setting appears in ``points`` (for the report)."""
    counts: dict[str, dict[str, int]] = {}
    for dim in spec["dims"]:
        if _levels(dim) is None:
            continue
        values = (list(range(int(dim["low"]), int(dim["high"]) + 1)) if dim["type"] == "int"
                  else list(dim["values"]))
        tally = {str(v): 0 for v in values}
        for p in points:
            tally[str(p[dim["name"]])] += 1
        counts[dim["name"]] = tally
    return counts


def maximin_select(unit_points: Sequence[Sequence[float]], k: int, seed: int) -> list[int]:
    """Indices of ``k`` points chosen greedily to maximise the smallest distance between them.

    The first point is drawn with ``seed``; each next one is the point farthest from all
    chosen so far (ties go to the lower index), so the result is deterministic.
    """
    n = len(unit_points)
    if k > n:
        raise ValueError(f"asked for {k} points from a pool of {n}")
    if k <= 0:
        return []
    pts = [list(map(float, p)) for p in unit_points]
    chosen = [random.Random(seed).randrange(n)]
    nearest = [math.dist(p, pts[chosen[0]]) for p in pts]
    while len(chosen) < k:
        best = max(range(n), key=lambda i: (nearest[i], -i))
        chosen.append(best)
        for i, p in enumerate(pts):
            dist = math.dist(p, pts[best])
            if dist < nearest[i]:
                nearest[i] = dist
    return chosen


def window_case_name(point_name: str, benchmark: str) -> str:
    return f"window_{point_name}_{benchmark}"


def _study_case(study: dict[str, Any], benchmark: str, study_path: Path, n_procs: int) -> dict[str, Any]:
    cases = [c for c in study["cases"] if c["benchmark"] == benchmark]
    if not cases:
        raise ValueError(f"benchmark {benchmark!r} is not a case of {study_path}")
    return dict(cases[0], n_procs=n_procs)


def _point_case(
    study: dict[str, Any],
    case: dict[str, Any],
    name: str,
    point: dict[str, Any],
    spec: dict[str, Any],
    facts: dict[str, Any],
    extra: dict[str, Any],
    case_dir: Path,
    *,
    dry_run: bool,
) -> Path | None:
    """One case of a named point, set up as the study's case, with ``extra`` layered last.

    The point must be feasible on the benchmark, every searched setting must reach the
    merged config, and the generated dictionaries must hold the study's fixed values.
    """
    from benchmarks.run_benchmark import generate_benchmark_case
    from benchmarks.sensitivity import (
        fixed_values_not_written,
        merged_search_config,
        search_case_layers,
        settings_not_applied,
    )

    benchmark = case["benchmark"]
    problems = point_problems(point, spec)
    y_plus = y_plus_check(point, facts)
    if problems or not y_plus["feasible"]:
        raise ValueError(f"point {name!r} is not feasible on {benchmark}: {problems or y_plus}")
    combo = {"name": name, "settings": point_to_settings(point, spec)}
    wrong = settings_not_applied(merged_search_config(study, case, combo), combo["settings"])
    if wrong:
        raise RuntimeError(f"point {name!r}: settings not applied: " + "; ".join(wrong))
    layers = search_case_layers(study, case, combo)
    layers.append(extra)
    out = generate_benchmark_case(benchmark, case_dir=case_dir, dry_run=dry_run, config_overrides=layers)
    if out is None:
        return None
    missing = fixed_values_not_written(Path(out), study.get("fixed_expect"))
    if missing:
        raise RuntimeError(f"point {name!r}: fixed values not written: " + "; ".join(missing))
    return Path(out)


def window_cases(
    study_path: Path,
    points_path: Path,
    benchmark: str,
    *,
    cases_root: Path,
    n_procs: int,
    dry_run: bool = False,
) -> list[Path]:
    """Mesh-only cases of named points on one benchmark, set up exactly as the study's case.

    For the budget-window checks (plan §6, Phase 0): each point's settings are layered
    on the study's ``common_overrides`` and the benchmark's case ``overrides``, then the
    solve is cut to one iteration so the run reports the mesh (cells, snappyHexMesh time)
    and stops. Every point must be feasible on the benchmark.
    """
    study = json.loads(Path(study_path).read_text(encoding="utf-8"))
    study.setdefault("name", Path(study_path).stem)
    case = _study_case(study, benchmark, study_path, n_procs)
    doc = json.loads(Path(points_path).read_text(encoding="utf-8"))
    spec = load_spec(Path(points_path).parent / doc["spec"])
    facts = benchmark_facts(benchmark)
    written: list[Path] = []
    for name, point in doc["points"].items():
        # The thin-stack rule is not applied here: window checks are how its fraction is measured.
        print(f"{name}: last prism layer / finest surface cell = {last_layer_ratio(point, facts):.3f}")
        extra = {"case_name": window_case_name(name, benchmark),
                 "solver": {"end_time": 1, "write_interval": 1},
                 "slurm": {"time": doc.get("slurm_time", "04:00:00")}}
        out = _point_case(study, case, name, point, spec, facts, extra,
                          Path(cases_root) / window_case_name(name, benchmark), dry_run=dry_run)
        if out is not None:
            written.append(out)
    return written


def repeat_case_name(run: dict[str, Any]) -> str:
    node = str(run["node"]).split("-")[1]
    whole = "_whole" if run.get("exclusive") is True else ""
    return f"repeat_{run['point']}_{run['benchmark']}_{node}_{int(run['n_procs'])}c{whole}"


def repeat_runs(doc: dict[str, Any], batch: int | None = None) -> list[dict[str, Any]]:
    """The design's runs (all, or one batch), checked: known point, positive cores, no duplicate."""
    runs = [r for r in doc["runs"] if batch is None or r["batch"] == batch]
    names = [repeat_case_name(r) for r in doc["runs"]]
    dup = sorted({n for n in names if names.count(n) > 1})
    if dup:
        raise ValueError("runs repeat the same point, case, node and core count: " + ", ".join(dup))
    for r in runs:
        if r["point"] not in doc["points"]:
            raise ValueError(f"run {repeat_case_name(r)}: unknown point {r['point']!r}")
        if not isinstance(r["n_procs"], int) or isinstance(r["n_procs"], bool) or r["n_procs"] < 1:
            raise ValueError(f"run of {r['point']} on {r['benchmark']}: n_procs must be a positive integer")
        if not isinstance(r.get("exclusive"), bool):
            raise ValueError(f"run {repeat_case_name(r)}: 'exclusive' must be true or false (whole node or shared)")
    return runs


def repeat_cases(
    study_path: Path,
    design_path: Path,
    *,
    cases_root: Path,
    batch: int | None = None,
    facts: dict[str, dict[str, Any]] | None = None,
    dry_run: bool = False,
) -> list[Path]:
    """Cases of the Phase 0 repeatability runs (plan §6), set up exactly as the study's cases.

    Each run is a named point on a benchmark at a core count, pinned to a node. A timing
    run takes the node whole (``exclusive: true``) so its stage-clock wall time is not
    shared; a shared run (``exclusive: false``) measures forces, cells and histories only,
    and its time is not used for cost. A run may set its own ``mem_per_cpu``. The solve
    runs ``end_time`` iterations with no convergence stop (``monitor.min_iters`` above the
    end time; the divergence guard stays on), so every repeat has a full force history.
    Unlike the window checks, the thin-stack rule applies: these points stand for the search.
    """
    study = json.loads(Path(study_path).read_text(encoding="utf-8"))
    study.setdefault("name", Path(study_path).stem)
    doc = json.loads(Path(design_path).read_text(encoding="utf-8"))
    spec = load_spec(Path(design_path).parent / doc["spec"])
    end_time = int(doc["end_time"])
    min_ratio = (spec.get("fixed") or {}).get("min_last_layer_ratio")
    facts = dict(facts or {})
    written: list[Path] = []
    for run in repeat_runs(doc, batch):
        bench = run["benchmark"]
        if bench not in facts:
            facts[bench] = benchmark_facts(bench)
        point = doc["points"][run["point"]]
        ratio = last_layer_ratio(point, facts[bench])
        if min_ratio is not None and ratio < float(min_ratio):
            raise ValueError(f"point {run['point']!r}: prism stack too thin on {bench} ({ratio:.3f})")
        name = repeat_case_name(run)
        extra = {"case_name": name,
                 "solver": {"end_time": end_time, "write_interval": end_time, "reconstruct": "latest"},
                 "monitor": {"min_iters": end_time + 1},
                 "slurm": {"time": run["time"], "nodelist": run["node"], "exclusive": run["exclusive"]}}
        if run.get("mem_per_cpu"):
            extra["slurm"]["mem_per_cpu"] = run["mem_per_cpu"]
        case = _study_case(study, bench, study_path, int(run["n_procs"]))
        out = _point_case(study, case, run["point"], point, spec, facts[bench], extra,
                          Path(cases_root) / name, dry_run=dry_run)
        if out is not None:
            written.append(out)
    return written


def main(argv: Sequence[str] | None = None) -> int:
    """``facts`` caches each benchmark's geometry facts; ``pool`` draws the feasible pool and the design."""
    import argparse

    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("facts", help="read each benchmark's STLs once and store its geometry facts")
    f.add_argument("benchmarks", nargs="+")
    f.add_argument("--out", type=Path, required=True, help="facts JSON (updated in place)")
    p = sub.add_parser("pool", help="draw the Sobol pool, keep feasible points, pick the initial design")
    p.add_argument("--spec", type=Path, required=True)
    p.add_argument("--facts", type=Path, required=True)
    p.add_argument("--log2", type=int, default=14, help="pool size is 2**log2")
    p.add_argument("--seed", type=int, required=True)
    p.add_argument("--design", type=int, default=96, help="initial design size")
    p.add_argument("--select", choices=("maxpro", "maximin"), default="maxpro",
                   help="how the design is picked from the feasible pool (plan: maxpro)")
    p.add_argument("--out", type=Path, required=True)
    w = sub.add_parser("window", help="mesh-only cases of named points on one benchmark (budget-window check)")
    w.add_argument("--study", type=Path, required=True, help="study whose case set-up the cases copy")
    w.add_argument("--points", type=Path, required=True, help="named points JSON (its 'spec' is relative to it)")
    w.add_argument("--benchmark", required=True)
    w.add_argument("--cores", type=int, required=True)
    w.add_argument("--cases-root", type=Path, default=REPO_ROOT / "cases")
    w.add_argument("--dry-run", action="store_true")
    r = sub.add_parser("repeats", help="cases of the Phase 0 repeatability runs (plan section 6)")
    r.add_argument("--study", type=Path, required=True, help="study whose case set-up the cases copy")
    r.add_argument("--design", type=Path, required=True, help="repeat design JSON (its 'spec' is relative to it)")
    r.add_argument("--batch", type=int, help="only this batch of runs")
    r.add_argument("--facts", type=Path, help="facts JSON (else each benchmark's STLs are read)")
    r.add_argument("--cases-root", type=Path, default=REPO_ROOT / "cases")
    r.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    if args.cmd == "repeats":
        known = json.loads(args.facts.read_text(encoding="utf-8")) if args.facts else None
        out = repeat_cases(args.study, args.design, cases_root=args.cases_root, batch=args.batch,
                           facts=known, dry_run=args.dry_run)
        print(f"{len(out)} case(s) written" if not args.dry_run else "dry run complete")
        return 0

    if args.cmd == "window":
        out = window_cases(args.study, args.points, args.benchmark, cases_root=args.cases_root,
                           n_procs=args.cores, dry_run=args.dry_run)
        print(f"{len(out)} case(s) written" if not args.dry_run else "dry run complete")
        return 0

    if args.cmd == "facts":
        store = json.loads(args.out.read_text(encoding="utf-8")) if args.out.is_file() else {}
        for name in args.benchmarks:
            store[name] = benchmark_facts(name)
            print(f"{name}: {store[name]}")
        args.out.write_text(json.dumps(store, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        return 0

    spec = load_spec(args.spec)
    problems = check_spec(spec)
    if problems:
        print("spec problems:\n  " + "\n  ".join(problems), file=sys.stderr)
        return 1
    facts = json.loads(args.facts.read_text(encoding="utf-8"))
    pool = build_pool(sobol_unit(args.log2, len(DIM_NAMES), args.seed), spec, facts)
    if args.select == "maxpro":
        nominal, deltas = maxpro_terms(spec)
        coords = [design_coords(e["unit"], spec) for e in pool["feasible"]]
        picks = maxpro_select(coords, args.design, args.seed, nominal, deltas)
    else:
        picks = maximin_select([e["unit"] for e in pool["feasible"]], args.design, args.seed)
    # The spec and facts are copied in, so the design records exactly what it was drawn from.
    out = {"spec": str(args.spec), "spec_content": spec, "facts": facts,
           "seed": args.seed, "log2": args.log2, "benchmarks": sorted(facts),
           "total": pool["total"], "feasible": len(pool["feasible"]), "rejected": pool["rejected"],
           "select": args.select,
           "level_counts": level_counts([pool["feasible"][i]["point"] for i in picks], spec),
           "design": [dict(pool["feasible"][i], pool_index=i) for i in picks]}
    args.out.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(f"pool {pool['total']}: {len(pool['feasible'])} feasible; design of {len(picks)} written to {args.out}")
    for reason, count in pool["rejected"].items():
        print(f"  rejected {count}: {reason}")
    for name, tally in out["level_counts"].items():
        print(f"  {name}: {tally}")
    return 0


__all__ = [
    "DIM_NAMES",
    "benchmark_facts",
    "build_pool",
    "cells_per_length",
    "check_spec",
    "load_spec",
    "design_coords",
    "last_layer_ratio",
    "level_counts",
    "maximin_select",
    "maxpro_select",
    "maxpro_terms",
    "point_problems",
    "point_to_settings",
    "sobol_unit",
    "unit_to_point",
    "window_cases",
    "y_plus_check",
]


if __name__ == "__main__":
    sys.exit(main())
