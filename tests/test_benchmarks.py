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

import contextlib
import io
import json
import shutil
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
from benchmarks.drivaer_notchback.prepare_geometry import convert, group_of  # noqa: E402
from benchmarks.ev_car import prepare_geometry as ev_prep  # noqa: E402
from benchmarks.motorbike import prepare_geometry as motorbike_prep  # noqa: E402
from benchmarks.run_benchmark import (  # noqa: E402
    discover_benchmarks,
    evaluate_benchmark,
    generate_benchmark_case,
    load_benchmark_spec,
    merge_config,
)
from benchmarks.sensitivity import (  # noqa: E402
    check_study,
    discover_studies,
    load_study,
    mesh_metrics,
    summarise,
    variant_case_name,
    variant_override_layers,
    variant_overrides,
)
from benchmarks.windsor_squareback_nw import prepare_geometry as windsor_prep  # noqa: E402
from benchmarks.windsor_squareback_ww import prepare_geometry as windsor_ww_prep  # noqa: E402
from benchmarks.wing.generate_stl import (  # noqa: E402
    _box_triangles,
    build_multi_element_triangles,
    build_wing_triangles,
    load_profile,
    multi_element_sections,
    table_section,
)
from rapidfoam.geometry.stl import is_binary_stl, read_stl, write_stl  # noqa: E402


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
            "drivaer_notchback",
            "ev_car",
            "motorbike",
            "windsor_squareback_nw",
            "windsor_squareback_ww",
        ):
            self.assertIn(expected, benches)

        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp)
            for name in benches:
                with self.subTest(benchmark=name):
                    ref, cfg, _ = load_benchmark_spec(name)
                    self.assertEqual(ref["name"], name)
                    self.assertTrue(ref.get("sources"))
                    has_value = (ref["reference"].get("cd") is not None
                                 or ref["reference"].get("cl") is not None)
                    # A cost-only case (budget or cost reference) has no measured force to score.
                    self.assertEqual(has_value, not ref.get("cost_only"))
                    self.assertGreater(ref["conditions"]["aref_full_m2"], 0.0)
                    geometry = ref.get("geometry") or {}
                    if geometry.get("external") and not all(
                        (benches[name] / f).is_file() for f in geometry["files"]
                    ):
                        continue  # not prepared here; DrivAerBenchmarkTest generates it from stand-ins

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
            # Recorded paths use forward slashes on every OS (a Windows run wrote "cases\\...").
            self.assertNotIn("\\", report["case_dir"])
            self.assertEqual(Path(report["case_dir"]), case_dir)

            # Diverged monitor status must fail benchmark even with plausible force numbers
            (case_dir / "monitor_status.json").write_text(
                json.dumps({"status": "diverged", "iteration": 50}), encoding="utf-8"
            )
            div_report = evaluate_benchmark("ahmed_35deg", case_dir)
            self.assertFalse(div_report["passed"])
            self.assertEqual(div_report["status"], "diverged")

    def test_study_benchmarks_have_uncertainty_and_inlet_turbulence_fields(self):
        names = (
            "ahmed_0deg", "ahmed_12_5deg", "ahmed_25deg", "ahmed_35deg",
            "tyrrell026_freestream", "tyrrell026_ground_h0112",
            "zerihan_double_datum_h0158", "zerihan_double_datum_h0395",
            "zerihan_double_low_h0395", "windsor_squareback_nw", "ev_car", "motorbike",
        )
        for name in names:
            with self.subTest(benchmark=name):
                ref, _cfg, _dir = load_benchmark_spec(name)
                cond = ref["conditions"]
                self.assertIsInstance(cond.get("turbulence_intensity"), (int, float))
                self.assertTrue(cond.get("turbulence_intensity_source"))
                unc = ref.get("uncertainty")
                self.assertIsInstance(unc, dict)
                for metric in ("cd", "cl"):
                    block = unc.get(metric)
                    self.assertIsInstance(block, dict)
                    for key in ("source_stated", "read_off", "repeatability", "inter_source_scatter", "note"):
                        self.assertIn(key, block)
                self.assertTrue(unc.get("note"))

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
                self.assertNotIn("\\", res["case_dir"])  # portable: forward slashes only

    def test_error_labels_keep_their_sign(self):
        from benchmarks.plot_benchmarks import signed_error_pct

        # results.json stores |error|; an under-prediction must still be labelled negative.
        self.assertAlmostEqual(signed_error_pct(0.29637, 0.299), -0.88, places=2)
        self.assertAlmostEqual(signed_error_pct(0.26813, 0.25), 7.25, places=2)

    def test_summary_bar_does_not_call_an_unusable_run_a_pass(self):
        from benchmarks.plot_benchmarks import RED, _verdict_color, bar_tag

        self.assertEqual(bar_tag({"cd_ok": True, "usable": True}, "cd"), "PASS")
        self.assertEqual(bar_tag({"cd_ok": False, "usable": True}, "cd"), "FAIL")
        self.assertEqual(bar_tag({"cd_ok": True, "usable": False}, "cd"), "IN BAND,\nRUN NOT USABLE")
        # Only a PASS is drawn in the pass colour; a FAIL or an unusable run is red.
        self.assertNotEqual(_verdict_color("PASS"), RED)
        for tag in ("FAIL", "IN BAND, RUN NOT USABLE"):
            self.assertEqual(_verdict_color(tag), RED)

    def test_summary_chart_shows_every_scored_number_once(self):
        from benchmarks.plot_benchmarks import AHMED, CAR, CHECKS, FLAP_CURVES, TYRRELL, WING_DRAG

        benches = discover_benchmarks()
        for name, key, _label in WING_DRAG + CAR + CHECKS:
            with self.subTest(benchmark=name, key=key):
                self.assertIn(name, benches)
                ref, _cfg, _dir = load_benchmark_spec(name)
                self.assertIsNotNone(ref["reference"][key])
        shown = [(n, "cd") for n in AHMED] + [(n, "cl") for n, _ in TYRRELL]
        shown += [(n, "cl") for _setting, names, _m, _c in FLAP_CURVES for n in names]
        shown += [(n, k) for n, k, _label in WING_DRAG + CAR + CHECKS]
        self.assertEqual(len(shown), len(set(shown)))
        for res_path in sorted((REPO_ROOT / "benchmarks").glob("*/results.json")):
            ref, _cfg, _dir = load_benchmark_spec(res_path.parent.name)
            for key in ("cd", "cl"):
                if ref["reference"].get(key) is not None:
                    with self.subTest(benchmark=res_path.parent.name, key=key):
                        self.assertIn((res_path.parent.name, key), shown)

    def test_summary_flap_curves_come_from_measured_curves(self):
        from benchmarks.plot_benchmarks import FLAP_CURVES

        for _setting, names, _m, _c in FLAP_CURVES:
            ref, _cfg, _dir = load_benchmark_spec(names[0])
            points = ref["reference_curve"]["points"]
            self.assertGreaterEqual(len(points), 2)
            # Every run on a curve shares that curve's reference data.
            for name in names[1:]:
                other, _cfg, _dir = load_benchmark_spec(name)
                self.assertEqual(other["reference_curve"]["points"], points)

    def test_plausibility_checks_are_found_from_their_sources(self):
        from benchmarks.plot_benchmarks import AHMED, CAR, CHECKS, FLAP_CURVES, TYRRELL, is_plausibility_check

        checks = {n for n, _k, _l in CHECKS}
        validation = set(AHMED) | {n for n, _ in TYRRELL} | {n for n, _k, _l in CAR}
        validation |= {n for _s, names, _m, _c in FLAP_CURVES for n in names}
        for name in sorted(checks | validation):
            with self.subTest(benchmark=name):
                ref, _cfg, _dir = load_benchmark_spec(name)
                self.assertEqual(is_plausibility_check(ref), name in checks)
        self.assertTrue(is_plausibility_check({"sources": [{"citation": "Theory estimate, lifting line"}]}))
        self.assertFalse(is_plausibility_check({"sources": [{"citation": "Ahmed, S. R. (1984). Wake."}]}))

    def test_ahmed_panel_reads_angles_and_sources_from_the_references(self):
        from benchmarks.plot_benchmarks import AHMED, ahmed_series

        series = ahmed_series()
        angles = series["angles"]
        self.assertEqual(len(angles), len(AHMED))
        self.assertEqual(angles, sorted(angles))
        for name, angle in zip(AHMED, angles):
            # The case name carries the angle too (ahmed_12_5deg -> 12.5).
            self.assertAlmostEqual(float(name[len("ahmed_"):-len("deg")].replace("_", ".")), angle)
        covered = []
        for label, idx in series["groups"]:
            refs = [load_benchmark_spec(AHMED[i])[0] for i in idx]
            # One group = one scored source at one speed; nothing is joined across groups.
            self.assertEqual(len({r["sources"][0]["citation"] for r in refs}), 1)
            speeds = {float(r["conditions"]["velocity_m_s"]) for r in refs}
            self.assertEqual(len(speeds), 1)
            self.assertIn(f"({speeds.pop():g} m/s)", label)
            covered += idx
        self.assertEqual(sorted(covered), list(range(len(AHMED))))
        self.assertGreaterEqual(len(series["groups"]), 2)

    def test_yplus_span_leaves_out_ground_and_endplates(self):
        from unittest import mock

        from benchmarks import plot_benchmarks

        res = {"yplus": {"patches": {"wing": {"average": 1.5}, "flap": {"average": 7.1},
                                     "ground": {"average": 19.0}, "wing_endplate": {"average": 11.0}}}}
        with mock.patch.object(plot_benchmarks, "_load", return_value=({}, res)):
            self.assertEqual(plot_benchmarks._yplus_span(["x"]), (1.5, 7.1))


