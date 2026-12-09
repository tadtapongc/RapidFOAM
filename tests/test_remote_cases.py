"""Parity between the cluster inventory script and postproc.forces (Phase 5c).

The runtime script used to be an unsearchable string embedded in ssh_client.
It now lives in ``runtime/remote_cases.py``; this test runs it against a fixture
case and checks its force summary matches the canonical reader.
"""

from __future__ import annotations

import contextlib
import io
import json
import runpy
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from rapidfoam.postproc.forces import check_convergence, load_axis_config, read_forces

RUNTIME = Path(__file__).resolve().parents[1] / "src" / "rapidfoam" / "runtime" / "remote_cases.py"

FORCE_HEADER = "# Time total(fx fy fz) pressure(fx fy fz) viscous(fx fy fz)\n"


def run_inventory(repo: Path) -> list[dict]:
    argv = sys.argv
    sys.argv = ["remote_cases.py", str(repo)]
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            runpy.run_path(str(RUNTIME), run_name="__main__")
    finally:
        sys.argv = argv
    out = buf.getvalue()
    payload = out.split("__CASE_JSON_START__")[1].split("__CASE_JSON_END__")[0]
    return json.loads(payload)


class RemoteCasesParityTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.repo = Path(self.temp.name)
        case = self.repo / "cases" / "demo"
        forces = case / "postProcessing" / "forces" / "0"
        forces.mkdir(parents=True, exist_ok=True)
        lines = [FORCE_HEADER]
        for i in range(1, 41):
            lines.append(f"{i} (0.0 -200.0 -50.0) (0 0 0) (0 0 0)\n")
        (forces / "force.dat").write_text("".join(lines), encoding="utf-8")
        (case / "case_config.json").write_text(json.dumps({
            "flow": {"velocity": 20.0, "direction": "-z"},
            "outputs": {"drag_axis": "-z", "downforce_axis": "-y"},
            "fidelity": "standard",
            "domain_faces": {
                "-x": "farField", "+x": "farField", "-y": "ground",
                "+y": "farField", "+z": "inlet", "-z": "outlet",
            },
        }), encoding="utf-8")
        self.case = case

    def test_force_summary_matches_canonical_reader(self):
        result = {c["name"]: c for c in run_inventory(self.repo)}["demo"]

        di, ds, fi, fs, _, _ = load_axis_config(
            str(self.case / "case_config.json"), case_dir=self.case
        )
        times, drags, downforces = read_forces(
            [self.case / "postProcessing" / "forces" / "0" / "force.dat"], di, ds, fi, fs
        )
        _, _, _, d_avg, f_avg = check_convergence(drags, downforces)

        self.assertEqual(result["latest_iter"], int(times[-1]))
        self.assertAlmostEqual(result["drag"], round(d_avg, 2), places=2)
        self.assertAlmostEqual(result["downforce"], round(f_avg, 2), places=2)

    def test_two_pass_meshing_status_tracks_pass2_layering(self):
        # 1. Pass 1 finished, Pass 2 actively running -> Meshing (NOT Meshed)
        c_running = self.repo / "cases" / "two_pass_running"
        (c_running / "system").mkdir(parents=True)
        (c_running / "system" / "snappyHexMeshDict_layering").write_text("// dict\n", encoding="utf-8")
        (c_running / "log.snappyHexMesh").write_text("Snapping...\nEnd\n", encoding="utf-8")
        (c_running / "log.snappyHexMesh.layering").write_text("Adding layers...\n", encoding="utf-8")

        # 2. Pass 1 finished, Pass 2 crashed -> Failed (NOT Meshed)
        c_failed = self.repo / "cases" / "two_pass_failed"
        (c_failed / "system").mkdir(parents=True)
        (c_failed / "system" / "snappyHexMeshDict_layering").write_text("// dict\n", encoding="utf-8")
        (c_failed / "log.snappyHexMesh").write_text("Snapping...\nEnd\n", encoding="utf-8")
        (c_failed / "log.snappyHexMesh.layering").write_text("--> FOAM FATAL ERROR\n", encoding="utf-8")

        # 3. Pass 1 finished, Pass 2 finished -> Meshed
        c_done = self.repo / "cases" / "two_pass_done"
        (c_done / "system").mkdir(parents=True)
        (c_done / "system" / "snappyHexMeshDict_layering").write_text("// dict\n", encoding="utf-8")
        (c_done / "log.snappyHexMesh").write_text("Snapping...\nEnd\n", encoding="utf-8")
        (c_done / "log.snappyHexMesh.layering").write_text("Layers done\nEnd\n", encoding="utf-8")

        # 4. Pass 1 finished, Pass 2 hasn't written log yet (transition gap) -> Meshing
        c_gap = self.repo / "cases" / "two_pass_gap"
        (c_gap / "system").mkdir(parents=True)
        (c_gap / "system" / "snappyHexMeshDict_layering").write_text("// dict\n", encoding="utf-8")
        (c_gap / "log.snappyHexMesh").write_text("Snapping...\nEnd\n", encoding="utf-8")

        by_name = {c["name"]: c for c in run_inventory(self.repo)}
        self.assertEqual(by_name["two_pass_running"]["status"], "Meshing")
        self.assertEqual(by_name["two_pass_failed"]["status"], "Failed")
        self.assertEqual(by_name["two_pass_done"]["status"], "Meshed")
        self.assertEqual(by_name["two_pass_gap"]["status"], "Meshing")


    def _solver_case(self, name, rows, config=None, monitor_status=None):
        case = self.repo / "cases" / name
        forces = case / "postProcessing" / "forces" / "0"
        forces.mkdir(parents=True, exist_ok=True)
        (forces / "force.dat").write_text(FORCE_HEADER + "".join(rows), encoding="utf-8")
        cfg = {"outputs": {"drag_axis": "-z", "downforce_axis": "-y"},
               "domain_faces": {"-x": "farField", "+x": "farField", "-y": "ground",
                                "+y": "farField", "+z": "inlet", "-z": "outlet"}}
        cfg.update(config or {})
        (case / "case_config.json").write_text(json.dumps(cfg), encoding="utf-8")
        (case / "log.simpleFoam").write_text("Time = 40\nEnd\n", encoding="utf-8")
        if monitor_status is not None:
            (case / "monitor_status.json").write_text(json.dumps(monitor_status), encoding="utf-8")
        return case

    def test_divergence_guard_stop_is_listed_as_diverged(self):
        # Regression: a guard stop ends simpleFoam with "End", so the run was
        # listed as Completed.
        rows = [f"{i} (0.0 -200.0 -50.0) (0 0 0) (0 0 0)\n" for i in range(1, 41)]
        self._solver_case("blown", rows, monitor_status={"status": "diverged", "iteration": 40})
        blown = {c["name"]: c for c in run_inventory(self.repo)}["blown"]
        self.assertEqual(blown["status"], "Diverged")
        self.assertFalse(blown["converged"])

        # The monitor log alone (no status file) is enough too.
        case = self._solver_case("blown_log", rows)
        (case / "log.convergenceMonitor").write_text("  DIVERGING at iteration 40: drag = 1e6 N\n",
                                                      encoding="utf-8")
        self.assertEqual({c["name"]: c for c in run_inventory(self.repo)}["blown_log"]["status"], "Diverged")

    def test_non_finite_force_rows_are_skipped(self):
        # Regression: a nan row reached json.dumps as NaN, which the Studio API
        # cannot return, so the whole cluster case list failed to load.
        rows = [f"{i} (0.0 -200.0 -50.0) (0 0 0) (0 0 0)\n" for i in range(1, 41)]
        rows.append("41 (nan nan nan) (0 0 0) (0 0 0)\n")
        self._solver_case("nan_case", rows)
        repo = str(self.repo)
        argv = sys.argv
        sys.argv = ["remote_cases.py", repo]
        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf):
                runpy.run_path(str(RUNTIME), run_name="__main__")
        finally:
            sys.argv = argv
        payload = buf.getvalue().split("__CASE_JSON_START__")[1].split("__CASE_JSON_END__")[0]
        self.assertNotIn("NaN", payload)
        nan_case = {c["name"]: c for c in json.loads(payload)}["nan_case"]
        self.assertEqual(nan_case["latest_iter"], 40)
        self.assertAlmostEqual(nan_case["drag"], 50.0)

    def test_convergence_uses_the_case_monitor_settings(self):
        # Regression: the inventory judged convergence with a fixed 200-iteration
        # window and 0.5 % threshold, ignoring the case's monitor settings.
        rows = [f"{i} (0.0 -200.0 {-(50.0 + (i % 2) * 0.5)}) (0 0 0) (0 0 0)\n" for i in range(1, 41)]
        self._solver_case("loose", rows, config={"monitor": {"threshold": 2.0, "window": 30}})
        self._solver_case("strict", rows, config={"monitor": {"threshold": 0.1, "window": 30}})
        self._solver_case("override", rows, config={"monitor": {"threshold": 0.1},
                                                    "overrides": {"monitor": {"threshold": 2.0}}})
        by_name = {c["name"]: c for c in run_inventory(self.repo)}
        self.assertTrue(by_name["loose"]["converged"])
        self.assertEqual(by_name["loose"]["status"], "Converged")
        self.assertFalse(by_name["strict"]["converged"])
        self.assertTrue(by_name["override"]["converged"])


