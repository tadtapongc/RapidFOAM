"""Tests for the preset-search study kind in benchmarks/sensitivity.py (README-history section 10)."""

from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))
sys.path.insert(0, str(REPO_ROOT))

from benchmarks.run_benchmark import load_benchmark_spec, merge_config  # noqa: E402
from benchmarks.sensitivity import (  # noqa: E402
    _link_large_stls,
    _search_run_entry,
    built_y_plus_summary,
    case_score,
    check_study,
    evaluator_provenance,
    fixed_values_not_written,
    latin_sample,
    load_study,
    merged_search_config,
    print_search_report,
    read_built_y_plus,
    read_foam_dict,
    read_layer_extrusion,
    run_provenance,
    score_search,
    search_case_layers,
    search_combos,
    settings_not_applied,
    unstripped_benchmark_keys,
)

SPACE = [
    {"key": "mesh_params.cells_per_length", "values": [14, 20, 28]},
    {"key": "layers.n_layers", "values": [3, 5]},
    {"key": "schemes.div_U", "values": ["a", "b", "c", "d"]},
]


def _study(**changes):
    study = {
        "name": "search_test",
        "kind": "search",
        "preset": "fast",
        "question": "q",
        "decision": "d",
        "thresholds": {"cl_weight": 0.6667, "tie_pts": 1.0, "heldback_flag_pts": 5.0,
                       "budget_cells_max": 5e6, "budget_wall_hours": 1.0, "budget_cores": 32},
        "seed": 7,
        "n_samples": 3,
        "include_preset": True,
        "space": SPACE,
        "cases": [
            {"benchmark": "ahmed_25deg", "family": "ahmed", "n_procs": 16},
            {"benchmark": "ahmed_35deg", "family": "ahmed", "n_procs": 16},
            {"benchmark": "tyrrell026_ground_h0112", "family": "tyrrell", "n_procs": 16},
            {"benchmark": "tyrrell026_ground_h0224", "family": "tyrrell", "role": "heldback", "n_procs": 16},
            {"benchmark": "drivaer_notchback", "role": "budget", "full_model": True, "n_procs": 32},
        ],
    }
    study.update(changes)
    return study


def _row(combo, bench, family, role="tuning", cd=None, cl=None, cd_ref=None, cl_ref=None, **extra):
    row = {"combo": combo, "benchmark": bench, "family": family, "role": role, "run": True,
           "cd": cd, "cl": cl, "cd_ref": cd_ref, "cl_ref": cl_ref, "status": "converged",
           "usable": True, "mesh_fatal": [], "cells": 1_000_000, "hours": 0.5, "n_procs": 16,
           "full_model": False}
    row.update(extra)
    return row


def _tuning_rows(combo, ahmed_errs, wing_cl_err, wing_cd_err, **extra):
    """Rows for the three tuning cases, built from signed % errors."""
    return [
        _row(combo, "ahmed_25deg", "ahmed", cd=0.3 * (1 + ahmed_errs[0] / 100), cd_ref=0.3, **extra),
        _row(combo, "ahmed_35deg", "ahmed", cd=0.3 * (1 + ahmed_errs[1] / 100), cd_ref=0.3, **extra),
        _row(combo, "tyrrell026_ground_h0112", "tyrrell", cd=0.1 * (1 + wing_cd_err / 100), cd_ref=0.1,
             cl=1.0 * (1 + wing_cl_err / 100), cl_ref=1.0, **extra),
    ]


class LatinSampleTest(unittest.TestCase):
    def test_is_deterministic_for_a_seed(self):
        self.assertEqual(latin_sample(SPACE, 6, 1), latin_sample(SPACE, 6, 1))
        self.assertNotEqual(latin_sample(SPACE, 6, 1), latin_sample(SPACE, 6, 2))

    def test_balances_every_setting_and_draws_distinct_combinations(self):
        combos = latin_sample(SPACE, 12, 3)
        self.assertEqual(len({json.dumps(c, sort_keys=True) for c in combos}), 12)
        for param in SPACE:
            counts = [sum(1 for c in combos if c[param["key"]] == v) for v in param["values"]]
            self.assertLessEqual(max(counts) - min(counts), 1, param["key"])

    def test_refuses_more_samples_than_the_space_holds(self):
        with self.assertRaises(ValueError):
            latin_sample(SPACE, 25, 0)

    def test_combo_c00_is_the_preset_as_shipped(self):
        combos = search_combos(_study())
        self.assertEqual(combos[0], {"name": "c00", "settings": {}})
        self.assertEqual([c["name"] for c in combos], ["c00", "c01", "c02", "c03"])
        self.assertEqual(len(search_combos(_study(include_preset=False))), 3)

    def test_fixed_combinations_follow_the_sample_and_leave_it_unchanged(self):
        fixed = [{"name": "ref20", "settings": {"layers.n_layers": 5}, "note": "why"}]
        combos = search_combos(_study(fixed_combos=fixed))
        self.assertEqual([c["name"] for c in combos], ["c00", "c01", "c02", "c03", "ref20"])
        self.assertEqual(combos[:4], search_combos(_study()))
        self.assertEqual(combos[4], {"name": "ref20", "settings": {"layers.n_layers": 5}})