class SensitivityStudyTest(unittest.TestCase):
    """benchmarks/sensitivity.py: study files, config merging and the comparison maths."""

    def test_variant_case_dir_is_recorded_with_forward_slashes(self):
        from benchmarks.sensitivity import _variant_entry

        study = {"name": "presets_ahmed_25deg", "benchmark": "ahmed_25deg"}
        entry = _variant_entry(study, {"name": "fast"}, REPO_ROOT / "cases" / "not_there")
        self.assertEqual(entry["case_dir"], "cases/not_there/sens_presets_ahmed_25deg_fast")
        self.assertEqual(entry["note"], "case not generated")

    def test_merge_config_merges_nested_and_deletes_null(self):
        base = {"layers": {"n_layers": 26, "first_layer_thickness": 1.5e-5}, "fidelity": "standard"}
        merged = merge_config(base, {"layers": {"n_layers": 20, "first_layer_thickness": None}, "fidelity": "fine"})
        self.assertEqual(merged, {"layers": {"n_layers": 20}, "fidelity": "fine"})
        self.assertEqual(base["layers"]["n_layers"], 26)  # input untouched
        self.assertNotIn("layers", merge_config(base, {"layers": None}))

    def test_archived_studies_stay_loadable_and_a_current_one_wins(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "archive").mkdir()
            (root / "archive" / "old.json").write_text("{}", encoding="utf-8")
            (root / "archive" / "same.json").write_text("{}", encoding="utf-8")
            (root / "same.json").write_text("{}", encoding="utf-8")
            found = discover_studies(root)
        self.assertEqual(list(found), ["old", "same"])
        self.assertEqual(found["old"].parent.name, "archive")
        self.assertEqual(found["same"].parent, root)
        # The shipped finished studies were archived, and the folder keeps only the current plan.
        self.assertEqual(discover_studies()["search_fast_r2"].parent.name, "archive")

    def test_every_study_is_valid_and_generates(self):
        studies = discover_studies()
        self.assertGreaterEqual(len(studies), 8)
        stage1 = []
        for name in studies:
            study = load_study(name)
            self.assertEqual(check_study(study, name), [])
            if study.get("stage") == 1:
                stage1.append(name)
            if study["kind"] == "search":  # many benchmarks; covered by tests/test_sensitivity_search.py
                continue
            ref, base_cfg, bench_dir = load_benchmark_spec(study["benchmark"])
            is_external = isinstance(ref.get("geometry"), dict) and ref["geometry"].get("external")
            for variant in study["variants"]:
                with self.subTest(study=name, variant=variant["name"]):
                    overrides = variant_overrides(study, variant)
                    self.assertEqual(overrides["case_name"], variant_case_name(name, variant["name"]))
                    layers = variant_override_layers(study, variant)
                    self.assertEqual(layers[-1], overrides)
                    # Preset studies, and mesh screens built on a preset base, must start from the
                    # bare preset. A mesh screen with no base (e.g. endplate_tyrrell026_h0112)
                    # deliberately keeps the benchmark's own layer block.
                    if study["kind"] == "presets" or (study["kind"] == "mesh" and variant.get("base") is not None):
                        merged = base_cfg
                        for layer in layers[:1]:  # the preset (or the base preset) alone
                            merged = merge_config(merged, layer)
                        self.assertNotIn("layers", merged)
                        self.assertNotIn("mesh_quality", merged)
                    with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
                        tmp_path = Path(tmp)
                        bench_root = REPO_ROOT / "benchmarks"
                        if is_external:
                            bench_root = tmp_path / "benchmarks"
                            dst = bench_root / study["benchmark"]
                            shutil.copytree(bench_dir, dst,
                                            ignore=shutil.ignore_patterns("*.stl", "*.gz", "__pycache__"))
                            for fname in ref["geometry"]["files"]:
                                stem = Path(fname).stem
                                write_stl(dst / fname, stem, _box_triangles(-0.8, 3.8, -0.95, 0.95, -0.3176, 1.1))
                        generate_benchmark_case(
                            study["benchmark"], root=bench_root, project_dir=tmp_path,
                            case_dir=tmp_path / "case", dry_run=True, config_overrides=layers,
                        )
        self.assertEqual(
            sorted(stage1),
            [
                "presets_ahmed_25deg",
                "presets_drivaer_notchback",
                "presets_tyrrell026_freestream",
                "presets_tyrrell026_ground_h0112",
            ],
        )

    def test_check_study_rejects_missing_thresholds_and_gaps(self):
        study = load_study("grid_tyrrell026_h0112")
        broken = dict(study, thresholds={})
        self.assertTrue(any("thresholds" in p for p in check_study(broken)))
        gap = json.loads(json.dumps(study))
        gap["variants"][1]["position"] = 5
        self.assertTrue(any("positions" in p for p in check_study(gap)))
        bad_stage = dict(study, stage=9)
        self.assertTrue(any("stage" in p for p in check_study(bad_stage)))
        preset_study = json.loads(json.dumps(load_study("presets_ahmed_25deg")))
        preset_study["variants"][0]["overrides"]["fidelity"] = "ultra"
        self.assertTrue(any("fidelity" in p for p in check_study(preset_study)))

    def test_presets_summary_scores_against_benchmark_tolerances(self):
        study = {
            "name": "presets_test", "stage": 1, "kind": "presets",
            "benchmark": "tyrrell026_ground_h0112", "question": "q", "decision": "d",
            "thresholds": {"benchmark_tolerance": True, "cl_tolerance_pct": 10.0, "cd_tolerance_pct": 20.0},
        }
        baseline = {"name": "baseline", "run": False}
        variants = [
            {"name": "fast", "run": True, "passed": False, "usable": True, "status": "converged",
             "cd": 0.090, "cd_ref": 0.066, "cd_ok": False, "cl": 1.10, "cl_ref": 1.39, "cl_ok": False, "hours": 0.5},
            {"name": "standard", "run": True, "passed": True, "usable": True, "status": "completed",
             "cd": 0.070, "cd_ref": 0.066, "cd_ok": True, "cl": 1.30, "cl_ref": 1.39, "cl_ok": True, "hours": 1.5},
            {"name": "fine", "run": True, "passed": True, "usable": True, "status": "converged",
             "cd": 0.068, "cd_ref": 0.066, "cd_ok": True, "cl": 1.35, "cl_ref": 1.39, "cl_ok": True, "hours": 3.2},
            {"name": "pending", "run": False},
        ]
        report = summarise(study, baseline, variants)
        self.assertEqual(report["stage"], 1)
        # Unrun baseline omitted from presets rows
        self.assertEqual([r["name"] for r in report["rows"]], ["fast", "standard", "fine", "pending"])
        rows = {r["name"]: r for r in report["rows"]}
        self.assertEqual(rows["fast"]["verdict"], "FAIL (Cd, Cl)")
        self.assertEqual(rows["standard"]["verdict"], "PASS (completed)")
        self.assertEqual(rows["fine"]["verdict"], "PASS")
        self.assertEqual(rows["pending"]["verdict"], "not run")

    def test_read_clock_hours_sums_mesh_and_solve_logs(self):
        from benchmarks.sensitivity import _read_clock_hours

        with tempfile.TemporaryDirectory() as tmp:
            case_dir = Path(tmp)
            self.assertIsNone(_read_clock_hours(case_dir))
            (case_dir / "log.snappyHexMesh").write_text("Finished meshing in = 900 s.\n", encoding="utf-8")
            (case_dir / "log.snappyHexMesh.layering").write_text("Finished meshing in = 900 s.\n", encoding="utf-8")
            (case_dir / "log.simpleFoam").write_text(
                "ExecutionTime = 100 s  ClockTime = 120 s\nExecutionTime = 1750 s  ClockTime = 1800 s\n",
                encoding="utf-8",
            )
            self.assertAlmostEqual(_read_clock_hours(case_dir), 1.0, places=2)
            # The stage clock, when the case has one, wins: job start to the end of the solver.
            (case_dir / "log.timing").write_text(
                "job_start 1000\nmesh_start 1060\nmesh_end 4660\nsolver_start 4900\nsolver_end 8200\n",
                encoding="utf-8",
            )
            self.assertAlmostEqual(_read_clock_hours(case_dir), 2.0, places=2)

    def test_stage_hours_follow_the_budget_run_protocol(self):
        # From-zero plan §6: wall time = job start to the last solver iteration.
        from benchmarks.sensitivity import read_stage_hours

        with tempfile.TemporaryDirectory() as tmp:
            case_dir = Path(tmp)
            self.assertIsNone(read_stage_hours(case_dir))
            (case_dir / "log.timing").write_text(
                "job_start 1000\nmesh_start 1060\nmesh_end 4660\nsolver_start 4900\nsolver_end 8200\n",
                encoding="utf-8",
            )
            self.assertEqual(read_stage_hours(case_dir), {"wall": 2.0, "mesh": 1.0, "solve": 0.917})
            # A job that died while meshing has no wall or solve time.
            (case_dir / "log.timing").write_text("job_start 1000\nmesh_start 1060\n", encoding="utf-8")
            self.assertIsNone(read_stage_hours(case_dir))

    def _grid_study(self):
        return {
            "name": "g", "kind": "grid", "benchmark": "ahmed_25deg", "question": "q", "decision": "d",
            "refinement_ratio": 2.0, "thresholds": {"gci_cd_pct": 3.0},
        }

    def test_grid_summary_uses_only_the_ladder(self):
        # Exact second-order convergence toward 0.30: errors 0.04, 0.01, 0.0025 at r = 2.
        baseline = {"name": "baseline", "position": None, "cd": 0.5, "run": True}
        levels = [
            {"name": n, "position": i, "cd": 0.30 + e, "run": True}
            for i, (n, e) in enumerate((("coarse", 0.04), ("medium", 0.01), ("fine", 0.0025)))
        ]
        report = summarise(self._grid_study(), baseline, levels)
        self.assertEqual(report["ladder"], ["coarse", "medium", "fine"])
        cd = report["grid"]["cd"]
        self.assertAlmostEqual(cd["observed_order"], 2.0, places=6)
        self.assertTrue(cd["monotonic"])
        # GCI = 1.25 * |f2 - f1| / f1 / (r^p - 1) = 1.25 * 0.0075 / 0.3025 / 3
        self.assertAlmostEqual(cd["gci_fine_pct"], 1.25 * 0.0075 / 0.3025 / 3 * 100, places=2)
        self.assertTrue(cd["converged"])
        self.assertFalse(report["grid"]["cl"]["available"])

    def test_grid_summary_waits_for_all_levels(self):
        levels = [{"name": "coarse", "position": 0, "cd": 0.34, "run": True},
                  {"name": "medium", "position": 1, "cd": 0.31, "run": True},
                  {"name": "fine", "position": 2, "run": False}]
        report = summarise(self._grid_study(), {"name": "baseline", "position": None}, levels)
        self.assertFalse(report["grid"]["cd"]["available"])

    def test_variant_summary_applies_thresholds(self):
        study = {"name": "v", "kind": "variants", "benchmark": "ahmed_25deg", "question": "q",
                 "decision": "d", "thresholds": {"cd_pct": 2.0}}
        baseline = {"name": "baseline", "cd": 0.300, "cd_ref": 0.299, "run": True}
        variants = [{"name": "small", "cd": 0.303, "run": True},
                    {"name": "big", "cd": 0.310, "run": True},
                    {"name": "missing", "run": False}]
        rows = {r["name"]: r for r in summarise(study, baseline, variants)["rows"]}
        self.assertAlmostEqual(rows["small"]["cd_vs_baseline_pct"], 1.0, places=6)
        self.assertEqual(rows["small"]["verdict"], "within thresholds")
        self.assertEqual(rows["big"]["verdict"], "outside thresholds")
        self.assertEqual(rows["missing"]["verdict"], "not run")

    def test_presets_verdict_names_a_truncated_mesh(self):
        # Regression: a converged run in band on a mesh cut short at maxGlobalCells read
        # "FAIL (converged, ...)"; the reason must say the mesh was truncated.
        study = {"name": "p", "kind": "presets", "benchmark": "tyrrell026_ground_h0112", "question": "q",
                 "decision": "d", "thresholds": {}}
        baseline = {"name": "baseline", "run": False}
        variants = [
            {"name": "capped", "run": True, "passed": False, "usable": False, "status": "converged",
             "cd_ok": True, "cl_ok": False, "mesh_fatal": ["mesh truncated at maxGlobalCells (32000000)"]},
            {"name": "skewed", "run": True, "passed": False, "usable": False, "status": "completed",
             "cd_ok": True, "cl_ok": True, "mesh_fatal": ["extreme skewness (15.9 > 6)"]},
            {"name": "unusable", "run": True, "passed": False, "usable": False, "status": "converged",
             "cd_ok": True, "cl_ok": True},
        ]
        rows = {r["name"]: r for r in summarise(study, baseline, variants)["rows"]}
        self.assertEqual(rows["capped"]["verdict"], "FAIL (mesh truncated, Cl)")
        self.assertEqual(rows["skewed"]["verdict"], "FAIL (mesh)")
        self.assertEqual(rows["unusable"]["verdict"], "FAIL (unusable)")


