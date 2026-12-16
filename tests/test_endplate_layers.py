"""Endplate layer study tooling (benchmarks/sensitivity/archive/notes/endplate_layers.md).

* ``layer_map.py``: first-cell heights of one patch grouped by distance to another and by side.
* ``wall_cells.wall_cell_heights(geometry=True)``: face centres and normals for that map.
* Focused mesh screens in ``sensitivity.py``: judge named patches on in-band share and layers.
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import math
import random
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))
sys.path.insert(0, str(REPO_ROOT))

from benchmarks import sensitivity  # noqa: E402
from benchmarks.cfmesh import wall_cells  # noqa: E402
from benchmarks.sensitivity import (  # noqa: E402
    check_study,
    group_in_band,
    group_layers,
    mesh_metrics,
    read_part_patches,
    read_wall_in_band,
    resolve_patches,
    summarise,
)
from tests.test_cfmesh_twin import _write_mesh  # noqa: E402

_spec = importlib.util.spec_from_file_location("layer_map", REPO_ROOT / "benchmarks" / "sensitivity" / "layer_map.py")
layer_map = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(layer_map)


class WallCellGeometryTests(unittest.TestCase):
    def test_geometry_rows_carry_centre_and_outward_normal(self):
        with tempfile.TemporaryDirectory() as tmp:
            _write_mesh(Path(tmp), binary=False)
            rows = wall_cells.wall_cell_heights(tmp, geometry=True)
        (h, area, centre, normal), = rows["body"]
        self.assertAlmostEqual(h, 0.1, places=9)
        self.assertAlmostEqual(area, 1.0, places=9)
        for got, want in zip(centre, (0.5, 0.0, 0.5)):
            self.assertAlmostEqual(got, want, places=9)
        for got, want in zip(normal, (0.0, -1.0, 0.0)):  # out of the fluid, which lies at +y
            self.assertAlmostEqual(got, want, places=9)


class LayerMapTests(unittest.TestCase):
    def test_distance_labels(self):
        edges = (2.0, 5.0, 50.0)
        self.assertEqual(layer_map.distance_label(0.0015, edges), "<2 mm")
        self.assertEqual(layer_map.distance_label(0.002, edges), "2-5 mm")
        self.assertEqual(layer_map.distance_label(0.049, edges), "5-50 mm")
        self.assertEqual(layer_map.distance_label(0.05, edges), ">=50 mm")
        self.assertEqual(layer_map.distance_label(float("inf"), edges), ">=50 mm")

    def test_side_labels_name_the_fluid_direction(self):
        self.assertEqual(layer_map.side_label((1.0, 0.0, 0.0), 0), "face -x")  # boundary normal +x: fluid at -x
        self.assertEqual(layer_map.side_label((-1.0, 0.0, 0.0), 0), "face +x")
        self.assertEqual(layer_map.side_label((0.0, -1.0, 0.0), 0), "rim +y")
        self.assertEqual(layer_map.side_label((0.0, 0.1, 0.99), 0), "rim -z")

    def test_grid_nearest_matches_brute_force(self):
        rng = random.Random(7)
        ref = [(rng.uniform(0, 0.2), rng.uniform(0, 0.2), rng.uniform(0, 0.05)) for _ in range(300)]
        grid = layer_map._Grid(ref, layer_map.GRID_CELL_M)
        for _ in range(200):
            p = (rng.uniform(-0.05, 0.25), rng.uniform(-0.05, 0.25), rng.uniform(-0.05, 0.1))
            brute = min(math.dist(p, q) for q in ref)
            got = grid.nearest(p, 0.08)
            if brute <= 0.08:
                self.assertAlmostEqual(got, brute, places=12)
            else:
                self.assertEqual(got, float("inf"))

    def test_map_groups_by_distance_and_side(self):
        target = 1e-5
        # A plate in the plane x = 0 (fluid at +x), its rim face at y = 0 against the reference
        # line, and faces at growing distance; layers are lost (h = 10 x target) near the reference.
        rows = []
        for y_mm, h in ((1.0, 1e-4), (3.0, 1e-4), (8.0, target), (30.0, target), (80.0, target)):
            rows.append((h, 1.0, (0.0, y_mm / 1000.0, 0.0), (-1.0, 0.0, 0.0)))
        rows.append((1e-4, 0.5, (0.001, 0.0, 0.0), (0.0, 1.0, 0.0)))  # rim, fluid at -y
        ref = [(0.0, -0.0005, z / 1000.0) for z in range(-5, 6)]
        out = layer_map.layer_map(rows, ref, target, (2.0, 5.0, 10.0, 50.0))
        self.assertEqual(out["plate_axis"], "x")
        dist = {r["group"]: r for r in out["by_distance"]}
        self.assertEqual([r["group"] for r in out["by_distance"]],
                         ["<2 mm", "2-5 mm", "5-10 mm", "10-50 mm", ">=50 mm"])
        self.assertEqual(dist["<2 mm"]["faces"], 2)  # the 1 mm face and the rim
        self.assertEqual(dist["<2 mm"]["in_band_area_fraction"], 0.0)
        self.assertEqual(dist["5-10 mm"]["in_band_area_fraction"], 1.0)
        self.assertAlmostEqual(sum(r["area_share"] for r in out["by_distance"]), 1.0, places=12)
        side = {r["group"]: r for r in out["by_side"]}
        self.assertEqual(sorted(side), ["face +x", "rim -y"])
        self.assertAlmostEqual(side["face +x"]["in_band_area_fraction"], 3.0 / 5.0)
        self.assertAlmostEqual(out["overall"]["in_band_area_fraction"], 3.0 / 5.5)

    def test_main_writes_report_and_refuses_unknown_patches(self):
        with tempfile.TemporaryDirectory() as tmp:
            _write_mesh(Path(tmp), binary=True)
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(layer_map.main(["layer_map.py", tmp, "body", "lid", "0.1"]), 0)
                self.assertEqual(layer_map.main(["layer_map.py", tmp, "endplate", "lid", "0.1"]), 1)
            report = json.loads((Path(tmp) / "meshDiagnostics" / "layer_map_body.json").read_text())
        self.assertEqual(report["subject"], "body")
        self.assertEqual(report["overall"]["in_band_area_fraction"], 1.0)
        self.assertEqual([r["group"] for r in report["by_distance"]], [">=50 mm"])  # the lid is 0.7 m away


THRESHOLDS = {
    "focus_patches": ["endplate"],
    "guard_patches": ["wing"],
    "focus_in_band_gain_pts": 10.0,
    "focus_layers_gain": 4.0,
    "guard_in_band_drop_pts": 2.0,
    "max_cells_increase_pct": 25.0,
}


def _study(**extra):
    study = {"name": "endplate_t", "stage": 2, "kind": "mesh", "benchmark": "tyrrell026_ground_h0112",
             "question": "q", "decision": "d", "wall_cells": True, "thresholds": dict(THRESHOLDS),
             "variants": [{"name": "control", "overrides": {}},
                          {"name": "cand", "compare_to": "control", "overrides": {"layers": {"nSmoothThickness": 5}}}]}
    study.update(extra)
    return study


def _row(name, endplate_band, endplate_layers, wing_band=0.89, compare_to="control", **kw):
    row = {"name": name, "run": True, "compare_to": compare_to, "stack_fraction": 0.7, "first_layer": None,
           "cells": 5_000_000, "mesh_verdict": "bad", "mesh_fatal": [], "cap_reached": False,
           "wall_in_band": {"endplate": {"area": 0.05, "in_band": endplate_band},
                            "wing": {"area": 0.25, "in_band": wing_band}},
           "patch_layers": {"endplate": {"faces": 40_000, "layers": endplate_layers},
                            "wing": {"faces": 75_000, "layers": 23.9}}}
    row.update(kw)
    return row


class FocusedScreenTests(unittest.TestCase):
    def _judge(self, *candidates):
        control = _row("control", 0.35, 13.1, compare_to=None)
        report = summarise(_study(), {"name": "baseline", "run": False}, [control, *candidates])
        return {r["name"]: r for r in report["rows"]}

    def test_study_checks(self):
        self.assertEqual(check_study(_study()), [])
        self.assertTrue(any("wall_cells" in p for p in check_study(_study(wall_cells=False))))
        bad = _study()
        bad["thresholds"]["focus_patches"] = []
        self.assertTrue(any("focus_patches" in p for p in check_study(bad)))
        bad = _study()
        del bad["thresholds"]["guard_patches"]
        self.assertTrue(any("guard_patches" in p for p in check_study(bad)))
        bad = _study()
        bad["thresholds"]["focus_layers_gain"] = -1
        self.assertTrue(any("nonnegative" in p for p in check_study(bad)))
        self.assertTrue(any("only apply" in p for p in check_study(_study(kind="variants"))))

    def test_gain_on_either_arm_passes(self):
        rows = self._judge(_row("band", 0.45, 13.1), _row("layers", 0.36, 17.1), _row("small", 0.44, 17.0))
        self.assertEqual(rows["control"]["verdict"], "control")
        self.assertEqual(rows["band"]["verdict"], "PASS")
        self.assertAlmostEqual(rows["band"]["focus_in_band_gain_pts"], 10.0, places=6)
        self.assertEqual(rows["layers"]["verdict"], "PASS")
        self.assertAlmostEqual(rows["layers"]["focus_layers_gain"], 4.0, places=6)
        self.assertEqual(rows["small"]["verdict"], "FAIL (no gain on endplate)")

    def test_guard_and_generic_harms_fail(self):
        rows = self._judge(
            _row("wing_ok", 0.60, 20.0, wing_band=0.87),
            _row("wing_drop", 0.60, 20.0, wing_band=0.869),
            _row("bloated", 0.60, 20.0, cells=6_500_000),
            _row("worse", 0.60, 20.0, mesh_verdict="bad", mesh_fatal=["extreme skewness (9 > 6)"]),
        )
        self.assertEqual(rows["wing_ok"]["verdict"], "PASS")  # exactly 2 points down is allowed
        self.assertEqual(rows["wing_drop"]["verdict"], "FAIL (guard in-band -2.1 pts)")
        self.assertEqual(rows["bloated"]["verdict"], "FAIL (cells +30%)")
        self.assertEqual(rows["worse"]["verdict"], "FAIL (new fatal: extreme skewness)")

    def test_missing_values_are_not_a_pass(self):
        no_wall = _row("no_wall", 0.60, 20.0)
        no_wall["wall_in_band"] = {}
        no_table = _row("no_table", 0.60, 20.0)
        no_table["patch_layers"] = {}
        rows = self._judge(no_wall, no_table)
        # Without wall_cells the guard is unknown (a harm) and the in-band arm cannot gain.
        self.assertEqual(rows["no_wall"]["verdict"], "FAIL (guard in-band missing)")
        self.assertEqual(rows["no_table"]["verdict"], "PASS")  # in-band arm still holds (+25 pts)
        both = _row("both", 0.60, 20.0)
        both["wall_in_band"], both["patch_layers"] = {}, {}
        self.assertEqual(self._judge(both)["both"]["verdict"], "FAIL (guard in-band missing; no gain on endplate)")

    def test_group_helpers(self):
        row = _row("x", 0.5, 10.0, wing_band=1.0)
        self.assertAlmostEqual(group_in_band(row, ["endplate", "wing"]), (0.05 * 0.5 + 0.25) / 0.30)
        self.assertAlmostEqual(group_layers(row, ["endplate", "wing"]), (40_000 * 10 + 75_000 * 23.9) / 115_000)
        self.assertIsNone(group_in_band(row, ["ground"]))
        self.assertIsNone(group_layers(row, []))

    def test_mesh_metrics_keep_every_patch_layer_count(self):
        m = mesh_metrics({"available": True, "layers": {
            "endplate": {"faces": 100, "layers": 13.1, "coverage": 0.5},
            "ground": {"faces": 1000, "layers": 16.5, "coverage": 0.63}}})
        self.assertEqual(m["patch_layers"]["endplate"], {"faces": 100, "layers": 13.1})
        self.assertIn("ground", m["patch_layers"])

    def test_read_wall_in_band(self):
        with tempfile.TemporaryDirectory() as tmp:
            case = Path(tmp)
            self.assertEqual(read_wall_in_band(case), {})
            (case / "meshDiagnostics").mkdir()
            (case / "meshDiagnostics" / "wall_cells.json").write_text(json.dumps({"patches": {
                "endplate": {"area_m2": 0.05, "in_band_area_fraction": 0.35},
                "ground": {"area_m2": 10.0}}}))
            self.assertEqual(read_wall_in_band(case), {"endplate": {"area": 0.05, "in_band": 0.35}})

    def test_generate_adds_the_wall_cells_step(self):
        study = _study()
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(sensitivity, "load_study", return_value=study):
            with contextlib.redirect_stdout(io.StringIO()):
                written = sensitivity.generate_study("endplate_t", only="cand", cases_root=Path(tmp))
            self.assertEqual(len(written), 1)
            case = written[0]
            self.assertTrue((case / "wall_cells.py").is_file())
            targets = json.loads((case / "wall_cell_targets.json").read_text())
            self.assertAlmostEqual(targets["endplate"], 1.5e-5)
            self.assertIn("python3 ./wall_cells.py", (case / "run.sh").read_text())
            cfg = json.loads((case / "case_config.json").read_text())
            self.assertEqual(cfg["layers"]["nSmoothThickness"], 5)
            self.assertEqual(sorted(read_part_patches(case)), ["endplate", "wing"])
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(read_part_patches(Path(tmp)), [])  # no case_config: nothing, not a guess



GLOBAL_THRESHOLDS = {
    "focus_patches": "parts",
    "guard_patches": "parts",
    "guard_each_patch": True,
    "focus_in_band_gain_pts": 5.0,
    "focus_any_patch_gain_pts": 10.0,
    "guard_in_band_drop_pts": 2.0,
    "max_cells_increase_pct": 25.0,
}


def _bluff(name, body, stilts, compare_to="control", **kw):
    """An Ahmed-like row: a large body and small stilts (1 % of the part area)."""
    row = {"name": name, "run": True, "compare_to": compare_to, "stack_fraction": 0.9, "first_layer": None,
           "cells": 1_000_000, "mesh_verdict": "bad", "mesh_fatal": [], "cap_reached": False,
           "parts": ["body", "stilts"],
           "wall_in_band": {"body": {"area": 0.99, "in_band": body}, "stilts": {"area": 0.01, "in_band": stilts}},
           "patch_layers": {}}
    row.update(kw)
    return row


class GlobalScreenTests(unittest.TestCase):
    """notes/global_layer_settings.md: every part guarded on its own, gain overall or on any part."""

    def _judge(self, *candidates):
        study = _study(thresholds=dict(GLOBAL_THRESHOLDS), benchmark="ahmed_25deg")
        report = summarise(study, {"name": "baseline", "run": False},
                           [_bluff("control", 0.80, 0.30, compare_to=None), *candidates])
        return {r["name"]: r for r in report["rows"]}

    def test_study_checks(self):
        self.assertEqual(check_study(_study(thresholds=dict(GLOBAL_THRESHOLDS))), [])
        bad = _study(thresholds=dict(GLOBAL_THRESHOLDS, guard_each_patch="yes"))
        self.assertTrue(any("guard_each_patch" in p for p in check_study(bad)))
        bad = _study(thresholds=dict(GLOBAL_THRESHOLDS, focus_patches="everything"))
        self.assertTrue(any("focus_patches" in p for p in check_study(bad)))
        only_any = {"focus_patches": "parts", "focus_any_patch_gain_pts": 10.0}
        self.assertTrue(any("wall_cells" in p for p in check_study(_study(thresholds=only_any, wall_cells=False))))

    def test_parts_resolve_per_row(self):
        row = _bluff("x", 0.8, 0.3)
        self.assertEqual(resolve_patches(row, "parts"), ["body", "stilts"])
        self.assertEqual(resolve_patches(row, ["wing"]), ["wing"])
        self.assertEqual(resolve_patches({}, "parts"), [])

    def test_small_part_cannot_hide_behind_a_large_one(self):
        rows = self._judge(_bluff("hidden_loss", 0.86, 0.20))  # body +6, stilts -10
        self.assertEqual(rows["hidden_loss"]["verdict"], "FAIL (guard in-band stilts -10.0 pts)")
        self.assertEqual(rows["hidden_loss"]["guard_in_band_change_pts"], {"body": 6.0, "stilts": -10.0})

    def test_gain_overall_or_on_any_one_part(self):
        rows = self._judge(_bluff("overall", 0.86, 0.30), _bluff("one_part", 0.80, 0.42),
                           _bluff("small", 0.83, 0.38), _bluff("edge", 0.79, 0.30))
        self.assertEqual(rows["overall"]["verdict"], "PASS")
        self.assertEqual(rows["one_part"]["verdict"], "PASS")  # stilts +12, overall +0.1
        self.assertEqual(rows["one_part"]["focus_best_patch_gain"], {"patch": "stilts", "pts": 12.0})
        self.assertEqual(rows["small"]["verdict"], "FAIL (no gain on body, stilts)")
        self.assertEqual(rows["edge"]["verdict"], "FAIL (no gain on body, stilts)")  # -1 point: no harm, no gain

    def test_missing_part_values(self):
        no_stilts = _bluff("no_stilts", 0.90, 0.50)
        del no_stilts["wall_in_band"]["stilts"]
        no_parts = _bluff("no_parts", 0.90, 0.50, parts=[])
        rows = self._judge(no_stilts, no_parts)
        self.assertTrue(rows["no_stilts"]["verdict"].startswith("FAIL (guard in-band missing (stilts)"))
        self.assertTrue(rows["no_parts"]["verdict"].startswith("FAIL (guard in-band missing"))


if __name__ == "__main__":
    unittest.main()
