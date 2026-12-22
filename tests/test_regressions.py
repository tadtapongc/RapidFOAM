"""Behavioral regression checks; run with python -m unittest discover -s tests."""
from __future__ import annotations

import ast
import contextlib
import io
import json
import runpy
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from rapidfoam.casegen.scripts import _convergence_monitor_script, write_scripts
from rapidfoam.cli import _do_generate, _do_init
from rapidfoam.config import load_config, validate
from rapidfoam.core.faces import face_assignments
from rapidfoam.geometry.stl import copy_stl, stl_bounds, stl_info, write_stl
from rapidfoam.meshing.domain import compute_domain_box
from rapidfoam.postproc import convergence_monitor
from rapidfoam.postproc.convergence_monitor import monitor
from rapidfoam.postproc.forces import check_convergence, find_force_files, is_symmetry_case, read_forces
from rapidfoam.postproc.plotting import _force_stats, _rolling_average
from rapidfoam.postproc.residuals import read_residuals


def force_row(time, drag, downforce=20):
    return f"{time} (0 {-downforce} {-drag}) (0 0 0) (0 0 0)\n"


class ProjectTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        write_stl(self.root / "stl" / "body.stl", "body", [
            ((0, 0, 1), (0, 0, 0), (1, 0, 0), (0, 1, 3)),
        ])

    def config(self, **extra):
        path = self.root / "config.json"
        path.write_text(json.dumps({"case_name": "test_case", "stl_files": ["body.stl"], **extra}))
        return path

    def generate(self, **extra):
        path = self.config(**extra)
        with contextlib.redirect_stdout(io.StringIO()):
            _do_generate(path, self.root)
        return self.root / "cases" / "test_case"

    def test_missing_geometry_fails_before_creating_case(self):
        with self.assertRaises(SystemExit), contextlib.redirect_stdout(io.StringIO()):
            _do_generate(self.config(stl_files=["absent.stl", "body.stl"]), self.root)
        self.assertFalse((self.root / "cases").exists())

    def test_multiple_geometry_names_remain_paired(self):
        write_stl(self.root / "stl" / "wing.stl", "wing", [
            ((0, 0, 1), (10, 0, 0), (11, 0, 0), (10, 1, 3)),
        ])
        case = self.generate(stl_files=["wing.stl", "body.stl"])
        from rapidfoam.geometry.stl import stl_bounds
        self.assertEqual(stl_bounds(case / "constant/triSurface/wing.stl")[0][0], 10)
        self.assertEqual(stl_bounds(case / "constant/triSurface/body.stl")[0][0], 0)

    def test_geometric_decomposition_methods_get_their_divisions(self):
        for method in ("hierarchical", "simple"):
            for n_procs in (1, 7, 16, 32, 48):
                with self.subTest(method=method, n_procs=n_procs):
                    case = self.generate(parallel={"method": method, "n_procs": n_procs}, flow={"direction": "-z"})
                    text = (case / "system" / "decomposeParDict").read_text(encoding="utf-8")
                    block = text.split(f"{method}Coeffs")[1].split("}")[0]
                    n = [int(v) for v in block.split("(")[1].split(")")[0].split()]
                    self.assertEqual(n[0] * n[1] * n[2], n_procs)
                    self.assertEqual(max(n), n[2])  # most divisions along the flow
                    self.assertEqual(min(n), n[1])  # fewest vertically
        case = self.generate(parallel={"method": "scotch", "n_procs": 8})
        self.assertNotIn("Coeffs", (case / "system" / "decomposeParDict").read_text(encoding="utf-8"))

    def test_regenerating_drops_the_layering_dict_and_removed_stls(self):
        write_stl(self.root / "stl" / "extra.stl", "extra", [((0, 0, 1), (0, 0, 0), (1, 0, 0), (0, 1, 3))])
        case = self.generate(stl_files=["body.stl", "extra.stl"], layers={"two_pass": True})
        layering = case / "system" / "snappyHexMeshDict_layering"
        self.assertTrue(layering.is_file())
        case = self.generate(layers={"two_pass": False})
        self.assertFalse(layering.exists())
        self.assertEqual([p.name for p in (case / "constant" / "triSurface").glob("*.stl")], ["body.stl"])
        self.assertTrue((self.root / "stl" / "extra.stl").is_file())

    def test_minimal_config_aligns_ground_and_symmetry(self):
        case = self.generate()
        cfg = json.loads((case / "case_config.json").read_text())
        self.assertEqual(cfg["domain_box"]["min"], [0, 0, -24])
        self.assertEqual(cfg["domain_faces"]["-x"], "symmetry")
        self.assertTrue(is_symmetry_case(case_dir=case))

    def test_overrides_are_applied(self):
        case = self.generate(
            solver={"end_time": 123}, layers={"n_layers": 2},
            slurm={"time": "04:00:00"},
            mesh_params={"locationInMesh": [0.2, 0.3, 0.4], "maxLoadUnbalance": 0.25},
        )
        cfg = json.loads((case / "case_config.json").read_text())
        self.assertEqual(cfg["solver"]["end_time"], 123)
        self.assertEqual(cfg["layers"]["n_layers"], 2)
        self.assertEqual(cfg["slurm"]["time"], "04:00:00")
        mesh = (case / "system/snappyHexMeshDict").read_text()
        self.assertIn("locationInMesh (0.2000 0.3000 0.4000)", mesh)
        self.assertIn("maxLoadUnbalance    0.25;", mesh)

    def test_scripts_have_linux_newlines_and_standalone_monitor(self):
        case = self.generate()
        for name in ("Allrun", "Allrun.parallel", "Allclean", "run.sh", "convergence_monitor.py"):
            with self.subTest(name=name):
                self.assertNotIn(b"\r", (case / name).read_bytes())
        monitor_code = (case / "convergence_monitor.py").read_text(encoding="utf-8")
        self.assertNotIn("from __future__ import annotations", monitor_code)
        parsed = ast.parse(monitor_code)
        self.assertFalse(any(isinstance(n, ast.AnnAssign) for n in ast.walk(parsed)))
        for n in ast.walk(parsed):
            if isinstance(n, ast.FunctionDef):
                self.assertIsNone(n.returns)
                for a in getattr(n.args, "posonlyargs", []) + n.args.args + n.args.kwonlyargs:
                    self.assertIsNone(a.annotation)
        namespace = runpy.run_path(str(case / "convergence_monitor.py"))
        self.assertEqual(namespace["MIN_ITERS"], 300)
        self.assertEqual(namespace["WINDOW"], 200)
        self.assertEqual(namespace["THRESHOLD"], 0.5)
        self.assertEqual(namespace["BLOWUP_FACTOR"], 50.0)
        self.assertEqual(namespace["BLOWUP_WINDOW"], 50)

    def test_case_gets_the_layer_summary_kernel_and_runs_it_after_meshing(self):
        case = self.generate()
        script = (case / "layer_summary.py").read_bytes()
        self.assertNotIn(b"\r", script)
        canonical = (Path(__file__).resolve().parents[1] / "src/rapidfoam/runtime/layer_summary.py").read_text(
            encoding="utf-8"
        )
        lines = script.decode("utf-8").split("\n")
        # Parity: the copy is the kernel plus one provenance comment after the shebang.
        self.assertEqual(lines[1], "# Generated from rapidfoam.runtime.layer_summary - do not edit in place.")
        self.assertEqual("\n".join(lines[:1] + lines[2:]), canonical.replace("\r\n", "\n"))
        for name in ("Allrun.parallel", "run.sh"):
            with self.subTest(script=name):
                text = (case / name).read_text(encoding="utf-8")
                summary = text.index("python3 ./layer_summary.py meshDiagnostics")
                # After the fields are copied out of processor*, before processor* is removed.
                self.assertLess(text.index('cp "$d/nSurfaceLayers"'), summary)
                # The fields and summary of an earlier mesh go first.
                self.assertLess(text.index("rm -rf meshDiagnostics\n"), text.index('cp "$d/nSurfaceLayers"'))
                self.assertLess(summary, text.index("reconstructParMesh -constant"))
                self.assertIn("> log.layerSummary 2>&1 || true", text)

    def test_init_preserves_existing_config(self):
        path = self.root / "configs/config.json"
        path.parent.mkdir()
        path.write_text("my configuration")
        with contextlib.redirect_stdout(io.StringIO()):
            _do_init(self.root)
        self.assertEqual(path.read_text(), "my configuration")

    def test_dry_run_does_not_write_case(self):
        with contextlib.redirect_stdout(io.StringIO()):
            _do_generate(self.config(), self.root, dry_run=True)
        self.assertFalse((self.root / "cases").exists())

    def test_invalid_configs_produce_validation_errors(self):
        examples = [
            {"flow": {"velocity": "fast"}}, {"flow": {"velocity": None}},
            {"flow": {"velocity": float("nan")}}, {"flow": []},
            {"fluid": {"nu": 0}}, {"mesh_params": {"base_cell_size": 0}},
            {"parallel": {"n_procs": 0}}, {"fidelity": "typo"}, {"fidelity": []},
            {"domain_box": {"min": [0], "max": [1]}},
            {"domain_faces": {"-x": "symmetry"}}, {"domain_faces": None},
            {"outputs": {"downforce_axis": "-z"}},
            {"case_name": "../elsewhere"}, {"stl_files": "body.stl"},
            {"stl_files": ["body.stl", "body.stl"]},
            {"mesh_params": {"surface_level": [5, 4]}},
            {"layers": {"two_pass": "yes"}},
        ]
        for example in examples:
            with self.subTest(example=example):
                errors, _ = validate(load_config(self.config(**example)), self.root)
                self.assertTrue(errors)

    def test_new_section_comments_are_filtered(self):
        cfg = load_config(self.config(mesh_params={"_comment": "ignore", "base_cell_size": 0.1}))
        self.assertNotIn("_comment", cfg["mesh_params"])

    def test_expert_setting_guardrails(self):
        def check(**extra):
            return validate(load_config(self.config(**extra)), self.root)

        errors, _ = check(relaxation={"fields": {"p": 0}})
        self.assertTrue(any("relaxation.fields.p" in e for e in errors))
        _, warnings = check(relaxation={"fields": {"p": 1.5}})
        self.assertTrue(any("relaxation.fields.p" in w for w in warnings))
        errors, _ = check(simple={"nNonOrthogonalCorrectors": -1})
        self.assertTrue(any("nNonOrthogonalCorrectors" in e for e in errors))
        errors, _ = check(linear_solvers={"p": {"relTol": 2}})
        self.assertTrue(any("relTol" in e for e in errors))
        errors, _ = check(linear_solvers={"U": {"tolerance": 0}})
        self.assertTrue(any("tolerance" in e for e in errors))
        errors, _ = check(snap={"tolerance": -1})
        self.assertTrue(any("snap.tolerance" in e for e in errors))
        errors, warnings = check(parallel={"method": "bogus"})
        self.assertFalse(errors)
        self.assertTrue(any("parallel.method" in w for w in warnings))
        errors, _ = check(parallel={"method": 123})
        self.assertTrue(any("parallel.method" in e for e in errors))
        errors, _ = check(mesh_quality={"maxNonOrtho": "60"})
        self.assertTrue(any("mesh_quality.maxNonOrtho" in e for e in errors))
        _, warnings = check(solver={"write_interval": 2000})
        self.assertTrue(any("write_interval" in w for w in warnings))
        errors, _ = check(vehicle={"wheelbase": -1})
        self.assertTrue(any("vehicle.wheelbase" in e for e in errors))
        _, warnings = check(vehicle={"wheelbase": 1.6})
        self.assertTrue(any("aero-balance" in w for w in warnings))
        errors, _ = check(grid_study={"levels": [30, 20]})
        self.assertTrue(any("grid_study.levels" in e for e in errors))
        errors, _ = check(grid_study={"slurm": {"time": ["04:00:00"]}})
        self.assertTrue(any("grid_study.slurm.time" in e for e in errors))
        errors, _ = check(feature_extract={"includedAngle": 200})
        self.assertTrue(any("includedAngle" in e for e in errors))
        errors, _ = check(layers={"featureAngle": 200})
        self.assertTrue(any("layers.featureAngle" in e for e in errors))
        errors, _ = check(potential_flow={"nNonOrthogonalCorrectors": -1})
        self.assertTrue(any("potential_flow" in e for e in errors))
        # The shipped defaults stay clean.
        errors, _ = check()
        self.assertEqual([], errors)

    def test_non_object_configuration_and_overrides_fail_cleanly(self):
        for value in ([], {"overrides": []}):
            path = self.root / "invalid.json"
            path.write_text(json.dumps(value))
            with self.assertRaises(ValueError):
                load_config(path)

    def test_explicit_and_implicit_domain_faces_agree(self):
        cfg = load_config(self.config())
        implicit = compute_domain_box(cfg, ((0, 0, 0), (1, 1, 3)))
        cfg["domain_faces"] = face_assignments(cfg)
        self.assertEqual(implicit, compute_domain_box(cfg, ((0, 0, 0), (1, 1, 3))))

    def test_upward_downforce_axis_keeps_ground_at_minus_y(self):
        # Pins the convention that up_axis_index drops the sign: the Studio's
        # "+y (aircraft lift)" option only flips force reporting, so the ground
        # must stay on -y and the wheel/frame up vector stays +y. An audit flagged
        # the dropped sign as a bug; "fixing" it would put the ground in the sky.
        from rapidfoam.core.wheels import frame

        cfg = load_config(self.config())
        cfg["outputs"]["downforce_axis"] = "+y"
        cfg.pop("domain_faces", None)
        faces = face_assignments(cfg)
        self.assertNotEqual(cfg["patches"]["walls"], faces["-y"])
        self.assertEqual(cfg["patches"]["walls"], faces["+y"])
        self.assertEqual((0.0, 1.0, 0.0), frame(cfg)["up"])

    def test_custom_patch_names_have_correct_types_and_alignment(self):
        case = self.generate(patches={"ground": "road", "symmetry": "centre"},
                             domain_faces={"-x": "symmetry", "+x": "farField", "-y": "ground",
                                           "+y": "farField", "+z": "inlet", "-z": "outlet"})
        mesh = (case / "system/blockMeshDict").read_text()
        self.assertIn("road\n    {\n        type wall;", mesh)
        self.assertIn("centre\n    {\n        type symmetry;", mesh)
        self.assertTrue(is_symmetry_case(case_dir=case))
        self.assertIn("    road\n", (case / "0/U").read_text())

    def test_positive_ground_and_symmetry_faces(self):
        case = self.generate(ground_clearance=0.1, symmetry_plane=1,
                             domain_faces={"+x": "symmetry", "-x": "farField", "+y": "ground",
                                           "-y": "farField", "+z": "inlet", "-z": "outlet"})
        cfg = json.loads((case / "case_config.json").read_text())
        self.assertEqual(cfg["domain_box"]["max"][:2], [1, 1.1])
        self.assertEqual(cfg["domain_box"]["min"][:2], [-4, -4])
        for region in cfg["mesh_params"]["refinement_regions"]:
            self.assertEqual(region["max"][:2], [1, 1.11])
        self.assertIn("locationInMesh (-3.7500 -3.7450", (case / "system/snappyHexMeshDict").read_text())

    def test_explicit_ground_zero_is_absolute(self):
        cfg = load_config(self.config(ground_plane=0))
        self.assertEqual(compute_domain_box(cfg, ((0, 2, 0), (1, 3, 3)))["min"][1], 0)

    def test_ground_plane_without_a_ground_face_does_not_set_the_floor(self):
        # Regression: a ground_plane left in a free-air config still became the domain floor.
        faces = {"-x": "farField", "+x": "farField", "-y": "farField", "+y": "farField",
                 "+z": "inlet", "-z": "outlet"}
        bounds = ((0, 2, 0), (1, 3, 3))
        with_plane = compute_domain_box(load_config(self.config(ground_plane=0, domain_faces=faces)), bounds)
        without = compute_domain_box(load_config(self.config(domain_faces=faces)), bounds)
        self.assertEqual(with_plane, without)

    def test_null_and_auto_slurm_settings_use_the_preset(self):
        # Regression: null was written to run.sh as "None", and an explicit "auto" as --time=auto.
        nulls = dict.fromkeys(("qos", "partition", "time", "mem_per_cpu"))
        for slurm in (nulls, {"time": "auto"}):
            for where in ({"slurm": slurm}, {"overrides": {"slurm": slurm}}):
                with self.subTest(where=where):
                    default = (self.generate(fidelity="fine") / "run.sh").read_text(encoding="utf-8")
                    text = (self.generate(fidelity="fine", **where) / "run.sh").read_text(encoding="utf-8")
                    self.assertEqual(text, default)
                    self.assertIn("#SBATCH --time=14:00:00", text)

    def test_null_mesh_params_mean_unset(self):
        # Regression: validate() accepts null, but generation then crashed on it, or
        # (auto_gap, wake levels) wrote a different mesh.
        keys = ("base_cell_size", "cells_per_length", "surface_level", "edge_level", "distance_levels",
                "distance_shells", "resolveFeatureAngle", "refinement_regions", "extra_refinement_regions",
                "near_wake_level", "far_wake_level", "wake_level", "near_wake_start_factor",
                "wake_padding_scale", "auto_gap", "max_surface_level", "nCellsBetweenLevels",
                "maxGlobalCells", "maxLocalCells", "minRefinementCells", "location_in_mesh", "grading")
        nulls = dict.fromkeys(keys)
        names = ("system/snappyHexMeshDict", "system/blockMeshDict")
        case = self.generate()
        default = [(case / n).read_text(encoding="utf-8") for n in names]
        for where in ({"mesh_params": nulls}, {"overrides": {"mesh_params": nulls}}):
            with self.subTest(where=list(where)):
                case = self.generate(**where)
                self.assertEqual([(case / n).read_text(encoding="utf-8") for n in names], default)

    def test_null_ground_gap_settings_mean_default(self):
        from rapidfoam.meshing.ground_gap import GROUND_GAP_DEFAULTS, ground_gap_settings

        nulls = dict.fromkeys(GROUND_GAP_DEFAULTS)
        self.assertEqual(ground_gap_settings({"ground_gap": nulls}), GROUND_GAP_DEFAULTS)

    def _setup_case(self, *argv):
        """Run setup_case.py in the project folder; returns (exit code or message, stdout)."""
        import os

        from rapidfoam import cli

        out, code, cwd = io.StringIO(), None, os.getcwd()
        os.chdir(self.root)
        try:
            with patch.object(sys, "argv", ["setup_case.py", *map(str, argv)]), contextlib.redirect_stdout(out):
                try:
                    cli.setup_main()
                except SystemExit as exc:
                    code = exc.code
        finally:
            os.chdir(cwd)
        return code, out.getvalue()

    def test_grid_refine_validates_before_writing(self):
        # Regression: --grid-refine skipped validation, so case_name "../x" wrote outside configs/.
        code, _ = self._setup_case(self.config(case_name="../escaped"), "--grid-refine")
        self.assertIn("case_name", str(code))
        self.assertEqual(list(self.root.glob("**/*escaped*")), [])
        code, _ = self._setup_case(self.config(), "--grid-refine")
        self.assertIsNone(code)
        self.assertEqual(len(list((self.root / "configs").glob("test_case_cpl*.json"))), 3)

    def test_legacy_front_pct_is_read(self):
        # Regression: the default front_weight_pct (None) hid the legacy key.
        from rapidfoam.core.caseconfig import vehicle_geometry

        cfg = load_config(self.config(vehicle={"wheelbase": 1.5, "front_pct": 47}))
        self.assertEqual(vehicle_geometry(cfg), {"wheelbase": 1.5, "front_weight_pct": 47.0})
        self.assertFalse([w for w in validate(cfg, self.root)[1] if "wheelbase" in w])
        bad = load_config(self.config(vehicle={"wheelbase": 1.5, "front_pct": 470}))
        self.assertTrue([e for e in validate(bad, self.root)[0] if "front_weight_pct" in e])

    def test_stack_cap_is_named_as_the_clamp(self):
        # Regression: a first layer thinned by max_stack_m was blamed on maxFaceThicknessRatio.
        def report(**layers):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                _do_generate(self.config(layers={"y_plus_target": 30, **layers}), self.root)
            return out.getvalue()

        capped = report(max_stack_m=1e-4, maxFaceThicknessRatio=1.0)
        self.assertIn("(clamped by layers.max_stack_m)", capped)
        self.assertIn("Raise max_stack_m", capped)
        self.assertNotIn("raise maxFaceThicknessRatio", capped)
        self.assertIn("(clamped by maxFaceThicknessRatio)", report(maxFaceThicknessRatio=0.001))

    def test_bottom_factor_with_the_ground_on_top(self):
        # Regression: domain.bottom_factor was ignored when the ground is the + side.
        cfg = load_config(self.config(domain={"bottom_factor": 2}, domain_faces={
            "+x": "farField", "-x": "farField", "+y": "ground", "-y": "farField", "+z": "inlet", "-z": "outlet"}))
        self.assertEqual(compute_domain_box(cfg, ((0, 0, 0), (1, 1, 3)))["min"][1], -2)

    def test_comparison_and_summary_use_the_case_monitor_settings(self):
        # Regression: both judged every case by the default 200 iterations and 0.5 %.
        from rapidfoam.postproc.compare import compare_cases
        from rapidfoam.postproc.forces import print_summary

        def output(function, *args, **kwargs):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                function(*args, **kwargs)
            return out.getvalue()

        drags = [50.0 + (0.5 if i % 2 else -0.5) for i in range(60)]  # 1 % scatter
        for name, threshold in (("loose", 5.0), ("strict", 0.1)):
            case = self.root / "cases" / name
            (case / "postProcessing/forces/0").mkdir(parents=True)
            (case / "postProcessing/forces/0/force.dat").write_text(
                "".join(force_row(i + 1, d) for i, d in enumerate(drags)))
            (case / "case_config.json").write_text(json.dumps(
                {"case_name": name, "monitor": {"window": 30, "threshold": threshold}}))
        table = output(compare_cases, self.root / "cases").splitlines()
        rows = {line.split()[0]: line for line in table if "(x2)" in line}
        self.assertIn("converged", rows["loose"])
        self.assertNotIn("converged", rows["strict"])

        times = list(range(1, 61))
        text = output(print_summary, times, drags, drags, "-z", "-y", window=30, threshold=5.0)
        self.assertIn("last 30 iterations", text)
        self.assertNotIn("NOT CONVERGED", text)
        self.assertIn("last 60 iterations", output(print_summary, times, drags, drags, "-z", "-y"))
        for args in (("loose", True), ("strict", False)):
            self.assertIs("✓ CONVERGED" in self._read_forces(args[0]), args[1])

    def _read_forces(self, name):
        from rapidfoam import cli

        out = io.StringIO()
        with patch.object(sys, "argv", ["read_forces.py", str(self.root / "cases" / name)]), \
                contextlib.redirect_stdout(out):
            cli.forces_main()
        return out.getvalue()

    def test_restart_rows_and_malformed_rows(self):
        old = self.root / "old.dat"
        new = self.root / "new.dat"
        old.write_text(force_row(100, 10) + force_row(200, 5))
        new.write_text(force_row(100, 99) + "101 (0 -20 broken) (0 0 0) (0 0 0)\n"
                       + force_row(102, 100) + force_row(103, float("nan")))
        self.assertEqual(read_forces([old, new], 2, -1, 1, -1),
                         ([100.0, 102.0], [99.0, 100.0], [20.0, 20.0]))
        cfg = load_config(self.config())
        namespace = {"__name__": "standalone_test"}
        exec(_convergence_monitor_script(cfg), namespace)
        self.assertEqual(namespace["read_forces"]([old, new], 2, -1, 1, -1),
                         read_forces([old, new], 2, -1, 1, -1))

    def test_numeric_restart_discovery_and_processor_fallback(self):
        for name in ("10", "2"):
            path = self.root / "processor1/postProcessing/forces" / name / "force.dat"
            path.parent.mkdir(parents=True)
            path.write_text(force_row(100, int(name)))
        (self.root / "processor0/postProcessing/forces").mkdir(parents=True)
        files = find_force_files(self.root)
        self.assertEqual([p.parent.name for p in files], ["2", "10"])
        self.assertEqual(read_forces(files, 2, -1, 1, -1)[1], [10])

    def test_residual_restart_headers_and_partial_rows(self):
        old = self.root / "old.dat"
        new = self.root / "new.dat"
        old.write_text("# Time p_initial\n1 0.1\n2 0.2\n50 0.001\n")
        new.write_text("# Time p_initial Ux_initial\n2 0.02 0.3\n3 0.01 0.2\n4 0.005\n")
        data, headers = read_residuals([old, new])
        self.assertEqual(data["Time"], [1, 2, 3])
        self.assertEqual(data["p_initial"], [0.1, 0.02, 0.01])
        self.assertEqual(data["Ux_initial"], [None, 0.3, 0.2])
        self.assertIn("Ux_initial", headers)

    def test_plot_stats_do_not_claim_early_or_zero_mean_convergence(self):
        self.assertGreater(_force_stats([10])["pct"], 0.5)
        self.assertEqual(_force_stats([10])["last"], 10)
        self.assertGreater(_force_stats([-1, 1] * 20)["pct"], 0.5)
        self.assertEqual(_force_stats([10] * 20)["pct"], 0)

    def test_convergence_defaults_preserved(self):
        self.assertFalse(check_convergence([10] * 19, [20] * 19)[0])
        self.assertTrue(check_convergence([10] * 20, [20] * 20)[0])
        self.assertFalse(check_convergence([0] * 200, [0] * 200)[0])

    def test_standalone_monitor_detects_blowup(self):
        cfg = load_config(self.config())
        namespace = {"__name__": "standalone_blowup_test"}
        exec(_convergence_monitor_script(cfg), namespace)
        detect = namespace["detect_blowup"]
        self.assertIsNone(detect([10.0] * 60, [20.0] * 60))
        # A smooth ramp tracks its own rolling median; no false trigger.
        self.assertIsNone(detect([float(10 + i) for i in range(60)], [20.0] * 60))
        blown = detect([10.0] * 59 + [1.0e9], [20.0] * 60)
        self.assertIsNotNone(blown)
        self.assertEqual(blown[0], "drag")
        self.assertIsNone(detect([10.0] * 40, [20.0] * 40))  # too few samples

    def test_blowup_guard_ignores_lift_swinging_through_zero(self):
        """DrivAer budget runs c04/c25/c28 (search_fast_r1, 2026-12-10) were stopped at
        iteration ~100: lift swung through zero (median ~2 N) and -151 N read as a blow-up
        while drag sat steady near 950 N. Lift is now floored at 25 % of the drag median."""
        cfg = load_config(self.config())
        namespace = {"__name__": "standalone_lift_swing_test"}
        exec(_convergence_monitor_script(cfg), namespace)
        for detect in (namespace["detect_blowup"], convergence_monitor.detect_blowup):
            drags = [950.0 + (i % 7) for i in range(50)]
            lift = [-120.0 + 5.0 * i for i in range(49)] + [-151.0]  # median ~0, as in c04
            self.assertIsNone(detect(drags, lift))
            # A real lift blow-up, far beyond the drag scale, still trips.
            blown = detect(drags, lift[:-1] + [-1.0e6])
            self.assertIsNotNone(blown)
            self.assertEqual(blown[0], "downforce")
            # So does drag.
            self.assertEqual(detect(drags[:-1] + [1.0e6], lift)[0], "drag")

    def test_blowup_guard_catches_slow_exponential_drift(self):
        """Job 339302 (DrivAer upwind k/omega) grew ~2.3%/iter from ~300 N to 5.3M N
        without ever exceeding 50x of its 50-iter rolling median (~1.8x). Checking the
        full-run median catches gradual exponential blowups while ignoring normal decay."""
        cfg = load_config(self.config())
        namespace = {"__name__": "standalone_slow_blowup_test"}
        exec(_convergence_monitor_script(cfg), namespace)
        for detect in (namespace["detect_blowup"], convergence_monitor.detect_blowup):
            # Normal decaying transient (1000 -> 250 N) + lift crossing zero: must not trip.
            normal_d = [250.0 + 750.0 * (0.99 ** i) for i in range(600)]
            normal_l = [-100.0 + 0.35 * i for i in range(600)]
            self.assertIsNone(detect(normal_d, normal_l))
            # Settled run followed by smooth +2.3%/iter blowup (ratio to last-50 median stays < 2x).
            settled = [300.0] * 1500
            runaway = [300.0 * (1.023 ** i) for i in range(1, 200)]  # ends ~28,300 N (> 50x of 300)
            drags = settled + runaway
            lifts = [-50.0] * len(drags)
            blown = detect(drags, lifts)
            self.assertIsNotNone(blown)
            self.assertEqual(blown[0], "drag")
            self.assertAlmostEqual(blown[2], 300.0, places=3)
            # Even an exponential blowup starting right at iteration 1 eventually trips.
            early = [100.0 * (1.025 ** i) for i in range(400)]
            self.assertEqual(detect(early, [-20.0] * 400)[0], "drag")

    def test_generated_monitor_shares_the_postproc_kernel(self):
        """The generated cluster script and the postproc CLI use one kernel."""
        cfg = load_config(self.config())
        namespace = {"__name__": "standalone_parity_test"}
        exec(_convergence_monitor_script(cfg), namespace)
        for name in ("read_forces", "check_convergence", "detect_blowup"):
            generated = namespace[name]
            kernel = getattr(convergence_monitor, name)
            self.assertEqual(generated.__code__.co_code, kernel.__code__.co_code, name)
            self.assertEqual(generated.__defaults__, kernel.__defaults__, name)

    def test_monitor_stops_on_divergence(self):
        case = self.root / "diverge_case"
        (case / "system").mkdir(parents=True)
        (case / "system/controlDict").write_text("stopAt endTime;\n")
        path = case / "postProcessing/forces/0/force.dat"
        path.parent.mkdir(parents=True)
        rows = [force_row(t, 10) for t in range(300)]
        rows.append(force_row(300, 1.0e9))
        path.write_text("".join(rows))
        blowup_poll = patch("rapidfoam.runtime.convergence_monitor.time.sleep",
                            side_effect=[None, RuntimeError("second poll")])
        with blowup_poll, contextlib.redirect_stdout(io.StringIO()):
            self.assertFalse(monitor(case_dir=case))
        self.assertIn("writeNow", (case / "system/controlDict").read_text())

    def test_monitor_reads_axes_from_target_case(self):
        case = self.root / "remote_case"
        (case / "system").mkdir(parents=True)
        (case / "system/controlDict").write_text("stopAt endTime;\n")
        (case / "case_config.json").write_text(json.dumps({"outputs": {"drag_axis": "+x", "downforce_axis": "-y"}}))
        path = case / "postProcessing/forces/0/force.dat"
        path.parent.mkdir(parents=True)
        path.write_text("".join(f"{t} (10 -20 0) (0 0 0) (0 0 0)\n" for t in range(300)))
        # A second poll would expose incorrect axes without hanging the test.
        axes_poll = patch("rapidfoam.runtime.convergence_monitor.time.sleep",
                          side_effect=[None, RuntimeError("second poll")])
        with axes_poll, contextlib.redirect_stdout(io.StringIO()):
            self.assertTrue(monitor(case_dir=case))
        self.assertIn("writeNow", (case / "system/controlDict").read_text())

    def _converging_case(self, name, case_config=None, boundary=None):
        case = self.root / name
        (case / "system").mkdir(parents=True)
        (case / "system/controlDict").write_text("stopAt endTime;\n")
        if case_config is not None:
            (case / "case_config.json").write_text(json.dumps(case_config))
        if boundary is not None:
            (case / "constant/polyMesh").mkdir(parents=True)
            (case / "constant/polyMesh/boundary").write_text(boundary)
        path = case / "postProcessing/forces/0/force.dat"
        path.parent.mkdir(parents=True)
        path.write_text("".join(force_row(t, 10, 100) for t in range(300)))
        return case

    def _run_generated_monitor(self, case):
        """Run the generated cluster script's monitor() on ``case`` for one poll."""
        namespace = {"__name__": "standalone_symmetry_test"}
        exec(_convergence_monitor_script(load_config(self.config())), namespace)
        out = io.StringIO()
        with patch("time.sleep", side_effect=[None, RuntimeError("second poll")]), \
                contextlib.redirect_stdout(out):
            self.assertTrue(namespace["monitor"](case_dir=case, min_iters=300))
        status = json.loads((case / "monitor_status.json").read_text())
        return status, out.getvalue()

    def test_monitor_reports_full_model_forces_on_symmetry_case(self):
        """Regression: monitor printed/saved half-model N while evaluate_case doubled them."""
        from rapidfoam.postproc.summary import evaluate_case
        case = self.generate()  # default config -> half model with a symmetry face
        path = case / "postProcessing/forces/0/force.dat"
        path.parent.mkdir(parents=True)
        path.write_text("".join(force_row(t, 10, 100) for t in range(300)))
        status, log = self._run_generated_monitor(case)
        self.assertEqual(status["symmetry_factor"], 2.0)
        self.assertAlmostEqual(status["drag_N"], 20.0)
        self.assertAlmostEqual(status["downforce_N"], 200.0)
        self.assertIn("Downforce: 200.000 N", log)
        self.assertEqual(status["downforce_pct"], 0.0)
        summary = evaluate_case(case)
        self.assertAlmostEqual(summary["forces"]["downforce_N"], status["downforce_N"])
        self.assertAlmostEqual(summary["forces"]["drag_N"], status["drag_N"])

    def test_monitor_symmetry_factor_detection(self):
        full_faces = {"-x": "farField", "+x": "farField", "-y": "ground", "+y": "farField",
                      "-z": "outlet", "+z": "inlet"}
        full = self._converging_case("full_car", {"domain_faces": full_faces})
        status, _ = self._run_generated_monitor(full)
        self.assertEqual(status["symmetry_factor"], 1.0)
        self.assertAlmostEqual(status["downforce_N"], 100.0)
        self.assertFalse(is_symmetry_case(case_dir=full))

        unknown = self._converging_case("no_config")
        status, _ = self._run_generated_monitor(unknown)
        self.assertEqual(status["symmetry_factor"], 1.0)

        renamed = self._converging_case("renamed_patch", {
            "domain_faces": dict(full_faces, **{"-x": "midPlane"}),
            "patches": {"symmetry": "midPlane"},
        })
        meshed = self._converging_case(
            "mesh_only", boundary="midPlane\n{\n    type            symmetryPlane;\n}\n")
        for case in (renamed, meshed):
            status, _ = self._run_generated_monitor(case)
            self.assertEqual(status["symmetry_factor"], 2.0, case.name)
            self.assertAlmostEqual(status["downforce_N"], 200.0)
            self.assertTrue(is_symmetry_case(case_dir=case), case.name)

    def test_monitor_divergence_status_is_full_model(self):
        case = self._converging_case("sym_diverge", {})  # no face list -> half model
        path = case / "postProcessing/forces/0/force.dat"
        with path.open("a") as fh:
            fh.write(force_row(300, 1.0e9, 100))
        with patch("rapidfoam.runtime.convergence_monitor.time.sleep",
                   side_effect=[None, RuntimeError("second poll")]), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertFalse(monitor(case_dir=case))
        status = json.loads((case / "monitor_status.json").read_text())
        self.assertEqual(status["symmetry_factor"], 2.0)
        self.assertAlmostEqual(status["value"], 2.0e9)
        self.assertAlmostEqual(status["reference"], 20.0)

    def test_stl_utf8_encoding_and_replacement(self):
        path = self.root / "stl/utf8_wing.stl"
        path.parent.mkdir(parents=True, exist_ok=True)
        content = (
            "solid wing_α\n"
            "  facet normal 0.0 0.0 1.0\n"
            "    outer loop\n"
            "      vertex 0.0 0.0 0.0\n"
            "      vertex 1.0 0.0 0.0\n"
            "      vertex 0.0 1.0 3.0\n"
            "    endloop\n"
            "  endfacet\n"
            "endsolid wing_α\n"
        )
        path.write_bytes(content.encode("utf-8"))
        from rapidfoam.geometry.stl import read_stl
        name, triangles = read_stl(path)
        self.assertEqual(name, "wing_α")
        self.assertEqual(len(triangles), 1)

    def test_plotting_headless_manager_none(self):
        try:
            import matplotlib  # noqa: F401
        except ImportError:
            self.skipTest("matplotlib not installed")
        from rapidfoam.postproc.plotting import live_monitor
        with patch("matplotlib.pyplot.show"), patch(
            "rapidfoam.postproc.forces.load_axis_config", return_value=(2, -1, 1, -1, "-z", "-y")
        ):
            with patch("matplotlib.pyplot.subplots") as mock_subplots:
                import matplotlib.pyplot as plt
                fig = plt.Figure()
                fig.canvas.manager = None
                ax = fig.add_subplot(111)
                mock_subplots.return_value = (fig, ax)
                with patch("matplotlib.animation.FuncAnimation"), contextlib.redirect_stdout(io.StringIO()):
                    live_monitor(config_path=None, case_dir=self.root)

    def test_cli_override_with_non_dict_section(self):
        cfg_path = self.config(overrides={"custom_extension": "non_dict_override"})
        with contextlib.redirect_stdout(io.StringIO()):
            _do_generate(cfg_path, self.root)
        self.assertTrue((self.root / "cases/test_case").exists())

    def test_postproc_unification_and_shared_helpers(self):
        from rapidfoam.core.axes import (
            AXIS_MAP as G_AXIS_MAP,
        )
        from rapidfoam.core.axes import (
            axis_index_sign as geom_axis_index_sign,
        )
        from rapidfoam.postproc.forces import (
            AXIS_MAP as F_AXIS_MAP,
        )
        from rapidfoam.postproc.forces import (
            _dir_time as forces_dir_time,
        )
        from rapidfoam.postproc.forces import (
            axis_index_sign as forces_axis_index_sign,
        )
        from rapidfoam.postproc.residuals import _dir_time as residuals_dir_time
        self.assertIs(forces_dir_time, residuals_dir_time)
        self.assertIs(F_AXIS_MAP, G_AXIS_MAP)
        self.assertIs(forces_axis_index_sign, geom_axis_index_sign)

    def test_forces_restart_filtering_float_rounding(self):
        f = self.root / "float_forces.dat"
        f.write_text(
            "0.10000000 (0 -10 -20) (0 0 0) (0 0 0)\n"
            "0.20000000 (0 -10 -20) (0 0 0) (0 0 0)\n"
        )
        f_restart = self.root / "float_forces_restart.dat"
        f_restart.write_text(
            "0.20000000 (0 -15 -25) (0 0 0) (0 0 0)\n"
            "0.30000000 (0 -15 -25) (0 0 0) (0 0 0)\n"
        )
        times, drags, _ = read_forces([f, f_restart], 2, -1, 1, -1)
        self.assertEqual(len(times), 3)
        self.assertEqual(times, [0.1, 0.2, 0.3])
        self.assertEqual(drags, [20.0, 25.0, 25.0])

    def test_streaming_stl_bounds_and_info(self):
        path = self.root / "stl/precision.stl"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            "solid precision_body\n"
            "  facet normal 0.000000e+00 0.000000e+00 1.000000e+00\n"
            "    outer loop\n"
            "      vertex -1.250000e-01  2.500000e+00  3.750000e-02\n"
            "      vertex  1.000000e+01  0.000000e+00 -5.000000e-01\n"
            "      vertex  0.000000e+00 -1.000000e+01  4.000000e+00\n"
            "    endloop\n"
            "  endfacet\n"
            "endsolid precision_body\n"
        )
        name, count, bbox = stl_info(path)
        self.assertEqual(name, "precision_body")
        self.assertEqual(count, 1)
        self.assertEqual(bbox, ((-0.125, -10.0, -0.5), (10.0, 2.5, 4.0)))
        self.assertEqual(stl_bounds(path), bbox)

    def test_copy_stl_renaming_preserves_exact_lines(self):
        src = self.root / "stl/original.stl"
        dst = self.root / "stl/renamed.stl"
        src.write_text(
            "solid cad_export_name\n"
            "  facet normal 0 0 1\n"
            "    outer loop\n"
            "      vertex 1.234567890123456 2.345678901234567 3.456789012345678\n"
            "      vertex 4.567890123456789 5.678901234567890 6.789012345678901\n"
            "      vertex 7.890123456789012 8.901234567890123 9.012345678901234\n"
            "    endloop\n"
            "  endfacet\n"
            "endsolid cad_export_name\n"
        )
        n = copy_stl(src, dst, "renamed_wing")
        self.assertEqual(n, 1)
        lines = dst.read_text().splitlines()
        self.assertEqual(lines[0], "solid renamed_wing")
        self.assertEqual(lines[-1], "endsolid renamed_wing")
        # Middle lines must be preserved verbatim without any precision truncation
        self.assertIn("      vertex 1.234567890123456 2.345678901234567 3.456789012345678", lines)

    def test_large_stl_streaming_scalability(self):
        large_stl = self.root / "stl/large.stl"
        triangles = [
            ((0.0, 0.0, 1.0), (float(i), 0.0, 0.0), (float(i + 1), 1.0, 0.0), (float(i), 1.0, 2.0))
            for i in range(1000)
        ]
        write_stl(large_stl, "large_part", triangles)
        name, count, bbox = stl_info(large_stl)
        self.assertEqual(name, "large_part")
        self.assertEqual(count, 1000)
        self.assertEqual(bbox, ((0.0, 0.0, 0.0), (1000.0, 1.0, 2.0)))

    def test_rolling_average_math_and_empty(self):
        self.assertEqual(_rolling_average([]), [])
        vals = [10.0, 20.0, 30.0]
        self.assertEqual(_rolling_average(vals, window=2), [10.0, 15.0, 25.0])
        import random
        import statistics
        data = [random.uniform(50, 150) for _ in range(150)]
        expected = [
            statistics.mean(data[max(0, i - 40 + 1) : i + 1])
            for i in range(len(data))
        ]
        actual = _rolling_average(data, window=40)
        for e, a in zip(expected, actual):
            self.assertAlmostEqual(e, a, places=7)

    def test_performance_defaults_and_parallel_checkmesh(self):
        case = self.generate()
        cfg = json.loads((case / "case_config.json").read_text())
        self.assertEqual(cfg["linear_solvers"]["p"]["mergeLevels"], 2)
        self.assertEqual(cfg["relaxation"]["fields"]["p"], 0.7)
        self.assertEqual(cfg["relaxation"]["equations"]["U"], 0.7)
        snappy = (case / "system/snappyHexMeshDict").read_text()
        self.assertIn("maxLoadUnbalance    0.25;", snappy)
        allrun_parallel = (case / "Allrun.parallel").read_text()
        self.assertIn("runParallel checkMesh", allrun_parallel)
        run_sh = (case / "run.sh").read_text()
        self.assertIn("checkMesh -allGeometry -allTopology -noFunctionObjects -parallel", run_sh)

    def test_classic_force_layout_sums_pressure_and_viscous(self):
        path = self.root / "classic.dat"
        path.write_text(
            "# Time forces(pressure) forces(viscous) moments(pressure) moments(viscous)\n"
            "1 (0 -50 -100) (0 -1 -30) (0 0 0) (0 0 0)\n"
        )
        times, drags, downforces = read_forces([path], 2, -1, 1, -1)
        self.assertEqual(times, [1.0])
        self.assertEqual(drags, [130.0])
        self.assertEqual(downforces, [51.0])

    def test_esi_force_layout_uses_total_without_double_counting(self):
        path = self.root / "esi.dat"
        path.write_text(
            "# Time total_x total_y total_z pressure_x pressure_y pressure_z viscous_x viscous_y viscous_z\n"
            "1 0 -50 -130 0 -50 -100 0 0 -30\n"
        )
        _, drags, downforces = read_forces([path], 2, -1, 1, -1)
        self.assertEqual(drags, [130.0])
        self.assertEqual(downforces, [50.0])

    def test_multi_solid_stl_rename_merges_all_solids(self):
        src = self.root / "stl/multi.stl"
        dst = self.root / "stl/merged.stl"
        src.write_text(
            "solid a\n  facet normal 0 0 1\n    outer loop\n      vertex 0 0 0\n"
            "      vertex 1 0 0\n      vertex 0 1 0\n    endloop\n  endfacet\nendsolid a\n"
            "solid b\n  facet normal 0 0 1\n    outer loop\n      vertex 0 0 0\n"
            "      vertex 1 0 0\n      vertex 0 1 0\n    endloop\n  endfacet\nendsolid b\n"
        )
        self.assertEqual(copy_stl(src, dst, "merged"), 2)
        lines = dst.read_text().splitlines()
        self.assertEqual([ln for ln in lines if ln.startswith("solid")], ["solid merged", "solid merged"])
        self.assertEqual([ln for ln in lines if ln.startswith("endsolid")], ["endsolid merged", "endsolid merged"])

    def test_multi_solid_stl_rename_when_first_solid_matches_is_still_merged(self):
        """A rename is required whenever *any* solid differs, even if the first matches."""
        src = self.root / "stl/multi_named.stl"
        dst = self.root / "stl/merged_named.stl"
        src.write_text(
            "solid merged\n  facet normal 0 0 1\n    outer loop\n      vertex 0 0 0\n"
            "      vertex 1 0 0\n      vertex 0 1 0\n    endloop\n  endfacet\nendsolid merged\n"
            "solid other\n  facet normal 0 0 1\n    outer loop\n      vertex 0 0 0\n"
            "      vertex 1 0 0\n      vertex 0 1 0\n    endloop\n  endfacet\nendsolid other\n"
        )
        self.assertEqual(copy_stl(src, dst, "merged"), 2)
        lines = dst.read_text().splitlines()
        self.assertEqual([ln for ln in lines if ln.startswith("solid")], ["solid merged", "solid merged"])
        self.assertEqual([ln for ln in lines if ln.startswith("endsolid")], ["endsolid merged", "endsolid merged"])

    def test_symmetry_projection_ignores_non_axis_columns(self):
        from rapidfoam.web.services.telemetry import (
            _project_force_columns_for_symmetry,
            _project_moment_columns_for_symmetry,
        )

        force_cols = {"total_x": [1.0], "total_y": [2.0], "total_z": [3.0], "magnitude": [4.0]}
        moment_cols = {"total_mx": [1.0], "total_my": [2.0], "total_mz": [3.0], "signed_magnitude": [5.0]}
        # lateral_idx = 0 (x): in-plane (y/z) forces double, x cancels; the
        # unknown derived column must pass through without raising.
        projected_force = _project_force_columns_for_symmetry(force_cols, 0)
        self.assertEqual(projected_force["total_x"], [0.0])
        self.assertEqual(projected_force["total_y"], [4.0])
        self.assertEqual(projected_force["total_z"], [6.0])
        self.assertEqual(projected_force["magnitude"], [4.0])
        projected_moment = _project_moment_columns_for_symmetry(moment_cols, 0)
        self.assertEqual(projected_moment["total_mx"], [2.0])
        self.assertEqual(projected_moment["total_my"], [0.0])
        self.assertEqual(projected_moment["signed_magnitude"], [5.0])

    def test_symmetry_plane_null_falls_back_to_centerline(self):
        cfg = load_config(self.config(symmetry_plane=None, centerline=0.25))
        box = compute_domain_box(cfg, ((0.25, 0, 0), (1, 1, 3)))
        self.assertEqual(box["min"][0], 0.25)

    def test_pitch_axis_default_convention_is_positive_x(self):
        from rapidfoam.casegen.solver import write_control_dict

        cfg = load_config(self.config())
        cfg["stl_names"] = ["body"]
        case = self.root / "pitchcase"
        (case / "system").mkdir(parents=True)
        write_control_dict(cfg, case)
        self.assertIn("pitchAxis       (1 0 0);", (case / "system/controlDict").read_text())

    def test_studio_neutrals_are_graphite_not_slate(self):
        # The Studio used the default Tailwind slate greys (blue-tinted), hard-coded in ~60 places
        # beside the tokens, and its tertiary text (#64748b on #10131a) was 3.9:1, below WCAG AA.
        import re

        static = Path(__file__).resolve().parents[1] / "src/rapidfoam/web/static"
        files = [static / "css/style.css", static / "index.html", *sorted((static / "js").glob("*.js"))]
        slate = {"f8fafc", "f1f5f9", "e2e8f0", "cbd5e1", "94a3b8", "64748b", "475569", "334155",
                 "1e293b", "0f172a", "080c14", "10131a", "151922", "252c3c", "0c0e14", "161b26"}
        slate_rgb = re.compile(r"rgba?\(\s*(148,\s*163,\s*184|100,\s*116,\s*139|226,\s*232,\s*240|15,\s*23,\s*42)\s*,")
        for path in files:
            text = path.read_text(encoding="utf-8")
            found = {m.lower() for m in re.findall(r"(?:#|0x)([0-9a-fA-F]{6})\b", text)} & slate
            self.assertFalse(found, f"{path.name} still uses slate greys: {sorted(found)}")
            self.assertIsNone(slate_rgb.search(text), f"{path.name} still uses a slate rgba()")

        css = (static / "css/style.css").read_text(encoding="utf-8")
        tokens = dict(re.findall(r"--((?:bg|text)-[a-z-]+):\s*(#[0-9a-f]{6});", css))

        def luminance(hex_colour):
            def channel(c):
                c /= 255
                return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
            r, g, b = (int(hex_colour[i:i + 2], 16) for i in (1, 3, 5))
            return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)

        def contrast(fg, bg):
            hi, lo = sorted((luminance(fg), luminance(bg)), reverse=True)
            return (hi + 0.05) / (lo + 0.05)

        for name in ("text-primary", "text-secondary", "text-tertiary"):
            for surface in ("bg-surface", "bg-surface-raised"):
                self.assertGreaterEqual(contrast(tokens[name], tokens[surface]), 4.5, f"{name} on {surface}")
        for name, value in tokens.items():  # neutrals carry no hue
            r, g, b = (int(value[i:i + 2], 16) for i in (1, 3, 5))
            self.assertLessEqual(max(r, g, b) - min(r, g, b), 10, f"--{name} {value} is tinted")
        self.assertIn("--border-focus: #338ced;", css)  # focus ring is the data blue, not Tailwind's

    def test_chart_gridlines_stand_out_from_the_chart_panel(self):
        # The gridlines used the raised-card grey (#191a1d) on the #111214 chart panel: 1.08:1, almost invisible.
        import re

        static = Path(__file__).resolve().parents[1] / "src/rapidfoam/web/static"
        charts = (static / "js/charts.js").read_text(encoding="utf-8")
        css = (static / "css/style.css").read_text(encoding="utf-8")
        self.assertNotRegex(charts, r"grid:\s*\{\s*color:\s*'#", "gridlines must use GRID_COLOR")
        grid = re.search(r"const GRID_COLOR = '(#[0-9a-f]{6})';", charts).group(1)
        panel = re.search(r"--bg-surface:\s*(#[0-9a-f]{6});", css).group(1)

        def luminance(hex_colour):
            def channel(c):
                c /= 255
                return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
            r, g, b = (int(hex_colour[i:i + 2], 16) for i in (1, 3, 5))
            return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)

        hi, lo = sorted((luminance(grid), luminance(panel)), reverse=True)
        ratio = (hi + 0.05) / (lo + 0.05)
        self.assertGreaterEqual(ratio, 1.15, f"gridlines {grid} on panel {panel}: {ratio:.2f}:1")
        self.assertLessEqual(ratio, 1.6, "gridlines should stay recessive behind the data")

    def test_studio_has_one_blue_and_graphite_actions(self):
        # Five blues meant "click this", "downforce data" and "Z axis" at once; Tailwind's blue-600 on
        # every primary button was the most template-looking part of the Studio. Actions are graphite now
        # and the only blues are the data blue and the Z axis.
        import re

        static = Path(__file__).resolve().parents[1] / "src/rapidfoam/web/static"
        css = (static / "css/style.css").read_text(encoding="utf-8")
        files = [static / "css/style.css", static / "index.html", *sorted((static / "js").glob("*.js"))]
        retired = {"2563eb", "1d4ed8", "60a5fa", "0284c7"}
        retired_rgb = re.compile(r"rgba?\(\s*(37,\s*99,\s*235|96,\s*165,\s*250|59,\s*130,\s*246)\s*,")
        for path in files:
            text = path.read_text(encoding="utf-8")
            found = {m.lower() for m in re.findall(r"(?:#|0x)([0-9a-fA-F]{6})\b", text)} & retired
            self.assertFalse(found, f"{path.name} still uses retired blues: {sorted(found)}")
            self.assertIsNone(retired_rgb.search(text), f"{path.name} still uses a retired blue rgba()")

        tokens = dict(re.findall(r"--([a-z-]+):\s*(#[0-9a-f]{6});", css))
        self.assertEqual(tokens["accent-info"], "#338ced")
        for name in ("accent-primary", "accent-primary-hover", "on-accent-primary"):
            r, g, b = (int(tokens[name][i:i + 2], 16) for i in (1, 3, 5))
            self.assertLessEqual(max(r, g, b) - min(r, g, b), 10, f"--{name} is tinted")
        for selector in (".btn-primary", ".filter-pill.active"):  # dark text on the light graphite fill
            rule = re.search(re.escape(selector) + r"\s*\{([^}]*)\}", css).group(1)
            self.assertIn("color: var(--on-accent-primary)", rule, selector)
        for selector in (".nav-tab.active", ".sub-tab.active"):  # selection marks are graphite, not focus blue
            rule = re.search(re.escape(selector) + r"\s*\{([^}]*)\}", css).group(1)
            self.assertIn("var(--accent-primary)", rule, selector)
            self.assertNotIn("--border-focus", rule, selector)

    def test_studio_fonts_are_consistent(self):
        # Chart axis titles fell back to Arial, the Case setup 3D labels used the system font, and an
        # inline uppercase label survived the "only Rapidamente FSAE is uppercase" clean-up.
        import re

        static = Path(__file__).resolve().parents[1] / "src/rapidfoam/web/static"
        css = (static / "css/style.css").read_text(encoding="utf-8")
        html = (static / "index.html").read_text(encoding="utf-8")
        scripts = {p.name: p.read_text(encoding="utf-8") for p in (static / "js").glob("*.js")}

        self.assertIn("Chart.defaults.font.family", scripts["charts.js"])
        chart_font = re.search(r"Chart\.defaults\.font\.family\s*=\s*([^;]+);", scripts["charts.js"])
        self.assertIn("Inter", chart_font.group(1))
        for name, src in scripts.items():  # canvas text: Inter, or JetBrains Mono for the axis gizmo
            for _, font in re.findall(r"""(?:ctx\.font|const font)\s*=\s*([`'"])(.*?)\1""", src):
                self.assertRegex(font, r"Inter|JetBrains Mono", f"{name}: canvas font {font!r}")

        uppercase = [m.start() for m in re.finditer(r"text-transform:\s*uppercase", css + html)]
        self.assertEqual(len(uppercase), 1, "only .brand-sub (Rapidamente FSAE) is uppercase")
        self.assertIn(".brand-sub", css[: uppercase[0]].rsplit("}", 1)[-1])
        self.assertNotRegex(html, r"font-family:\s*monospace", "use var(--font-mono)")

        # Type scale: seven sizes, 11 px minimum (10 px Inter was hard to read; 12.5 px was off-scale).
        sizes = {float(v) for v in re.findall(r"font-size:\s*([\d.]+)px", css + html)}
        self.assertLessEqual(sizes, {11.0, 12.0, 13.0, 14.0, 16.0, 20.0, 26.0})
        chart_sizes = {int(v) for v in re.findall(r"\bsize:\s*(\d+)\b", scripts["charts.js"])}
        self.assertGreaterEqual(min(chart_sizes), 11)
        # Bold only where it means something: 700 for the product name alone, weights Inter loads.
        self.assertEqual(len(re.findall(r"font-weight:\s*700", css)), 1)
        self.assertNotRegex(css, r"font-weight:\s*[1-3]00")
        # Two brand faces at most in the header: Space Grotesk for RapidFOAM, Inter for the rest.
        self.assertNotIn("Barlow", css + html)

    def test_studio_stylesheet_structure_is_intact(self):
        # A scripted colour edit once dropped every @media/@keyframes wrapper and the brace closing
        # :root, so the narrow-window rules applied at every width (hidden brand text, broken layout).
        import re

        css = (Path(__file__).resolve().parents[1] / "src/rapidfoam/web/static/css/style.css").read_text(
            encoding="utf-8")
        css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
        depth = 0
        for ch in css:
            depth += {"{": 1, "}": -1}.get(ch, 0)
            self.assertGreaterEqual(depth, 0)
        self.assertEqual(depth, 0)
        root = css[css.index(":root {"):]
        self.assertNotIn("{", root[len(":root {"):root.index("}")])
        self.assertGreaterEqual(len(re.findall(r"^@media \(max-width: \d+px\) \{", css, re.M)), 9)
        narrow = re.search(r"@media \(max-width: 640px\) \{(.*?)\n\}", css, re.S)
        self.assertIsNotNone(narrow)
        self.assertIn(".conn-control .conn-action { display: none; }", narrow.group(1))
        self.assertEqual(len(re.findall(r"^\.conn-control \.conn-action \{ display: none; \}", css, re.M)), 0)

    def test_preset_cost_figures_are_measured_or_marked_unmeasured(self):
        # The presets once claimed "~9-13M cells, ~1-2 hrs" for standard; DrivAer standard measured
        # 21.8 M cells and 14.9 h. Cost figures must come from recorded runs or say they have none.
        from rapidfoam.meshing.presets import FIDELITY_PRESETS

        for name, preset in FIDELITY_PRESETS.items():
            with self.subTest(preset=name):
                self.assertNotIn("n_cells_target", preset)
                for key in ("cell_estimate", "runtime_estimate"):
                    text = preset[key]
                    ok = text.endswith(" measured") or text == "not measured yet"
                    self.assertTrue(ok, f"{name}.{key} = {text!r}")
                    self.assertNotIn("~", text)


