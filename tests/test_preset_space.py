"""Tests for the from-zero study's search space (benchmarks/preset_space.py)."""

from __future__ import annotations

import json
import random
import sys
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))
sys.path.insert(0, str(REPO_ROOT))

from benchmarks.preset_space import (  # noqa: E402
    DIM_NAMES,
    PHASE1_SCREEN_FACTORS,
    benchmark_facts,
    build_pool,
    cells_per_length,
    check_spec,
    design_coords,
    last_layer_ratio,
    level_counts,
    load_spec,
    max_surface_level_check,
    maximin_select,
    maxpro_select,
    maxpro_terms,
    mesh_stability_point,
    point_problems,
    point_to_settings,
    r_boundary_candidates,
    resolution_v_design,
    unit_to_point,
    verify_resolution_v_design,
    y_plus_check,
)
from rapidfoam.config import DEFAULT_CONFIG, deep_merge  # noqa: E402
from rapidfoam.meshing.layers import resolve_layers  # noqa: E402
from rapidfoam.meshing.params import compute_mesh_params  # noqa: E402

SPEC = load_spec(REPO_ROOT / "benchmarks" / "sensitivity" / "spaces" / "preset_from_zero.json")

# Tyrrell-like wing (0.25 m flow length, 0.55 m span) and an Ahmed-like body.
WING = {"longest_extent": 0.55, "flow_length": 0.25, "velocity": 30.0, "nu": 1.516e-5}
BODY = {"longest_extent": 1.044, "flow_length": 1.044, "velocity": 40.0, "nu": 1.516e-5}


def _point(**changes):
    point = unit_to_point([0.5] * len(DIM_NAMES), SPEC)
    point.update(changes)
    return point


class SpecTest(unittest.TestCase):
    def test_draft_spec_is_valid(self):
        self.assertEqual(check_spec(SPEC), [])

    def test_reports_bad_specs(self):
        bad = {"dims": [{"name": "depth", "type": "int", "low": 3.5, "high": 2}], "fixed": {"shells": [[0, 1]]}}
        text = " | ".join(check_spec(bad))
        for expected in ("dims must be, in order", "needs numeric low < high", "fixed.shells",
                         "fixed.far_wake_length_factor", "fixed.far_wake_offset"):
            self.assertIn(expected, text)


class DecodeTest(unittest.TestCase):
    def test_bounds_of_each_dimension(self):
        low = unit_to_point([0.0] * 10, SPEC)
        high = unit_to_point([1.0] * 10, SPEC)
        self.assertAlmostEqual(low["surface_size"], 0.0014)
        self.assertAlmostEqual(high["surface_size"], 0.0035, places=6)
        self.assertEqual((low["depth"], high["depth"]), (3, 6))
        self.assertEqual((low["ground_gap"], high["ground_gap"]), ("off", -1))
        self.assertEqual(high["u_scheme"], "bounded Gauss limitedLinear 1")

    def test_integers_are_binned_evenly(self):
        counts = {}
        for i in range(400):
            d = unit_to_point([0.5, (i + 0.5) / 400] + [0.5] * 8, SPEC)["depth"]
            counts[d] = counts.get(d, 0) + 1
        self.assertEqual(counts, {3: 100, 4: 100, 5: 100, 6: 100})

    def test_settings_are_relative_to_the_surface_levels(self):
        p = _point(surface_size=0.002, depth=4, edge_offset=1, wake_offset=-2, ground_gap=-1)
        s = point_to_settings(p, SPEC)
        self.assertAlmostEqual(s["mesh_params.cells_per_length"], 1 / (0.002 * 16), places=4)
        self.assertEqual(s["mesh_params.surface_level"], [3, 4])
        self.assertEqual(s["mesh_params.edge_level"], 5)
        self.assertEqual(s["mesh_params.near_wake_level"], 1)
        self.assertEqual(s["mesh_params.ground_gap.level"], 2)
        self.assertTrue(s["mesh_params.ground_gap.enabled"])
        # Shells: 4 and 12 bulk-surface cells (base / 2**3) at l0 - 1 and l0 - 2.
        self.assertEqual(s["mesh_params.distance_shells"], [[0.5, 2], [1.5, 1]])
        self.assertEqual(s["mesh_params.far_wake_level"], 1)  # l0 - 2, like the outer shell
        self.assertEqual(s["layers.y_plus_correlation"], "turbulent")
        self.assertEqual(s["layers.y_plus_infeasible"], "error")

    def test_ground_gap_off_sets_no_level(self):
        s = point_to_settings(_point(ground_gap="off"), SPEC)
        self.assertFalse(s["mesh_params.ground_gap.enabled"])
        self.assertNotIn("mesh_params.ground_gap.level", s)

    def test_point_problems(self):
        self.assertEqual(point_problems(_point(surface_size=0.002, depth=4)), [])
        # cpl 178; the reason carries no value, so rejections of one kind are counted together.
        self.assertEqual(point_problems(_point(surface_size=0.0007, depth=3)), ["cells_per_length outside 5-100"])
        self.assertIn("near-wake level below 0", point_problems(_point(surface_size=0.06, depth=1,
                                                                        wake_offset=-2)))


    def test_fixed_levels_below_zero_are_reported_with_the_spec(self):
        point = _point(surface_size=0.03, depth=1, wake_offset=0, ground_gap="off")  # l0 = 0
        self.assertEqual(point_problems(point), [])
        self.assertIn("far-wake or shell level below 0", point_problems(point, SPEC))


