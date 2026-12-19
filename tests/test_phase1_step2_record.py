"""Tests for the Phase 1 step 2(a) plateau record and step 2(b) spec manifest."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))
sys.path.insert(0, str(REPO_ROOT))

from benchmarks import (  # noqa: E402
    phase1,
    phase1_record,
)
from benchmarks import phase1_step2_record as record  # noqa: E402

RESULTS_PATH = REPO_ROOT / "benchmarks" / "sensitivity" / "spaces" / "phase1_step2a_results.json"
EXTENSION_RESULTS_PATH = (REPO_ROOT / "benchmarks" / "sensitivity" / "spaces"
                          / "phase1_step2a_extension_results.json")
SPECS_PATH = REPO_ROOT / "benchmarks" / "sensitivity" / "spaces" / "phase1_step2b_specs.json"
EXTENSION_PATH = (REPO_ROOT / "benchmarks" / "sensitivity" / "spaces"
                  / "phase1_step2a_extension_specs.json")
METRICS = record.STEP2A_METRICS


def _case_rows(levels, values, geometries):
    rows_by_name = {}
    cases = {}
    for level in levels:
        cases[level] = {}
        for geom in geometries:
            name = f"case_{level}_{geom}"
            cases[level][geom] = name
            value = values.get(geom, {}).get(level, 0.0)
            rows_by_name[name] = {
                "name": name, "present": True,
                **{metric: value for metric in METRICS},
            }
    return cases, rows_by_name


def _thresholds(geometries, value: float = 1.0):
    return {geom: {metric: value for metric in METRICS} for geom in geometries}


class PlateauRuleTest(unittest.TestCase):
    def test_one_level_margin_and_global_geometry(self):
        geoms = ["g1", "g2"]
        levels = [5, 10, 15, 20]
        values = {
            "g1": {5: 0.0, 10: 5.0, 15: 5.5, 20: 5.6},   # settles at 10
            "g2": {5: 0.0, 10: 0.5, 15: 0.6, 20: 0.7},   # settles at 5
        }
        cases, rows = _case_rows(levels, values, geoms)
        out = record.evaluate_plateau(levels, cases, rows, _thresholds(geoms), geoms)
        self.assertTrue(out["settled"])
        self.assertEqual(out["settled_at"], 10)
        self.assertEqual(out["chosen"], 15)
        self.assertEqual(out["geometries"]["g1"]["settled_at"], 10)
        self.assertEqual(out["geometries"]["g2"]["settled_at"], 5)

    def test_unsettled_uses_largest_level_and_records_it(self):
        geoms = ["g1"]
        levels = [5, 10, 15, 20]
        values = {"g1": {5: 0.0, 10: 0.0, 15: 0.0, 20: 2.0}}
        cases, rows = _case_rows(levels, values, geoms)
        out = record.evaluate_plateau(levels, cases, rows, _thresholds(geoms), geoms)
        self.assertFalse(out["settled"])
        self.assertIsNone(out["settled_at"])
        self.assertEqual(out["chosen"], 20)

    def test_missing_metric_raises(self):
        geoms = ["g1"]
        levels = [5, 10]
        cases, rows = _case_rows(levels, {}, geoms)
        rows[cases[10]["g1"]]["coverage"] = None
        with self.assertRaises(ValueError):
            record.evaluate_plateau(levels, cases, rows, _thresholds(geoms), geoms)


class Step2RecordTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.inputs = phase1.load_phase1_inputs()
        cls.specs = record.step2a_specs(cls.inputs)
        cls.geometries = list(phase1_record.DECISION_BENCHMARKS)

    def test_groups_use_isolated_sweeps(self):
        groups = record.step2a_groups(self.specs, self.geometries)
        self.assertEqual(sorted(groups["nSolveIter"]), [30, 100, 200, 300])
        self.assertEqual(sorted(groups["nFeatureSnapIter"]), [10, 15, 20])
        self.assertEqual(sorted(groups["snap_nRelaxIter"]), [5, 10, 15, 20])
        self.assertEqual(sorted(groups["layer_nRelaxIter"]), [3, 15, 30, 60])
        self.assertEqual(sorted(groups["nLayerIter"]), [50, 75, 150, 200])
        for setting, levels in groups.items():
            for level, cases in levels.items():
                self.assertEqual(len(cases), len(self.geometries), f"{setting}={level}")

    def test_step2b_manifest_has_24_cases_with_budgets(self):
        budgets = {"snap": {"nSolveIter": 300, "nFeatureSnapIter": 20, "nRelaxIter": 20},
                   "layers": {"nRelaxIter": 60, "nLayerIter": 75}}
        manifest = record.build_step2b_manifest(self.inputs, budgets)
        self.assertEqual(len(manifest["cases"]), 24)
        self.assertEqual(manifest["budgets"], budgets)
        names = [case["name"] for case in manifest["cases"]]
        self.assertEqual(len(names), len(set(names)))
        self.assertTrue(all(case["step"] == "2b" for case in manifest["cases"]))
        self.assertTrue(all(budgets in case["overrides"] for case in manifest["cases"]))
        on = [c for c in manifest["cases"] if "_autogap_on_" in c["name"]]
        off = [c for c in manifest["cases"] if "_autogap_noextra_" in c["name"]]
        self.assertEqual((len(on), len(off)), (12, 12))

    def test_extension_specs_and_combined_groups(self):
        extension = phase1.step2a_extension_specs(self.inputs)
        self.assertEqual(len(extension), 72)
        self.assertTrue(all(case["step"] == "2a_ext" for case in extension))
        original_names = {case["name"] for case in self.specs}
        ext_names = [case["name"] for case in extension]
        self.assertEqual(len(ext_names), len(set(ext_names)))
        self.assertFalse(original_names & set(ext_names))
        groups = record.step2a_groups(list(self.specs) + list(extension), self.geometries)
        self.assertEqual(sorted(groups["nSolveIter"]), [30, 100, 200, 300, 400, 500])
        self.assertEqual(sorted(groups["nFeatureSnapIter"]), [10, 15, 20, 25, 30])
        self.assertEqual(sorted(groups["layer_nRelaxIter"]), [3, 15, 30, 60, 90, 120])


class RecordedStep2ArtifactTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        assert RESULTS_PATH.is_file(), f"missing {RESULTS_PATH}"
        assert SPECS_PATH.is_file(), f"missing {SPECS_PATH}"
        cls.doc = json.loads(RESULTS_PATH.read_text(encoding="utf-8"))
        cls.specs = json.loads(SPECS_PATH.read_text(encoding="utf-8"))
        cls.inputs = phase1.load_phase1_inputs()

    def test_results_counts_and_plateau_choices(self):
        doc = self.doc
        self.assertEqual(doc["name"], "phase1_step2a_results")
        self.assertEqual(doc["plan"]["revision"], 15)
        self.assertEqual(len(doc["rows"]), 252)
        self.assertEqual(doc["job_outcomes"]["count"], 252)
        self.assertEqual(doc["job_outcomes"]["states"], {"COMPLETED": 252})
        summary = doc["evaluation_summary"]
        self.assertEqual(summary["total"], 252)
        self.assertEqual(summary["gated"], 231)
        self.assertEqual(summary["reference"], 21)
        plateau = doc["plateau"]
        self.assertEqual(plateau["selected_budgets"], {
            "snap": {"nSolveIter": 300, "nFeatureSnapIter": 20, "nRelaxIter": 20},
            "layers": {"nRelaxIter": 60, "nLayerIter": 75},
        })
        expected = {"nSolveIter": (300, False), "nFeatureSnapIter": (20, False),
                    "snap_nRelaxIter": (20, True), "layer_nRelaxIter": (60, False),
                    "nLayerIter": (75, True)}
        for setting, (chosen, settled) in expected.items():
            self.assertEqual(plateau["settings"][setting]["chosen"], chosen, setting)
            self.assertEqual(plateau["settings"][setting]["settled"], settled, setting)

    def test_step2b_specs_artifact_matches_budgets(self):
        specs = self.specs
        self.assertEqual(specs["name"], "phase1_step2b_specs")
        self.assertEqual(len(specs["cases"]), 24)
        generated = [entry for entry in phase1.step2_specs(
            self.inputs, step2a_budgets=specs["budgets"]) if entry["step"] == "2b"]
        self.assertEqual(specs["cases"], generated)

    def test_extension_manifest_artifact(self):
        self.assertTrue(EXTENSION_PATH.is_file(), f"missing {EXTENSION_PATH}")
        doc = json.loads(EXTENSION_PATH.read_text(encoding="utf-8"))
        self.assertEqual(doc["name"], "phase1_step2a_extension_specs")
        self.assertEqual(len(doc["cases"]), 72)
        self.assertEqual(doc["extension"]["levels_added"], record.EXTENSION_LEVELS)
        self.assertEqual(doc["cases"], phase1.step2a_extension_specs(self.inputs))

    def test_extension_results_and_final_budgets(self):
        self.assertTrue(EXTENSION_RESULTS_PATH.is_file(), f"missing {EXTENSION_RESULTS_PATH}")
        doc = json.loads(EXTENSION_RESULTS_PATH.read_text(encoding="utf-8"))
        self.assertEqual(doc["name"], "phase1_step2a_extension_results")
        self.assertEqual(len(doc["rows"]), 72)
        self.assertEqual(doc["job_outcomes"]["count"], 72)
        self.assertEqual(doc["job_outcomes"]["states"], {"COMPLETED": 72})
        summary = doc["evaluation_summary"]
        self.assertEqual((summary["total"], summary["gated"], summary["reference"]), (72, 66, 6))
        final = {"snap": {"nSolveIter": 500, "nFeatureSnapIter": 30, "nRelaxIter": 20},
                 "layers": {"nRelaxIter": 120, "nLayerIter": 75}}
        self.assertEqual(doc["selected_budgets"], final)
        self.assertEqual(doc["original_selected_budgets"], {
            "snap": {"nSolveIter": 300, "nFeatureSnapIter": 20, "nRelaxIter": 20},
            "layers": {"nRelaxIter": 60, "nLayerIter": 75},
        })
        for setting in ("nSolveIter", "nFeatureSnapIter", "layer_nRelaxIter"):
            combined = doc["combined_plateau"]["settings"][setting]
            self.assertFalse(combined["settled"], setting)
            self.assertTrue(doc["budget_changes"][setting]["changed"], setting)
        self.assertFalse(doc["budget_changes"]["snap_nRelaxIter"]["changed"])
        self.assertFalse(doc["budget_changes"]["nLayerIter"]["changed"])
        specs = json.loads(SPECS_PATH.read_text(encoding="utf-8"))
        self.assertEqual(specs["budgets"], final)
        self.assertEqual(specs["cases"], doc["step2b_cases"])


if __name__ == "__main__":
    unittest.main()
