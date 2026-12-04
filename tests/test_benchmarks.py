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
    build_wing_triangles,
    load_profile,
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
            self.assertEqual(cfg["slurm"]["time"], "16:00:00")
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
            self.assertIn("16:00:00", run_sh)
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

if __name__ == "__main__":
    unittest.main()
