#!/usr/bin/env python3
"""cfMesh experiment: one benchmark meshed by snappyHexMesh and by cfMesh.

For a benchmark this writes two cases from the same RapidFOAM generation:

* the *control*: the case exactly as RapidFOAM generates it (snappyHexMesh);
* the *twin*: a copy whose MESH step runs cfMesh's ``cartesianMesh`` instead, on a
  ``meshDict`` translated from the control's own derived mesh plan
  (``case_config.json``). Fields, schemes, solver settings, function objects, the
  convergence monitor and the job script outside the MESH step are unchanged, so
  the mesher is the only difference.

Both cases measure their first wall-cell heights with ``wall_cells.py`` after
meshing, the one layer metric that means the same for both meshers.

``--variant hybrid`` writes a different twin: ``cartesianMesh`` builds the volume mesh
without boundary layers, and the control's own ``snappyHexMeshDict_layering`` adds
them, so the layer settings are the control's by construction (HYBRID.md).

The study plan, the translation table and the decision rules are in README.md and
HYBRID.md next to this file. The experiment lives outside ``src/``: nothing in the
package depends on it or on manifold3d.

Usage::

    python benchmarks/cfmesh/cfmesh_twin.py generate ahmed_25deg --stage mesh [--variant hybrid]
    python benchmarks/cfmesh/cfmesh_twin.py evaluate cases/cfm_mesh_ahmed_25deg_snappy_standard \
        cases/cfm_mesh_ahmed_25deg_cfmesh_standard
    python benchmarks/cfmesh/cfmesh_twin.py decide2 control_eval.json hybrid_eval.json \
        --primary cl --core-hours 119.1 98.0
"""

from __future__ import annotations

import argparse
import datetime
import json
import math
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
for _p in (REPO_ROOT / "src", REPO_ROOT):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from benchmarks.run_benchmark import generate_benchmark_case  # noqa: E402
from rapidfoam.geometry.stl import read_stl  # noqa: E402

DOMAIN_FMS = "cfmesh_domain.fms"
TARGETS_FILE = "wall_cell_targets.json"
PROVENANCE_FILE = "cfmesh_twin.json"

# Stage overrides, merged on top of the benchmark config. Stage "mesh" stops after one
# solver iteration (the Stage 2 mesh-screen convention, benchmarks/README-history.md section 9).
STAGE_OVERRIDES: dict[str, dict[str, Any]] = {
    "mesh": {"solver": {"end_time": 1, "write_interval": 1}, "slurm": {"time": "03:00:00"}},
    "solve": {},
}

# Config features the twin cannot reproduce yet; it refuses rather than mesh a different case.
_UNSUPPORTED = (
    ("flow", "belt"),
    ("flow", "ground_no_slip_start"),
    ("wheels", None),
    ("contact_plinths", None),
)

MESH_MARK = "# ======================== MESH ========================"
SOLVE_MARK = "# ======================== SOLVE ========================"
RENUMBER_LINE = "renumberMesh -overwrite -noFunctionObjects > log.renumberMesh 2>&1"
SNAPPY_PASS1_LINE = (
    "mpirun -np $SLURM_NTASKS snappyHexMesh -overwrite -noFunctionObjects -parallel > log.snappyHexMesh 2>&1"
)
LAYERING_DICT = "system/snappyHexMeshDict_layering"

# Twin variants: "cfmesh" (cfMesh does everything, README.md) and "hybrid" (cfMesh volume mesh,
# snappy layering pass, HYBRID.md). Each has its own case-name prefix so the hybrid's fresh
# controls never collide with the cfMesh study's controls on the cluster.
VARIANTS = ("cfmesh", "hybrid")
_PREFIX = {"cfmesh": "cfm", "hybrid": "hyb"}
WALL_CELLS_CMD = (
    'echo ">>> Measuring first wall-cell heights (cfMesh experiment)"\n'
    f"python3 ./wall_cells.py . {TARGETS_FILE} > log.wallCells 2>&1 || true\n"
)


class TwinError(RuntimeError):
    """The twin cannot be built for this case."""


# --------------------------------------------------------------------------- names


def case_names(benchmark: str, stage: str, fidelity: str, variant: str = "cfmesh") -> tuple[str, str]:
    """Return (control, twin) case names for one benchmark."""
    stem = f"{_PREFIX[variant]}_{stage}_{benchmark}"
    return f"{stem}_snappy_{fidelity}", f"{stem}_{variant}_{fidelity}"


def _fmt(value: float) -> str:
    return f"{float(value):.6g}"


def cell_size(base: float, level: int) -> float:
    """Size of a snappy refinement level: base / 2^level."""
    return float(base) / (2 ** int(level))


# cfMesh turns a requested cellSize into an octree level two ways (plugins/cfmesh, v2606):
#   objectRefinements, surfaceMeshRefinement, edgeMeshRefinement add one level for every
#     s = maxCellSize, maxCellSize/2, ... with cellSize <= s, so asking for exactly
#     base/2^L gives level L+1 (cells half the size snappy uses);
#   localRefinement stops at the first level with size <= cellSize, so base/2^L gives L.
# Asking for 1.5 x the level size sits between two levels, and both rules give level L.
LEVEL_SIZE_FACTOR = 1.5


def cfmesh_cell_size(base: float, level: int) -> float:
    """cellSize to write in a meshDict so cfMesh refines to snappy level ``level`` (see above)."""
    return LEVEL_SIZE_FACTOR * cell_size(base, level)


# --------------------------------------------------------------------------- config