class MeshScreenTest(unittest.TestCase):
    """Stage 2 mesh screens: candidate = Stage 1 preset + one change, judged against a control."""

    THRESHOLDS = {"stack_fraction_gain_pts": 10.0, "first_layer_gain_pts": 5.0, "max_cells_increase_pct": 25.0}

    def _study(self, variants):
        return {"name": "screen_t", "stage": 2, "kind": "mesh", "benchmark": "ahmed_25deg", "question": "q",
                "decision": "d", "thresholds": dict(self.THRESHOLDS), "variants": variants}

    @staticmethod
    def _row(name, stack, first=None, cells=1_000_000, verdict="usable", fatal=(), cap=False, compare_to="control"):
        return {"name": name, "run": True, "compare_to": compare_to, "stack_fraction": stack, "first_layer": first,
                "cells": cells, "mesh_verdict": verdict, "mesh_fatal": list(fatal), "cap_reached": cap}

    def _judge(self, *candidates, control=None):
        control = control or self._row("control", 0.40, first=0.80, compare_to=None)
        report = summarise(self._study([]), {"name": "baseline", "run": False}, [control, *candidates])
        return {r["name"]: r for r in report["rows"]}

    def test_override_layers_apply_the_base_preset_then_the_candidate(self):
        # The base deletes the benchmark's layer block (preset applies); merged in order, the
        # candidate then adds one key to the preset instead of to the benchmark's own block.
        study = load_study("screen_ahmed_25deg")
        tet = next(v for v in study["variants"] if v["name"] == "tet_fast")
        layers = variant_override_layers(study, tet)
        self.assertEqual(len(layers), 3)
        _ref, cfg, _dir = load_benchmark_spec("ahmed_25deg")
        for layer in layers:
            cfg = merge_config(cfg, layer)
        self.assertEqual(cfg["fidelity"], "fast")
        self.assertEqual(cfg["mesh_quality"], {"layering_relaxed": {"minTetQuality": -1e30}})
        self.assertNotIn("layers", cfg)
        self.assertEqual(cfg["solver"]["end_time"], 1)
        self.assertEqual(cfg["parallel"]["n_procs"], 16)  # inherited from the base variant
        self.assertEqual(cfg["case_name"], "sens_screen_ahmed_25deg_tet_fast")

    def test_every_candidate_differs_from_its_control_only_by_its_own_overrides(self):
        for name, path in discover_studies().items():
            study = json.loads(path.read_text(encoding="utf-8"))
            if study["kind"] != "mesh":
                continue
            by_name = {v["name"]: v for v in study["variants"]}
            for variant in study["variants"]:
                if variant.get("compare_to") is None:
                    continue
                with self.subTest(study=name, variant=variant["name"]):
                    control = by_name[variant["compare_to"]]
                    self.assertEqual(variant.get("base"), control.get("base"))
                    changed = {k: v for k, v in variant["overrides"].items() if control["overrides"].get(k) != v}
                    self.assertEqual(len(changed), 1, changed)

    def test_check_study_requires_a_matching_control(self):
        base = "presets_ahmed_25deg/fast"
        ok = self._study([{"name": "control", "base": base, "overrides": {}},
                          {"name": "tet", "base": base, "compare_to": "control", "overrides": {"x": 1}}])
        self.assertEqual(check_study(ok), [])
        no_control = self._study([{"name": "tet", "base": base, "compare_to": "tet", "overrides": {"x": 1}}])
        self.assertTrue(any("control" in p for p in check_study(no_control)))
        other_base = json.loads(json.dumps(ok))
        other_base["variants"][1]["base"] = "presets_ahmed_25deg/standard"
        self.assertTrue(any("same base" in p for p in check_study(other_base)))
        missing = json.loads(json.dumps(ok))
        missing["variants"][0]["base"] = missing["variants"][1]["base"] = "presets_ahmed_25deg/ultra"
        self.assertTrue(any("not found" in p for p in check_study(missing)))
        empty = json.loads(json.dumps(ok))
        empty["variants"][1]["overrides"] = {}
        self.assertTrue(any("changes nothing" in p for p in check_study(empty)))

    def test_mesh_metrics_weight_body_patches_by_faces_and_skip_the_domain(self):
        mesh = {
            "available": True, "verdict": "usable", "stats": {"cells": 2_000_000, "max_skewness": 3.1},
            "layers": {"body": {"faces": 300, "coverage": 0.5}, "wheels": {"faces": 100, "coverage": 0.1},
                       "ground": {"faces": 10_000, "coverage": 0.0}},
            "first_layer": {"available": True, "body": {"coverage": 0.72}},
            "refinement_cap": {"reached": False},
        }
        m = mesh_metrics(mesh)
        self.assertAlmostEqual(m["stack_fraction"], (300 * 0.5 + 100 * 0.1) / 400, places=4)
        self.assertEqual(m["first_layer"], 0.72)
        self.assertEqual(sorted(m["layer_patches"]), ["body", "wheels"])
        self.assertEqual(m["mesh_fatal"], [])
        self.assertIsNone(mesh_metrics({"available": False})["stack_fraction"])

    def test_layer_thickness_built_is_face_weighted_over_body_patches(self):
        # Phase 1 bar rule 3: snappy's overall thickness [%], face-weighted over wall patches.
        mesh = {
            "available": True, "verdict": "good",
            "layers": {
                "body": {"faces": 300, "coverage": 0.9, "thickness_fraction": 0.8},
                "wheels": {"faces": 100, "coverage": 0.5, "thickness_fraction": 0.4},
                "ground": {"faces": 10_000, "coverage": 1.0, "thickness_fraction": 1.0},
            },
        }
        m = mesh_metrics(mesh)
        self.assertAlmostEqual(m["thickness_built"], (300 * 0.8 + 100 * 0.4) / 400, places=4)
        self.assertEqual(m["thickness_patches"], {"body": 0.8, "wheels": 0.4})
        self.assertEqual(m["thickness_missing"], [])
        # Missing final-table value on any body patch is not a pass (honesty rule).
        mesh["layers"]["wheels"].pop("thickness_fraction")
        m = mesh_metrics(mesh)
        self.assertIsNone(m["thickness_built"])
        self.assertEqual(m["thickness_missing"], ["wheels"])

    def test_skewness_face_count_and_wetted_denominator(self):
        m = mesh_metrics({
            "available": True, "verdict": "usable",
            "stats": {"cells": 1000, "max_skewness": 4.1, "highly_skew_faces": 25},
            "patches": {"body": {"faces": 3000}, "wheels": {"faces": 2000},
                        "ground": {"faces": 50000}},
            "layers": {},
        })
        self.assertEqual(m["wetted_faces"], 5000)
        self.assertEqual(m["skew_faces_gt4"], 25)
        self.assertAlmostEqual(m["skew_faces_per_10k"], 50.0)

    def test_screen_passes_a_layer_gain_without_harm(self):
        rows = self._judge(self._row("stack", 0.52), self._row("first", 0.41, first=0.86),
                           self._row("small", 0.45, first=0.82))
        self.assertEqual(rows["control"]["verdict"], "control")
        self.assertEqual(rows["stack"]["verdict"], "PASS")
        self.assertAlmostEqual(rows["stack"]["stack_gain_pts"], 12.0, places=6)
        self.assertEqual(rows["first"]["verdict"], "PASS")
        self.assertEqual(rows["small"]["verdict"], "FAIL (no layer gain)")

    def test_screen_fails_any_harm_even_with_a_gain(self):
        control = self._row("control", 0.40, compare_to=None, fatal=["extreme skewness (15.4 > 6)"])
        rows = self._judge(
            self._row("same_fatal", 0.60, fatal=["extreme skewness (16.0 > 6)"]),
            self._row("new_fatal", 0.60,
                      fatal=["extreme skewness (16.0 > 6)", "non-positive min cell volume (-1e-12)"]),
            self._row("worse", 0.60, verdict="bad", fatal=["extreme skewness (15.4 > 6)"]),
            self._row("capped", 0.60, cap=True, fatal=["extreme skewness (15.4 > 6)"]),
            self._row("bloated", 0.60, cells=1_300_000, fatal=["extreme skewness (15.4 > 6)"]),
            control=control,
        )
        self.assertEqual(rows["same_fatal"]["verdict"], "PASS")  # the control already has it
        self.assertEqual(rows["new_fatal"]["verdict"], "FAIL (new fatal: non-positive min cell volume)")
        self.assertEqual(rows["worse"]["verdict"], "FAIL (verdict usable -> bad)")
        self.assertEqual(rows["capped"]["verdict"], "FAIL (cap reached)")
        self.assertEqual(rows["bloated"]["verdict"], "FAIL (cells +30%)")
        self.assertTrue(rows["bloated"]["improved"] and rows["bloated"]["harmed"])

    def test_skewness_screen_passes_only_under_the_limit(self):
        study = {"name": "screen_s", "stage": 2, "kind": "mesh", "benchmark": "drivaer_notchback",
                 "question": "q", "decision": "d", "variants": [],
                 "thresholds": {"max_skewness_at_most": 6.0, "max_cells_increase_pct": 60.0}}
        fatal = ["extreme skewness (15.4 > 6)"]
        control = dict(self._row("control", 0.29, compare_to=None, fatal=fatal, verdict="bad"), max_skewness=15.4)
        fixed = dict(self._row("fixed", 0.29, cells=1_400_000, verdict="bad"), max_skewness=4.2)
        partly = dict(self._row("partly", 0.29, verdict="bad", fatal=["extreme skewness (8 > 6)"]), max_skewness=8.0)
        costly = dict(self._row("costly", 0.29, cells=1_700_000, verdict="bad"), max_skewness=3.0)
        report = summarise(study, {"name": "baseline", "run": False}, [control, fixed, partly, costly])
        rows = {r["name"]: r for r in report["rows"]}
        self.assertEqual(rows["fixed"]["verdict"], "PASS")
        self.assertEqual(rows["partly"]["verdict"], "FAIL (max skewness 8.0 > 6)")
        self.assertEqual(rows["costly"]["verdict"], "FAIL (cells +70%)")

    def test_controlled_solves_judge_error_change_against_the_control(self):
        study = {"name": "wing_t", "stage": 2, "kind": "variants", "benchmark": "tyrrell026_ground_h0112",
                 "question": "q", "decision": "d", "variants": [],
                 "thresholds": {"cl_err_gain_pts": 3.0, "cd_err_loss_pts": 3.0}}

        def run(name, cl, cd, usable=True, compare_to="control"):
            return {"name": name, "run": True, "usable": usable, "status": "converged", "compare_to": compare_to,
                    "cl": cl, "cl_ref": 1.0, "cd": cd, "cd_ref": 0.1}

        rows = {r["name"]: r for r in summarise(study, {"name": "baseline", "run": True, "cd": 0.5}, [
            run("control", 0.78, 0.108, compare_to=None),   # C_L -22 %, C_D +8 %
            run("better", 0.85, 0.110),                      # C_L -15 % (7 pts better), C_D +10 % (2 pts worse)
            run("overshoot", 1.10, 0.108),                   # C_L +10 %: |error| 12 pts better
            run("small", 0.80, 0.108),                       # 2 pts better: below the 3-pt gain
            run("dragcost", 0.90, 0.115),                    # lift better, C_D +15 % (7 pts worse)
            run("unusable", 0.95, 0.100, usable=False),
            {"name": "pending", "run": False, "compare_to": "control"},
        ])["rows"]}
        self.assertNotIn("baseline", rows)  # a controlled study does not use the recorded run
        self.assertEqual(rows["control"]["verdict"], "control")
        self.assertEqual(rows["better"]["verdict"], "PASS")
        self.assertAlmostEqual(rows["better"]["cl_err_change_pts"], -7.0, places=6)
        self.assertEqual(rows["overshoot"]["verdict"], "PASS")
        self.assertEqual(rows["small"]["verdict"], "FAIL (C_L error -2.0 pts)")
        self.assertEqual(rows["dragcost"]["verdict"], "FAIL (C_D error +7.0 pts)")
        self.assertEqual(rows["unusable"]["verdict"], "FAIL (unusable)")
        self.assertEqual(rows["pending"]["verdict"], "not run")

    def test_trade_off_rule_weighs_lift_and_drag(self):
        th = {"net_gain_pts": 3.0, "cl_weight": 0.6667, "max_loss_pts": 5.0, "max_cells_increase_pct": 25.0,
              "require_converged": True}
        study = {"name": "confirm_t", "stage": 2, "kind": "variants", "benchmark": "tyrrell026_ground_h0112",
                 "question": "q", "decision": "d", "variants": [], "thresholds": th}

        def run(name, cl, cd, compare_to="control", **extra):
            row = {"name": name, "run": True, "usable": True, "status": "converged", "compare_to": compare_to,
                   "cl": cl, "cl_ref": 1.0, "cd": cd, "cd_ref": 0.1, "cells": 100}
            row.update(extra)
            return row

        rows = {r["name"]: r for r in summarise(study, {"name": "baseline", "run": True}, [
            run("control", 0.78, 0.108, compare_to=None),     # C_L -22 %, C_D +8 %
            run("both", 0.808, 0.1036),                       # C_L 2.8 pts better, C_D 4.4 better: net -3.33
            run("drag_only", 0.78, 0.098),                    # C_L same, C_D 6 better: net -2.0
            run("trade", 0.90, 0.112),                        # C_L 12 better, C_D 4 worse: net -6.7
            run("big_loss", 0.95, 0.130),                     # net -4.0, but C_D 22 pts worse
            run("slow", 0.85, 0.100, status="completed"),     # better, not converged
            run("costly", 0.85, 0.100, cells=130),            # better, +30 % cells
        ])["rows"]}
        self.assertEqual(rows["both"]["verdict"], "PASS")
        self.assertAlmostEqual(rows["both"]["net_err_change_pts"], -3.33, places=2)
        self.assertEqual(rows["drag_only"]["verdict"], "FAIL (net error -2.0 pts)")
        self.assertEqual(rows["trade"]["verdict"], "PASS")
        self.assertEqual(rows["big_loss"]["verdict"], "FAIL (C_D error +22.0 pts)")
        self.assertEqual(rows["slow"]["verdict"], "FAIL (completed)")
        self.assertEqual(rows["costly"]["verdict"], "FAIL (cells +30%)")

    def test_check_case_without_lift_and_with_a_shared_mesh_issue(self):
        th = {"max_loss_pts": 3.0, "max_cells_increase_pct": 25.0, "shared_mesh_fatal_ok": True}
        study = {"name": "confirm_c", "stage": 2, "kind": "variants", "benchmark": "drivaer_notchback",
                 "question": "q", "decision": "d", "variants": [], "thresholds": th}
        skew = ["extreme skewness (15.4 > 6)"]

        def run(name, cd, compare_to="control", fatal=skew, **extra):
            row = {"name": name, "run": True, "usable": not fatal, "status": "completed", "compare_to": compare_to,
                   "cd": cd, "cd_ref": 0.255, "cells": 100, "mesh_fatal": fatal}
            row.update(extra)
            return row

        rows = {r["name"]: r for r in summarise(study, {"name": "baseline", "run": True}, [
            run("control", 0.2774, compare_to=None, fatal=["extreme skewness (16.0 > 6)"]),   # +8.8 %
            run("same", 0.2760),                                    # shares the skewness: judged
            run("worse", 0.2900),                                   # +13.7 %: 4.9 pts worse
            run("new_issue", 0.2760, fatal=skew + ["negative volume cells: 3"]),
            run("diverged", 0.2760, status="diverged"),
        ])["rows"]}
        self.assertEqual(rows["same"]["verdict"], "PASS (mesh issue shared with control)")
        self.assertIsNone(rows["same"].get("cl_err_change_pts"))
        self.assertEqual(rows["worse"]["verdict"], "FAIL (C_D error +4.9 pts; mesh issue shared with control)")
        self.assertEqual(rows["new_issue"]["verdict"], "FAIL (mesh)")
        self.assertEqual(rows["diverged"]["verdict"], "FAIL (mesh)")

    def test_status_no_worse_compares_with_the_control(self):
        th = {"max_loss_pts": 3.0, "status_no_worse": True}
        study = {"name": "tet_t", "stage": 2, "kind": "variants", "benchmark": "ahmed_25deg",
                 "question": "q", "decision": "d", "variants": [], "thresholds": th}

        def run(name, status, compare_to="control"):
            return {"name": name, "run": True, "usable": True, "status": status, "compare_to": compare_to,
                    "cd": 0.30, "cd_ref": 0.299}

        rows = {r["name"]: r for r in summarise(study, {"name": "baseline", "run": True}, [
            run("control", "completed", compare_to=None),
            run("same", "completed"),
            run("better", "converged"),
            run("worse", "incomplete"),
        ])["rows"]}
        self.assertEqual(rows["same"]["verdict"], "PASS")
        self.assertEqual(rows["better"]["verdict"], "PASS")
        self.assertEqual(rows["worse"]["verdict"], "FAIL (status completed -> incomplete)")

    def test_tet_studies_change_only_the_layering_tet_quality(self):
        tet = {"mesh_quality": {"layering_relaxed": {"minTetQuality": -1e30}}}
        for name in ("tet_ahmed_25deg", "tet_tyrrell026_ground_h0112", "tet_tyrrell026_freestream",
                     "tet_drivaer_notchback"):
            study = load_study(name)
            self.assertEqual(check_study(study, name), [])
            pairs = [(v["compare_to"], v) for v in study["variants"] if v.get("compare_to")]
            self.assertEqual(sorted(c for c, _ in pairs), ["control_fast", "control_standard"])
            for control_name, cand in pairs:
                control = next(v for v in study["variants"] if v["name"] == control_name)
                self.assertEqual(cand["base"], control["base"])
                self.assertEqual((control["overrides"], cand["overrides"]), ({}, tet))
            self.assertNotIn("max_cells_increase_pct", study["thresholds"])
            self.assertEqual(study["decision"], load_study("tet_ahmed_25deg")["decision"])

    def test_confirmation_studies_test_only_linear_upwind_on_standard(self):
        lu = {"schemes": {"div_U": "bounded Gauss linearUpwind grad(U)"}}
        for name in ("confirm_tyrrell026_ground_h0224", "confirm_tyrrell026_ground_h0448",
                     "confirm_ahmed_25deg", "confirm_drivaer_notchback"):
            study = load_study(name)
            control, candidate = study["variants"]
            self.assertEqual(candidate["compare_to"], control["name"])
            layers = [variant_override_layers(study, v) for v in (control, candidate)]
            merged = [{}, {}]
            for i, stack in enumerate(layers):
                for layer in stack:
                    merged[i] = {**merged[i], **{k: v for k, v in layer.items() if k != "case_name"}}
            diff = {k: merged[1][k] for k in merged[1] if merged[0].get(k) != merged[1][k]}
            self.assertEqual(diff, lu, name)
            self.assertEqual(merged[0].get("fidelity", "standard"), "standard")
            self.assertEqual(study["decision"], load_study("confirm_ahmed_25deg")["decision"])

    def test_wing_study_candidates_change_one_thing_from_their_control(self):
        study = load_study("wing_tyrrell026_ground_h0112")
        names = [v["name"] for v in study["variants"]]
        self.assertEqual(names.count("control_fast") + names.count("control_standard"), 2)
        for v in study["variants"]:
            if v.get("compare_to"):
                self.assertEqual(v["base"].split("/")[1], v["compare_to"].split("_")[1])
        # The y+ variant must be buildable: y+ 27 with the fit, not a clamped target.
        yp = next(v for v in study["variants"] if v["name"] == "yplus27_standard")
        self.assertEqual(yp["overrides"]["layers"], {"y_plus_target": 27, "y_plus_fit": True})

    def test_unmeshed_screen_case_is_reported_not_guessed(self):
        from benchmarks.sensitivity import _variant_entry

        study = self._study([])
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / variant_case_name("screen_t", "tet")).mkdir()
            entry = _variant_entry(study, {"name": "tet", "compare_to": "control"}, Path(tmp))
        self.assertFalse(entry["run"])
        self.assertEqual(entry["compare_to"], "control")
        self.assertIn("note", entry)

    def test_screen_does_not_judge_without_both_meshes(self):
        control = {"name": "control", "run": False}
        rows = self._judge(self._row("tet", 0.6), {"name": "pending", "run": False, "compare_to": "control"},
                           control=control)
        self.assertEqual(rows["control"]["verdict"], "not run")
        self.assertEqual(rows["tet"]["verdict"], "control not run")
        self.assertEqual(rows["pending"]["verdict"], "not run")


