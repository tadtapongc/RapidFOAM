"""cfMesh experiment (benchmarks/cfmesh): twin-case generation and the wall-cell metric.

No OpenFOAM or cfMesh is run. The fluid-surface boolean needs the optional
manifold3d package and is skipped without it.
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import struct
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))
sys.path.insert(0, str(REPO_ROOT))

from benchmarks.cfmesh import cfmesh_twin as twin  # noqa: E402
from benchmarks.cfmesh import wall_cells  # noqa: E402
from benchmarks.run_benchmark import generate_benchmark_case  # noqa: E402
from rapidfoam.geometry.stl import write_stl  # noqa: E402

HAS_MANIFOLD = importlib.util.find_spec("manifold3d") is not None

# ----------------------------------------------------------------- tiny polyMesh writer

# A column of three hex cells on a unit square, wall at y = 0 ("body") and y = 0.7 ("lid").
_LEVELS = (0.0, 0.1, 0.3, 0.7)


def _pid(ix, iy, iz):
    return iy * 4 + ix * 2 + iz


def _column_mesh():
    points = [(float(ix), _LEVELS[iy], float(iz)) for iy in range(4) for ix in (0, 1) for iz in (0, 1)]

    def ring(lev):
        return [_pid(0, lev, 0), _pid(1, lev, 0), _pid(1, lev, 1), _pid(0, lev, 1)]

    # ring() winds to a -y normal. OpenFOAM orders internal faces owner -> neighbour (+y here)
    # and boundary faces out of the domain, so only the body face keeps ring()'s order.
    faces, owner, neighbour = [], [], []
    for lev in (1, 2):  # internal faces, owner below
        faces.append(list(reversed(ring(lev))))
        owner.append(lev - 1)
        neighbour.append(lev)
    faces.append(ring(0))  # body (wall) at y = 0, normal -y
    owner.append(0)
    faces.append(list(reversed(ring(3))))  # lid (wall) at y = 0.7, normal +y
    owner.append(2)
    for c in range(3):  # four sides per cell
        lo, hi = c, c + 1
        faces.append([_pid(0, lo, 0), _pid(0, lo, 1), _pid(0, hi, 1), _pid(0, hi, 0)])
        faces.append([_pid(1, lo, 0), _pid(1, hi, 0), _pid(1, hi, 1), _pid(1, lo, 1)])
        faces.append([_pid(0, lo, 0), _pid(0, hi, 0), _pid(1, hi, 0), _pid(1, lo, 0)])
        faces.append([_pid(0, lo, 1), _pid(1, lo, 1), _pid(1, hi, 1), _pid(0, hi, 1)])
        owner += [c] * 4
    boundary = [("body", "wall", 1, 2), ("lid", "wall", 1, 3), ("sides", "patch", 12, 4)]
    return points, faces, owner, neighbour, boundary


def _header(cls, fmt):
    return (
        f'FoamFile\n{{\n    version 2.0;\n    format {fmt};\n    arch "LSB;label=32;scalar=64";\n'
        f"    class {cls};\n    location \"constant/polyMesh\";\n    object x;\n}}\n// * * //\n\n"
    ).encode()


def _write_mesh(case: Path, binary: bool) -> None:
    points, faces, owner, neighbour, boundary = _column_mesh()
    mesh = case / "constant" / "polyMesh"
    mesh.mkdir(parents=True)
    fmt = "binary" if binary else "ascii"

    def labels(values):
        if binary:
            return f"{len(values)}\n(".encode() + struct.pack(f"<{len(values)}i", *values) + b")\n"
        return f"{len(values)}\n(\n".encode() + "\n".join(map(str, values)).encode() + b"\n)\n"

    if binary:
        flat = [c for p in points for c in p]
        body = f"{len(points)}\n(".encode() + struct.pack(f"<{len(flat)}d", *flat) + b")\n"
    else:
        body = f"{len(points)}\n(\n".encode() + "".join(f"({x} {y} {z})\n" for x, y, z in points).encode() + b")\n"
    (mesh / "points").write_bytes(_header("vectorField", fmt) + body)

    if binary:
        offsets = [0]
        for f in faces:
            offsets.append(offsets[-1] + len(f))
        data = labels(offsets) + labels([v for f in faces for v in f])
        (mesh / "faces").write_bytes(_header("faceCompactList", fmt) + data)
    else:
        text = f"{len(faces)}\n(\n" + "".join(f"{len(f)}({' '.join(map(str, f))})\n" for f in faces) + ")\n"
        (mesh / "faces").write_bytes(_header("faceList", fmt) + text.encode())
    (mesh / "owner").write_bytes(_header("labelList", fmt) + labels(owner))
    (mesh / "neighbour").write_bytes(_header("labelList", fmt) + labels(neighbour))
    entries = "".join(
        f"    {n}\n    {{\n        type {t};\n        nFaces {nf};\n        startFace {sf};\n    }}\n"
        for n, t, nf, sf in boundary
    )
    (mesh / "boundary").write_bytes(_header("polyBoundaryMesh", "ascii") + f"3\n(\n{entries})\n".encode())


class WallCellsTests(unittest.TestCase):
    def _check(self, binary):
        with tempfile.TemporaryDirectory() as tmp:
            case = Path(tmp)
            _write_mesh(case, binary)
            heights = wall_cells.wall_cell_heights(str(case))
        self.assertEqual(sorted(heights), ["body", "lid"])  # only wall patches
        (h_body, a_body), = heights["body"]
        (h_lid, _a), = heights["lid"]
        self.assertAlmostEqual(h_body, 0.1, places=9)
        self.assertAlmostEqual(h_lid, 0.4, places=9)
        self.assertAlmostEqual(a_body, 1.0, places=9)

    def test_ascii_mesh(self):
        self._check(binary=False)

    def test_binary_mesh(self):
        self._check(binary=True)

    def test_summary_against_targets(self):
        heights = {"body": [(0.1, 3.0), (0.5, 1.0)], "lid": [(0.4, 1.0)]}
        out = wall_cells.summarise(heights, {"body": 0.1})
        self.assertAlmostEqual(out["body"]["near_target_area_fraction"], 0.75)
        self.assertAlmostEqual(out["body"]["in_band_area_fraction"], 0.75)
        thin = wall_cells.summarise({"body": [(0.02, 1.0), (0.1, 1.0)]}, {"body": 0.1})["body"]
        self.assertAlmostEqual(thin["near_target_area_fraction"], 1.0)  # one-sided: too thin still counts
        self.assertAlmostEqual(thin["in_band_area_fraction"], 0.5)  # two-sided: it does not
        self.assertAlmostEqual(out["body"]["h_p50_m"], 0.1)
        self.assertNotIn("near_target_area_fraction", out["lid"])

    def test_main_writes_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            case = Path(tmp)
            _write_mesh(case, binary=True)
            (case / "targets.json").write_text(json.dumps({"body": 0.1, "lid": 0.1}))
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(wall_cells.main(["wall_cells.py", str(case), str(case / "targets.json")]), 0)
            report = json.loads((case / "meshDiagnostics" / "wall_cells.json").read_text())
        self.assertEqual(report["patches"]["body"]["near_target_area_fraction"], 1.0)
        self.assertEqual(report["patches"]["lid"]["near_target_area_fraction"], 0.0)


# ----------------------------------------------------------------- meshDict and scripts


def _cfg(**layers):
    return {
        "stl_names": ["body", "post"],
        "domain_faces": {"-x": "symmetry", "+x": "farField", "-y": "ground", "+y": "farField",
                         "-z": "outlet", "+z": "inlet"},
        "feature_extract": {"includedAngle": 150},
        "mesh_params": {
            "base_cell_size": 0.04,
            "surface_level": [4, 5],
            "edge_level": 6,
            "distance_levels": [[0.01, 4], [0.032, 3]],
            "refinement_regions": [{"name": "nearWakeBox", "min": [0, 0, -1], "max": [0.5, 0.4, 0], "level": 3}],
            "layer_overrides": {"post": 0},
        },
        "layers": {"n_layers": 8, "expansion_ratio": 1.1, "relativeSizes": False,
                   "first_layer_thickness": 5e-4, **layers},
    }


PATCH_TYPES = {"symmetry": "symmetry", "farField": "patch", "ground": "wall", "outlet": "patch", "inlet": "patch"}


class MeshDictTests(unittest.TestCase):
    def test_translation(self):
        text = twin.build_mesh_dict(_cfg(), PATCH_TYPES)
        self.assertIn("maxCellSize 0.04;", text)
        self.assertIn("cellSize 0.00375;", text)  # surface level 4: 1.5 x 0.0025
        self.assertIn('edgeFile "constant/triSurface/body.eMesh";', text)
        self.assertIn("cellSize 0.0009375;", text)  # edge level 6: 1.5 x 0.000625
        self.assertIn("body_shell1", text)
        self.assertIn("refinementThickness 0.032;", text)
        self.assertIn("centre (0.25 0.2 -0.5);", text)
        self.assertIn("lengthZ 1;", text)
        self.assertIn("maxFirstLayerThickness 0.0005;", text)
        self.assertNotIn("minCellSize", text)
        layers = text[text.index("patchBoundaryLayers"):text.index("optimiseLayer")]
        self.assertIn("body", layers)
        self.assertNotIn("post", layers)  # n_layers 0 override
        self.assertNotIn("ground", layers)  # ground layers off
        rename = text[text.index("renameBoundary"):]
        self.assertIn("newName symmetry;\n            type symmetry;", rename)
        self.assertIn("newName post;\n            type wall;", rename)

    def test_cell_sizes_land_on_snappy_levels(self):
        # Regression: exact level sizes (base / 2^L) made cfMesh's object, surface-shell and edge
        # refinements one level finer than snappy (Tyrrell twin: 18 M cells before layers).
        # Both of cfMesh's cellSize -> level rules (plugins/cfmesh, v2606) are replayed here.
        def additive_rule(max_size, cs):  # objectRefinement, surface/edge mesh refinement
            level, s = 0, max_size
            while cs <= s * (1 + 1e-15):
                level, s = level + 1, s / 2
            return level

        def local_rule(max_size, cs):  # localRefinement
            level = 0
            while max_size / 2 ** level > cs:
                level += 1
            return level

        self.assertEqual(additive_rule(0.04, twin.cell_size(0.04, 3)), 4)  # the old bug
        for base in (0.04, 0.0348):
            for level in range(10):
                cs = twin.cfmesh_cell_size(base, level)
                self.assertEqual(additive_rule(base, cs), level, (base, level))
                self.assertEqual(local_rule(base, cs), level, (base, level))
        text = twin.build_mesh_dict(_cfg(), PATCH_TYPES)
        box = text[text.index("nearWakeBox"):]
        self.assertIn("cellSize 0.0075;", box)  # level 3 of 0.04: 5 mm cells, not 2.5 mm

    def test_ground_layers(self):
        specs = twin.layer_specs(_cfg(ground_layers=True, ground_n_layers=4))
        self.assertEqual(specs["ground"]["n"], 4)

    def test_relative_layers_refused(self):
        with self.assertRaises(twin.TwinError):
            twin.layer_specs(_cfg(relativeSizes=True))

    def test_unsupported_features(self):
        twin.check_supported(_cfg())
        for extra in ({"wheels": {"parts": ["w"]}}, {"flow": {"belt": {"min": [0, 0, 0]}}}):
            with self.assertRaises(twin.TwinError):
                twin.check_supported({**_cfg(), **extra})

    def test_feature_angle(self):
        self.assertEqual(twin.feature_angle(_cfg()), 30.0)

    def test_hybrid_mesh_dict_has_no_layers(self):
        full = twin.build_mesh_dict(_cfg(), PATCH_TYPES)
        bare = twin.build_mesh_dict(_cfg(), PATCH_TYPES, layers=False)
        self.assertNotIn("boundaryLayers", bare)
        self.assertNotIn("maxFirstLayerThickness", bare)
        # Everything else is the same translation: refinement and patch renaming unchanged.
        cut = full.index("boundaryLayers")
        self.assertEqual(bare[:cut], full[:cut])
        self.assertEqual(bare[bare.index("renameBoundary"):], full[full.index("renameBoundary"):])

    def test_case_names_per_variant(self):
        self.assertEqual(twin.case_names("ahmed_25deg", "mesh", "standard"),
                         ("cfm_mesh_ahmed_25deg_snappy_standard", "cfm_mesh_ahmed_25deg_cfmesh_standard"))
        # The hybrid's fresh controls must not reuse the cfMesh study's control names.
        self.assertEqual(twin.case_names("ahmed_25deg", "mesh", "standard", "hybrid"),
                         ("hyb_mesh_ahmed_25deg_snappy_standard", "hyb_mesh_ahmed_25deg_hybrid_standard"))


class RunScriptTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        case = Path(cls._tmp.name) / "c"
        with contextlib.redirect_stdout(io.StringIO()):
            generate_benchmark_case("ahmed_25deg", case_dir=case)
        cls.script = (case / "run.sh").read_text(encoding="utf-8")

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_twin_replaces_only_the_mesh_section(self):
        out = twin.twin_run_script(self.script, 30.0)
        self.assertNotIn("snappyHexMesh", out)
        self.assertNotIn("blockMesh", out)
        self.assertIn("cartesianMesh > log.cartesianMesh", out)
        self.assertIn("export OMP_NUM_THREADS", out)
        self.assertIn("python3 ./wall_cells.py", out)
        self.assertIn("Zero or negative cell volume", out)  # invalid-cell guard kept
        solve = self.script[self.script.index(twin.SOLVE_MARK):]
        self.assertTrue(out.endswith(solve))
        head = self.script[:self.script.index(twin.MESH_MARK)]
        self.assertTrue(out.startswith(head))

    def test_hybrid_replaces_only_the_volume_mesh_steps(self):
        out = twin.hybrid_run_script(self.script, 30.0)
        mesh = out[out.index("# ======================== MESH (hybrid"):out.index(twin.SOLVE_MARK)]
        self.assertNotIn("blockMesh", mesh)
        self.assertNotIn(twin.SNAPPY_PASS1_LINE, mesh)  # no castellate/snap pass
        self.assertIn("OMP_NUM_THREADS=${SLURM_NTASKS:-1} cartesianMesh > log.cartesianMesh", mesh)
        self.assertNotIn("export OMP_NUM_THREADS", out)  # threads scoped to cartesianMesh only
        self.assertEqual(mesh.count(f"-dict {twin.LAYERING_DICT}"), 1)
        self.assertLess(mesh.index("cartesianMesh >"), mesh.index("decomposePar >"))
        self.assertLess(mesh.index("decomposePar >"), mesh.index(f"-dict {twin.LAYERING_DICT}"))
        # The control's text after pass 1 is kept byte for byte, through to the end of the script.
        tail = self.script[self.script.index(twin.SNAPPY_PASS1_LINE) + len(twin.SNAPPY_PASS1_LINE):]
        self.assertTrue(out.endswith(tail))
        self.assertIn("layer_summary.py", tail)
        self.assertIn("Zero or negative cell volume", tail)
        self.assertIn("reconstructParMesh", tail)
        head = self.script[:self.script.index(twin.MESH_MARK)]
        self.assertTrue(out.startswith(head))

    def test_hybrid_refuses_a_script_without_the_layering_pass(self):
        broken = self.script.replace(f"-dict {twin.LAYERING_DICT}", "-dict system/other")
        with self.assertRaises(twin.TwinError):
            twin.hybrid_run_script(broken, 30.0)
        with self.assertRaises(twin.TwinError):
            twin.hybrid_run_script(self.script.replace(twin.SNAPPY_PASS1_LINE, "true"), 30.0)

    def test_control_gets_wall_cells_after_renumber(self):
        out = twin.add_wall_cells_step(self.script)
        self.assertEqual(out.count("wall_cells.py"), 1)
        self.assertLess(out.index(twin.RENUMBER_LINE), out.index("wall_cells.py"))
        self.assertLess(out.index("wall_cells.py"), out.index(twin.SOLVE_MARK))


class DecisionTests(unittest.TestCase):
    def _row(self, **kw):
        base = {"mesh_available": True, "check_mesh_complete": True, "fatal_issues": [], "cells": 1_000_000,
                "near_target_area_fraction": 0.5}
        return {**base, **kw}

    def test_go(self):
        d = twin.stage1_decision(self._row(), self._row(cells=1_500_000, near_target_area_fraction=0.9))
        self.assertTrue(d["go_to_stage2"])

    def test_each_rule_can_stop(self):
        for kw in ({"fatal_issues": ["extreme skewness"]}, {"cells": 2_500_000},
                   {"near_target_area_fraction": 0.4}, {"mesh_available": False}):
            self.assertFalse(twin.stage1_decision(self._row(), self._row(**kw))["go_to_stage2"], kw)

    def test_missing_metric_is_not_a_go(self):
        d = twin.stage1_decision(self._row(), self._row(near_target_area_fraction=None))
        self.assertIsNone(d["checks"]["near_target_area_at_least_control"])
        self.assertFalse(d["go_to_stage2"])


    def test_unfinished_checkmesh_is_missing_not_a_pass(self):
        # Regression: the Tyrrell twin's checkMesh was OOM-killed, the cut-off log parsed as
        # "good" and check 1 passed.
        d = twin.stage1_decision(self._row(), self._row(check_mesh_complete=False))
        self.assertIsNone(d["checks"]["twin_meshed_without_fatal_issue"])
        self.assertFalse(d["go_to_stage2"])


class HybridStage1Tests(unittest.TestCase):
    def _row(self, **kw):
        base = {"mesh_available": True, "check_mesh_complete": True, "fatal_issues": [], "cells": 1_000_000,
                "near_target_area_fraction": 0.9, "verdict": "marginal", "in_band_area_fraction": 0.80,
                "mesh_core_h": 10.0}
        return {**base, **kw}

    def test_verdict_order_matches_checkmesh(self):
        from rapidfoam.postproc import checkmesh

        self.assertEqual(list(twin.VERDICT_ORDER), list(checkmesh._VERDICT_ORDER))

    def test_go_on_layer_gain(self):
        d = twin.hybrid_stage1_decision(self._row(), self._row(in_band_area_fraction=0.85, mesh_core_h=9.0))
        self.assertTrue(d["go_to_stage2"], d)

    def test_go_on_mesh_time_with_layers_held(self):
        d = twin.hybrid_stage1_decision(self._row(), self._row(in_band_area_fraction=0.78, mesh_core_h=5.0))
        self.assertTrue(d["go_to_stage2"], d)  # 2 points below is allowed, half the core-hours is a gain

    def test_no_gain_is_no_go(self):
        d = twin.hybrid_stage1_decision(self._row(), self._row(in_band_area_fraction=0.84, mesh_core_h=6.0))
        self.assertFalse(d["checks"]["gain_in_band_plus_5_or_half_mesh_core_h"])
        self.assertFalse(d["go_to_stage2"])

    def test_each_rule_can_stop(self):
        gain = {"in_band_area_fraction": 0.9}
        for kw in ({"fatal_issues": ["x"]}, {"cells": 2_500_000}, {"verdict": "bad"},
                   {"in_band_area_fraction": 0.77, "mesh_core_h": 1.0}, {"check_mesh_complete": False}):
            self.assertFalse(twin.hybrid_stage1_decision(self._row(), self._row(**{**gain, **kw}))["go_to_stage2"],
                             kw)

    def test_better_verdict_passes(self):
        d = twin.hybrid_stage1_decision(self._row(), self._row(verdict="good", in_band_area_fraction=0.9))
        self.assertTrue(d["checks"]["verdict_no_worse"])

    def test_missing_values(self):
        d = twin.hybrid_stage1_decision(self._row(in_band_area_fraction=None), self._row())
        self.assertIsNone(d["checks"]["in_band_at_most_2_points_below"])
        self.assertFalse(d["go_to_stage2"])
        d = twin.hybrid_stage1_decision(self._row(verdict=None), self._row(in_band_area_fraction=0.9))
        self.assertIsNone(d["checks"]["verdict_no_worse"])
        self.assertFalse(d["go_to_stage2"])
        # One gain arm holding is enough even when the other is missing.
        d = twin.hybrid_stage1_decision(self._row(mesh_core_h=None), self._row(in_band_area_fraction=0.9))
        self.assertTrue(d["checks"]["gain_in_band_plus_5_or_half_mesh_core_h"])
        d = twin.hybrid_stage1_decision(self._row(mesh_core_h=None), self._row(in_band_area_fraction=0.8))
        self.assertIsNone(d["checks"]["gain_in_band_plus_5_or_half_mesh_core_h"])


class HybridStage2Tests(unittest.TestCase):
    TYRRELL = {"usable": True, "cl_error_pct": 10.81, "cl_tolerance_pct": 10.0,
               "cd_error_pct": 3.64, "cd_tolerance_pct": 20.0}

    def _decide(self, twin_kw, core=(100.0, 100.0), primary="cl"):
        return twin.hybrid_stage2_decision(self.TYRRELL, {**self.TYRRELL, **twin_kw}, primary=primary,
                                           control_core_h=core[0], twin_core_h=core[1])

    def test_better_on_primary_error(self):
        d = self._decide({"cl_error_pct": 9.5, "cd_error_pct": 4.5})
        self.assertTrue(d["better"], d)

    def test_better_on_cost(self):
        self.assertTrue(self._decide({}, core=(100.0, 80.0))["better"])
        self.assertFalse(self._decide({}, core=(100.0, 81.0))["better"])

    def test_each_rule_can_stop(self):
        for kw in ({"usable": False, "cl_error_pct": 5.0}, {"cl_error_pct": 5.0, "cd_error_pct": 4.7}):
            self.assertFalse(self._decide(kw)["better"], kw)

    def test_signed_errors_compared_by_size(self):
        d = self._decide({"cl_error_pct": -9.5})
        self.assertTrue(d["checks"]["gain_cl_error_1_point_lower_or_0.8x_core_h"])

    def test_unscored_quantity_ignored_and_primary_checked(self):
        ahmed = {"usable": True, "cd_error_pct": 0.88, "cd_tolerance_pct": 15.0,
                 "cl_error_pct": None, "cl_tolerance_pct": None}
        d = twin.hybrid_stage2_decision(ahmed, {**ahmed, "cd_error_pct": 1.5}, primary="cd",
                                        control_core_h=119.1, twin_core_h=90.0)
        self.assertNotIn("cl_error_at_most_1_point_above", d["checks"])
        self.assertTrue(d["better"])
        with self.assertRaises(twin.TwinError):
            twin.hybrid_stage2_decision(ahmed, ahmed, primary="cl", control_core_h=1.0, twin_core_h=1.0)

    def test_missing_values_are_not_better(self):
        self.assertFalse(self._decide({"cd_error_pct": None, "cl_error_pct": 5.0})["better"])
        self.assertFalse(self._decide({"usable": None, "cl_error_pct": 5.0})["better"])
        d = self._decide({}, core=(None, None))
        self.assertIsNone(d["checks"]["gain_cl_error_1_point_lower_or_0.8x_core_h"])
        self.assertFalse(d["better"])


class EvaluationHelperTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.case = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_snappy_log_time(self):
        # Regression: snappy logs have no ClockTime lines, so the control's mesh time read 0 s.
        log = self.case / "log.snappyHexMesh"
        log.write_text("Time = 0\nFinished meshing without any errors\nFinished meshing in = 341.03 s.\nEnd\n")
        self.assertAlmostEqual(twin._log_seconds(log), 341.03)

    def test_clocktime_log_time(self):
        log = self.case / "log.cartesianMesh"
        log.write_text("ExecutionTime = 5 s  ClockTime = 7 s\nExecutionTime = 22259.3 s  ClockTime = 1815 s\nEnd\n")
        self.assertEqual(twin._log_seconds(log), 1815.0)
        self.assertIsNone(twin._log_seconds(self.case / "log.missing"))

    def test_check_mesh_complete(self):
        self.assertFalse(twin.check_mesh_complete(self.case))
        log = self.case / "log.checkMesh"
        log.write_text("Checking geometry...\n    Mesh has 3 solution (non-empty) directions (1 1 1)\n")
        self.assertFalse(twin.check_mesh_complete(self.case))
        log.write_text("Checking geometry...\nMesh OK.\n\nEnd\n\n")
        self.assertTrue(twin.check_mesh_complete(self.case))
        log.write_text("Failed 4 mesh checks.\n\nEnd\n\nFinalising parallel run\n")  # parallel checkMesh
        self.assertTrue(twin.check_mesh_complete(self.case))

    def test_near_target_over_parts_only(self):
        # Regression: the 10 m2 ground was averaged in, dragging the Tyrrell control from ~81 % to 7 %.
        (self.case / "case_config.json").write_text(json.dumps({"stl_files": ["wing.stl", "endplate.stl"]}))
        parts = twin.part_patches(self.case)
        self.assertEqual(sorted(parts), ["endplate", "wing"])
        wall = {"patches": {
            "wing": {"area_m2": 0.25, "near_target_area_fraction": 0.9},
            "endplate": {"area_m2": 0.05, "near_target_area_fraction": 0.4},
            "ground": {"area_m2": 10.0, "near_target_area_fraction": 0.05},
        }}
        self.assertAlmostEqual(twin.parts_near_target(wall, parts), (0.25 * 0.9 + 0.05 * 0.4) / 0.30)
        self.assertIsNone(twin.parts_near_target(wall, ["missing"]))
        self.assertIsNone(twin.parts_near_target(None, parts))

# ----------------------------------------------------------------- fluid surface


def _box_tris(lo, hi):
    (x0, y0, z0), (x1, y1, z1) = lo, hi
    p = [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
         (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]
    quads = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (2, 3, 7, 6), (0, 4, 7, 3), (1, 2, 6, 5)]
    tris = []
    for a, b, c, d in quads:
        tris.append(((0.0, 0.0, 0.0), p[a], p[b], p[c]))
        tris.append(((0.0, 0.0, 0.0), p[a], p[c], p[d]))
    return tris


def _area(points, tri):
    import math

    a, b, c = (points[i] for i in tri)
    u = [b[k] - a[k] for k in range(3)]
    v = [c[k] - a[k] for k in range(3)]
    n = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
    return 0.5 * math.sqrt(sum(x * x for x in n))


@unittest.skipUnless(HAS_MANIFOLD, "manifold3d not installed (optional, cfMesh experiment only)")
class FluidSurfaceTests(unittest.TestCase):
    """A body crossing the symmetry plane and a post standing on the floor and into the body."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        tmp = Path(self._tmp.name)
        self.parts = {"body": tmp / "body.stl", "post": tmp / "post.stl"}
        write_stl(self.parts["body"], "body", _box_tris((-0.5, 0.2, 0.5), (0.5, 0.6, 1.5)))
        write_stl(self.parts["post"], "post", _box_tris((0.2, 0.0, 0.9), (0.3, 0.3, 1.1)))
        self.roles = _cfg()["domain_faces"]

    def tearDown(self):
        self._tmp.cleanup()

    def test_patches_areas_and_closure(self):
        points, surfaces = twin.build_fluid_surface(self.parts, [0, 0, 0], [2, 1, 2], self.roles, push=1e-4)
        area = {n: sum(_area(points, t) for t in tris) for n, tris in surfaces.items()}
        self.assertAlmostEqual(area["symmetry"], 2.0 - 0.4, places=6)  # hole of the body section
        self.assertAlmostEqual(area["ground"], 4.0 - 0.02, places=6)  # hole of the post footprint
        self.assertAlmostEqual(area["body"], 0.4 + 0.5 + (0.5 - 0.02) + 0.2 + 0.2, places=6)
        self.assertAlmostEqual(area["post"], 0.6 * 0.2, places=6)  # sides between floor and body
        self.assertAlmostEqual(area["inlet"], 2.0, places=6)
        for name, axis, value in (("symmetry", 0, 0.0), ("ground", 1, 0.0), ("inlet", 2, 2.0)):
            for tri in surfaces[name]:
                for i in tri:
                    self.assertAlmostEqual(points[i][axis], value, places=12)
        tris = [t for n in surfaces for t in surfaces[n]]
        edges = twin.feature_edges(points, tris, 30.0)  # raises if the surface is not closed
        self.assertTrue(edges)

    def test_fms_layout(self):
        points, surfaces = twin.build_fluid_surface(self.parts, [0, 0, 0], [2, 1, 2], self.roles, push=1e-4)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "d.fms"
            n_edges = twin.write_fms(path, points, surfaces, 30.0)
            text = path.read_text()
        names = sorted(surfaces)
        self.assertTrue(text.startswith(f"{len(names)}\n(\n" + "".join(f"{n} empty\n" for n in names)))
        self.assertIn(f"\n{n_edges}\n(\n", text)
        self.assertTrue(text.endswith(")\n\n0()\n0()\n0()\n"))
        n_tris = sum(len(t) for t in surfaces.values())
        self.assertEqual(text.count(") "), n_tris)  # "((a b c) region)" rows

    def test_part_outside_domain_is_an_error(self):
        write_stl(self.parts["post"], "post", _box_tris((5.0, 0.0, 0.9), (5.1, 0.3, 1.1)))
        with self.assertRaises(twin.TwinError):
            twin.build_fluid_surface(self.parts, [0, 0, 0], [2, 1, 2], self.roles, push=1e-4)