def check_supported(cfg: dict[str, Any]) -> None:
    found = []
    for section, key in _UNSUPPORTED:
        block = cfg.get(section)
        if key is None:
            if block:
                found.append(section)
        elif isinstance(block, dict) and block.get(key):
            found.append(f"{section}.{key}")
    if found:
        raise TwinError(f"cfMesh twin does not support: {', '.join(found)}")


def blockmesh_patch_types(text: str) -> dict[str, str]:
    """Return {patch: type} from the boundary section of a blockMeshDict."""
    section = text[text.find("boundary"):]
    return {m.group(1): m.group(2) for m in re.finditer(r"(\w+)\s*\{\s*type\s+(\w+)\s*;", section)}


def layer_specs(cfg: dict[str, Any]) -> dict[str, dict[str, float]]:
    """Return {patch: {n, ratio, first}} for every patch snappy would give layers."""
    layers = cfg.get("layers") or {}
    mesh = cfg.get("mesh_params") or {}
    n_default = int(layers.get("n_layers") or 0)
    ratio = float(layers.get("expansion_ratio") or 1.0)
    first = layers.get("first_layer_thickness")
    if layers.get("relativeSizes", True) or first is None:
        raise TwinError("twin needs an absolute first-layer thickness (relativeSizes false)")
    first = float(first)
    overrides = mesh.get("layer_overrides") if isinstance(mesh.get("layer_overrides"), dict) else {}
    specs: dict[str, dict[str, float]] = {}
    for stem in cfg.get("stl_names") or []:
        n = overrides.get(stem, n_default)
        if isinstance(n, int) and not isinstance(n, bool) and n > 0:
            specs[stem] = {"n": n, "ratio": ratio, "first": first}
    if layers.get("ground_layers") and int(layers.get("ground_n_layers") or 0) > 0:
        ground = [name for name in set((cfg.get("domain_faces") or {}).values()) if name == "ground"]
        for name in ground:
            specs[name] = {"n": int(layers["ground_n_layers"]), "ratio": ratio, "first": first}
    return specs


def feature_angle(cfg: dict[str, Any]) -> float:
    """surfaceFeatureEdges angle matching surfaceFeatureExtract's includedAngle."""
    included = float((cfg.get("feature_extract") or {}).get("includedAngle", 150))
    return max(1.0, 180.0 - included)


# --------------------------------------------------------------------------- meshDict


def build_mesh_dict(cfg: dict[str, Any], patch_types: dict[str, str], *, layers: bool = True) -> str:
    """Translate RapidFOAM's derived mesh plan into a cfMesh meshDict.

    ``layers=False`` (the hybrid) leaves out the ``boundaryLayers`` block: snappy's layering
    pass adds the layers instead. cfMesh may still add its one default layer; HYBRID.md,
    Stage 0, checks that.

    Mapping (README.md, "Translation"):
      base cell                  -> maxCellSize
      surface level [lo, hi]     -> localRefinement cellSize at lo per part. hi (snappy's
                                    curvature refinement) has no clean equivalent: cfMesh's
                                    automatic refinement (minCellSize) is advised against by its
                                    own checkSurfaceMesh on these surfaces (sub-1 deg triangles),
                                    so it is left out
      edge level                -> edgeMeshRefinement on the part's .eMesh
      distance shells (d, lvl)   -> surfaceMeshRefinement on the part STL, refinementThickness d
      refinement boxes           -> objectRefinements (type box)
      layers n / ratio / first   -> boundaryLayers.patchBoundaryLayers
    Every refinement cellSize is written as 1.5 x the snappy level size (cfmesh_cell_size), so
    cfMesh lands on the same level as snappy.
    """
    mesh = cfg["mesh_params"]
    base = float(mesh["base_cell_size"])
    s_lo, s_hi = (int(v) for v in mesh["surface_level"])  # s_hi: see the docstring
    edge = int(mesh["edge_level"])
    parts = list(cfg.get("stl_names") or [])
    per_surface = mesh.get("surface_levels") if isinstance(mesh.get("surface_levels"), dict) else {}

    def part_levels(stem: str) -> tuple[int, int, int]:
        info = per_surface.get(stem) if isinstance(per_surface.get(stem), dict) else {}
        lo, hi = info.get("surface_level", (s_lo, s_hi))
        return int(lo), int(hi), int(info.get("edge_level", edge))

    lines = [
        "FoamFile",
        "{",
        "    version 2.0;",
        "    format ascii;",
        "    class dictionary;",
        '    location "system";',
        "    object meshDict;",
        "}",
        "// Generated by benchmarks/cfmesh/cfmesh_twin.py from case_config.json.",
        "",
        f'surfaceFile "constant/triSurface/{DOMAIN_FMS}";',
        f"maxCellSize {_fmt(base)};",
        "",
        "localRefinement",
        "{",
    ]
    for stem in parts:
        lo, _hi, _e = part_levels(stem)
        lines += [f"    {stem}", "    {", f"        cellSize {_fmt(cfmesh_cell_size(base, lo))};", "    }"]
    lines += ["}", "", "edgeMeshRefinement", "{"]
    for stem in parts:
        _lo, _hi, e = part_levels(stem)
        lines += [
            f"    {stem}",
            "    {",
            f'        edgeFile "constant/triSurface/{stem}.eMesh";',
            f"        cellSize {_fmt(cfmesh_cell_size(base, e))};",
            "    }",
        ]
    lines += ["}", "", "surfaceMeshRefinement", "{"]
    for stem in parts:
        for k, (dist, level) in enumerate(mesh.get("distance_levels") or []):
            lines += [
                f"    {stem}_shell{k}",
                "    {",
                f'        surfaceFile "constant/triSurface/{stem}.stl";',
                f"        cellSize {_fmt(cfmesh_cell_size(base, level))};",
                f"        refinementThickness {_fmt(dist)};",
                "    }",
            ]
    lines += ["}", "", "objectRefinements", "{"]
    for region in mesh.get("refinement_regions") or []:
        lo_pt, hi_pt = region.get("min"), region.get("max")
        if not (isinstance(lo_pt, list) and isinstance(hi_pt, list)):
            raise TwinError(f"refinement region {region.get('name')!r} is not a box")
        centre = [(a + b) / 2.0 for a, b in zip(lo_pt, hi_pt)]
        length = [b - a for a, b in zip(lo_pt, hi_pt)]
        lines += [
            f"    {region['name']}",
            "    {",
            "        type box;",
            f"        cellSize {_fmt(cfmesh_cell_size(base, region['level']))};",
            "        centre ({});".format(" ".join(_fmt(c) for c in centre)),
            f"        lengthX {_fmt(length[0])};",
            f"        lengthY {_fmt(length[1])};",
            f"        lengthZ {_fmt(length[2])};",
            "    }",
        ]
    lines += ["}", ""]
    if layers:
        lines += ["boundaryLayers", "{", "    patchBoundaryLayers", "    {"]
        for patch, spec in sorted(layer_specs(cfg).items()):
            lines += [
                f"        {patch}",
                "        {",
                f"            nLayers {int(spec['n'])};",
                f"            thicknessRatio {_fmt(spec['ratio'])};",
                f"            maxFirstLayerThickness {_fmt(spec['first'])};",
                "        }",
            ]
        lines += [
            "    }",
            "    optimiseLayer 1;",
            "    optimisationParameters",
            "    {",
            "        nSmoothNormals 3;",
            "        maxNumIterations 5;",
            "        featureSizeFactor 0.4;",
            "        reCalculateNormals 1;",
            "        relThicknessTol 0.1;",
            "    }",
            "}",
            "",
        ]
    lines += [
        "renameBoundary",
        "{",
        "    defaultName unassigned;",
        "    defaultType wall;",
        "    newPatchNames",
        "    {",
    ]
    for patch, ptype in list(patch_types.items()) + [(p, "wall") for p in parts]:
        lines += [f"        {patch}", "        {", f"            newName {patch};", f"            type {ptype};",
                  "        }"]
    lines += ["    }", "}", ""]
    return "\n".join(lines)


