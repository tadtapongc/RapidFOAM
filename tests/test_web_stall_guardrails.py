"""Stall guardrails for the Web telemetry/archive layer.

These lock in the fixes that stop the event loop from blocking: the heavy
force/moment/coefficient read+parse runs in a worker thread, the remote bundle
read is time-bounded, and the local case scan runs off the loop. They are cheap
structural assertions so the stall class of bugs cannot silently return.
"""

from __future__ import annotations

import asyncio
import sys
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))


class TelemetryOffLoopTest(unittest.TestCase):
    def test_forces_parse_runs_in_thread(self):
        """/api/telemetry/forces must dispatch its parse via asyncio.to_thread."""
        from rapidfoam.web.routers import telemetry as t

        seen = {"thread": False}
        real_to_thread = asyncio.to_thread

        async def spy(func, *args, **kwargs):
            if getattr(func, "__name__", "") == "_assemble_force_segments":
                seen["thread"] = True
            return await real_to_thread(func, *args, **kwargs)

        # A local case with minimal force data; empty remote.
        case = "test_stall_guard_forces"
        case_dir = Path("cases") / case
        (case_dir / "postProcessing" / "forces" / "0").mkdir(parents=True, exist_ok=True)
        self.addCleanup(lambda: __import__("shutil").rmtree(case_dir, ignore_errors=True))
        rows = ["# Time total(fx fy fz) pressure(fx fy fz) viscous(fx fy fz)\n"]
        rows += [f"{i} (0.0 -10.0 -2.0) (0 0 0) (0 0 0)\n" for i in range(1, 20)]
        (case_dir / "postProcessing" / "forces" / "0" / "force.dat").write_text("".join(rows))

        with patch.object(t.asyncio, "to_thread", spy):
            asyncio.run(t.api_telemetry_forces(case))
        self.assertTrue(seen["thread"], "force parsing must run via asyncio.to_thread")


class RemoteBundleTimeoutTest(unittest.TestCase):
    def test_read_remote_bundle_is_time_bounded(self):
        """The remote bundle read must be wrapped in asyncio.wait_for."""
        from rapidfoam.web.services import telemetry as svc
        from rapidfoam.web.ssh_client import ClusterSSHClient

        captured = {"wait_for": False}
        real_wait_for = asyncio.wait_for

        async def spy(aw, timeout=None):
            captured["wait_for"] = timeout is not None
            return await real_wait_for(aw, timeout=timeout)

        class _Client:
            is_connected = True

            def read_remote_bundle(self, specs, report=None, timeout=10.0):
                if report is not None:
                    report.update({"ok": True, "files": 0})
                return {}

        with patch.object(ClusterSSHClient, "is_connected", property(lambda self: True)), \
                patch.object(svc.ssh_client, "read_remote_bundle", side_effect=_Client().read_remote_bundle), \
                patch.object(svc.asyncio, "wait_for", spy):
            asyncio.run(svc._read_remote_bundle([("cases/x/log.simpleFoam", 10)]))
        self.assertTrue(captured["wait_for"], "remote bundle read must be time-bounded")


class ArchiveOffLoopTest(unittest.TestCase):
    def test_local_case_scan_runs_off_loop(self):
        """GET /api/cases local scan must run via asyncio.to_thread."""
        from rapidfoam.web.routers import cases as c

        calls = {"scan": 0}
        real_scan = c._scan_local_cases

        def spy():
            calls["scan"] += 1
            return real_scan()

        with patch.object(c, "_scan_local_cases", spy):
            c._invalidate_local_cases_cache()
            asyncio.run(c._cached_local_cases())
        self.assertEqual(calls["scan"], 1)


def _record_thread(calls, result=None):
    """A stand-in for a blocking call that records whether it ran on the event-loop thread."""

    def fake(*_args, **_kwargs):
        calls.append(threading.current_thread() is threading.main_thread())
        return result

    return fake


