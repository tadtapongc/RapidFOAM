"""Run-health checks: force drift/spread, turbulence clipping and the trust verdict."""

import asyncio
import json
import math
import shutil
import unittest
from pathlib import Path
from unittest.mock import PropertyMock, patch

from rapidfoam.core import caseconfig
from rapidfoam.postproc.runhealth import assess_run, force_trend, parse_bounding
from rapidfoam.postproc.summary import evaluate_case
from rapidfoam.web.routers.telemetry import api_telemetry_forces, api_telemetry_solver, api_telemetry_trust
from rapidfoam.web.ssh_client import FILE_BEGIN, FILE_END, ClusterSSHClient

GOOD_CHECKMESH = """\
Mesh stats
    points:           1000
    faces:            4000
    internal faces:   3800
    cells:            2000

Checking geometry...
    Max aspect ratio = 12.5 OK.
    Min volume = 1e-09. Max volume = 1e-06.  Total volume = 1.0.  Cell volumes OK.
    Mesh non-orthogonality Max: 45.2 average: 3.1
    Non-orthogonality check OK.
    Max skewness = 1.2 OK.

Mesh OK.

End
"""


def _solver_log(n, bounding_at=()):
    lines = []
    for it in range(1, n + 1):
        lines.append(f"Time = {it}\n\n")
        lines.append(
            "smoothSolver:  Solving for omega, Initial residual = 1e-3, "
            "Final residual = 1e-6, No Iterations 2\n"
        )
        if it in bounding_at:
            lines.append("bounding omega, min: -1.2 max: 3e5 average: 120\n")
            lines.append("bounding k, min: -0.01 max: 40 average: 2\n")
        lines.append(f"ExecutionTime = {it} s  ClockTime = {it} s\n\n")
    return "".join(lines)


class TestForceTrend(unittest.TestCase):
    def test_needs_two_windows(self):
        info = force_trend([1.0] * 399)
        self.assertFalse(info["available"])
        self.assertIn("400", info["note"])
        self.assertTrue(force_trend([1.0] * 400)["available"])

    def test_flat_history_is_steady(self):
        info = force_trend([50.0] * 1500)
        self.assertEqual(info["direction"], "steady")
        self.assertEqual(info["level"], "ok")
        self.assertAlmostEqual(info["drift_pct"], 0.0)
        self.assertAlmostEqual(info["spread"], 0.0)
        self.assertEqual(info["span"], 750)  # half the run

    def test_linear_drift_is_measured_over_the_span(self):
        values = [100.0 + 0.01 * i for i in range(3000)]
        info = force_trend(values)
        self.assertEqual(info["span"], 1000)
        mean_now = sum(values[-200:]) / 200
        self.assertAlmostEqual(info["drift_pct"], 0.01 * 1000 / mean_now * 100, places=2)
        self.assertEqual(info["direction"], "rising")
        self.assertEqual(info["level"], "warn")

    def test_slow_drift_is_info_not_warn(self):
        # 1 % over 1000 iterations: the Ahmed 0°/12.5° drag pattern.
        values = [100.0 - 0.001 * i for i in range(2500)]
        info = force_trend(values)
        self.assertEqual(info["direction"], "falling")
        self.assertEqual(info["level"], "info")
        self.assertLess(abs(info["drift_pct"]), 2.0)

    def test_early_converged_run_is_not_judged_on_its_start_up(self):
        """Regression: a fixed 1000-iteration lag reached back into the start-up
        transient of runs that converged early (Tyrrell read −22 % drift)."""
        transient = [200.0 - 100.0 * i / 250 for i in range(250)]
        values = transient + [100.0] * 250
        info = force_trend(values)
        self.assertEqual(info["span"], 250)
        self.assertEqual(info["direction"], "steady")

    def test_block_spread_of_oscillating_window(self):
        # Last window: four 50-iteration blocks at 98, 102, 98, 102.
        head = [100.0] * 400
        tail = [98.0] * 50 + [102.0] * 50 + [98.0] * 50 + [102.0] * 50
        info = force_trend(head + tail)
        self.assertAlmostEqual(info["spread"], 2.0)
        self.assertAlmostEqual(info["spread_pct"], 2.0)

    def test_scale_floor_keeps_near_zero_lift_from_exploding(self):
        values = [0.01 * ((-1) ** i) + 0.0001 * i for i in range(1000)]
        raw = force_trend(values)
        floored = force_trend(values, scale_floor=25.0)
        self.assertGreater(abs(raw["drift_pct"]), 20.0)
        self.assertLess(abs(floored["drift_pct"]), 1.0)

    def test_non_finite_values_are_ignored(self):
        info = force_trend([10.0] * 500 + [math.nan, None, math.inf])
        self.assertTrue(info["available"])
        self.assertAlmostEqual(info["mean"], 10.0)


