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
from rapidfoam.config import DEFAULT_CONFIG, effective_config, validate
from rapidfoam.geometry.stl import write_stl
from rapidfoam.meshing.presets import FIDELITY_PRESETS
from rapidfoam.postproc import forces as pf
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
            "flow": {"velocity": 20.0, "direction": "-z", "ground_mode": "slip"},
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
            "flow": {"velocity": 20.0, "direction": "-z", "ground_mode": "slip"},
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
            "flow": {"velocity": 20.0, "direction": "-z", "ground_mode": "slip"},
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
            "flow": {"velocity": 20.0, "direction": "-z", "ground_mode": "slip"},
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
            "flow": {"velocity": 20.0, "direction": "-z", "ground_mode": "slip"},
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
            "flow": {"velocity": 20.0, "direction": "-z", "ground_mode": "slip"},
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
                "flow": {"velocity": 20.0, "direction": "-z", "ground_mode": "slip"},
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
                "flow": {"velocity": 20.0, "direction": "-z", "ground_mode": "slip"},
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
            "Failed 2 mesh checks.\n\nEnd\n",
            encoding="utf-8",
        )
        ev_ok = evaluate_case(case_dir)
        # Both failed checks are graded metrics (2.5% concave cells -> good;
        # min determinant 0.0006 -> marginal), so the verdict is not "bad".
        self.assertEqual(ev_ok["mesh"]["verdict"], "marginal")
        self.assertTrue(ev_ok["mesh"]["solver_usable"])
        self.assertTrue(ev_ok["usable"])

        # Truly fatal mesh defect (negative volume) MUST mark usable=False
        (case_dir / "log.checkMesh").write_text(
            "    cells:            2000000\n"
            "    Min volume = -1.0e-12. Max volume = 1e-04.  Total volume = 10.\n"
            "    Mesh non-orthogonality Max: 85.0 average: 12.0\n"
            "Failed 2 mesh checks.\n\nEnd\n",
            encoding="utf-8",
        )
        ev_bad = evaluate_case(case_dir)
        self.assertFalse(ev_bad["mesh"]["solver_usable"])
        self.assertFalse(ev_bad["usable"])

        # Healthy cells, but snappy stopped refining at maxGlobalCells: the mesh is not the one
        # the preset describes, so the run must not be usable (regression: Tyrrell fine stage 1).
        (case_dir / "log.checkMesh").write_text(
            "    cells:            2000000\n"
            "    Max aspect ratio = 19.8 OK.\n"
            "    Min volume = 1.2e-11. Max volume = 1e-04.  Total volume = 10.  Cell volumes OK.\n"
            "    Mesh non-orthogonality Max: 50.0 average: 6.1\n"
            "    Max skewness = 1.97 OK.\n"
            "Mesh OK.\n\nEnd\n",
            encoding="utf-8",
        )
        (case_dir / "log.snappyHexMesh").write_text(
            "Shell refinement iteration 4\n"
            "----------------------------\n"
            "No cells marked for refinement since reached limit 32000000.\n",
            encoding="utf-8",
        )
        ev_capped = evaluate_case(case_dir)
        self.assertFalse(ev_capped["usable"])
        self.assertEqual(ev_capped["mesh"]["fatal_issues"], ["mesh truncated at maxGlobalCells (32000000)"])
        self.assertTrue(any("mesh truncated" in i for i in ev_capped["mesh"]["issues"]))

    # ---- 8. Universal zero-config robustness upgrades ----

    def test_convergence_handles_near_zero_downforce_and_rejects_monotonic_drift(self):
        # Near-zero downforce oscillating slightly while drag is rock-solid
        nz_drags = [30.0 + (0.01 if i % 2 else -0.01) for i in range(1, 201)]
        nz_dfs = [-1.0 + (0.015 if i % 2 else -0.015) for i in range(1, 201)]
        # Linear drift: stdev is ~0.40% (<0.5%), but half-window mean shift is ~0.70% (>0.5%)
        drift_drags = [100.0 + 1.4 * (i / 200.0) for i in range(1, 201)]
        drift_dfs = [500.0 for _ in range(1, 201)]
        zeros = [0.0] * 200

        for fn in (mon.check_convergence, pf.check_convergence):
            ok_nz, d_pct, f_pct, _, _ = fn(nz_drags, nz_dfs, window=200, threshold=0.5)
            self.assertTrue(ok_nz)
            self.assertLess(d_pct, 0.5)
            self.assertLess(f_pct, 0.5)

            ok_drift, d_drift, _, _, _ = fn(drift_drags, drift_dfs, window=200, threshold=0.5)
            self.assertFalse(ok_drift)
            self.assertGreater(d_drift, 0.5)

            ok_zero, _, _, _, _ = fn(zeros, zeros, window=200, threshold=0.5)
            self.assertFalse(ok_zero)

    def test_ground_mode_fixed_moving_slip_and_validation(self):
        write_stl(self.root / "stl" / "body.stl", "body", _tri(0, 0.1, 0, 0.4, 0.2, 0.6))

        # Fixed wind-tunnel floor: noSlip + wall functions + physical ground domain
        fixed_lines: list[str] = []
        fixed_dir = build_case_from_dict(
            {
                "case_name": "g_fixed",
                "stl_files": ["body.stl"],
                "fidelity": "fast",
                "flow": {"velocity": 40.0, "direction": "-z", "ground_mode": "fixed"},
                "outputs": {"drag_axis": "-z", "downforce_axis": "-y"},
            },
            self.root,
            reporter=fixed_lines.append,
        )
        self.assertTrue(any("Ground BC: fixed" in ln for ln in fixed_lines))
        fixed_cc = json.loads((fixed_dir / "case_config.json").read_text(encoding="utf-8"))
        self.assertAlmostEqual(fixed_cc["domain_box"]["min"][1], 0.1, places=6)
        self.assertNotIn("ground", fixed_cc["flow"])
        u_fixed = (fixed_dir / "0" / "U").read_text(encoding="utf-8")
        nut_fixed = (fixed_dir / "0" / "nut").read_text(encoding="utf-8")
        bm_fixed = (fixed_dir / "system" / "blockMeshDict").read_text(encoding="utf-8")
        self.assertIn("ground\n    {\n        type            noSlip;", u_fixed)
        self.assertIn("ground\n    {\n        type            nutUSpaldingWallFunction;", nut_fixed)
        self.assertIn("ground\n    {\n        type wall;", bm_fixed)

        # Explicit ground face with slip BC: snaps to lowest STL, non-wall patch, no ground layers/grading
        slip_dir = build_case_from_dict(
            {
                "case_name": "g_slip",
                "stl_files": ["body.stl"],
                "fidelity": "fast",
                "flow": {"velocity": 40.0, "direction": "-z", "ground_mode": "slip"},
                "outputs": {"drag_axis": "-z", "downforce_axis": "-y"},
                "domain_faces": {
                    "-x": "symmetry",
                    "+x": "farField",
                    "-y": "ground",
                    "+y": "farField",
                    "+z": "inlet",
                    "-z": "outlet",
                },
                "mesh_params": {"grading": "auto"},
                "layers": {"ground_layers": True, "ground_n_layers": 2},
            },
            self.root,
            reporter=lambda _: None,
        )
        u_slip = (slip_dir / "0" / "U").read_text(encoding="utf-8")
        k_slip = (slip_dir / "0" / "k").read_text(encoding="utf-8")
        nut_slip = (slip_dir / "0" / "nut").read_text(encoding="utf-8")
        bm_slip = (slip_dir / "system" / "blockMeshDict").read_text(encoding="utf-8")
        snappy_slip = (slip_dir / "system" / "snappyHexMeshDict").read_text(encoding="utf-8")
        slip_cc = json.loads((slip_dir / "case_config.json").read_text(encoding="utf-8"))
        self.assertIn("ground\n    {\n        type            slip;", u_slip)
        self.assertIn("ground\n    {\n        type            zeroGradient;", k_slip)
        self.assertIn("ground\n    {\n        type            calculated;", nut_slip)
        # Slip ground uses type patch (not wall) so wallDist/yPlus ignore it, and snaps to lowest STL
        self.assertIn("ground\n    {\n        type patch;", bm_slip)
        self.assertAlmostEqual(slip_cc["domain_box"]["min"][1], 0.1, places=6)
        # Ground prism layers and vertical ground-side auto-grading are skipped on a slip ground
        self.assertFalse(slip_cc["layers"]["_resolved"]["ground_layers"])
        self.assertEqual(slip_cc["layers"]["_resolved"]["ground_layers_note"], "disabled: slip ground")
        self.assertNotIn('"ground" { nSurfaceLayers', snappy_slip)
        self.assertEqual(slip_cc["mesh_params"]["grading"][1], 1.0)

        # Switching the floor face from ground to farField extends the bottom domain into free air
        far_dir = build_case_from_dict(
            {
                "case_name": "g_farfield",
                "stl_files": ["body.stl"],
                "fidelity": "fast",
                "flow": {"velocity": 40.0, "direction": "-z", "ground_mode": "slip"},
                "outputs": {"drag_axis": "-z", "downforce_axis": "-y"},
                "domain_faces": {
                    "-x": "symmetry",
                    "+x": "farField",
                    "-y": "farField",
                    "+y": "farField",
                    "+z": "inlet",
                    "-z": "outlet",
                },
            },
            self.root,
            reporter=lambda _: None,
        )
        far_cc = json.loads((far_dir / "case_config.json").read_text(encoding="utf-8"))
        self.assertLess(far_cc["domain_box"]["min"][1], 0.0)
        self.assertNotIn("\n    ground\n", (far_dir / "system" / "blockMeshDict").read_text(encoding="utf-8"))

        # Inverted (+up) explicit ground face with slip snaps +up to geometry top and writes type patch
        slip_pos_dir = build_case_from_dict(
            {
                "case_name": "g_slip_pos",
                "stl_files": ["body.stl"],
                "fidelity": "fast",
                "flow": {"velocity": 40.0, "direction": "+x", "ground_mode": "slip"},
                "outputs": {"drag_axis": "+x", "downforce_axis": "-z"},
                "domain_faces": {
                    "-x": "inlet",
                    "+x": "outlet",
                    "-y": "farField",
                    "+y": "farField",
                    "-z": "farField",
                    "+z": "ground",
                },
            },
            self.root,
            reporter=lambda _: None,
        )
        slip_pos_cc = json.loads((slip_pos_dir / "case_config.json").read_text(encoding="utf-8"))
        self.assertAlmostEqual(slip_pos_cc["domain_box"]["max"][2], 0.6, places=6)
        self.assertIn("ground\n    {\n        type patch;",
                      (slip_pos_dir / "system" / "blockMeshDict").read_text(encoding="utf-8"))

        # Invalid or null ground_mode fails validation
        for bad_mode in ("treadmill", None):
            bad_cfg = effective_config({
                "case_name": "g_bad",
                "stl_files": ["body.stl"],
                "flow": {"velocity": 40.0, "direction": "-z", "ground_mode": bad_mode},
                "outputs": {"drag_axis": "-z", "downforce_axis": "-y"},
            })
            errors, _ = validate(bad_cfg, self.root)
            self.assertTrue(any("ground_mode" in e for e in errors), f"expected error for {bad_mode!r}")

        # Read-only legacy fallback: old on-disk configs with flow.ground map cleanly to ground_mode
        leg_slip = effective_config({"flow": {"velocity": 20.0, "direction": "-z", "ground": False}})
        self.assertEqual(leg_slip["flow"]["ground_mode"], "slip")
        self.assertNotIn("ground", leg_slip["flow"])
        leg_mov = effective_config({"flow": {"velocity": 20.0, "direction": "-z", "ground": True}})
        self.assertEqual(leg_mov["flow"]["ground_mode"], "moving")
        self.assertNotIn("ground", leg_mov["flow"])
        leg_ovr = effective_config({
            "flow": {"velocity": 20.0, "direction": "-z", "ground": False, "ground_mode": "fixed"},
        })
        self.assertEqual(leg_ovr["flow"]["ground_mode"], "fixed")
        self.assertNotIn("ground", leg_ovr["flow"])

    def test_free_air_slip_wake_box_and_gap_safe_max_stack(self):
        # Free-air wing elevated at y=0.6..1.1m with ground_mode='slip' and domain_box='auto'
        write_stl(self.root / "stl" / "wing.stl", "wing", _tri(0.0, 0.6, -0.3, 0.5, 1.1, 0.3))
        case_dir = build_case_from_dict(
            {
                "case_name": "free_air_wing",
                "stl_files": ["wing.stl"],
                "fidelity": "fast",
                "domain_box": "auto",
                "flow": {"velocity": 20.0, "direction": "-z", "ground_mode": "slip"},
                "outputs": {"drag_axis": "-z", "downforce_axis": "-y"},
                "layers": {"n_layers": 4, "expansion_ratio": 1.15, "y_plus_target": 50, "max_stack_m": 0.0025},
            },
            self.root,
            reporter=lambda _: None,
        )
        cc = json.loads((case_dir / "case_config.json").read_text(encoding="utf-8"))
        # Auto domain opens atmosphere below elevated free-air wing (not slammed at y=0.6)
        self.assertLess(cc["domain_box"]["min"][1], 0.0)
        # Wake boxes wrap around the wing vertically rather than stretching down to domain_box.min[1]
        near_box = next(r for r in cc["mesh_params"]["refinement_regions"] if r["name"] == "nearWakeBox")
        self.assertGreater(near_box["min"][1], 0.2)
        # Gap-safe max_stack_m caps total prism stack cleanly
        res = cc["layers"]["_resolved"]
        self.assertTrue(res.get("gap_clamped"))
        self.assertLessEqual(res["stack"], 0.0025 + 1e-9)

    def test_auto_gap_enabled_by_default_respects_override_and_opt_out(self):
        write_stl(self.root / "stl" / "main.stl", "main", _tri())
        write_stl(self.root / "stl" / "flap.stl", "flap", _tri(0, 0.15, -0.3, 0.5, 0.15, 0.2))
        # auto_gap omitted -> enabled by default
        raw = {
            "case_name": "auto_gap_case",
            "stl_files": ["main.stl", "flap.stl"],
            "fidelity": "fast",
            "flow": {"velocity": 20.0, "direction": "-z", "ground_mode": "slip"},
            "outputs": {"drag_axis": "-z", "downforce_axis": "-y"},
            "mesh_params": {
                "surface_level": [3, 4],
            },
            "mesh_regions": {
                "flap": {"gap_level": [6, 4, 7], "gap_mode": "mixed"},
            },
        }
        errors, _ = validate(effective_config(raw), self.root)
        self.assertEqual(errors, [])

        lines: list[str] = []
        case_dir = build_case_from_dict(raw, self.root, reporter=lines.append)
        self.assertTrue(any("Auto-gap:" in ln for ln in lines))
        snappy = (case_dir / "system" / "snappyHexMeshDict").read_text(encoding="utf-8")
        # main has no mesh_regions entry -> auto_gap injects gapLevel (4 3 5); gapMode outside;
        self.assertIn("main { level (3 4); gapLevel (4 3 5); gapMode outside; patchInfo { type wall; } }", snappy)
        # flap has explicit mesh_regions override -> explicit values win
        self.assertIn("flap { level (3 4); gapLevel (6 4 7); gapMode mixed; patchInfo { type wall; } }", snappy)

        # Explicit opt-out: auto_gap=False suppresses automatic gapLevel
        off_dir = build_case_from_dict(
            {
                "case_name": "auto_gap_off",
                "stl_files": ["main.stl"],
                "fidelity": "fast",
                "flow": {"velocity": 20.0, "direction": "-z", "ground_mode": "slip"},
                "outputs": {"drag_axis": "-z", "downforce_axis": "-y"},
                "mesh_params": {"surface_level": [3, 4], "auto_gap": False},
            },
            self.root,
            reporter=lambda _: None,
        )
        snappy_off = (off_dir / "system" / "snappyHexMeshDict").read_text(encoding="utf-8")
        self.assertIn("main { level (3 4); patchInfo { type wall; } }", snappy_off)

        bad_cfg = effective_config({
            "case_name": "bad_auto_gap",
            "stl_files": ["main.stl"],
            "flow": {"velocity": 20.0, "direction": "-z", "ground_mode": "slip"},
            "outputs": {"drag_axis": "-z", "downforce_axis": "-y"},
            "mesh_params": {"auto_gap": "yes"},
        })
        errs, _ = validate(bad_cfg, self.root)
        self.assertTrue(any("auto_gap" in e for e in errs))

    def test_proportional_wake_boxes_scale_for_small_and_full_geometries(self):
        # Small 0.6 m wing -> near = 1.2 * 0.6 = 0.72 m, far = 3.5 * 0.6 = 2.10 m
        write_stl(self.root / "stl" / "small.stl", "small", _tri(0, 0, 0, 0.5, 0.2, 0.6))
        small_dir = build_case_from_dict(
            {
                "case_name": "small_wake",
                "stl_files": ["small.stl"],
                "fidelity": "fast",
                "flow": {"velocity": 20.0, "direction": "-z", "ground_mode": "slip"},
                "outputs": {"drag_axis": "-z", "downforce_axis": "-y"},
            },
            self.root,
            reporter=lambda _: None,
        )
        small_cfg = json.loads((small_dir / "case_config.json").read_text(encoding="utf-8"))
        small_regs = {r["name"]: r for r in small_cfg["mesh_params"]["refinement_regions"]}
        self.assertAlmostEqual(small_regs["nearWakeBox"]["min"][2], -0.72, places=4)
        self.assertAlmostEqual(small_regs["farWakeBox"]["min"][2], -2.10, places=4)

        # Full 3.0 m car -> near = 1.2 * 3.0 = 3.60 m, far = 3.5 * 3.0 = 10.50 m
        write_stl(self.root / "stl" / "car.stl", "car", _tri(0, 0, 0, 0.7, 1.0, 3.0))
        car_dir = build_case_from_dict(
            {
                "case_name": "car_wake",
                "stl_files": ["car.stl"],
                "fidelity": "fast",
                "flow": {"velocity": 20.0, "direction": "-z", "ground_mode": "slip"},
                "outputs": {"drag_axis": "-z", "downforce_axis": "-y"},
            },
            self.root,
            reporter=lambda _: None,
        )
        car_cfg = json.loads((car_dir / "case_config.json").read_text(encoding="utf-8"))
        car_regs = {r["name"]: r for r in car_cfg["mesh_params"]["refinement_regions"]}
        self.assertAlmostEqual(car_regs["nearWakeBox"]["min"][2], -3.60, places=4)
        self.assertAlmostEqual(car_regs["farWakeBox"]["min"][2], -10.50, places=4)

    def test_robust_defaults_reconstruct_latest_2nd_order_turb_and_standard_iters(self):
        self.assertEqual(DEFAULT_CONFIG["solver"]["reconstruct"], "latest")
        self.assertEqual(DEFAULT_CONFIG["schemes"]["div_k"], "bounded Gauss limitedLinear 1")
        self.assertEqual(DEFAULT_CONFIG["schemes"]["div_omega"], "bounded Gauss limitedLinear 1")
        self.assertEqual(FIDELITY_PRESETS["standard"]["end_time"], 2500)
        self.assertIsNone(DEFAULT_CONFIG["slurm"]["exclude"])

    def test_slurm_exclude_emitted_in_run_sh_and_validated(self):
        write_stl(self.root / "stl" / "wing.stl", "wing", _tri())
        # String form
        c1 = build_case_from_dict(
            {
                "case_name": "ex_str",
                "stl_files": ["wing.stl"],
                "fidelity": "fast",
                "flow": {"velocity": 20.0, "direction": "-z", "ground_mode": "slip"},
                "outputs": {"drag_axis": "-z", "downforce_axis": "-y"},
                "slurm": {"exclude": "cpu-dx360m4-[01-02]"},
            },
            self.root,
            reporter=lambda _: None,
        )
        self.assertIn("#SBATCH --exclude=cpu-dx360m4-[01-02]\n", (c1 / "run.sh").read_text(encoding="utf-8"))

        # List form
        c2 = build_case_from_dict(
            {
                "case_name": "ex_list",
                "stl_files": ["wing.stl"],
                "fidelity": "fast",
                "flow": {"velocity": 20.0, "direction": "-z", "ground_mode": "slip"},
                "outputs": {"drag_axis": "-z", "downforce_axis": "-y"},
                "slurm": {"exclude": ["cpu-dx360m4-01", "cpu-dx360m4-02"]},
            },
            self.root,
            reporter=lambda _: None,
        )
        self.assertIn("#SBATCH --exclude=cpu-dx360m4-01,cpu-dx360m4-02\n", (c2 / "run.sh").read_text(encoding="utf-8"))

        # Whitespace/invalid form rejected by validate()
        bad = effective_config({
            "case_name": "ex_bad",
            "stl_files": ["wing.stl"],
            "flow": {"velocity": 20.0, "direction": "-z", "ground_mode": "slip"},
            "outputs": {"drag_axis": "-z", "downforce_axis": "-y"},
            "slurm": {"exclude": "node1; rm -rf /"},
        })
        errs, _ = validate(bad, self.root)
        self.assertTrue(any("slurm.exclude" in e for e in errs))

    def _slurm_case(self, name, slurm):
        return {
            "case_name": name,
            "stl_files": ["wing.stl"],
            "fidelity": "fast",
            "flow": {"velocity": 20.0, "direction": "-z", "ground_mode": "slip"},
            "outputs": {"drag_axis": "-z", "downforce_axis": "-y"},
            "slurm": slurm,
        }

    def _slurm_errors(self, slurm):
        errs, _ = validate(effective_config(self._slurm_case("nl_check", slurm)), self.root)
        return [e for e in errs if "slurm." in e]

    def test_slurm_nodelist_pins_run_sh_only_when_set(self):
        self.assertIsNone(DEFAULT_CONFIG["slurm"]["nodelist"])
        write_stl(self.root / "stl" / "wing.stl", "wing", _tri())
        plain = build_case_from_dict(self._slurm_case("nl_none", {}), self.root, reporter=lambda _: None)
        self.assertNotIn("--nodelist", (plain / "run.sh").read_text(encoding="utf-8"))

        pinned = build_case_from_dict(
            self._slurm_case("nl_pin", {"exclude": "cpu-dx360m4-[01-02]", "nodelist": " cpu-sr850-01 "}),
            self.root, reporter=lambda _: None)
        text = (pinned / "run.sh").read_text(encoding="utf-8")
        self.assertIn("#SBATCH --exclude=cpu-dx360m4-[01-02]\n#SBATCH --nodelist=cpu-sr850-01\n#SBATCH --nodes=1\n",
                      text)

        listed = build_case_from_dict(self._slurm_case("nl_list", {"nodelist": ["cpu-sr850-01"]}),
                                      self.root, reporter=lambda _: None)
        self.assertIn("#SBATCH --nodelist=cpu-sr850-01\n", (listed / "run.sh").read_text(encoding="utf-8"))

    def test_slurm_exclusive_only_when_set(self):
        # From-zero plan §6: timed budget runs may take the whole node.
        self.assertFalse(DEFAULT_CONFIG["slurm"]["exclusive"])
        write_stl(self.root / "stl" / "wing.stl", "wing", _tri())
        plain = build_case_from_dict(self._slurm_case("ex_none", {}), self.root, reporter=lambda _: None)
        self.assertNotIn("--exclusive", (plain / "run.sh").read_text(encoding="utf-8"))
        whole = build_case_from_dict(self._slurm_case("ex_on", {"exclusive": True}), self.root,
                                     reporter=lambda _: None)
        self.assertIn("#SBATCH --exclusive\n#SBATCH --nodes=1\n", (whole / "run.sh").read_text(encoding="utf-8"))
        self.assertEqual(self._slurm_errors({"exclusive": "yes"}), ["slurm.exclusive must be true or false"])

    def test_slurm_nodelist_validation(self):
        self.assertEqual(self._slurm_errors({"nodelist": "cpu-sr850-01"}), [])
        self.assertEqual(self._slurm_errors({"nodelist": ["cpu-sr850-01"]}), [])
        # SLURM must use every listed node: two nodes for a one-node job would never start.
        errs = self._slurm_errors({"nodelist": "cpu-sr850-01,cpu-x3850x6-01"})
        self.assertTrue(any("names 2 nodes but slurm.nodes is 1" in e for e in errs), errs)
        errs = self._slurm_errors({"nodelist": "cpu-dx360m4-[01-02]"})
        self.assertTrue(any("names 2 nodes" in e for e in errs), errs)
        self.assertEqual(self._slurm_errors({"nodes": 2, "nodelist": "cpu-a-[01-02]"}), [])
        # Pinned and excluded at once
        errs = self._slurm_errors({"exclude": "cpu-dx360m4-[01-02]", "nodelist": "cpu-dx360m4-02"})
        self.assertTrue(any("both name cpu-dx360m4-02" in e for e in errs), errs)
        # Same format rules as exclude
        for bad in ("node1; rm -rf /", "", [], ["ok", " "], 5):
            errs = self._slurm_errors({"nodelist": bad})
            self.assertTrue(any("slurm.nodelist must be" in e for e in errs), (bad, errs))


