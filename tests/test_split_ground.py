"""Tests for the opt-in split floor (flow.ground_no_slip_start)."""

from __future__ import annotations

import re
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from rapidfoam.casegen.builder import CaseGenerationError, build_case_from_dict
from rapidfoam.config import effective_config, validate
from rapidfoam.geometry.stl import write_stl
from rapidfoam.postproc.patchsets import is_domain_patch


def _box_stl(path: Path, name: str, x0: float, x1: float, y0: float, y1: float, z0: float, z1: float) -> None:
    write_stl(path, name, [
        ((0, 0, 1), (x0, y0, z0), (x1, y0, z0), (x0, y1, z1)),
        ((0, 0, -1), (x0, y0, z0), (x1, y1, z0), (x1, y1, z1)),
    ])


def _extract_patch_block(text: str, patch: str) -> str:
    match = re.search(rf"^\s*{re.escape(patch)}\s*\{{([^}}]*)\}}", text, re.MULTILINE)
    return match.group(1) if match else ""


class SplitGroundTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        _box_stl(self.root / "stl" / "car.stl", "car", -0.8, 3.8, -0.95, 0.95, -0.3176, 1.1)

    def _base_plus_x(self, **flow_extra):
        return {
            "case_name": "split_x",
            "stl_files": ["car.stl"],
            "fidelity": "fast",
            "flow": {
                "velocity": 38.889,
                "direction": "+x",
                "ground": True,
                "ground_mode": "fixed",
                **flow_extra,
            },
            "outputs": {"drag_axis": "+x", "downforce_axis": "-z"},
            "domain_faces": {
                "-x": "inlet",
                "+x": "outlet",
                "-z": "ground",
                "+z": "walls",
                "-y": "walls",
                "+y": "walls",
            },
            "ground_plane": -0.3176,
        }

    def test_unset_produces_no_split_files_or_script_steps(self):
        case_dir = build_case_from_dict(self._base_plus_x(), self.root, reporter=lambda _: None)
        self.assertFalse((case_dir / "system" / "topoSetDict").exists())
        self.assertFalse((case_dir / "system" / "createPatchDict").exists())
        self.assertNotIn("ground_upstream", (case_dir / "0" / "U").read_text(encoding="utf-8"))
        for script in ("Allrun", "Allrun.parallel", "run.sh"):
            text = (case_dir / script).read_text(encoding="utf-8")
            self.assertNotIn("topoSet", text)
            self.assertNotIn("createPatch", text)

    def test_plus_x_split_writes_dicts_fields_and_scripts(self):
        logs: list[str] = []
        case_dir = build_case_from_dict(
            self._base_plus_x(ground_no_slip_start=-2.339),
            self.root,
            reporter=logs.append,
        )
        self.assertTrue(any("ground_upstream" in line for line in logs))

        topo = (case_dir / "system" / "topoSetDict").read_text(encoding="utf-8")
        self.assertIn("source  patchToFace;", topo)
        self.assertIn("patch   ground;", topo)
        self.assertIn("action  subset;", topo)
        self.assertIn("source  boxToFace;", topo)
        # For +x flow, upstream box ends at x = -2.339 and extends past domain_min_x.
        box_match = re.search(
            r"box\s+\(([^)]+)\)\s+\(([^)]+)\);",
            topo,
        )
        self.assertIsNotNone(box_match)
        bmin = [float(v) for v in box_match.group(1).split()]
        bmax = [float(v) for v in box_match.group(2).split()]
        self.assertLess(bmin[0], -14.0)
        self.assertAlmostEqual(bmax[0], -2.339, places=6)

        cp = (case_dir / "system" / "createPatchDict").read_text(encoding="utf-8")
        self.assertIn("pointSync false;", cp)
        self.assertIn("name ground_upstream;", cp)
        self.assertIn("type patch;", cp)
        self.assertIn("constructFrom set;", cp)
        self.assertIn("set ground_upstream_faces;", cp)

        # Field BCs: ground keeps fixed noSlip + wall functions; ground_upstream gets slip BCs
        for subdir in ("0", "0.orig"):
            u_text = (case_dir / subdir / "U").read_text(encoding="utf-8")
            self.assertIn("type            noSlip;", _extract_patch_block(u_text, "ground"))
            self.assertIn("type            slip;", _extract_patch_block(u_text, "ground_upstream"))

            p_text = (case_dir / subdir / "p").read_text(encoding="utf-8")
            self.assertIn("type            zeroGradient;", _extract_patch_block(p_text, "ground_upstream"))

            k_text = (case_dir / subdir / "k").read_text(encoding="utf-8")
            self.assertIn("kqRWallFunction", _extract_patch_block(k_text, "ground"))
            self.assertIn("type            zeroGradient;", _extract_patch_block(k_text, "ground_upstream"))

            om_text = (case_dir / subdir / "omega").read_text(encoding="utf-8")
            self.assertIn("omegaWallFunction", _extract_patch_block(om_text, "ground"))
            self.assertIn("type            zeroGradient;", _extract_patch_block(om_text, "ground_upstream"))

            nut_text = (case_dir / subdir / "nut").read_text(encoding="utf-8")
            self.assertIn("nutUSpaldingWallFunction", _extract_patch_block(nut_text, "ground"))
            self.assertIn("type            calculated;", _extract_patch_block(nut_text, "ground_upstream"))

        # Scripts run topoSet + createPatch -overwrite BEFORE renumberMesh (and without -noFunctionObjects)
        for script in ("Allrun", "Allrun.parallel", "run.sh"):
            text = (case_dir / script).read_text(encoding="utf-8")
            self.assertIn("topoSet", text)
            self.assertIn("createPatch -overwrite", text)
            self.assertNotIn("topoSet -noFunctionObjects", text)
            self.assertNotIn("createPatch -overwrite -noFunctionObjects", text)
            self.assertLess(text.index("topoSet"), text.index("createPatch -overwrite"))
            self.assertLess(text.index("createPatch -overwrite"), text.index("renumberMesh"))

        # Excluded from forces / wallShearStress / domain-patch post-processing
        control = (case_dir / "system" / "controlDict").read_text(encoding="utf-8")
        self.assertNotIn("ground_upstream", control)
        self.assertTrue(is_domain_patch("ground_upstream"))

    def test_minus_z_flow_selects_positive_z_upstream_box_and_keeps_moving_ground(self):
        raw = {
            "case_name": "split_neg_z",
            "stl_files": ["car.stl"],
            "fidelity": "fast",
            "flow": {
                "velocity": 20.0,
                "direction": "-z",
                "ground": True,
                "ground_no_slip_start": 2.0,
            },
            "outputs": {"drag_axis": "-z", "downforce_axis": "-y"},
        }
        case_dir = build_case_from_dict(raw, self.root, reporter=lambda _: None)
        topo = (case_dir / "system" / "topoSetDict").read_text(encoding="utf-8")
        box_match = re.search(r"box\s+\(([^)]+)\)\s+\(([^)]+)\);", topo)
        self.assertIsNotNone(box_match)
        bmin = [float(v) for v in box_match.group(1).split()]
        bmax = [float(v) for v in box_match.group(2).split()]
        # Flow travels -z, so inlet is at +z: upstream is [start, dmax_z + pad]
        self.assertAlmostEqual(bmin[2], 2.0, places=6)
        self.assertGreater(bmax[2], 5.0)

        u_text = (case_dir / "0" / "U").read_text(encoding="utf-8")
        self.assertIn("fixedValue;", _extract_patch_block(u_text, "ground"))
        self.assertIn("type            slip;", _extract_patch_block(u_text, "ground_upstream"))

    def test_custom_ground_patch_name(self):
        raw = self._base_plus_x(ground_no_slip_start=-2.339)
        raw["patches"] = {
            "inlet": "inlet",
            "outlet": "outlet",
            "ground": "road",
            "walls": "farField",
            "symmetry": "symmetry",
        }
        case_dir = build_case_from_dict(raw, self.root, reporter=lambda _: None)
        topo = (case_dir / "system" / "topoSetDict").read_text(encoding="utf-8")
        cp = (case_dir / "system" / "createPatchDict").read_text(encoding="utf-8")
        u_text = (case_dir / "0" / "U").read_text(encoding="utf-8")
        self.assertIn("patch   road;", topo)
        self.assertIn("name road_upstream;", cp)
        self.assertIn("set road_upstream_faces;", cp)
        self.assertIn("type            slip;", _extract_patch_block(u_text, "road_upstream"))

    def test_validation_rejects_invalid_split_ground_configs(self):
        # 1. Non-finite / wrong type
        for bad in ("-2.3", True, float("nan"), float("inf")):
            cfg = effective_config(self._base_plus_x(ground_no_slip_start=bad))
            errors, _ = validate(cfg, self.root)
            self.assertTrue(any("ground_no_slip_start" in e for e in errors), f"expected error for {bad!r}")

        # 2. Ground disabled (flow.ground: False, no ground_mode)
        raw = self._base_plus_x(ground_no_slip_start=-2.339)
        raw["flow"]["ground"] = False
        raw["flow"]["ground_mode"] = None
        errors, _ = validate(effective_config(raw), self.root)
        self.assertTrue(any("requires an active ground" in e for e in errors))

        # 3. ground_mode == "slip"
        raw = self._base_plus_x(ground_no_slip_start=-2.339)
        raw["flow"]["ground_mode"] = "slip"
        errors, _ = validate(effective_config(raw), self.root)
        self.assertTrue(any("requires an active ground" in e for e in errors))

        # 4. No ground face in domain_faces
        raw = self._base_plus_x(ground_no_slip_start=-2.339)
        raw["domain_faces"]["-z"] = "walls"
        errors, _ = validate(effective_config(raw), self.root)
        self.assertTrue(any("ground face" in e for e in errors))

        # 5. Explicit domain_box out of range (including boundary equality)
        for coord in (-10.0, -15.0, 20.0, 25.0):
            raw = self._base_plus_x(ground_no_slip_start=coord)
            raw["domain_box"] = {"min": [-10.0, -5.0, -0.3176], "max": [20.0, 5.0, 5.0]}
            errors, _ = validate(effective_config(raw), self.root)
            self.assertTrue(any("strictly inside" in e for e in errors), f"expected error for {coord}")

        # 6. Auto domain_box out of range caught in builder
        raw = self._base_plus_x(ground_no_slip_start=-999.0)
        with self.assertRaisesRegex(CaseGenerationError, "strictly inside"):
            build_case_from_dict(raw, self.root, reporter=lambda _: None)

        # 7. Patch name collision with STL stem
        _box_stl(self.root / "stl" / "ground_upstream.stl", "ground_upstream", 0, 1, 0, 1, 0, 1)
        raw = self._base_plus_x(ground_no_slip_start=-2.339)
        raw["stl_files"] = ["car.stl", "ground_upstream.stl"]
        errors, _ = validate(effective_config(raw), self.root)
        self.assertTrue(any("collides" in e for e in errors))


if __name__ == "__main__":
    unittest.main()