class YPlusCheckTest(unittest.TestCase):
    """The fast check must agree with the generator's resolve_layers."""

    @staticmethod
    def _generator_infeasible(point, facts):
        flow, lat = facts["flow_length"], facts["longest_extent"]
        bounds = ((0.0, 0.05, -flow), (lat, 0.3, 0.0))
        settings = point_to_settings(point, SPEC)
        cfg = deep_merge(DEFAULT_CONFIG, {
            "fidelity": "standard",
            "flow": {"velocity": facts["velocity"], "direction": "-z", "ground_mode": "moving"},
            "fluid": {"nu": facts["nu"]},
            "domain_box": {"min": [-5.0, 0.0, -10.0], "max": [5.0, 5.0, 5.0]},
            "mesh_params": {"cells_per_length": settings["mesh_params.cells_per_length"],
                            "surface_level": settings["mesh_params.surface_level"]},
            "layers": {"y_plus_target": point["y_plus"], "n_layers": point["n_layers"],
                       "expansion_ratio": point["expansion"], "y_plus_correlation": "turbulent"},
        })
        cfg["mesh_params"] = compute_mesh_params(cfg, bounds)
        return resolve_layers(cfg, bounds)["y_plus_infeasible"]

    def test_agrees_with_the_generator_on_random_points(self):
        rng = random.Random(5)
        checked = feasible = 0
        for _ in range(300):
            point = unit_to_point([rng.random() for _ in DIM_NAMES], SPEC)
            if point_problems(point):
                continue
            for facts in (WING, BODY):
                fast = y_plus_check(point, facts)["feasible"]
                self.assertEqual(fast, not self._generator_infeasible(point, facts), (point, facts))
                checked += 1
                feasible += fast
        self.assertGreater(checked, 100)
        self.assertTrue(0 < feasible < checked)  # both outcomes were exercised

    def test_built_y_plus_is_reported_when_clamped(self):
        point = _point(surface_size=0.0008, depth=6, y_plus=100.0)
        res = y_plus_check(point, WING)
        self.assertFalse(res["feasible"])
        self.assertLess(res["built_y_plus"], 100.0)


class PoolTest(unittest.TestCase):
    def test_pool_keeps_points_feasible_everywhere(self):
        rng = random.Random(1)
        units = [[rng.random() for _ in DIM_NAMES] for _ in range(200)]
        pool = build_pool(units, SPEC, {"wing": WING, "body": BODY})
        self.assertEqual(pool["total"], 200)
        rejected = sum(pool["rejected"].values())
        self.assertGreater(len(pool["feasible"]), 0)
        self.assertGreaterEqual(len(pool["feasible"]) + rejected, 200)
        for entry in pool["feasible"]:
            self.assertEqual(point_problems(entry["point"]), [])
            self.assertTrue(y_plus_check(entry["point"], WING)["feasible"])
            self.assertTrue(y_plus_check(entry["point"], BODY)["feasible"])
            self.assertAlmostEqual(entry["settings"]["mesh_params.cells_per_length"],
                                   round(cells_per_length(entry["point"]), 4))