class TestParseBounding(unittest.TestCase):
    def test_start_up_only_is_not_persistent(self):
        info = parse_bounding(_solver_log(500, bounding_at=range(1, 45)))
        self.assertTrue(info["available"])
        self.assertEqual(info["iterations_with_bounding"], 44)
        self.assertEqual(info["events"], 88)
        self.assertEqual(info["fields"], {"k": 44, "omega": 44})
        self.assertEqual(info["last_iteration"], 44)
        self.assertFalse(info["persistent"])
        self.assertFalse(info["partial"])

    def test_clipping_to_the_end_is_persistent(self):
        info = parse_bounding(_solver_log(500, bounding_at=range(1, 501)))
        self.assertTrue(info["persistent"])
        self.assertEqual(info["recent_iterations_with_bounding"], 100)

    def test_young_run_is_not_called_persistent(self):
        info = parse_bounding(_solver_log(60, bounding_at=range(1, 61)))
        self.assertFalse(info["persistent"])

    def test_log_tail_is_marked_partial(self):
        text = _solver_log(500, bounding_at=range(1, 20))
        tail = text[text.index("Time = 300\n"):]
        info = parse_bounding(tail)
        self.assertTrue(info["partial"])
        self.assertEqual(info["log_first_iteration"], 300)
        self.assertIsNone(info["last_iteration"])

    def test_empty_log(self):
        self.assertFalse(parse_bounding("")["available"])


class TestAssessRun(unittest.TestCase):
    def _assess(self, **kw):
        base = dict(
            monitor={"status": "converged"},
            forces_available=True,
            converged=True,
            iterations=1000,
            latest_iteration=1000.0,
            end_time=3000.0,
            mesh=None,
            surface=None,
        )
        base.update(kw)
        return assess_run(**base)

    def test_clean_converged_run_is_usable(self):
        report = self._assess(
            trend={"drag": force_trend([10.0] * 1000), "downforce": force_trend([20.0] * 1000)},
            bounding=parse_bounding(_solver_log(1000, bounding_at=range(1, 30))),
        )
        self.assertEqual(report["verdict"], "usable")
        self.assertEqual(report["warnings"], [])

    def test_drift_and_clipping_are_warnings_not_blockers(self):
        report = self._assess(
            trend={"drag": force_trend([100.0 + 0.01 * i for i in range(2000)])},
            bounding=parse_bounding(_solver_log(1000, bounding_at=range(1, 1001))),
        )
        self.assertEqual(report["verdict"], "usable_with_warnings")
        self.assertTrue(report["usable"])
        names = {w.split(":")[0] for w in report["warnings"]}
        self.assertEqual(names, {"Drag average", "Turbulence clipping"})

    def test_diverged_is_not_usable(self):
        report = self._assess(monitor={"status": "diverged", "iteration": 812}, converged=False)
        self.assertEqual(report["verdict"], "not_usable")
        self.assertIn("diverged at iteration 812", report["blockers"][0])

    def test_unfinished_run_is_running(self):
        report = self._assess(monitor=None, converged=False, iterations=400, latest_iteration=400.0)
        self.assertEqual(report["status"], "incomplete")
        self.assertEqual(report["verdict"], "running")

    def test_fatal_mesh_blocks(self):
        mesh = {"available": True, "verdict": "bad", "stats": {"max_skewness": 9.0}}
        report = self._assess(mesh=mesh)
        self.assertEqual(report["verdict"], "not_usable")
        self.assertIn("extreme skewness", report["blockers"][0])

    def test_partial_log_without_clipping_says_so(self):
        text = _solver_log(500)
        report = self._assess(bounding=parse_bounding(text[text.index("Time = 300\n"):]))
        clip = next(c for c in report["checks"] if c["name"] == "Turbulence clipping")
        self.assertIn("since iteration 300", clip["detail"])