# --------------------------------------------------------------------------- fluid surface


def _part_mesh(path: Path, box_min: list[float], box_max: list[float], push: float):
    """Load an ASCII STL as indexed (verts, tris); vertices on a box plane move outside it.

    A part face lying exactly in a domain face (the Ahmed stilts stand on the floor)
    would be coplanar with the box in the boolean; moving those vertices ``push``
    outward makes the part pierce the boundary cleanly instead.
    """
    import numpy as np

    _name, triangles = read_stl(path)
    index: dict[tuple[float, float, float], int] = {}
    verts: list[list[float]] = []
    tris: list[list[int]] = []
    for tri in triangles:
        ids = []
        for v in tri[1:] if len(tri) == 4 else tri:
            key = (float(v[0]), float(v[1]), float(v[2]))
            if key not in index:
                index[key] = len(verts)
                verts.append(list(key))
            ids.append(index[key])
        tris.append(ids)
    arr = np.array(verts, dtype=float)
    for axis in range(3):
        on_min = np.abs(arr[:, axis] - box_min[axis]) <= 1e-9
        on_max = np.abs(arr[:, axis] - box_max[axis]) <= 1e-9
        arr[on_min, axis] -= push
        arr[on_max, axis] += push
    return arr, np.array(tris, dtype=np.uint32)


