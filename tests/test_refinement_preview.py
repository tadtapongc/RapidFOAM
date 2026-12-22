"""Studio preview of the refinement boxes and of the blockage-sized domain (/api/geometry/domain-box)."""

import asyncio
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from rapidfoam.config import effective_config
from rapidfoam.geometry.frontal import frontal_area
from rapidfoam.geometry.stl import write_stl
from rapidfoam.meshing.domain import compute_domain_box
from rapidfoam.web.routers import case as case_router
from rapidfoam.web.routers.case import api_geometry_domain_box
from rapidfoam.web.schemas import DomainBoxRequest
from rapidfoam.web.services import geometry as geometry_service
from tests.test_domain_blockage import box_triangles

FLOW = {"velocity": 20.0, "direction": "-z", "ground_mode": "moving"}


class RefinementPreviewTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "stl").mkdir()
        # A 0.4 m wide, 0.3 m tall, 1 m long block standing on the ground (y = 0), flow along -z.
        write_stl(self.root / "stl" / "car.stl", "car", box_triangles((-0.2, 0.0, -0.5), (0.2, 0.3, 0.5)))
        p = patch.object(case_router, "PROJECT_ROOT", self.root)
        p.start()
        self.addCleanup(p.stop)
        # Cleanups run last-first: background measurements finish before the folder is removed.
        self.addCleanup(geometry_service.wait_for_background_measurements)

    def preview(self, **cfg):
        cfg.setdefault("flow", FLOW)
        cfg.setdefault("stl_files", ["car.stl"])
        return asyncio.run(api_geometry_domain_box(DomainBoxRequest(config=cfg)))

    def settled(self, **cfg):
        """The reply once any background area measurement it started has finished."""
        self.preview(**cfg)
        geometry_service.wait_for_background_measurements()
        return self.preview(**cfg)

    def test_wake_boxes_come_with_level_and_cell_size(self):
        res = self.preview()
        ref = res["refinement"]
        names = {r["name"]: r for r in ref["regions"]}
        self.assertIn("nearWakeBox", names)
        self.assertIn("farWakeBox", names)
        base = ref["base_cell_size"]
        self.assertGreater(base, 0)
        for r in ref["regions"]:
            self.assertEqual(r["source"], "auto")
            self.assertAlmostEqual(r["cell_size"], base / 2 ** r["level"], places=6)
            self.assertTrue(all(lo < hi for lo, hi in zip(r["min"], r["max"])))
        self.assertTrue(ref["distance_shells"])
        # The boxes are clipped to the previewed domain (they may reach 1 cm past a ground
        # face on purpose, so the cells on the ground are inside them).
        dom = res["domain_box"]
        for r in ref["regions"]:
            for i in range(3):
                self.assertGreaterEqual(r["min"][i], dom["min"][i] - 0.0101)
                self.assertLessEqual(r["max"][i], dom["max"][i] + 0.0101)

    def test_user_boxes_are_marked_as_the_users(self):
        box = {"name": "rearWingBox", "min": [-0.1, 0.2, 0.3], "max": [0.1, 0.4, 0.6], "level": 4}
        for cfg in ({"mesh_params": {"extra_refinement_regions": [box]}},
                    {"overrides": {"mesh_params": {"extra_refinement_regions": [box]}}}):
            regions = {r["name"]: r for r in self.preview(**cfg)["refinement"]["regions"]}
            self.assertEqual(regions["rearWingBox"]["source"], "user")
            self.assertEqual(regions["rearWingBox"]["level"], 4)
            self.assertEqual(regions["rearWingBox"]["min"], box["min"])
            self.assertEqual(regions["nearWakeBox"]["source"], "auto")

    def test_ground_gap_box_is_previewed_from_the_parts(self):
        res = self.preview(mesh_params={"ground_gap": {"enabled": True}})
        regions = {r["name"]: r for r in res["refinement"]["regions"]}
        self.assertIn("groundGapBox", regions)
        self.assertEqual(regions["groundGapBox"]["source"], "auto")
        self.assertNotIn("groundGapBox", {r["name"] for r in self.preview()["refinement"]["regions"]})
        self.assertEqual(res["refinement"]["ground_gap_missing_parts"], [])

    def test_ground_gap_parts_not_loaded_are_reported(self):
        res = self.preview(mesh_params={"ground_gap": {"enabled": True, "parts": ["car", "stilts"]}})
        self.assertEqual(res["refinement"]["ground_gap_missing_parts"], ["stilts"])
        self.assertIn("groundGapBox", {r["name"] for r in res["refinement"]["regions"]})

    def test_domain_box_under_overrides_is_previewed(self):
        box = {"min": [0.0, 0.0, -9.0], "max": [2.0, 2.0, 9.0]}
        self.assertEqual(self.preview(overrides={"domain_box": box})["domain_box"], box)

    def test_blockage_sizes_the_previewed_domain_like_generation(self):
        # Regression: the Studio drew the factor-sized domain even with domain.blockage set.
        plain = self.settled()
        res = self.preview(domain={"blockage": 0.005})
        info = res["domain_blockage"]
        self.assertTrue(info["preview"])
        self.assertAlmostEqual(info["blockage"], 0.005, places=4)
        self.assertAlmostEqual(info["frontal_area"], 0.12, delta=0.12 * 0.01)
        self.assertGreater(res["domain_box"]["max"][0] - res["domain_box"]["min"][0],
                           plain["domain_box"]["max"][0] - plain["domain_box"]["min"][0])
        # Same box as generation computes from the same STL (small files are measured directly).
        merged = effective_config({"flow": FLOW, "domain": {"blockage": 0.005}})
        bounds = ([-0.2, 0.0, -0.5], [0.2, 0.3, 0.5])
        factor_box = compute_domain_box(merged, bounds)
        window = (-0.2, 0.2, max(0.0, factor_box["min"][1]), 0.3)
        area = frontal_area([self.root / "stl" / "car.stl"], (0, 1), window)
        expected = compute_domain_box(merged, bounds, frontal_area=area)
        for got, want in zip(res["domain_box"]["min"] + res["domain_box"]["max"], expected["min"] + expected["max"]):
            self.assertAlmostEqual(got, want, places=6)
        # Without a target the blockage of the factor-sized domain is still reported.
        info = plain["domain_blockage"]
        self.assertIsNone(info["target"])
        dom = plain["domain_box"]
        section = (dom["max"][0] - dom["min"][0]) * (dom["max"][1] - dom["min"][1])
        self.assertAlmostEqual(info["blockage"], info["frontal_area"] / section, places=5)
        self.assertGreater(info["blockage"], 0.005)

    def test_blockage_area_is_measured_once_per_file_version(self):
        from rapidfoam.geometry import frontal as frontal_mod

        with patch.object(frontal_mod, "frontal_area", wraps=frontal_mod.frontal_area) as spy:
            self.preview(domain={"blockage": 0.005})
            self.preview(domain={"blockage": 0.005})
            self.settled()  # the no-target readout of the same window: already measured
        self.assertEqual(spy.call_count, 1)
        # Kept on disk in generation's cache, so it outlives a Studio restart and generation reuses it.
        self.assertTrue((self.root / "cases" / ".cache" / "frontal_area.json").is_file())

    def test_area_is_the_full_stl_whatever_the_size(self):
        # Regression: files over 40 MiB were measured on their display copy (thin parts lost area).
        with patch("rapidfoam.web.routers.stl.PREVIEW_MIN_BYTES", 10), \
                patch("rapidfoam.web.routers.stl._display_preview") as build:
            res = self.settled()
        build.assert_not_called()
        window = (-0.2, 0.2, 0.0, 0.3)
        self.assertAlmostEqual(res["domain_blockage"]["frontal_area"],
                               round(frontal_area([self.root / "stl" / "car.stl"], (0, 1), window), 6), places=9)

    def test_no_target_returns_the_domain_at_once_and_measures_in_the_background(self):
        # Regression: a 30 MB car held the domain reply 12-16 s while its area was measured.
        gate = threading.Event()
        from rapidfoam.geometry import frontal as frontal_mod

        real = frontal_mod.frontal_area

        def slow(*args, **kwargs):
            gate.wait(10)
            return real(*args, **kwargs)

        with patch.object(frontal_mod, "frontal_area", side_effect=slow):
            first = self.preview()
            self.assertTrue(first["domain_box"])
            self.assertEqual(first["domain_blockage"], {"target": None, "frontal_area": None, "blockage": None,
                                                        "preview": True, "pending": True})
            self.assertTrue(self.preview()["domain_blockage"]["pending"], "still measuring: asked again")
            gate.set()
            geometry_service.wait_for_background_measurements()
        done = self.preview()["domain_blockage"]
        self.assertNotIn("pending", done)
        self.assertGreater(done["frontal_area"], 0)
        self.assertEqual(first["domain_box"], self.preview()["domain_box"], "the box never waited for the area")

    def test_studio_and_generation_share_the_measurement(self):
        from rapidfoam.casegen.builder import build_case_from_dict
        from rapidfoam.geometry import frontal as frontal_mod

        studio = self.preview(domain={"blockage": 0.005})
        with patch.object(frontal_mod, "frontal_area", side_effect=AssertionError("measured twice")):
            case = build_case_from_dict({"case_name": "c", "stl_files": ["car.stl"], "flow": FLOW,
                                         "domain": {"blockage": 0.005}}, self.root, reporter=lambda _: None)
        cfg = json.loads((case / "case_config.json").read_text(encoding="utf-8"))
        self.assertEqual(cfg["domain_box"], studio["domain_box"])
        self.assertEqual(cfg["domain_blockage"]["frontal_area"], studio["domain_blockage"]["frontal_area"])

    def test_blockage_without_local_stl_says_so(self):
        res = self.preview(stl_files=[], domain={"blockage": 0.005})
        self.assertIsNone(res["domain_blockage"]["blockage"])
        self.assertIn("no local STL", res["domain_blockage"]["note"])
        self.assertIsNone(self.preview(stl_files=[])["domain_blockage"])


