"""Domain sized by blockage (``domain.blockage``) and relative wake-box floors.

Both are opt-in (off by default) for the preset study (`mesh_setting_from_zero.md` §3.2, §3.4):
the side and top walls move out until frontal area / cross-section ≤ ``domain.blockage``, and
``mesh_params.wake_padding_floors: "relative"`` reads the wake boxes' smallest side/top padding as
multiples of the flow-direction length instead of metres.
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from rapidfoam.casegen.builder import build_case_from_dict
from rapidfoam.config import effective_config, validate
from rapidfoam.geometry import frontal as frontal_mod
from rapidfoam.geometry.frontal import cached_frontal_area, frontal_area
from rapidfoam.geometry.stl import write_stl
from rapidfoam.meshing.domain import blockage_clearance, compute_domain_box
from rapidfoam.meshing.params import WAKE_PADDING_FLOORS


def box_triangles(lo, hi):
    """The 12 triangles of an axis-aligned box."""
    (x0, y0, z0), (x1, y1, z1) = lo, hi
    c = [(x, y, z) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)]
    quads = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    tris = []
    for a, b, d, e in quads:
        tris.append(((0.0, 0.0, 0.0), c[a], c[b], c[d]))
        tris.append(((0.0, 0.0, 0.0), c[a], c[d], c[e]))
    return tris


def _section(box, lat=0, up=1):
    return (box["max"][lat] - box["min"][lat]) * (box["max"][up] - box["min"][up])


class BlockageClearanceTest(unittest.TestCase):
    def test_clearance_solves_the_cross_section(self):
        for padded in ((1, 1), (2, 1), (1, 2), (2, 2)):
            p = blockage_clearance((0.4, 0.3), padded, 12.0)
            self.assertAlmostEqual((0.4 + padded[0] * p) * (0.3 + padded[1] * p), 12.0, places=9)

    def test_body_already_filling_the_target_needs_no_clearance(self):
        self.assertEqual(blockage_clearance((2.0, 3.0), (2, 2), 5.0), 0.0)


class DomainBoxBlockageTest(unittest.TestCase):
    """Default frame: flow -z, up +y, symmetry at x = 0 (-x face), ground at -y."""

    BOUNDS = ((0.0, 0.0, 0.0), (0.2, 0.3, 1.0))

    def cfg(self, **domain):
        return effective_config({"stl_files": ["body.stl"], "domain": domain})

    def test_off_by_default_and_area_alone_changes_nothing(self):
        plain = compute_domain_box(self.cfg(), self.BOUNDS)
        self.assertEqual(compute_domain_box(self.cfg(), self.BOUNDS, frontal_area=0.06), plain)

    def test_half_model_on_the_ground_meets_the_target(self):
        cfg = self.cfg(blockage=0.005)
        plain = compute_domain_box(self.cfg(), self.BOUNDS)
        box = compute_domain_box(cfg, self.BOUNDS, frontal_area=0.06)
        self.assertAlmostEqual(0.06 / _section(box), 0.005, delta=0.00001)
        # Symmetry plane and ground stay; only the +x side wall and the roof move, by the same clearance.
        self.assertEqual(box["min"][0], 0.0)
        self.assertEqual(box["min"][1], plain["min"][1])
        self.assertAlmostEqual(box["max"][0] - 0.2, box["max"][1] - 0.3, places=3)
        # The flow axis is untouched.
        self.assertEqual((box["min"][2], box["max"][2]), (plain["min"][2], plain["max"][2]))

    def test_walls_only_move_out(self):
        plain = compute_domain_box(self.cfg(), self.BOUNDS)
        loose = compute_domain_box(self.cfg(blockage=0.2), self.BOUNDS, frontal_area=0.06)
        self.assertEqual(loose, plain)

    def test_free_air_pads_all_four_walls(self):
        cfg = effective_config({
            "stl_files": ["wing.stl"], "domain": {"blockage": 0.001},
            "flow": {"ground_mode": "slip"},
            "domain_faces": {"-x": "walls", "+x": "walls", "-y": "walls", "+y": "walls",
                             "-z": "outlet", "+z": "inlet"},
        })
        bounds = ((-0.5, -0.05, 0.0), (0.5, 0.05, 0.3))
        box = compute_domain_box(cfg, bounds, frontal_area=0.1)  # factor box alone gives 0.4 %
        self.assertAlmostEqual(0.1 / _section(box), 0.001, delta=0.000002)
        self.assertAlmostEqual(-0.5 - box["min"][0], box["max"][0] - 0.5, places=3)
        self.assertAlmostEqual(-0.05 - box["min"][1], box["max"][1] - 0.05, places=3)


class FrontalAreaTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def stl(self, name, lo, hi):
        path = self.root / f"{name}.stl"
        write_stl(path, name, box_triangles(lo, hi))
        return path

    def test_box_area_and_overlap_counted_once(self):
        a = self.stl("a", (0, 0, 0), (0.4, 0.3, 1.0))
        b = self.stl("b", (0.1, 0.1, 0.2), (0.3, 0.2, 0.5))  # hidden behind a in the front view
        area = frontal_area([a, b], (0, 1), (0.0, 0.4, 0.0, 0.3))
        self.assertAlmostEqual(area, 0.12, delta=0.12 * 0.005)

    def test_window_clips_the_area(self):
        a = self.stl("a", (-0.2, 0, 0), (0.2, 0.3, 1.0))  # full-width body cut at x = 0
        self.assertAlmostEqual(frontal_area([a], (0, 1), (0.0, 0.2, 0.0, 0.3)), 0.06, delta=0.06 * 0.005)

    def test_disjoint_parts_add(self):
        a = self.stl("a", (0, 0, 0), (0.1, 0.1, 1.0))
        b = self.stl("b", (0.3, 0, 0), (0.4, 0.1, 1.0))
        self.assertAlmostEqual(frontal_area([a, b], (0, 1), (0.0, 0.4, 0.0, 0.1)), 0.02, delta=0.02 * 0.01)


def _reference_mask(tris, na, nb):
    """The per-pixel rasteriser frontal_area used until 2026-12-15, kept as the definition of the pixels."""
    import math

    mask = bytearray(na * nb)
    for (x0, y0), (x1, y1), (x2, y2) in tris:
        i_lo = max(0, math.ceil(min(x0, x1, x2) - 0.5))
        i_hi = min(na - 1, math.floor(max(x0, x1, x2) - 0.5))
        if i_lo > i_hi:
            continue
        j_lo = max(0, math.ceil(min(y0, y1, y2) - 0.5))
        j_hi = min(nb - 1, math.floor(max(y0, y1, y2) - 0.5))
        if j_lo > j_hi:
            continue
        det = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
        if det == 0.0:
            continue
        for i in range(i_lo, i_hi + 1):
            px = i + 0.5 - x2
            for j in range(j_lo, j_hi + 1):
                py = j + 0.5 - y2
                l1 = ((y1 - y2) * px + (x2 - x1) * py) / det
                if l1 < 0.0:
                    continue
                l2 = ((y2 - y0) * px + (x0 - x2) * py) / det
                if l2 >= 0.0 and l1 + l2 <= 1.0:
                    mask[i * nb + j] = 1
    return mask


class StripRasterTest(unittest.TestCase):
    """Column strips set exactly the pixels the per-pixel test picks (identical blockage domains)."""

    NA, NB = 61, 47

    def _strips(self, tris):
        mask = bytearray(self.NA * self.NB)
        ones = b"\x01" * self.NB
        for (x0, y0), (x1, y1), (x2, y2) in tris:
            frontal_mod._fill_triangle(mask, self.NA, self.NB, ones, x0, y0, x1, y1, x2, y2)
        return mask

    def _check(self, tris):
        for k, tri in enumerate(tris):  # one at a time, so a mismatch names its triangle
            got, want = self._strips([tri]), _reference_mask([tri], self.NA, self.NB)
            if got != want:
                self.fail(f"triangle {k} {tri}: strips {got.count(1)} px, per-pixel {want.count(1)} px")

    def test_random_triangles_large_small_and_thin(self):
        import random

        rnd = random.Random(20261215)
        tris = []
        for _ in range(1500):
            span = rnd.choice((0.3, 2.0, 15.0, 80.0))
            cx, cy = rnd.uniform(-10, 70), rnd.uniform(-10, 57)
            tris.append(tuple((cx + rnd.uniform(-span, span), cy + rnd.uniform(-span, span)) for _ in range(3)))
        for _ in range(500):  # slivers: a long edge and a third vertex just off it
            (ax, ay), (bx, by) = [(rnd.uniform(-5, 66), rnd.uniform(-5, 52)) for _ in range(2)]
            t = rnd.random()
            off = rnd.choice((1e-9, 1e-4, 0.05, 0.6))
            tris.append(((ax, ay), (bx, by), (ax + t * (bx - ax) + off, ay + t * (by - ay) - off)))
        self._check(tris)

    def test_vertices_on_pixel_centres_and_edges(self):
        import random

        rnd = random.Random(7)
        # Halves and quarters put vertices and whole edges exactly through pixel centres (k + 0.5) and
        # pixel boundaries: the ties a rounding difference would show up on.
        grid = [k / 4 for k in range(-8, 4 * 62)]
        tris = []
        for _ in range(3000):
            tris.append(tuple((rnd.choice(grid), rnd.choice(grid[:4 * 50])) for _ in range(3)))
        tris += [((0.5, 0.5), (40.5, 0.5), (0.5, 30.5)), ((40.5, 30.5), (40.5, 0.5), (0.5, 30.5)),
                 ((3.5, -2.0), (3.5, 60.0), (9.25, 20.0)), ((-3, 5.5), (70, 5.5), (20, 5.5)),
                 ((0, 0), (61, 0), (0, 47)), ((-100, -100), (200, -100), (-100, 200))]
        self._check(tris)

    def test_frontal_area_of_a_real_file_is_unchanged(self):
        import math

        with tempfile.TemporaryDirectory() as tmp:
            stl = Path(tmp) / "body.stl"
            tris = box_triangles((-0.31, 0.0, -1.2), (0.47, 0.83, 1.1)) + \
                box_triangles((0.2, 0.1, 0.0), (0.9, 0.5, 0.4))
            write_stl(stl, "body", tris)
            window = (-0.5, 0.95, -0.05, 0.9)
            mask, h = frontal_mod.frontal_mask([stl], (0, 1), window, 400)
            na = max(1, math.ceil((window[1] - window[0]) / h))
            nb = max(1, math.ceil((window[3] - window[2]) / h))
            proj = []
            for _n, a, b, c in tris:
                proj.append(tuple(((v[0] - window[0]) / h, (v[1] - window[2]) / h) for v in (a, b, c)))
            self.assertEqual(mask, _reference_mask(proj, na, nb))
            self.assertEqual(frontal_area([stl], (0, 1), window, 400), mask.count(1) * h * h)


class FrontalAreaCacheTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.stl = self.root / "a.stl"
        write_stl(self.stl, "a", box_triangles((0, 0, 0), (0.4, 0.3, 1.0)))
        self.cache = self.root / "cache" / "frontal_area.json"
        self.calls = 0
        real = frontal_mod.frontal_area

        def counting(*args, **kwargs):
            self.calls += 1
            return real(*args, **kwargs)

        frontal_mod.frontal_area = counting
        self.addCleanup(setattr, frontal_mod, "frontal_area", real)

    def area(self, window=(0.0, 0.4, 0.0, 0.3)):
        return cached_frontal_area([self.stl], (0, 1), window, self.cache)

    def test_second_call_reads_the_cache(self):
        first = self.area()
        self.assertEqual((self.area(), self.calls), (first, 1))
        self.assertTrue(self.cache.is_file())

    def test_changed_file_or_window_is_measured_again(self):
        self.area()
        self.area(window=(0.0, 0.2, 0.0, 0.3))
        self.assertEqual(self.calls, 2)
        write_stl(self.stl, "a", box_triangles((0, 0, 0), (0.2, 0.3, 1.0)))
        import os
        st = self.stl.stat()
        os.utime(self.stl, ns=(st.st_atime_ns, st.st_mtime_ns + 10_000_000))
        self.assertAlmostEqual(self.area(), 0.06, delta=0.06 * 0.005)
        self.assertEqual(self.calls, 3)

    def test_unreadable_cache_is_ignored(self):
        self.cache.parent.mkdir(parents=True)
        self.cache.write_text("not json", encoding="utf-8")
        self.assertAlmostEqual(self.area(), 0.12, delta=0.12 * 0.005)
        self.assertEqual(self.calls, 1)


class BuilderTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        # Half body against the symmetry plane x = 0, 2 m long along the flow.
        write_stl(self.root / "stl" / "body.stl", "body", box_triangles((0.0, 0.05, 0.0), (0.2, 0.35, 2.0)))

    def build(self, **extra):
        raw = {"case_name": "blk", "stl_files": ["body.stl"], "fidelity": "fast",
               "flow": {"velocity": 20.0, "direction": "-z"}, **extra}
        case = build_case_from_dict(raw, self.root, reporter=lambda _: None)
        return json.loads((case / "case_config.json").read_text(encoding="utf-8"))

    def test_generation_meets_the_target_and_records_it(self):
        cfg = self.build(domain={"blockage": 0.005})
        info = cfg["domain_blockage"]
        self.assertAlmostEqual(info["frontal_area"], 0.06, delta=0.06 * 0.005)
        self.assertLessEqual(info["blockage"], 0.005 * 1.0001)
        self.assertAlmostEqual(info["blockage"], 0.005, delta=0.00005)

    def test_off_by_default(self):
        self.assertNotIn("domain_blockage", self.build())

    def test_relative_wake_floors_scale_with_flow_length(self):
        def near_side(cfg):
            regions = {r["name"]: r for r in cfg["mesh_params"]["refinement_regions"]}
            return regions["nearWakeBox"]["max"][0] - 0.2, regions["farWakeBox"]["max"][0] - 0.2

        absolute = near_side(self.build())
        relative = near_side(self.build(mesh_params={"wake_padding_floors": "relative"}))
        # The body (0.2 m wide) is narrow enough that the floors set the padding; L_f = 2 m.
        self.assertAlmostEqual(absolute[0], WAKE_PADDING_FLOORS["near_lateral"], places=3)
        self.assertAlmostEqual(relative[0], 2.0 * WAKE_PADDING_FLOORS["near_lateral"], places=3)
        self.assertAlmostEqual(relative[1], 2.0 * WAKE_PADDING_FLOORS["far_lateral"], places=3)


class ValidationTest(unittest.TestCase):
    def errors(self, raw):
        cfg = effective_config({"stl_files": ["body.stl"], **raw})
        return validate(cfg, Path("."), stl_paths={"body": Path(__file__)})

    def test_bad_values_are_refused(self):
        for value in (0, -0.01, 0.5, "0.5 %", True):
            errors, _ = self.errors({"domain": {"blockage": value}})
            self.assertTrue(any("domain.blockage" in e for e in errors), value)
        errors, _ = self.errors({"mesh_params": {"wake_padding_floors": "metres"}})
        self.assertTrue(any("wake_padding_floors" in e for e in errors))

    def test_good_values_pass_and_an_explicit_box_warns(self):
        errors, _ = self.errors({"domain": {"blockage": 0.005}, "mesh_params": {"wake_padding_floors": "relative"}})
        self.assertFalse([e for e in errors if "blockage" in e or "wake_padding" in e])
        _, warnings = self.errors({"domain": {"blockage": 0.005},
                                   "domain_box": {"min": [0, 0, -5], "max": [2, 2, 5]}})
        self.assertTrue(any("domain.blockage is ignored" in w for w in warnings))


if __name__ == "__main__":
    unittest.main()
