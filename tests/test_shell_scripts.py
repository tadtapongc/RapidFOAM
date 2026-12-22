"""Execute generated scripts with fake OpenFOAM commands in isolated Linux cases."""
from __future__ import annotations

import copy
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from rapidfoam.casegen.scripts import write_scripts
from rapidfoam.config import DEFAULT_CONFIG


@unittest.skipUnless(os.name == "posix" and shutil.which("bash"), "Requires Linux bash")
class ShellScriptsTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="rapidfoam_scripts_")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.case = self.root / "case with spaces"
        (self.case / "system").mkdir(parents=True)
        (self.case / "system/controlDict").write_text("stopAt endTime;\n")
        (self.case / "constant/triSurface").mkdir(parents=True)
        (self.case / "constant/triSurface/sample.stl").write_text(
            "solid sample\nendsolid sample\n"
        )
        self.scratch = self.root / "scratch"
        self.scratch.mkdir()
        runfunctions = self.root / "foam/bin/tools/RunFunctions"
        runfunctions.parent.mkdir(parents=True)
        runfunctions.write_text('''runApplication() {
    if [ "$1" = "-s" ]; then shift 2; fi
    "$@"
}
runParallel() {
    if [ "$1" = "-s" ]; then shift 2; fi
    "$@"
}
''')
        tool = self.bin / "fake-tool"
        tool.write_text('''#!/bin/bash
name=$(basename "$0")
if [ "$name" = "$FAIL_STAGE" ]; then exit 31; fi
case "$name" in
    decomposePar)
        mkdir -p processor0
        echo recoverable > processor0/state
        ;;
    simpleFoam)
        touch "$HARNESS_ROOT/solver.started"
        if [ -d processor0 ]; then
            # The last written time: endTime unless the test stops the run early.
            end=$(awk '$1 == "endTime" { gsub(";", "", $2); print $2; exit }' system/controlDict)
            mkdir -p "processor0/${FAKE_LAST_TIME:-${end:-0}}"
        fi
        if [ "$WAIT_SOLVER" = 1 ]; then
            while true; do sleep 0.1; done
        fi
        exit "${FAKE_SOLVER_STATUS:-0}"
        ;;
    reconstructPar)
        if [ "${RECONSTRUCT_STATUS:-0}" -ne 0 ]; then exit "$RECONSTRUCT_STATUS"; fi
        cp processor0/state reconstructed
        ;;
    surfaceCheck)
        case "${SURFACE_MODE:-}" in
            open)
                echo "Surface is not closed since not all edges connected to two faces:"
                echo "    connected to one face : 420"
                echo "    connected to >2 faces : 0"
                ;;
            self)
                echo "Surface is closed. All edges connected to two faces."
                echo "Surface is self-intersecting at 3 locations."
                ;;
            illegal)
                echo "Surface has 3 illegal triangles."
                ;;
            *)
                echo "Surface has no illegal triangles."
                echo "Surface is closed. All edges connected to two faces."
                echo "Number of unconnected parts : 1"
                ;;
        esac
        ;;
    snappyHexMesh)
        echo "$*" >> "$HARNESS_ROOT/snappy.log"
        ;;
    checkMesh)
        if [ "${CHECKMESH_MODE:-}" = negative ]; then
            echo " ***Zero or negative cell volume detected." | tee -a log.checkMesh
        fi
        ;;
    topoSet|createPatch|renumberMesh)
        echo "$name $*" >> "$HARNESS_ROOT/mesh_order.log"
        ;;
    mpirun)
        shift 2
        exec "$@"
        ;;
    python3)
        # The layer summary runs in the foreground and exits; record it. Anything else is
        # the background convergence monitor, which runs until it is stopped.
        if [ "$1" = "./layer_summary.py" ]; then
            ls meshDiagnostics/*/nSurfaceLayers > "$HARNESS_ROOT/layer_summary.saw" 2>/dev/null || true
            echo "$*" >> "$HARNESS_ROOT/layer_summary.log"
            exit "${LAYER_SUMMARY_STATUS:-0}"
        fi
        echo $$ > "$HARNESS_ROOT/monitor.pid"
        trap 'exit 0' TERM INT
        while true; do sleep 0.1; done
        ;;
    rsync)
        args=("$@")
        count=${#args[@]}
        src=${args[$((count-2))]}
        dst=${args[$((count-1))]}
        if [ "$COPYBACK_FAIL" = 1 ] && [ "$dst" = "$ORIG_CASE/" ]; then exit 42; fi
        cp -a "$src/." "$dst/"
        ;;
esac
''')
        tool.chmod(0o755)
        for name in ("surfaceFeatureExtract", "surfaceCheck", "blockMesh", "decomposePar", "snappyHexMesh",
                     "reconstructParMesh", "checkMesh", "topoSet", "createPatch", "renumberMesh",
                     "potentialFoam", "simpleFoam", "reconstructPar", "mpirun", "python3", "rsync", "module"):
            (self.bin / name).symlink_to(tool)
        self.env = {**os.environ, "PATH": str(self.bin) + os.pathsep + os.environ["PATH"],
                    "WM_PROJECT_DIR": str(self.root / "foam"), "SLURM_JOB_ID": "test",
                    "SLURM_NTASKS": "2", "TMPDIR": str(self.scratch),
                    "HARNESS_ROOT": str(self.root), "ORIG_CASE": str(self.case),
                    "FOAM_INST_DIR": "", "FAIL_STAGE": "", "COPYBACK_FAIL": "0",
                    "SURFACE_MODE": "", "CHECKMESH_MODE": "",
                    "WAIT_SOLVER": "0", "SOLVER_STATUS": "0", "RECONSTRUCT_STATUS": "0"}

    def generate(self, surface=None, full_model=False, solver=None, monitor=None, flow=None, mesh_check=None):
        cfg = copy.deepcopy(DEFAULT_CONFIG)
        cfg["parallel"]["n_procs"] = 2
        cfg["slurm"].update(openfoam_source=None, openfoam_module=None)
        if full_model:
            # No symmetry face -> a full model, so an open surface is a leak.
            cfg["domain_faces"] = {
                "-x": "farField", "+x": "farField", "-y": "ground",
                "+y": "farField", "+z": "inlet", "-z": "outlet",
            }
        if surface:
            cfg["surface_check"].update(surface)
        if solver:
            cfg["solver"].update(solver)
        if monitor:
            cfg["monitor"].update(monitor)
        if flow:
            cfg["flow"].update(flow)
        if mesh_check:
            cfg["mesh_check"].update(mesh_check)
        write_scripts(cfg, self.case)

    def run_script(self, name, **env):
        if "SOLVER_STATUS" in env:
            env["FAKE_SOLVER_STATUS"] = env.pop("SOLVER_STATUS")
        return subprocess.run(["bash", str(self.case/name)], cwd=self.case,
                              env={**self.env, **env}, text=True, capture_output=True, timeout=15)

    def assert_monitor_stopped(self):
        path = self.root/"monitor.pid"
        if path.exists():
            with self.assertRaises(ProcessLookupError):
                os.kill(int(path.read_text()), 0)

    def test_all_generated_shell_syntax(self):
        self.generate()
        for name in ("Allrun", "Allrun.parallel", "Allclean", "run.sh"):
            result = subprocess.run(["bash", "-n", str(self.case/name)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_serial_solver_failure_is_reported(self):
        self.generate()
        result = self.run_script("Allrun", SOLVER_STATUS="17")
        self.assertEqual(result.returncode, 17, result.stdout+result.stderr)
        self.assertNotIn("Done.", result.stdout)
        self.assert_monitor_stopped()

    def test_parallel_solver_failure_recovers_results_and_reports_failure(self):
        self.generate()
        result = self.run_script("Allrun.parallel", SOLVER_STATUS="17")
        self.assertEqual(result.returncode, 17, result.stdout+result.stderr)
        self.assertEqual((self.case/"reconstructed").read_text().strip(), "recoverable")
        self.assertFalse((self.case/"processor0").exists())
        self.assert_monitor_stopped()

    def test_parallel_reconstruction_failure_keeps_processors(self):
        self.generate()
        result = self.run_script("Allrun.parallel", RECONSTRUCT_STATUS="23")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual((self.case/"processor0/state").read_text().strip(), "recoverable")

    def test_slurm_in_place_reconstruction_failure_keeps_processors(self):
        self.generate()
        result = self.run_script("run.sh", RECONSTRUCT_STATUS="23")
        self.assertNotEqual(result.returncode, 0)
        self.assertTrue((self.case/"processor0/state").exists())
        self.assert_monitor_stopped()

    def test_slurm_solver_failure_survives_successful_cleanup(self):
        self.generate()
        result = self.run_script("run.sh", SOLVER_STATUS="17")
        self.assertEqual(result.returncode, 17, result.stdout+result.stderr)
        self.assertTrue((self.case/"reconstructed").exists())

    def test_slurm_success(self):
        self.generate()
        result = self.run_script("run.sh")
        self.assertEqual(result.returncode, 0, result.stdout+result.stderr)
        self.assertTrue((self.case/"reconstructed").exists())
        self.assert_monitor_stopped()

    def test_failed_meshing_preserves_mesh_processors(self):
        self.generate()
        result = self.run_script("run.sh", FAIL_STAGE="snappyHexMesh")
        self.assertEqual(result.returncode, 31, result.stdout+result.stderr)
        self.assertTrue((self.case/"processor0/state").exists())
        self.assertFalse((self.case/"reconstructed").exists())

    def test_surface_check_gate_passes_on_clean_geometry(self):
        self.generate()
        result = self.run_script("run.sh")
        self.assertEqual(result.returncode, 0, result.stdout+result.stderr)
        self.assertTrue((self.case/"log.surfaceCheck").exists())
        self.assertTrue((self.case/"reconstructed").exists())

    def test_surface_check_report_only_does_not_stop_on_open_geometry(self):
        # Default surface_check.enforce is off: the run reports but continues.
        self.generate()
        result = self.run_script("run.sh", SURFACE_MODE="open")
        self.assertEqual(result.returncode, 0, result.stdout+result.stderr)
        self.assertTrue((self.case/"log.surfaceCheck").exists())
        self.assertTrue((self.case/"reconstructed").exists())
        self.assertIn("report-only", result.stdout)

    def test_surface_check_enforce_aborts_on_open_geometry(self):
        self.generate(surface={"enforce": True}, full_model=True)
        result = self.run_script("run.sh", SURFACE_MODE="open")
        self.assertNotEqual(result.returncode, 0, result.stdout+result.stderr)
        self.assertFalse((self.case/"processor0").exists())
        self.assertIn("not closed", result.stderr)

    def test_surface_check_enforce_exempts_default_half_model(self):
        # Default config assigns a symmetry face, so an open cut is legitimate:
        # enforce must not abort and the run should carry on to meshing.
        self.generate(surface={"enforce": True})
        result = self.run_script("run.sh", SURFACE_MODE="open")
        self.assertEqual(result.returncode, 0, result.stdout+result.stderr)
        self.assertNotIn("not closed", result.stderr)
        self.assertIn(">>> Running blockMesh", result.stdout)

    def test_surface_check_enforce_aborts_on_self_intersection(self):
        self.generate(surface={"enforce": True})
        result = self.run_script("Allrun", SURFACE_MODE="self")
        self.assertNotEqual(result.returncode, 0, result.stdout+result.stderr)
        self.assertFalse((self.case/"processor0").exists())
        self.assertIn("self-intersecting", result.stderr)

    def test_surface_check_enforce_aborts_on_illegal_triangles(self):
        self.generate(surface={"enforce": True})
        result = self.run_script("Allrun.parallel", SURFACE_MODE="illegal")
        self.assertNotEqual(result.returncode, 0, result.stdout+result.stderr)
        self.assertFalse((self.case/"processor0").exists())
        self.assertIn("illegal triangles", result.stderr)

    def test_surface_check_enforce_allows_illegal_triangles_up_to_the_limit(self):
        # Regression: the generated gate failed on any illegal triangle and
        # ignored surface_check.max_illegal_triangles (the mock reports 3 on
        # the case's single STL, so the total is 3).
        self.generate(surface={"enforce": True, "max_illegal_triangles": 3})
        result = self.run_script("Allrun.parallel", SURFACE_MODE="illegal")
        self.assertEqual(result.returncode, 0, result.stdout+result.stderr)
        self.assertNotIn("illegal triangles", result.stderr)
        # Allrun.parallel runs blockMesh via runApplication (no ">>> Running"
        # banner, that is run.sh), so check the run went past the gate to the end.
        self.assertIn("Done. Results in", result.stdout)

    def test_layering_pass_runs_when_dict_present(self):
        self.generate()
        (self.case/"system/snappyHexMeshDict_layering").write_text("", encoding="utf-8")
        result = self.run_script("Allrun")
        self.assertEqual(result.returncode, 0, result.stdout+result.stderr)
        log = (self.root/"snappy.log").read_text(encoding="utf-8")
        self.assertIn("layering", log)

    def test_layer_fields_are_preserved_before_processor_cleanup(self):
        """snappy's nSurfaceLayers must survive the `rm -rf processor*` step."""
        self.generate()
        field = self.case/"processor0/constant/nSurfaceLayers"
        field.parent.mkdir(parents=True)
        field.write_text("dummy layer field\n", encoding="utf-8")
        boundary = self.case/"processor0/constant/polyMesh/boundary"
        boundary.parent.mkdir(parents=True)
        boundary.write_text("dummy boundary\n", encoding="utf-8")
        # Left over from an earlier mesh on more processors: it must not be summarised again.
        old = self.case/"meshDiagnostics/processor9_constant/nSurfaceLayers"
        old.parent.mkdir(parents=True)
        old.write_text("old layer field\n", encoding="utf-8")
        result = self.run_script("Allrun.parallel")
        self.assertEqual(result.returncode, 0, result.stdout+result.stderr)
        preserved = self.case/"meshDiagnostics/processor0_constant/nSurfaceLayers"
        self.assertTrue(preserved.is_file())
        self.assertEqual(preserved.read_text(encoding="utf-8"), "dummy layer field\n")
        self.assertEqual(preserved.with_name("boundary").read_text(encoding="utf-8"), "dummy boundary\n")
        self.assertFalse(old.exists())
        self.assertFalse((self.case/"processor0").exists())

    def test_layer_summary_runs_on_preserved_fields_and_never_fails_the_job(self):
        """layer_summary.py runs once the fields are in meshDiagnostics/, after a stale
        summary is removed, and a failing summary does not stop the run."""
        for script in ("Allrun.parallel", "run.sh"):
            with self.subTest(script=script):
                self.generate()
                for name in ("layer_summary.log", "layer_summary.saw"):
                    (self.root/name).unlink(missing_ok=True)
                field = self.case/"processor0/constant/nSurfaceLayers"
                field.parent.mkdir(parents=True, exist_ok=True)
                field.write_text("dummy layer field\n", encoding="utf-8")
                stale = self.case/"meshDiagnostics/first_layer.json"
                stale.parent.mkdir(parents=True, exist_ok=True)
                stale.write_text('{"schema": 1, "stale": true}\n', encoding="utf-8")
                result = self.run_script(script, LAYER_SUMMARY_STATUS="1")
                self.assertEqual(result.returncode, 0, result.stdout+result.stderr)
                self.assertEqual((self.root/"layer_summary.log").read_text(encoding="utf-8").split(),
                                 ["./layer_summary.py", "meshDiagnostics"])
                # It saw the preserved field, so it ran after the copy and before processor* went.
                self.assertIn("meshDiagnostics/processor0_constant/nSurfaceLayers",
                              (self.root/"layer_summary.saw").read_text(encoding="utf-8"))
                # The stale summary was removed (the failing fake wrote no new one).
                self.assertFalse(stale.exists())

    def stop_at(self, end_time):
        """The harness writes scripts only; give the case the controlDict end time."""
        (self.case / "system/controlDict").write_text(f"stopAt endTime;\nendTime {end_time};\n")

    def test_reconstruct_none_skips_reconstruct_and_cleans_processors(self):
        self.generate(solver={"reconstruct": "none"})
        self.stop_at(800)
        (self.case / "postProcessing" / "forces" / "0").mkdir(parents=True)
        result = self.run_script("Allrun.parallel")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertFalse((self.case / "reconstructed").exists())
        self.assertFalse((self.case / "processor0").exists())

    def test_reconstruct_none_keeps_fields_of_a_manually_stopped_run(self):
        # Ahmed `fine` (job 337061, 2026-12-07): stopAt writeNow at iteration 500 of 972 with
        # reconstruct none deleted processor*/, losing about 23 h of solve.
        for script in ("Allrun.parallel", "run.sh"):
            with self.subTest(script=script):
                self.generate(solver={"reconstruct": "none", "end_time": 972})
                self.stop_at(972)
                (self.case / "postProcessing" / "forces" / "0").mkdir(parents=True, exist_ok=True)
                result = self.run_script(script, FAKE_LAST_TIME="500")
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertTrue((self.case / "processor0" / "500").is_dir())
                self.assertIn("keeping processor*/", result.stdout)

    def test_reconstruct_none_cleans_a_run_the_monitor_stopped(self):
        for script in ("Allrun.parallel", "run.sh"):
            with self.subTest(script=script):
                self.generate(solver={"reconstruct": "none", "end_time": 972})
                self.stop_at(972)
                (self.case / "postProcessing" / "forces" / "0").mkdir(parents=True, exist_ok=True)
                (self.case / "monitor_status.json").write_text('{"status": "converged"}\n', encoding="utf-8")
                result = self.run_script(script, FAKE_LAST_TIME="500")
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertFalse((self.case / "processor0").exists())

    def test_run_sh_writes_the_stage_clock(self):
        # From-zero plan §6: the budget wall time runs from job start to the end of the solver.
        self.generate()
        result = self.run_script("run.sh")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        marks = [line.split() for line in (self.case / "log.timing").read_text().splitlines()]
        self.assertEqual([m[0] for m in marks], ["job_start", "mesh_start", "mesh_end", "solver_start", "solver_end"])
        times = [int(m[1]) for m in marks]
        self.assertEqual(times, sorted(times))

    def test_reconstruct_latest_runs_reconstruct_with_latest_flag(self):
        self.generate(solver={"reconstruct": "latest"})
        result = self.run_script("run.sh")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue((self.case / "reconstructed").exists())
        self.assertIn("-latestTime", (self.case / "run.sh").read_text(encoding="utf-8"))

    def test_fail_on_divergence_exits_2_when_monitor_reports_diverged(self):
        self.generate(monitor={"fail_on_divergence": True})
        (self.case / "monitor_status.json").write_text('{"status": "diverged"}\n', encoding="utf-8")
        result = self.run_script("Allrun.parallel")
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("Divergence guard", result.stderr)

    def test_invalid_cell_guard_stops_before_the_solver(self):
        # Windsor standard (job 337300): the layer pass left 62 negative-volume cells,
        # checkMesh exits 0, and simpleFoam crashed on its first pressure solve.
        self.generate()
        for script in ("Allrun", "Allrun.parallel", "run.sh"):
            with self.subTest(script=script):
                (self.root / "solver.started").unlink(missing_ok=True)
                (self.case / "log.checkMesh").unlink(missing_ok=True)
                result = self.run_script(script, CHECKMESH_MODE="negative")
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertIn("zero- or negative-volume cells", result.stderr)
                self.assertFalse((self.root / "solver.started").exists())

    def test_invalid_cell_guard_passes_a_clean_mesh(self):
        self.generate()
        result = self.run_script("Allrun.parallel")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue((self.root / "solver.started").exists())

    def test_invalid_cell_guard_can_be_turned_off(self):
        self.generate(mesh_check={"stop_on_invalid_cells": False})
        self.assertNotIn("Zero or negative cell volume", (self.case / "run.sh").read_text(encoding="utf-8"))
        result = self.run_script("Allrun.parallel", CHECKMESH_MODE="negative")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue((self.root / "solver.started").exists())

    def test_split_ground_runs_toposet_and_createpatch_before_renumber(self):
        self.generate(flow={"ground_mode": "fixed", "ground_no_slip_start": -2.339})
        for script in ("Allrun", "Allrun.parallel", "run.sh"):
            order_log = self.root / "mesh_order.log"
            order_log.unlink(missing_ok=True)
            result = self.run_script(script)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            lines = [line.strip() for line in order_log.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(
                lines,
                ["topoSet", "createPatch -overwrite", "renumberMesh -overwrite -noFunctionObjects"],
            )

    def test_sigterm_attempts_recovery_without_losing_failed_results(self):
        self.generate()
        proc = subprocess.Popen(["bash", str(self.case/"run.sh")], cwd=self.case,
                                env={**self.env, "WAIT_SOLVER": "1", "RECONSTRUCT_STATUS": "23"},
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                start_new_session=True)
        try:
            deadline = time.monotonic()+5
            while not (self.root/"solver.started").exists() and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertTrue((self.root/"solver.started").exists())
            os.killpg(proc.pid, signal.SIGTERM)
            stdout, stderr = proc.communicate(timeout=10)
            self.assertEqual(proc.returncode, 143, stdout+stderr)
            self.assertTrue((self.case/"processor0/state").exists())
        finally:
            if proc.poll() is None:
                os.killpg(proc.pid, signal.SIGKILL)
                proc.communicate()


if __name__ == "__main__":
    unittest.main()