class DrivAerBenchmarkTest(unittest.TestCase):
    """The full-car benchmark whose geometry is downloaded, not stored in git."""

    WORKSHOP_STL = """solid Body_Roof
color 0.5 0.5 0.5
  facet normal 0 0 1
    outer loop
      vertex 0 0 1
      vertex 1 0 1
      vertex 0 1 1.1025
    endloop
  endfacet
endsolid Body_Roof
solid domain_road_viscous
  facet normal 0 0 1
    outer loop
      vertex -40 -22 -0.3176
      vertex 80 -22 -0.3176
      vertex 80 22 -0.3176
    endloop
  endfacet
endsolid domain_road_viscous
solid Tires_front
  facet normal 0 -1 0
    outer loop
      vertex 0 -1.015 -0.3
      vertex 0.3 -1.015 -0.3
      vertex 0 -1.015 0
    endloop
  endfacet
endsolid Tires_front
solid Tire_Plinth_front
  facet normal 0 0 -1
    outer loop
      vertex 0 -0.9 -0.3176
      vertex 0.1 -0.9 -0.3176
      vertex 0 -0.8 -0.3176
    endloop
  endfacet
endsolid Tire_Plinth_front
"""

    def test_prepare_groups_car_parts_and_drops_domain(self):
        self.assertIsNone(group_of("domain_inlet"))
        self.assertIsNone(group_of("CTRL_SURFACE_Outlet"))
        self.assertEqual(group_of("Rims_front"), "drivaer_wheels")
        self.assertEqual(group_of("Tire_Plinth_rear"), "drivaer_plinths")
        self.assertEqual(group_of("OCDA_Detailed_Underbody"), "drivaer_body")
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "bin"
            stats = convert(io.StringIO(self.WORKSHOP_STL), out)
            self.assertEqual(stats.pop("_dropped"), {"domain_road_viscous": 1})
            self.assertEqual({k: v["facets"] for k, v in stats.items()},
                             {"drivaer_body": 1, "drivaer_wheels": 1, "drivaer_plinths": 1})
            body_path = out / "drivaer_body.stl"
            self.assertTrue(is_binary_stl(body_path))
            self.assertFalse(body_path.read_bytes()[:80].lstrip().lower().startswith(b"solid"))
            self.assertEqual(len(read_stl(body_path)[1]), 1)
            self.assertEqual(stats["drivaer_body"]["max"][2], 1.1025)
            # Legacy --ascii path still works and strips non-standard color lines.
            out_asc = Path(tmp) / "ascii"
            convert(io.StringIO(self.WORKSHOP_STL), out_asc, binary=False)
            body = (out_asc / "drivaer_body.stl").read_text(encoding="ascii")
            self.assertTrue(body.startswith("solid drivaer_body\n"))
            self.assertTrue(body.rstrip().endswith("endsolid drivaer_body"))
            self.assertNotIn("color", body)

    def test_missing_geometry_names_the_prepare_script(self):
        ref, _cfg, bench_dir = load_benchmark_spec("drivaer_notchback")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "benchmarks"
            shutil.copytree(bench_dir, root / "drivaer_notchback",
                            ignore=shutil.ignore_patterns("*.stl", "*.gz", "__pycache__"))
            with self.assertRaisesRegex(FileNotFoundError, "prepare_geometry.py"):
                generate_benchmark_case("drivaer_notchback", root=root, project_dir=Path(tmp),
                                        dry_run=True, reporter=lambda _: None)

    def test_generates_full_model_case_from_stand_in_geometry(self):
        ref, _cfg, bench_dir = load_benchmark_spec("drivaer_notchback")
        self.assertEqual(ref["reference"]["cd"], 0.255)
        self.assertIsNone(ref["reference"]["cl"])
        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp)
            root = tmp_root / "benchmarks"
            shutil.copytree(bench_dir, root / "drivaer_notchback",
                            ignore=shutil.ignore_patterns("*.stl", "*.gz", "__pycache__"))
            # Watertight boxes roughly where the car parts are (floor at z = -0.3176).
            parts = {
                "drivaer_body": (-0.80, 3.80, -0.95, 0.95, -0.15, 1.10),
                "drivaer_wheels": (0.20, 0.60, -0.95, -0.70, -0.31, 0.03),
                "drivaer_plinths": (0.30, 0.50, -0.90, -0.75, -0.3176 - 0.01, -0.30),
            }
            for name, box in parts.items():
                write_stl(root / "drivaer_notchback" / f"{name}.stl", name, _box_triangles(*box))
            case_dir = generate_benchmark_case(
                "drivaer_notchback", root=root, project_dir=tmp_root,
                case_dir=tmp_root / "drivaer", fidelity="fast", reporter=lambda _: None,
            )
            self.assertTrue((case_dir / "system" / "snappyHexMeshDict").is_file())
            control = (case_dir / "system" / "controlDict").read_text(encoding="utf-8")
            self.assertIn("2.17", control)
            self.assertIn("(1 0 0)", control)  # drag along +x
            boundary = (case_dir / "system" / "blockMeshDict").read_text(encoding="utf-8")
            self.assertNotIn("symmetry", boundary)  # full model
            topo = (case_dir / "system" / "topoSetDict").read_text(encoding="utf-8")
            self.assertIn("-2.339", topo)
            cp = (case_dir / "system" / "createPatchDict").read_text(encoding="utf-8")
            self.assertIn("ground_upstream", cp)
            u_text = (case_dir / "0" / "U").read_text(encoding="utf-8")
            self.assertIn("ground_upstream", u_text)
            self.assertIn("createPatch -overwrite", (case_dir / "run.sh").read_text(encoding="utf-8"))


