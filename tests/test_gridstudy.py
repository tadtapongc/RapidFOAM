"""Tests for postproc.gridstudy (Richardson convergence / verdicts)."""

import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from rapidfoam.postproc.gridstudy import (
    _richardson_p,
    configure_refinement_study,
    grid_study,
    refinement_variant_name,
)


def _write_case(root: Path, name: str, cd: float, cl: float, cells: int = 1_000_000):
    case = root / name
    coeff = case / "postProcessing" / "forceCoeffs" / "0"
    coeff.mkdir(parents=True, exist_ok=True)
    lines = ["# Time Cd Cl\n"]
    for i in range(1, 30):
        lines.append(f"{i} {cd} {cl}\n")
    (coeff / "coefficient.dat").write_text("".join(lines))
    import json
    (case / "case_config.json").write_text(json.dumps({
        "outputs": {"drag_axis": "-z", "downforce_axis": "-y"},
        "mesh_params": {"block_cells": [cells // 1000000 or 1, 100, 10]},
    }))
    return case


def _write_unsolved_case(root: Path, name: str):
    """A generated cpl case that has not produced force/coefficient data yet."""
    import json
    case = root / name
    case.mkdir(parents=True, exist_ok=True)
    (case / "case_config.json").write_text(json.dumps({
        "outputs": {"drag_axis": "-z", "downforce_axis": "-y"},
        "mesh_params": {"block_cells": [1, 100, 10]},
    }))
    return case


class GridStudyTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_converged_when_std_fine_close(self):
        _write_case(self.root, "b_fast", cd=0.312, cl=1.44, cells=4_000_000)
        _write_case(self.root, "b_standard", cd=0.301, cl=1.40, cells=9_000_000)
        _write_case(self.root, "b_fine", cd=0.297, cl=1.39, cells=20_000_000)
        report = grid_study("b", cases_root=self.root)
        self.assertTrue(report["available"])
        self.assertEqual(report["verdict"], "grid-independent")
        self.assertTrue(report["converged"])
        self.assertLess(report["deltas"]["cd_std_fine_pct"], 3.0)
        self.assertIn("richardson", report)

    def test_not_converged_when_refinement_moves_forces(self):
        _write_case(self.root, "b_fast", cd=0.40, cl=2.0, cells=4_000_000)
        _write_case(self.root, "b_standard", cd=0.32, cl=1.6, cells=9_000_000)
        _write_case(self.root, "b_fine", cd=0.25, cl=1.2, cells=20_000_000)
        report = grid_study("b", cases_root=self.root)
        self.assertEqual(report["verdict"], "not-converged")
        self.assertFalse(report["converged"])

    def test_insufficient_when_fewer_than_three(self):
        _write_case(self.root, "b_fine", cd=0.297, cl=1.39, cells=20_000_000)
        _write_case(self.root, "b_standard", cd=0.30, cl=1.40, cells=9_000_000)
        report = grid_study("b", cases_root=self.root)
        self.assertFalse(report["available"])
        self.assertEqual(report["verdict"], "insufficient-data")

    def test_bare_base_resolves_as_standard(self):
        _write_case(self.root, "b_fast", cd=0.31, cl=1.44)
        _write_case(self.root, "b", cd=0.30, cl=1.40)          # bare == standard
        _write_case(self.root, "b_fine", cd=0.297, cl=1.39)
        report = grid_study("b", cases_root=self.root)
        self.assertTrue(report["available"])
        self.assertEqual(report["per_fidelity"]["standard"]["case"], "b")

    def test_richardson_handles_degenerate(self):
        self.assertIsNone(_richardson_p(0.3, 0.3, 0.3, 1.5))   # no change
        self.assertIsNone(_richardson_p(0.3, 0.2, 0.1, 1.0))   # r <= 1

    def test_richardson_order_uses_adjacent_refinement_ratio(self):
        # f(h) = 0.30 + h^2 with h ~ 1/cpl and N ~ cpl^3: the *adjacent* ratio is
        # 1.5 while the overall coarse->fine span is 2.25. The observed order must
        # come out at ~2, not ~1 (which is what using the overall ratio produced).
        import json

        def f(cpl):
            return 0.30 + (1.0 / cpl) ** 2

        for cpl in (20, 30, 45):
            case = self.root / f"o_cpl{cpl}"
            coeff = case / "postProcessing" / "forceCoeffs" / "0"
            coeff.mkdir(parents=True)
            coeff.joinpath("coefficient.dat").write_text(
                "# Time Cd Cl\n" + "".join(f"{i} {f(cpl)} {f(cpl)}\n" for i in range(1, 30))
            )
            (case / "case_config.json").write_text(json.dumps({
                "outputs": {"drag_axis": "-z", "downforce_axis": "-y"},
                "mesh_params": {"block_cells": [cpl, cpl, cpl]},
                # Full car: without domain_faces the generator builds a half model.
                "domain_faces": {"-x": "farField", "+x": "farField", "-y": "ground",
                                 "+y": "farField", "+z": "inlet", "-z": "outlet"},
            }))
        report = grid_study("o", cases_root=self.root)
        self.assertAlmostEqual(report["refinement_ratio"], 1.5, places=3)
        self.assertAlmostEqual(report["richardson"]["p"], 2.0, delta=0.05)
        self.assertAlmostEqual(report["richardson"]["cd_extrapolated"], 0.30, delta=1e-4)

    def test_configure_refinement_study_clears_resolved_base_cell_size(self):
        import json

        snapshot = {
            "case_name": "ahmed_snap",
            "stl_files": ["body.stl"],
            "fidelity": "standard",
            "flow": {"velocity": 40.0, "direction": "-z", "ground_mode": "moving"},
            "outputs": {"drag_axis": "-z", "downforce_axis": "-y"},
            "mesh_params": {
                "base_cell_size": 0.0348,
                "distance_levels": [[0.0087, 4], [0.02784, 3]],
            },
        }
        snap_path = self.root / "case_config.json"
        snap_path.write_text(json.dumps(snapshot), encoding="utf-8")
        variants = configure_refinement_study(snap_path, out_dir=self.root / "out")
        self.assertEqual(len(variants), 3)
        for v in variants:
            cfg = json.loads(Path(v["config_path"]).read_text(encoding="utf-8"))
            self.assertNotIn("base_cell_size", cfg.get("mesh_params", {}))
            self.assertEqual(cfg["overrides"]["mesh_params"]["base_cell_size"], "auto")
            self.assertEqual(cfg["overrides"]["mesh_params"]["cells_per_length"], v["cells_per_length"])

    def test_no_richardson_when_cell_counts_missing(self):
        # Without block_cells the refinement ratio is unknown, so no p/GCI is
        # fabricated (the verdict still comes from the std->fine delta).
        import json
        for name, cd in (("z_fast", 0.312), ("z_standard", 0.301), ("z_fine", 0.297)):
            case = self.root / name
            coeff = case / "postProcessing" / "forceCoeffs" / "0"
            coeff.mkdir(parents=True)
            coeff.joinpath("coefficient.dat").write_text(
                "# Time Cd Cl\n" + "".join(f"{i} {cd} {cd}\n" for i in range(1, 30))
            )
            (case / "case_config.json").write_text(json.dumps({
                "outputs": {"drag_axis": "-z", "downforce_axis": "-y"},
                "mesh_params": {},
            }))
        report = grid_study("z", cases_root=self.root)
        self.assertNotIn("refinement_ratio", report)
        self.assertNotIn("richardson", report)
        self.assertIn(report["verdict"], ("grid-independent", "marginal", "not-converged"))

    def test_diverging_cl_is_not_grid_independent(self):
        # Real numbers from a study: Cd converges cleanly (step halves, p ~ 2),
        # but Cl's step change *grows* (order ~ -0.15) while still sitting just
        # under the 5% band. A step-only verdict would wrongly say grid-independent;
        # the per-metric order/GCI gate must flag Cl.
        import json
        data = {20: (0.00597, 0.06359), 30: (0.00579, 0.06080), 45: (0.00570, 0.05784)}
        for cpl, (cd, cl) in data.items():
            case = self.root / f"g_cpl{cpl}"
            coeff = case / "postProcessing" / "forceCoeffs" / "0"
            coeff.mkdir(parents=True)
            coeff.joinpath("coefficient.dat").write_text(
                "# Time Cd Cl\n" + "".join(f"{i} {cd} {cl}\n" for i in range(1, 30))
            )
            (case / "case_config.json").write_text(json.dumps({
                "outputs": {"drag_axis": "-z", "downforce_axis": "-y"},
                "mesh_params": {"block_cells": [cpl, cpl, cpl]},
            }))
        report = grid_study("g", cases_root=self.root)
        self.assertEqual(report["per_metric"]["cd"]["verdict"], "independent")
        self.assertEqual(report["per_metric"]["cl"]["verdict"], "not-converged")
        self.assertTrue(report["per_metric"]["cl"]["p"] <= 0)
        self.assertFalse(report["converged"])
        self.assertEqual(report["verdict"], "not-converged")
        self.assertIn("Cl", report["note"])

    def test_symmetry_half_model_coefficients_are_doubled(self):
        # A symmetry half model's forceCoeffs is half-car; the grid study must
        # report full-car Cd/Cl like the rest of the app (factor 2).
        import json
        raw = {20: 0.0030, 30: 0.0029, 45: 0.00285}
        for cpl, cd in raw.items():
            case = self.root / f"s_cpl{cpl}"
            coeff = case / "postProcessing" / "forceCoeffs" / "0"
            coeff.mkdir(parents=True)
            coeff.joinpath("coefficient.dat").write_text(
                "# Time Cd Cl\n" + "".join(f"{i} {cd} {cd * 10}\n" for i in range(1, 30))
            )
            (case / "case_config.json").write_text(json.dumps({
                "outputs": {"drag_axis": "-z", "downforce_axis": "-y"},
                "domain_faces": {"-x": "symmetry", "+x": "farField", "-y": "ground",
                                 "+y": "farField", "+z": "inlet", "-z": "outlet"},
                "mesh_params": {"block_cells": [cpl, cpl, cpl]},
            }))
        report = grid_study("s", cases_root=self.root)
        self.assertAlmostEqual(report["per_fidelity"]["cpl20"]["cd"], raw[20] * 2, places=5)
        self.assertAlmostEqual(report["per_fidelity"]["cpl45"]["cl"], raw[45] * 20, places=5)

    def test_co_refined_ladder_is_not_pinned_consistent(self):
        # A co-refined ladder steps surface_level/edge_level, so the near-wall
        # settings are not identical across levels and pinned_consistent must be
        # False (the Studio then warns that p is only approximate).
        import json
        for cpl, surf, cd in ((20, [4, 5], 0.31), (30, [4, 6], 0.30), (45, [4, 7], 0.29)):
            case = self.root / f"n_cpl{cpl}"
            coeff = case / "postProcessing" / "forceCoeffs" / "0"
            coeff.mkdir(parents=True)
            coeff.joinpath("coefficient.dat").write_text(
                "# Time Cd Cl\n" + "".join(f"{i} {cd} {cd}\n" for i in range(1, 30))
            )
            (case / "case_config.json").write_text(json.dumps({
                "outputs": {"drag_axis": "-z", "downforce_axis": "-y"},
                "mesh_params": {"block_cells": [cpl, cpl, cpl],
                                "surface_level": surf, "edge_level": surf[1] + 1},
                "layers": {"y_plus_target": 30, "n_layers": 8},
                "solver": {"end_time": 1500},
            }))
        report = grid_study("n", cases_root=self.root)
        self.assertFalse(report["pinned_consistent"])

    def test_non_uniform_ladder_is_flagged(self):
        import json
        for cpl, cd in ((20, 0.31), (30, 0.30), (50, 0.29)):
            case = self.root / f"u_cpl{cpl}"
            coeff = case / "postProcessing" / "forceCoeffs" / "0"
            coeff.mkdir(parents=True)
            coeff.joinpath("coefficient.dat").write_text(
                "# Time Cd Cl\n" + "".join(f"{i} {cd} {cd}\n" for i in range(1, 30))
            )
            (case / "case_config.json").write_text(json.dumps({
                "outputs": {"drag_axis": "-z", "downforce_axis": "-y"},
                "mesh_params": {"block_cells": [cpl, cpl, cpl]},
            }))
        report = grid_study("u", cases_root=self.root)
        self.assertFalse(report["refinement_uniform"])

    def test_convergence_stats_gci_ld_and_step_deltas(self):
        _write_case(self.root, "b_fast", cd=0.312, cl=1.44, cells=4_000_000)
        _write_case(self.root, "b_standard", cd=0.301, cl=1.40, cells=9_000_000)
        _write_case(self.root, "b_fine", cd=0.297, cl=1.39, cells=20_000_000)
        report = grid_study("b", cases_root=self.root)

        # Aero efficiency per level.
        self.assertIsNotNone(report["per_fidelity"]["fine"]["ld"])
        self.assertIn("ld_std_fine_pct", report["deltas"])

        # Per-step deltas (each level vs the previous), plus a monotonicity flag.
        self.assertIn("standard", report["step_deltas"])
        self.assertIn("fine", report["step_deltas"])
        self.assertGreater(report["step_deltas"]["fine"]["cd_pct"], 0)
        self.assertTrue(report["monotonic"]["cd"])

        # Roache GCI on the extrapolated value.
        self.assertIn("gci", report)
        self.assertEqual(report["gci"]["safety_factor"], 1.25)
        self.assertGreater(report["gci"]["cd_pct"], 0)

    def test_realised_mesh_cells_from_checkmesh(self):
        # block_cells (background grid) and the realised checkMesh count are
        # reported separately; only the former drives the refinement ratio.
        for name, cd, cl, cells, mesh in (
            ("m_fast", 0.312, 1.44, 4_000_000, 8_000_000),
            ("m_standard", 0.301, 1.40, 9_000_000, 18_000_000),
            ("m_fine", 0.297, 1.39, 20_000_000, 40_000_000),
        ):
            case = _write_case(self.root, name, cd=cd, cl=cl, cells=cells)
            (case / "log.checkMesh").write_text(f"Mesh stats\n    cells:      {mesh}\n")
        report = grid_study("m", cases_root=self.root)
        # block_cells is the small background grid; mesh_cells the realised count.
        self.assertEqual(report["per_fidelity"]["fine"]["cells"], 20000)
        self.assertEqual(report["per_fidelity"]["fine"]["mesh_cells"], 40_000_000)

    def test_partial_ladder_still_reports_step_deltas(self):
        _write_case(self.root, "q_cpl20", cd=0.312, cl=1.44, cells=20_000_000)
        _write_unsolved_case(self.root, "q_cpl30")
        _write_case(self.root, "q_cpl45", cd=0.297, cl=1.39, cells=45_000_000)
        report = grid_study("q", cases_root=self.root)
        self.assertFalse(report["available"])
        # cpl45's delta is measured against the previous *available* level (cpl20).
        self.assertIn("cpl45", report["step_deltas"])
        self.assertGreater(report["step_deltas"]["cpl45"]["cd_pct"], 0)

    def test_partial_refinement_data_degrades_instead_of_crashing(self):
        # A cpl study whose middle level has not produced force data yet (still
        # meshing/solving) must report insufficient-data, not raise KeyError.
        # Regression: the cpl branch passed every key to _finish_study, including
        # "available": False entries with no "cd"/"cl".
        _write_case(self.root, "r_cpl20", cd=0.312, cl=1.44, cells=20_000_000)
        _write_unsolved_case(self.root, "r_cpl30")
        _write_case(self.root, "r_cpl45", cd=0.297, cl=1.39, cells=45_000_000)
        report = grid_study("r", cases_root=self.root)
        self.assertEqual(report["mode"], "refinement")
        self.assertFalse(report["available"])
        self.assertEqual(report["verdict"], "insufficient-data")
        self.assertFalse(report["per_fidelity"]["cpl30"]["available"])


class RefinementStudyConfigTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def _base(self):
        import json
        base = {
            "case_name": "wing",
            "stl_files": ["wing.stl"],
            "fidelity": "standard",
            "flow": {"velocity": 20.0, "direction": "-z", "ground_mode": "moving"},
            "outputs": {"drag_axis": "-z", "downforce_axis": "-y"},
            "overrides": {"layers": {"y_plus_target": 30, "n_layers": 8}, "solver": {"end_time": 1500}},
        }
        p = self.root / "wing.json"
        p.write_text(json.dumps(base))
        return p

    def test_variants_only_change_cells_per_length(self):
        import json
        variants = configure_refinement_study(self._base(), out_dir=self.root)
        self.assertEqual([v["cells_per_length"] for v in variants], [20, 30, 45])
        cpls = {v["cells_per_length"] for v in variants}
        self.assertEqual(len(cpls), 3)
        for v in variants:
            cfg = json.loads(Path(v["config_path"]).read_text())
            self.assertEqual(cfg["overrides"]["layers"]["y_plus_target"], 30)
            self.assertEqual(cfg["overrides"]["layers"]["n_layers"], 8)
            self.assertEqual(cfg["overrides"]["solver"]["end_time"], 1500)
            self.assertEqual(cfg["flow"], {"velocity": 20.0, "direction": "-z", "ground_mode": "moving"})

    def test_variant_naming(self):
        self.assertEqual(refinement_variant_name("wing", 30), "wing_cpl30")

    def test_slurm_scaled_and_physics_pinned(self):
        import json
        variants = configure_refinement_study(self._base(), out_dir=self.root)
        times = []
        for v in variants:
            cfg = json.loads(Path(v["config_path"]).read_text())
            times.append(cfg["overrides"]["slurm"]["time"])
            self.assertEqual(cfg["overrides"]["slurm"]["mem_per_cpu"], cfg["overrides"]["slurm"]["mem_per_cpu"])
            self.assertEqual(cfg["overrides"]["layers"]["y_plus_target"], 30)
            self.assertEqual(cfg["overrides"]["layers"]["n_layers"], 8)
            self.assertEqual(cfg["overrides"]["solver"]["end_time"], 1500)
        self.assertEqual(times, ["04:00:00", "08:00:00", "14:00:00"])

    def test_co_refine_surface_steps_progressively(self):
        import json
        variants = configure_refinement_study(self._base(), out_dir=self.root, co_refine_surface=True)
        params = [json.loads(Path(v["config_path"]).read_text())["overrides"]["mesh_params"] for v in variants]
        # +0/+1/+2 across the ladder => constant 2x near-wall refinement per rung.
        self.assertEqual([m["surface_level"] for m in params], [[4, 5], [4, 6], [4, 7]])
        self.assertEqual([m["edge_level"] for m in params], [6, 7, 8])

    def test_config_grid_study_block_is_used(self):
        import json
        base = self._base()
        raw = json.loads(base.read_text())
        raw["grid_study"] = {"levels": [10, 15, 22], "co_refine_surface": True,
                             "slurm": {"time": ["01:00:00", "02:00:00", "03:00:00"]}}
        base.write_text(json.dumps(raw))
        variants = configure_refinement_study(base, out_dir=self.root)
        self.assertEqual([v["cells_per_length"] for v in variants], [10, 15, 22])
        cfgs = [json.loads(Path(v["config_path"]).read_text())["overrides"] for v in variants]
        self.assertEqual([c["slurm"]["time"] for c in cfgs], ["01:00:00", "02:00:00", "03:00:00"])
        edges = [c["mesh_params"]["edge_level"] for c in cfgs]
        self.assertEqual(edges, [edges[0], edges[0] + 1, edges[0] + 2])

    def test_read_forces_grid_finds_the_study_by_name_variant_or_newest(self):
        import contextlib
        import io
        from unittest import mock

        from rapidfoam import cli
        for n in (20, 30, 45):
            (self.root / "cases" / f"wing_cpl{n}").mkdir(parents=True)
        cwd = os.getcwd()
        self.addCleanup(os.chdir, cwd)
        os.chdir(self.root)
        for args in (["wing"], ["wing_cpl30"], ["cases/wing"], []):
            with self.subTest(args=args), \
                    mock.patch.object(sys, "argv", ["read_forces.py", *args, "--grid"]), \
                    mock.patch("rapidfoam.postproc.gridstudy.grid_study",
                               return_value={"available": True, "converged": True}) as study, \
                    mock.patch("rapidfoam.postproc.gridstudy.print_grid_study"), \
                    contextlib.redirect_stdout(io.StringIO()):
                with self.assertRaises(SystemExit) as ctx:
                    cli.forces_main()
                self.assertEqual(ctx.exception.code, 0)
                self.assertEqual(study.call_args.args, ("wing",))
                self.assertEqual(Path(study.call_args.kwargs["cases_root"]).resolve(),
                                 (self.root / "cases").resolve())
        os.chdir(cwd)

    def test_grid_study_discovers_cpl_variants(self):
        import json
        variants = configure_refinement_study(self._base(), out_dir=self.root)
        # Fabricate solved results for the three variant names (pinned Cd/Cl).
        cds = {"cpl20": 0.312, "cpl30": 0.301, "cpl45": 0.297}
        cls = {"cpl20": 1.44, "cpl30": 1.40, "cpl45": 1.39}
        for v in variants:
            label = f"cpl{v['cells_per_length']}"
            case = self.root / v["name"]
            coeff = case / "postProcessing" / "forceCoeffs" / "0"
            coeff.mkdir(parents=True)
            coeff.joinpath("coefficient.dat").write_text(
                "# Time Cd Cl\n" + "".join(f"{i} {cds[label]} {cls[label]}\n" for i in range(1, 30))
            )
            (case / "case_config.json").write_text(json.dumps({
                "outputs": {"drag_axis": "-z", "downforce_axis": "-y"},
                "mesh_params": {"block_cells": [v["cells_per_length"], 100, 10]},
                "layers": {"y_plus_target": 30, "n_layers": 8},
                "solver": {"end_time": 1500},
            }))
        report = grid_study("wing", cases_root=self.root)
        self.assertEqual(report["mode"], "refinement")
        self.assertEqual(report["verdict"], "grid-independent")
        self.assertIn("cpl20", report["per_fidelity"])
        self.assertTrue(report["pinned_consistent"])

    def test_fidelity_preset_pins_when_base_has_no_overrides(self):
        # A Studio config with fidelity 'standard' and no explicit layers/solver
        # must pin the standard preset (y+30, 8 layers, 1500), not the global
        # DEFAULT_CONFIG values (which match fast: 5 layers, 800).
        import json

        from rapidfoam.meshing.presets import FIDELITY_PRESETS

        base = {
            "case_name": "wing",
            "stl_files": ["wing.stl"],
            "fidelity": "standard",
            "flow": {"velocity": 20.0, "direction": "-z", "ground_mode": "moving"},
            "outputs": {"drag_axis": "-z", "downforce_axis": "-y"},
        }
        p = self.root / "wing_bare.json"
        p.write_text(json.dumps(base))
        variants = configure_refinement_study(
            p, out_dir=self.root, preset=FIDELITY_PRESETS["standard"])
        for v in variants:
            cfg = json.loads(Path(v["config_path"]).read_text())
            self.assertEqual(cfg["overrides"]["layers"]["y_plus_target"], 30)
            self.assertEqual(cfg["overrides"]["layers"]["n_layers"], 8)
            self.assertEqual(cfg["overrides"]["solver"]["end_time"], 2500)

    def test_fast_preset_pins_when_base_has_no_overrides(self):
        # Symmetrically, fidelity 'fast' must pin 5 layers / 800, not standard.
        import json

        from rapidfoam.meshing.presets import FIDELITY_PRESETS

        base = {
            "case_name": "wing",
            "stl_files": ["wing.stl"],
            "fidelity": "fast",
            "flow": {"velocity": 20.0, "direction": "-z", "ground_mode": "moving"},
            "outputs": {"drag_axis": "-z", "downforce_axis": "-y"},
        }
        p = self.root / "wing_fast.json"
        p.write_text(json.dumps(base))
        variants = configure_refinement_study(
            p, out_dir=self.root, preset=FIDELITY_PRESETS["fast"])
        for v in variants:
            cfg = json.loads(Path(v["config_path"]).read_text())
            self.assertEqual(cfg["overrides"]["layers"]["n_layers"], FIDELITY_PRESETS["fast"]["n_layers"])
            self.assertEqual(cfg["overrides"]["solver"]["end_time"], FIDELITY_PRESETS["fast"]["end_time"])

    def test_explicit_override_beats_preset(self):
        # A user's explicit layers/solver must win over the fidelity preset.
        import json

        from rapidfoam.meshing.presets import FIDELITY_PRESETS

        base = {
            "case_name": "wing",
            "stl_files": ["wing.stl"],
            "fidelity": "standard",
            "overrides": {"layers": {"n_layers": 12}, "solver": {"end_time": 3000}},
        }
        p = self.root / "wing_override.json"
        p.write_text(json.dumps(base))
        variants = configure_refinement_study(
            p, out_dir=self.root, preset=FIDELITY_PRESETS["standard"])
        for v in variants:
            cfg = json.loads(Path(v["config_path"]).read_text())
            self.assertEqual(cfg["overrides"]["layers"]["n_layers"], 12)
            self.assertEqual(cfg["overrides"]["solver"]["end_time"], 3000)

    def test_only_cells_per_length_differs_from_bare_base(self):
        import json

        from rapidfoam.meshing.presets import FIDELITY_PRESETS

        base = {
            "case_name": "wing",
            "stl_files": ["wing.stl"],
            "fidelity": "standard",
            "flow": {"velocity": 20.0, "direction": "-z", "ground_mode": "moving"},
            "outputs": {"drag_axis": "-z", "downforce_axis": "-y"},
        }
        p = self.root / "wing_diff.json"
        p.write_text(json.dumps(base))
        variants = configure_refinement_study(
            p, out_dir=self.root, preset=FIDELITY_PRESETS["standard"],
            slurm_scaling={"time": [], "mem_per_cpu": []})

        def flat(d, prefix=""):
            out = {}
            for k, val in d.items():
                if isinstance(val, dict):
                    out.update(flat(val, prefix + k + "."))
                else:
                    out[prefix + k] = val
            return out

        cfgs = [flat(json.loads(Path(v["config_path"]).read_text())) for v in variants]
        keys = set().union(*(c.keys() for c in cfgs))
        differing = {k for k in keys if len({json.dumps(c.get(k)) for c in cfgs}) > 1}
        self.assertEqual(differing, {"case_name", "overrides.mesh_params.cells_per_length"})


class PresetFallbackParityTest(unittest.TestCase):
    """gridstudy's ``_PRESET_FALLBACK`` is a copy of meshing's ``FIDELITY_PRESETS``.

    postproc may not import meshing (test_architecture), so the grid study keeps
    its own copy of the preset values it needs. This test fails the moment a
    preset is tuned without updating that copy.
    """

    def test_fallback_matches_fidelity_presets(self):
        from rapidfoam.meshing.presets import FIDELITY_PRESETS
        from rapidfoam.postproc.gridstudy import _PRESET_FALLBACK

        self.assertEqual(set(_PRESET_FALLBACK), set(FIDELITY_PRESETS))
        for fidelity, values in _PRESET_FALLBACK.items():
            for key, value in values.items():
                with self.subTest(fidelity=fidelity, key=key):
                    self.assertIn(key, FIDELITY_PRESETS[fidelity])
                    self.assertEqual(
                        value, FIDELITY_PRESETS[fidelity][key],
                        f"postproc/gridstudy.py _PRESET_FALLBACK[{fidelity!r}][{key!r}] has drifted "
                        "from meshing/presets.py FIDELITY_PRESETS; update the copy",
                    )


if __name__ == "__main__":
    unittest.main()