class RemoteCasesImportTest(unittest.TestCase):
    """Regression: the script had no ``__main__`` guard, so the web server's
    ``import`` (used only to find the file) scanned its own ``./cases`` and
    printed the JSON markers to the server's stdout."""

    def test_import_has_no_side_effects(self):
        sys.modules.pop("rapidfoam.runtime.remote_cases", None)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            import rapidfoam.runtime.remote_cases  # noqa: F401
        self.assertEqual("", buf.getvalue())

    def test_exec_over_ssh_still_runs_main(self):
        # ssh_client ships the file as ``python3 -c "exec(<source>)" <repo>``;
        # exec in ``-c`` runs in __main__, so the guard must still fire there.
        import base64
        import subprocess

        with tempfile.TemporaryDirectory() as repo:
            (Path(repo) / "cases" / "empty_case").mkdir(parents=True)
            b64 = base64.b64encode(RUNTIME.read_bytes()).decode("ascii")
            code = f"import base64; exec(base64.b64decode('{b64}').decode('utf-8'))"
            out = subprocess.run([sys.executable, "-c", code, repo], capture_output=True,
                                 text=True, check=True).stdout
        payload = out.split("__CASE_JSON_START__")[1].split("__CASE_JSON_END__")[0]
        self.assertEqual(["empty_case"], [c["name"] for c in json.loads(payload)])

    def test_ssh_client_locates_script_without_importing_it(self):
        from rapidfoam.web.ssh_client import _runtime_script_path

        sys.modules.pop("rapidfoam.runtime.remote_cases", None)
        self.assertEqual(RUNTIME, _runtime_script_path("remote_cases").resolve())
        self.assertNotIn("rapidfoam.runtime.remote_cases", sys.modules)


if __name__ == "__main__":
    unittest.main()