class MaximinTest(unittest.TestCase):
    def test_deterministic_and_spread(self):
        rng = random.Random(3)
        pts = [[rng.random(), rng.random()] for _ in range(500)]
        a = maximin_select(pts, 10, seed=11)
        self.assertEqual(a, maximin_select(pts, 10, seed=11))
        self.assertEqual(len(set(a)), 10)
        # Spread: the chosen points are farther apart than the first 10 points of the pool.
        def min_gap(idx):
            return min(((pts[i][0] - pts[j][0]) ** 2 + (pts[i][1] - pts[j][1]) ** 2) ** 0.5
                       for n, i in enumerate(idx) for j in idx[n + 1:])
        self.assertGreater(min_gap(a), min_gap(list(range(10))))

    def test_refuses_more_than_the_pool(self):
        with self.assertRaises(ValueError):
            maximin_select([[0.1], [0.2]], 3, seed=0)


DRIVAER = {"longest_extent": 4.612806, "flow_length": 4.612806, "velocity": 38.889, "nu": 1.507e-5}


class ThinStackTest(unittest.TestCase):
    """The rule reproduces the DrivAer window check (plan §3.4): coarsest 0 % layers, others kept them."""

    def setUp(self):
        doc = json.loads((REPO_ROOT / "benchmarks" / "sensitivity" / "spaces" / "standard_window_check.json")
                         .read_text(encoding="utf-8"))
        self.points = doc["points"]

    def test_ratios_of_the_window_check_points(self):
        ratios = {n: last_layer_ratio(p, DRIVAER) for n, p in self.points.items()}
        self.assertAlmostEqual(ratios["coarsest"], 0.068, places=3)   # 0 % layers
        self.assertAlmostEqual(ratios["finest_d3"], 0.173, places=3)  # 69 %
        self.assertAlmostEqual(ratios["middle"], 0.228, places=3)     # 74 %

    def test_pool_rejects_thin_stacks_and_names_the_case(self):
        rng = random.Random(20261215)
        units = [[rng.random() for _ in DIM_NAMES] for _ in range(1000)]
        with_rule = build_pool(units, SPEC, {"drivaer": DRIVAER})
        spec = json.loads(json.dumps(SPEC))
        spec["fixed"]["min_last_layer_ratio"] = None
        without = build_pool(units, spec, {"drivaer": DRIVAER})
        thin = with_rule["rejected"].get("prism stack too thin: drivaer", 0)
        self.assertGreater(thin, 0)
        self.assertNotIn("prism stack too thin: drivaer", without["rejected"])
        self.assertEqual(len(without["feasible"]) - len(with_rule["feasible"]), thin)
        for entry in with_rule["feasible"]:
            self.assertGreaterEqual(last_layer_ratio(entry["point"], DRIVAER), 0.1)

    def test_spec_checks_the_fraction(self):
        spec = json.loads(json.dumps(SPEC))
        spec["fixed"]["min_last_layer_ratio"] = 1.5
        self.assertIn("fixed.min_last_layer_ratio must be null or a fraction between 0 and 1", check_spec(spec))


class MaxProTest(unittest.TestCase):
    def test_spreads_every_single_setting_on_a_grid(self):
        # On a 10 x 10 grid, ten MaxPro points share no x and no y value (a Latin hypercube);
        # a shared coordinate makes the product zero, so the term is huge.
        grid = [[i / 9, j / 9] for i in range(10) for j in range(10)]
        idx = maxpro_select(grid, 10, seed=4, nominal=[False, False], deltas=[1e-9, 1e-9])
        self.assertEqual(len({grid[i][0] for i in idx}), 10)
        self.assertEqual(len({grid[i][1] for i in idx}), 10)
        self.assertEqual(idx, maxpro_select(grid, 10, seed=4, nominal=[False, False], deltas=[1e-9, 1e-9]))

    def test_nominal_settings_are_balanced(self):
        pool = [[x / 49, float(c)] for x in range(50) for c in (0, 1)]
        idx = maxpro_select(pool, 6, seed=1, nominal=[False, True], deltas=[1e-9, 0.25])
        self.assertEqual(sorted(pool[i][1] for i in idx), [0.0, 0.0, 0.0, 1.0, 1.0, 1.0])

    def test_coordinates_follow_the_decoder_bins(self):
        nominal, deltas = maxpro_terms(SPEC)
        self.assertEqual(nominal, [name == "u_scheme" for name in DIM_NAMES])
        self.assertAlmostEqual(deltas[DIM_NAMES.index("depth")], 1 / 36)  # 4 levels
        u = [0.3, 0.6, 0.1, 0.99, 0.5, 0.4, 0.5, 0.95, 0.5, 0.7]
        coords = design_coords(u, SPEC)
        point = unit_to_point(u, SPEC)
        self.assertAlmostEqual(coords[DIM_NAMES.index("depth")], (point["depth"] - 3) / 3)
        self.assertAlmostEqual(coords[DIM_NAMES.index("n_layers")], (point["n_layers"] - 3) / 9)
        self.assertEqual(coords[0], 0.3)

    def test_level_counts(self):
        pts = [unit_to_point([x] * 10, SPEC) for x in (0.0, 0.0, 0.99)]
        counts = level_counts(pts, SPEC)
        self.assertEqual(counts["depth"], {"3": 2, "4": 0, "5": 0, "6": 1})
        self.assertEqual(sum(counts["u_scheme"].values()), 3)