class SymmetryCutTest(unittest.TestCase):
    """The Telemetry 3D view drew the full Ahmed body with only the meshed half's two stilts."""

    def test_default_half_model_keeps_the_positive_side(self):
        from rapidfoam.core.caseconfig import symmetry_cut

        cfg = {"symmetry_plane": 0.0, "domain_faces": {"-x": "symmetry", "+x": "farField"}}
        self.assertEqual(symmetry_cut(cfg, 0), {"axis": "x", "coord": 0.0, "keep": 1})

    def test_symmetry_on_the_positive_face_keeps_the_negative_side(self):
        from rapidfoam.core.caseconfig import symmetry_cut

        cfg = {"centerline": -0.1, "domain_faces": {"-y": "farField", "+y": "symmetry"}}
        self.assertEqual(symmetry_cut(cfg, 1), {"axis": "y", "coord": -0.1, "keep": -1})

    def test_renamed_symmetry_patch_on_the_positive_face(self):
        # Regression: only a patch named "symmetry..." was recognised, so the wrong half was shown.
        from rapidfoam.core.caseconfig import symmetry_cut

        cfg = {"patches": {"symmetry": "midplane"}, "domain_faces": {"-x": "farField", "+x": "midplane"}}
        self.assertEqual(symmetry_cut(cfg, 0)["keep"], -1)

    def test_full_model_has_no_cut(self):
        from rapidfoam.core.caseconfig import symmetry_cut

        cfg = {"symmetry_plane": 0.0, "domain_faces": {"-x": "farField", "+x": "farField"}}
        self.assertIsNone(symmetry_cut(cfg, 0))
        self.assertIsNone(symmetry_cut({}, 0))


