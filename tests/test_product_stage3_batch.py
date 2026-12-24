"""Tests for the relaxed rev-15 Stage 3 sweep tooling (product_stage3_batch.py)."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
PRODUCT_DIR = REPO_ROOT / "benchmarks" / "sensitivity" / "product"
for _p in (REPO_ROOT / "src", REPO_ROOT, PRODUCT_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import product_stage3_batch as s3  # noqa: E402

from benchmarks import phase1, preset_space  # noqa: E402

FACTS = {
    "ahmed_25deg": {"longest_extent": 1.044, "flow_length": 1.044, "velocity": 40.0, "nu": 1.516e-05},
    "tyrrell026_ground_h0112": {"longest_extent": 1.106, "flow_length": 0.25, "velocity": 30.0, "nu": 1.516e-05},
    "zerihan_double_datum_h0158": {"longest_extent": 1.106, "flow_length": 0.4, "velocity": 30.0, "nu": 1.516e-05},
    "windsor_squareback_nw": {"longest_extent": 1.044043, "flow_length": 1.044043, "velocity": 39.67, "nu": 1.38e-05},
    "ev_car": {"longest_extent": 3.117345, "flow_length": 3.117345, "velocity": 16.67, "nu": 1.516e-05},
}


class TestProductStage3Batch(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.design = s3.build_design(FACTS, phase1.load_phase1_inputs()["spec"])

    def _screen(self, cells, failed=()):
        return {"rows": [
            {"name": f"{s3.PREFIXES['screen']}{p['id']}_ev_car", "cells": c, "bar": {"pass": p["id"] not in failed}}
            for p, c in zip(self.design["points"], cells)
        ]}

    def test_design_is_reproducible_and_covers_every_level(self):
        self.assertEqual(self.design, s3.build_design(FACTS, phase1.load_phase1_inputs()["spec"]))
        points = [p["point"] for p in self.design["points"]]
        self.assertEqual(len(points), s3.N_SCREEN)
        for dim in s3.DIMS:
            if dim["type"] == "int":
                self.assertEqual({p[dim["name"]] for p in points}, set(range(dim["low"], dim["high"] + 1)), dim["name"])

    def test_select_balances_bins_and_drops_failures_and_oversized_meshes(self):
        cells = [3e6] * 20 + [7e6] * 12 + [12e6] * 10 + [16e6] * 6
        failed = {p["id"] for p in self.design["points"][:4]}
        picked = s3.select_points(self.design, self._screen(cells, failed), preset_space)
        size = dict(zip([p["id"] for p in self.design["points"]], cells))
        self.assertEqual([sum(size[p] == c for p in picked["chosen"]) for c in (3e6, 7e6, 12e6, 16e6)], [8, 8, 8, 0])
        self.assertFalse(failed & set(picked["chosen"]))
        self.assertTrue(picked["enough"])

    def test_select_tops_up_a_short_bin_and_reports_too_few_points(self):
        picked = s3.select_points(self.design, self._screen([3e6] * 45 + [12e6] * 3), preset_space)
        self.assertEqual(len(set(picked["chosen"])), 24)
        few = s3.select_points(self.design, self._screen([3e6] * 15 + [30e6] * 33), preset_space)
        self.assertFalse(few["enough"])
        with self.assertRaises(ValueError):
            s3.build_specs(REPO_ROOT, {**self.design, "selection": few}, "solve")

    def test_specs_use_stage2_numerics_and_scale_cores_with_cells(self):
        screen = s3.build_specs(REPO_ROOT, self.design, "screen")
        self.assertEqual((len(screen), {e["benchmark"] for e in screen}, {e["mesh_only"] for e in screen}),
                         (48, {"ev_car"}, {True}))
        selection = s3.select_points(self.design, self._screen([3e6] * 24 + [12e6] * 24), preset_space)
        solve = s3.build_specs(REPO_ROOT, {**self.design, "selection": selection}, "solve")
        self.assertEqual(len({e["name"] for e in solve}), 120)
        self.assertEqual({e["n_procs"] for e in solve}, {16, 32})
        for entry in solve:
            expected = s3.prb._effective_expected(entry["overrides"])
            self.assertEqual(expected["wall_functions"]["nut"], "nutkWallFunction")
            self.assertEqual(expected["mesh_params"]["nCellsBetweenLevels"], 3)
            self.assertEqual(entry["monitor"]["threshold"], 0.1)

    def test_second_screen_keeps_the_first_and_is_limited_to_the_passing_ranges(self):
        spec = phase1.load_phase1_inputs()["spec"]
        design = s3.extend_design(self.design, spec)
        self.assertEqual(design, s3.extend_design(self.design, spec))
        self.assertEqual(design["points"][:48], self.design["points"])
        new = design["points"][48:]
        self.assertEqual({p["point"]["edge_offset"] for p in new}, {0})
        self.assertEqual({p["point"]["n_layers"] for p in new}, {5, 6, 7})
        for low, high, count in s3.SCREEN2_QUOTAS:
            self.assertEqual(sum(low <= p["estimated_cells_m"] <= high for p in new), count)
        self.assertEqual(s3.build_specs(REPO_ROOT, design, "screen"), s3.build_specs(REPO_ROOT, self.design, "screen"))
        names = [e["name"] for e in s3.build_specs(REPO_ROOT, design, "screen2")]
        self.assertEqual(names, [f"p1_rel_s3m_e{i:02d}_ev_car" for i in range(1, 33)])
        rows = [{"name": f"p1_rel_s3m_{p['id']}_ev_car", "cells": 12e6 if p["id"].startswith("e") else 3e6,
                 "bar": {"pass": True}} for p in design["points"]]
        picked = s3.select_points(design, {"rows": rows}, preset_space)
        self.assertEqual(picked["passing_per_bin"], {"2-5 M": 48, "5-10 M": 0, "10-15 M": 32})
        with self.assertRaises(ValueError):
            s3.extend_design(design, spec)


if __name__ == "__main__":
    unittest.main()