class CheckSearchTest(unittest.TestCase):
    def test_a_valid_study_has_no_problems(self):
        self.assertEqual(check_study(_study(), "search_test"), [])

    def test_reports_the_mistakes_that_would_spoil_a_round(self):
        bad = _study(preset="quick", n_samples=99, seed="x", thresholds={"tie_pts": 1.0},
                     space=SPACE + [{"key": "parallel.n_procs", "values": [8, 8]}],
                     cases=[{"benchmark": "ahmed_25deg"}, {"benchmark": "no_such", "family": "x", "role": "spare"}])
        text = " | ".join(check_study(bad))
        for expected in ("preset must be", "thresholds.cl_weight", "n_samples 99 exceeds", "seed must be",
                         "reserved", "repeats a value", "needs a 'family'", "unknown benchmark",
                         "role must be"):
            self.assertIn(expected, text)

    def test_checks_fixed_combinations(self):
        bad = [{"name": "c05", "settings": {}}, {"name": "ok1", "settings": {"case_name": "x"}},
               {"name": "ok1", "settings": {}}, {"name": "a b", "settings": {}}, {"name": "ok2", "settings": []}]
        text = " | ".join(check_study(_study(fixed_combos=bad), "search_test"))
        self.assertIn("fixed combination 'c05': name must be letters and digits, not c<number>", text)
        self.assertIn("fixed combination 'ok1': setting 'case_name' is reserved", text)
        self.assertIn("fixed combination 'ok1' is listed twice", text)
        self.assertIn("fixed combination 'a b': name must be letters and digits, not c<number>", text)
        self.assertIn("fixed combination 'ok2': 'settings' must be an object", text)
        self.assertEqual(check_study(_study(fixed_combos=[{"name": "ref20", "settings": {"layers.n_layers": 5}}]),
                                     "search_test"), [])

    def test_checks_the_held_back_comparison(self):
        study = _study()
        study["thresholds"]["heldback_compare"] = "per-case"
        self.assertIn("thresholds.heldback_compare must be \"overall\" or \"family\"",
                      " | ".join(check_study(study, "search_test")))
        study["thresholds"]["heldback_compare"] = "family"
        self.assertEqual(check_study(study, "search_test"), [])
        study["cases"].append({"benchmark": "windsor_squareback_ww", "family": "wheels",
                               "role": "heldback", "n_procs": 16})
        self.assertIn("held-back family 'wheels' has no tuning case to compare with",
                      " | ".join(check_study(study, "search_test")))

    def test_a_case_score_option_must_be_lift(self):
        cases = [dict(c) for c in _study()["cases"]]
        cases[0]["score"] = "drag"
        self.assertIn("case 'ahmed_25deg': 'score' must be \"lift\" when given",
                      check_study(_study(cases=cases), "search_test"))

    def test_checks_the_optional_budget_gates(self):
        th = dict(_study()["thresholds"], budget_layer_coverage_min=50, budget_gate_diverged="yes")
        problems = check_study(_study(thresholds=th), "search_test")
        self.assertIn("thresholds.budget_layer_coverage_min must be a fraction between 0 and 1", problems)
        self.assertIn("thresholds.budget_gate_diverged must be true or false", problems)

    def test_the_shipped_round_one_study_is_valid(self):
        study = load_study("search_fast_r1")
        self.assertEqual(study["preset"], "fast")
        tuning = [c["benchmark"] for c in study["cases"] if c.get("role", "tuning") == "tuning"]
        self.assertEqual(len(tuning), 10)
        held = {c["benchmark"] for c in study["cases"] if c.get("role") == "heldback"}
        self.assertEqual(held, {"tyrrell026_ground_h0224", "tyrrell026_ground_h0448"})
        self.assertEqual(len(search_combos(study)), 31)


class StripBenchmarkMeshTest(unittest.TestCase):
    """strip_benchmark_mesh: a study must remove or search every benchmark mesh setting."""

    TYRRELL = {"benchmark": "tyrrell026_ground_h0112", "family": "tyrrell", "n_procs": 16}

    def test_left_over_benchmark_settings_are_listed(self):
        left = unstripped_benchmark_keys(_study(), self.TYRRELL)
        for key in ("mesh_params.base_cell_size", "mesh_params.near_wake_length_factor",
                    "layers.expansion_ratio", "mesh_quality.layering_relaxed"):
            self.assertIn(key, left)
        self.assertNotIn("snap.multiRegionFeatureSnap", left)  # set-up, not mesh sizing
        self.assertNotIn("layers.n_layers", left)  # searched, so the study value wins

    def test_deleted_or_searched_settings_count_as_stripped(self):
        case = dict(self.TYRRELL, overrides={"mesh_params": None, "layers": None, "mesh_quality": None})
        self.assertEqual(unstripped_benchmark_keys(_study(), case), [])
        study = _study(common_overrides={"mesh_params": {"base_cell_size": None, "surface_level": None,
                                                          "edge_level": None, "far_wake_length_factor": None},
                                         "layers": None, "mesh_quality": None},
                       space=SPACE + [{"key": "mesh_params.near_wake_length_factor", "values": [1.0, 2.0]}])
        self.assertEqual(unstripped_benchmark_keys(study, self.TYRRELL), [])

    def test_check_reports_only_when_the_study_opts_in(self):
        self.assertEqual(check_study(_study(), "search_test"), [])
        problems = " | ".join(check_study(_study(strip_benchmark_mesh=True), "search_test"))
        self.assertIn("case 'ahmed_25deg': benchmark mesh settings not removed or searched: "
                      "mesh_params.near_wake_length_factor, mesh_params.far_wake_length_factor", problems)
        self.assertIn("strip_benchmark_mesh must be true or false",
                      " | ".join(check_study(_study(strip_benchmark_mesh="yes"), "search_test")))