class BlockStopRuleTest(unittest.TestCase):
    """From-zero plan §6 (2026-12-15): the window rule never stopped bluff bodies whose
    lift keeps oscillating around a settled average (1 of 28 long earlier runs); the
    opt-in "blocks" rule judges the half range of block averages instead."""

    @staticmethod
    def oscillating(n, period=50, amp=0.10):
        import math as _m
        drag = [100.0 + 0.05 * _m.sin(i / 7.0) for i in range(n)]
        lift = [20.0 * (1 + amp * _m.sin(2 * _m.pi * i / period)) for i in range(n)]
        return drag, lift

    def test_settled_oscillation_stops_by_blocks_not_by_window(self):
        from rapidfoam.runtime.convergence_monitor import check_blocks
        from rapidfoam.runtime.convergence_monitor import check_convergence as kernel_check

        drag, lift = self.oscillating(600)
        self.assertFalse(kernel_check(drag, lift)[0])  # lift scatter ~7 % of the force
        ok, d_pct, f_pct, d_avg, f_avg = check_blocks(drag, lift, block=100, n_blocks=5, threshold=1.0)
        self.assertTrue(ok)
        self.assertLess(f_pct, 1.0)
        self.assertAlmostEqual(f_avg, 20.0, delta=0.2)

    def test_drift_and_short_history_do_not_stop(self):
        from rapidfoam.runtime.convergence_monitor import check_blocks

        drag = [100.0 + 0.02 * i for i in range(500)]  # 10 % drift over the span
        self.assertFalse(check_blocks(drag, [20.0] * 500, block=100, n_blocks=5, threshold=1.0)[0])
        self.assertFalse(check_blocks([100.0] * 499, [20.0] * 499, block=100, n_blocks=5, threshold=1.0)[0])
        self.assertTrue(check_blocks([100.0] * 500, [20.0] * 500, block=100, n_blocks=5, threshold=1.0)[0])
        with self.assertRaises(ValueError):
            check_blocks([1.0] * 10, [1.0] * 10, block=5, n_blocks=1)

    def test_config_reaches_the_case_script_and_validation(self):
        from rapidfoam.config import DEFAULT_CONFIG, effective_config

        self.assertEqual(DEFAULT_CONFIG["monitor"]["rule"], "window")
        cfg = effective_config({"case_name": "b", "stl_files": ["w.stl"],
                                "monitor": {"rule": "blocks", "block_iters": 50, "n_blocks": 4}})
        script = _convergence_monitor_script(cfg)
        self.assertIn('CFG_RULE = "blocks"', script)
        self.assertIn("CFG_BLOCK_ITERS = 50", script)
        self.assertIn("CFG_N_BLOCKS = 4", script)
        default_script = _convergence_monitor_script(effective_config({"case_name": "b", "stl_files": ["w.stl"]}))
        self.assertNotIn("CFG_RULE", default_script.split("# Generated", 1)[1].split("\n\n", 1)[0])
        namespace = {"__name__": "standalone_blocks_test"}
        exec(script, namespace)
        self.assertEqual(namespace["check_blocks"].__code__.co_code,
                         convergence_monitor.check_blocks.__code__.co_code)
        bad = effective_config({"case_name": "b", "stl_files": ["w.stl"],
                                "monitor": {"rule": "median", "block_iters": 0, "n_blocks": 1}})
        errors = validate(bad, Path("."))[0]
        self.assertIn('monitor.rule must be "window" or "blocks"', errors)
        self.assertIn("monitor.block_iters must be an integer >= 1", errors)
        self.assertIn("monitor.n_blocks must be an integer >= 2", errors)

    def test_post_run_checks_follow_the_case_rule(self):
        from rapidfoam.core.caseconfig import monitor_rule, monitor_settings

        cfg = {"monitor": {"rule": "blocks", "block_iters": 100, "n_blocks": 5, "threshold": 1.0}}
        self.assertEqual(monitor_settings(cfg), (500, 1.0))
        self.assertEqual(monitor_settings({"monitor": {"window": 300}}), (300, 0.5))
        drag, lift = self.oscillating(600)
        window, threshold = monitor_settings(cfg)
        self.assertTrue(check_convergence(drag, lift, window=window, threshold=threshold, **monitor_rule(cfg))[0])
        self.assertFalse(check_convergence(drag, lift, window=window, threshold=threshold)[0])