class WindsorBenchmarkTest(unittest.TestCase):
    """The Windsor body in the Loughborough tunnel; its geometry is not stored in git."""

    @staticmethod
    def _binary_stl(triangles):
        import struct

        data = bytearray(80)
        data += struct.pack("<I", len(triangles))
        for tri in triangles:
            data += struct.pack("<12f", 0.0, 0.0, 1.0, *tri)
            data += bytes(2)
        return bytes(data)

    def test_prepare_converts_binary_millimetres_to_metres(self):
        data = self._binary_stl([(-560.8, 0.0, 50.0, 483.2, 0.0, 50.0, 0.0, 194.5, 339.0)])
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "windsor_nw.stl"
            stats = windsor_prep.convert(data, out)
            self.assertTrue(is_binary_stl(out))
            self.assertFalse(out.read_bytes()[:80].lstrip().lower().startswith(b"solid"))
            self.assertEqual(len(read_stl(out)[1]), 1)
            out_asc = Path(tmp) / "windsor_nw_asc.stl"
            windsor_prep.convert(data, out_asc, binary=False)
            text = out_asc.read_text(encoding="ascii")
        self.assertEqual(stats["facets"], 1)
        self.assertTrue(text.startswith("solid windsor_nw\n"))
        self.assertTrue(text.rstrip().endswith("endsolid windsor_nw"))
        self.assertAlmostEqual(stats["min"][0], -0.5608, places=6)
        self.assertAlmostEqual(stats["max"][2], 0.339, places=6)

    def test_prepare_splits_the_pins_from_the_body(self):
        body = _box_triangles(-560.8, 483.2, -194.5, 194.5, 50.0, 339.0)
        insert = _box_triangles(234.2, 403.2, 118.9, 194.5, 50.0, 169.5)  # inside the body, not a pin
        pins = [_box_triangles(x - 4, x + 4, y - 4, y + 4, -25.0, 150.0)
                for x in (-143.0, 143.0) for y in (-167.0, 167.0)]
        tris = body + insert + [t for p in pins for t in p]
        data = self._binary_stl([v for tri in tris for v in [tuple(c for vert in tri[1:] for c in vert)]])
        with tempfile.TemporaryDirectory() as tmp:
            stats = windsor_prep.convert_split(data, Path(tmp))
            body_path = Path(tmp) / "windsor_nw_body.stl"
            pins_path = Path(tmp) / "windsor_nw_pins.stl"
            self.assertTrue(is_binary_stl(body_path))
            self.assertTrue(is_binary_stl(pins_path))
            self.assertFalse(body_path.read_bytes()[:80].lstrip().lower().startswith(b"solid"))
            self.assertEqual(len(read_stl(body_path)[1]), len(body) + len(insert))
            self.assertEqual(len(read_stl(pins_path)[1]), 4 * 12)
            asc_dir = Path(tmp) / "asc"
            asc_dir.mkdir()
            windsor_prep.convert_split(data, asc_dir, binary=False)
            body_text = (asc_dir / "windsor_nw_body.stl").read_text(encoding="ascii")
            pins_text = (asc_dir / "windsor_nw_pins.stl").read_text(encoding="ascii")
        self.assertEqual(stats["pin_shells"], 4)
        self.assertEqual(stats["windsor_nw_body"]["facets"], len(body) + len(insert))
        self.assertEqual(stats["windsor_nw_pins"]["facets"], 4 * 12)
        self.assertAlmostEqual(stats["windsor_nw_pins"]["min"][2], -0.025, places=6)
        self.assertAlmostEqual(stats["windsor_nw_body"]["min"][2], 0.05, places=6)
        self.assertTrue(body_text.startswith("solid windsor_nw_body\n"))
        self.assertTrue(pins_text.startswith("solid windsor_nw_pins\n"))

    def test_prepare_refuses_an_unexpected_pin_count(self):
        body = _box_triangles(-560.8, 483.2, -194.5, 194.5, 50.0, 339.0)
        pin = _box_triangles(139.0, 147.0, 163.0, 171.0, 0.0, 150.0)
        data = self._binary_stl([tuple(c for vert in tri[1:] for c in vert) for tri in body + pin])
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, "found 1 pin shells, expected 4"):
                windsor_prep.convert_split(data, Path(tmp))

    def test_prepare_rejects_a_file_that_is_not_binary_stl(self):
        with self.assertRaisesRegex(ValueError, "not a binary STL"):
            list(windsor_prep.binary_triangles(b"solid ascii\n" + b" " * 100))

    def test_reference_scores_drag_only_at_the_measured_conditions(self):
        ref, cfg, _ = load_benchmark_spec("windsor_squareback_nw")
        self.assertEqual(ref["reference"]["cd"], 0.307)
        self.assertEqual(ref["reference"]["cd_tolerance_pct"], 10.0)
        self.assertIsNone(ref["reference"]["cl"])
        # Body and pins (two STLs) together are the model: the total force is the measured basis.
        self.assertFalse(ref["reference"]["force_parts"])
        self.assertEqual(cfg["flow"]["velocity"], ref["conditions"]["velocity_m_s"])
        self.assertEqual(cfg["force_refs"]["Aref"], ref["conditions"]["aref_full_m2"])
        re_l = ref["conditions"]["velocity_m_s"] * ref["conditions"]["length_m"] / ref["conditions"]["nu_m2_s"]
        self.assertAlmostEqual(re_l / ref["conditions"]["reynolds_length"], 1.0, places=3)

    def test_generates_the_tunnel_working_section_from_stand_in_geometry(self):
        _ref, _cfg, bench_dir = load_benchmark_spec("windsor_squareback_nw")
        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp)
            root = tmp_root / "benchmarks"
            shutil.copytree(bench_dir, root / "windsor_squareback_nw",
                            ignore=shutil.ignore_patterns("*.stl", "__pycache__"))
            write_stl(root / "windsor_squareback_nw" / "windsor_nw_body.stl", "windsor_nw_body",
                      _box_triangles(-0.5608, 0.4832, -0.1945, 0.1945, 0.05, 0.339))
            write_stl(root / "windsor_squareback_nw" / "windsor_nw_pins.stl", "windsor_nw_pins",
                      _box_triangles(0.139, 0.147, 0.163, 0.171, -0.025, 0.15))
            case_dir = generate_benchmark_case(
                "windsor_squareback_nw", root=root, project_dir=tmp_root,
                case_dir=tmp_root / "windsor", fidelity="fast", reporter=lambda _: None,
            )
            block = (case_dir / "system" / "blockMeshDict").read_text(encoding="utf-8")
            self.assertIn("(-4.0 0.0 0.0)", block)
            self.assertIn("(6.0 0.96 1.32)", block)  # half of the 1.92 m x 1.32 m working section
            self.assertIn("symmetry", block)
            control = (case_dir / "system" / "controlDict").read_text(encoding="utf-8")
            self.assertIn("dragDir         (1 0 0)", control)
            self.assertIn("Aref            0.112", control)
            topo = (case_dir / "system" / "topoSetDict").read_text(encoding="utf-8")
            self.assertIn("-2.5", topo)  # no-slip floor from the end of the contraction