class WindowCasesTest(unittest.TestCase):
    """Mesh-only cases built with the draft study's set-up (on Ahmed: its geometry is analytic)."""

    def test_window_cases_copy_the_study_set_up_and_stop_after_meshing(self):
        import tempfile

        from benchmarks.preset_space import window_cases
        from rapidfoam.core.caseconfig import read_case_config

        study = REPO_ROOT / "benchmarks" / "sensitivity" / "drafts" / "preset_from_zero.json"
        points = REPO_ROOT / "benchmarks" / "sensitivity" / "spaces" / "standard_window_check.json"
        with tempfile.TemporaryDirectory() as tmp, mock.patch("sys.stdout"):
            out = window_cases(study, points, "ahmed_25deg", cases_root=Path(tmp), n_procs=8)
            self.assertEqual([p.name for p in out], [f"window_{n}_ahmed_25deg" for n in
                                                     ("finest_d3", "finest_d6", "middle", "coarsest")])
            cfg = read_case_config(case_dir=out[1])
            self.assertEqual(cfg["solver"]["end_time"], 1)
            self.assertEqual(cfg["parallel"]["n_procs"], 8)
            self.assertEqual(cfg["mesh_params"]["surface_level"], [5, 6])
            self.assertEqual(cfg["mesh_params"]["edge_level"], 8)
            self.assertEqual(cfg["layers"]["n_layers"], 12)
            self.assertEqual(cfg["mesh_params"]["ground_gap"]["parts"], ["ahmed_body"])
            self.assertIn(3, [r["level"] for r in cfg["mesh_params"]["refinement_regions"]])  # far wake l0 - 2

    def test_refuses_a_benchmark_the_study_does_not_list(self):
        from benchmarks.preset_space import window_cases

        study = REPO_ROOT / "benchmarks" / "sensitivity" / "drafts" / "preset_from_zero.json"
        points = REPO_ROOT / "benchmarks" / "sensitivity" / "spaces" / "standard_window_check.json"
        with self.assertRaises(ValueError):
            window_cases(study, points, "naca0012_wing_a8", cases_root=Path("."), n_procs=8, dry_run=True)