def _force_dat(rows):
    header = (
        "# Time total_x total_y total_z pressure_x pressure_y pressure_z "
        "viscous_x viscous_y viscous_z\n"
    )
    # Default frame: drag along -z, downforce along -y.
    body = "".join(f"{t} 0 {-df} {-d} 0 {-df} {-d} 0 0 0\n" for t, d, df in rows)
    return header + body


class TestTrustMatchesEvaluateCase(unittest.TestCase):
    """The Studio verdict must use exactly the benchmark scoring's usable/status rule."""

    def _case(self, name, *, n, end_time, monitor=None, checkmesh=None, surface=None, bounding_at=(), slope=0.0003):
        case_dir = Path("cases") / name
        shutil.rmtree(case_dir, ignore_errors=True)
        case_dir.mkdir(parents=True)
        self.addCleanup(lambda: shutil.rmtree(case_dir, ignore_errors=True))
        (case_dir / "case_config.json").write_text(json.dumps({
            "case_name": name,
            "solver": {"end_time": end_time},
            "monitor": {"window": 100, "threshold": 0.5},
            # Full car: without domain_faces the generator builds a half model,
            # and the surface check then tolerates open edges on the symmetry plane.
            "domain_faces": {"-x": "farField", "+x": "farField", "-y": "ground",
                             "+y": "farField", "+z": "inlet", "-z": "outlet"},
        }), encoding="utf-8")
        forces = case_dir / "postProcessing" / "forces" / "0" / "force.dat"
        forces.parent.mkdir(parents=True)
        forces.write_text(_force_dat((t, 10.0 + slope * t, 30.0) for t in range(1, n + 1)), encoding="utf-8")
        (case_dir / "log.simpleFoam").write_text(_solver_log(n, bounding_at), encoding="utf-8")
        if monitor is not None:
            (case_dir / "monitor_status.json").write_text(json.dumps(monitor), encoding="utf-8")
        if checkmesh is not None:
            (case_dir / "log.checkMesh").write_text(checkmesh, encoding="utf-8")
        if surface is not None:
            (case_dir / "log.surfaceCheck").write_text(surface, encoding="utf-8")
        return name, case_dir

    def _compare(self, name, case_dir):
        trust = asyncio.run(api_telemetry_trust(name))
        scored = evaluate_case(case_dir)
        self.assertEqual(trust["usable"], scored["usable"], name)
        self.assertEqual(trust["status"], scored["status"], name)
        return trust

    def test_scenarios_agree(self):
        skewed = GOOD_CHECKMESH.replace("Max skewness = 1.2 OK.", "Max skewness = 7.5 Severely skewed.")
        open_surface = (
            "Surface is not closed since not all edges connected to two faces:\n"
            "    connected to one face : 12\n"
            "    connected to >2 faces : 0\n"
        )
        cases = {
            "trust_converged": dict(n=600, end_time=3000, monitor={"status": "converged", "iteration": 600},
                                    checkmesh=GOOD_CHECKMESH),
            "trust_diverged": dict(n=300, end_time=3000, monitor={"status": "diverged", "iteration": 300}),
            "trust_running": dict(n=300, end_time=3000, slope=0.05),  # still moving: not converged
            "trust_completed": dict(n=500, end_time=500, bounding_at=range(1, 501)),
            "trust_bad_mesh": dict(n=500, end_time=500, checkmesh=skewed),
            "trust_bad_surface": dict(n=500, end_time=500, surface=open_surface),
        }
        verdicts = {}
        for name, kw in cases.items():
            trust = self._compare(*self._case(name, **kw))
            verdicts[name] = trust["verdict"]
        self.assertEqual(verdicts["trust_converged"], "usable")
        self.assertEqual(verdicts["trust_diverged"], "not_usable")
        self.assertEqual(verdicts["trust_running"], "running")
        self.assertEqual(verdicts["trust_completed"], "usable_with_warnings")
        self.assertEqual(verdicts["trust_bad_mesh"], "not_usable")
        self.assertEqual(verdicts["trust_bad_surface"], "not_usable")

    def test_forces_endpoint_reports_the_scored_run_status(self):
        """Regression: the Studio said "Solving" for a run that had reached endTime
        without converging (DrivAer standard, 2500/2500)."""
        cases = {
            "status_completed": dict(n=500, end_time=500, slope=0.05),
            "status_running": dict(n=300, end_time=3000, slope=0.05),
            "status_diverged": dict(n=300, end_time=3000, slope=0.05,
                                    monitor={"status": "diverged", "iteration": 300}),
            "status_converged": dict(n=300, end_time=3000),
        }
        for name, kw in cases.items():
            _, case_dir = self._case(name, **kw)
            res = asyncio.run(api_telemetry_forces(name, max_points=2))
            self.assertEqual(res["run_status"], evaluate_case(case_dir)["status"], name)
        self.assertEqual(asyncio.run(api_telemetry_forces("status_completed", max_points=2))["run_status"],
                         "completed")

    def test_monitor_window_from_config_is_used(self):
        name, _ = self._case("trust_window", n=600, end_time=3000)
        trust = asyncio.run(api_telemetry_trust(name))
        drag = next(c for c in trust["checks"] if c["name"] == "Drag average")
        self.assertEqual(drag["state"], "info")  # 0.09 N per 300 it on ~10.2 N: 0.9 %
        self.assertIn("over the last 300 iterations", drag["detail"])

    def test_solver_endpoint_reports_clipping(self):
        name, _ = self._case("trust_clip", n=300, end_time=3000, bounding_at=range(1, 301))
        res = asyncio.run(api_telemetry_solver(name))
        self.assertTrue(res["bounding"]["persistent"])
        self.assertEqual(res["bounding"]["fields"], {"k": 300, "omega": 300})

    def test_invalid_case_name(self):
        from fastapi import HTTPException

        with self.assertRaises(HTTPException):
            asyncio.run(api_telemetry_trust("../evil"))