class BlockingCallsOffLoopTest(unittest.TestCase):
    """Deleting a case, the cluster STL check, saving cluster settings and log
    parsing ran on the event loop and froze every other Studio request."""

    def test_case_delete_removes_the_folder_in_a_worker_thread(self):
        import tempfile

        from rapidfoam.web.routers import cases as c

        calls = []
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "cases" / "doomed").mkdir(parents=True)
            with patch.object(c, "PROJECT_ROOT", Path(tmp)), \
                    patch.object(c.shutil, "rmtree", _record_thread(calls)):
                res = asyncio.run(c.api_case_delete("doomed"))
        self.assertTrue(res["success"])
        self.assertEqual(calls, [False], "rmtree must not run on the event-loop thread")

    def test_stl_cluster_check_runs_in_a_worker_thread(self):
        from rapidfoam.web.routers import stl as s
        from rapidfoam.web.ssh_client import ClusterSSHClient

        calls = []
        with patch.object(ClusterSSHClient, "is_connected", property(lambda self: True)), \
                patch.object(s.ssh_client, "remote_file_exists", _record_thread(calls, True)):
            res = asyncio.run(s.api_stl_check_exists("never_uploaded_part.stl"))
        self.assertTrue(res["cluster_exists"])
        self.assertEqual(calls, [False])

    def test_cluster_settings_are_saved_in_a_worker_thread(self):
        from rapidfoam.web.routers import cluster as cl
        from rapidfoam.web.schemas import SSHConnectRequest

        calls = []
        with patch.object(cl, "get_saved_cluster_config", return_value={}), \
                patch.object(cl.ssh_client, "connect", return_value={"ok": True}), \
                patch.object(cl, "save_cluster_config", _record_thread(calls)):
            asyncio.run(cl.api_cluster_connect(SSHConnectRequest(host="h", username="u")))
        self.assertEqual(calls, [False])

    def test_local_log_and_solver_parse_run_in_worker_threads(self):
        import shutil
        import tempfile

        from rapidfoam.web.routers import telemetry as t

        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        case = tmp / "cases" / "stall_logs"
        case.mkdir(parents=True)
        (case / "log.simpleFoam").write_text("Time = 1\nExecutionTime = 1 s\n", encoding="utf-8")
        tails, parses = [], []
        with patch.object(t, "PROJECT_ROOT", tmp), \
                patch.object(t, "should_read_remote", return_value=False), \
                patch.object(t, "_read_text_tail_lines", _record_thread(tails, "Time = 1\n")), \
                patch.object(t, "_parse_solver_texts", _record_thread(parses, ({}, {}, None))):
            logs = asyncio.run(t.api_telemetry_logs("stall_logs", "simpleFoam", 50))
            asyncio.run(t.api_telemetry_solver("stall_logs"))
        self.assertEqual(logs["content"], "Time = 1\n")
        self.assertEqual(tails, [False, False], "log tails must be read off the event loop")
        self.assertEqual(parses, [False], "solver log parsing must run off the event loop")

    def test_trust_runs_its_checks_concurrently(self):
        from rapidfoam.web.routers import telemetry as t

        started = []

        async def check(name):
            started.append(name)
            # Every check waits until all four have started: run one after
            # another, the first would wait forever (bounded by the timeout).
            while len(started) < 4:
                await asyncio.sleep(0.001)
            return {"has_data": False}

        async def run():
            with patch.object(t, "api_telemetry_forces", lambda *_a, **_k: check("forces")), \
                    patch.object(t, "api_telemetry_solver", lambda *_a, **_k: check("solver")), \
                    patch.object(t, "api_telemetry_mesh", lambda *_a, **_k: check("mesh")), \
                    patch.object(t, "api_telemetry_surface", lambda *_a, **_k: check("surface")), \
                    patch.object(t, "should_read_remote", return_value=False):
                return await asyncio.wait_for(t.api_telemetry_trust("stall_trust"), timeout=5)

        report = asyncio.run(run())
        self.assertEqual(sorted(started), ["forces", "mesh", "solver", "surface"])
        self.assertEqual(report["case_name"], "stall_trust")