class RepeatCasesTest(unittest.TestCase):
    """Phase 0 repeatability runs: the design file builds, on Ahmed (analytic geometry)."""

    DESIGN = REPO_ROOT / "benchmarks" / "sensitivity" / "spaces" / "repeatability.json"
    STUDY = REPO_ROOT / "benchmarks" / "sensitivity" / "drafts" / "preset_from_zero.json"

    def test_design_runs_are_well_formed(self):
        from benchmarks.preset_space import repeat_case_name, repeat_runs

        doc = json.loads(self.DESIGN.read_text(encoding="utf-8"))
        runs = repeat_runs(doc)
        self.assertEqual(len(runs), 37)
        self.assertNotIn("drivaer_notchback", {r["benchmark"] for r in runs})
        self.assertEqual(repeat_case_name(runs[0]), "repeat_A_ahmed_25deg_x3850x6_16c_r1")
        # Batch 1 shares a node (forces, cells, histories); batch 2 takes whole nodes (timing).
        self.assertTrue(all(r["exclusive"] is False for r in repeat_runs(doc, 1)))
        timing = repeat_runs(doc, 2)
        self.assertEqual(len(timing), 8)
        self.assertTrue(all(r["exclusive"] is True for r in timing))
        # The speed factor: every whole-node run has a twin on the other node type.
        pairs = {(r["benchmark"], r["point"], r["n_procs"]): set() for r in timing}
        for r in timing:
            pairs[(r["benchmark"], r["point"], r["n_procs"])].add(r["node"])
        self.assertTrue(all(len(nodes) == 2 for nodes in pairs.values()), pairs)
        self.assertEqual({n for (_, _, n) in pairs}, {32, 64})  # the cost fit's two core counts
        # Five repeats per (case, point) for Ahmed 25 and EV; three per remaining tuning group.
        noise = [r for r in runs if r["kind"] == "noise"]
        self.assertEqual(len(noise), 20)
        for bench in ("ahmed_25deg", "ev_car"):
            for point in ("A", "B"):
                reps = sorted(r["repeat"] for r in noise if r["benchmark"] == bench and r["point"] == point)
                self.assertEqual(reps, [1, 2, 3, 4, 5])
        group = [r for r in runs if r["kind"] == "noise_group"]
        self.assertEqual(len(group), 9)
        doc["runs"].append(dict(doc["runs"][0]))
        with self.assertRaises(ValueError):
            repeat_runs(doc)
        doc["runs"][-1] = dict(doc["runs"][0], n_procs=8, exclusive=None)
        with self.assertRaises(ValueError):
            repeat_runs(doc)

    def test_repeat_cases_run_long_pinned_shared_or_whole(self):
        import tempfile

        from benchmarks.preset_space import repeat_cases
        from rapidfoam.core.caseconfig import read_case_config

        doc = json.loads(self.DESIGN.read_text(encoding="utf-8"))
        # One shared point-B EV-car noise run and one whole-node timing run.
        shared = next(r for r in doc["runs"] if r["kind"] == "noise"
                      and r["benchmark"] == "ahmed_25deg" and r["point"] == "B" and r["repeat"] == 1)
        whole = next(r for r in doc["runs"] if r["kind"] == "timing"
                     and r["benchmark"] == "ahmed_25deg" and r["point"] == "A" and r["node"] == "cpu-sr850-01")
        doc["runs"] = [shared, whole]
        with tempfile.TemporaryDirectory() as tmp, mock.patch("sys.stdout"):
            design = Path(tmp) / "design.json"
            design.write_text(json.dumps(dict(doc, spec=str(self.DESIGN.parent / doc["spec"]))), encoding="utf-8")
            out = repeat_cases(self.STUDY, design, cases_root=Path(tmp) / "cases")
            self.assertEqual([p.name for p in out], ["repeat_B_ahmed_25deg_x3850x6_16c_r1",
                                                     "repeat_A_ahmed_25deg_sr850_32c_r1_whole"])
            cfg = read_case_config(case_dir=out[0])
            self.assertEqual(cfg["solver"]["end_time"], 4000)
            self.assertEqual(cfg["monitor"]["min_iters"], 4001)
            self.assertEqual(cfg["parallel"]["n_procs"], 16)
            self.assertEqual(cfg["layers"]["n_layers"], 10)
            shared_sh = (out[0] / "run.sh").read_text(encoding="utf-8")
            self.assertIn("#SBATCH --nodelist=cpu-x3850x6-01\n#SBATCH --nodes=1\n", shared_sh)
            self.assertNotIn("--exclusive", shared_sh)
            self.assertIn("#SBATCH --mem-per-cpu=6G", shared_sh)
            whole_sh = (out[1] / "run.sh").read_text(encoding="utf-8")
            self.assertIn("#SBATCH --nodelist=cpu-sr850-01\n#SBATCH --exclusive\n", whole_sh)
            self.assertIn("#SBATCH --time=12:00:00", whole_sh)