class SettingsAppliedTest(unittest.TestCase):
    def test_matching_config_has_no_problems(self):
        cfg = {"mesh_params": {"base_cell_size": 0.0251, "surface_level": [4, 5]},
               "layers": {"n_layers": 8}, "schemes": {"div_U": "bounded Gauss limitedLinear 1"}}
        settings = {"mesh_params.base_cell_size": 0.02512, "mesh_params.surface_level": [4, 5],
                    "layers.n_layers": 8, "schemes.div_U": "bounded Gauss limitedLinear 1"}
        self.assertEqual(settings_not_applied(cfg, settings), [])

    def test_overridden_or_missing_values_are_reported(self):
        cfg = {"mesh_params": {"near_wake_length_factor": 3.0}, "layers": {"n_layers": 8}}
        problems = settings_not_applied(cfg, {"mesh_params.near_wake_length_factor": 1.5,
                                              "layers.n_layers": 8, "layers.y_plus_target": 40})
        self.assertEqual(len(problems), 2)
        self.assertIn("mesh_params.near_wake_length_factor: asked 1.5, case has 3.0", problems)

    def test_derived_settings_pass_on_the_merged_input(self):
        # Regression: the first version read the generated case_config.json, which keeps only
        # derived values (no cells_per_length, near_wake_level or wake factors), so it rejected
        # every case that searched them.
        study = _study(strip_benchmark_mesh=True)
        case = {"benchmark": "ahmed_25deg", "family": "ahmed", "n_procs": 16}
        combo = {"name": "c01", "settings": {"mesh_params.cells_per_length": 31.25,
                                             "mesh_params.near_wake_level": 3,
                                             "mesh_params.near_wake_length_factor": 0.8}}
        cfg = merged_search_config(study, case, combo)
        self.assertEqual(settings_not_applied(cfg, combo["settings"]), [])


def _design_study(points, **changes):
    """A study whose combinations come from a design file written to a temporary folder."""
    tmp = Path(tempfile.mkdtemp())
    path = tmp / "design.json"
    path.write_text(json.dumps({"design": [{"settings": p} for p in points]}), encoding="utf-8")
    study = _study(design=str(path), include_preset=False, **changes)
    for key in ("space", "n_samples", "seed"):
        study.pop(key)
    return study


POINT_A = {"mesh_params.cells_per_length": 20.0, "mesh_params.surface_level": [4, 5],
           "mesh_params.ground_gap.enabled": True, "mesh_params.ground_gap.level": 3, "layers.n_layers": 6}
POINT_B = dict(POINT_A, **{"mesh_params.ground_gap.enabled": False, "layers.n_layers": 9})
del POINT_B["mesh_params.ground_gap.level"]


class DesignStudyTest(unittest.TestCase):
    def test_design_points_become_combinations_from_c01(self):
        study = _design_study([POINT_A, POINT_B])
        self.assertEqual(check_study(study), [])
        combos = search_combos(study)
        self.assertEqual([c["name"] for c in combos], ["c01", "c02"])
        self.assertEqual(combos[1]["settings"], POINT_B)

    def test_nested_dotted_settings_reach_the_config(self):
        study = _design_study([POINT_A])
        case = study["cases"][0]
        combo = search_combos(study)[0]
        cfg = merged_search_config(study, case, combo)
        self.assertEqual(cfg["mesh_params"]["ground_gap"]["level"], 3)
        self.assertTrue(cfg["mesh_params"]["ground_gap"]["enabled"])
        self.assertEqual(settings_not_applied(cfg, combo["settings"]), [])

    def test_design_settings_count_as_searched_for_the_strip_check(self):
        # Ahmed's own wake factors are left only when the design does not set them.
        study = _design_study([POINT_A], strip_benchmark_mesh=True)
        study["cases"] = [{"benchmark": "ahmed_25deg", "family": "ahmed"}]
        self.assertEqual(unstripped_benchmark_keys(study, study["cases"][0]),
                         ["mesh_params.near_wake_length_factor", "mesh_params.far_wake_length_factor"])
        point = dict(POINT_A, **{"mesh_params.near_wake_length_factor": 1.0,
                                 "mesh_params.far_wake_length_factor": 4.0})
        study = _design_study([point], strip_benchmark_mesh=True)
        study["cases"] = [{"benchmark": "ahmed_25deg", "family": "ahmed"}]
        self.assertEqual(unstripped_benchmark_keys(study, study["cases"][0]), [])

    def test_bad_designs_are_reported(self):
        both = _design_study([POINT_A])
        both["n_samples"] = 3
        self.assertIn("'n_samples' cannot be combined with 'design'", check_study(both))
        missing = _design_study([POINT_A])
        missing["design"] = "no/such/design.json"
        self.assertTrue(any("cannot be read" in p for p in check_study(missing)))
        repeated = _design_study([POINT_A, dict(POINT_A)])
        self.assertIn("design point 1 repeats an earlier point", check_study(repeated))
        reserved = _design_study([{"case_name": "x"}])
        self.assertIn("design point 0: setting 'case_name' is reserved", check_study(reserved))

    def test_draft_from_zero_study_loads_with_a_design(self):
        from benchmarks.preset_space import load_spec, point_to_settings, unit_to_point

        draft = json.loads((REPO_ROOT / "benchmarks" / "sensitivity" / "drafts" / "preset_from_zero.json")
                           .read_text(encoding="utf-8"))
        spec = load_spec(REPO_ROOT / "benchmarks" / "sensitivity" / "spaces" / "preset_from_zero.json")
        points = [point_to_settings(unit_to_point([x] * 10, spec), spec) for x in (0.3, 0.6)]
        tmp = Path(tempfile.mkdtemp()) / "design.json"
        tmp.write_text(json.dumps({"design": [{"settings": p} for p in points]}), encoding="utf-8")
        draft["design"] = str(tmp)
        self.assertEqual(check_study(draft, "preset_from_zero"), [])
        for case in draft["cases"]:
            for combo in search_combos(draft):
                self.assertEqual(settings_not_applied(merged_search_config(draft, case, combo), combo["settings"]),
                                 [], case["benchmark"])

    def test_draft_from_zero_budget_cases_and_auto_gap(self):
        # Decided 2026-12-16 (plan sections 3.3 and 4): EV car binds, motorBike is a reference, DrivAer left.
        draft = json.loads((REPO_ROOT / "benchmarks" / "sensitivity" / "drafts" / "preset_from_zero.json")
                           .read_text(encoding="utf-8"))
        roles = {c["benchmark"]: c.get("role", "tuning") for c in draft["cases"]}
        self.assertEqual({b for b, r in roles.items() if r == "budget"}, {"ev_car"})
        self.assertEqual({b for b, r in roles.items() if r == "reference"}, {"motorbike"})
        self.assertNotIn("drivaer_notchback", roles)
        full = {c["benchmark"]: c.get("full_model") for c in draft["cases"] if c.get("role") in ("budget", "reference")}
        self.assertEqual(full, {"ev_car": False, "motorbike": True})
        self.assertIs(draft["fixed_overrides"]["mesh_params"]["auto_gap"], True)


