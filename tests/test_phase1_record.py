"""Tests for the Phase 1 step 1 record builder and its recorded artifact."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))
sys.path.insert(0, str(REPO_ROOT))

from benchmarks import phase1_record as record  # noqa: E402

ARTIFACT_PATH = REPO_ROOT / "benchmarks" / "sensitivity" / "spaces" / "phase1_step1_results.json"


def _row(name: str, bench: str, *, bar_pass: bool, coverage: float = 0.9) -> dict:
    return {
        "name": name,
        "step": "1",
        "benchmark": bench,
        "stack": "A",
        "gated": bench != "motorbike",
        "present": True,
        "bar": {"pass": bar_pass, "failures": [] if bar_pass else ["rule1: test failure"]},
        "coverage": coverage,
        "thickness_built": 0.6,
        "thickness_patches": {},
        "skew_faces_gt4": 0,
        "wetted_faces": 1000.0,
        "skew_faces_per_10k": 0.0,
        "cells": 1000,
        "max_skewness": 1.0,
        "max_non_ortho": 50.0,
        "mesh_fatal": [],
        "layering": {"available": True, "illegal_faces": 0, "has_illegal": False,
                     "snappy_time_s": 10.0, "complete": True},
        "iterations": {"snap_iterations": None, "layer_iterations": None},
    }


def _noise_rows(overrides=None, failing=None) -> list[dict]:
    """Minimal complete step-1 anchor rows for all decision geometries."""
    overrides = overrides or {}
    failing = set(failing or ())
    rows = []
    for bench in record.DECISION_BENCHMARKS:
        for cores in (16, 32, 48):
            for name, cov in (
                (f"p1_s1_tutorial_{bench}_{cores}c", 0.80),
                (f"p1_s1_rapidfoam_{bench}_{cores}c", 0.85),
                (f"p1_s1_rapidfoam_middle_{bench}_{cores}c", 0.86),
                (f"p1_s1_rapidfoam_hardest_{bench}_{cores}c", 0.87),
            ):
                coverage = overrides.get((name, "coverage"), cov)
                rows.append(_row(name, bench, bar_pass=name not in failing, coverage=coverage))
    return rows


class Phase1RecordTest(unittest.TestCase):
    def test_group_anchor_rows_and_all_repeats_bar_rule(self):
        rows = _noise_rows(failing={"p1_s1_rapidfoam_ahmed_0deg_16c"})
        groups = record.group_anchor_rows(rows)
        by_core = record._require_group(groups, "A", "rapidfoam", "ahmed_0deg")
        status = record._bar_repeats(by_core)
        self.assertEqual(status["repeats_passing"], 2)
        self.assertTrue(status["bar_pass_any"])
        self.assertFalse(status["bar_pass_all"])

    def test_noise_hierarchy_at_point_a_and_middle_fallback(self):
        # tutorial spread 0.02 (0.80/0.82/0.81); rapidfoam spread 0.01 (0.85/0.86/0.85).
        overrides = {}
        base_tut = (0.80, 0.82, 0.81)
        base_rf = (0.85, 0.86, 0.85)
        for idx, cores in enumerate((16, 32, 48)):
            overrides[(f"p1_s1_tutorial_ahmed_0deg_{cores}c", "coverage")] = base_tut[idx]
            overrides[(f"p1_s1_rapidfoam_ahmed_0deg_{cores}c", "coverage")] = base_rf[idx]
            overrides[(f"p1_s1_rapidfoam_middle_ahmed_0deg_{cores}c", "coverage")] = 0.90 + 0.01 * idx
        # Both anchors clear at point A: larger spread (tutorial) wins, not flagged.
        noise = record.build_noise(_noise_rows(overrides=overrides))
        entry = noise["by_geometry"]["ahmed_0deg"]["A"]["coverage"]
        self.assertAlmostEqual(entry["S"], 0.02)
        self.assertAlmostEqual(entry["T"], 0.04)
        self.assertEqual(entry["source"], "tutorial")
        self.assertFalse(entry["flagged"])
        # Middle RapidFOAM has spread 0.02 (0.90/0.91/0.92) and clears: own spread used.
        mid = noise["by_geometry"]["ahmed_0deg"]["middle"]["coverage"]
        self.assertAlmostEqual(mid["S"], 0.02)
        self.assertEqual(mid["source"], "rapidfoam")
        self.assertFalse(mid["flagged"])
        # Break one tutorial repeat -> RapidFOAM clears alone and is used unflagged.
        rows = _noise_rows(overrides=overrides, failing={"p1_s1_tutorial_ahmed_0deg_16c"})
        noise = record.build_noise(rows)
        entry = noise["by_geometry"]["ahmed_0deg"]["A"]["coverage"]
        self.assertAlmostEqual(entry["S"], 0.01)
        self.assertEqual(entry["source"], "rapidfoam")
        self.assertFalse(entry["flagged"])
        # Break one rapidfoam A repeat too -> both fail, larger spread flagged.
        rows = _noise_rows(overrides=overrides, failing={
            "p1_s1_tutorial_ahmed_0deg_16c", "p1_s1_rapidfoam_ahmed_0deg_16c"})
        noise = record.build_noise(rows)
        entry = noise["by_geometry"]["ahmed_0deg"]["A"]["coverage"]
        self.assertTrue(entry["flagged"])
        self.assertAlmostEqual(entry["S"], 0.02)
        # Break one middle repeat -> point-A S fallback, flagged.
        rows = _noise_rows(overrides=overrides, failing={"p1_s1_rapidfoam_middle_ahmed_0deg_16c"})
        noise = record.build_noise(rows)
        mid = noise["by_geometry"]["ahmed_0deg"]["middle"]["coverage"]
        self.assertTrue(mid["flagged"])
        self.assertEqual(mid["source"], "point_a_fallback")
        self.assertAlmostEqual(mid["S"], 0.02)  # same-geometry point-A S (both A anchors pass here)
        self.assertEqual(mid["fallback_geometry"], "ahmed_0deg")

    def test_r_boundary_conservative_fallback(self):
        t_cover = 0.01
        noise = {
            "t_cover_ev": {"T": t_cover, "S": 0.005, "source": "rapidfoam", "flagged": False},
            "by_geometry": {"ev_car": {"A": {"coverage": {"anchors": {
                "rapidfoam": {"values": {"16": 0.86, "32": 0.86, "48": 0.86}},
                "tutorial": {"values": {"16": 0.89, "32": 0.89, "48": 0.89}},
            }}}}},
        }
        candidate = {"name": "r_0.17", "target_ratio": 0.17, "predicted_last_layer_ratio": 0.17,
                     "ratios": {"ev_car": 0.17}}
        rows = [
            _row("p1_s1_r_0_17_ev_car", "ev_car", bar_pass=True, coverage=0.861),
            _row("p1_s1_r_0_17_tyrrell026_ground_h0112", "tyrrell026_ground_h0112",
                 bar_pass=True, coverage=0.96),
            _row("p1_s1_r_0_17_zerihan_double_datum_h0158", "zerihan_double_datum_h0158",
                 bar_pass=False, coverage=0.96),
        ]
        out = record.build_r_boundary(rows, [candidate], noise)
        self.assertEqual(out["decision"]["frozen_r"], 0.17)
        self.assertIsNone(out["decision"]["lower_measured_bound"])
        self.assertEqual(out["decision"]["basis"], "conservative_working_bound_fallback")
        self.assertFalse(out["candidates"][0]["all_three_clear"])
        # If all three clear and coverage is within T, the measured bound is recorded.
        rows[2] = _row("p1_s1_r_0_17_zerihan_double_datum_h0158",
                       "zerihan_double_datum_h0158", bar_pass=True, coverage=0.98)
        out = record.build_r_boundary(rows, [candidate], noise)
        self.assertEqual(out["decision"]["frozen_r"], 0.17)
        self.assertEqual(out["decision"]["lower_measured_bound"], 0.17)
        self.assertEqual(out["decision"]["basis"], "smallest_clearing_candidate")

    def test_parse_job_outcomes(self):
        tsv = "p1_s1_tutorial_ahmed_0deg_16c\t100\np1_s1_solve_tutorial_ev_car\t101\n"
        sacct = (
            "100|p1_s1_tutorial_ahmed_0deg_16c|COMPLETED|0:0|00:10:00\n"
            "100.batch|batch|COMPLETED|0:0|00:10:00\n"
            "101|p1_s1_solve_tutorial_ev_car|FAILED|1:0|00:05:00\n"
        )
        out = record.parse_job_outcomes(tsv, sacct)
        self.assertEqual(out["count"], 2)
        self.assertEqual(out["states"], {"COMPLETED": 1, "FAILED": 1})
        self.assertEqual(out["failed_cases"], ["p1_s1_solve_tutorial_ev_car"])
        self.assertEqual(out["jobs"]["p1_s1_tutorial_ahmed_0deg_16c"]["cores"], 16)
        self.assertAlmostEqual(out["jobs"]["p1_s1_tutorial_ahmed_0deg_16c"]["core_hours"],
                               16 * 600 / 3600.0)
        self.assertAlmostEqual(out["total_core_hours"], 16 * 900 / 3600.0)


class RecordedStep1ArtifactTest(unittest.TestCase):
    def setUp(self):
        self.assertTrue(ARTIFACT_PATH.is_file(), f"missing {ARTIFACT_PATH}")
        self.doc = json.loads(ARTIFACT_PATH.read_text(encoding="utf-8"))

    def test_artifact_structure_and_counts(self):
        doc = self.doc
        self.assertEqual(doc["name"], "phase1_step1_results")
        self.assertEqual(doc["plan"]["revision"], 15)
        self.assertEqual(doc["job_outcomes"]["count"], 168)
        self.assertEqual(doc["job_outcomes"]["states"], {"COMPLETED": 164, "FAILED": 4})
        self.assertEqual(doc["evaluation_summary"]["total"], 168)
        self.assertEqual(doc["evaluation_summary"]["gated"], 156)
        self.assertEqual(len(doc["rows"]), 168)
        self.assertEqual(doc["early_solves"]["count"], 6)
        self.assertEqual(doc["early_solves"]["diverged"], [])
        self.assertEqual(set(doc["noise"]["by_geometry"]), set(record.DECISION_BENCHMARKS))
        self.assertNotIn("motorbike", doc["noise"]["by_geometry"])
        for bench in record.DECISION_BENCHMARKS:
            for stack in ("A", "middle", "hardest"):
                for metric in ("cells", "max_non_ortho", "max_skewness", "coverage",
                               "thickness_built", "skew_faces_gt4", "skew_faces_per_10k"):
                    entry = doc["noise"]["by_geometry"][bench][stack][metric]
                    self.assertAlmostEqual(entry["T"], 2.0 * entry["S"])
        self.assertAlmostEqual(doc["noise"]["t_cover_ev"]["T"], 0.0038, places=6)
        self.assertEqual(doc["r_boundary"]["decision"]["frozen_r"], 0.17)
        self.assertIsNone(doc["r_boundary"]["decision"]["lower_measured_bound"])
        self.assertEqual(len(doc["r_boundary"]["candidates"]), 6)
        self.assertEqual(len(doc["anchor_outcomes"]["records"]), 48)


if __name__ == "__main__":
    unittest.main()