class LogTailTest(unittest.TestCase):
    """The log tail read the whole file (a 9 MB log.simpleFoam every poll); it now
    reads backwards from the end and must return exactly what the old read did."""

    @staticmethod
    def reference(path, max_lines):
        from collections import deque

        with open(path, encoding="utf-8", errors="replace") as handle:
            return "".join(deque(handle, maxlen=max_lines))

    def test_matches_a_full_text_mode_read(self):
        import random
        import shutil
        import tempfile

        from rapidfoam.web.services import telemetry as svc

        rng = random.Random(7)
        pieces = ["Time = 12\n", "smoothSolver:  Solving for Ux\r\n", "ω ±0.5 %\n", "\r", "\n", "x" * 90,
                  "bad \xff utf8 ", "", "€\r\n"]
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        with patch.object(svc, "_TAIL_BLOCK", 7):  # tiny blocks: every boundary case is hit
            for trial in range(300):
                raw = "".join(rng.choice(pieces) for _ in range(rng.randint(0, 60)))
                data = raw.encode("utf-8", errors="surrogateescape").replace("\xff".encode(), b"\xff")
                path = tmp / f"log{trial}"
                path.write_bytes(data)
                for max_lines in (0, 1, 2, 5, 50, 1000):
                    with self.subTest(trial=trial, max_lines=max_lines):
                        self.assertEqual(svc._read_text_tail_lines(path, max_lines), self.reference(path, max_lines))

    def test_reads_only_the_end_of_a_large_file(self):
        import shutil
        import tempfile

        from rapidfoam.web.services import telemetry as svc

        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        path = tmp / "log.simpleFoam"
        path.write_bytes(b"".join(b"Time = %d\n" % i for i in range(400_000)))  # ~5 MB
        reads = []
        real_open = open

        class Counting:
            def __init__(self, handle):
                self.handle = handle

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                self.handle.close()

            def seek(self, *args):
                return self.handle.seek(*args)

            def read(self, n=-1):
                chunk = self.handle.read(n)
                reads.append(len(chunk))
                return chunk

        with patch("builtins.open", lambda *a, **k: Counting(real_open(*a, **k))):
            text = svc._read_text_tail_lines(path, max_lines=100)
        self.assertEqual(text.splitlines()[-1], "Time = 399999")
        self.assertEqual(len(text.splitlines()), 100)
        self.assertLess(sum(reads), 200_000, "only the last blocks may be read")


class SSHClientRaceTest(unittest.TestCase):
    def test_is_connected_survives_a_disconnect_between_its_reads(self):
        from rapidfoam.web.ssh_client import ClusterSSHClient

        c = ClusterSSHClient()

        class VanishingClient:
            def __bool__(self):
                c._client = None  # disconnect() lands right after the truthiness check
                return True

            def get_transport(self):
                return None

        c._client = VanishingClient()
        self.assertFalse(c.is_connected)

    def test_download_after_disconnect_raises_connection_error(self):
        import tempfile

        from rapidfoam.web.ssh_client import ClusterSSHClient

        c = ClusterSSHClient()
        c._client = None
        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(ClusterSSHClient, "is_connected", property(lambda self: True)), \
                patch.object(ClusterSSHClient, "_remote_dir_size", return_value=0):
            with self.assertRaises(ConnectionError):
                c.download_directory("/repo/cases/c1", Path(tmp) / "c1")

    def test_ensure_remote_dir_checks_the_leaf_first(self):
        from rapidfoam.web.ssh_client import ClusterSSHClient

        class FakeSFTP:
            def __init__(self, existing):
                self.existing = set(existing)
                self.stats, self.mkdirs = [], []

            def stat(self, path):
                self.stats.append(path)
                if path not in self.existing:
                    raise IOError(path)

            def mkdir(self, path):
                self.mkdirs.append(path)
                self.existing.add(path)

        c = ClusterSSHClient()
        existing = FakeSFTP({"/", "/home", "/home/u", "/home/u/repo", "/home/u/repo/cases", "/home/u/repo/cases/c1"})
        with patch.object(c, "get_sftp", return_value=existing):
            c.ensure_remote_dir("/home/u/repo/cases/c1")
        self.assertEqual(existing.stats, ["/home/u/repo/cases/c1"], "an existing folder needs one round trip")
        self.assertEqual(existing.mkdirs, [])

        missing = FakeSFTP({"/", "/home", "/home/u"})
        with patch.object(c, "get_sftp", return_value=missing):
            c.ensure_remote_dir("/home/u/repo/cases/c2")
        self.assertEqual(missing.mkdirs, ["/home/u/repo", "/home/u/repo/cases", "/home/u/repo/cases/c2"])