def build_fluid_surface(
    part_paths: dict[str, Path],
    box_min: list[float],
    box_max: list[float],
    face_roles: dict[str, str],
    push: float,
) -> tuple[list[list[float]], dict[str, list[list[int]]]]:
    """Return (points, {patch: [[i, j, k], ...]}) for the closed surface of the fluid region.

    The fluid is the domain box minus the union of the parts, so part overlaps
    (stilts inside the body, a wing inside its endplate) and parts crossing the
    domain (a full-width body cut by the symmetry plane) become one watertight
    surface. Box triangles are named by the domain face they lie on
    (``face_roles``, e.g. {"-x": "symmetry"}); part triangles keep their part name.
    Points are shared, so the caller writes the surface with explicit connectivity
    (OBJ) rather than STL: STL readers store float32 coordinates, which would
    collapse the nearly flat triangles a boolean leaves where an aerofoil section
    meets a plane (heights down to ~1e-9 m on the Tyrrell symmetry plane).
    """
    import manifold3d as mf
    import numpy as np

    lo = np.array(box_min, dtype=float)
    hi = np.array(box_max, dtype=float)
    box = mf.Manifold.cube(tuple(hi - lo)).translate(tuple(lo)).as_original()
    owner: dict[int, str] = {}
    solid = None
    for stem, path in part_paths.items():
        verts, tris = _part_mesh(path, box_min, box_max, push)
        part = mf.Manifold(mf.Mesh64(vert_properties=verts, tri_verts=tris)).as_original()
        if part.status() != mf.Error.NoError or part.is_empty():
            raise TwinError(f"{path.name} is not a closed manifold surface ({part.status()})")
        owner[part.original_id()] = stem
        solid = part if solid is None else solid + part
    if solid is None:
        raise TwinError("no parts")
    fluid = box - solid
    if fluid.status() != mf.Error.NoError or fluid.is_empty():
        raise TwinError(f"boolean failed ({fluid.status()})")

    out = fluid.to_mesh64()
    pos = np.asarray(out.vert_properties)[:, :3]
    tri = np.asarray(out.tri_verts)
    run_index = list(out.run_index)
    run_ids = list(out.run_original_id)
    box_id = box.original_id()
    tol = 1e-7 * float(np.max(hi - lo))
    surfaces: dict[str, list[list[int]]] = {}
    for r, oid in enumerate(run_ids):
        for t in range(run_index[r] // 3, run_index[r + 1] // 3):
            corners = pos[tri[t]]
            if oid == box_id:
                centre = corners.mean(axis=0)
                patch = None
                for axis, letter in enumerate("xyz"):
                    if abs(centre[axis] - lo[axis]) <= tol:
                        patch = face_roles[f"-{letter}"]
                    elif abs(centre[axis] - hi[axis]) <= tol:
                        patch = face_roles[f"+{letter}"]
                if patch is None:
                    raise TwinError(f"box triangle off every domain face at {centre.tolist()}")
            else:
                patch = owner.get(oid)
                if patch is None:
                    raise TwinError(f"triangle from unknown mesh id {oid}")
            surfaces.setdefault(patch, []).append([int(i) for i in tri[t]])
    missing = (set(part_paths) | set(face_roles.values())) - set(surfaces)
    if missing:
        raise TwinError(f"patches with no faces after the boolean: {sorted(missing)}")
    return pos.tolist(), surfaces


def _normal(points: list[list[float]], tri: list[int]) -> tuple[float, float, float]:
    a, b, c = (points[i] for i in tri)
    u = (b[0] - a[0], b[1] - a[1], b[2] - a[2])
    v = (c[0] - a[0], c[1] - a[1], c[2] - a[2])
    n = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
    mag = math.sqrt(n[0] * n[0] + n[1] * n[1] + n[2] * n[2])
    return (n[0] / mag, n[1] / mag, n[2] / mag) if mag > 0 else (0.0, 0.0, 0.0)


def feature_edges(points: list[list[float]], tris: list[list[int]], angle_deg: float) -> list[tuple[int, int]]:
    """Edges whose two triangles' normals differ by more than ``angle_deg``.

    The rule of cfMesh's ``surfaceFeatureEdges -angle``, computed here in double
    precision on the consistently oriented boolean result.
    """
    cos_lim = math.cos(math.radians(angle_deg))
    normals = [_normal(points, t) for t in tris]
    by_edge: dict[tuple[int, int], list[int]] = {}
    for k, (i, j, m) in enumerate(tris):
        for a, b in ((i, j), (j, m), (m, i)):
            by_edge.setdefault((min(a, b), max(a, b)), []).append(k)
    edges = []
    for edge, faces in sorted(by_edge.items()):
        if len(faces) != 2:
            raise TwinError(f"surface edge {edge} is used by {len(faces)} triangles (not closed)")
        n1, n2 = normals[faces[0]], normals[faces[1]]
        if n1[0] * n2[0] + n1[1] * n2[1] + n1[2] * n2[2] < cos_lim:
            edges.append(edge)
    return edges


def write_fms(path: Path, points: list[list[float]], surfaces: dict[str, list[list[int]]], angle_deg: float) -> int:
    """Write cfMesh's native surface file (.fms) in full double precision.

    ``surfaceFeatureEdges`` would write the same file but with OpenFOAM's 6-digit
    ASCII precision, which collapses the nearly flat triangles a boolean leaves where
    an aerofoil section meets a plane (heights down to ~1e-9 m on the Tyrrell
    symmetry plane) and makes ``checkSurfaceMesh`` report false self-intersections.
    Layout: patches, points, triangles ``((a b c) patch)``, feature edges, then empty
    point, facet and edge subsets. Returns the number of feature edges.
    """
    names = sorted(surfaces)
    tris = [t for name in names for t in surfaces[name]]
    regions = [r for r, name in enumerate(names) for _t in surfaces[name]]
    edges = feature_edges(points, tris, angle_deg)
    with open(path, "w", encoding="ascii", newline="\n") as fh:
        fh.write(f"{len(names)}\n(\n")
        for name in names:
            fh.write(f"{name} empty\n")
        fh.write(f")\n\n{len(points)}\n(\n")
        for x, y, z in points:
            fh.write(f"({x!r} {y!r} {z!r})\n")
        fh.write(f")\n\n{len(tris)}\n(\n")
        for (i, j, k), r in zip(tris, regions):
            fh.write(f"(({i} {j} {k}) {r})\n")
        fh.write(f")\n\n{len(edges)}\n(\n")
        for a, b in edges:
            fh.write(f"({a} {b})\n")
        fh.write(")\n\n0()\n0()\n0()\n")
    return len(edges)


# --------------------------------------------------------------------------- job script


def add_wall_cells_step(script: str) -> str:
    """Insert the wall-cell measurement after the mesh is renumbered (control and twin)."""
    if script.count(RENUMBER_LINE) != 1:
        raise TwinError("run.sh: renumberMesh line not found exactly once")
    return script.replace(RENUMBER_LINE, RENUMBER_LINE + "\n\n" + WALL_CELLS_CMD, 1)


def cfmesh_mesh_section(angle: float) -> str:
    return f"""{MESH_MARK.replace("MESH ", "MESH (cfMesh twin) ")}
# cartesianMesh is OpenMP-parallel in one process; it uses every core of the allocation.
export OMP_NUM_THREADS=${{SLURM_NTASKS:-1}}

echo ">>> Running surfaceFeatureExtract (edge files for edgeMeshRefinement)"
surfaceFeatureExtract > log.surfaceFeatureExtract 2>&1

echo ">>> Checking the cfMesh surface (feature angle {_fmt(angle)} deg, written by cfmesh_twin.py)"
checkSurfaceMesh constant/triSurface/{DOMAIN_FMS} > log.checkSurfaceMesh 2>&1 || true

echo ">>> Running cartesianMesh ($OMP_NUM_THREADS OpenMP threads)"
cartesianMesh > log.cartesianMesh 2>&1

echo ">>> Checking mesh"
checkMesh -allGeometry -allTopology -noFunctionObjects > log.checkMesh 2>&1
if grep -qs "Zero or negative cell volume" log.checkMesh; then
    echo "ERROR: checkMesh found zero- or negative-volume cells - stopping before the solver (see log.checkMesh)." >&2
    exit 1
fi

echo ">>> Renumbering mesh"
{RENUMBER_LINE}

{WALL_CELLS_CMD}
"""


def twin_run_script(control_script: str, angle: float) -> str:
    """Replace the control's MESH section (snappy) with the cfMesh one."""
    start = control_script.find(MESH_MARK)
    stop = control_script.find(SOLVE_MARK)
    if start < 0 or stop < 0 or stop < start:
        raise TwinError("run.sh: MESH/SOLVE markers not found")
    return control_script[:start] + cfmesh_mesh_section(angle) + control_script[stop:]


def hybrid_mesh_prelude(angle: float) -> str:
    """The hybrid's MESH steps up to the snappy layering pass (cfMesh volume mesh, then decompose)."""
    return f"""{MESH_MARK.replace("MESH ", "MESH (hybrid: cfMesh volume, snappy layers) ")}
echo ">>> Running surfaceFeatureExtract (edge files for edgeMeshRefinement)"
surfaceFeatureExtract > log.surfaceFeatureExtract 2>&1

echo ">>> Checking the cfMesh surface (feature angle {_fmt(angle)} deg, written by cfmesh_twin.py)"
checkSurfaceMesh constant/triSurface/{DOMAIN_FMS} > log.checkSurfaceMesh 2>&1 || true

# cartesianMesh is OpenMP-parallel in one process. The thread count is set for this command
# only, so the MPI steps after it run with the job's default.
echo ">>> Running cartesianMesh without boundaryLayers (${{SLURM_NTASKS:-1}} OpenMP threads)"
OMP_NUM_THREADS=${{SLURM_NTASKS:-1}} cartesianMesh > log.cartesianMesh 2>&1

if [ ! -f {LAYERING_DICT} ]; then
    echo "ERROR: {LAYERING_DICT} is missing - the hybrid would have no layers. Stopping." >&2
    exit 1
fi

echo ">>> Decomposing the cfMesh mesh for the snappy layering pass"
decomposePar > log.decomposePar 2>&1"""


def hybrid_run_script(control_script: str, angle: float) -> str:
    """Replace the control's MESH steps up to and including snappy pass 1 with the cfMesh prelude.

    Everything after pass 1 is the control's own text, unchanged: the layering pass on
    ``snappyHexMeshDict_layering``, parallel checkMesh, the nSurfaceLayers copy and
    layer_summary.py, the invalid-cell guard, reconstructParMesh and renumberMesh.
    """
    start = control_script.find(MESH_MARK)
    stop = control_script.find(SOLVE_MARK)
    if start < 0 or stop < 0 or stop < start:
        raise TwinError("run.sh: MESH/SOLVE markers not found")
    if control_script.count(SNAPPY_PASS1_LINE) != 1:
        raise TwinError("run.sh: snappyHexMesh pass 1 line not found exactly once")
    pass1_end = control_script.index(SNAPPY_PASS1_LINE) + len(SNAPPY_PASS1_LINE)
    if not start < pass1_end < stop:
        raise TwinError("run.sh: snappyHexMesh pass 1 is not inside the MESH section")
    if f"-dict {LAYERING_DICT}" not in control_script[pass1_end:stop]:
        raise TwinError("run.sh: the layering pass does not follow snappyHexMesh pass 1")
    return control_script[:start] + hybrid_mesh_prelude(angle) + control_script[pass1_end:]


# --------------------------------------------------------------------------- generation


def _git_state() -> dict[str, Any]:
    def run(*args: str) -> str:
        return subprocess.run(["git", *args], cwd=REPO_ROOT, capture_output=True, text=True).stdout.strip()

    try:
        return {"commit": run("rev-parse", "HEAD"), "dirty": bool(run("status", "--porcelain"))}
    except OSError:
        return {"commit": None, "dirty": None}


def write_lf(path: Path, text: str) -> None:
    """Write UTF-8 text with LF line ends (job scripts run on Linux).

    ``Path.write_text(newline=...)`` is Python 3.10+; the project supports 3.9.
    """
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def _write_targets(case: Path, cfg: dict[str, Any]) -> None:
    targets = {patch: spec["first"] for patch, spec in layer_specs(cfg).items()}
    (case / TARGETS_FILE).write_text(json.dumps(targets, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def prepare_control(case: Path) -> None:
    """Add the wall-cell measurement to a RapidFOAM-generated case (snappy control)."""
    cfg = json.loads((case / "case_config.json").read_text(encoding="utf-8"))
    shutil.copy2(HERE / "wall_cells.py", case / "wall_cells.py")
    _write_targets(case, cfg)
    run_sh = case / "run.sh"
    write_lf(run_sh, add_wall_cells_step(run_sh.read_text(encoding="utf-8")))


def convert_to_cfmesh(case: Path) -> dict[str, Any]:
    """Turn a RapidFOAM-generated case into its cfMesh twin, in place."""
    return _convert(case, "cfmesh")


def convert_to_hybrid(case: Path) -> dict[str, Any]:
    """Turn a RapidFOAM-generated case into its hybrid twin (cfMesh volume, snappy layers), in place."""
    return _convert(case, "hybrid")


def _convert(case: Path, variant: str) -> dict[str, Any]:
    hybrid = variant == "hybrid"
    cfg = json.loads((case / "case_config.json").read_text(encoding="utf-8"))
    check_supported(cfg)
    if hybrid and not (case / LAYERING_DICT).is_file():
        raise TwinError(f"hybrid needs the control's {LAYERING_DICT} (layers.two_pass on, layers requested)")
    tri_dir = case / "constant" / "triSurface"
    parts = {stem: tri_dir / f"{stem}.stl" for stem in cfg["stl_names"]}
    box = cfg["domain_box"]
    patch_types = blockmesh_patch_types((case / "system" / "blockMeshDict").read_text(encoding="utf-8"))
    roles = dict(cfg["domain_faces"])
    if set(roles.values()) - set(patch_types):
        raise TwinError("domain_faces names a patch missing from blockMeshDict")
    push = 1e-3 * float(cfg["mesh_params"]["base_cell_size"])
    points, surfaces = build_fluid_surface(parts, box["min"], box["max"], roles, push)
    angle = feature_angle(cfg)
    n_features = write_fms(tri_dir / DOMAIN_FMS, points, surfaces, angle)
    write_lf(case / "system" / "meshDict", build_mesh_dict(cfg, patch_types, layers=not hybrid))

    run_sh = case / "run.sh"
    control_script = run_sh.read_text(encoding="utf-8")
    if hybrid:
        script = add_wall_cells_step(hybrid_run_script(control_script, angle))
    else:
        script = twin_run_script(control_script, angle)
    write_lf(run_sh, script)
    shutil.copy2(HERE / "wall_cells.py", case / "wall_cells.py")
    _write_targets(case, cfg)
    # The snappy inputs and local run scripts would mesh a different case: remove them. The
    # hybrid keeps the layering dict (and the part STLs it names) for its layer pass.
    remove = ["system/snappyHexMeshDict", "system/blockMeshDict", "Allrun", "Allrun.parallel"]
    if not hybrid:
        remove.append(LAYERING_DICT)
    for name in remove:
        (case / name).unlink(missing_ok=True)
    return {
        "variant": variant,
        "patches": {name: len(tris) for name, tris in sorted(surfaces.items())},
        "feature_angle_deg": angle,
        "feature_edges": n_features,
        "boundary_push_m": push,
    }


def generate(
    benchmark: str, *, stage: str, fidelity: str, cases_dir: Path, variant: str = "cfmesh"
) -> tuple[Path, Path]:
    """Generate the snappy control and the cfMesh (or hybrid) twin for one benchmark."""
    if variant not in VARIANTS:
        raise TwinError(f"unknown variant {variant!r}")
    control_name, twin_name = case_names(benchmark, stage, fidelity, variant)
    made = []
    for name in (control_name, twin_name):
        case = cases_dir / name
        if case.exists():
            raise TwinError(f"{case} exists; remove it first")
        generate_benchmark_case(
            benchmark,
            case_dir=case,
            fidelity=fidelity,
            config_overrides=[STAGE_OVERRIDES[stage], {"case_name": name}],
        )
        made.append(case)
    control, twin = made
    prepare_control(control)
    info = _convert(twin, variant)
    provenance = {
        "benchmark": benchmark,
        "stage": stage,
        "fidelity": fidelity,
        "control": control_name,
        "twin": twin_name,
        "generated": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "git": _git_state(),
        **info,
    }
    for case in made:
        (case / PROVENANCE_FILE).write_text(json.dumps(provenance, indent=2) + "\n", encoding="utf-8")
    return control, twin


# --------------------------------------------------------------------------- evaluation

_MESH_LOGS = {
    "snappy": ("log.surfaceFeatureExtract", "log.blockMesh", "log.decomposePar", "log.snappyHexMesh",
               "log.snappyHexMesh.layering", "log.reconstructParMesh"),
    "cfmesh": ("log.surfaceFeatureExtract", "log.cartesianMesh"),
    "hybrid": ("log.surfaceFeatureExtract", "log.cartesianMesh", "log.decomposePar", "log.snappyHexMesh.layering",
               "log.reconstructParMesh"),
}


def mesher_of(case: Path) -> str:
    """Which mesh step a case ran: snappy (control), cfmesh (twin) or hybrid."""
    if not (case / "system" / "meshDict").is_file():
        return "snappy"
    return "hybrid" if (case / LAYERING_DICT).is_file() else "cfmesh"


def _log_seconds(log: Path) -> float | None:
    """Wall-clock seconds an OpenFOAM utility reports in its log, or None.

    snappyHexMesh ends with 'Finished meshing in = N s.' and writes no ClockTime lines; other
    utilities (cartesianMesh, surfaceFeatureExtract) report 'ClockTime = N s'. Logs with neither
    (blockMesh, decomposePar) count as nothing.
    """
    if not log.is_file():
        return None
    text = log.read_text(encoding="utf-8", errors="replace")
    found = re.findall(r"Finished meshing in\s*=\s*([\d.]+)\s*s", text)
    if not found:
        found = re.findall(r"ClockTime\s*=\s*([\d.]+)\s*s", text)
    return float(found[-1]) if found else None


def check_mesh_complete(case: Path) -> bool:
    """True if log.checkMesh reached its closing 'End' line (a killed run leaves a cut-off log).

    A parallel run prints 'Finalising parallel run' after it, so 'End' need not be the last line.
    """
    log = case / "log.checkMesh"
    if not log.is_file():
        return False
    return any(ln.strip() == "End" for ln in log.read_text(encoding="utf-8", errors="replace").splitlines())


def part_patches(case: Path) -> list[str]:
    """Patch names of the case's parts: the STL stems listed in its case_config.json."""
    from rapidfoam.core.caseconfig import read_case_config, stl_files

    return [Path(name).stem for name in stl_files(read_case_config(case_dir=case))]


def parts_near_target(
    wall: dict[str, Any] | None, parts: list[str], key: str = "near_target_area_fraction"
) -> float | None:
    """A wall_cells area fraction (``key``), area-weighted over the part walls only (not ground)."""
    if not wall:
        return None
    rows = [e for name, e in wall.get("patches", {}).items() if name in parts and key in e]
    area = sum(e["area_m2"] for e in rows)
    if area <= 0:
        return None
    return sum(e[key] * e["area_m2"] for e in rows) / area


def _ntasks(case: Path) -> int | None:
    run_sh = case / "run.sh"
    m = re.search(r"#SBATCH --ntasks=(\d+)", run_sh.read_text(encoding="utf-8")) if run_sh.is_file() else None
    return int(m.group(1)) if m else None


def evaluate_one(case: Path) -> dict[str, Any]:
    from rapidfoam.postproc.summary import evaluate_case

    mesher = mesher_of(case)
    summary = evaluate_case(case)
    mesh = summary.get("mesh") or {}
    times = [_log_seconds(case / name) for name in _MESH_LOGS[mesher]]
    seconds = sum(t for t in times if t is not None) if any(t is not None for t in times) else None
    cores = _ntasks(case)
    wall_json = case / "meshDiagnostics" / "wall_cells.json"
    wall = json.loads(wall_json.read_text(encoding="utf-8")) if wall_json.is_file() else None
    parts = part_patches(case)
    near = parts_near_target(wall, parts)
    in_band = parts_near_target(wall, parts, "in_band_area_fraction")
    stats = mesh.get("stats") or {}
    return {
        "case": case.name,
        "mesher": mesher,
        "mesh_available": mesh.get("available"),
        "check_mesh_complete": check_mesh_complete(case),
        "verdict": mesh.get("verdict"),
        "fatal_issues": mesh.get("fatal_issues"),
        "cells": stats.get("cells"),
        "max_non_ortho": stats.get("max_non_ortho"),
        "max_skewness": stats.get("max_skewness"),
        "mesh_wall_s": seconds,
        "mesh_core_h": (seconds * cores / 3600.0) if seconds is not None and cores else None,
        "near_target_area_fraction": near,
        "in_band_area_fraction": in_band,
        "wall_cells": wall,
        "status": summary.get("status"),
        "usable": summary.get("usable"),
    }


def stage1_decision(control: dict[str, Any], twin: dict[str, Any]) -> dict[str, Any]:
    """Apply the pre-registered Stage 1 rule (README.md) to one control/twin pair."""
    checks: dict[str, bool | None] = {}
    if not twin["mesh_available"]:
        checks["twin_meshed_without_fatal_issue"] = False
    elif not twin.get("check_mesh_complete"):
        checks["twin_meshed_without_fatal_issue"] = None  # checkMesh never finished: a missing value
    else:
        checks["twin_meshed_without_fatal_issue"] = not twin["fatal_issues"]
    if control["cells"] and twin["cells"]:
        ratio = twin["cells"] / control["cells"]
        checks["cells_within_0.5_to_2x"] = 0.5 <= ratio <= 2.0
    else:
        checks["cells_within_0.5_to_2x"] = None
    c_near, t_near = control["near_target_area_fraction"], twin["near_target_area_fraction"]
    checks["near_target_area_at_least_control"] = None if c_near is None or t_near is None else t_near >= c_near
    go = all(v is True for v in checks.values())
    return {"checks": checks, "go_to_stage2": go}


# Best first; mirrors rapidfoam.postproc.checkmesh._VERDICT_ORDER (a test keeps them equal).
VERDICT_ORDER = ("good", "usable", "marginal", "bad")
_EPS = 1e-9


def _any_of(*arms: bool | None) -> bool | None:
    """OR over rule arms: True if any arm holds, else None if any is missing, else False."""
    if any(a is True for a in arms):
        return True
    return None if any(a is None for a in arms) else False


def hybrid_stage1_decision(control: dict[str, Any], twin: dict[str, Any]) -> dict[str, Any]:
    """Apply the hybrid's Stage 1 rule (HYBRID.md, fixed 2026-12-13) to one control/hybrid pair."""
    base = stage1_decision(control, twin)["checks"]
    checks: dict[str, bool | None] = {
        "twin_meshed_without_fatal_issue": base["twin_meshed_without_fatal_issue"],
        "cells_within_0.5_to_2x": base["cells_within_0.5_to_2x"],
    }
    c_v, t_v = control.get("verdict"), twin.get("verdict")
    if c_v in VERDICT_ORDER and t_v in VERDICT_ORDER:
        checks["verdict_no_worse"] = VERDICT_ORDER.index(t_v) <= VERDICT_ORDER.index(c_v)
    else:
        checks["verdict_no_worse"] = None
    c_in, t_in = control.get("in_band_area_fraction"), twin.get("in_band_area_fraction")
    have_in = c_in is not None and t_in is not None
    checks["in_band_at_most_2_points_below"] = (t_in >= c_in - 0.02 - _EPS) if have_in else None
    c_h, t_h = control.get("mesh_core_h"), twin.get("mesh_core_h")
    checks["gain_in_band_plus_5_or_half_mesh_core_h"] = _any_of(
        (t_in >= c_in + 0.05 - _EPS) if have_in else None,
        (t_h <= 0.5 * c_h + _EPS) if c_h and t_h is not None else None,
    )
    go = all(v is True for v in checks.values())
    return {"rule": "hybrid stage 1 (HYBRID.md)", "checks": checks, "go_to_stage2": go}


def _scored_errors(report: dict[str, Any]) -> dict[str, float | None]:
    """{quantity: |error %|} for every quantity the benchmark scores (it has a tolerance)."""
    out: dict[str, float | None] = {}
    for q in ("cd", "cl"):
        if report.get(f"{q}_tolerance_pct") is not None:
            err = report.get(f"{q}_error_pct")
            out[q] = abs(float(err)) if err is not None else None
    return out


def hybrid_stage2_decision(
    control: dict[str, Any],
    twin: dict[str, Any],
    *,
    primary: str,
    control_core_h: float | None,
    twin_core_h: float | None,
) -> dict[str, Any]:
    """Apply the hybrid's Stage 2 rule (HYBRID.md) to two ``run_benchmark.py evaluate --json`` reports.

    Core-hours are the whole job (Elapsed x AllocCPUS from sacct); the reports do not carry them.
    """
    c_err, t_err = _scored_errors(control), _scored_errors(twin)
    if primary not in c_err:
        raise TwinError(f"primary quantity {primary!r} is not scored by this benchmark ({sorted(c_err)})")
    usable = twin.get("usable")
    checks: dict[str, bool | None] = {"twin_usable": usable if isinstance(usable, bool) else None}
    for q, c in c_err.items():
        t = t_err.get(q)
        checks[f"{q}_error_at_most_1_point_above"] = None if c is None or t is None else t <= c + 1.0 + _EPS
    c_p, t_p = c_err[primary], t_err.get(primary)
    checks[f"gain_{primary}_error_1_point_lower_or_0.8x_core_h"] = _any_of(
        None if c_p is None or t_p is None else t_p <= c_p - 1.0 + _EPS,
        (twin_core_h <= 0.8 * control_core_h + _EPS) if control_core_h and twin_core_h is not None else None,
    )
    better = all(v is True for v in checks.values())
    return {
        "rule": "hybrid stage 2 (HYBRID.md)",
        "primary": primary,
        "errors_pct": {"control": c_err, "twin": t_err},
        "core_hours": {"control": control_core_h, "twin": twin_core_h},
        "checks": checks,
        "better": better,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    gen = sub.add_parser("generate", help="write the snappy control and the cfMesh twin")
    gen.add_argument("benchmarks", nargs="+")
    gen.add_argument("--stage", choices=sorted(STAGE_OVERRIDES), default="mesh")
    gen.add_argument("--fidelity", choices=["fast", "standard", "fine"], default="standard")
    gen.add_argument("--cases-dir", type=Path, default=REPO_ROOT / "cases")
    gen.add_argument("--variant", choices=VARIANTS, default="cfmesh",
                     help="cfmesh: cfMesh does everything (README.md); "
                          "hybrid: cfMesh volume + snappy layers (HYBRID.md)")
    ev = sub.add_parser("evaluate", help="compare a control and its twin (Stage 1 rule chosen by the twin's mesher)")
    ev.add_argument("control", type=Path)
    ev.add_argument("twin", type=Path)
    ev.add_argument("--out", type=Path, default=None, help="also write the report as JSON here")
    d2 = sub.add_parser("decide2", help="hybrid Stage 2 rule on two `run_benchmark.py evaluate --json` reports")
    d2.add_argument("control", type=Path)
    d2.add_argument("twin", type=Path)
    d2.add_argument("--primary", choices=["cd", "cl"], required=True, help="primary scored quantity (Tyrrell: cl)")
    d2.add_argument("--core-hours", type=float, nargs=2, metavar=("CONTROL", "TWIN"), default=(None, None),
                    help="whole-job core-hours from sacct (Elapsed x AllocCPUS); missing counts as a fail")
    d2.add_argument("--out", type=Path, default=None, help="also write the report as JSON here")
    args = parser.parse_args(argv)

    if args.cmd == "generate":
        for bench in args.benchmarks:
            control, twin = generate(bench, stage=args.stage, fidelity=args.fidelity, cases_dir=args.cases_dir,
                                     variant=args.variant)
            print(f"{bench}: {control}\n{' ' * len(bench)}  {twin}")
        return 0

    if args.cmd == "decide2":
        report = hybrid_stage2_decision(
            json.loads(args.control.read_text(encoding="utf-8")),
            json.loads(args.twin.read_text(encoding="utf-8")),
            primary=args.primary,
            control_core_h=args.core_hours[0],
            twin_core_h=args.core_hours[1],
        )
        text = json.dumps(report, indent=2)
        if args.out:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(text + "\n", encoding="utf-8")
        print(text)
        return 0

    pair = {"control": evaluate_one(args.control), "twin": evaluate_one(args.twin)}
    decide = hybrid_stage1_decision if pair["twin"]["mesher"] == "hybrid" else stage1_decision
    pair["decision"] = decide(pair["control"], pair["twin"])
    text = json.dumps(pair, indent=2, default=str)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