class SearchLayersTest(unittest.TestCase):
    def test_benchmark_mesh_settings_are_removed_before_the_combination_applies(self):
        study = load_study("search_fast_r1")
        combo = {"name": "c09", "settings": {"layers.n_layers": 3, "mesh_params.cells_per_length": 24}}
        case = next(c for c in study["cases"] if c["benchmark"] == "zerihan_double_datum_h0158")
        _ref, cfg, _dir = load_benchmark_spec(case["benchmark"])
        for layer in search_case_layers(study, case, combo):
            cfg = merge_config(cfg, layer)
        self.assertEqual(cfg["fidelity"], "fast")
        self.assertEqual(cfg["case_name"], "sens_search_fast_r1_c09_zerihan_double_datum_h0158")
        # The wall-resolved 26-layer block is gone: only the combination's key is left.
        self.assertEqual(cfg["layers"], {"n_layers": 3})
        self.assertNotIn("base_cell_size", cfg["mesh_params"])
        self.assertEqual(cfg["mesh_params"]["cells_per_length"], 24)
        self.assertEqual(cfg["mesh_params"]["far_wake_length_factor"], 7.0)  # geometry-specific, kept
        self.assertNotIn("mesh_regions", cfg)
        self.assertEqual(cfg["parallel"]["n_procs"], 16)


class FixedValuesTest(unittest.TestCase):
    """Plan §3.2: fixed values are set by the study and checked in the generated dictionaries."""

    DICT = """FoamFile { version 2.0; object x; }
// comment
#include "something"
snapControls
{
    nSolveIter          30;   /* block */
    implicitFeatureSnap false;
}
solvers { "(U|k|omega)" { solver PBiCGStab; tolerance 1e-08; } }
boundaryField
{
    body   { type nutUSpaldingWallFunction; value uniform 0; }
    ground { type nutUSpaldingWallFunction; }
    inlet  { type calculated; }
}
features ( a b ( c d ) );
"""

    def setUp(self):
        self.case = Path(tempfile.mkdtemp())
        (self.case / "system").mkdir()
        (self.case / "system" / "d").write_text(self.DICT, encoding="utf-8")

    def test_reads_nested_entries(self):
        doc = read_foam_dict(self.case / "system" / "d")
        self.assertEqual(doc["snapControls"]["nSolveIter"], "30")
        self.assertEqual(doc["solvers"]["(U|k|omega)"]["tolerance"], "1e-08")
        self.assertEqual(doc["boundaryField"]["body"]["value"], "uniform 0")
        self.assertEqual(doc["features"], "( a b ( c d ) )")

    def test_matching_values_pass(self):
        expect = {"system/d": {"snapControls/nSolveIter": 30, "snapControls/implicitFeatureSnap": False,
                               "solvers/(U|k|omega)/tolerance": 1e-8,
                               "boundaryField/*/type": "nutUSpaldingWallFunction"}}
        self.assertEqual(fixed_values_not_written(self.case, expect), [])
        self.assertEqual(fixed_values_not_written(self.case, None), [])

    def test_wrong_missing_and_unwritten_values_are_named(self):
        expect = {"system/d": {"snapControls/nSolveIter": 200, "snapControls/nRelaxIter": 5,
                               "boundaryField/*/type": "nutkWallFunction"},
                  "system/fvSchemes": {"x": 1}}
        problems = fixed_values_not_written(self.case, expect)
        self.assertEqual(len(problems), 4)
        self.assertIn("system/d: snapControls/nSolveIter is '30', expected 200", problems)
        self.assertIn("system/d: snapControls/nRelaxIter missing (expected 5)", problems)
        self.assertIn("system/fvSchemes: file not written", problems)

    def test_one_wall_with_another_wall_function_fails(self):
        path = self.case / "system" / "d"
        path.write_text(self.DICT.replace("ground { type nutUSpaldingWallFunction; }",
                                          "ground { type nutkWallFunction; }"), encoding="utf-8")
        expect = {"system/d": {"boundaryField/*/type": "nutUSpaldingWallFunction"}}
        self.assertEqual(len(fixed_values_not_written(self.case, expect)), 1)

    def test_fixed_overrides_beat_the_case_and_lose_to_the_searched_settings(self):
        study = _study(fixed_overrides={"snap": {"nSolveIter": 30}, "layers": {"n_layers": 5}})
        case = dict(study["cases"][0], overrides={"snap": {"nSolveIter": 200}})
        combo = {"name": "c01", "settings": {"layers.n_layers": 8}}
        cfg = {}
        for layer in search_case_layers(study, case, combo):
            cfg = merge_config(cfg, layer)
        self.assertEqual(cfg["snap"]["nSolveIter"], 30)
        self.assertEqual(cfg["layers"]["n_layers"], 8)

    def test_study_checks_the_keys(self):
        problems = check_study(_study(fixed_overrides=[1], fixed_expect={"system/d": 3}))
        self.assertIn("'fixed_overrides' must be an object", problems)
        self.assertTrue(any(p.startswith("'fixed_expect' must map") for p in problems))

    def test_the_draft_study_writes_every_fixed_value(self):
        # Generates one real case (Ahmed geometry is built in code) from the from-zero draft.
        from benchmarks.preset_space import load_spec, point_to_settings
        from benchmarks.run_benchmark import generate_benchmark_case

        drafts = REPO_ROOT / "benchmarks" / "sensitivity"
        study = json.loads((drafts / "drafts" / "preset_from_zero.json").read_text(encoding="utf-8"))
        study["name"] = "preset_from_zero"
        spec = load_spec(drafts / "spaces" / "preset_from_zero.json")
        points = json.loads((drafts / "spaces" / "standard_window_check.json").read_text(encoding="utf-8"))
        combo = {"name": "c01", "settings": point_to_settings(points["points"]["middle"], spec)}
        case = next(c for c in study["cases"] if c["benchmark"] == "ahmed_25deg")
        out = generate_benchmark_case("ahmed_25deg", case_dir=self.case / "ahmed",
                                      config_overrides=search_case_layers(study, case, combo),
                                      reporter=lambda *a, **k: None)
        self.assertEqual(fixed_values_not_written(Path(out), study["fixed_expect"]), [])
        # The layer pass keeps its own gate: the main gate's 3.2 minFaceWeight does not reach it.
        layering = read_foam_dict(Path(out) / "system" / "snappyHexMeshDict_layering")
        self.assertEqual(layering["meshQualityControls"]["minFaceWeight"], "0.05")


