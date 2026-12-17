"""Tests for the Phase 1 evaluation/tooling additions (plan revision 14)."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))
sys.path.insert(0, str(REPO_ROOT))

from rapidfoam.config import DEFAULT_CONFIG, deep_merge  # noqa: E402
from rapidfoam.core.caseconfig import monitor_rule, monitor_tau_cap  # noqa: E402
from rapidfoam.meshing.params import compute_mesh_params  # noqa: E402
from rapidfoam.postproc.checkmesh import (  # noqa: E402
    parse_checkmesh,
    parse_layering_diagnostics,
    parse_snappy_iterations,
    read_layering_diagnostics,
    read_snappy_iterations,
)
from rapidfoam.postproc.summary import mesh_fatal_issues  # noqa: E402
from rapidfoam.postproc.yplus import read_yplus_distribution  # noqa: E402
from rapidfoam.runtime.convergence_monitor import check_blocks  # noqa: E402

VTK = """# vtk DataFile Version 2.0
sample
ASCII
DATASET POLYDATA
POINTS 8 float
0 0 0  1 0 0  1 1 0  0 1 0
2 0 0  2 1 0  4 0 0  4 1 0
POLYGONS 3 15
4 0 1 2 3
4 1 4 5 2
4 4 6 7 5
CELL_DATA 3
FIELD attributes 1
yPlus 1 3 float
"""


class BarRuleOneTest(unittest.TestCase):
    def _mesh(self, **extra):
        mesh = {"available": True, "verdict": "good",
                "stats": {"cells": 100, "max_skewness": 2.0, "max_non_ortho": 30.0},
                "open_patches": [], "failures": [],
                "layering": {"has_illegal": False, "complete": True, "illegal_faces": 0}}
        mesh.update(extra)
        return mesh

    def test_clean_mesh_has_no_fatal_issue(self):
        self.assertEqual(mesh_fatal_issues(self._mesh()), [])

    def test_illegal_faces_and_incomplete_snappy_are_fatal(self):
        mesh = self._mesh(layering={"has_illegal": True, "illegal_faces": 4, "complete": True})
        self.assertTrue(any("illegal faces" in f for f in mesh_fatal_issues(mesh)))
        mesh = self._mesh(layering={"has_illegal": False, "complete": False})
        self.assertTrue(any("snappyHexMesh incomplete" in f for f in mesh_fatal_issues(mesh)))

    def test_parser_failure_labels_are_fatal(self):
        for failure in ("63 face(s) incorrectly oriented",
                        "2 face(s) with low-quality/negative-volume decomposition tets",
                        "17 non-orthogonality error(s)"):
            self.assertTrue(any(failure in f for f in
                                mesh_fatal_issues(self._mesh(failures=[failure]))), failure)

    def test_checkmesh_skew_count_and_layering_parsers(self):
        text = ("cells: 100\nMax skewness = 4.14, 265 highly skew faces detected\nEnd\n")
        stats = parse_checkmesh(text)
        self.assertEqual(stats["highly_skew_faces"], 265)
        low = parse_checkmesh("cells: 100\nMax skewness = 2.0 OK.\nEnd\n")
        self.assertEqual(low["highly_skew_faces"], 0)
        snappy = parse_layering_diagnostics(
            "Snapping iteration 3\nLayer iteration 12\nFinished meshing in = 42 s.\n"
            "Finished meshing with 2 illegal faces\n")
        self.assertTrue(snappy["complete"])
        self.assertEqual(snappy["illegal_faces"], 2)
        self.assertIsNone(parse_layering_diagnostics("")["complete"])
        self.assertFalse(parse_layering_diagnostics(
            "Create mesh for time = 0\nLayer iteration 3\n")["complete"])
        iters = parse_snappy_iterations("Snapping iteration 4\nLayer iteration 11\n")
        self.assertEqual(iters, {"snap_iterations": 4, "layer_iterations": 11})
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "log.snappyHexMesh"
            path.write_text("Finished meshing in = 9 s.\nSnapping iteration 2\n", encoding="utf-8")
            self.assertTrue(read_layering_diagnostics([path])["complete"])
            other = Path(tmp) / "log.snappyHexMesh.layering"
            other.write_text("Create mesh for time = 0\nLayer iteration 2\n", encoding="utf-8")
            self.assertFalse(read_layering_diagnostics([path, other])["complete"])
            self.assertEqual(read_snappy_iterations([path])["snap_iterations"], 2)


class PerPatchYPlusTest(unittest.TestCase):
    def test_reads_per_patch_vtk_files_and_combines_total(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp) / "postProcessing" / "yPlusSurfaces" / "200"
            d.mkdir(parents=True)
            (d / "yplus_body.vtk").write_text(VTK + "3 20 50\n", encoding="utf-8")
            (d / "yplus_wheels.vtk").write_text(VTK + "150 150 150\n", encoding="utf-8")
            dist = read_yplus_distribution(tmp)
        self.assertTrue(dist["available"])
        self.assertEqual(dist["time"], 200.0)
        self.assertGreater(dist["above_100_fraction"], 0.0)
        self.assertEqual(set(dist["patches"]), {"body", "wheels"})
        self.assertEqual(dist["patches"]["wheels"]["above_100_fraction"], 1.0)
        self.assertEqual(dist["patches"]["body"]["above_100_fraction"], 0.0)


class BlockConvergenceTest(unittest.TestCase):
    def test_check_blocks_accepts_equality_at_threshold(self):
        drags = [float(100 + i // 2) for i in range(20)]
        dfs = [float(20 + i // 2) for i in range(20)]
        _ok, d_pct, f_pct, _d, _f = check_blocks(drags, dfs, block=2, n_blocks=3, threshold=100.0)
        self.assertGreater(max(d_pct, f_pct), 0.0)
        ok, _, _, _, _ = check_blocks(drags, dfs, block=2, n_blocks=3,
                                      threshold=max(d_pct, f_pct))
        self.assertTrue(ok)

    def test_tau_cap_is_read_separately_from_monitor_rule(self):
        cfg = {"monitor": {"rule": "blocks", "block_iters": 10, "n_blocks": 3,
                           "threshold": 1.0, "tau_cap": 2.5}}
        rule = monitor_rule(cfg)
        self.assertEqual(set(rule), {"rule", "block_iters", "n_blocks"})
        self.assertEqual(rule["rule"], "blocks")
        self.assertEqual(monitor_tau_cap(cfg), 2.5)
        self.assertIsNone(monitor_tau_cap({"monitor": {"rule": "blocks"}}))


class AutoGapReopenCheckTest(unittest.TestCase):
    def _case(self, tmp: str) -> Path:
        case = Path(tmp)
        (case / "case_config.json").write_text(
            '{"mesh_params": {"surface_level": [3, 4], "edge_level": 4, '
            '"near_wake_level": 2, "far_wake_level": 1}}',
            encoding="utf-8",
        )
        (case / "system").mkdir()
        (case / "system" / "snappyHexMeshDict").write_text(
            "refinementSurfaces { body { level (3 4); gapLevel (4 3 5); gapMode outside; } }\n",
            encoding="utf-8",
        )
        (case / "monitor_status.json").write_text(
            '{"status": "diverged", "iteration": 269}', encoding="utf-8")
        fmm = case / "postProcessing" / "fieldMinMax" / "260"
        fmm.mkdir(parents=True)
        (fmm / "fieldMinMax.dat").write_text(
            "# Time field min loc min max loc max\n"
            "260 k 1e-5 (0 0 0) 3e6 (0.2 0.5 0.3)\n"
            "260 omega 1 (0 0 0) 1e8 (0.2 0.5 0.3)\n",
            encoding="utf-8",
        )
        return case

    def test_ground_gap_box_alone_is_not_gap_level(self):
        from rapidfoam.postproc.gapcheck import auto_gap_reopen_check

        with tempfile.TemporaryDirectory() as tmp:
            case = self._case(tmp)
            result = auto_gap_reopen_check(case)
        self.assertTrue(result["diverged"])
        self.assertEqual(result["gap_level_specs"][0]["max_level"], 5)
        self.assertIsNone(result["gap_level_cells"])
        self.assertFalse(result["suspect"])
        self.assertTrue(result["needs_cluster_check"])

    def test_gap_level_cells_and_blowup_location(self):
        from rapidfoam.postproc.gapcheck import auto_gap_reopen_check

        with tempfile.TemporaryDirectory() as tmp:
            case = self._case(tmp)
            pm = case / "constant" / "polyMesh"
            pm.mkdir(parents=True)
            (pm / "cellLevel").write_text(
                "/* header */\nformat ascii;\n2\n(\n5 4\n)\n", encoding="utf-8")
            time_dir = case / "200"
            time_dir.mkdir()
            for axis, entries in (("x", ["0.2", "1.0"]), ("y", ["0.5", "1.0"]), ("z", ["0.3", "1.0"])):
                (time_dir / f"cc{axis}").write_text(
                    "FoamFile { format ascii; }\n"
                    f"internalField nonuniform List<scalar> 2 ( {' '.join(entries)} );\n",
                    encoding="utf-8",
                )
            result = auto_gap_reopen_check(case)
        self.assertEqual(result["gap_level_cells"], 1)
        self.assertEqual(result["blowup_in_gap_level"], ["k", "omega"])
        self.assertTrue(result["suspect"])
        self.assertFalse(result["needs_cluster_check"])
        self.assertEqual(result["blowup_locations"]["k"]["cell_level"], 5)


class Step9ConfigSupportTest(unittest.TestCase):
    BOUNDS = ((0.0, 0.0, 0.0), (0.4, 0.4, 0.5))

    def _cfg(self, **mesh):
        base = {
            "flow": {"velocity": 16.67, "direction": "-z", "ground_mode": "moving"},
            "outputs": {"downforce_axis": "-y"},
            "fluid": {"nu": 1.516e-5, "rho": 1.225},
            "fidelity": "standard",
            "mesh_params": {"base_cell_size": 0.1, "surface_level": [3, 4], **mesh},
        }
        return deep_merge(DEFAULT_CONFIG, base)

    def _near_wake_region(self, **mesh):
        params = compute_mesh_params(self._cfg(**mesh), self.BOUNDS)
        return next(r for r in params["refinement_regions"] if r["name"] == "nearWakeBox")

    def test_near_wake_start_factor_moves_the_box_start(self):
        base = self._near_wake_region()
        moved = self._near_wake_region(near_wake_start_factor=0.3)
        self.assertNotEqual(base["max"][2], moved["max"][2])  # flow along -z

    def test_wake_padding_scale_widens_the_box(self):
        base = self._near_wake_region()
        scaled = self._near_wake_region(wake_padding_scale=1.5)
        self.assertGreater(scaled["max"][1] - scaled["min"][1],
                           base["max"][1] - base["min"][1])

    def test_auto_gap_extra_level_reaches_writer_flag(self):
        params = compute_mesh_params(self._cfg(auto_gap=True, auto_gap_extra_level=False), self.BOUNDS)
        self.assertIs(params["auto_gap_extra_level"], False)
        self.assertTrue(params["auto_gap"])


if __name__ == "__main__":
    unittest.main()
