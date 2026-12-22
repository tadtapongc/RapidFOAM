"""Tests for the opt-in wheel treatment: rotating wheels, tyre contact plinths, moving belt.

Covers ``core/wheels.py``, ``geometry/contact.py``, ``casegen/wheels.py``, the belt split in
``meshing/writers/split_ground.py`` and their validation, in the default FSAE half-model
frame (flow -z, up +y, symmetry x = 0) and a full model with flow +x, up +z.
"""

from __future__ import annotations

import json
import math
import re
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from rapidfoam.casegen.builder import CaseGenerationError, build_case_from_dict
from rapidfoam.casegen.wheels import contact_refinement_level
from rapidfoam.config import effective_config, validate
from rapidfoam.core.wheels import force_patches, rolling_axis, wheel_motion
from rapidfoam.geometry.contact import cluster_segments, contact_plinths, convex_hull, prism_triangles
from rapidfoam.geometry.stl import write_stl

QUIET = {"reporter": lambda _msg: None}


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _tyre_triangles(centre, radius, width, flow_idx, lat_idx, up_idx, n=96):
    """Closed cylinder (axis along the lateral axis) as STL triangles."""

    def point(theta, side):
        v = [0.0, 0.0, 0.0]
        v[flow_idx] = centre[flow_idx] + radius * math.cos(theta)
        v[up_idx] = centre[up_idx] + radius * math.sin(theta)
        v[lat_idx] = centre[lat_idx] + side * width / 2.0
        return tuple(v)

    tris = []
    caps = [tuple(centre[i] + (width / 2.0 * s if i == lat_idx else 0.0) for i in range(3)) for s in (-1, 1)]
    for k in range(n):
        t0, t1 = 2 * math.pi * k / n, 2 * math.pi * (k + 1) / n
        a0, a1, b0, b1 = point(t0, -1), point(t1, -1), point(t0, 1), point(t1, 1)
        tris += [(a0, a1, b1), (a0, b1, b0), (caps[0], a1, a0), (caps[1], b0, b1)]
    return [((0.0, 0.0, 0.0), a, b, c) for a, b, c in tris]


def _box_triangles(lo, hi):
    hull = [(lo[0], lo[1]), (hi[0], lo[1]), (hi[0], hi[1]), (lo[0], hi[1])]
    return prism_triangles(hull, (0, 1), 2, lo[2], hi[2])


def _patch_block(text, patch):
    match = re.search(rf"^\s*{re.escape(patch)}\s*\{{([^}}]*)\}}", text, re.MULTILINE)
    return match.group(1) if match else ""


def _vector(text, key):
    match = re.search(rf"{key}\s+\(([^)]+)\);", text)
    return [float(v) for v in match.group(1).split()]


def _contact_velocity(block, contact_point):
    """Velocity rotatingWallVelocity gives at *contact_point*: omega * axis x (r - origin)."""
    origin = _vector(block, "origin")
    axis = _vector(block, "axis")
    omega = float(re.search(r"omega\s+([-0-9.eE+]+);", block).group(1))
    norm = math.sqrt(sum(a * a for a in axis))
    r = [contact_point[i] - origin[i] for i in range(3)]
    return [omega * c for c in _cross([a / norm for a in axis], r)]