class TestRemoteTrust(unittest.TestCase):
    """Cluster-only cases: config, monitor verdict and end time come from the bundle."""

    def test_cluster_case_uses_bundled_config_and_monitor(self):
        name = "trust_remote_only_case"
        captured = []

        def mock_run(cmd, timeout=30.0):
            captured.append(cmd)
            files = {
                f"cases/{name}/case_config.json": json.dumps({"solver": {"end_time": 3000}}),
                f"cases/{name}/postProcessing/forces/0/force.dat": _force_dat(
                    (t, 10.0, 30.0) for t in range(1, 401)
                ),
                f"cases/{name}/log.simpleFoam": _solver_log(400),
                f"cases/{name}/monitor_status.json": json.dumps({"status": "diverged", "iteration": 400}),
            }
            out = "".join(f"{FILE_BEGIN}{path}\n{text}\n{FILE_END}\n" for path, text in files.items())
            return (0, out, "")

        with patch.object(ClusterSSHClient, "is_connected", new_callable=PropertyMock, return_value=True):
            with patch.object(ClusterSSHClient, "run_command", side_effect=mock_run):
                solver = asyncio.run(api_telemetry_solver(name))
                trust = asyncio.run(api_telemetry_trust(name))

        # Regression: end_time (and so the ETA) was None for cluster-only cases.
        self.assertEqual(solver["end_time"], 3000.0)
        self.assertIn("monitor_status.json", captured[0])
        self.assertIn("log.convergenceMonitor", captured[0])
        self.assertEqual(trust["status"], "diverged")
        self.assertEqual(trust["verdict"], "not_usable")


class TestMonitorSettings(unittest.TestCase):
    def test_defaults_and_overrides(self):
        self.assertEqual(caseconfig.monitor_settings(None), (200, 0.5))
        self.assertEqual(caseconfig.monitor_settings({"monitor": {"window": 300, "threshold": 1}}), (300, 1.0))
        self.assertEqual(caseconfig.monitor_settings({"monitor": {"window": "x"}}), (200, 0.5))


if __name__ == "__main__":
    unittest.main()