class WindsorWithWheelsBenchmarkTest(unittest.TestCase):
    def test_prepare_splits_body_and_the_plus_y_wheels(self):
        tris = [
            (0.0, 0.0, 50.0, 100.0, 0.0, 50.0, 0.0, 100.0, 339.0),  # body
            (-330.0, 150.0, 5.0, -310.0, 150.0, 5.0, -320.0, 190.0, 10.0),  # front +y tyre, near the floor
            (320.0, 160.0, 140.0, 330.0, 160.0, 140.0, 325.0, 180.0, 148.0),  # rear +y tyre, near the top
            (-320.0, -160.0, 5.0, -310.0, -160.0, 5.0, -315.0, -180.0, 8.0),  # front -y tyre: dropped
            (-320.0, 160.0, 200.0, -310.0, 160.0, 200.0, -315.0, 180.0, 210.0),  # above the wheel: body (arch)
        ]
        data = WindsorBenchmarkTest._binary_stl(tris)
        with tempfile.TemporaryDirectory() as tmp:
            stats = windsor_ww_prep.split(data, Path(tmp))
            front_path = Path(tmp) / "windsor_ww_wheel_front.stl"
            self.assertTrue(is_binary_stl(front_path))
            self.assertFalse(front_path.read_bytes()[:80].lstrip().lower().startswith(b"solid"))
            self.assertEqual(len(read_stl(front_path)[1]), 1)
            asc_dir = Path(tmp) / "asc"
            asc_dir.mkdir()
            windsor_ww_prep.split(data, asc_dir, binary=False)
            front = (asc_dir / "windsor_ww_wheel_front.stl").read_text(encoding="ascii")
        self.assertEqual({k: v["facets"] for k, v in stats.items()},
                         {"windsor_ww_body": 2, "windsor_ww_wheel_front": 1, "windsor_ww_wheel_rear": 1})
        self.assertTrue(front.startswith("solid windsor_ww_wheel_front\n"))
        self.assertAlmostEqual(stats["windsor_ww_wheel_front"]["min"][0], -0.33, places=6)

    def test_reference_scores_drag_of_body_and_wheels(self):
        ref, cfg, _ = load_benchmark_spec("windsor_squareback_ww")
        self.assertEqual(ref["reference"]["cd"], 0.389)
        self.assertEqual(ref["reference"]["cd_tolerance_pct"], 10.0)
        self.assertIsNone(ref["reference"]["cl"])  # bodies are scored on drag
        self.assertFalse(ref["reference"]["force_parts"])
        self.assertTrue(cfg["wheels"]["include_in_forces"])
        self.assertTrue(cfg["wheels"]["contact"]["plinth"])
        self.assertTrue(all(p["rotating"] is False for p in cfg["wheels"]["parts"]))
        self.assertEqual(cfg["flow"]["velocity"], ref["conditions"]["velocity_m_s"])
        self.assertEqual(cfg["force_refs"]["Aref"], ref["conditions"]["aref_full_m2"])
        re_l = ref["conditions"]["velocity_m_s"] * ref["conditions"]["length_m"] / ref["conditions"]["nu_m2_s"]
        self.assertAlmostEqual(re_l / ref["conditions"]["reynolds_length"], 1.0, places=3)
        # Same tunnel set-up as the no-wheels case.
        _ref_nw, cfg_nw, _ = load_benchmark_spec("windsor_squareback_nw")
        for key in ("domain_box", "domain_faces", "turbulence", "symmetry_plane", "ground_plane"):
            self.assertEqual(cfg[key], cfg_nw[key], key)
        self.assertEqual(cfg["flow"]["ground_no_slip_start"], cfg_nw["flow"]["ground_no_slip_start"])

    def test_generates_stationary_wheels_with_plinths_from_stand_in_geometry(self):
        _ref, _cfg, bench_dir = load_benchmark_spec("windsor_squareback_ww")
        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp)
            root = tmp_root / "benchmarks"
            dst = root / "windsor_squareback_ww"
            shutil.copytree(bench_dir, dst, ignore=shutil.ignore_patterns("*.stl", "__pycache__"))
            write_stl(dst / "windsor_ww_body.stl", "windsor_ww_body",
                      _box_triangles(-0.5608, 0.4832, -0.1945, 0.1945, 0.05, 0.339))
            write_stl(dst / "windsor_ww_wheel_front.stl", "windsor_ww_wheel_front",
                      _box_triangles(-0.39375, -0.24375, 0.1395, 0.1945, 0.0, 0.15))
            write_stl(dst / "windsor_ww_wheel_rear.stl", "windsor_ww_wheel_rear",
                      _box_triangles(0.24375, 0.39375, 0.1395, 0.1945, 0.0, 0.15))
            case_dir = generate_benchmark_case(
                "windsor_squareback_ww", root=root, project_dir=tmp_root,
                case_dir=tmp_root / "windsor_ww", fidelity="fast", reporter=lambda _: None,
            )
            u = (case_dir / "0" / "U").read_text(encoding="utf-8")
            self.assertNotIn("rotatingWallVelocity", u)
            tri = sorted(f.name for f in (case_dir / "constant" / "triSurface").glob("ground_plinth_*.stl"))
            self.assertEqual(tri, ["ground_plinth_windsor_ww_wheel_front.stl",
                                   "ground_plinth_windsor_ww_wheel_rear.stl"])
            control = (case_dir / "system" / "controlDict").read_text(encoding="utf-8")
            self.assertIn("Aref            0.118", control)