class MonitorStopIsAtomicTest(unittest.TestCase):
    """trigger_stop rewrote controlDict in place while the solver re-reads it (runTimeModifiable)."""

    def test_trigger_stop_replaces_control_dict_via_rename(self):
        import os

        from rapidfoam.runtime import convergence_monitor as kernel

        with tempfile.TemporaryDirectory() as tmp:
            system = Path(tmp) / "system"
            system.mkdir()
            control = system / "controlDict"
            original = "application simpleFoam;\nstopAt          endTime;\nendTime 2500;\n"
            control.write_text(original, encoding="utf-8")
            seen_at_rename = []
            real_replace = os.replace  # kernel.os is the os module: keep the unpatched function

            def replace(src, dst):
                # Until the rename the solver must still see the untouched file.
                seen_at_rename.append(control.read_text(encoding="utf-8"))
                real_replace(src, dst)

            with patch.object(kernel.os, "replace", side_effect=replace) as spy:
                kernel.trigger_stop(tmp)
            self.assertEqual(spy.call_count, 1)
            self.assertEqual(seen_at_rename, [original], "controlDict was written in place")
            text = control.read_text(encoding="utf-8")
            self.assertIn("stopAt          writeNow;", text)
            self.assertIn("endTime 2500;", text)
            self.assertEqual(sorted(p.name for p in system.iterdir()), ["controlDict"])


