"""Fast CI validation tests for RapidFOAM's public benchmark suite.

Checks without running OpenFOAM:
  1. Analytic Ahmed body (35 deg & 25 deg) and stilts STLs are strictly
     watertight, closed, outward-oriented 2-manifolds with exact published
     dimensions (1.044 x 0.389 x 0.288 m, 50 mm ground clearance).
  2. Every benchmark under ``benchmarks/`` has a valid ``reference.json`` with
     published citations and generates a complete OpenFOAM case via
     ``benchmarks.run_benchmark.generate_benchmark_case``.
  3. ``evaluate_benchmark`` scores pass/fail accurately on synthetic converged
     and diverged cases (including symmetry 2x Cd scaling).
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))
sys.path.insert(0, str(REPO_ROOT))

from benchmarks.ahmed.generate_stl import (  # noqa: E402
    CLEARANCE,
    HEIGHT,
    LENGTH,
    WIDTH,
    build_ahmed_body_triangles,
    build_ahmed_stilts_triangles,
)
from benchmarks.run_benchmark import (  # noqa: E402
    discover_benchmarks,
    evaluate_benchmark,
    generate_benchmark_case,
    load_benchmark_spec,
)
from benchmarks.wing.generate_stl import (  # noqa: E402
    _box_triangles,
    build_multi_element_triangles,
    build_wing_triangles,
    load_profile,
    multi_element_sections,
    table_section,
)


def _mesh_manifold_stats(tris):
    half_edges: dict[tuple, int] = {}
    signed_vol = 0.0
    zero_area = 0
    xs, ys, zs = [], [], []
    for normal, v1, v2, v3 in tris:
        if normal == (0.0, 0.0, 0.0):
            zero_area += 1
        signed_vol += (
            v1[0] * (v2[1] * v3[2] - v2[2] * v3[1])
            + v1[1] * (v2[2] * v3[0] - v2[0] * v3[2])
            + v1[2] * (v2[0] * v3[1] - v2[1] * v3[0])
        ) / 6.0
        pts = []
        for v in (v1, v2, v3):
            xs.append(v[0])
            ys.append(v[1])
            zs.append(v[2])
            pts.append((round(v[0], 9), round(v[1], 9), round(v[2], 9)))
        for a, b in ((pts[0], pts[1]), (pts[1], pts[2]), (pts[2], pts[0])):
            half_edges[(a, b)] = half_edges.get((a, b), 0) + 1
    unmatched = [
        e for e, cnt in half_edges.items()
        if cnt != 1 or half_edges.get((e[1], e[0]), 0) != 1
    ]
    bbox = ((min(xs), min(ys), min(zs)), (max(xs), max(ys), max(zs)))
    return signed_vol, zero_area, len(unmatched), bbox


def _write_force_dat(fdir: Path, half_drag: float) -> None:
    """Write 50 identical iterations of an OpenFOAM force.dat with drag along -z."""
    header = "# Time total_x total_y total_z pressure_x pressure_y pressure_z viscous_x viscous_y viscous_z"
    fdir.mkdir(parents=True)
    lines = [header] + [
        f"{i} 0.0 0.0 {-half_drag} 0.0 0.0 {-half_drag} 0.0 0.0 0.0" for i in range(1, 51)
    ]
    (fdir / "force.dat").write_text("\n".join(lines) + "\n", encoding="utf-8")


class BenchmarkSuiteTest(unittest.TestCase):
    def test_ahmed_stls_are_watertight_and_dimensionally_exact(self):
        for slant in (25.0, 35.0):
            with self.subTest(slant=slant):
                tris = build_ahmed_body_triangles(slant)
                vol, zero_area, unmatched, (bmin, bmax) = _mesh_manifold_stats(tris)
                self.assertEqual(zero_area, 0)
                self.assertEqual(unmatched, 0)
                self.assertGreater(vol, 0.10)
                self.assertAlmostEqual(bmin[0], -WIDTH / 2.0, places=6)
                self.assertAlmostEqual(bmax[0], WIDTH / 2.0, places=6)
                self.assertAlmostEqual(bmin[1], CLEARANCE, places=6)
                self.assertAlmostEqual(bmax[1], CLEARANCE + HEIGHT, places=6)
                self.assertAlmostEqual(bmin[2], 0.0, places=6)
                self.assertAlmostEqual(bmax[2], LENGTH, places=6)

        for half in (False, True):
            with self.subTest(half_stilts=half):
                tris = build_ahmed_stilts_triangles(half_model=half)
                vol, zero_area, unmatched, (bmin, _bmax) = _mesh_manifold_stats(tris)
                self.assertEqual(zero_area, 0)
                self.assertEqual(unmatched, 0)
                self.assertGreater(vol, 0.0)
                self.assertAlmostEqual(bmin[1], 0.0, places=6)
                if half:
                    self.assertGreater(bmin[0], 0.0)

    def test_ahmed_stilts_sit_where_the_papers_put_them(self):
        # Ahmed et al. (1984) Fig. 1 / Meile et al. (2011) Fig. 1: stilt centres 202 mm and
        # 672 mm behind the nose (202 / 470 / 372 mm), 163.5 mm from the centreline.
        tris = build_ahmed_stilts_triangles(half_model=True)
        zs = [v[2] for _n, *vs in tris for v in vs]
        xs = [v[0] for _n, *vs in tris for v in vs]
        rear = [z for z in zs if z < LENGTH / 2.0]
        front = [z for z in zs if z > LENGTH / 2.0]
        self.assertAlmostEqual((min(rear) + max(rear)) / 2.0, 0.372, places=6)
        self.assertAlmostEqual((min(front) + max(front)) / 2.0, LENGTH - 0.202, places=6)
        self.assertAlmostEqual((min(xs) + max(xs)) / 2.0, 0.1635, places=6)

    def test_wing_stls_are_watertight_and_correctly_placed(self):
        for code, chord, span, aoa, rh in (
            ("0012", 0.30, 0.90, 8.0, None),
            ("4412", 0.25, 0.50, 4.0, 0.0375),
        ):
            with self.subTest(code=code):
                tris = build_wing_triangles(code, chord=chord, half_span=span, aoa_deg=aoa, ride_height=rh)
                vol, zero_area, unmatched, (bmin, bmax) = _mesh_manifold_stats(tris)
                self.assertEqual(zero_area, 0)
                self.assertEqual(unmatched, 0)
                self.assertGreater(vol, 0.0)
                self.assertAlmostEqual(bmin[0], -span, places=6)
                self.assertAlmostEqual(bmax[0], span, places=6)
                if rh is not None:
                    self.assertAlmostEqual(bmin[1], rh, places=6)
        ep_tris = _box_triangles(0.50, 0.505, 0.015, 0.12, -0.14, 0.14)
        vol, zero_area, unmatched, _ = _mesh_manifold_stats(ep_tris)
        self.assertEqual(zero_area, 0)
        self.assertEqual(unmatched, 0)
        self.assertGreater(vol, 0.0)

    def test_tabulated_profile_wing_is_watertight_and_follows_the_table(self):
        chord, span, rh = 0.2234, 0.55, 0.025
        prof = load_profile("tyrrell026")
        loop, le = table_section("tyrrell026", chord=chord)
        self.assertEqual(len(loop), 2 * le + 1)

        # The spline passes through every published point and keeps the section open.
        pts = {(round(z, 9), round(y, 9)) for z, y in loop}
        for x, y in prof["suction"] + prof["pressure"]:
            self.assertIn((round(0.5 * chord - x * chord, 9), round(y * chord, 9)), pts)
        for k in range(1, le + 1):
            self.assertGreater(loop[le + k][1], loop[le - k][1])  # pressure above suction

        tris = build_wing_triangles("tyrrell026", chord=chord, half_span=span, aoa_deg=0.0, ride_height=rh)
        vol, zero_area, unmatched, (bmin, bmax) = _mesh_manifold_stats(tris)
        self.assertEqual(zero_area, 0)
        self.assertEqual(unmatched, 0)
        self.assertAlmostEqual(bmin[1], rh, places=9)
        self.assertAlmostEqual(bmin[2], -0.5 * chord, places=9)
        self.assertAlmostEqual(bmax[2], 0.5 * chord, places=9)

        # Caps do not fold over themselves: their total |area| equals the section area.
        n = len(loop)
        section_area = 0.5 * abs(sum(
            loop[i][0] * loop[(i + 1) % n][1] - loop[(i + 1) % n][0] * loop[i][1] for i in range(n)
        ))
        self.assertAlmostEqual(vol, section_area * 2.0 * span, places=9)
        cap_area = 0.0
        for _normal, v1, v2, v3 in tris:
            if v1[0] == v2[0] == v3[0] == span:
                cap_area += 0.5 * abs((v2[2] - v1[2]) * (v3[1] - v1[1]) - (v3[2] - v1[2]) * (v2[1] - v1[1]))
        self.assertAlmostEqual(cap_area, section_area, places=9)

        # Blunt trailing edge of 0.0073c, as published.
        self.assertAlmostEqual(loop[-1][1] - loop[0][1], 0.0073 * chord, places=9)

    def test_multi_element_wing_keeps_the_published_layout(self):
        # Zerihan (2001) double-element wing: Tables 3 and 4 share one frame (c = 380 mm).
        c, half_span, rh = 0.38, 0.55, 0.15
        main = {"name": "wing", "code": "zerihan_de_main"}
        datum = {"name": "flap", "code": "zerihan_de_flap"}
        low = {**datum, "deflection_deg": -8.5, "pivot": [0.567, 0.076]}

        # Table 3 is Table 2 (single element) scaled from 223.4 mm to the 380 mm chord.
        single, double = load_profile("tyrrell026"), load_profile("zerihan_de_main")
        for a, b in zip(single["suction"] + single["pressure"], double["suction"] + double["pressure"]):
            self.assertAlmostEqual(a[0] * 223.4 / 380.0, b[0], delta=2e-4)
            self.assertAlmostEqual(a[1] * 223.4 / 380.0, b[1], delta=2e-4)

        def main_le_to_flap_te_mm(flap):
            secs = multi_element_sections([main, flap], chord=c, ride_height=rh)
            (le_z, le_y) = max(secs["wing"][0], key=lambda p: p[0])
            te = secs["flap"][0]
            te_mid = ((te[0][0] + te[-1][0]) / 2.0, (te[0][1] + te[-1][1]) / 2.0)
            return 1000.0 * ((le_z - te_mid[0]) ** 2 + (le_y - te_mid[1]) ** 2) ** 0.5, secs

        # Section 2.2.2: 378.9 mm at the datum flap, 381.5 mm at -8.5 deg (which fixes the
        # pivot and the sign of the deflection).
        length, secs = main_le_to_flap_te_mm(datum)
        self.assertAlmostEqual(length, 378.9, delta=0.3)
        self.assertAlmostEqual(main_le_to_flap_te_mm(low)[0], 381.5, delta=0.3)

        # One body: the lowest point of the whole wing sits at the ride height, the flap
        # stays above and behind the main element, and the slot stays open.
        all_y = [y for sec, _ in secs.values() for _, y in sec]
        self.assertAlmostEqual(min(all_y), rh, places=9)
        self.assertGreater(min(y for _, y in secs["flap"][0]), rh)

        parts = build_multi_element_triangles([main, low], chord=c, half_span=half_span, ride_height=rh)
        self.assertEqual(set(parts), {"wing", "flap"})
        for name, tris in parts.items():
            vol, zero_area, unmatched, _ = _mesh_manifold_stats(tris)
            self.assertEqual(zero_area, 0, name)
            self.assertEqual(unmatched, 0, name)
            self.assertGreater(vol, 0.0, name)

        with self.assertRaises(ValueError):
            multi_element_sections([main, {**datum, "deflection_deg": 5.0}], chord=c)  # no pivot

    def test_unknown_wing_profile_is_rejected(self):
        with self.assertRaises(ValueError):
            build_wing_triangles("no_such_profile", chord=0.2, half_span=0.5)

    def test_all_benchmarks_have_valid_reference_and_generate_cleanly(self):
        benches = discover_benchmarks()
        for expected in (
            "ahmed_0deg",
            "ahmed_12_5deg",
            "ahmed_25deg",
            "ahmed_35deg",
            "naca0012_wing_a8",
            "naca4412_ground_h015",
            "tyrrell026_ground_h0448",
            "tyrrell026_ground_h0224",
            "tyrrell026_ground_h0112",
            "tyrrell026_freestream",
            "zerihan_double_datum_h0395",
            "zerihan_double_datum_h0158",
            "zerihan_double_low_h0395",
        ):
            self.assertIn(expected, benches)

        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp)
            for name in benches:
                with self.subTest(benchmark=name):
                    ref, cfg, _ = load_benchmark_spec(name)
                    self.assertEqual(ref["name"], name)
                    self.assertTrue(ref.get("sources"))
                    self.assertTrue(
                        ref["reference"].get("cd") is not None
                        or ref["reference"].get("cl") is not None
                    )
                    self.assertGreater(ref["conditions"]["aref_full_m2"], 0.0)

                    case_dir = generate_benchmark_case(
                        name,
                        project_dir=tmp_root,
                        case_dir=tmp_root / name,
                        fidelity="fast",
                        reporter=lambda _: None,
                    )
                    self.assertEqual(case_dir, tmp_root / name)
                    self.assertTrue((case_dir / "system" / "blockMeshDict").is_file())
                    self.assertTrue((case_dir / "system" / "snappyHexMeshDict").is_file())
                    self.assertTrue((case_dir / "Allrun.parallel").is_file())
                    self.assertTrue((case_dir / "run.sh").is_file())
                    control = (case_dir / "system" / "controlDict").read_text(encoding="utf-8")
                    self.assertIn(str(ref["conditions"]["aref_full_m2"]), control)

    def test_generate_inherits_slurm_modules_from_project_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp)
            (tmp_root / "configs").mkdir()
            (tmp_root / "configs" / "config.json").write_text(
                json.dumps({
                    "slurm": {
                        "qos": "cu_hpc",
                        "openfoam_module": ["GCC/11.3.0", "OpenMPI/4.1.4-GCC-11.3.0"],
                        "openfoam_source": "$HOME/OpenFOAM/OpenFOAM-v2606/etc/bashrc",
                    }
                }),
                encoding="utf-8",
            )
            case_dir = generate_benchmark_case(
                "ahmed_35deg",
                project_dir=tmp_root,
                case_dir=tmp_root / "out",
                fidelity="fast",
                reporter=lambda _: None,
            )
            run_sh = (case_dir / "run.sh").read_text(encoding="utf-8")
            self.assertIn("module load GCC/11.3.0", run_sh)
            self.assertIn("module load OpenMPI/4.1.4-GCC-11.3.0", run_sh)

    def test_benchmark_slurm_keys_merge_over_project_config(self):
        # A benchmark's own slurm.time must not drop the project's cluster
        # modules (the whole block used to be replaced).
        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp)
            (tmp_root / "configs").mkdir()
            (tmp_root / "configs" / "config.json").write_text(
                json.dumps({"slurm": {
                    "openfoam_module": ["GCC/11.3.0"],
                    "exclude": "cpu-dx360m4-[01-02]",
                    "time": "02:00:00",
                }}),
                encoding="utf-8",
            )
            _, cfg, _ = load_benchmark_spec("ahmed_35deg")
            self.assertEqual(cfg["slurm"]["time"], "20:00:00")
            case_dir = generate_benchmark_case(
                "ahmed_35deg",
                project_dir=tmp_root,
                case_dir=tmp_root / "out",
                fidelity="fast",
                reporter=lambda _: None,
            )
            run_sh = (case_dir / "run.sh").read_text(encoding="utf-8")
            self.assertIn("module load GCC/11.3.0", run_sh)
            self.assertIn("cpu-dx360m4-[01-02]", run_sh)
            self.assertIn("20:00:00", run_sh)
            self.assertNotIn("02:00:00", run_sh)

    def test_evaluate_benchmark_scores_pass_fail_and_divergence(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp)
            case_dir = generate_benchmark_case(
                "ahmed_35deg",
                project_dir=tmp_root,
                case_dir=tmp_root / "ahmed_35deg",
                fidelity="fast",
                reporter=lambda _: None,
            )
            # Half-body drag that yields Cd_full = 0.265 (5.0% below the 0.279 reference, within 10%):
            # q = 0.5 * 1.225 * 40^2 = 980 Pa; Aref = 0.112032 m^2 -> q*Aref = 109.79136 N
            # F_full = 0.265 * 109.79136 = 29.09471 N -> F_half = 14.547355 N
            # Stilts add F_half = 1.45 N (Cd_full 0.02641), so the total is 0.29141.
            _write_force_dat(case_dir / "postProcessing" / "forces" / "0", 14.547355 + 1.45)
            _write_force_dat(case_dir / "postProcessing" / "forces_ahmed_body" / "0", 14.547355)
            _write_force_dat(case_dir / "postProcessing" / "forces_ahmed_stilts" / "0", 1.45)

            report = evaluate_benchmark("ahmed_35deg", case_dir)
            self.assertTrue(report["passed"])
            self.assertEqual(report["force_basis"], "parts: ahmed_body")
            self.assertIsNone(report["force_basis_error"])
            self.assertAlmostEqual(report["cd_sim"], 0.265, places=3)
            self.assertAlmostEqual(report["cd_total"], 0.29141, places=3)
            self.assertAlmostEqual(abs(report["cd_error_pct"]), 5.02, places=1)

            # Diverged monitor status must fail benchmark even with plausible force numbers
            (case_dir / "monitor_status.json").write_text(
                json.dumps({"status": "diverged", "iteration": 50}), encoding="utf-8"
            )
            div_report = evaluate_benchmark("ahmed_35deg", case_dir)
            self.assertFalse(div_report["passed"])
            self.assertEqual(div_report["status"], "diverged")

    def test_ahmed_references_score_body_only_forces(self):
        # Ahmed 1984 and Meile 2011 subtract the stilts' tare drag from their data.
        for name in ("ahmed_0deg", "ahmed_12_5deg", "ahmed_25deg", "ahmed_35deg"):
            with self.subTest(benchmark=name):
                ref, _cfg, _ = load_benchmark_spec(name)
                self.assertEqual(ref["reference"].get("force_parts"), ["ahmed_body"])
        for name in ("naca0012_wing_a8", "naca4412_ground_h015"):
            with self.subTest(benchmark=name):
                ref, _cfg, _ = load_benchmark_spec(name)
                self.assertFalse(ref["reference"].get("force_parts"))

    def test_missing_part_forces_fail_instead_of_falling_back_to_total(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp)
            case_dir = generate_benchmark_case(
                "ahmed_35deg",
                project_dir=tmp_root,
                case_dir=tmp_root / "ahmed_35deg",
                fidelity="fast",
                reporter=lambda _: None,
            )
            # The total alone would pass (Cd 0.265), but the body part is not available.
            _write_force_dat(case_dir / "postProcessing" / "forces" / "0", 14.547355)
            _write_force_dat(case_dir / "postProcessing" / "forces_ahmed_stilts" / "0", 1.45)

            report = evaluate_benchmark("ahmed_35deg", case_dir)
            self.assertFalse(report["passed"])
            self.assertIsNone(report["cd_sim"])
            self.assertIn("ahmed_body", report["force_basis_error"])
            self.assertAlmostEqual(report["cd_total"], 0.265, places=3)

    def test_case_run_at_another_speed_is_not_scored(self):
        # Coefficients use the reference's dynamic pressure, so a case generated
        # before the benchmark's speed changed must be refused, not mis-scored.
        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp)
            case_dir = generate_benchmark_case(
                "ahmed_35deg",
                project_dir=tmp_root,
                case_dir=tmp_root / "ahmed_35deg",
                fidelity="fast",
                reporter=lambda _: None,
            )
            _write_force_dat(case_dir / "postProcessing" / "forces_ahmed_body" / "0", 14.0)
            case_cfg_path = case_dir / "case_config.json"
            case_cfg = json.loads(case_cfg_path.read_text(encoding="utf-8"))
            case_cfg["flow"]["velocity"] = 60.0
            case_cfg_path.write_text(json.dumps(case_cfg), encoding="utf-8")

            with self.assertRaisesRegex(ValueError, "velocity 60 m/s"):
                evaluate_benchmark("ahmed_35deg", case_dir)

    def test_ahmed_runs_at_the_speed_of_its_scored_reference(self):
        # 25 and 35 deg are scored against Meile et al. (40 m/s), 0 and 12.5 deg
        # against Ahmed et al. (60 m/s, Re_L 4.29e6).
        for name, speed, reynolds in (
            ("ahmed_0deg", 60.0, 4.29e6),
            ("ahmed_12_5deg", 60.0, 4.29e6),
            ("ahmed_25deg", 40.0, 2.75e6),
            ("ahmed_35deg", 40.0, 2.75e6),
        ):
            with self.subTest(benchmark=name):
                ref, cfg, _ = load_benchmark_spec(name)
                cond = ref["conditions"]
                self.assertEqual(cfg["flow"]["velocity"], speed)
                self.assertEqual(cond["velocity_m_s"], speed)
                self.assertEqual(cfg["fluid"]["nu"], cond["nu_m2_s"])
                re_l = speed * cond["length_m"] / cond["nu_m2_s"]
                self.assertAlmostEqual(re_l / reynolds, 1.0, delta=0.005)
                self.assertAlmostEqual(cond["reynolds_length"] / re_l, 1.0, delta=1e-4)

    def test_wing_benchmarks_share_the_wall_resolved_mesh(self):
        # The single- and double-element Zerihan wings are compared on one mesh recipe
        # (y+ ~ 1 layers and the relaxed layer gate); a drift in one set would make the
        # two sets of results incomparable.
        names = (
            "tyrrell026_ground_h0448",
            "tyrrell026_ground_h0224",
            "tyrrell026_ground_h0112",
            "tyrrell026_freestream",
            "zerihan_double_datum_h0395",
            "zerihan_double_datum_h0158",
            "zerihan_double_low_h0395",
        )
        _, baseline, _ = load_benchmark_spec("tyrrell026_ground_h0112")
        for name in names:
            with self.subTest(benchmark=name):
                _, cfg, _ = load_benchmark_spec(name)
                layers = dict(cfg["layers"])
                expected = dict(baseline["layers"])
                if name == "tyrrell026_freestream":  # far from the floor: no ground layers
                    for key in ("ground_layers", "ground_n_layers"):
                        layers.pop(key, None)
                        expected.pop(key, None)
                self.assertEqual(layers, expected)
                self.assertEqual(cfg["mesh_quality"]["layering_relaxed"], baseline["mesh_quality"]["layering_relaxed"])
                self.assertEqual(cfg["slurm"]["time"], "16:00:00")


class PlotBenchmarksTest(unittest.TestCase):
    """plot_benchmarks.py helpers that do not need matplotlib."""

    def test_plots_read_the_case_recorded_in_results(self):
        from benchmarks.plot_benchmarks import case_dir_for

        root = Path("cases")
        # A re-run in its own folder: the recorded case wins over bench_<name>.
        self.assertEqual(case_dir_for("ahmed_0deg", {"case_dir": "cases/bench_ahmed_0deg_60ms"}, root),
                         root / "bench_ahmed_0deg_60ms")
        self.assertEqual(case_dir_for("x", {"case_dir": "cases\\bench_x_yplus1"}, root), root / "bench_x_yplus1")
        # Older results without the field.
        self.assertEqual(case_dir_for("ahmed_25deg", {}, root), root / "bench_ahmed_25deg")

    def test_every_recorded_result_names_its_case(self):
        for res_path in sorted((REPO_ROOT / "benchmarks").glob("*/results.json")):
            with self.subTest(benchmark=res_path.parent.name):
                res = json.loads(res_path.read_text(encoding="utf-8"))
                self.assertTrue(res.get("case_dir"))

    def test_error_labels_keep_their_sign(self):
        from benchmarks.plot_benchmarks import signed_error_pct

        # results.json stores |error|; an under-prediction must still be labelled negative.
        self.assertAlmostEqual(signed_error_pct(0.29637, 0.299), -0.88, places=2)
        self.assertAlmostEqual(signed_error_pct(0.26813, 0.25), 7.25, places=2)


if __name__ == "__main__":
    unittest.main()