class MaxSurfaceLevelTest(unittest.TestCase):
    """Phase 0 check (plan §6): does max_surface_level cap any point of the search space?"""

    def test_draft_space_is_not_capped_at_standard_fidelity(self):
        check = max_surface_level_check(SPEC, preset_max_level=7)
        self.assertEqual(check["depth_range"], [3, 6])
        self.assertEqual(check["gap_max_levels_requested"], [4, 5, 6, 7])
        self.assertFalse(check["any_capped"])
        self.assertEqual(check["depths_capped"], [])
        # Depth 6 lands exactly on the cap (min(l1 + 1, 7) = 7): it reaches the cap but is not clipped.
        self.assertEqual(check["depths_at_or_above_cap"], [6])
        self.assertEqual(check["deepest_gap_max_level"], 7)

    def test_a_deeper_point_would_be_capped(self):
        spec = json.loads(json.dumps(SPEC))
        for dim in spec["dims"]:
            if dim["name"] == "depth":
                dim["high"] = 8
        check = max_surface_level_check(spec, preset_max_level=7)
        self.assertTrue(check["any_capped"])
        self.assertEqual(check["depths_capped"], [7, 8])
        # Raising the cap to follow the deepest point removes the cap.
        raised = max_surface_level_check(spec, preset_max_level=9)
        self.assertFalse(raised["any_capped"])
        self.assertEqual(raised["deepest_gap_max_level"], 9)

    def test_cli_reports_the_check(self):
        import contextlib
        import io

        from benchmarks.preset_space import main

        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = main(["cap-check", "--spec", str(
                REPO_ROOT / "benchmarks" / "sensitivity" / "spaces" / "preset_from_zero.json")])
        self.assertEqual(code, 0)
        report = json.loads(out.getvalue())
        self.assertFalse(report["any_capped"])
        self.assertEqual(report["preset_max_surface_level"], 7)


class Phase1ParameterisationTest(unittest.TestCase):
    """Revision 8: preset_space reads the frozen Phase 1 values and supports added dimensions."""

    def test_fixed_max_face_thickness_ratio_drives_feasibility_and_settings(self):
        spec = json.loads(json.dumps(SPEC))
        spec["fixed"]["max_face_thickness_ratio"] = 0.8
        point = _point(surface_size=0.0008, depth=6, y_plus=100.0)
        base = y_plus_check(point, WING, SPEC)
        wide = y_plus_check(point, WING, spec)
        self.assertAlmostEqual(wide["max_m"], base["max_m"] * (0.8 / 0.5), places=12)
        self.assertEqual(point_to_settings(point, spec)["layers.maxFaceThicknessRatio"], 0.8)
        spec["fixed"]["max_face_thickness_ratio"] = 1.5
        self.assertIn("fixed.max_face_thickness_ratio must be null or a fraction in (0, 1]",
                      " | ".join(check_spec(spec)))

    def test_added_search_dimensions_need_a_dotted_key(self):
        spec = json.loads(json.dumps(SPEC))
        spec["dims"].append({"name": "extra_setting", "type": "float", "low": 0.1, "high": 0.2,
                             "key": "layers.maxFaceThicknessRatio"})
        self.assertEqual(check_spec(spec), [])
        point = unit_to_point([0.5] * 11, spec)
        self.assertEqual(point["extra_setting"], 0.15)
        self.assertEqual(point_to_settings(point, spec)["layers.maxFaceThicknessRatio"], 0.15)
        spec["dims"][-1].pop("key")
        self.assertIn("needs a dotted 'key' config path", " | ".join(check_spec(spec)))

    def test_fixed_ratio_in_draft_spec_is_valid(self):
        self.assertEqual(SPEC["fixed"]["max_face_thickness_ratio"], 0.5)
        self.assertEqual(check_spec(SPEC), [])