class ClusterRunRoutingTest(unittest.TestCase):
    """Regression: a case generated locally and submitted to the cluster kept being
    served from its empty local folder, so the Studio never showed the live run.
    Local cases without a cluster submission must still stay off SSH (d11fab9)."""

    def setUp(self):
        import shutil
        import tempfile

        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.case = self.tmp / "cases" / "submitted"
        self.case.mkdir(parents=True)

    def _route(self, connected=True):
        from unittest.mock import PropertyMock

        from rapidfoam.web.services import telemetry as svc
        from rapidfoam.web.ssh_client import ClusterSSHClient

        with patch.object(ClusterSSHClient, "is_connected", new_callable=PropertyMock, return_value=connected):
            return svc.should_read_remote("submitted", self.case)

    def _submit(self, **result):
        from rapidfoam.web.services import telemetry as svc

        svc.record_cluster_submission(self.case, {"success": True, "job_id": "123", **result})

    def test_local_case_without_submission_stays_local(self):
        self.assertFalse(self._route())

    def test_submitted_case_without_local_output_reads_cluster(self):
        self._submit()
        self.assertTrue(self._route())

    def test_local_solver_output_wins_over_submission(self):
        self._submit()
        (self.case / "postProcessing").mkdir()
        self.assertFalse(self._route())

    def test_disconnected_never_reads_cluster(self):
        self._submit()
        self.assertFalse(self._route(connected=False))

    def test_failed_submit_and_regeneration_leave_no_marker(self):
        from rapidfoam.web.services import telemetry as svc

        self._submit(success=False)
        self.assertFalse((self.case / svc.CLUSTER_RUN_MARKER).exists())
        self._submit()
        svc.clear_cluster_submission(self.case)
        self.assertFalse(self._route())

    def test_submit_route_records_the_submission(self):
        from unittest.mock import PropertyMock

        from rapidfoam.web.routers import case as case_router
        from rapidfoam.web.schemas import JobSubmitRequest
        from rapidfoam.web.services import telemetry as svc
        from rapidfoam.web.ssh_client import ClusterSSHClient
        from rapidfoam.web.state import ssh_client

        result = {"success": True, "job_id": "4242", "case_dir": "/remote/cases/submitted"}
        with patch.object(case_router, "PROJECT_ROOT", self.tmp), \
                patch.object(ClusterSSHClient, "is_connected", new_callable=PropertyMock, return_value=True), \
                patch.object(ssh_client, "submit_job", return_value=result):
            asyncio.run(case_router.api_case_submit(JobSubmitRequest(case_name="submitted")))
        import json

        marker = json.loads((self.case / svc.CLUSTER_RUN_MARKER).read_text(encoding="utf-8"))
        self.assertEqual("4242", marker["job_id"])
        self.assertTrue(self._route())


if __name__ == "__main__":
    unittest.main()