class ScoreSearchTest(unittest.TestCase):
    def test_case_score_weights_lift_for_wings_and_uses_drag_for_bodies(self):
        wing = {"cd": 0.11, "cd_ref": 0.1, "cl": 0.85, "cl_ref": 1.0}
        self.assertAlmostEqual(case_score(wing, 2 / 3), 2 / 3 * 15 + 1 / 3 * 10)
        self.assertAlmostEqual(case_score({"cd": 0.27, "cd_ref": 0.3, "cl": 0.1}, 2 / 3), 10.0)
        self.assertIsNone(case_score({"cd": 0.1, "cd_ref": 0.1, "cl_ref": 1.0}, 2 / 3))

    def test_a_lift_only_case_ignores_drag(self):
        wing = {"cd": 0.15, "cd_ref": 0.1, "cl": 0.9, "cl_ref": 1.0, "score_on": "lift"}
        self.assertAlmostEqual(case_score(wing, 2 / 3), 10.0)
        self.assertAlmostEqual(case_score(dict(wing, cd=None), 2 / 3), 10.0)  # drag not needed
        self.assertIsNone(case_score(dict(wing, cl=None), 2 / 3))

    def test_the_study_marks_lift_only_cases_and_other_cases_keep_both(self):
        cases = [dict(c) for c in _study()["cases"]]
        for c in cases:
            if c["benchmark"] == "tyrrell026_ground_h0112":
                c["score"] = "lift"
        study = _study(n_samples=1, cases=cases)
        rows = _tuning_rows("c00", (2, 2), 10, 60)
        rows[2]["score_on"] = "lift"  # what the evaluator copies from the case
        _report, combos = self._scored(study, rows)
        self.assertAlmostEqual(rows[2]["score"], 10.0)
        self.assertAlmostEqual(rows[2]["cd_err_pct"], 60.0)  # drag still reported
        self.assertAlmostEqual(combos["c00"]["score"], (2.0 + 10.0) / 2)
        # The evaluator copies the case's option onto its rows, even before the case exists.
        entry = _search_run_entry(study, cases[2], {"name": "c00", "settings": {}}, Path("no_such_root"))
        self.assertEqual(entry["score_on"], "lift")
        self.assertNotIn("score_on", _search_run_entry(study, cases[0], {"name": "c00", "settings": {}},
                                                       Path("no_such_root")))

    def _scored(self, study, rows):
        report = score_search(study, rows)
        return report, {c["name"]: c for c in report["combos"]}

    def test_a_family_counts_once_however_many_cases_it_has(self):
        study = _study(n_samples=1)
        rows = _tuning_rows("c00", (10, 20), 6, 3) + _tuning_rows("c01", (1, 1), 30, 30)
        _report, combos = self._scored(study, rows)
        # c00: ahmed mean 15, tyrrell 2/3*6 + 1/3*3 = 5 -> (15 + 5) / 2 = 10
        self.assertAlmostEqual(combos["c00"]["score"], 10.0, places=1)
        self.assertEqual(set(combos["c00"]["family_scores"]), {"ahmed", "tyrrell"})

    def test_ties_within_the_threshold_go_to_the_cheaper_combination(self):
        study = _study(n_samples=2)
        rows = (_tuning_rows("c00", (4, 4), 4, 4, hours=1.0)
                + _tuning_rows("c01", (4.5, 4.5), 4.5, 4.5, hours=0.2)
                + _tuning_rows("c02", (9, 9), 9, 9, hours=0.1))
        report, _ = self._scored(study, rows)
        self.assertEqual(report["contenders"], ["c00", "c01"])
        self.assertEqual(report["leader"], "c01")
        self.assertFalse(report["leader_budget_checked"])

    def test_a_failed_gate_puts_a_combination_out(self):
        study = _study(n_samples=2)
        rows = (_tuning_rows("c00", (9, 9), 9, 9)
                + _tuning_rows("c01", (1, 1), 1, 1)
                + _tuning_rows("c02", (2, 2), 2, 2))
        rows[3]["mesh_fatal"] = ["mesh truncated at maxGlobalCells"]
        rows[7]["status"] = "diverged"
        report, combos = self._scored(study, rows)
        self.assertIn("cap reached", combos["c01"]["status"])
        self.assertIn("diverged", combos["c02"]["status"])
        self.assertIsNone(combos["c01"]["score"])
        self.assertEqual(report["leader"], "c00")

    def test_a_surface_defect_alone_is_reported_but_not_a_gate(self):
        study = _study(n_samples=1)
        rows = _tuning_rows("c00", (1, 1), 1, 1)
        rows[0]["usable"] = False  # e.g. a self-intersecting tunnel-model STL
        _report, combos = self._scored(study, rows)
        self.assertEqual(combos["c00"]["status"], "scored")

    def test_missing_tuning_runs_leave_a_combination_incomplete(self):
        study = _study(n_samples=1)
        rows = _tuning_rows("c00", (1, 1), 1, 1)[:2]
        _report, combos = self._scored(study, rows)
        self.assertEqual(combos["c00"]["status"], "incomplete (2/3 run)")

    def test_budget_halves_full_model_cells_and_scales_wall_time_to_the_budget_cores(self):
        study = _study(n_samples=1)
        rows = (_tuning_rows("c00", (1, 1), 1, 1) + _tuning_rows("c01", (2, 2), 2, 2)
                + [_row("c00", "drivaer_notchback", "drivaer_notchback", role="budget",
                        cells=9_000_000, hours=0.9, n_procs=32, full_model=True),
                   _row("c01", "drivaer_notchback", "drivaer_notchback", role="budget",
                        cells=11_000_000, hours=2.5, n_procs=16, full_model=True)])
        report, combos = self._scored(study, rows)
        self.assertEqual(combos["c00"]["budget"]["verdict"], "ok")
        self.assertEqual(combos["c01"]["budget"]["verdict"], "over")
        self.assertEqual(len(combos["c01"]["budget"]["reasons"]), 2)  # 5.5 M half cells, 1.25 h on 32
        self.assertEqual(report["leader"], "c00")
        self.assertTrue(report["leader_budget_checked"])

    def test_a_held_back_score_far_above_tuning_is_flagged(self):
        study = _study(n_samples=1)
        rows = _tuning_rows("c00", (2, 2), 2, 2) + [
            _row("c00", "tyrrell026_ground_h0224", "tyrrell", role="heldback",
                 cd=0.1, cd_ref=0.1, cl=0.85, cl_ref=1.0),
        ]
        _report, combos = self._scored(study, rows)
        self.assertAlmostEqual(combos["c00"]["heldback_score"], 10.0, places=1)
        self.assertTrue(combos["c00"]["heldback_flag"])

    def test_family_matched_held_back_compares_each_family_with_its_own_tuning_score(self):
        # Tuning: Ahmed 0, Tyrrell 9 -> overall 4.5. Held-back Tyrrell 10.
        rows = _tuning_rows("c00", (0, 0), 9, 9) + [
            _row("c00", "tyrrell026_ground_h0224", "tyrrell", role="heldback",
                 cd=0.1, cd_ref=0.1, cl=0.85, cl_ref=1.0),
        ]
        _report, overall = self._scored(_study(n_samples=1), rows)
        self.assertTrue(overall["c00"]["heldback_flag"])  # 10 > 4.5 + 5
        self.assertNotIn("heldback_family_scores", overall["c00"])
        study = _study(n_samples=1)
        study["thresholds"]["heldback_compare"] = "family"
        _report, fam = self._scored(study, rows)
        self.assertFalse(fam["c00"]["heldback_flag"])  # 10 against Tyrrell's own 9 + 5
        self.assertEqual(fam["c00"]["heldback_family_scores"], {"tyrrell": 10.0})
        self.assertEqual(fam["c00"]["heldback_flagged_families"], [])
        worse = rows[:-1] + [_row("c00", "tyrrell026_ground_h0224", "tyrrell", role="heldback",
                                  cd=0.1, cd_ref=0.1, cl=0.7, cl_ref=1.0)]
        _report, fam = self._scored(study, worse)
        self.assertTrue(fam["c00"]["heldback_flag"])  # 20 > 9 + 5
        self.assertEqual(fam["c00"]["heldback_flagged_families"], ["tyrrell"])


    def _budget_rows(self, **budget):
        rows = _tuning_rows("c00", (1, 1), 1, 1) + _tuning_rows("c01", (2, 2), 2, 2)
        for combo in ("c00", "c01"):
            extra = dict(cells=1_500_000, hours=0.6, n_procs=32, full_model=False)
            extra.update(budget.get(combo, {}))
            rows.append(_row(combo, "drivaer_notchback", "drivaer_notchback", role="budget", **extra))
        return rows

    def test_a_diverged_budget_run_is_out_only_when_the_study_gates_it(self):
        rows = self._budget_rows(c00={"status": "diverged"})
        gated = _study(n_samples=1, thresholds=dict(_study()["thresholds"], budget_gate_diverged=True))
        report, combos = self._scored(gated, rows)
        self.assertEqual(combos["c00"]["budget"]["verdict"], "over")
        self.assertIn("drivaer_notchback: diverged", combos["c00"]["budget"]["reasons"])
        self.assertEqual(combos["c01"]["budget"]["verdict"], "ok")
        self.assertEqual(report["leader"], "c01")
        # A study without the key (round 1) keeps its old verdicts.
        _report, combos = self._scored(_study(n_samples=1), self._budget_rows(c00={"status": "diverged"}))
        self.assertEqual(combos["c00"]["budget"]["verdict"], "ok")

    def test_budget_layer_coverage_below_the_minimum_is_out(self):
        th = dict(_study()["thresholds"], budget_layer_coverage_min=0.5)
        rows = self._budget_rows(c00={"layer_coverage": 0.0012}, c01={"layer_coverage": 0.73})
        _report, combos = self._scored(_study(n_samples=1, thresholds=th), rows)
        self.assertEqual(combos["c00"]["budget"]["verdict"], "over")
        self.assertIn("drivaer_notchback: prism layers on 0.1 % of wall faces (minimum 50 %)",
                      combos["c00"]["budget"]["reasons"])
        self.assertEqual(combos["c01"]["budget"]["verdict"], "ok")
        self.assertEqual(combos["c01"]["budget"]["cases"][0]["layer_coverage"], 0.73)
        # Coverage that could not be read is not a pass.
        _report, combos = self._scored(_study(n_samples=1, thresholds=th),
                                       self._budget_rows(c00={"layer_coverage": None}))
        self.assertIn("drivaer_notchback: layer coverage not found", combos["c00"]["budget"]["reasons"])
        # A study without the key (round 1) ignores coverage.
        _report, combos = self._scored(_study(n_samples=1), self._budget_rows(c00={"layer_coverage": 0.0}))
        self.assertEqual(combos["c00"]["budget"]["verdict"], "ok")

    def test_a_reference_case_is_reported_but_never_a_gate(self):
        # motorBike (plan section 4): every number published, nothing judged on it.
        study = _study(n_samples=1)
        study["cases"].append({"benchmark": "motorbike", "role": "reference", "full_model": True, "n_procs": 64})
        self.assertEqual(check_study(study, "search_test"), [])
        rows = self._budget_rows(c00={"layer_coverage": 0.7}, c01={"layer_coverage": 0.7}) + [
            _row("c00", "motorbike", "motorbike", role="reference", status="diverged", cells=40_000_000,
                 hours=9.0, n_procs=64, full_model=True, layer_coverage=0.01),
            _row("c01", "motorbike", "motorbike", role="reference", cells=3_000_000, hours=0.4, n_procs=64,
                 full_model=True, layer_coverage=0.8),
        ]
        gated = _study(n_samples=1, thresholds=dict(_study()["thresholds"], budget_gate_diverged=True,
                                                     budget_layer_coverage_min=0.5))
        gated["cases"] = study["cases"]
        report, combos = self._scored(gated, rows)
        self.assertEqual(combos["c00"]["status"], "scored")  # the diverged, huge reference run gates nothing
        self.assertEqual(combos["c00"]["budget"]["verdict"], "ok")
        self.assertEqual(report["leader"], "c00")
        ref = combos["c00"]["reference"]
        self.assertEqual([r["benchmark"] for r in ref], ["motorbike"])
        self.assertEqual((ref[0]["status"], ref[0]["cells"], ref[0]["layer_coverage"]), ("diverged", 40_000_000, 0.01))
        self.assertEqual(ref[0]["core_hours"], 576.0)
        self.assertNotIn("reference", _report_combo(self, _study(n_samples=1), self._budget_rows(), "c00"))

    def test_only_tuning_and_held_back_cases_need_a_family(self):
        study = _study()
        study["cases"].append({"benchmark": "motorbike", "role": "reference", "n_procs": 64})
        self.assertEqual(check_study(study, "search_test"), [])
        study["cases"][-1]["role"] = "heldback"
        self.assertIn("case 'motorbike' needs a 'family'", " | ".join(check_study(study, "search_test")))



