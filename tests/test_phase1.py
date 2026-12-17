"""Tests for the Phase 1 case generator (benchmarks/phase1.py, plan revision 10)."""

from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))
sys.path.insert(0, str(REPO_ROOT))

from benchmarks import phase1  # noqa: E402


class Phase1ManifestTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.inputs = phase1.load_phase1_inputs()

    def test_benchmarks_and_stacks(self):
        self.assertEqual(len(phase1.PHASE1_BENCHMARKS), 12)
        self.assertEqual(len(phase1.TUNING_BENCHMARKS), 10)
        stacks = self.inputs["stacks"]
        self.assertEqual((stacks["middle"]["y_plus"], stacks["middle"]["n_layers"],
                          stacks["middle"]["expansion"]), (46.0, 10, 1.10))
        self.assertEqual((stacks["hardest"]["y_plus"], stacks["hardest"]["n_layers"],
                          stacks["hardest"]["expansion"]), (46.0, 12, 1.05))
        # All stacks keep point A's sizes (revision 10).
        for stack in stacks.values():
            self.assertEqual((stack["surface_size"], stack["depth"]),
                             (stacks["A"]["surface_size"], stacks["A"]["depth"]))

    def test_anchor_sets_are_explicit_dictionaries(self):
        self.assertEqual(set(phase1.ANCHORS), {"tutorial", "rapidfoam"})
        tut, rf = phase1.ANCHORS["tutorial"], phase1.ANCHORS["rapidfoam"]
        self.assertEqual(tut["layers"]["featureAngle"], 60)
        self.assertEqual(rf["layers"]["featureAngle"], 170)
        self.assertEqual(tut["snap"]["nSolveIter"], 30)
        self.assertEqual(rf["snap"]["nSolveIter"], 100)
        self.assertFalse(tut["layers"]["two_pass"])
        self.assertTrue(rf["layers"]["two_pass"])
        self.assertEqual(tut["mesh_quality"]["minFaceWeight"], 0.05)
        self.assertEqual(rf["mesh_quality"]["minFaceWeight"], 0.05)

    def test_deterministic_step_counts(self):
        self.assertEqual(len(phase1.smoke_specs(self.inputs)), 4)
        self.assertEqual(len(phase1.step1_specs(self.inputs)), 168)
        self.assertEqual(len(phase1.step2_specs(self.inputs)), 276)
        self.assertEqual(len(phase1.step3_specs(self.inputs)), 9216)
        self.assertEqual(len(phase1.step7_specs(self.inputs)), 48)
        self.assertEqual(len(phase1.step8_specs(self.inputs)), 12)
        self.assertEqual(len(phase1.step9_specs(self.inputs)), 640)
        self.assertEqual(len(phase1.step10_cost_specs(self.inputs)), 9)
        self.assertEqual(len(phase1.step4_specs(
            self.inputs, {"layers.maxFaceThicknessRatio": [0.5, 0.6]})), 72)
        self.assertEqual(len(phase1.step5_specs(self.inputs)), 24)
        self.assertEqual(len(phase1.step5_fallback_specs(
            self.inputs, [{"layers": {"maxFaceThicknessRatio": 0.5}},
                          {"layers": {"maxFaceThicknessRatio": 0.55}}])), 24)
        self.assertEqual(len(phase1.step4_specs(self.inputs, None)), 0)
        self.assertEqual(len(phase1.step6_specs(self.inputs)), 37)
        self.assertEqual(phase1.step6_specs(self.inputs, {}), [])

    def test_case_names_unique_and_safe(self):
        names = []
        for specs in (phase1.smoke_specs(self.inputs), phase1.step1_specs(self.inputs),
                      phase1.step2_specs(self.inputs), phase1.step3_specs(self.inputs)):
            names.extend(s["name"] for s in specs)
        self.assertEqual(len(names), len(set(names)))
        for name in names:
            self.assertRegex(name, r"^[A-Za-z0-9_]+$")

    def test_step5_uses_point_b_at_B(self):
        specs = phase1.step5_specs(self.inputs)
        b_case = next(s for s in specs if s["name"] == "p1_s5_B_ahmed_25deg")
        layers = phase1.case_config_layers(b_case, self.inputs)
        # point B settings override the point A stack settings
        self.assertIn({"mesh_params": self.inputs["point_b"]}, []) if False else None
        # find the override layer that sets near_wake_length_factor=2.5 (point B)
        self.assertTrue(any(layer.get("mesh_params", {}).get("near_wake_length_factor") == 2.5
                            for layer in layers))

    def test_step3_applies_all_256_factor_rows(self):
        specs = phase1.step3_specs(self.inputs)
        stack_a = [s["overrides"][-1] for s in specs
                   if s["stack"] == "A" and s["benchmark"] == "ahmed_25deg"]
        self.assertEqual(len(stack_a), 256)
        distinct = {json.dumps(o, sort_keys=True) for o in stack_a}
        self.assertEqual(len(distinct), 256)
        self.assertNotEqual(stack_a[0], stack_a[1])
        artifact = json.loads((REPO_ROOT / "benchmarks" / "sensitivity" / "spaces"
                               / "phase1_step3_design.json").read_text(encoding="utf-8"))
        self.assertEqual(artifact["factor_levels"]["featureAngle"]["low"]["layers"]["featureAngle"], 60)
        self.assertEqual(artifact["factor_levels"]["featureAngle"]["high"]["layers"]["featureAngle"], 170)

    def test_fallback_at_b_uses_point_b_and_final_overrides_propagate(self):
        fb = phase1.step5_fallback_specs(self.inputs, [{"layers": {"featureAngle": 120}}], "B")
        self.assertTrue(all(s["stack"] == "B" for s in fb))
        layers = phase1.case_config_layers(fb[0], self.inputs)
        self.assertTrue(any(layer.get("mesh_params", {}).get("near_wake_length_factor") == 2.5
                            for layer in layers))
        final = [{"layers": {"featureAngle": 123}}]
        for specs in (phase1.step6_specs(self.inputs, final_overrides=final),
                      phase1.step9_specs(self.inputs, final_overrides=final),
                      phase1.step10_cost_specs(self.inputs, final_overrides=final)):
            self.assertTrue(all(s["overrides"] for s in specs))
            self.assertTrue(all({"layers": {"featureAngle": 123}} in s["overrides"] for s in specs))

    def test_step7_scheme_sets_and_gradients(self):
        current = phase1.STEP7_SCHEME_SETS["current"]
        tutorial = phase1.STEP7_SCHEME_SETS["tutorial"]
        self.assertEqual(current["grad_k"], "cellLimited Gauss linear 1")
        self.assertEqual(tutorial["grad_U"], "cellLimited Gauss linear 1")
        self.assertEqual(tutorial["grad_k"], "Gauss linear")
        self.assertEqual(tutorial["grad_omega"], "Gauss linear")
        self.assertEqual(tutorial["div_U"], "bounded Gauss linearUpwindV grad(U)")
        specs = phase1.step7_specs(self.inputs, end_time=1500, monitor={"rule": "blocks"})
        tutorial_spec = next(s for s in specs if s["name"] == "p1_s7_tutorial_spalding_ahmed_25deg")
        self.assertEqual(tutorial_spec["end_time"], 1500)
        self.assertEqual(tutorial_spec["monitor"], {"rule": "blocks"})

    def test_step9_l0_relative_levels_follow_selected_l0(self):
        def over(mask):
            bits = [(mask >> i) & 1 for i in range(7)]
            return phase1._step9_overrides(self.inputs, bits)[0]["mesh_params"]
        base = over(0)
        bulk = over(1 << 1)
        bulk_far = over((1 << 1) | (1 << 3))
        far = over(1 << 3)
        self.assertEqual(base["surface_level"], [3, 4])
        self.assertEqual(bulk["surface_level"], [4, 4])
        self.assertEqual(bulk["near_wake_level"], 3)
        self.assertEqual(bulk["far_wake_level"], 2)
        self.assertEqual(bulk_far["far_wake_level"], 3)
        self.assertEqual(far["far_wake_level"], 2)
        self.assertEqual([s[1] for s in bulk["distance_shells"]], [3, 2])

    def test_point_b_memory_floor_and_rotating_wheel_full_domain(self):
        b_specs = [s for s in phase1.step5_specs(self.inputs) if s["stack"] == "B"]
        layers = phase1.case_config_layers(b_specs[0], self.inputs)
        self.assertEqual(layers[-1]["slurm"]["mem_per_cpu"], "6G")  # 16 cores -> 96 GB
        cfg = phase1.rotating_wheel_config()
        self.assertEqual(set(cfg["domain_faces"]), {"-x", "+x", "-y", "+y", "-z", "+z"})
        self.assertNotIn("symmetry", cfg["domain_faces"].values())

    def test_bar_check_rules_and_missing_values(self):
        good = {"mesh_fatal": [], "first_layer": 0.85, "thickness_built": 0.60,
                "skew_faces_per_10k": 2.0}
        self.assertEqual(phase1.bar_check(good), {"pass": True, "failures": []})
        missing = phase1.bar_check({"first_layer": 0.85, "thickness_built": 0.60,
                                    "skew_faces_per_10k": 2.0})
        self.assertFalse(missing["pass"])
        self.assertIn("rule1:", " | ".join(missing["failures"]))
        bad = {"mesh_fatal": ["non-positive min cell volume (-1)"], "first_layer": 0.7,
               "thickness_built": None, "skew_faces_per_10k": 6.0}
        result = phase1.bar_check(bad)
        self.assertFalse(result["pass"])
        text = " | ".join(result["failures"])
        for rule in ("rule1:", "rule2:", "rule3:", "rule4:"):
            self.assertIn(rule, text)

    def test_evaluate_step_reports_missing_and_roles(self):
        report = phase1.evaluate_step(phase1.smoke_specs(self.inputs), Path("does_not_exist"))
        self.assertEqual(report["summary"]["total"], 4)
        self.assertEqual(report["summary"]["present"], 0)
        self.assertEqual(report["summary"]["gated"], 3)
        self.assertEqual(report["summary"]["missing"], 3)
        self.assertEqual(report["summary"]["reference"], 1)

    def test_cli_plan_prints_counts(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = phase1.main(["plan", "--step", "smoke"])
        self.assertEqual(code, 0)
        report = json.loads(out.getvalue())
        self.assertEqual(report["total"], 4)


class Phase1GenerationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.inputs = phase1.load_phase1_inputs()

    def test_rotating_wheel_standin_case_has_rotating_wall_velocity(self):
        entry = [s for s in phase1.smoke_specs(self.inputs)
                 if s["custom"] == "rotating_wheel"][0]
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            out = phase1.generate_case(entry, cases_root=Path(tmp))
            self.assertTrue((out / "wheel_standin.stl").is_file())
            u_text = (out / "0" / "U").read_text(encoding="utf-8")
            self.assertIn("rotatingWallVelocity", u_text)
            cfg = json.loads((out / "case_config.json").read_text(encoding="utf-8"))
            self.assertTrue(cfg["wheels"]["parts"][0]["rotating"])
            self.assertEqual(cfg["flow"]["ground_mode"], "moving")
            self.assertNotIn("symmetry", cfg["domain_faces"].values())
            self.assertEqual(len(cfg["inlet_probe"]["location"]), 3)
            control = (out / "system" / "controlDict").read_text(encoding="utf-8")
            self.assertIn("inletProbe", control)
            self.assertIn("probeLocations", control)

    def test_step7_writes_separate_gradient_schemes(self):
        from rapidfoam.casegen.solver import write_fv_schemes
        schemes = dict(phase1.STEP7_SCHEME_SETS["tutorial"], wallDist="meshWave")
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "system").mkdir()
            write_fv_schemes({"schemes": schemes}, Path(tmp))
            text = (Path(tmp) / "system" / "fvSchemes").read_text(encoding="utf-8")
        self.assertIn("grad(U)         cellLimited Gauss linear 1;", text)
        self.assertIn("grad(k)         Gauss linear;", text)
        self.assertIn("grad(omega)     Gauss linear;", text)

    def test_anchor_case_carries_anchor_values(self):
        entry = next(s for s in phase1.step1_specs(self.inputs)
                     if s["name"] == "p1_s1_tutorial_ahmed_0deg_16c")
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            out = phase1.generate_case(entry, cases_root=Path(tmp))
            cfg = json.loads((out / "case_config.json").read_text(encoding="utf-8"))
        self.assertEqual(cfg["mesh_quality"]["minFaceWeight"], 0.05)
        self.assertEqual(cfg["snap"]["nSolveIter"], 30)
        self.assertFalse(cfg["layers"]["two_pass"])
        self.assertEqual(cfg["mesh_params"]["surface_level"], [3, 4])


if __name__ == "__main__":
    unittest.main()