class MotorbikeBenchmarkTest(unittest.TestCase):
    """OpenFOAM's tutorial motorBike: the study's published cost reference (full model, no forces scored)."""

    OBJ = """# motorBike-like groups
v 0 0 0
v 1 0 0
v 0 1 0
v 0 0 1
g frame%48
f 1 2 3
g frt-fairing:001-shadow%74
f 3 2 1
g fr-wh-tyre%37
f 1/1 2/2 3/3 4/4
g rider-helmet%65
f -4 -3 -1
"""

    def test_prepare_groups_parts_and_keeps_shadow_faces(self):
        self.assertEqual(motorbike_prep.group_of("rr-wh-chain-hub:022%22"), "motorbike_wheels")
        self.assertEqual(motorbike_prep.group_of("rider-body%69"), "motorbike_rider")
        self.assertEqual(motorbike_prep.group_of("windshield-shadow%75"), "motorbike_body")
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "bin"
            stats = motorbike_prep.convert(io.StringIO(self.OBJ), out)
            # The shadow group (reversed back faces of a thin sheet) is kept, as the tutorial meshes it;
            # the quad is fanned into two triangles; negative OBJ indices count back from the last vertex.
            self.assertEqual({k: v["facets"] for k, v in stats.items()},
                             {"motorbike_body": 2, "motorbike_wheels": 2, "motorbike_rider": 1})
            self.assertEqual(stats["motorbike_rider"]["max"], [1.0, 0.0, 1.0])
            body = out / "motorbike_body.stl"
            self.assertTrue(is_binary_stl(body))
            self.assertFalse(body.read_bytes()[:80].lstrip().lower().startswith(b"solid"))
            self.assertEqual(len(read_stl(body)[1]), 2)
            out_asc = Path(tmp) / "ascii"
            motorbike_prep.convert(io.StringIO(self.OBJ), out_asc, binary=False)
            text = (out_asc / "motorbike_wheels.stl").read_text(encoding="ascii")
            self.assertTrue(text.startswith("solid motorbike_wheels\n"))
            self.assertEqual(text.count("endfacet"), 2)

    def test_prepare_refuses_a_different_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "motorBike.obj"
            src.write_text(self.OBJ, encoding="ascii")
            with contextlib.redirect_stderr(io.StringIO()) as err:
                code = motorbike_prep.main(["--source", str(src), "--out-dir", str(Path(tmp) / "out")])
            self.assertEqual(code, 1)
            self.assertIn("SHA-256 mismatch", err.getvalue())
            self.assertFalse((Path(tmp) / "out").exists())

    def test_reference_is_cost_only_and_names_the_pinned_file(self):
        ref, cfg, _dir = load_benchmark_spec("motorbike")
        self.assertTrue(ref["cost_only"])
        self.assertIn(motorbike_prep.SHA256, ref["geometry"]["source"])
        self.assertEqual(ref["geometry"]["files"], [f"{g}.stl" for g in motorbike_prep.GROUPS])
        self.assertEqual(cfg["stl_files"], ref["geometry"]["files"])
        self.assertNotIn("symmetry_plane", cfg)  # not mirror-symmetric: full model

    def test_generates_full_model_case_from_stand_in_geometry(self):
        _ref, _cfg, bench_dir = load_benchmark_spec("motorbike")
        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp)
            root = tmp_root / "benchmarks"
            shutil.copytree(bench_dir, root / "motorbike",
                            ignore=shutil.ignore_patterns("*.stl", "*.gz", "__pycache__"))
            parts = {  # boxes roughly where the parts are; tyres touch the ground at z = 0
                "motorbike_body": (-0.2, 1.7, -0.3, 0.3, 0.3, 1.0),
                "motorbike_wheels": (-0.29, 1.74, -0.08, 0.08, 0.0, 0.6),
                "motorbike_rider": (0.3, 0.9, -0.25, 0.25, 0.9, 1.35),
            }
            for name, box in parts.items():
                write_stl(root / "motorbike" / f"{name}.stl", name, _box_triangles(*box))
            case_dir = generate_benchmark_case(
                "motorbike", root=root, project_dir=tmp_root,
                case_dir=tmp_root / "bike", fidelity="fast", reporter=lambda _: None,
            )
            control = (case_dir / "system" / "controlDict").read_text(encoding="utf-8")
            self.assertIn("0.75", control)
            self.assertIn("(1 0 0)", control)  # drag along +x
            self.assertNotIn("symmetry", (case_dir / "system" / "blockMeshDict").read_text(encoding="utf-8"))


