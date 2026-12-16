"""Unit tests for geometry-adaptive background grading (blockMesh simpleGrading)."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from rapidfoam.config import DEFAULT_CONFIG, deep_merge, load_config, validate
from rapidfoam.geometry.stl import write_stl
from rapidfoam.meshing.context import build_mesh_context
from rapidfoam.meshing.domain import compute_domain_box
from rapidfoam.meshing.grading import (
    CORE_PADDING_CELLS,
    DEFAULT_GRADING_RATIO,
    MAX_CELL_GROWTH,
    _core_axis,
    _graded_axis,
    compute_block_grading,
    refined_extent,
)
from rapidfoam.meshing.params import compute_mesh_params
from rapidfoam.meshing.plan import plan_from_config
from rapidfoam.meshing.writers.block_mesh import write_block_mesh_dict

BOUNDS = ((-0.745, 0.0, -1.5), (0.745, 1.145, 1.5))

BODY_TRIANGLES = [((0, 0, 1), (0, 0, 0), (1, 0, 0), (0, 1, 3))]


def base_cfg():
    return {
        "flow": {"velocity": 16.67, "direction": "-z", "ground_mode": "moving"},
        "outputs": {"downforce_axis": "-y"},
        "fluid": {"nu": 1.516e-5, "rho": 1.225},
        "fidelity": "standard",
        "mesh_params": {"base_cell_size": 0.1, "surface_level": [4, 5]},
    }


def full_cfg(**overrides):
    cfg = deep_merge(DEFAULT_CONFIG, base_cfg())
    cfg.update(overrides)
    return cfg


class TestGradedAxis(unittest.TestCase):
    def test_uniform_when_ratio_one(self):
        cells, grading = _graded_axis(5.0, 0.1, 1.0, True)
        self.assertEqual(cells, 50)
        self.assertEqual(grading, 1.0)

    def test_fine_at_start_uses_ratio(self):
        cells, grading = _graded_axis(5.0, 0.1, 3.0, True)
        self.assertEqual(grading, 3.0)
        self.assertLess(cells, 50)  # fewer cells than uniform at same near-cell

    def test_fine_at_end_uses_reciprocal(self):
        cells, grading = _graded_axis(5.0, 0.1, 3.0, False)
        self.assertAlmostEqual(grading, 1.0 / 3.0)
        self.assertLess(cells, 50)

    def test_near_cell_preserved(self):
        extent, base, ratio = 5.0, 0.1, 3.0
        cells, _ = _graded_axis(extent, base, ratio, True)
        beta = ratio ** (1.0 / (cells - 1))
        near = extent * (beta - 1.0) / (beta ** cells - 1.0)
        self.assertAlmostEqual(near, base, delta=base * 0.05)

    def test_short_axis_kept_uniform(self):
        cells, grading = _graded_axis(0.2, 0.1, 3.0, True)
        self.assertEqual(cells, 2)
        self.assertEqual(grading, 1.0)

    def test_narrow_span_caps_per_cell_growth_rate(self):
        # 10 uniform cells with ratio 8 would jump ~2.8x per cell uncapped; the cap
        # keeps beta <= MAX_CELL_GROWTH while still preserving the near cell and cutting cells.
        cells, grading = _graded_axis(1.0, 0.1, 8.0, True)
        self.assertLess(cells, 10)
        self.assertGreater(grading, 1.0)
        self.assertLess(grading, 8.0)
        beta = grading ** (1.0 / (cells - 1))
        self.assertLessEqual(beta, MAX_CELL_GROWTH + 1e-9)
        near = 1.0 * (beta - 1.0) / (beta ** cells - 1.0)
        self.assertAlmostEqual(near, 0.1, delta=0.005)

    def test_very_narrow_span_stays_uniform_under_growth_cap(self):
        cells, grading = _graded_axis(0.3, 0.1, 8.0, True)
        self.assertEqual(cells, 3)
        self.assertEqual(grading, 1.0)

    def test_wide_span_keeps_full_high_ratio(self):
        # 80 uniform cells easily reaches ratio 8 with beta ~ 1.08 < MAX_CELL_GROWTH.
        cells, grading = _graded_axis(8.0, 0.1, 8.0, True)
        self.assertEqual(grading, 8.0)
        self.assertLess(cells, 50)
        beta = grading ** (1.0 / (cells - 1))
        self.assertLessEqual(beta, MAX_CELL_GROWTH)


class TestComputeBlockGrading(unittest.TestCase):
    def test_auto_grades_ground_and_symmetry_axes(self):
        cfg = full_cfg(mesh_params={"base_cell_size": 0.1, "grading": "auto"})
        box = compute_domain_box(cfg, BOUNDS)
        info = compute_block_grading(cfg, box, BOUNDS, 0.1)
        self.assertEqual(info["mode"], "auto")
        # x = lateral (symmetry, fine at min), y = up (ground, fine at min)
        self.assertGreater(info["grading"][0], 1.0)
        self.assertGreater(info["grading"][1], 1.0)
        self.assertEqual(info["grading"][2], 1.0)  # flow axis uniform
        self.assertLess(info["block_cells"][0], info["uniform_cells"][0])
        self.assertLess(info["block_cells"][1], info["uniform_cells"][1])
        self.assertGreater(info["cell_reduction"], 0.0)
        self.assertIn("y", info["axes"])
        self.assertEqual(info["axes"]["y"]["fine_side"], "min")

    def test_off_mode_is_uniform(self):
        cfg = full_cfg(mesh_params={"base_cell_size": 0.1, "grading": "off"})
        info = compute_block_grading(cfg, {"min": [-4, -4, -4], "max": [1, 1, 4]}, BOUNDS, 0.1)
        self.assertEqual(info["mode"], "off")
        self.assertEqual(info["grading"], [1.0, 1.0, 1.0])
        self.assertEqual(info["block_cells"], info["uniform_cells"])
        self.assertEqual(info["cell_reduction"], 0.0)

    def test_explicit_grading_keeps_uniform_counts(self):
        cfg = full_cfg(mesh_params={"base_cell_size": 0.1, "grading": [1.5, 1.0, 2.0]})
        info = compute_block_grading(cfg, {"min": [-4, -4, -4], "max": [1, 1, 4]}, BOUNDS, 0.1)
        self.assertEqual(info["mode"], "explicit")
        self.assertEqual(info["grading"], [1.5, 1.0, 2.0])
        self.assertEqual(info["block_cells"], info["uniform_cells"])

    def test_positive_faces_fine_at_max(self):
        cfg = full_cfg(
            mesh_params={"base_cell_size": 0.1, "grading": "auto"},
            domain_faces={
                "+x": "symmetry", "-x": "farField", "+y": "ground", "-y": "farField",
                "+z": "inlet", "-z": "outlet",
            },
        )
        info = compute_block_grading(
            cfg, {"min": [-4, -4, -4], "max": [1, 1, 4]}, BOUNDS, 0.1
        )
        self.assertLess(info["grading"][0], 1.0)  # fine at +x
        self.assertLess(info["grading"][1], 1.0)  # fine at +y
        self.assertEqual(info["axes"]["y"]["fine_side"], "max")

    def test_invalid_ratio_falls_back_to_off(self):
        cfg = full_cfg(mesh_params={"base_cell_size": 0.1, "grading": "auto", "grading_ratio": 0.5})
        info = compute_block_grading(cfg, {"min": [-4, -4, -4], "max": [1, 1, 4]}, BOUNDS, 0.1)
        self.assertEqual(info["mode"], "off")
        self.assertEqual(info["grading"], [1.0, 1.0, 1.0])

    def test_default_is_off(self):
        # Quality-first default: grading must be opted in.
        info = compute_block_grading(
            full_cfg(), {"min": [-4, -4, -4], "max": [1, 1, 4]}, BOUNDS, 0.1
        )
        self.assertEqual(info["mode"], "off")
        self.assertEqual(info["grading"], [1.0, 1.0, 1.0])
        self.assertEqual(info["block_cells"], info["uniform_cells"])


class TestComputeMeshParamsGrading(unittest.TestCase):
    def test_result_carries_grading_and_cells(self):
        params = compute_mesh_params(
            full_cfg(mesh_params={"base_cell_size": 0.1, "grading": "auto"}), BOUNDS
        )
        self.assertIn("grading", params)
        self.assertIn("block_cells", params)
        self.assertIn("grading_info", params)
        self.assertEqual(len(params["grading"]), 3)
        self.assertEqual(len(params["block_cells"]), 3)
        self.assertGreater(params["grading"][1], 1.0)

    def test_grading_off_leaves_uniform(self):
        cfg = full_cfg(mesh_params={"base_cell_size": 0.1, "grading": "off"})
        params = compute_mesh_params(cfg, BOUNDS)
        self.assertEqual(params["grading"], [1.0, 1.0, 1.0])


class TestWriteBlockMeshDict(unittest.TestCase):
    def _write(self, cfg):
        with tempfile.TemporaryDirectory() as tmp:
            case = Path(tmp)
            (case / "system").mkdir(parents=True)
            cfg["domain_box"] = compute_domain_box(cfg, BOUNDS)
            cfg["mesh_params"] = compute_mesh_params(cfg, BOUNDS)
            write_block_mesh_dict(plan_from_config(cfg), build_mesh_context(cfg), case)
            return (case / "system" / "blockMeshDict").read_text(encoding="utf-8")

    def test_emits_graded_block(self):
        cfg = full_cfg(mesh_params={"base_cell_size": 0.1, "grading": "auto"})
        text = self._write(cfg)
        cells = cfg["mesh_params"]["block_cells"]
        self.assertIn(f"({cells[0]} {cells[1]} {cells[2]})", text)
        self.assertIn("simpleGrading (", text)
        self.assertNotIn("simpleGrading (1 1 1)", text)

    def test_falls_back_to_uniform_without_block_cells(self):
        cfg = full_cfg()
        with tempfile.TemporaryDirectory() as tmp:
            case = Path(tmp)
            (case / "system").mkdir(parents=True)
            cfg["domain_box"] = compute_domain_box(cfg, BOUNDS)
            cfg["mesh_params"] = {"base_cell_size": 0.1}  # no block_cells/grading
            write_block_mesh_dict(plan_from_config(cfg), build_mesh_context(cfg), case)
            text = (case / "system" / "blockMeshDict").read_text(encoding="utf-8")
        self.assertIn("simpleGrading (1 1 1)", text)


def _end_cells(length, cells, expansion):
    """Smallest and largest cell of a geometric blockMesh section."""
    if cells == 1 or expansion == 1.0:
        return length / cells, length / cells
    ratio = max(expansion, 1.0 / expansion)
    beta = ratio ** (1.0 / (cells - 1))
    first = length * (beta - 1.0) / (beta ** cells - 1.0)
    return first, first * ratio


class TestCoreGrading(unittest.TestCase):
    """mode "core": uniform cubic cells over everything refined (+ padding), graded outside."""

    def params(self, **mesh):
        cfg = full_cfg(mesh_params={"base_cell_size": 0.1, "grading": "core", **mesh})
        cfg["domain_box"] = compute_domain_box(cfg, BOUNDS)
        return cfg, compute_mesh_params(cfg, BOUNDS)

    def test_core_covers_every_refined_cell_with_cubic_cells(self):
        cfg, params = self.params()
        info = params["grading_info"]
        self.assertEqual(info["mode"], "core")
        shell = max(d for d, _ in params["distance_levels"])
        lo, hi = refined_extent(BOUNDS, params["refinement_regions"], shell)
        box, base = cfg["domain_box"], 0.1
        for i, axis in enumerate("xyz"):
            a = info["axes"][axis]
            core_lo, core_hi = a["core"]
            # Uniform core of whole base cells around the refined extent and its padding.
            self.assertAlmostEqual((core_hi - core_lo) / a["core_cells"], base, places=9)
            self.assertLessEqual(core_lo, max(box["min"][i], lo[i] - CORE_PADDING_CELLS * base) + 1e-9)
            self.assertGreaterEqual(core_hi, min(box["max"][i], hi[i] + CORE_PADDING_CELLS * base) - 1e-9)
            # Graded sections start at about the base cell and end at the ratio x base.
            for length, cells, g in a["sections"]:
                if g == 1.0:
                    continue
                small, large = _end_cells(length, cells, g)
                eff_ratio = max(g, 1.0 / g)
                self.assertAlmostEqual(small / base, 1.0, delta=0.05)
                self.assertAlmostEqual(large / base, eff_ratio, delta=eff_ratio * 0.05)
                self.assertLessEqual(eff_ratio, DEFAULT_GRADING_RATIO + 1e-6)
                if cells > 1:
                    self.assertLessEqual(eff_ratio ** (1.0 / (cells - 1)), MAX_CELL_GROWTH + 1e-6)
            self.assertEqual(sum(sec[1] for sec in a["sections"]), params["block_cells"][i])
        self.assertGreater(info["cell_reduction"], 0.0)

    def test_flow_axis_is_graded_both_ways_and_walls_on_the_planes_are_not(self):
        _, params = self.params()
        axes = params["grading_info"]["axes"]
        flow = [sec[2] for sec in axes["z"]["sections"]]
        self.assertEqual(len(flow), 3)
        self.assertLess(flow[0], 1.0)   # upstream: cells shrink toward the core
        self.assertEqual(flow[1], 1.0)
        self.assertGreater(flow[2], 1.0)  # downstream: cells grow away from it
        # Symmetry (x min) and ground (y min) bound the core: one graded section, outward.
        for axis in "xy":
            self.assertEqual([sec[2] for sec in axes[axis]["sections"]][0], 1.0)

    def test_block_mesh_dict_gets_multi_grading(self):
        cfg, params = self.params()
        cfg["mesh_params"] = params
        with tempfile.TemporaryDirectory() as tmp:
            case = Path(tmp)
            (case / "system").mkdir(parents=True)
            write_block_mesh_dict(plan_from_config(cfg), build_mesh_context(cfg), case)
            text = (case / "system" / "blockMeshDict").read_text(encoding="utf-8")
        cells = params["block_cells"]
        self.assertIn(f"({cells[0]} {cells[1]} {cells[2]}) simpleGrading (((", text)
        for axis in params["grading"]:
            self.assertAlmostEqual(sum(sec[0] for sec in axis), 1.0, places=5)
            self.assertAlmostEqual(sum(sec[1] for sec in axis), 1.0, places=5)

    def test_rederiving_a_saved_config_keeps_core(self):
        cfg, params = self.params()
        cfg["mesh_params"] = params
        again = compute_mesh_params(cfg, BOUNDS)
        self.assertEqual(again["grading_info"]["mode"], "core")
        self.assertEqual(again["block_cells"], params["block_cells"])

    def test_core_spanning_the_axis_is_uniform(self):
        cells, grading, _ = _core_axis(0.0, 1.0, -0.5, 1.5, 0.1, 3.0)
        self.assertEqual((cells, grading), (10, 1.0))

    def test_validation_accepts_core(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        write_stl(root / "stl" / "body.stl", "body", BODY_TRIANGLES)
        (root / "config.json").write_text(json.dumps(
            {"case_name": "core", "stl_files": ["body.stl"], "mesh_params": {"grading": "core"}}))
        errors, _ = validate(load_config(root / "config.json"), root)
        self.assertFalse(errors)


class TestGradingValidation(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        write_stl(self.root / "stl" / "body.stl", "body", BODY_TRIANGLES)

    def _errors(self, mesh_params):
        path = self.root / "config.json"
        path.write_text(json.dumps({
            "case_name": "grading_case",
            "stl_files": ["body.stl"],
            "mesh_params": mesh_params,
        }))
        errors, _ = validate(load_config(path), self.root)
        return errors

    def test_auto_and_off_accepted(self):
        self.assertFalse(self._errors({"grading": "auto"}))
        self.assertFalse(self._errors({"grading": "off"}))

    def test_explicit_triplet_accepted(self):
        self.assertFalse(self._errors({"grading": [1.0, 2.0, 1.5]}))

    def test_bad_string_rejected(self):
        self.assertTrue(self._errors({"grading": "steep"}))

    def test_bad_triplet_rejected(self):
        self.assertTrue(self._errors({"grading": [1.0, -2.0, 1.0]}))
        self.assertTrue(self._errors({"grading": [1.0, 2.0]}))

    def test_ratio_bounds(self):
        self.assertFalse(self._errors({"grading_ratio": 3.0}))
        self.assertTrue(self._errors({"grading_ratio": 0.5}))
        self.assertTrue(self._errors({"grading_ratio": 50}))


class TestGradingDefaults(unittest.TestCase):
    def test_default_ratio_is_modest(self):
        self.assertGreaterEqual(DEFAULT_GRADING_RATIO, 1.5)
        self.assertLessEqual(DEFAULT_GRADING_RATIO, 10.0)


if __name__ == "__main__":
    unittest.main()