class RollingKinematicsTest(unittest.TestCase):
    """omega and axis make the tread at the contact move with the ground (U along the flow)."""

    def _cfg(self, direction, down):
        return effective_config({
            "case_name": "k", "stl_files": ["w.stl"],
            "flow": {"velocity": 20.0, "direction": direction},
            "outputs": {"drag_axis": direction, "downforce_axis": down},
            "wheels": {"parts": ["w"]},
        })

    def test_rolling_axis_for_both_frames(self):
        self.assertEqual(rolling_axis(self._cfg("-z", "-y")), (1.0, 0.0, 0.0))
        self.assertEqual(rolling_axis(self._cfg("+x", "-z")), (0.0, -1.0, 0.0))

    def test_contact_point_moves_with_ground_for_derived_and_explicit_axes(self):
        for direction, down, flow_idx, up_idx in (("-z", "-y", 2, 1), ("+x", "-z", 0, 2), ("+y", "-x", 1, 0)):
            sign = -1.0 if direction.startswith("-") else 1.0
            lat_idx = 3 - flow_idx - up_idx
            lat_axis = [0.0, 0.0, 0.0]
            lat_axis[lat_idx] = 1.0
            for axis in (None, lat_axis, [-v for v in lat_axis]):
                with self.subTest(direction=direction, axis=axis):
                    cfg = self._cfg(direction, down)
                    if axis is not None:
                        cfg["wheels"]["parts"] = [{"stl": "w", "axis": axis}]
                    lo, hi = [0.0, 0.0, 0.0], [0.0, 0.0, 0.0]
                    lo[flow_idx], hi[flow_idx] = 1.0, 1.5
                    lo[up_idx], hi[up_idx] = 0.0, 0.5
                    lo[lat_idx], hi[lat_idx] = 0.6, 0.8
                    (motion,) = wheel_motion(cfg, {"w": (lo, hi)})
                    self.assertAlmostEqual(motion["radius"], 0.25)
                    self.assertAlmostEqual(abs(motion["omega"]), 20.0 / 0.25)
                    contact = list(motion["origin"])
                    contact[up_idx] -= motion["radius"]
                    vel = [motion["omega"] * c for c in _cross(motion["axis"], [
                        contact[i] - motion["origin"][i] for i in range(3)])]
                    expected = [0.0, 0.0, 0.0]
                    expected[flow_idx] = 20.0 * sign
                    for got, want in zip(vel, expected):
                        self.assertAlmostEqual(got, want, places=9)

    def test_bbox_of_several_wheels_is_rejected(self):
        cfg = self._cfg("-z", "-y")
        with self.assertRaisesRegex(ValueError, "does not look like one wheel"):
            wheel_motion(cfg, {"w": ((0.6, 0.0, -2.0), (0.8, 0.5, 0.0))})
        cfg["wheels"]["parts"] = [{"stl": "w", "centre": [0.7, 0.25, -1.75], "radius": 0.25}]
        (motion,) = wheel_motion(cfg, {"w": ((0.6, 0.0, -2.0), (0.8, 0.5, 0.0))})
        self.assertEqual(motion["origin"], [0.7, 0.25, -1.75])

    def test_static_parts_have_no_motion(self):
        cfg = self._cfg("-z", "-y")
        cfg["wheels"]["parts"] = [{"stl": "w", "rotating": False}]
        self.assertEqual(wheel_motion(cfg, {"w": ((0, 0, 0), (1, 1, 1))}), [])

    def test_force_patches_leave_wheels_out_only_on_request(self):
        cfg = self._cfg("-z", "-y")
        self.assertEqual(force_patches(cfg, ["body", "w"]), ["body", "w"])
        cfg["wheels"]["include_in_forces"] = False
        self.assertEqual(force_patches(cfg, ["body", "w"]), ["body"])