def _report_combo(test, study, rows, name):
    _report, combos = test._scored(study, rows)
    return combos[name]


LAYER_LOG = """Layer addition iteration 0
Extruding 141725 out of 190498 faces (74.397107%). Removed extrusion at 33227 faces.
Layer addition iteration 1
Extruding 91468 out of 190498 faces (48.015202%). Removed extrusion at 30311 faces.
Layer addition iteration 47
Extruding 227 out of 190498 faces (0.11916136%). Removed extrusion at 2 faces.
"""


def _write_resolved(case_dir, **resolved):
    case_dir.mkdir(parents=True, exist_ok=True)
    (case_dir / "case_config.json").write_text(json.dumps({"layers": {"_resolved": resolved}}))


class BuiltYPlusTest(unittest.TestCase):
    """notes/search_standard_r1.md deviation 1: report the y+ each case was built with, not only its label."""

    def test_reads_the_target_and_the_clamped_y_plus(self):
        with tempfile.TemporaryDirectory() as tmp:
            case = Path(tmp) / "case"
            _write_resolved(case, y_plus_target=40, y_plus_effective=15.04, clamped=True, fit_applied=False)
            self.assertEqual(read_built_y_plus(case),
                             {"target": 40.0, "built": 15.0, "clamped": True, "fit_applied": False})
            _write_resolved(case, y_plus_target=None, y_plus_effective=None)
            self.assertIsNone(read_built_y_plus(case))  # absolute first layer without a resolved y+
            self.assertIsNone(read_built_y_plus(Path(tmp) / "missing"))

    def test_generated_cases_carry_their_built_y_plus_before_any_run(self):
        study = _study()
        with tempfile.TemporaryDirectory() as tmp:
            _write_resolved(Path(tmp) / "sens_search_test_c00_ahmed_25deg", y_plus_target=30,
                            y_plus_effective=23.0, clamped=True)
            entry = _search_run_entry(study, study["cases"][0], {"name": "c00", "settings": {}}, Path(tmp))
        self.assertFalse(entry["run"])
        self.assertEqual(entry["y_plus"]["built"], 23.0)

    def test_each_combination_reports_its_built_range_and_clamp_count(self):
        study = _study(n_samples=1)
        y_plus = iter([{"target": 30.0, "built": b, "clamped": c, "fit_applied": False}
                       for b, c in ((30.0, False), (23.0, True), (9.0, True))])
        rows = _tuning_rows("c00", (4, 4), 4, 4) + _tuning_rows("c01", (5, 5), 5, 5)
        for row in rows[:3]:
            row["y_plus"] = next(y_plus)
        report = score_search(study, rows)
        combos = {c["name"]: c for c in report["combos"]}
        self.assertEqual(combos["c00"]["y_plus_built"],
                         {"target": 30.0, "min": 9.0, "max": 30.0, "clamped": 2, "cases": 3})
        self.assertIsNone(combos["c01"]["y_plus_built"])
        self.assertEqual(combos["c00"]["score"], 4.0)  # reported, never scored
        with mock.patch("sys.stdout", new_callable=io.StringIO) as out:
            print_search_report(report)
        self.assertIn("30: 9-30 (2/3 clamped)", out.getvalue())

    def test_mixed_targets_are_all_listed(self):
        summary = built_y_plus_summary([{"y_plus": {"target": 20.0, "built": 20.0, "clamped": False}},
                                        {"y_plus": {"target": 40.0, "built": 16.0, "clamped": True}}, {}])
        self.assertEqual(summary["target"], [20.0, 40.0])
        self.assertEqual(summary["cases"], 2)