if __name__ == "__main__":
    unittest.main()


class PreviewSkipsFullAnalysisTest(unittest.TestCase):
    """The preview reads the whole STL only for the options that use its edge or angle statistics."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "stl").mkdir()
        write_stl(self.root / "stl" / "car.stl", "car", box_triangles((-0.2, 0.0, -0.5), (0.2, 0.3, 0.5)))
        write_stl(self.root / "stl" / "wing.stl", "wing", box_triangles((-0.3, 0.05, -0.9), (0.3, 0.08, -0.7)))
        p = patch.object(case_router, "PROJECT_ROOT", self.root)
        p.start()
        self.addCleanup(p.stop)
        # Cleanups run last-first: background measurements finish before the folder is removed.
        self.addCleanup(geometry_service.wait_for_background_measurements)
        case_router._analysis_cache.clear()
        self.full_reads = []
        real = case_router._analyze_cached

        def counting(path):
            self.full_reads.append(Path(path).name)
            return real(path)

        p2 = patch.object(case_router, "_analyze_cached", side_effect=counting)
        p2.start()
        self.addCleanup(p2.stop)

    def preview(self, **cfg):
        cfg.setdefault("flow", FLOW)
        cfg.setdefault("stl_files", ["car.stl", "wing.stl"])
        return asyncio.run(api_geometry_domain_box(DomainBoxRequest(config=cfg)))

    def settled(self, **cfg):
        self.preview(**cfg)
        geometry_service.wait_for_background_measurements()
        return self.preview(**cfg)

    def test_default_config_does_not_read_the_full_files(self):
        self.preview()
        self.assertEqual(self.full_reads, [])

    def test_skipped_preview_matches_the_full_analysis(self):
        for extra in ({}, {"domain": {"blockage": 0.005}}, {"mesh_params": {"grading": "core"}}):
            with self.subTest(extra=extra):
                skipped = self.settled(**extra)
                with patch.object(case_router, "_needs_stl_statistics", return_value=True):
                    full = self.preview(**extra)
                self.assertTrue(skipped["domain_box"] and skipped["refinement"]["regions"])
                self.assertEqual(skipped, full)

    def test_auto_size_and_auto_feature_angle_still_read_the_full_files(self):
        for cfg in ({"mesh_params": {"auto_size": True}},
                    {"mesh_params": {"auto_feature_angle": True}},
                    {"overrides": {"mesh_params": {"auto_feature_angle": True}}}):
            with self.subTest(cfg=cfg):
                self.full_reads.clear()
                self.preview(**cfg)
                self.assertEqual(sorted(self.full_reads), ["car.stl", "wing.stl"])
