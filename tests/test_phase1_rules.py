"""Tests for the deterministic Phase 1 rule evaluators (plan revision 14)."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))
sys.path.insert(0, str(REPO_ROOT))

from benchmarks import phase1_rules as rules  # noqa: E402
from rapidfoam.casegen.inlet_probe import stagnation_probe  # noqa: E402
from rapidfoam.postproc.inlet import inlet_turbulence_summary, parse_probe_dat  # noqa: E402


class NoiseAndPlateauTest(unittest.TestCase):
    def test_noise_spread_and_threshold(self):
        self.assertAlmostEqual(rules.repeat_spread([0.88, 0.90, 0.89]), 0.02)
        self.assertAlmostEqual(rules.noise_threshold(0.02), 0.04)
        self.assertEqual(rules.force_noise({"ahmed": 0.5, "ev": 1.0})["fallback"], 1.0)

    def test_noise_fallback_hierarchy(self):
        at_a = {"tutorial": {"spread": 0.01, "bar_pass": True},
                "rapidfoam": {"spread": 0.03, "bar_pass": False}}
        out = rules.noise_spread_fallback(stack="A", stack_anchor_spreads=at_a)
        self.assertEqual(out["S"], 0.01)
        both_fail = {"tutorial": {"spread": 0.01, "bar_pass": False},
                     "rapidfoam": {"spread": 0.03, "bar_pass": False}}
        out = rules.noise_spread_fallback(stack="A", stack_anchor_spreads=both_fail)
        self.assertTrue(out["flagged"])
        self.assertEqual(out["S"], 0.03)
        hard = {"rapidfoam": {"spread": 0.02, "bar_pass": False}}
        out = rules.noise_spread_fallback(stack="hardest", stack_anchor_spreads=hard, point_a_fallback=0.05)
        self.assertEqual(out["source"], "point_a_fallback")
        self.assertEqual(out["T"], 0.10)

    def test_plateau_choice_uses_one_level_margin(self):
        metrics = {5: {"cells": 100.0}, 10: {"cells": 101.0}, 15: {"cells": 101.5},
                   20: {"cells": 101.7}}
        out = rules.plateau_choice([5, 10, 15, 20], metrics, 2.0)
        self.assertTrue(out["settled"])
        self.assertEqual(out["settled_at"], 5)
        self.assertEqual(out["chosen"], 10)
        unsettled = {5: {"cells": 100.0}, 10: {"cells": 110.0}}
        out = rules.plateau_choice([5, 10], unsettled, 2.0)
        self.assertFalse(out["settled"])
        self.assertEqual(out["chosen"], 10)


class DecisionRulesTest(unittest.TestCase):
    def test_autogap_rule(self):
        ex = [{"benchmark": b, "bar_pass": True, "skew_faces_gt4": 2} for b in ("ahmed", "ev_car")]
        no = [{"benchmark": b, "bar_pass": True, "skew_faces_gt4": 1} for b in ("ahmed", "ev_car")]
        self.assertEqual(rules.autogap_decision(ex, no, 2.0)["choice"], "extra")
        ex[0]["skew_faces_gt4"] = 5
        self.assertEqual(rules.autogap_decision(ex, no, 2.0)["choice"], "noextra")
        ex[0]["bar_pass"] = False
        ex[1]["bar_pass"] = False
        self.assertEqual(rules.autogap_decision(ex, no, 2.0)["choice"], "noextra")

    def test_classification_and_decision_table(self):
        self.assertEqual(rules.classify_effect([0.2, 0.3, 0.01], 0.1), "clear_positive")
        self.assertEqual(rules.classify_effect([0.02, -0.03], 0.1), "clear_null")
        self.assertEqual(rules.classify_effect([0.2], 0.1), "borderline")
        self.assertEqual(rules.classify_effect([0.2, -0.2], 0.1), "borderline")
        self.assertEqual(rules.decision_table_action("clear_positive", kind="main", is_gate=True)["action"],
                         "guard_rail")
        self.assertEqual(rules.decision_table_action("clear_positive", kind="2fi")["action"], "step4")
        self.assertEqual(rules.decision_table_action("borderline", kind="2fi")["action"], "report")
        self.assertEqual(rules.decision_table_action("borderline", is_categorical=True)["action"], "step4")
        action = rules.decision_table_action("borderline", followup_quadratic=0.5,
                                             followup_effects=[0.5, 0.6], threshold=0.1)
        self.assertEqual(action["action"], "step4")
        self.assertEqual(rules.midpoint_round(3, 10), 7)
        self.assertAlmostEqual(rules.quadratic_contrast(1.0, 2.0, 1.3), 0.2)

    def test_step4_rank_and_ties(self):
        pts = [
            {"name": "a", "worst_coverage": 0.90, "mean_coverage": 0.92, "sourced": False,
             "median_mesh_core_hours": 2.0, "index": 0},
            {"name": "b", "worst_coverage": 0.895, "mean_coverage": 0.93, "sourced": False,
             "median_mesh_core_hours": 1.0, "index": 1},
            {"name": "c", "worst_coverage": 0.80, "mean_coverage": 0.95, "sourced": False,
             "median_mesh_core_hours": 0.5, "index": 2},
        ]
        out = rules.step4_rank(pts, 0.01)
        self.assertEqual(out["tied"], ["b", "a"])
        self.assertEqual(out["ordered"][-1], "c")

    def test_step7_step8_step9(self):
        base = {"ahmed": {"cd": 0.3, "cl": 1.0}}
        other = {"ahmed": {"cd": 0.32, "cl": 1.0}}
        out = rules.step7_compare(base, other, 0.01)
        self.assertTrue(out["exceeds_threshold"])
        self.assertEqual(out["exceeded"], ["ahmed:cd"])
        runs = [{"benchmark": "ahmed", "diverged": False, "converged": True},
                {"benchmark": "motorbike", "diverged": True, "converged": False}]
        self.assertTrue(rules.step8_robustness_pass(runs)["pass"])
        self.assertFalse(rules.step9_decision([2.0], 1.0, bar_pass_low=False, bar_pass_high=True)
                         ["join_search"])
        self.assertTrue(rules.step9_decision([2.0], 1.0, bar_pass_low=True, bar_pass_high=True)
                        ["join_search"])
        self.assertFalse(rules.step9_decision([0.5], 1.0, bar_pass_low=True, bar_pass_high=True)
                         ["join_search"])


class InletProbeTest(unittest.TestCase):
    def test_stagnation_probe_location_upstream(self):
        cfg = {"flow": {"direction": "-z"}, "outputs": {"downforce_axis": "-y"},
               "domain_box": {"min": [-1, -0.1, -6], "max": [1, 2, 4]}}
        bounds = ((0.0, 0.0, 0.0), (0.5, 0.4, 1.0))
        probe = stagnation_probe(cfg, bounds)
        self.assertAlmostEqual(probe["flow_length"], 1.0)
        # flow -z: upstream is +z, body front at z=1.0 -> probe at z=2.0
        self.assertAlmostEqual(probe["location"][2], 2.0)
        self.assertEqual(probe["location"][0], 0.25)
        self.assertAlmostEqual(probe["location"][1], 0.2)

    def test_stagnation_probe_is_on_the_symmetry_face_when_no_plane_is_set(self):
        # Regression: without symmetry_plane the probe sat at the half body's middle.
        bounds = ((0.0, 0.0, 0.0), (0.7, 0.4, 1.0))
        cfg = {"flow": {"direction": "-z"}, "outputs": {"downforce_axis": "-y"},
               "domain_box": {"min": [0, -0.1, -6], "max": [3, 2, 4]}}
        for faces, patches in (({"-x": "symmetry", "+x": "farField"}, {}),
                               ({"-x": "mid", "+x": "farField"}, {"symmetry": "mid"})):
            probe = stagnation_probe({**cfg, "domain_faces": faces, "patches": patches}, bounds)
            self.assertAlmostEqual(probe["location"][0], 0.0, places=4)
        full = stagnation_probe({**cfg, "domain_faces": {"-x": "farField", "+x": "farField"}}, bounds)
        self.assertAlmostEqual(full["location"][0], 0.35)

    def test_probe_dat_and_intensity(self):
        text = "# Probe 0 (0 0 1)\n# Time k omega\n0 0.1 10\n200 0.15 20\n"
        parsed = parse_probe_dat(text)
        self.assertEqual(parsed["time"], 200.0)
        self.assertEqual(parsed["values"], {"k": 0.15, "omega": 20.0})
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            case = Path(tmp)
            (case / "case_config.json").write_text(
                '{"flow": {"velocity": 20.0}, "turbulence": {"intensity": 0.02}}',
                encoding="utf-8",
            )
            d = case / "postProcessing" / "inletProbe" / "200"
            d.mkdir(parents=True)
            (d / "inletProbe.dat").write_text(text, encoding="utf-8")
            summary = inlet_turbulence_summary(case)
        self.assertTrue(summary["available"])
        self.assertAlmostEqual(summary["intensity"], (2.0 * 0.15 / 3.0) ** 0.5 / 20.0)
        self.assertIn("below_half_inlet", summary)

    def test_probe_field_files_as_written_by_openfoam_v2606(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            case = Path(tmp)
            (case / "case_config.json").write_text(
                '{"flow": {"velocity": 20.0}, "turbulence": {"intensity": 0.005}}',
                encoding="utf-8",
            )
            d = case / "postProcessing" / "inletProbe" / "0"
            d.mkdir(parents=True)
            (d / "k").write_text("# Probe 0 (0 0.25 0.75)\n# Time 0\n200 0.0089242957\n", encoding="utf-8")
            (d / "omega").write_text("# Probe 0 (0 0.25 0.75)\n# Time 0\n200 61.303701\n", encoding="utf-8")
            summary = inlet_turbulence_summary(case)
        self.assertTrue(summary["available"])
        self.assertEqual(summary["time"], 200.0)
        self.assertAlmostEqual(summary["k"], 0.0089242957)
        self.assertAlmostEqual(summary["omega"], 61.303701)


if __name__ == "__main__":
    unittest.main()
