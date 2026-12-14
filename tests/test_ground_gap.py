"""Tests for the opt-in ground-gap refinement box (meshing/ground_gap.py)."""

import json
import tempfile
import unittest
from pathlib import Path

from rapidfoam.casegen.builder import CaseGenerationError, build_case_from_dict
from rapidfoam.config import effective_config, validate
from rapidfoam.geometry.stl import write_stl
from rapidfoam.meshing.ground_gap import (
    GROUND_GAP_DEFAULTS,
    LATERAL_PAD_FRACTION,
    REGION_NAME,
    ground_gap_region,
    underside_heights,
)

# Default frame: flow -z, up +y, lateral x.
FLOW, LAT, UP = 2, 0, 1


def box_tris(lo, hi):
    """Closed axis-aligned box as 12 triangles (normals unused by the code under test)."""
    x0, y0, z0 = lo
    x1, y1, z1 = hi
    p = [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
         (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]
    faces = [(0, 1, 2, 3), (4, 5, 6, 7), (0, 1, 5, 4), (3, 2, 6, 7), (0, 3, 7, 4), (1, 2, 6, 5)]
    n = (0.0, 0.0, 0.0)
    tris = []
    for a, b, c, d in faces:
        tris.append((n, p[a], p[b], p[c]))
        tris.append((n, p[a], p[c], p[d]))
    return tris


def ramp_tris(x0, x1, z_front, z_rear, y_front, y_rear, top):
    """Body whose underside rises linearly from y_front at z_front to y_rear at z_rear."""
    n = (0.0, 0.0, 0.0)
    a, b = (x0, y_front, z_front), (x1, y_front, z_front)
    c, d = (x1, y_rear, z_rear), (x0, y_rear, z_rear)
    tris = [(n, a, b, c), (n, a, c, d)]  # underside
    tris += box_tris((x0, top - 0.01, min(z_front, z_rear)), (x1, top, max(z_front, z_rear)))  # lid
    return tris


def region(parts, **kw):
    settings = dict(GROUND_GAP_DEFAULTS, enabled=True)
    settings.update(kw.pop("settings", {}))
    args = dict(flow_idx=FLOW, lat_idx=LAT, up_idx=UP, ground_plane=0.0, box_bottom=-0.01,
                symmetry_coord=None, default_level=4)
    args.update(kw)
    return ground_gap_region(settings, parts, **args)


class UndersideTest(unittest.TestCase):
    def test_flat_underside_found_in_every_covered_column(self):
        tris = box_tris((-0.2, 0.05, -1.0), (0.2, 0.3, 0.0))
        h = underside_heights(tris, FLOW, LAT, UP, (-0.2, 0.05, -1.0), (0.2, 0.3, 0.0), (8, 4))
        self.assertEqual(len(h), 32)
        for v in h:
            self.assertAlmostEqual(v, 0.05)

    def test_columns_outside_the_body_are_skipped(self):
        tris = box_tris((-0.1, 0.05, -0.5), (0.1, 0.3, 0.0))
        h = underside_heights(tris, FLOW, LAT, UP, (-0.2, 0.0, -1.0), (0.2, 0.3, 0.0), (8, 4))
        self.assertEqual(len(h), 4 * 2)  # half the flow columns, half the lateral columns

    def test_rising_underside_spans_its_range(self):
        tris = ramp_tris(-0.2, 0.2, -1.0, 0.0, 0.02, 0.12, 0.4)
        h = underside_heights(tris, FLOW, LAT, UP, (-0.2, 0.0, -1.0), (0.2, 0.4, 0.0), (20, 2))
        self.assertAlmostEqual(min(h), 0.0225, places=6)
        self.assertAlmostEqual(max(h), 0.1175, places=6)


class RegionTest(unittest.TestCase):
    def test_box_spans_parts_and_reaches_ground(self):
        reg, info = region({"body": box_tris((-0.2, 0.05, -1.0), (0.2, 0.3, 0.0))})
        self.assertTrue(info["applied"])
        self.assertEqual(reg["name"], REGION_NAME)
        self.assertEqual(reg["level"], 4)
        self.assertAlmostEqual(reg["min"][UP], -0.01)
        self.assertAlmostEqual(reg["max"][UP], 0.05)
        self.assertAlmostEqual(reg["min"][FLOW], -1.0)
        self.assertAlmostEqual(reg["max"][FLOW], 0.0)
        pad = LATERAL_PAD_FRACTION * 0.4
        self.assertAlmostEqual(reg["min"][LAT], -0.2 - pad)
        self.assertAlmostEqual(reg["max"][LAT], 0.2 + pad)
        self.assertAlmostEqual(info["min_gap"], 0.05)

    def test_free_air_body_gets_no_box(self):
        # Tyrrell freestream: 0.75 m above the ground on a 0.25 m flow length.
        reg, info = region({"wing": box_tris((0.0, 0.75, -0.25), (0.55, 0.8, 0.0))})
        self.assertIsNone(reg)
        self.assertFalse(info["applied"])
        self.assertIn("max_gap_ratio", info["reason"])

    def test_top_follows_a_rising_underside(self):
        reg, info = region({"body": ramp_tris(-0.2, 0.2, -1.0, 0.0, 0.02, 0.12, 0.4)},
                           settings={"grid": [20, 2]})
        self.assertAlmostEqual(reg["max"][UP], 0.1175, places=6)
        self.assertFalse(info["capped"])

    def test_top_is_capped_by_body_height(self):
        reg, info = region({"body": ramp_tris(-0.2, 0.2, -1.0, 0.0, 0.02, 0.12, 0.4)},
                           settings={"grid": [20, 2], "height_cap_ratio": 0.1})
        # lowest underside 0.0225 + 0.1 x parts height (0.4 - 0.02)
        self.assertAlmostEqual(reg["max"][UP], 0.0225 + 0.1 * 0.38, places=6)
        self.assertTrue(info["capped"])

    def test_symmetry_plane_clips_the_lateral_extent(self):
        reg, _ = region({"body": box_tris((0.0, 0.05, -1.0), (0.2, 0.3, 0.0))}, symmetry_coord=0.0)
        self.assertAlmostEqual(reg["min"][LAT], 0.0)

    def test_explicit_level_wins(self):
        reg, _ = region({"body": box_tris((-0.2, 0.05, -1.0), (0.2, 0.3, 0.0))}, settings={"level": 6})
        self.assertEqual(reg["level"], 6)

    def test_support_left_out_keeps_body_underside(self):
        body = box_tris((-0.2, 0.05, -1.0), (0.2, 0.3, 0.0))
        stilt = box_tris((-0.02, 0.0, -0.52), (0.02, 0.05, -0.48))
        reg_body, info_body = region({"body": body})
        reg_both, info_both = region({"body": body, "stilt": stilt})
        self.assertAlmostEqual(info_body["min_gap"], 0.05)
        self.assertAlmostEqual(info_both["min_gap"], 0.0)
        # Even with the stilt the top stays at the body's underside (highest column).
        self.assertAlmostEqual(reg_both["max"][UP], 0.05)


def _raw(ground_gap, *, ground_mode="moving"):
    return {
        "case_name": "gg_case",
        "fidelity": "fast",
        "flow": {"velocity": 20.0, "direction": "-z", "ground_mode": ground_mode},
        "outputs": {"drag_axis": "-z", "downforce_axis": "-y"},
        "ground_plane": 0.0,
        "mesh_params": {"ground_gap": ground_gap},
    }


class BuildTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.body = self.root / "ext" / "body.stl"
        self.stilt = self.root / "ext" / "stilt.stl"
        self.body.parent.mkdir(parents=True)
        write_stl(self.body, "body", box_tris((-0.2, 0.05, -1.0), (0.2, 0.3, 0.0)))
        write_stl(self.stilt, "stilt", box_tris((-0.02, 0.0, -0.52), (0.02, 0.05, -0.48)))
        self.paths = {"body": self.body, "stilt": self.stilt}

    def _build(self, gg, **kw):
        return build_case_from_dict(_raw(gg, **kw), self.root, stl_paths=self.paths, reporter=lambda _: None)

    def test_enabled_box_reaches_snappy_dict_and_snapshot(self):
        case = self._build({"enabled": True, "parts": ["body"], "level": 4})
        snappy = (case / "system" / "snappyHexMeshDict").read_text(encoding="utf-8")
        self.assertIn(REGION_NAME, snappy)
        self.assertIn(f"{REGION_NAME} {{ mode inside; levels ((1e15 4)); }}", snappy)
        cfg = json.loads((case / "case_config.json").read_text(encoding="utf-8"))
        info = cfg["mesh_params"]["ground_gap_info"]
        self.assertTrue(info["applied"])
        self.assertEqual(info["parts"], ["body"])

    def test_disabled_by_default(self):
        case = build_case_from_dict(_raw(None), self.root, stl_paths=self.paths, reporter=lambda _: None)
        snappy = (case / "system" / "snappyHexMeshDict").read_text(encoding="utf-8")
        self.assertNotIn(REGION_NAME, snappy)
        cfg = json.loads((case / "case_config.json").read_text(encoding="utf-8"))
        self.assertNotIn("ground_gap_info", cfg["mesh_params"])

    def test_unknown_part_is_an_error(self):
        with self.assertRaises(CaseGenerationError) as ctx:
            self._build({"enabled": True, "parts": ["nope"]})
        self.assertIn("nope", str(ctx.exception))

    def test_free_air_case_records_why_no_box(self):
        raw = _raw({"enabled": True, "parts": ["body"]}, ground_mode="slip")
        raw.pop("ground_plane")  # a slip floor is a wall, not a ground patch
        case = build_case_from_dict(raw, self.root, stl_paths=self.paths, reporter=lambda _: None)
        cfg = json.loads((case / "case_config.json").read_text(encoding="utf-8"))
        self.assertFalse(cfg["mesh_params"]["ground_gap_info"]["applied"])


class ValidationTest(unittest.TestCase):
    def _errors(self, gg):
        errors, _ = validate(effective_config({"mesh_params": {"ground_gap": gg}}), Path("."))
        return [e for e in errors if "ground_gap" in e]

    def test_valid_section(self):
        self.assertEqual(self._errors({"enabled": True, "level": 4, "parts": ["body"],
                                       "max_gap_ratio": 0.5, "height_cap_ratio": 0.3, "grid": [64, 32]}), [])

    def test_bad_values(self):
        for gg in ({"enabled": "yes"}, {"level": -1}, {"parts": []}, {"max_gap_ratio": 0},
                   {"height_cap_ratio": 2}, {"grid": [0, 4]}, {"typo": 1}, "on"):
            with self.subTest(gg=gg):
                self.assertTrue(self._errors(gg))


if __name__ == "__main__":
    unittest.main()