class LayerExtrusionTest(unittest.TestCase):
    def test_reads_the_last_extrusion_line_of_the_layer_log(self):
        with tempfile.TemporaryDirectory() as tmp:
            case = Path(tmp)
            (case / "log.snappyHexMesh.layering").write_text(LAYER_LOG)
            (case / "log.snappyHexMesh").write_text("Extruding 9 out of 10 faces (90%).\n")
            self.assertAlmostEqual(read_layer_extrusion(case), 227 / 190498)

    def test_falls_back_to_the_snappy_log_and_returns_none_without_one(self):
        with tempfile.TemporaryDirectory() as tmp:
            case = Path(tmp)
            self.assertIsNone(read_layer_extrusion(case))
            (case / "log.snappyHexMesh").write_text("Extruding 9 out of 10 faces (90%).\n")
            self.assertAlmostEqual(read_layer_extrusion(case), 0.9)
            (case / "log.snappyHexMesh").write_text("no layers here\n")
            self.assertIsNone(read_layer_extrusion(case))


@unittest.skipUnless(os.name == "posix", "symlinks are made on the cluster only")
class SharedStlTest(unittest.TestCase):
    def test_identical_large_stls_share_one_copy_and_different_ones_stay(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            shared = root / "_shared" / "bench"
            for case, text in (("a", "x" * 2000), ("b", "x" * 2000), ("c", "y" * 2000), ("d", "x" * 10)):
                tri = root / case / "constant" / "triSurface"
                tri.mkdir(parents=True)
                (tri / "body.stl").write_text(text)
                _link_large_stls(root / case, shared, over_mb=0.001)
            self.assertEqual((shared / "body.stl").read_text(), "x" * 2000)
            for case in ("a", "b"):
                stl = root / case / "constant" / "triSurface" / "body.stl"
                self.assertTrue(stl.is_symlink())
                self.assertEqual(stl.read_text(), "x" * 2000)
            self.assertFalse((root / "c" / "constant" / "triSurface" / "body.stl").is_symlink())
            self.assertFalse((root / "d" / "constant" / "triSurface" / "body.stl").is_symlink())  # small


JOB_LOG = """==========================================
SLURM_JOB_ID = {jid}
==========================================
==============================================
Job ID   : {jid}
Node     : cpu-sr850-01.stg
Cores    : 16
QoS      : cu_hpc
Started  : Tue Dec  8 20:10:18 +07 2026
==============================================
>>> Job exiting...
==============================================
Job finished at Tue Dec  8 21:40:18 +07 2026
==============================================
"""

FOAM_HEADER = """/*---------------------------------------------------------------------------*\\
| =========                 |                                                 |
|  \\\\    /   O peration     | Version:  2606                                  |
\\*---------------------------------------------------------------------------*/
Build  : _481094fdf3-20260618 OPENFOAM=2606 version=v2606
Arch   : "LSB;label=32;scalar=64"
Exec   : simpleFoam -parallel
"""


class RunProvenanceTest(unittest.TestCase):
    def test_reads_job_log_and_openfoam_build(self):
        with tempfile.TemporaryDirectory() as tmp:
            case = Path(tmp) / "sens_x_c00_ahmed"
            case.mkdir()
            (case / "sens_x_c00_ahmed_337001.log").write_text(JOB_LOG.format(jid=337001))
            (case / "sens_x_c00_ahmed_337368.log").write_text(JOB_LOG.format(jid=337368))
            (case / "log.simpleFoam").write_text(FOAM_HEADER)
            prov = run_provenance(case)
        self.assertEqual(prov["job_ids"], [337001, 337368])
        self.assertEqual(prov["job_id"], 337368)  # the newest job describes the run
        self.assertEqual(prov["node"], "cpu-sr850-01.stg")
        self.assertEqual(prov["cores"], 16)
        self.assertEqual(prov["started"], "2026-12-08T20:10:18+07:00")
        self.assertEqual(prov["finished"], "2026-12-08T21:40:18+07:00")
        self.assertEqual(prov["elapsed_hours"], 1.5)
        self.assertEqual(prov["openfoam_build"], "_481094fdf3-20260618 OPENFOAM=2606 version=v2606")

    def test_missing_files_stay_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            case = Path(tmp) / "case"
            case.mkdir()
            (case / "case_77.log").write_text("Job ID   : 77\n")  # killed before it logged anything else
            prov = run_provenance(case)
        self.assertEqual(prov["job_id"], 77)
        for key in ("node", "cores", "started", "finished", "elapsed_hours", "openfoam_build"):
            self.assertIsNone(prov[key], key)

    def test_evaluator_provenance_names_code_and_machine(self):
        prov = evaluator_provenance(Path("cases"))
        self.assertEqual(set(prov), {"git_commit", "git_dirty", "rapidfoam_version", "python", "host", "cases_root"})
        self.assertTrue(prov["rapidfoam_version"])
        self.assertEqual(prov["cases_root"], "cases")


if __name__ == "__main__":
    unittest.main()