class EvCarBenchmarkTest(unittest.TestCase):
    """The team's EV car: the binding budget case. Its geometry is private and never committed."""

    ASCII = """solid EV_assem_openfoam
  facet normal 0 0 1
    outer loop
      vertex -0.75 0 -1.97
      vertex 0.75 0 -1.97
      vertex 0 1.19 1.1473
    endloop
  endfacet
endsolid EV_assem_openfoam
"""

    def test_prepare_reads_ascii_and_writes_binary(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "car.STL"
            src.write_text(self.ASCII, encoding="ascii")
            self.assertFalse(ev_prep.is_binary_stl(src))
            facets = ev_prep.read_facets(src)
            self.assertEqual(len(facets), 1)
            self.assertEqual(facets[0][3], (0.0, 1.19, 1.1473))
            out = Path(tmp) / "ev_car.stl"
            ev_prep.write_stl(facets, out)
            self.assertTrue(ev_prep.is_binary_stl(out) and is_binary_stl(out))
            self.assertFalse(out.read_bytes()[:80].lstrip().lower().startswith(b"solid"))
            again = ev_prep.read_facets(out)
            self.assertEqual(len(again), 1)
            self.assertAlmostEqual(again[0][3][2], 1.1473, places=5)

    def test_prepare_refuses_any_version_but_the_frozen_one(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "car.STL"
            src.write_text(self.ASCII, encoding="ascii")
            with contextlib.redirect_stderr(io.StringIO()) as err:
                code = ev_prep.main(["--source", str(src), "--out-dir", str(Path(tmp) / "out")])
            self.assertEqual(code, 1)
            self.assertIn(ev_prep.SHA256, err.getvalue())
            self.assertFalse((Path(tmp) / "out" / "ev_car.stl").exists())

    def test_reference_is_private_cost_only_and_pins_the_frozen_hash(self):
        ref, cfg, _dir = load_benchmark_spec("ev_car")
        self.assertTrue(ref["cost_only"])
        self.assertTrue(ref["geometry"]["private"])
        self.assertIn(ev_prep.SHA256, ref["geometry"]["source"])
        self.assertEqual(cfg["stl_files"], ["ev_car.stl"])
        self.assertEqual(cfg["symmetry_plane"], 0.0)  # half car

    def test_generates_half_car_case_from_stand_in_geometry(self):
        _ref, _cfg, bench_dir = load_benchmark_spec("ev_car")
        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp)
            root = tmp_root / "benchmarks"
            shutil.copytree(bench_dir, root / "ev_car",
                            ignore=shutil.ignore_patterns("*.stl", "*.STL", "__pycache__"))
            write_stl(root / "ev_car" / "ev_car.stl", "ev_car", _box_triangles(-0.75, 0.75, 0.0, 1.19, -1.97, 1.15))
            case_dir = generate_benchmark_case(
                "ev_car", root=root, project_dir=tmp_root,
                case_dir=tmp_root / "ev", fidelity="fast", reporter=lambda _: None,
            )
            control = (case_dir / "system" / "controlDict").read_text(encoding="utf-8")
            self.assertIn("(0 0 -1)", control)  # drag along -z
            self.assertIn("symmetry", (case_dir / "system" / "blockMeshDict").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