@unittest.skipUnless(HAS_MANIFOLD, "manifold3d not installed (optional, cfMesh experiment only)")
class GenerateTests(unittest.TestCase):
    def test_ahmed_pair(self):
        with tempfile.TemporaryDirectory() as tmp:
            with contextlib.redirect_stdout(io.StringIO()):
                control, twin_case = twin.generate("ahmed_25deg", stage="mesh", fidelity="standard",
                                                   cases_dir=Path(tmp))
            self.assertEqual(control.name, "cfm_mesh_ahmed_25deg_snappy_standard")
            self.assertTrue((control / "system" / "snappyHexMeshDict").is_file())
            self.assertIn("wall_cells.py", (control / "run.sh").read_text())
            self.assertFalse((twin_case / "system" / "snappyHexMeshDict").exists())
            self.assertFalse((twin_case / "system" / "blockMeshDict").exists())
            self.assertTrue((twin_case / "system" / "meshDict").is_file())
            self.assertTrue((twin_case / "constant" / "triSurface" / twin.DOMAIN_FMS).is_file())
            self.assertIn("cartesianMesh", (twin_case / "run.sh").read_text())
            cfg = json.loads((twin_case / "case_config.json").read_text())
            self.assertEqual(cfg["case_name"], "cfm_mesh_ahmed_25deg_cfmesh_standard")
            self.assertEqual(cfg["solver"]["end_time"], 1)
            targets = json.loads((twin_case / twin.TARGETS_FILE).read_text())
            self.assertEqual(sorted(targets), ["ahmed_body", "ahmed_stilts"])
            prov = json.loads((twin_case / twin.PROVENANCE_FILE).read_text())
            self.assertEqual(prov["patches"]["inlet"], 2)
            with self.assertRaises(twin.TwinError):  # never overwrites a case
                twin.generate("ahmed_25deg", stage="mesh", fidelity="standard", cases_dir=Path(tmp))

    def test_ahmed_hybrid_pair(self):
        with tempfile.TemporaryDirectory() as tmp:
            with contextlib.redirect_stdout(io.StringIO()):
                control, hyb = twin.generate("ahmed_25deg", stage="mesh", fidelity="fast", cases_dir=Path(tmp),
                                             variant="hybrid")
            self.assertEqual(control.name, "hyb_mesh_ahmed_25deg_snappy_fast")
            self.assertEqual(hyb.name, "hyb_mesh_ahmed_25deg_hybrid_fast")
            # The hybrid runs the control's own layering dict, byte for byte.
            self.assertEqual((hyb / twin.LAYERING_DICT).read_bytes(), (control / twin.LAYERING_DICT).read_bytes())
            self.assertFalse((hyb / "system" / "snappyHexMeshDict").exists())
            self.assertFalse((hyb / "system" / "blockMeshDict").exists())
            self.assertTrue((hyb / "constant" / "triSurface" / "ahmed_body.stl").is_file())
            self.assertNotIn("boundaryLayers", (hyb / "system" / "meshDict").read_text())
            script = (hyb / "run.sh").read_text()
            self.assertIn("cartesianMesh", script)
            self.assertEqual(script.count("python3 ./wall_cells.py"), 1)
            self.assertEqual(twin.mesher_of(hyb), "hybrid")
            self.assertEqual(twin.mesher_of(control), "snappy")
            prov = json.loads((hyb / twin.PROVENANCE_FILE).read_text())
            self.assertEqual(prov["variant"], "hybrid")


if __name__ == "__main__":
    unittest.main()