class GridStudyPresetFallbackTest(unittest.TestCase):
    """The grid-study fallback kept expansion_ratio 1.15 for standard after the preset moved to 1.1."""

    def test_fallback_matches_fidelity_presets(self):
        from rapidfoam.meshing.presets import FIDELITY_PRESETS
        from rapidfoam.postproc.gridstudy import _PRESET_FALLBACK

        self.assertEqual(set(_PRESET_FALLBACK), set(FIDELITY_PRESETS))
        for name, fallback in _PRESET_FALLBACK.items():
            for key, value in fallback.items():
                with self.subTest(preset=name, key=key):
                    self.assertEqual(value, FIDELITY_PRESETS[name][key])


class LocalCasesCacheTest(unittest.TestCase):
    """/api/cases merged cluster state into the cached per-case dicts, and a new case
    folder stayed invisible until the cache expired."""

    def setUp(self):
        try:
            from rapidfoam.web.routers import cases
        except ImportError:  # web extra not installed
            self.skipTest("fastapi not installed")
        self.cases = cases
        self.addCleanup(cases._invalidate_local_cases_cache)
        cases._invalidate_local_cases_cache()

    def test_callers_get_copies_of_cached_entries(self):
        import asyncio

        c = self.cases
        with patch.object(c, "_scan_local_cases", return_value={"a": {"status": "Meshed"}}):
            first = asyncio.run(c._cached_local_cases())
            first["a"]["status"] = "Solving"
            first["a"]["location"] = "Local & Cluster"
            second = asyncio.run(c._cached_local_cases())
        self.assertEqual(second["a"], {"status": "Meshed"})

    def test_new_case_folder_refreshes_cache(self):
        import asyncio
        import os

        c = self.cases
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "cases").mkdir()
            scans = {"n": 0}

            def scan():
                scans["n"] += 1
                return {"x": {}}

            with patch.object(c, "PROJECT_ROOT", root), patch.object(c, "_scan_local_cases", scan):
                asyncio.run(c._cached_local_cases())
                asyncio.run(c._cached_local_cases())
                self.assertEqual(scans["n"], 1)  # cached within the TTL
                (root / "cases" / "new_case").mkdir()
                stamp = (root / "cases").stat().st_mtime_ns
                os.utime(root / "cases", ns=(stamp + 10**9, stamp + 10**9))  # coarse-mtime filesystems
                asyncio.run(c._cached_local_cases())
            self.assertEqual(scans["n"], 2)