if __name__ == "__main__":
    unittest.main()


class YPlusInfeasibleBuildTest(unittest.TestCase):
    """layers.y_plus_infeasible = 'error' refuses a case whose y+ target cannot be built."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.stl = self.root / "ext" / "body.stl"
        write_stl(self.stl, "body", _tri(0, 0.5, 0, 0.5, 0.2, 0.6))

    def _raw(self, target, mode):
        return {
            "case_name": "yplus_reject",
            "fidelity": "standard",
            "flow": {"velocity": 20.0, "direction": "-z", "ground_mode": "slip"},
            "outputs": {"drag_axis": "-z", "downforce_axis": "-y"},
            "mesh_params": {"base_cell_size": 0.16, "surface_level": [3, 4]},
            "layers": {"y_plus_target": target, "y_plus_infeasible": mode},
        }

    def test_error_mode_refuses_infeasible_target(self):
        with self.assertRaises(CaseGenerationError) as ctx:
            build_case_from_dict(self._raw(200.0, "error"), self.root,
                                 stl_paths={"body": self.stl}, dry_run=True, reporter=lambda _: None)
        self.assertIn("y_plus_infeasible", str(ctx.exception))

    def test_clamp_mode_still_generates(self):
        build_case_from_dict(self._raw(200.0, "clamp"), self.root,
                             stl_paths={"body": self.stl}, dry_run=True, reporter=lambda _: None)

    def test_error_mode_accepts_buildable_target(self):
        build_case_from_dict(self._raw(1.0, "error"), self.root,
                             stl_paths={"body": self.stl}, dry_run=True, reporter=lambda _: None)

    def test_invalid_values_are_validation_errors(self):
        cfg = effective_config({"layers": {"y_plus_infeasible": "skip", "y_plus_correlation": "laminar"}})
        errors, _ = validate(cfg, self.root)
        self.assertTrue(any("y_plus_infeasible" in e for e in errors))
        self.assertTrue(any("y_plus_correlation" in e for e in errors))
