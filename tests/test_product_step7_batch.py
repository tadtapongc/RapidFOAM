"""Tests for relaxed rev-15 Stage 1 batch tooling (product_step7_batch.py)."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
PRODUCT_DIR = REPO_ROOT / "benchmarks" / "sensitivity" / "product"
for _p in (REPO_ROOT / "src", REPO_ROOT, PRODUCT_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import product_research_batch as prb  # noqa: E402
import product_step7_batch as ps7  # noqa: E402

from benchmarks import phase1  # noqa: E402
from benchmarks.run_benchmark import generate_benchmark_case  # noqa: E402


class TestProductStep7Batch(unittest.TestCase):
    def test_step7_manifest_has_20_solve_cases(self):
        doc = ps7.manifest_document(REPO_ROOT, part="step7")
        self.assertEqual(doc["part"], "step7")
        self.assertEqual(len(doc["cases"]), 20)
        self.assertEqual(len(doc["geometries"]), 5)
        self.assertEqual(set(doc["alternatives"].keys()), set(phase1.STEP7_VARIANTS))
        for entry in doc["cases"]:
            self.assertFalse(entry["mesh_only"])
            self.assertEqual(entry["end_time"], ps7.END_TIME)
            self.assertEqual(entry["monitor"], ps7.MONITOR_SETTINGS)
            self.assertEqual(entry["monitor"]["threshold"], 0.005)  # percent; the record of what Part A ran
            self.assertEqual(entry["n_procs"], 16)
            self.assertTrue(entry["name"].startswith(ps7.STEP7_PREFIX))

    def test_step8_manifest_has_6_cases_for_selected_arm(self):
        doc = ps7.manifest_document(REPO_ROOT, part="step8", arm="tutorial_spalding")
        self.assertEqual(doc["part"], "step8")
        self.assertEqual(len(doc["cases"]), 6)
        self.assertEqual(list(doc["alternatives"].keys()), ["tutorial_spalding"])
        benches = [c["benchmark"] for c in doc["cases"]]
        self.assertEqual(benches, list(ps7.STEP8_GEOMETRIES))
        # No overlap between Stage 1 Part A and Part B geometries
        self.assertFalse(set(ps7.STEP7_GEOMETRIES) & set(ps7.STEP8_GEOMETRIES))

    def test_step8_rejects_unknown_arm(self):
        for arm in ("bogus_arm", "current_nutk,bogus_arm"):
            with self.assertRaises(ValueError):
                ps7.manifest_document(REPO_ROOT, part="step8", arm=arm)

    def test_step8_accepts_two_arms_and_stops_at_a_tenth_of_a_percent(self):
        doc = ps7.manifest_document(REPO_ROOT, part="step8", arm="current_spalding,current_nutk")
        self.assertEqual(len({c["name"] for c in doc["cases"]}), 12)
        self.assertEqual(list(doc["alternatives"]), ["current_spalding", "current_nutk"])
        self.assertEqual({c["monitor"]["threshold"] for c in doc["cases"]}, {0.1})

    def test_decay_part_only_adds_decay_control_to_the_part_a_case(self):
        doc = ps7.manifest_document(REPO_ROOT, part="decay", arm="current_spalding")
        self.assertEqual([c["benchmark"] for c in doc["cases"]], ["ahmed_25deg", "ev_car"])
        part_a = {c["name"]: c for c in ps7.manifest_document(REPO_ROOT, part="step7")["cases"]}
        for entry in doc["cases"]:
            twin = part_a[f"p1_rel_s7_current_spalding_{entry['benchmark']}"]
            for key in ("overrides", "monitor", "end_time", "n_procs"):
                self.assertEqual(entry[key], twin[key])

    def test_step9_arms_change_only_their_own_setting(self):
        doc = ps7.manifest_document(REPO_ROOT, part="step9", arm="current_nutk")
        self.assertEqual(len({c["name"] for c in doc["cases"]}), 40)
        self.assertTrue(doc["decay_control"])
        self.assertEqual({c["monitor"]["threshold"] for c in doc["cases"]}, {0.1})
        expected = {
            "shell_distance_x2": {"distance_shells"},
            "bulk_l0_eq_l1": {"surface_level", "near_wake_level", "far_wake_level", "distance_shells",
                              "ground_gap.level"},
            "n_cells_between_levels_2": {"nCellsBetweenLevels"},
            "far_wake_l0_minus_1": {"far_wake_level"},
            "far_wake_length_x1p5": {"far_wake_length_factor"},
            "padding_floors_x1p5": {"wake_padding_scale"},
            "near_wake_start_0p3": {"near_wake_start_factor"},
        }
        step7 = {c["name"]: c for c in ps7.manifest_document(REPO_ROOT, part="step7")["cases"]}
        for bench in ps7.STEP7_GEOMETRIES:
            settings = {
                c["name"][len(ps7.STEP9_PREFIX):-len(bench) - 1]:
                    prb._flatten(prb._effective_expected(c["overrides"]))
                for c in doc["cases"] if c["benchmark"] == bench
            }
            base = settings.pop("baseline")
            twin = prb._flatten(prb._effective_expected(step7[f"{ps7.STEP7_PREFIX}current_nutk_{bench}"]["overrides"]))
            self.assertEqual({k: base[k] for k in twin}, twin)
            self.assertEqual(set(settings), set(expected))
            for name, values in settings.items():
                changed = {k for k in set(base) | set(values) if base.get(k) != values.get(k)}
                self.assertEqual(changed, {f"mesh_params.{key}" for key in expected[name]}, name)

    def test_step9_takes_one_numerics_arm(self):
        with self.assertRaises(ValueError):
            ps7.manifest_document(REPO_ROOT, part="step9", arm="current_nutk,current_spalding")

    def test_snappy_changes_names_the_changed_lines(self):
        old = "a { type searchableBox; max 1; }\n  a { mode inside; levels 1; }\nnCellsBetweenLevels 3;\nsame;\n"
        self.assertEqual(ps7.snappy_changes(old, old), set())
        self.assertEqual(ps7.snappy_changes(old, old.replace("max 1", "max 2")), {"a box"})
        self.assertEqual(ps7.snappy_changes(old, old.replace("levels 1", "levels 2")), {"a level"})
        self.assertEqual(ps7.snappy_changes(old, old.replace("3;", "2;")), {"nCellsBetweenLevels"})
        self.assertEqual(ps7.snappy_changes(old, old + "extra;\n"), {"line count"})
        self.assertEqual(
            set(ps7.STEP9_SNAPPY_CHANGES),
            {"baseline", *(f.replace(".", "p") for f in phase1.STEP9_FACTORS)},
        )

    def test_add_decay_control_uses_the_inlet_values(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            case = Path(tmpdir)
            (case / "0").mkdir()
            (case / "constant").mkdir()
            (case / "0" / "k").write_text("internalField   uniform 0.06;\n", encoding="utf-8")
            (case / "0" / "omega").write_text("internalField   uniform 395.778;\n", encoding="utf-8")
            path = case / "constant" / "turbulenceProperties"
            path.write_text("RAS\n{\n    RASModel        kOmegaSST;\n    turbulence      on;\n}\n", encoding="utf-8")
            ps7.add_decay_control(case)
            text = path.read_text(encoding="utf-8")
            block = text.split("kOmegaSSTCoeffs")[1].split("}")[0].split()
            self.assertEqual(block, ["{", "decayControl", "yes;", "kInf", "0.06;", "omegaInf", "395.778;"])
            with self.assertRaises(ValueError):
                ps7.add_decay_control(case)

    def test_generate_and_verify_real_cases_for_schemes_and_wall_functions(self):
        """Generate ahmed_25deg for current_spalding and tutorial_nutk and verify dicts."""
        doc = ps7.manifest_document(REPO_ROOT, part="step7")
        inputs = phase1.load_phase1_inputs()
        chosen = [
            e for e in doc["cases"]
            if e["benchmark"] == "ahmed_25deg"
            and e["name"] in (
                "p1_rel_s7_current_spalding_ahmed_25deg",
                "p1_rel_s7_tutorial_nutk_ahmed_25deg",
            )
        ]
        self.assertEqual(len(chosen), 2)

        with tempfile.TemporaryDirectory(prefix="rf_test_step7_") as tmpdir:
            tmp = Path(tmpdir)
            tmp_project = tmp / "project"
            (tmp_project / "configs").mkdir(parents=True)
            raw = json.loads((REPO_ROOT / "configs" / "config.json").read_text(encoding="utf-8"))
            raw["slurm"] = {
                **dict(raw.get("slurm") or {}),
                "qos": "cu_hpc",
                "partition": "cpu",
                "exclude": "cpu-dx360m4-[01-02]",
                "openfoam_module": ["GCC/11.3.0", "OpenMPI/4.1.4-GCC-11.3.0"],
                "openfoam_source": "/work/project/escience/Rapidamente/software/OpenFOAM-v2606/etc/bashrc",
            }
            (tmp_project / "configs" / "config.json").write_text(json.dumps(raw, indent=2), encoding="utf-8")

            for entry in chosen:
                case_dir = tmp / "cases" / entry["name"]
                generate_benchmark_case(
                    entry["benchmark"],
                    project_dir=tmp_project,
                    case_dir=case_dir,
                    n_procs=int(entry["n_procs"]),
                    config_overrides=phase1.case_config_layers(entry, inputs),
                )
                problems = ps7.verify_case_dir(entry, case_dir)
                self.assertEqual(problems, [], msg=f"Unexpected verify problems for {entry['name']}: {problems}")

            # Confirm the two arms actually differ on disk in fvSchemes and 0/nut
            cur_dir = tmp / "cases" / "p1_rel_s7_current_spalding_ahmed_25deg"
            tut_dir = tmp / "cases" / "p1_rel_s7_tutorial_nutk_ahmed_25deg"
            self.assertIn("bounded Gauss limitedLinear 1", (cur_dir / "system" / "fvSchemes").read_text("utf-8"))
            self.assertIn("nutUSpaldingWallFunction", (cur_dir / "0" / "nut").read_text("utf-8"))
            self.assertIn("bounded Gauss linearUpwindV grad(U)", (tut_dir / "system" / "fvSchemes").read_text("utf-8"))
            self.assertIn("Gauss linear corrected", (tut_dir / "system" / "fvSchemes").read_text("utf-8"))
            self.assertIn("nutkWallFunction", (tut_dir / "0" / "nut").read_text("utf-8"))
            self.assertIn("inletProbe", (cur_dir / "system" / "controlDict").read_text("utf-8"))
            # Confirm shipped v1.12.0 layers and product budgets carried through
            cfg = json.loads((cur_dir / "case_config.json").read_text("utf-8"))
            self.assertEqual(cfg["layers"]["featureAngle"], 60)
            self.assertEqual(cfg["layers"]["min_thickness_ratio"], 1.0)
            for key, val in prb.PRODUCT_BUDGETS["snap"].items():
                self.assertEqual(cfg["snap"][key], val)
            for key, val in prb.PRODUCT_BUDGETS["layers"].items():
                self.assertEqual(cfg["layers"][key], val)

    def test_format_summary_table_includes_errors_and_inlet_flag(self):
        fake_report = {
            "rows": [
                {
                    "name": "p1_rel_s7_current_spalding_ahmed_25deg",
                    "benchmark": "ahmed_25deg",
                    "present": True,
                    "bar": {"pass": True, "failures": []},
                    "run": {"status": "converged", "usable": True, "cd": 0.309, "cl": -0.38},
                    "score": {"cd_sim": 0.2832, "cl_sim": -0.3855},
                    "yplus_above_100_sq": 0.0846,
                    "inlet_turbulence": {"intensity_ratio": 0.448, "below_half_inlet": True},
                },
                {
                    "name": "p1_rel_s7_tutorial_nutk_tyrrell026_ground_h0112",
                    "benchmark": "tyrrell026_ground_h0112",
                    "present": True,
                    "bar": {"pass": True, "failures": []},
                    "run": {"status": "converged", "usable": True, "cd": 0.0726, "cl": 1.251},
                    "yplus_above_100_sq": 0.036,
                    "inlet_turbulence": {"intensity_ratio": 0.943, "below_half_inlet": False},
                },
            ]
        }
        table = ps7.format_summary_table(REPO_ROOT, fake_report)
        self.assertIn("`ahmed_25deg`", table)
        self.assertIn("`current_spalding`", table)
        self.assertIn("0.448 (<0.5)", table)
        self.assertIn("0.2832 (-5.3%)", table)  # body only, as the reference: (0.2832 - 0.299) / 0.299
        self.assertIn("-10.0%", table)  # (1.251 - 1.39) / 1.39
        del fake_report["rows"][0]["score"]  # a report without scores must not compare the total with the body
        self.assertNotIn("+3.3%", ps7.format_summary_table(REPO_ROOT, fake_report))


if __name__ == "__main__":
    unittest.main()