class ContactGeometryTest(unittest.TestCase):
    def test_hull_and_clusters(self):
        square = [(0, 0), (1, 0), (1, 1), (0, 1), (0.5, 0.5), (0.5, 0)]
        self.assertEqual(sorted(convex_hull(square)), [(0, 0), (0, 1), (1, 0), (1, 1)])
        groups = cluster_segments([[(0.0, 0.0)], [(0.01, 0.0)], [(5.0, 5.0)]], 0.1)
        self.assertEqual(sorted(len(g) for g in groups), [1, 2])
        # The two ends of one long segment always belong together.
        groups = cluster_segments([[(0.0, 0.0), (3.0, 0.0)], [(5.0, 5.0)]], 0.1)
        self.assertEqual(sorted(len(g) for g in groups), [1, 2])

    def test_prism_is_closed_with_outward_normals(self):
        hull = [(0.0, 0.0), (1.0, 0.0), (1.2, 0.5), (0.5, 1.0), (-0.2, 0.6)]
        tris = prism_triangles(hull, (2, 0), 1, -0.1, 0.3)
        edges = Counter()
        for _n, a, b, c in tris:
            for p, q in ((a, b), (b, c), (c, a)):
                edges[(p, q)] += 1
                self.assertNotIn((q, p), [])
        # Closed and consistently oriented: each directed edge once, its reverse once.
        for (p, q), count in edges.items():
            self.assertEqual(count, 1)
            self.assertEqual(edges[(q, p)], 1)
        # Divergence theorem: outward normals give a positive volume.
        volume = sum(
            a[0] * (b[1] * c[2] - b[2] * c[1]) - a[1] * (b[0] * c[2] - b[2] * c[0]) + a[2] * (b[0] * c[1] - b[1] * c[0])
            for _n, a, b, c in tris
        ) / 6.0
        self.assertGreater(volume, 0.0)

    def test_two_tyres_in_one_stl_give_two_footprints(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "wheels.stl"
            radius, width, ground = 0.25, 0.2, 0.0
            tris = (_tyre_triangles((0.7, radius - 0.001, -1.0), radius, width, 2, 0, 1, n=180)
                    + _tyre_triangles((0.7, radius - 0.001, -2.6), radius, width, 2, 0, 1, n=180))
            write_stl(path, "wheels", tris)
            height = 0.02 * radius
            plinths = contact_plinths(path, flow_index=2, lateral_index=0, up_index=1, ground=ground, height=height)
        self.assertEqual(len(plinths), 2)
        chord = 2 * math.sqrt(radius ** 2 - (radius - 0.001 - height) ** 2)
        for plinth, z0 in zip(plinths, (-2.6, -1.0)):
            lo, hi = plinth["min"], plinth["max"]
            self.assertAlmostEqual(hi[2] - lo[2], chord, delta=0.004)
            self.assertAlmostEqual((hi[2] + lo[2]) / 2, z0, delta=1e-6)
            self.assertAlmostEqual(hi[0] - lo[0], width, delta=1e-9)
            self.assertEqual((lo[1], hi[1]), (ground, ground + height))
            ups = [v[1] for _n, *vs in plinth["triangles"] for v in vs]
            self.assertAlmostEqual(min(ups), ground - height)
            self.assertAlmostEqual(max(ups), ground + 2 * height)

    def test_lifted_wheel_has_no_footprint(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "w.stl"
            write_stl(path, "w", _tyre_triangles((0.7, 0.3, -1.0), 0.25, 0.2, 2, 0, 1))
            self.assertEqual(contact_plinths(path, flow_index=2, lateral_index=0, up_index=1, ground=0.0,
                                             height=0.005), [])

    def test_derived_refinement_level_gives_three_cells_across_the_plinth(self):
        cfg = effective_config({"case_name": "k", "stl_files": ["w.stl"]})
        for base, height in ((0.23, 0.0068), (0.1, 0.005), (0.05, 0.0024)):
            level = contact_refinement_level(cfg, base, height)
            self.assertLessEqual(base / 2 ** level, height / 3 + 1e-12)
            self.assertGreater(base / 2 ** (level - 1), height / 3)
        self.assertEqual(contact_refinement_level(cfg, 0.23, 0.0068), 7)


class _CaseMixin:
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def _read(self, case, rel):
        return (case / rel).read_text(encoding="utf-8")


class HalfModelWheelsCaseTest(_CaseMixin, unittest.TestCase):
    """Default FSAE frame: flow -z, up +y, symmetry at x = 0, moving ground at y = 0."""

    radius = 0.23

    def setUp(self):
        super().setUp()
        stl = self.root / "stl"
        write_stl(stl / "body.stl", "body", _box_triangles((0.0, 0.06, -2.6), (0.5, 0.6, 0.0)))
        for name, z in (("wheel_f", -0.4), ("wheel_r", -2.0)):
            write_stl(stl / f"{name}.stl", name,
                      _tyre_triangles((0.6, self.radius - 0.002, z), self.radius, 0.2, 2, 0, 1, n=120))

    def _config(self, **wheels):
        return {
            "case_name": "half_wheels",
            "stl_files": ["body.stl", "wheel_f.stl", "wheel_r.stl"],
            "fidelity": "fast",
            "flow": {"velocity": 20.0, "direction": "-z", "ground_mode": "moving"},
            "outputs": {"drag_axis": "-z", "downforce_axis": "-y"},
            "ground_plane": 0.0,
            "symmetry_plane": 0.0,
            "wheels": {"parts": ["wheel_f", "wheel_r"], **wheels},
        }

    def test_rotating_wheels_get_rotating_wall_velocity(self):
        case = build_case_from_dict(self._config(), self.root, **QUIET)
        u_text = self._read(case, "0/U")
        self.assertIn('"(body|wheel_f|wheel_r)"', u_text)
        for name, z in (("wheel_f", -0.4), ("wheel_r", -2.0)):
            block = _patch_block(u_text, name)
            self.assertIn("rotatingWallVelocity", block)
            contact = _vector(block, "origin")
            self.assertAlmostEqual(contact[2], z, places=6)
            self.assertAlmostEqual(contact[1], self.radius - 0.002, places=6)
            contact[1] -= self.radius
            vel = _contact_velocity(block, contact)
            self.assertAlmostEqual(vel[2], -20.0, delta=1e-6)
            self.assertAlmostEqual(abs(float(re.search(r"omega\s+(\S+);", block).group(1))), 20.0 / self.radius,
                                   delta=1e-4)
        self.assertIn("symmetry", self._read(case, "0/U"))
        snapshot = json.loads(self._read(case, "case_config.json"))
        self.assertEqual([w["patch"] for w in snapshot["wheel_motion"]], ["wheel_f", "wheel_r"])
        control = self._read(case, "system/controlDict")
        self.assertIn("patches         (body wheel_f wheel_r);", control)

    def test_wheels_left_out_of_total_forces(self):
        case = build_case_from_dict(self._config(include_in_forces=False), self.root, **QUIET)
        control = self._read(case, "system/controlDict")
        forces = re.search(r"^    forces\s*\{([^}]*)\}", control, re.MULTILINE).group(1)
        coeffs = re.search(r"^    forceCoeffs\s*\{([^}]*)\}", control, re.MULTILINE).group(1)
        self.assertIn("patches         (body);", forces)
        self.assertIn("patches         (body);", coeffs)
        self.assertIn("forces_wheel_f", control)
        self.assertIn("patches         (body wheel_f wheel_r);", control)  # wallShearStress

    def test_contact_plinths_are_meshed_and_get_ground_bcs(self):
        logs = []
        case = build_case_from_dict(self._config(contact={"plinth": True}), self.root, reporter=logs.append)
        for name in ("wheel_f", "wheel_r"):
            patch = f"ground_plinth_{name}"
            self.assertTrue((case / "constant" / "triSurface" / f"{patch}.stl").is_file())
            snappy = self._read(case, "system/snappyHexMeshDict")
            self.assertIn(f"{patch}.stl {{ type triSurfaceMesh; name {patch}; }}", snappy)
            self.assertRegex(snappy, rf"{patch} {{ level \((\d+) \1\);")
            self.assertIn(f'"{patch}" {{ nSurfaceLayers 0; }}', snappy)
            self.assertIn(f"{patch}_box1 {{ type searchableBox;", snappy)
            self.assertIn(f"    {patch}.stl\n", self._read(case, "system/surfaceFeatureExtractDict"))
            self.assertIn(f'file "{patch}.eMesh"', snappy)
            u_block = _patch_block(self._read(case, "0/U"), patch)
            self.assertIn("fixedValue", u_block)  # moving ground: the plinth moves with it
            self.assertIn("uniform (0 0 -20)", u_block)
            self.assertIn("kqRWallFunction", _patch_block(self._read(case, "0/k"), patch))
            self.assertNotIn(patch, self._read(case, "system/controlDict"))
        snapshot = json.loads(self._read(case, "case_config.json"))
        self.assertEqual(len(snapshot["contact_plinths"]), 2)
        self.assertNotIn("triangles", snapshot["contact_plinths"][0])
        self.assertEqual(snapshot["stl_names"], ["body", "wheel_f", "wheel_r"])
        self.assertTrue(any("Contact plinth ground_plinth_wheel_f" in line for line in logs))

    def test_plinth_layers_are_capped_like_the_ground(self):
        # Regression: the plinths got ground_n_layers even when n_layers is smaller.
        cfg = self._config(contact={"plinth": True})
        cfg["ground_plane"] = -0.01  # clearance, so ground layers stay on
        cfg["layers"] = {"n_layers": 1, "ground_layers": True, "ground_n_layers": 3}
        cfg["wheels"]["contact"]["height"] = 0.02
        snappy = self._read(build_case_from_dict(cfg, self.root, **QUIET), "system/snappyHexMeshDict")
        self.assertIn('"ground" { nSurfaceLayers 1; }', snappy)
        self.assertIn('"ground_plinth_wheel_f" { nSurfaceLayers 1; }', snappy)

    def test_no_wheels_section_changes_nothing(self):
        cfg = self._config()
        del cfg["wheels"]
        case = build_case_from_dict(cfg, self.root, **QUIET)
        self.assertNotIn("rotatingWallVelocity", self._read(case, "0/U"))
        snapshot = json.loads(self._read(case, "case_config.json"))
        self.assertNotIn("wheel_motion", snapshot)
        self.assertNotIn("contact_plinths", snapshot)


class FullModelBeltCaseTest(_CaseMixin, unittest.TestCase):
    """Full model, flow +x, up +z, floor at z = 0: Cranfield-style belt with rotating wheels."""

    radius = 0.12

    def setUp(self):
        super().setUp()
        stl = self.root / "stl"
        write_stl(stl / "body.stl", "body", _box_triangles((-0.2, -0.3, 0.04), (1.4, 0.3, 0.45)))
        for name, x, y in (("w_fl", 0.0, -0.3), ("w_fr", 0.0, 0.3), ("w_rl", 1.0, -0.3), ("w_rr", 1.0, 0.3)):
            write_stl(stl / f"{name}.stl", name,
                      _tyre_triangles((x, y, self.radius - 0.001), self.radius, 0.08, 0, 1, 2, n=120))

    def _config(self, flow_extra=None, wheels_extra=None):
        flow = {"velocity": 40.0, "direction": "+x", "ground_mode": "fixed",
                "belt": {"min": [-0.5, -0.6, 0.0], "max": [2.25, 0.6, 0.0]}}
        flow.update(flow_extra or {})
        return {
            "case_name": "belt_case",
            "stl_files": ["body.stl", "w_fl.stl", "w_fr.stl", "w_rl.stl", "w_rr.stl"],
            "fidelity": "fast",
            "flow": flow,
            "outputs": {"drag_axis": "+x", "downforce_axis": "-z"},
            "domain_faces": {"-x": "inlet", "+x": "outlet", "-z": "ground", "+z": "walls",
                             "-y": "walls", "+y": "walls"},
            "ground_plane": 0.0,
            "wheels": {"parts": ["w_fl", "w_fr", "w_rl", "w_rr"], **(wheels_extra or {})},
        }

    def test_belt_split_dicts_fields_and_scripts(self):
        case = build_case_from_dict(self._config(), self.root, **QUIET)
        topo = self._read(case, "system/topoSetDict")
        self.assertIn("name    ground_belt_faces;", topo)
        box = re.search(r"box\s+\(([^)]+)\)\s+\(([^)]+)\);", topo)
        lo = [float(v) for v in box.group(1).split()]
        hi = [float(v) for v in box.group(2).split()]
        self.assertEqual((lo[0], lo[1], hi[0], hi[1]), (-0.5, -0.6, 2.25, 0.6))
        self.assertLess(lo[2], 0.0)
        self.assertGreater(hi[2], 0.0)
        create = self._read(case, "system/createPatchDict")
        self.assertRegex(create, r"name ground_belt;\s*patchInfo\s*\{\s*type wall;")
        u_text = self._read(case, "0/U")
        self.assertIn("noSlip", _patch_block(u_text, "ground"))
        self.assertIn("uniform (40 0 0)", _patch_block(u_text, "ground_belt"))
        self.assertIn("kqRWallFunction", _patch_block(self._read(case, "0/k"), "ground_belt"))
        for script in ("Allrun", "Allrun.parallel", "run.sh"):
            self.assertIn("createPatch -overwrite", self._read(case, script))
        self.assertIn("(moving belt)", self._read(case, "run.sh"))
        for name in ("w_fl", "w_fr", "w_rl", "w_rr"):
            block = _patch_block(u_text, name)
            contact = _vector(block, "origin")
            self.assertAlmostEqual(contact[0], 0.0 if name[2] == "f" else 1.0)
            contact[2] -= self.radius
            vel = _contact_velocity(block, contact)
            self.assertAlmostEqual(vel[0], 40.0, delta=1e-6)
            self.assertAlmostEqual(vel[1], 0.0, delta=1e-9)

    def test_belt_with_upstream_split_writes_both_in_order(self):
        case = build_case_from_dict(self._config({"ground_no_slip_start": -1.0}), self.root, **QUIET)
        topo = self._read(case, "system/topoSetDict")
        self.assertLess(topo.index("ground_upstream_faces"), topo.index("ground_belt_faces"))
        create = self._read(case, "system/createPatchDict")
        self.assertLess(create.index("name ground_upstream;"), create.index("name ground_belt;"))
        self.assertRegex(create, r"name ground_upstream;\s*patchInfo\s*\{\s*type patch;")
        self.assertIn("(upstream slip, moving belt)", self._read(case, "run.sh"))
        u_text = self._read(case, "0/U")
        self.assertIn("slip", _patch_block(u_text, "ground_upstream"))
        self.assertIn("uniform (40 0 0)", _patch_block(u_text, "ground_belt"))

    def test_plinths_on_the_belt_move_and_off_it_stay_fixed(self):
        case = build_case_from_dict(self._config(wheels_extra={"contact": {"plinth": True}}), self.root, **QUIET)
        u_text = self._read(case, "0/U")
        self.assertIn("uniform (40 0 0)", _patch_block(u_text, "ground_plinth_w_fl"))
        # Narrow belt: the wheels at |y| = 0.3 sit off it, so their plinth walls are fixed.
        narrow = self._config({"belt": {"min": [-0.5, -0.1, 0.0], "max": [2.25, 0.1, 0.0]}},
                              {"contact": {"plinth": True}})
        narrow["case_name"] = "narrow_belt"
        case = build_case_from_dict(narrow, self.root, **QUIET)
        self.assertIn("noSlip", _patch_block(self._read(case, "0/U"), "ground_plinth_w_fl"))
        snapshot = json.loads(self._read(case, "case_config.json"))
        plinth = snapshot["contact_plinths"][0]
        self.assertEqual(plinth["mode"], "fixed")
        self.assertAlmostEqual(plinth["height"], 0.02 * self.radius)
        fp = plinth["footprints"][0]
        self.assertEqual((fp["min"][2], fp["max"][2]), (0.0, round(0.02 * self.radius, 6)))


class WheelValidationTest(unittest.TestCase):
    def _errors(self, **extra):
        raw = {
            "case_name": "v",
            "stl_files": ["body.stl", "w.stl"],
            "flow": {"velocity": 20.0, "direction": "+x", "ground_mode": "fixed"},
            "outputs": {"drag_axis": "+x", "downforce_axis": "-z"},
        }
        for key, value in extra.items():
            if key == "flow":
                raw["flow"].update(value)
            else:
                raw[key] = value
        cfg = effective_config(raw)
        stl_paths = {"body": Path(__file__), "w": Path(__file__)}
        return validate(cfg, Path("."), stl_paths=stl_paths)

    def test_valid_configs(self):
        errors, warnings = self._errors(
            wheels={"parts": ["w"], "contact": {"plinth": True, "height": 0.003, "refinement_level": 7}},
            flow={"belt": {"min": [-1, -0.6, 0], "max": [2, 0.6, 0]}},
        )
        self.assertEqual(errors, [])
        self.assertEqual([w for w in warnings if "wheels" in w or "belt" in w], [])

    def test_rejections(self):
        cases = [
            ({"wheels": {"parts": ["missing"]}}, "is not one of stl_files"),
            ({"wheels": {"parts": ["w", "w"]}}, "listed twice"),
            ({"wheels": {"parts": [{"stl": "w", "axis": [0, 0, 0]}]}}, "axis must be"),
            ({"wheels": {"parts": [{"stl": "w", "radius": -1}]}}, "radius must be"),
            ({"wheels": {"parts": [{"stl": "w", "spin": 1}]}}, "unknown keys"),
            ({"wheels": {"parts": ["w", "body"], "include_in_forces": False}}, "not a wheel"),
            ({"wheels": {"parts": [], "contact": {"plinth": True}}}, "at least one entry"),
            ({"wheels": {"parts": ["w"], "contact": {"height": 0}}}, "height must be"),
            ({"wheels": {"parts": ["w"], "contact": {"refinement_level": 20}}}, "refinement_level"),
            ({"flow": {"belt": {"min": [0, 0, 0]}}}, "three finite numbers"),
            ({"flow": {"belt": {"min": [2, -1, 0], "max": [1, 1, 0]}}}, "below flow.belt.max along x"),
            ({"flow": {"ground_mode": "moving", "belt": {"min": [0, -1, 0], "max": [1, 1, 0]}}}, "'fixed'"),
            ({"flow": {"ground_no_slip_start": 0.5, "belt": {"min": [0, -1, 0], "max": [1, 1, 0]}}},
             "downstream of flow.ground_no_slip_start"),
        ]
        for extra, message in cases:
            with self.subTest(message=message):
                errors, _ = self._errors(**extra)
                self.assertTrue(any(message in e for e in errors), errors)

    def test_rotating_wheels_on_a_fixed_floor_warn(self):
        errors, warnings = self._errors(wheels={"parts": ["w"]})
        self.assertEqual(errors, [])
        self.assertTrue(any("fixed (stationary) floor" in w for w in warnings))

    def test_multi_wheel_stl_cannot_rotate(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tris = (_tyre_triangles((0.0, -0.3, 0.12), 0.12, 0.08, 0, 1, 2)
                    + _tyre_triangles((1.0, -0.3, 0.12), 0.12, 0.08, 0, 1, 2))
            write_stl(root / "stl" / "wheels.stl", "wheels", tris)
            write_stl(root / "stl" / "body.stl", "body", _box_triangles((-0.2, -0.3, 0.04), (1.4, 0.3, 0.45)))
            raw = {
                "case_name": "multi", "stl_files": ["body.stl", "wheels.stl"], "fidelity": "fast",
                "flow": {"velocity": 40.0, "direction": "+x", "ground_mode": "moving"},
                "outputs": {"drag_axis": "+x", "downforce_axis": "-z"},
                "domain_faces": {"-x": "inlet", "+x": "outlet", "-z": "ground", "+z": "walls",
                                 "-y": "walls", "+y": "walls"},
                "ground_plane": 0.0,
                "wheels": {"parts": ["wheels"]},
            }
            with self.assertRaises(CaseGenerationError):
                build_case_from_dict(raw, root, **QUIET)
            # As a static part it is fine, and gets one plinth per footprint.
            raw["wheels"] = {"parts": [{"stl": "wheels", "rotating": False}], "contact": {"plinth": True}}
            case = build_case_from_dict(raw, root, **QUIET)
            snapshot = json.loads((case / "case_config.json").read_text(encoding="utf-8"))
            self.assertEqual(len(snapshot["contact_plinths"][0]["footprints"]), 2)
            self.assertNotIn("rotatingWallVelocity", (case / "0" / "U").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
