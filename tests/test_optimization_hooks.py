"""Tests for optimization-ready RapidFOAM hooks and multi-element wing controls.

Covers:
  1. mesh_regions folded into build_mesh_plan before resolve_layers so finest
     layered surface controls y+ clamping (while n_layers=0 surfaces are ignored).
  2. gap_level / gap_mode on mesh_regions and extra_refinement_regions.
  3. Configurable near/far wake-box lengths and factors (without full-car floor).
  4. Convergence monitor outcome sentinel (monitor_status.json) for both
     convergence and divergence, plus configurable monitor thresholds.
  5. build_case / build_case_from_dict with in-memory config, explicit stl_paths,
     and custom case_dir.
  6. Unified rapidfoam.postproc.evaluate_case() + rapidfoam-forces --json.
  7. snap.multiRegionFeatureSnap validation and emission.
"""

from __future__ import annotations

import contextlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from rapidfoam.casegen.builder import CaseGenerationError, build_case, build_case_from_dict
from rapidfoam.config import effective_config, validate
from rapidfoam.geometry.stl import write_stl
from rapidfoam.postproc.summary import evaluate_case, read_monitor_status
from rapidfoam.runtime import convergence_monitor as mon


def _tri(x0=0.0, y0=0.0, z0=0.0, dx=0.5, dy=0.2, dz=0.6):
    return [
        ((0, 0, 1), (x0, y0, z0), (x0 + dx, y0, z0), (x0, y0 + dy, z0 + dz)),
    ]


class OptimizationHooksTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    # ---- 1. mesh_regions before resolve_layers ----

    def test_mesh_regions_refinement_clamps_layers_and_ignores_zero_layer_parts(self):
        ext_dir = self.root / "external_stls"
        main_stl = ext_dir / "mainplane.stl"
        flap_stl = ext_dir / "flap1.stl"
        bracket_stl = ext_dir / "bracket.stl"
        write_stl(main_stl, "mainplane", _tri(0, 0.5, 0, 0.5, 0.2, 0.6))
        write_stl(flap_stl, "flap1", _tri(0, 0.6, -0.3, 0.5, 0.2, 0.2))
        write_stl(bracket_stl, "bracket", _tri(0, 0.5, -0.1, 0.05, 0.05, 0.05))

        raw = {
            "case_name": "wing_layers",
            "fidelity": "standard",
            "flow": {"velocity": 20.0, "direction": "-z", "ground": False},
            "outputs": {"drag_axis": "-z", "downforce_axis": "-y"},
            "mesh_params": {
                "base_cell_size": 0.16,
                "surface_level": [3, 4],
            },
            "layers": {"y_plus_target": 100.0},
            "mesh_regions": {
                "flap1": {"surface_level": [5, 6], "edge_level": 7, "n_layers": 6},
                "bracket": {"surface_level": [7, 8], "n_layers": 0},
            },
        }
        case_dir = build_case_from_dict(
            raw,
            self.root,
            stl_paths={"mainplane": main_stl, "flap1": flap_stl, "bracket": bracket_stl},
            reporter=lambda _: None,
        )
        self.assertIsNotNone(case_dir)
        cfg = json.loads((case_dir / "case_config.json").read_text(encoding="utf-8"))
        resolved = cfg["layers"]["_resolved"]
        # Bracket has n_layers=0 so level 8 is ignored; flap1 (level 6) governs clamp.
        self.assertEqual(resolved["clamp_level"], 6)
        expected_cell = 0.16 / (2 ** 6)
        self.assertAlmostEqual(resolved["clamp_cell_m"], expected_cell, places=9)
        self.assertLessEqual(
            cfg["layers"]["first_layer_thickness"],
            cfg["layers"]["maxFaceThicknessRatio"] * expected_cell + 1e-12,
        )

    # ---- 2. gapLevel + extra_refinement_regions ----

    def test_gap_level_and_extra_refinement_regions_emitted_in_snappy(self):
        main_stl = self.root / "stl" / "mainplane.stl"
        flap_stl = self.root / "stl" / "flap1.stl"
        write_stl(main_stl, "mainplane", _tri())
        write_stl(flap_stl, "flap1", _tri(0, 0.15, -0.3, 0.5, 0.15, 0.2))

        raw = {
            "case_name": "wing_gap",
            "stl_files": ["mainplane.stl", "flap1.stl"],
            "fidelity": "fast",
            "flow": {"velocity": 20.0, "direction": "-z", "ground": False},
            "outputs": {"drag_axis": "-z", "downforce_axis": "-y"},
            "snap": {"multiRegionFeatureSnap": True},
            "mesh_params": {
                "extra_refinement_regions": [
                    {
                        "name": "slotBox",
                        "min": [0.0, -0.05, -0.4],
                        "max": [0.55, 0.35, 0.1],
                        "level": 4,
                        "gap_level": [4, 3, 6],
                        "gap_mode": "outside",
                    }
                ]
            },
            "mesh_regions": {
                "flap1": {
                    "surface_level": [4, 5],
                    "gap_level": [4, 4, 6],
                    "gap_mode": "mixed",
                }
            },
        }
        cfg_eff = effective_config(raw)
        errors, warnings = validate(cfg_eff, self.root)
        self.assertEqual(errors, [])
        self.assertFalse(any("multiRegionFeatureSnap" in w for w in warnings))

        case_dir = build_case_from_dict(raw, self.root, reporter=lambda _: None)
        snappy = (case_dir / "system" / "snappyHexMeshDict").read_text(encoding="utf-8")
        # Keeps automatic wake boxes AND adds slotBox
        self.assertIn("nearWakeBox", snappy)
        self.assertIn("farWakeBox", snappy)
        self.assertIn("slotBox { type searchableBox; min (0.0 -0.05 -0.4); max (0.55 0.35 0.1); }", snappy)
        self.assertIn("slotBox { mode inside; levels ((1e15 4)); gapLevel (4 3 6); gapMode outside; }", snappy)
        self.assertIn("flap1 { level (4 5); gapLevel (4 4 6); gapMode mixed; patchInfo { type wall; } }", snappy)
        self.assertIn("multiRegionFeatureSnap true;", snappy)

    def test_gap_level_and_extra_regions_validation_errors(self):
        write_stl(self.root / "stl" / "wing.stl", "wing", _tri())
        raw = {
            "case_name": "bad_gap",
            "stl_files": ["wing.stl"],
            "flow": {"velocity": 20.0, "direction": "-z", "ground": False},
            "outputs": {"drag_axis": "-z", "downforce_axis": "-y"},
            "mesh_regions": {
                "wing": {"gap_level": [0, 5, 3], "gap_mode": "bogus"},
            },
            "mesh_params": {
                "near_wake_length": -1.0,
                "extra_refinement_regions": [
                    {"name": "bad box", "min": [1, 0, 0], "max": [0, 1, 1], "level": -1},
                ],
            },
        }
        errors, _ = validate(effective_config(raw), self.root)
        joined = "\n".join(errors)
        self.assertIn("gap_level", joined)
        self.assertIn("gap_mode", joined)
        self.assertIn("near_wake_length", joined)
        self.assertIn("extra_refinement_regions[0]", joined)

    # ---- 3. Wake box length overrides (no 2m/4m floor) ----

    def test_wake_box_length_and_factor_overrides(self):
        write_stl(self.root / "stl" / "wing.stl", "wing", _tri(0, 0, 0, 0.5, 0.2, 0.6))
        raw = {
            "case_name": "short_wake",
            "stl_files": ["wing.stl"],
            "fidelity": "fast",
            "flow": {"velocity": 20.0, "direction": "-z", "ground": False},
            "outputs": {"drag_axis": "-z", "downforce_axis": "-y"},
            "mesh_params": {
                "near_wake_length_factor": 1.0,  # 0.6 m (bypasses 2.0 m floor)
                "far_wake_length": 1.5,          # 1.5 m explicit (bypasses 4.0 m floor)
            },
        }
        case_dir = build_case_from_dict(raw, self.root, reporter=lambda _: None)
        cfg = json.loads((case_dir / "case_config.json").read_text(encoding="utf-8"))
        regions = {r["name"]: r for r in cfg["mesh_params"]["refinement_regions"]}
        # smin_z = 0.0, flow = -z -> near min_z = 0.0 - 0.6 = -0.6; far min_z = 0.0 - 1.5 = -1.5
        self.assertAlmostEqual(regions["nearWakeBox"]["min"][2], -0.6, places=4)
        self.assertAlmostEqual(regions["farWakeBox"]["min"][2], -1.5, places=4)

    # ---- 4 & 5. Configurable monitor + monitor_status.json ----

    def test_monitor_config_injected_into_script_and_validated(self):
        write_stl(self.root / "stl" / "wing.stl", "wing", _tri())
        raw = {
            "case_name": "mon_cfg",
            "stl_files": ["wing.stl"],
            "fidelity": "fast",
            "flow": {"velocity": 20.0, "direction": "-z", "ground": False},
            "outputs": {"drag_axis": "-z", "downforce_axis": "-y"},
            "monitor": {
                "threshold": 1.25,
                "window": 100,
                "min_iters": 150,
                "interval": 5,
                "blowup_factor": 25.0,
                "blowup_window": 30,
                "fail_on_divergence": True,
            },
            "solver": {"reconstruct": "none"},
        }
        errors, _ = validate(effective_config(raw), self.root)
        self.assertEqual(errors, [])

        case_dir = build_case_from_dict(raw, self.root, reporter=lambda _: None)
        script = (case_dir / "convergence_monitor.py").read_text(encoding="utf-8")
        self.assertIn("CFG_THRESHOLD = 1.25", script)
        self.assertIn("CFG_WINDOW = 100", script)
        self.assertIn("CFG_MIN_ITERS = 150", script)
        self.assertIn("CFG_INTERVAL = 5", script)
        self.assertIn("CFG_BLOWUP_FACTOR = 25", script)
        self.assertIn("CFG_BLOWUP_WINDOW = 30", script)

        allrun = (case_dir / "Allrun.parallel").read_text(encoding="utf-8")
        self.assertIn("Skipping reconstructPar", allrun)
        self.assertIn("monitor_status.json", allrun)

    def test_monitor_writes_status_json_on_convergence_and_divergence(self):
        # Converged case
        conv_dir = self.root / "conv_case"
        (conv_dir / "system").mkdir(parents=True)
        (conv_dir / "system" / "controlDict").write_text("stopAt endTime;\n", encoding="utf-8")
        fdir = conv_dir / "postProcessing" / "forces" / "0"
        fdir.mkdir(parents=True)
        rows = ["# Time total_x total_y total_z pressure_x pressure_y pressure_z viscous_x viscous_y viscous_z"]
        for i in range(1, 45):
            rows.append(f"{i} 0.0 -100.0 -25.0 0.0 -95.0 -20.0 0.0 -5.0 -5.0")
        (fdir / "force.dat").write_text("\n".join(rows) + "\n", encoding="utf-8")

        with contextlib.redirect_stdout(io.StringIO()):
            ok = mon.monitor(
                case_dir=conv_dir, interval=0.001, min_iters=25, threshold=0.5, window=25,
                drag_idx=2, drag_sign=-1, df_idx=1, df_sign=-1,
            )
        self.assertTrue(ok)
        status = read_monitor_status(conv_dir)
        self.assertIsNotNone(status)
        self.assertEqual(status["status"], "converged")
        self.assertAlmostEqual(status["drag_N"], 25.0, places=3)
        self.assertAlmostEqual(status["downforce_N"], 100.0, places=3)

        # Diverged case
        div_dir = self.root / "div_case"
        (div_dir / "system").mkdir(parents=True)
        (div_dir / "system" / "controlDict").write_text("stopAt endTime;\n", encoding="utf-8")
        dfdir = div_dir / "postProcessing" / "forces" / "0"
        dfdir.mkdir(parents=True)
        drows = ["# Time total_x total_y total_z pressure_x pressure_y pressure_z viscous_x viscous_y viscous_z"]
        for i in range(1, 25):
            drows.append(f"{i} 0.0 -100.0 -25.0 0.0 -95.0 -20.0 0.0 -5.0 -5.0")
        drows.append("25 0.0 -999999.0 -25.0 0.0 -999999.0 -20.0 0.0 0.0 -5.0")
        (dfdir / "force.dat").write_text("\n".join(drows) + "\n", encoding="utf-8")

        with contextlib.redirect_stdout(io.StringIO()):
            ok = mon.monitor(
                case_dir=div_dir, interval=0.001, min_iters=100, threshold=0.5, window=25,
                blowup_factor=50.0, blowup_window=20,
                drag_idx=2, drag_sign=-1, df_idx=1, df_sign=-1,
            )
        self.assertFalse(ok)
        dstatus = read_monitor_status(div_dir)
        self.assertIsNotNone(dstatus)
        self.assertEqual(dstatus["status"], "diverged")
        self.assertEqual(dstatus["trigger"], "downforce")

    # ---- 6. build_case with explicit stl_paths & custom case_dir + evaluate_case ----

    def test_build_case_with_external_stl_paths_and_custom_case_dir(self):
        # Note: project_dir has NO stl/ directory at all!
        ext = self.root / "trial_42_geom"
        mp = ext / "any_filename_main.stl"
        fl = ext / "any_filename_flap.stl"
        write_stl(mp, "ignored_solid", _tri())
        write_stl(fl, "ignored_solid2", _tri(0, 0.2, -0.3, 0.5, 0.1, 0.2))

        custom_out = self.root / "scratch" / "trial_42"
        raw = {
            "case_name": "trial_42",
            "fidelity": "fast",
            "flow": {"velocity": 20.0, "direction": "-z", "ground": False},
            "outputs": {"drag_axis": "-z", "downforce_axis": "-y"},
            "mesh_regions": {"flap1": {"surface_level": [4, 5]}},
        }
        out = build_case(
            None,
            self.root,
            raw_config=raw,
            stl_paths={"mainplane": mp, "flap1": fl},
            case_dir=custom_out,
            reporter=lambda _: None,
        )
        self.assertEqual(out, custom_out)
        self.assertTrue((custom_out / "constant" / "triSurface" / "mainplane.stl").is_file())
        self.assertTrue((custom_out / "constant" / "triSurface" / "flap1.stl").is_file())
        control = (custom_out / "system" / "controlDict").read_text(encoding="utf-8")
        self.assertIn("forces_mainplane", control)
        self.assertIn("forces_flap1", control)

        # Missing explicit STL raises CaseGenerationError cleanly
        with self.assertRaises(CaseGenerationError):
            build_case_from_dict(
                raw, self.root, stl_paths={"mainplane": ext / "missing.stl"}, reporter=lambda _: None
            )

    def test_evaluate_case_aggregates_forces_parts_monitor_and_verdicts(self):
        ext = self.root / "geom"
        write_stl(ext / "m.stl", "m", _tri())
        write_stl(ext / "f.stl", "f", _tri(0, 0.2, -0.3, 0.5, 0.1, 0.2))
        case_dir = build_case_from_dict(
            {
                "case_name": "eval_test",
                "fidelity": "fast",
                "flow": {"velocity": 20.0, "direction": "-z", "ground": False},
                "outputs": {"drag_axis": "-z", "downforce_axis": "-y"},
                "symmetry_plane": 0.0,
            },
            self.root,
            stl_paths={"mainplane": ext / "m.stl", "flap1": ext / "f.stl"},
            reporter=lambda _: None,
        )

        # Write total forces + per-part forces (half-model values; symmetry doubles them)
        header = "# Time total_x total_y total_z pressure_x pressure_y pressure_z viscous_x viscous_y viscous_z"
        part_data = (
            ("forces", -150.0, -30.0),
            ("forces_mainplane", -100.0, -18.0),
            ("forces_flap1", -50.0, -12.0),
        )
        for sub, df_val, dr_val in part_data:
            d = case_dir / "postProcessing" / sub / "0"
            d.mkdir(parents=True)
            lines = [header] + [
                f"{i} 0.0 {df_val} {dr_val} 0.0 {df_val} {dr_val} 0.0 0.0 0.0"
                for i in range(1, 51)
            ]
            (d / "force.dat").write_text("\n".join(lines) + "\n", encoding="utf-8")

        summary = evaluate_case(case_dir)
        # Ensure strictly JSON serialisable
        encoded = json.dumps(summary)
        self.assertTrue(encoded.startswith("{"))
        self.assertEqual(summary["status"], "converged")
        self.assertTrue(summary["usable"])
        self.assertTrue(summary["symmetric"])
        self.assertEqual(summary["symmetry_factor"], 2.0)
        self.assertAlmostEqual(summary["forces"]["downforce_N"], 300.0, places=3)
        self.assertAlmostEqual(summary["forces"]["drag_N"], 60.0, places=3)
        self.assertAlmostEqual(summary["forces"]["ld_ratio"], 5.0, places=3)
        self.assertAlmostEqual(summary["forces"]["parts"]["mainplane"]["downforce_N"], 200.0, places=3)
        self.assertAlmostEqual(summary["forces"]["parts"]["flap1"]["downforce_N"], 100.0, places=3)

        # Marking diverged via monitor_status.json immediately marks usable=False
        (case_dir / "monitor_status.json").write_text(
            json.dumps({"status": "diverged", "iteration": 50}), encoding="utf-8"
        )
        div_summary = evaluate_case(case_dir)
        self.assertEqual(div_summary["status"], "diverged")
        self.assertFalse(div_summary["usable"])

        # CLI `read_forces.py --json <case_dir>` emits valid JSON matching evaluate_case
        repo_root = Path(__file__).resolve().parents[1]
        proc = subprocess.run(
            [sys.executable, str(repo_root / "read_forces.py"), "--json", str(case_dir)],
            capture_output=True, text=True, check=True,
        )
        cli_summary = json.loads(proc.stdout)
        self.assertEqual(cli_summary["status"], "diverged")
        self.assertFalse(cli_summary["usable"])
        self.assertAlmostEqual(cli_summary["forces"]["downforce_N"], 300.0, places=3)

    def test_evaluate_case_mesh_usability_distinguishes_octree_concave_from_fatal(self):
        ext = self.root / "geom_m"
        write_stl(ext / "w.stl", "w", _tri())
        case_dir = build_case_from_dict(
            {
                "case_name": "mesh_usable_test",
                "fidelity": "fast",
                "flow": {"velocity": 20.0, "direction": "-z", "ground": False},
                "outputs": {"drag_axis": "-z", "downforce_axis": "-y"},
            },
            self.root,
            stl_paths={"wing": ext / "w.stl"},
            reporter=lambda _: None,
        )
        header = "# Time total_x total_y total_z pressure_x pressure_y pressure_z viscous_x viscous_y viscous_z"
        fdir = case_dir / "postProcessing" / "forces" / "0"
        fdir.mkdir(parents=True)
        (fdir / "force.dat").write_text(
            header + "\n" + "\n".join(
                f"{i} 0.0 -50.0 -5.0 0.0 -50.0 -5.0 0.0 0.0 0.0" for i in range(1, 51)
            ) + "\n",
            encoding="utf-8",
        )
        # Healthy snappyHexMesh grid with -allGeometry octree concave cells only
        (case_dir / "log.checkMesh").write_text(
            "    cells:            2000000\n"
            "    Max aspect ratio = 19.8 OK.\n"
            "    Min volume = 1.2e-11. Max volume = 1e-04.  Total volume = 10.  Cell volumes OK.\n"
            "    Mesh non-orthogonality Max: 64.9 average: 6.1\n"
            "    Max skewness = 1.97 OK.\n"
            "    Cell determinant (wellposedness) : minimum: 0.0006 average: 1.005\n"
            " ***Concave cells (using face planes) found, number of cells: 50741\n"
            "Failed 2 mesh checks.\n",
            encoding="utf-8",
        )
        ev_ok = evaluate_case(case_dir)
        self.assertEqual(ev_ok["mesh"]["verdict"], "bad")
        self.assertTrue(ev_ok["mesh"]["solver_usable"])
        self.assertTrue(ev_ok["usable"])

        # Truly fatal mesh defect (negative volume) MUST mark usable=False
        (case_dir / "log.checkMesh").write_text(
            "    cells:            2000000\n"
            "    Min volume = -1.0e-12. Max volume = 1e-04.  Total volume = 10.\n"
            "    Mesh non-orthogonality Max: 85.0 average: 12.0\n"
            "Failed 2 mesh checks.\n",
            encoding="utf-8",
        )
        ev_bad = evaluate_case(case_dir)
        self.assertFalse(ev_bad["mesh"]["solver_usable"])
        self.assertFalse(ev_bad["usable"])


if __name__ == "__main__":
    unittest.main()