class ResolutionVDesignTest(unittest.TestCase):
    """Phase 1 step 3: regular 2^(16-8) resolution-V design from the [16,8,5] code."""

    def test_design_is_256_runs_resolution_v_orthogonal_rank_137(self):
        doc = resolution_v_design()
        self.assertEqual(len(PHASE1_SCREEN_FACTORS), 16)
        self.assertEqual(doc["n_runs"], 256)
        self.assertEqual(len(doc["design"]), 256)
        self.assertTrue(all(len(row) == 16 and set(row) <= {0, 1} for row in doc["design"]))
        report = verify_resolution_v_design(doc)
        self.assertTrue(report["ok"], report["problems"])
        self.assertEqual(report["model_parameters"], 137)
        self.assertEqual(report["model_rank"], 137)
        self.assertEqual(report["max_off_diagonal"], 0)
        self.assertTrue(report["orthogonal"])
        self.assertEqual(report["minimum_relation_weight"], 5)
        self.assertEqual(report["resolution"], "V")
        self.assertTrue(report["balanced"])
        self.assertEqual(len(doc["aliases_2fi_3fi"]), 120)
        self.assertTrue(all(aliases for aliases in doc["aliases_2fi_3fi"].values()))
        # Determinism and a tampered design fails verification.
        self.assertEqual(doc, resolution_v_design())
        tampered = json.loads(json.dumps(doc))
        tampered["design"][0][0] = 1 - tampered["design"][0][0]
        self.assertFalse(verify_resolution_v_design(tampered)["ok"])

    def test_matched_artifact_is_current(self):
        artifact = REPO_ROOT / "benchmarks" / "sensitivity" / "spaces" / "phase1_step3_design.json"
        doc = json.loads(artifact.read_text(encoding="utf-8"))
        self.assertEqual(doc, resolution_v_design())
        self.assertTrue(verify_resolution_v_design(doc)["ok"])

    def test_cli_resolution_v_prints_verified_summary(self):
        import contextlib
        import io

        from benchmarks.preset_space import main

        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(main(["resolution-v"]), 0)
        report = json.loads(out.getvalue())
        self.assertTrue(report["ok"])
        self.assertEqual(report["model_rank"], 137)


EV_FACTS = {"longest_extent": 3.117345, "flow_length": 3.117345, "velocity": 16.67, "nu": 1.516e-5}
ZERIHAN_FACTS = {"longest_extent": 1.106, "flow_length": 0.4, "velocity": 30.0, "nu": 1.516e-5}
TYRRELL_FACTS = {"longest_extent": 1.106, "flow_length": 0.25, "velocity": 30.0, "nu": 1.516e-5}


class RBoundaryCandidatesTest(unittest.TestCase):
    def test_candidates_hit_each_target_ratio_and_are_feasible(self):
        facts = {"ev_car": EV_FACTS, "zerihan_double_datum_h0158": ZERIHAN_FACTS,
                 "tyrrell026_ground_h0112": TYRRELL_FACTS}
        cands = r_boundary_candidates(SPEC, facts)
        self.assertEqual([c["target_ratio"] for c in cands], [0.07, 0.09, 0.11, 0.13, 0.15, 0.17])
        for cand in cands:
            self.assertLess(abs(cand["predicted_last_layer_ratio"] - cand["target_ratio"]), 0.005)
            self.assertIn("ev_car", cand["ratios"])
            self.assertIn("layers.maxFaceThicknessRatio", cand["settings"])
            self.assertEqual(point_problems(cand["point"], SPEC), [])
            for bench in facts.values():
                self.assertTrue(y_plus_check(cand["point"], bench, SPEC)["feasible"])
        self.assertEqual(len({json.dumps(c["point"], sort_keys=True) for c in cands}), len(cands))


class MeshStabilityAndLevelsTest(unittest.TestCase):
    def test_mesh_stability_point_co_refines_y_plus_and_keeps_layers(self):
        point = _point(surface_size=0.0022, depth=4, y_plus=40.0, n_layers=8, expansion=1.15)
        refined = mesh_stability_point(point)
        self.assertAlmostEqual(refined["surface_size"], 0.0022 / 1.3)
        self.assertAlmostEqual(refined["y_plus"], 40.0 / 1.3)
        self.assertEqual(refined["n_layers"], point["n_layers"])
        self.assertEqual(refined["expansion"], point["expansion"])
        self.assertTrue(cells_per_length(refined) > cells_per_length(point))

    def test_design_artifact_freezes_factor_levels(self):
        doc = resolution_v_design()
        self.assertEqual(len(doc["factor_levels"]), 16)
        self.assertEqual(doc["factor_levels"]["two_pass"]["low"]["layers"]["two_pass"], True)
        self.assertEqual(doc["factor_levels"]["two_pass"]["high"]["layers"]["two_pass"], False)
        self.assertTrue(verify_resolution_v_design(doc)["ok"])


class FactsTest(unittest.TestCase):
    def test_facts_of_an_analytic_benchmark(self):
        facts = benchmark_facts("ahmed_25deg")
        self.assertAlmostEqual(facts["flow_length"], 1.044, places=3)
        self.assertAlmostEqual(facts["longest_extent"], 1.044, places=3)
        self.assertEqual(facts["velocity"], 40.0)


if __name__ == "__main__":
    unittest.main()