class LayerFieldFastPathTest(unittest.TestCase):
    """The cell values of nSurfaceLayers are jumped over, not decoded; checks stay exact."""

    @staticmethod
    def _binary_field(cell_blob: bytes, n_cells: int) -> bytes:
        import struct

        faces = struct.pack("<3d", 0.0, 1.0, 3.0)
        return (b"FoamFile\n{\n    format      binary;\n    object      nSurfaceLayers;\n}\n\n"
                b"internalField   nonuniform List<scalar> \n" + str(n_cells).encode() + b"\n("
                + cell_blob + b")\n;\n\nboundaryField\n{\n    body\n    {\n        type calculated;\n"
                b"        value nonuniform List<scalar> \n3\n(" + faces + b")\n;\n    }\n}\n")

    def test_cell_bytes_spelling_boundary_field_are_jumped_over(self):
        from rapidfoam.postproc.layerfields import parse_layer_field

        # Binary cell data can hold any bytes, here the keyword itself. The old parser decoded the
        # cells, rejected them, then searched for boundaryField from the start of the data.
        blob = b"boundaryField{ x"
        parsed = parse_layer_field(self._binary_field(blob, len(blob) // 8))
        self.assertEqual(parsed, {"body": {"values": [0.0, 1.0, 3.0]}})

    def test_value_check_rejects_non_finite_and_out_of_range(self):
        from rapidfoam.postproc.layerfields import _LAYER_BOUNDS, _valid

        nan, inf = float("nan"), float("inf")
        self.assertTrue(_valid([], _LAYER_BOUNDS))
        self.assertTrue(_valid([0.0, 3.0, 1000.0, -0.5], _LAYER_BOUNDS))
        for bad in ([nan, 1.0], [1.0, nan], [inf], [-inf, inf], [-1.0], [1000.5], [2.0, 1e300]):
            self.assertFalse(_valid(bad, _LAYER_BOUNDS), bad)
        # Values in range whose sum overflows still pass, through the per-value check.
        self.assertTrue(_valid([1e308, 1e308], (-1.0, 1e308)))

    def test_coverage_counts_follow_the_per_face_rules(self):
        from rapidfoam.postproc.layerfields import first_layer_coverage

        # 0.5 counts as layered (>= 0.5) but rounds to 0 in the histogram (round half to even).
        values = [0.5, 1.0, 0.0, 2.4, 2.6, 1.0]
        listed = b"\n".join(repr(v).encode() for v in values)
        field = (b"FoamFile\n{\n    format      ascii;\n}\n\ninternalField   uniform 0;\n\n"
                 b"boundaryField\n{\n    body\n    {\n        type calculated;\n"
                 b"        value nonuniform List<scalar> \n6\n(\n" + listed + b"\n)\n;\n    }\n}\n")
        summary = first_layer_coverage([field])
        self.assertEqual(summary["patches"]["body"], {
            "faces": 6, "layered": 5, "coverage": round(5 / 6, 4), "mean": 1.25,
            "histogram": {0: 2, 1: 2, 2: 1, 3: 1},
        })
        self.assertEqual(summary["body"]["histogram"], {0: 2, 1: 2, 2: 1, 3: 1})

    def test_many_patches_parse_in_linear_time(self):
        import time

        from rapidfoam.postproc.layerfields import parse_layer_field

        # Every patch and entry used to copy the rest of the file to look for "}": quadratic, over a
        # minute here. Linear parsing takes well under a second.
        n = 40000
        patches = b"".join(b"    p%d\n    {\n        type calculated;\n        value uniform %d;\n    }\n"
                           % (i, i % 3) for i in range(n))
        field = (b"FoamFile\n{\n    format      ascii;\n}\n\ninternalField   uniform 0;\n\n"
                 b"boundaryField\n{\n" + patches + b"}\n")
        start = time.perf_counter()
        parsed = parse_layer_field(field)
        elapsed = time.perf_counter() - start
        self.assertEqual(len(parsed), n)
        self.assertEqual(parsed["p4"], {"uniform": 1.0})
        self.assertLess(elapsed, 3.0)


class StlInfoFastPathTest(unittest.TestCase):
    """stl_info skips the edge/angle statistics but must give what the full analysis gives."""

    FACET = ("  facet normal 0 0 1\n    outer loop\n      vertex {} 0 0\n      vertex 0 {} 0\n"
             "      vertex 0 0 {}\n    endloop\n  endfacet\n")

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def _check_same(self, name: str, text: str, newline: str = "\n"):
        from rapidfoam.geometry.stl import stl_analyze

        path = self.tmp / name
        path.write_bytes(text.replace("\n", newline).encode("utf-8"))
        self.assertEqual(stl_info(path), stl_analyze(path)[:3])
        return stl_info(path)

    def test_awkward_files_match_the_full_analysis(self):
        good = self.FACET.format(1, 2, 3) + self.FACET.format(-4, 5.5, 6e-1)
        incomplete = "  facet normal 0 0 1\n    outer loop\n      vertex 9 9 9\n      vertex 8 8 8\n  endfacet\n"
        bad_number = "  facet normal 0 0 1\n    outer loop\n      vertex 1 2 x\n      vertex 7 7 7\n"
        cases = {
            "plain.stl": "solid body\n" + good + "endsolid body\n",
            "unnamed.stl": "solid\n" + good + "endsolid\n",
            "tabs.stl": "solid\tbody  \n" + good.replace("      vertex", "\t\tvertex\t") + "endsolid body\n",
            "multi.stl": "solid a\n" + good + "endsolid a\nsolid b\n" + self.FACET.format(10, 0, 0) + "endsolid b\n",
            # Vertices of an unfinished facet still widen the box but never count as a triangle.
            "incomplete.stl": "solid body\n" + incomplete + good + "endsolid body\n",
            "bad_number.stl": "solid body\n" + bad_number + good + "endsolid body\n",
        }
        for name, text in cases.items():
            with self.subTest(name):
                self._check_same(name, text)
        self.assertEqual(self._check_same("crlf.stl", cases["plain.stl"], "\r\n"),
                         ("body", 2, ((-4.0, 0.0, 0.0), (1.0, 5.5, 3.0))))
        self.assertEqual(stl_info(self.tmp / "unnamed.stl")[0], "unnamed")
        self.assertEqual(stl_info(self.tmp / "incomplete.stl")[1], 2)
        self.assertEqual(stl_info(self.tmp / "incomplete.stl")[2][1], (9.0, 9.0, 9.0))

    def test_rejects_what_the_full_analysis_rejects(self):
        import struct

        from rapidfoam.geometry.stl import stl_analyze

        (self.tmp / "empty.stl").write_text("solid body\nendsolid body\n")
        (self.tmp / "junk.stl").write_text("hello\n")
        (self.tmp / "binary_empty.stl").write_bytes(b"\0" * 80 + struct.pack("<I", 0))
        for name, error in (("empty.stl", ValueError), ("junk.stl", ValueError), ("binary_empty.stl", ValueError),
                            ("missing.stl", FileNotFoundError)):
            with self.subTest(name):
                with self.assertRaises(error):
                    stl_analyze(self.tmp / name)
                with self.assertRaises(error):
                    stl_info(self.tmp / name)
        # Binary STL is accepted since stage 1 of binary support (2026-12-15): both readers agree on it.
        (self.tmp / "binary.stl").write_bytes(b"\0" * 80 + struct.pack("<I", 1) + b"\0" * 50)
        self.assertEqual(stl_info(self.tmp / "binary.stl"), stl_analyze(self.tmp / "binary.stl")[:3])


class PreviewKnownBoundsTest(unittest.TestCase):
    """A display preview built from known bounds reads the STL once and is byte-identical."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.src = self.tmp / "car.stl"
        tris = [((0.0, 1.0, 0.0), (i * 0.01, 0.0, 0.0), ((i + 1) * 0.01, 0.0, 0.0), (i * 0.01, 0.0, 0.3))
                for i in range(200)]
        write_stl(self.src, "car", tris)

    def test_known_bounds_skip_the_first_pass(self):
        from rapidfoam.geometry import preview

        plain = preview.write_preview_stl(self.src, self.tmp / "a.stl", cells_across=50)
        with patch.object(preview, "_bounds", side_effect=AssertionError("read the file twice")):
            known = preview.write_preview_stl(self.src, self.tmp / "b.stl", cells_across=50,
                                              bounds=stl_info(self.src)[2])
        self.assertEqual(known, plain)
        self.assertEqual((self.tmp / "b.stl").read_bytes(), (self.tmp / "a.stl").read_bytes())

    def test_studio_passes_the_cached_library_bounds(self):
        import struct

        from rapidfoam.geometry import preview
        from rapidfoam.web.routers import stl as stl_router

        binary = self.tmp / "binary.stl"
        with open(binary, "wb") as f:
            f.write(b"\0" * 80 + struct.pack("<I", 1))
            f.write(struct.pack("<12f2x", 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1, 0))
        with patch.object(stl_router, "_PREVIEW_DIR", self.tmp / "previews"), \
                patch.object(stl_router, "write_preview_stl", side_effect=preview.write_preview_stl) as spy:
            _, info = stl_router._display_preview(self.src)
            self.assertEqual(spy.call_args.kwargs["bounds"], stl_info(self.src)[2])
            self.assertEqual(info["triangles_in"], 200)
            # A binary STL now has stl_info too, so its cached bounds are passed as well.
            _, info = stl_router._display_preview(binary)
            self.assertEqual(spy.call_args.kwargs["bounds"], stl_info(binary)[2])
            self.assertEqual(info["bounds"], {"min": [0.0, 0.0, 0.0], "max": [1.0, 1.0, 0.0]})


class FoamRegexEscapeTest(unittest.TestCase):
    """A hyphen in an STL name became "\\-" in 0/ patch keys (Python re.escape); OpenFOAM's
    ECMAScript regex rejects that escape and decomposePar failed before meshing (Aegis case)."""

    def test_hyphen_is_left_alone(self):
        from rapidfoam.casegen.fields import _wing_regex

        self.assertEqual(_wing_regex(["AEGIS-ONE_back_only"]), "AEGIS-ONE_back_only")
        self.assertEqual(_wing_regex(["front-wing", "rear_wing"]), "(front-wing|rear_wing)")

    def test_only_regex_syntax_characters_are_escaped(self):
        import re

        from rapidfoam.casegen.fields import _wing_regex

        name = "a.b+c(d)[e]{f}^g$h|i?j*k\\l-m_n"
        escaped = _wing_regex([name])
        # Every escape is an ECMAScript identity escape of a syntax character.
        self.assertTrue(all(c in "\\^$.|?*+()[]{}" for c in re.findall(r"\\(.)", escaped)))
        self.assertIsNotNone(re.fullmatch(escaped, name))
        self.assertIsNone(re.fullmatch(escaped, name.replace(".", "x")))



class LocationInMeshOffCellFacesTest(unittest.TestCase):
    """snappyHexMesh aborted on Ahmed cases (search_fast_r1 c01): the probe at 95 % of
    the z extent sat exactly on a cell face (0.95 * 240 = 228 cells)."""

    BOX = {"min": [0.0, 0.0, -6.264], "max": [0.778, 1.352, 4.176]}

    def test_a_probe_on_a_face_moves_half_a_cell_and_others_stay(self):
        from rapidfoam.meshing.writers.snappy import _off_cell_faces

        loc = [0.7391, 1.2844, 3.654]
        moved = _off_cell_faces(loc, self.BOX, {"block_cells": [18, 31, 240]})
        self.assertEqual(moved[:2], loc[:2])  # 17.1 and 29.45 cells: not on a face
        dz = 10.44 / 240
        self.assertAlmostEqual(moved[2], -6.264 + 227.5 * dz)  # toward the centre, half a cell
        frac = (moved[2] + 6.264) / dz
        self.assertAlmostEqual(frac - int(frac), 0.5)

    def test_graded_or_unknown_blocks_are_left_alone(self):
        from rapidfoam.meshing.writers.snappy import _off_cell_faces

        loc = [0.7391, 1.2844, 3.654]
        self.assertEqual(_off_cell_faces(loc, self.BOX, {}), loc)
        self.assertEqual(_off_cell_faces(loc, self.BOX, {"block_cells": [18, 31, 240], "grading": [1, 1, 2]}), loc)


class InvalidCellGuardTest(unittest.TestCase):
    """Windsor standard (job 337300): the layer pass left 62 negative-volume cells,
    checkMesh exited 0, and simpleFoam started and crashed on its first pressure solve.
    The run scripts now stop between checkMesh and the solve (shell behaviour is
    tested in test_shell_scripts on Linux)."""

    def _scripts(self, mesh_check=None):
        import copy

        from rapidfoam.config import DEFAULT_CONFIG
        cfg = copy.deepcopy(DEFAULT_CONFIG)
        if mesh_check is not None:
            cfg["mesh_check"] = mesh_check
        with tempfile.TemporaryDirectory() as tmp:
            write_scripts(cfg, Path(tmp))
            return {name: (Path(tmp) / name).read_text(encoding="utf-8")
                    for name in ("Allrun", "Allrun.parallel", "run.sh")}

    def test_guard_sits_between_checkmesh_and_the_solve(self):
        for name, text in self._scripts().items():
            with self.subTest(script=name):
                guard = text.index('grep -qs "Zero or negative cell volume" log.checkMesh')
                self.assertLess(text.index("checkMesh -allGeometry"), guard)
                self.assertLess(guard, text.index("potentialFoam"))
                self.assertLess(guard, text.index("simpleFoam"))

    def test_guard_can_be_turned_off(self):
        for name, text in self._scripts({"stop_on_invalid_cells": False}).items():
            with self.subTest(script=name):
                self.assertNotIn("Zero or negative cell volume", text)

    def test_option_is_validated(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_stl(root / "stl" / "body.stl", "body", [((0, 0, 1), (0, 0, 0), (1, 0, 0), (0, 1, 3))])

            def errors(section):
                path = root / "config.json"
                path.write_text(json.dumps({"case_name": "guard_case", "stl_files": ["body.stl"],
                                            "mesh_check": section}))
                return validate(load_config(path), root)[0]

            self.assertFalse(errors({"stop_on_invalid_cells": False}))
            bad = errors({"stop_on_invalid_cells": "no"})
            self.assertTrue(any("mesh_check.stop_on_invalid_cells" in e for e in bad))


class TruncatedCheckMeshTest(unittest.TestCase):
    """A checkMesh log cut off before "End" must not be rated a passed check.

    Regression: a serial checkMesh on a 32.5 M-cell mesh was OOM-killed after the
    "solution (non-empty) directions" lines; evaluate_case still read the header cell
    count and reported verdict "good" with no fatal issues.
    """

    HEADER = (
        "Create time\n\n"
        "Create mesh for time = 0\n\n"
        "Time = 0\n\n"
        "Mesh stats\n"
        "    points:           34012345\n"
        "    faces:            99876543\n"
        "    internal faces:   98765432\n"
        "    cells:            32500000\n"
        "    faces per cell:   6.1\n"
        "    boundary patches: 7\n"
        "    point zones:      0\n"
        "    face zones:       0\n"
        "    cell zones:       0\n\n"
        "Checking topology...\n"
        "    Boundary definition OK.\n"
        "    Cell to face addressing OK.\n"
        "    Point usage OK.\n"
        "    Upper triangular ordering OK.\n"
        "    Face vertices OK.\n"
        "    Number of regions: 1 (OK).\n\n"
        "Checking geometry...\n"
        "    Overall domain bounding box (-10 0 -30) (10 10 10)\n"
        "    Mesh has 3 geometric (non-empty/wedge) directions (1 1 1)\n"
        "    Mesh has 3 solution (non-empty) directions (1 1 1)\n"
    )
    TAIL = (
        "    Max aspect ratio = 19.8 OK.\n"
        "    Min volume = 1.2e-11. Max volume = 1e-04.  Total volume = 10.  Cell volumes OK.\n"
        "    Mesh non-orthogonality Max: 50.0 average: 6.1\n"
        "    Non-orthogonality check OK.\n"
        "    Max skewness = 1.97 OK.\n\n"
        "Mesh OK.\n\n"
        "End\n\n"
    )

    def _evaluate(self, text: str) -> dict:
        from rapidfoam.postproc.summary import evaluate_case

        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "log.checkMesh").write_text(text, encoding="utf-8")
            return evaluate_case(tmp)["mesh"]

    def test_truncated_log_is_incomplete_not_good(self):
        mesh = self._evaluate(self.HEADER)
        self.assertTrue(mesh["available"])
        self.assertEqual(mesh["stats"]["cells"], 32500000)
        self.assertFalse(mesh["stats"]["complete"])
        self.assertTrue(mesh["check_incomplete"])
        self.assertEqual(mesh["verdict"], "unknown")
        self.assertFalse(mesh["ok"])
        self.assertFalse(mesh["solver_usable"])
        self.assertTrue(any("checkMesh incomplete" in f for f in mesh["fatal_issues"]))
        self.assertTrue(any("did not finish" in i for i in mesh["issues"]))

    def test_complete_serial_log_is_rated(self):
        mesh = self._evaluate(self.HEADER + self.TAIL)
        self.assertTrue(mesh["stats"]["complete"])
        self.assertFalse(mesh["check_incomplete"])
        self.assertEqual(mesh["verdict"], "good")
        self.assertEqual(mesh["fatal_issues"], [])

    def test_complete_parallel_log_ends_after_end_line(self):
        # A parallel checkMesh prints "Finalising parallel run" after "End".
        mesh = self._evaluate(self.HEADER + self.TAIL + "Finalising parallel run\n")
        self.assertTrue(mesh["stats"]["complete"])
        self.assertFalse(mesh["check_incomplete"])
        self.assertEqual(mesh["verdict"], "good")
        self.assertEqual(mesh["fatal_issues"], [])

    def test_truncated_log_keeps_a_hard_failure_it_already_shows(self):
        from rapidfoam.postproc.checkmesh import check_mesh_quality, parse_checkmesh

        text = (
            "    cells: 10\n"
            "Checking patch topology for multiply connected surfaces...\n"
            "                   Patch    Faces   Points  Surface topology  Bounding box\n"
            "                    wing     9000     9100  ok (non-closed singly connected) (-1 -1 0.1) (1 1 0.3)\n"
        )
        result = check_mesh_quality(parse_checkmesh(text))
        self.assertTrue(result["check_incomplete"])
        self.assertEqual(result["verdict"], "bad")



class AuditFixRegressionTest(unittest.TestCase):
    """Bugs confirmed by the 2026-12 hard-coded values audit."""

    def test_fine_preset_mesh_not_failed_by_fixed_checkmesh_limits(self):
        # Regression: check_mesh_quality hard-coded aspect ratio <= 100 and
        # determinant >= 0.001, so a two-pass `fine` mesh (layering gate
        # minDeterminant 1e-6, aspect-ratio caution band 1000) was never ok.
        from rapidfoam.core.caseconfig import mesh_targets, verdict_bands
        from rapidfoam.postproc.checkmesh import check_mesh_quality, gate_limits

        cfg = {
            "layers": {"two_pass": True},
            "mesh_quality": {
                "maxNonOrtho": 60, "maxInternalSkewness": 3.5,
                "minDeterminant": 0.001, "minFaceWeight": 0.05, "minVolRatio": 0.01,
                "layering_relaxed": {"maxNonOrtho": 65, "maxInternalSkewness": 5, "minDeterminant": 1e-6},
                "verdict_bands": {"max_aspect_ratio": {"good": 500.0, "caution": 1000.0}},
            },
        }
        stats = {"cells": 1000, "max_aspect_ratio": 400.0, "min_determinant": 1e-4,
                 "min_interp_weight": 0.2, "min_volume_ratio": 0.1, "max_non_ortho": 50.0,
                 "max_skewness": 2.0, "min_volume": 1e-12}
        fine = check_mesh_quality(stats, **gate_limits(mesh_targets(cfg)), bands=verdict_bands(cfg))
        self.assertFalse([i for i in fine["issues"] if "violates" in i], fine["issues"])

        # Without the case's gate and bands the defaults still flag both.
        default = check_mesh_quality(stats)
        violations = " ".join(default["issues"])
        self.assertIn("Max aspect ratio", violations)
        self.assertIn("Min cell determinant", violations)

    def test_crease_percentile_accepts_the_preset_value(self):
        # Regression: validation allowed [0, 50] while every preset uses 99.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_stl(root / "stl" / "body.stl", "body", [((0, 0, 1), (0, 0, 0), (1, 0, 0), (0, 1, 3))])

            def errors(value):
                path = root / "config.json"
                path.write_text(json.dumps({"case_name": "crease_case", "stl_files": ["body.stl"],
                                            "mesh_params": {"crease_percentile": value}}))
                return [e for e in validate(load_config(path), root)[0] if "crease_percentile" in e]

            self.assertEqual(errors(99.0), [])
            self.assertTrue(errors(101.0))
            self.assertTrue(errors(-1.0))

    def test_surface_gate_uses_max_illegal_triangles(self):
        # Regression: the enforce gate failed on any illegal triangle.
        import copy

        from rapidfoam.config import DEFAULT_CONFIG
        cfg = copy.deepcopy(DEFAULT_CONFIG)
        cfg["surface_check"].update({"enforce": True, "max_illegal_triangles": 7})
        with tempfile.TemporaryDirectory() as tmp:
            write_scripts(cfg, Path(tmp))
            for name in ("Allrun", "Allrun.parallel", "run.sh"):
                with self.subTest(script=name):
                    text = (Path(tmp) / name).read_text(encoding="utf-8")
                    self.assertIn("awk -v max=7 '{ total += $3 }", text)
                    self.assertNotIn("[1-9][0-9]* illegal triangles", text)


    def test_surfacecheck_reader_counts_every_surface(self):
        # Regression: parse_surfacecheck read only the first match in a
        # multi-surface log.surfaceCheck, so later surfaces' illegal triangles,
        # inconsistent normals and triangle counts were dropped.
        from rapidfoam.postproc.surfacecheck import check_surface, parse_surfacecheck

        def block(name, triangles, illegal, zones, parts=1):
            illegal_line = (f"Surface has {illegal} illegal triangles." if illegal
                            else "Surface has no illegal triangles.")
            return "\n".join([
                f"surfaceCheck: constant/triSurface/{name}.stl",
                f"Triangles    : {triangles}",
                illegal_line,
                "Surface is closed. All edges connected to two faces.",
                f"Number of unconnected parts : {parts}",
                f"Number of zones (connected area with consistent normal) : {zones}",
                "End",
            ]) + "\n"

        log = block("body", 1000, 2, 1) + block("wing", 500, 5, 3) + block("wheel", 200, 0, 1)
        stats = parse_surfacecheck(log)
        self.assertEqual(stats["triangles"], 1700)
        self.assertEqual(stats["illegal_triangles"], 7)
        self.assertEqual(stats["unconnected_parts"], 1)  # worst single surface, not a sum
        self.assertFalse(stats["consistent_normals"])
        self.assertTrue(stats["closed"])
        report = check_surface(stats, max_illegal_triangles=5)
        self.assertFalse(report["ok"])
        self.assertIn("7 illegal", " ".join(report["issues"]))

        # One open surface makes the whole set open.
        open_log = block("body", 10, 0, 1) + "\n".join([
            "surfaceCheck: constant/triSurface/wing.stl",
            "Surface is not closed since not all edges connected to two faces:",
            "    connected to one face : 12",
        ]) + "\n"
        self.assertFalse(parse_surfacecheck(open_log)["closed"])
        self.assertEqual(parse_surfacecheck(open_log)["single_edges"], 12)


class MonitorSettingsRegressionTest(unittest.TestCase):
    """Readers must use the case's monitor window/threshold, not the 200 / 0.5 % defaults."""

    def _case(self, root, monitor, drag_rows, coeff_rows=None):
        case = root / "case"
        forces = case / "postProcessing" / "forces" / "0"
        forces.mkdir(parents=True)
        (forces / "force.dat").write_text("# Time total(fx fy fz)\n" + "".join(drag_rows), encoding="utf-8")
        if coeff_rows is not None:
            coeffs = case / "postProcessing" / "forceCoeffs" / "0"
            coeffs.mkdir(parents=True)
            (coeffs / "coefficient.dat").write_text("# Time Cd Cl\n" + "".join(coeff_rows), encoding="utf-8")
        (case / "case_config.json").write_text(json.dumps({
            "outputs": {"drag_axis": "-z", "downforce_axis": "-y"},
            "domain_faces": {"-x": "farField", "+x": "farField", "-y": "ground",
                             "+y": "farField", "+z": "inlet", "-z": "outlet"},
            "monitor": monitor,
        }), encoding="utf-8")
        return case

    def test_evaluate_case_averages_coefficients_over_the_monitor_window(self):
        # Regression: Cd/Cl were averaged over a fixed 200 iterations while the
        # forces used monitor.window, so the two disagreed for any other window.
        from rapidfoam.postproc.summary import evaluate_case

        with tempfile.TemporaryDirectory() as tmp:
            drag_rows = [force_row(i, 50) for i in range(1, 51)]
            coeff_rows = [f"{i} {1.0 if i <= 40 else 2.0} 3.0\n" for i in range(1, 51)]
            case = self._case(Path(tmp), {"window": 10}, drag_rows, coeff_rows)
            result = evaluate_case(case)
        self.assertAlmostEqual(result["forces"]["cd"], 2.0)
        self.assertAlmostEqual(result["forces"]["cl"], 3.0)

    def test_forces_check_uses_the_monitor_threshold(self):
        # Regression: `read_forces.py --check` judged with the fixed 0.5 % threshold.
        from rapidfoam.cli import forces_main

        drag_rows = [force_row(i, 50 + (i % 2) * 0.5) for i in range(1, 41)]

        def exit_code(monitor):
            with tempfile.TemporaryDirectory() as tmp:
                case = self._case(Path(tmp), monitor, drag_rows)
                with patch.object(sys, "argv", ["read_forces.py", str(case), "--check"]), \
                        contextlib.redirect_stdout(io.StringIO()), \
                        self.assertRaises(SystemExit) as stop:
                    forces_main()
                return stop.exception.code

        self.assertEqual(exit_code({"window": 30, "threshold": 2.0}), 0)
        self.assertEqual(exit_code({"window": 30, "threshold": 0.1}), 1)


class LauncherDependencyCheckTest(unittest.TestCase):
    def test_launchers_check_every_web_extra(self):
        # Regression: run_app checked fastapi/uvicorn/paramiko but not
        # python-multipart, so a fresh install passed the check and then the
        # Studio failed at startup (FastAPI needs it for the upload routes).
        root = Path(__file__).resolve().parents[1]
        for name in ("run_app.bat", "run_app.sh"):
            with self.subTest(launcher=name):
                text = (root / name).read_text(encoding="utf-8")
                check = next(line for line in text.splitlines() if "import fastapi" in line)
                for module in ("uvicorn", "paramiko", "multipart", "numpy"):
                    self.assertIn(module, check)

    def test_no_path_write_text_newline_keyword(self):
        # Regression: cfmesh_twin.py called Path.write_text(..., newline="\n"), which is
        # Python 3.10+. The project supports 3.9, and CI only reached the call once a
        # test ran prepare_control without manifold3d (the twin tests skip without it).
        root = Path(__file__).resolve().parents[1]
        offenders = []
        for folder in ("src", "benchmarks"):
            for path in sorted((root / folder).rglob("*.py")):
                tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
                for node in ast.walk(tree):
                    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                            and node.func.attr in ("write_text", "read_text")
                            and any(k.arg == "newline" for k in node.keywords)):
                        offenders.append(f"{path.relative_to(root).as_posix()}:{node.lineno}")
        self.assertEqual(offenders, [], "Path.write_text/read_text(newline=...) needs Python 3.10+")

    def test_twin_write_lf_writes_lf_line_ends(self):
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        from benchmarks.cfmesh.cfmesh_twin import write_lf

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "run.sh"
            write_lf(path, "a\nb\n")
            self.assertEqual(path.read_bytes(), b"a\nb\n")


if __name__ == "__main__":
    unittest.main()


class NodeFitBannerSpacingTest(unittest.TestCase):
    """Regression (2026-12-15): the Cluster tab's "This case asks for ..." banner had 10 px of
    space above it and 4 px below, so it sat closer to the table than to the heading."""

    def test_banner_margin_is_even_above_and_below(self):
        import re

        css = (Path(__file__).resolve().parents[1] / "src" / "rapidfoam" / "web" / "static" / "css"
               / "style.css").read_text(encoding="utf-8")
        block = re.search(r"\.node-fit\s*\{([^}]*)\}", css).group(1)
        values = re.search(r"margin:\s*([^;]+);", block).group(1).split()
        top, bottom = values[0], values[2] if len(values) > 2 else values[0]
        self.assertEqual(top, bottom)



class GenerationSkipsFullAnalysisTest(unittest.TestCase):
    """Generation ran the full STL analysis (edge lengths and crease angles) on every STL for every case,
    although only mesh_params.auto_size / auto_feature_angle read it: about 27 s for the 650 MB DrivAer
    body against 4.9 s for its bounds. It now reads only the bounds without them, for an identical case."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        from tests.test_binary_stl import BODY, WING, _box, write_binary_stl

        stl = self.root / "stl"
        write_stl(stl / "body.stl", "body", BODY)
        write_stl(stl / "wing.stl", "wing", WING)
        write_binary_stl(stl / "wheel.stl", _box((0.25, 0.0, 0.5), (0.375, 0.25, 0.75)))  # binary input too

    def generate(self, name, extra, force_full=False):
        from rapidfoam.casegen.builder import build_case_from_dict
        from rapidfoam.meshing import plan

        raw = {"case_name": name, "stl_files": ["body.stl", "wing.stl", "wheel.stl"], "fidelity": "fast",
               "flow": {"velocity": 20.0, "direction": "-z", "ground_mode": "moving"}, **extra}
        with contextlib.ExitStack() as stack:
            if force_full:
                stack.enter_context(patch.object(plan, "needs_stl_statistics", return_value=True))
            return build_case_from_dict(raw, self.root, reporter=lambda _: None)

    def test_cases_are_identical_with_and_without_the_full_analysis(self):
        variants = {
            "plain": {},
            "blockage": {"domain": {"blockage": 0.005}},
            "ground_gap_and_wheels": {"mesh_params": {"ground_gap": {"enabled": True, "parts": ["body"]}},
                                      "wheels": {"parts": ["wheel"]}},
            "core_grading": {"mesh_params": {"grading": "core"}},
        }
        for name, extra in variants.items():
            with self.subTest(name):
                fast = self.generate(f"{name}_fast", extra)
                full = self.generate(f"{name}_full", extra, force_full=True)
                files = sorted(p.relative_to(fast) for p in fast.rglob("*") if p.is_file())
                self.assertEqual(files, sorted(p.relative_to(full) for p in full.rglob("*") if p.is_file()))
                for rel in files:
                    a = (fast / rel).read_bytes().replace(f"{name}_fast".encode(), b"CASE")
                    b = (full / rel).read_bytes().replace(f"{name}_full".encode(), b"CASE")
                    self.assertEqual(a, b, str(rel))

    def test_full_analysis_runs_only_for_the_options_that_read_it(self):
        import rapidfoam.geometry.stl as stl_mod

        for extra, want in (({}, 0),
                            ({"mesh_params": {"auto_size": True}}, 3),
                            ({"mesh_params": {"auto_feature_angle": True}}, 3),
                            ({"overrides": {"mesh_params": {"auto_size": True}}}, 3)):
            with self.subTest(extra=extra):
                with patch.object(stl_mod, "stl_analyze_full", wraps=stl_mod.stl_analyze_full) as spy:
                    self.generate("c", extra)
                self.assertEqual(spy.call_count, want)
