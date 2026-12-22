"""Regression: Web Studio cluster commands and telemetry polls were slow.

Every ``run_command`` opened its own exec channel, so sshd started a login shell that
sourced ``~/.bashrc`` (OpenFOAM's bashrc and a ``module load``): ~1.2 s even for ``true``.
Commands now go through one persistent shell per session. A telemetry poll re-sent whole
growing files (~6.6 MB at 4,000 iterations); it now asks only for the bytes past what it
already holds and merges them, falling back to a whole read when a file shrank or was
replaced. paramiko is mocked throughout; the two bash tests run the real shell snippets.
"""

from __future__ import annotations

import asyncio
import base64
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock, PropertyMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from rapidfoam.web import ssh_client as mod  # noqa: E402
from rapidfoam.web.services import telemetry as svc  # noqa: E402
from rapidfoam.web.ssh_client import (  # noqa: E402
    FILE_BEGIN,
    FILE_END,
    SINCE_SUFFIX,
    ClusterSSHClient,
    _parse_marked_bundle,
    _since_segment,
)

_HAS_BASH = os.name == "posix" and shutil.which("bash")


class FakeShellChannel:
    """An exec channel running ``_SHELL_LOOP``: replies to each line via ``handler(cmd)``.

    ``handler`` returns ``(code, out, err)`` (str), or None to never answer (a hung
    command). ``banner`` is what ~/.bashrc prints before the first command; ``chunk``
    caps each recv so markers arrive split across reads.
    """

    def __init__(self, handler, banner=b"", chunk=1 << 16):
        self.handler = handler
        self.out = bytearray(banner)
        self.err = bytearray(b"Warn: could not determine prefix\n" if banner else b"")
        self.chunk = chunk
        self.closed = False
        self.exited = False
        self.commands = []
        self.exec_line = None

    def exec_command(self, line):
        self.exec_line = line

    def sendall(self, data):
        if self.closed:
            raise OSError("channel closed")
        token, _, b64 = data.decode("ascii").rstrip("\n").partition(" ")
        cmd = base64.b64decode(b64).decode("utf-8")
        self.commands.append(cmd)
        reply = self.handler(cmd)
        if reply is None:
            return
        code, out, err = reply
        self.out += out.encode() + f"{mod._SHELL_MARKER}{token}:{code}\n".encode()
        self.err += err.encode() + f"{mod._SHELL_MARKER}{token}\n".encode()

    def recv_ready(self):
        return bool(self.out)

    def recv_stderr_ready(self):
        return bool(self.err)

    def recv(self, n):
        n = min(n, self.chunk)
        data, self.out[:] = bytes(self.out[:n]), self.out[n:]
        return data

    def recv_stderr(self, n):
        n = min(n, self.chunk)
        data, self.err[:] = bytes(self.err[:n]), self.err[n:]
        return data

    def exit_status_ready(self):
        return self.exited

    def close(self):
        self.closed = True


def _default_handler(cmd):
    if cmd == "true":
        return 0, "", ""
    return 0, f"ran:{cmd}", ""


class FakeClient:
    """An SSH client whose transport opens FakeShellChannels; exec_command is the old path."""

    def __init__(self, handler=_default_handler, **channel_kwargs):
        self.handler = handler
        self.channel_kwargs = channel_kwargs
        self.channels = []
        self.exec_calls = []
        self.open_error = None
        self.transport = MagicMock()
        self.transport.is_active.return_value = True
        self.transport.open_session.side_effect = self._open_session

    def _open_session(self):
        if self.open_error is not None:
            raise self.open_error
        channel = FakeShellChannel(self.handler, **self.channel_kwargs)
        self.channels.append(channel)
        return channel

    def get_transport(self):
        return self.transport

    def exec_command(self, command, timeout=None):
        self.exec_calls.append(command)
        stdout = MagicMock()
        stdout.read.return_value = b"exec-out"
        stdout.channel.recv_exit_status.return_value = 0
        stderr = MagicMock()
        stderr.read.return_value = b""
        return None, stdout, stderr

    def close(self):
        pass


def _client_with(fake):
    c = ClusterSSHClient()
    c._client = fake
    return c


class PersistentShellTest(unittest.TestCase):
    def setUp(self):
        p = patch.object(mod, "_SHELL_POLL_S", 0.0005)
        p.start()
        self.addCleanup(p.stop)

    def test_commands_share_one_shell_and_frames_are_exact(self):
        replies = {
            "a": (3, "no newline at end", "warn: x"),
            "b": (0, "line1\nline2\n", ""),
            # Output that looks like a marker of some other token is just output.
            "c": (0, f"{mod._SHELL_MARKER}deadbeef:7\n", f"{mod._SHELL_MARKER}deadbeef\n"),
        }
        fake = FakeClient(lambda cmd: (0, "", "") if cmd == "true" else replies[cmd],
                          banner=b"Welcome to the cluster\n", chunk=7)
        c = _client_with(fake)
        self.assertEqual(c.run_command("a"), (3, "no newline at end", "warn: x"))
        self.assertEqual(c.run_command("b"), (0, "line1\nline2\n", ""))
        self.assertEqual(c.run_command("c"), replies["c"])
        self.assertEqual(len(fake.channels), 1, "one shell for every command")
        self.assertEqual(fake.channels[0].commands, ["true", "a", "b", "c"], "a probe, then the commands")
        self.assertEqual(fake.exec_calls, [], "no per-command exec channel")
        self.assertIn("while IFS= read -r", fake.channels[0].exec_line)
        self.assertIn("</dev/null", fake.channels[0].exec_line, "commands must not read the protocol stream")

    def test_timeout_closes_the_shell_and_the_next_command_gets_a_new_one(self):
        fake = FakeClient(lambda cmd: None if cmd == "hang" else _default_handler(cmd))
        c = _client_with(fake)
        with self.assertRaises(TimeoutError):
            c.run_command("hang", timeout=0.05)
        self.assertTrue(fake.channels[0].closed)
        self.assertIsNone(c._shell)
        self.assertEqual(c.run_command("next"), (0, "ran:next", ""))
        self.assertEqual(len(fake.channels), 2)
        self.assertEqual(fake.exec_calls, [], "a command that may have run is never replayed")

    def test_shell_dying_mid_command_raises_and_is_not_replayed(self):
        fake = FakeClient()

        def handler(cmd):
            if cmd == "die":
                fake.channels[-1].exited = True
                return None
            return _default_handler(cmd)

        fake.handler = handler
        c = _client_with(fake)
        with self.assertRaises(ConnectionError):
            c.run_command("die", timeout=5)
        self.assertEqual(fake.exec_calls, [])
        self.assertEqual(c.run_command("again"), (0, "ran:again", ""))

    def test_a_shell_that_cannot_start_falls_back_to_exec_for_that_session(self):
        fake = FakeClient()
        fake.open_error = OSError("administratively prohibited")
        c = _client_with(fake)
        self.assertEqual(c.run_command("x"), (0, "exec-out", ""))
        self.assertEqual(c.run_command("y"), (0, "exec-out", ""))
        self.assertEqual(fake.exec_calls, ["x", "y"])
        self.assertEqual(fake.transport.open_session.call_count, 1, "not retried on the same session")

    def test_a_shell_whose_probe_fails_falls_back(self):
        # e.g. a login shell that cannot run the loop: the probe never answers.
        fake = FakeClient(lambda cmd: None)
        c = _client_with(fake)
        with patch.object(mod, "SSH_SHELL_START_TIMEOUT_S", 0.05):
            self.assertEqual(c.run_command("x"), (0, "exec-out", ""))
        self.assertTrue(fake.channels[0].closed)

    def test_a_closed_shell_is_replaced_before_sending(self):
        fake = FakeClient()
        c = _client_with(fake)
        c.run_command("one")
        fake.channels[0].closed = True  # dropped while idle
        self.assertEqual(c.run_command("two"), (0, "ran:two", ""))
        self.assertEqual(len(fake.channels), 2)
        self.assertEqual(fake.exec_calls, [])

    def test_send_failure_falls_back_to_exec(self):
        fake = FakeClient()
        c = _client_with(fake)
        c.run_command("one")
        fake.channels[0].sendall = MagicMock(side_effect=OSError("broken pipe"))
        self.assertEqual(c.run_command("two"), (0, "exec-out", ""))
        self.assertEqual(fake.exec_calls, ["two"])
        self.assertIsNone(c._shell)

    def test_reconnect_restarts_the_shell(self):
        clients = []

        class FakeParamiko:
            RSAKey = Ed25519Key = ECDSAKey = MagicMock()
            AutoAddPolicy = MagicMock()

            def SSHClient(self):  # noqa: N802 - mirrors paramiko
                fake = FakeClient()
                fake.connect = MagicMock()
                fake.set_missing_host_key_policy = MagicMock()
                clients.append(fake)
                return fake

        with patch.object(mod, "paramiko", FakeParamiko()), patch.object(mod, "PARAMIKO_AVAILABLE", True):
            c = ClusterSSHClient()
            c.connect(host="hpc", username="u", key_data="-----KEY-----")
            first_shell = c._shell
            self.assertIs(first_shell.client, clients[0])
            clients[0].transport.is_active.return_value = False  # the session drops
            self.assertEqual(c.run_command("echo"), (0, "ran:echo", ""))
        self.assertEqual(len(clients), 2)
        self.assertTrue(clients[0].channels[0].closed, "the old shell is closed")
        self.assertIs(c._shell.client, clients[1], "the new session has its own shell")

    def test_download_directory_keeps_its_own_exec_channel(self):
        fake = FakeClient()
        c = _client_with(fake)
        with patch.object(ClusterSSHClient, "is_connected", new_callable=PropertyMock, return_value=True), \
                patch.object(c, "_remote_dir_size", return_value=0), tempfile.TemporaryDirectory() as tmp:
            try:
                c.download_directory("/repo/cases/c1", Path(tmp) / "dst")
            except Exception:  # noqa: S110 - the fake stream is no tar; only the channel matters here
                pass
        self.assertTrue(any("tar -C" in cmd for cmd in fake.exec_calls))


@unittest.skipUnless(_HAS_BASH, "Requires Linux bash")
class ShellSnippetsInBashTest(unittest.TestCase):
    def test_shell_loop_frames_commands(self):
        proc = subprocess.Popen(["bash", "-c", mod._SHELL_LOOP], stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        script = "cd /; echo out; echo err >&2; printf tail; exit 4"
        line = "tok1 " + base64.b64encode(script.encode()).decode() + "\n"
        line += "tok2 " + base64.b64encode(b"pwd; cat; echo done").decode() + "\n"
        out, err = proc.communicate(line.encode(), timeout=20)
        m = mod._SHELL_MARKER
        self.assertEqual(out.decode(), f"out\ntail{m}tok1:4\n{os.getcwd()}\ndone\n{m}tok2:0\n")
        self.assertEqual(err.decode(), f"err\n{m}tok1\n{m}tok2\n")

    def test_since_segment_reads_new_bytes_and_whole_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "grow.dat").write_bytes(b"0123456789" * 3)
            Path(tmp, "shrunk.dat").write_bytes(b"short\n")
            Path(tmp, "new.dat").write_bytes(b"a\nb\nc\n")
            known = {"grow.dat": (20, 15), "shrunk.dat": (100, 90)}
            cmd = _since_segment("*.dat", None, known) + "; " + _since_segment("new.dat", 2, {})
            out = subprocess.run(["bash", "-c", cmd], cwd=tmp, capture_output=True, check=True).stdout
        files = _parse_marked_bundle(out.decode())
        self.assertEqual(files[f"grow.dat{SINCE_SUFFIX}30:15:0"], "567890123456789")
        self.assertEqual(files[f"shrunk.dat{SINCE_SUFFIX}6:0:0"], "short\n")
        self.assertEqual(files[f"new.dat{SINCE_SUFFIX}6:0:0"], "a\nb\nc\n")
        self.assertEqual(files[f"new.dat{SINCE_SUFFIX}6:0:2"], "b\nc\n")


class SinceSegmentTest(unittest.TestCase):
    def test_known_offsets_are_quoted_and_sizes_bound_the_read(self):
        seg = _since_segment("cases/c/log.simpleFoam", 20000, {"cases/c/log.simpleFoam": (5000, 3976),
                                                               "cases/c/it's.dat": (9, 0)})
        self.assertIn("in cases/c/log.simpleFoam) c=5000; o=3976;; esac", seg)
        self.assertNotIn("it'", seg, "a zero offset is not sent")
        self.assertIn('tail -c +$((o + 1)) "$f" | head -c $((s - o))', seg)
        self.assertIn('head -c "$s" "$f" | tail -n 20000', seg)
        self.assertIn('if [ "$s" -lt "$c" ]; then o=0; fi', seg)


class FakeRemoteFiles:
    """Stands in for ``read_remote_bundle`` over an in-memory cluster, mode "since" included."""

    def __init__(self, files):
        self.files = dict(files)  # path -> bytes
        self.calls = []
        self.wire = 0

    def __call__(self, specs, report=None, timeout=10.0):
        import fnmatch
        import shlex

        self.calls.append(specs)
        stream = []
        for spec in specs:
            pattern, lines = spec[0], spec[1]
            mode = spec[2] if len(spec) > 2 else None
            known = spec[3] if len(spec) > 3 else {}
            unquoted = shlex.split(pattern)[0]
            for path in sorted(p for p in self.files if fnmatch.fnmatchcase(p, unquoted)):
                data = self.files[path]
                if mode != "since":
                    stream.append(f"{FILE_BEGIN}{path}\n{data.decode()}\n{FILE_END}\n")
                    continue
                size = len(data)
                c, o = known.get(path, (0, 0))
                if size < c:
                    o = 0
                if o:
                    body = data[o:size]
                else:
                    body = data
                    if lines:
                        body = b"".join(body.splitlines(keepends=True)[-lines:])
                stream.append(f"{FILE_BEGIN}{path}{SINCE_SUFFIX}{size}:{o}:{lines or 0}\n{body.decode()}\n{FILE_END}\n")
        text = "".join(stream)
        self.wire += len(text)
        if report is not None:
            report.clear()
            report.update({"ok": True})
        return _parse_marked_bundle(text)


def _rows(start, stop):
    return "".join(f"{i}\t({i}.5 -{i}.25 3.125)\t(0 0 0)\t(0 0 0)\n" for i in range(start, stop)).encode()


FORCE = "cases/rc/postProcessing/forces/0/force.dat"
LOG = "cases/rc/log.simpleFoam"


class IncrementalTelemetryTest(unittest.TestCase):
    def setUp(self):
        svc.clear_remote_telemetry_cache()
        self.addCleanup(svc.clear_remote_telemetry_cache)
        self.remote = FakeRemoteFiles({
            FORCE: b"# Time\ttotal\tpressure\tviscous\n" + _rows(1, 400),
            LOG: b"".join(f"Time = {i}\nsmoothSolver: Ux r = 1e-3\n".encode() for i in range(1, 300)),
            "cases/rc/case_config.json": b'{"x": 1}',
        })
        for p in (patch.object(ClusterSSHClient, "is_connected", new_callable=PropertyMock, return_value=True),
                  patch.object(svc.ssh_client, "read_remote_bundle", side_effect=self.remote)):
            p.start()
            self.addCleanup(p.stop)

    def poll(self):
        for entry in svc._remote_telemetry_entries.values():
            entry.fetched_at = 0.0
        return asyncio.run(svc._read_remote_telemetry("rc"))

    def assert_whole(self, bundle):
        self.assertEqual(bundle[FORCE], self.remote.files[FORCE].decode())
        self.assertEqual(bundle["cases/rc/case_config.json"], '{"x": 1}')

    def test_append_fetches_only_new_bytes(self):
        self.assert_whole(self.poll())
        first = self.remote.wire
        self.remote.files[FORCE] += _rows(400, 403)
        self.remote.wire = 0
        bundle = self.poll()
        self.assert_whole(bundle)
        self.assertLess(self.remote.wire, first / 4)
        self.assertEqual(len(self.remote.calls), 2, "one command per poll")
        since = [s for s in self.remote.calls[-1] if len(s) > 3 and s[2] == "since"]
        self.assertTrue(since and all(FORCE in s[3] for s in since))
        # A poll with nothing new still returns the whole files.
        self.assert_whole(self.poll())

    def test_shrunk_file_is_read_whole(self):
        self.poll()
        self.remote.files[FORCE] = b"# Time\n" + _rows(1, 5)  # a new run rewrote it
        self.assert_whole(self.poll())

    def test_replaced_file_of_larger_size_is_read_whole(self):
        self.poll()
        # Same length so far but different bytes near the end, then grown: the overlap fails.
        old = self.remote.files[FORCE]
        self.remote.files[FORCE] = old[:-20] + b"X" * 20 + _rows(400, 402)
        bundle = self.poll()
        self.assert_whole(bundle)
        self.assertEqual(len(self.remote.calls), 3, "a mismatched overlap costs one more read")
        self.assertEqual(self.remote.calls[-1][0][2:], ("since", {}))
        # And the file is incremental again afterwards.
        self.remote.files[FORCE] += _rows(402, 404)
        self.assert_whole(self.poll())
        self.assertEqual(len(self.remote.calls), 4)

    def test_new_file_and_vanished_file(self):
        self.poll()
        new = "cases/rc/postProcessing/forces/500/force.dat"
        self.remote.files[new] = b"# Time\n" + _rows(500, 510)
        bundle = self.poll()
        self.assertEqual(bundle[new], self.remote.files[new].decode())
        self.assert_whole(bundle)
        del self.remote.files[FORCE]
        bundle = self.poll()
        self.assertNotIn(FORCE, bundle)
        entry = svc._remote_entry(svc._remote_telemetry_key("rc"))
        self.assertNotIn(FORCE, entry.files)

    def test_log_keeps_the_20000_line_cap(self):
        self.remote.files[LOG] = b"".join(f"line {i}\n".encode() for i in range(25000))
        bundle = self.poll()
        self.assertEqual(bundle[LOG].count("\n"), 20000)
        self.remote.files[LOG] += b"line 25000\nline 25001\n"
        bundle = self.poll()
        lines = bundle[LOG].splitlines()
        self.assertEqual(len(lines), 20000)
        self.assertEqual((lines[0], lines[-1]), ("line 5002", "line 25001"))

    def test_crlf_file_is_not_read_incrementally(self):
        self.remote.files[FORCE] = b"# Time\r\n" + _rows(1, 200).replace(b"\n", b"\r\n")
        self.poll()
        entry = svc._remote_entry(svc._remote_telemetry_key("rc"))
        self.assertFalse(entry.files[FORCE].exact)
        self.assertNotIn(FORCE, svc._since_offsets(entry.files))

    def test_failed_read_keeps_what_is_held(self):
        self.poll()
        entry = svc._remote_entry(svc._remote_telemetry_key("rc"))
        held = dict(entry.files)
        with patch.object(svc.ssh_client, "read_remote_bundle", return_value={}):
            self.assertEqual(self.poll(), {})
        self.assertEqual(entry.files, held)
        self.remote.files[FORCE] += _rows(400, 401)
        self.assert_whole(self.poll())


class SlowConnectionTest(unittest.TestCase):
    """Regression: a slow or lost connection was shown as a case without data, or a "not usable" one."""

    def setUp(self):
        from rapidfoam.web.routers import telemetry as router

        self.router = router
        svc.clear_remote_telemetry_cache()
        self.addCleanup(svc.clear_remote_telemetry_cache)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.connected = True
        self.delay = 0.0
        self.failure = ""
        self.remote = FakeRemoteFiles({FORCE: b"# Time\ttotal\tpressure\tviscous\n" + _rows(1, 400)})
        for p in (patch.object(ClusterSSHClient, "is_connected", new_callable=PropertyMock,
                               side_effect=lambda: self.connected),
                  patch.object(svc.ssh_client, "read_remote_bundle", side_effect=self.read),
                  patch.object(svc, "_REMOTE_BUNDLE_TIMEOUT", 0.2),
                  patch.object(router, "PROJECT_ROOT", self.root)):
            p.start()
            self.addCleanup(p.stop)

    def read(self, specs, report=None, timeout=None):
        time.sleep(self.delay)
        if self.failure:
            report.update({"ok": False, "reason": self.failure})
            return {}
        return self.remote(specs, report=report)

    def expire(self):
        svc._remote_entry(svc._remote_telemetry_key("rc")).fetched_at = 0.0

    def test_slow_first_read_finishes_in_the_background(self):
        self.delay = 0.6

        async def go():
            first = await self.router.api_telemetry_forces("rc")
            trust = await self.router.api_telemetry_trust("rc")
            await asyncio.sleep(0.8)
            return first, trust, await self.router.api_telemetry_forces("rc")

        first, trust, later = asyncio.run(go())
        self.assertFalse(first["has_data"])
        self.assertTrue(first["remote_status"]["transient"])
        self.assertIn("slow", first["message"])
        self.assertNotIn("path", first["message"])
        self.assertEqual((trust["verdict"], trust["usable"]), ("unavailable", None))
        self.assertTrue(later["has_data"])
        self.assertTrue(later["remote_status"]["ok"])
        self.assertEqual(len(self.remote.calls), 1, "the slow read must not be started again")

    def test_failed_read_serves_the_last_good_data(self):
        before = asyncio.run(self.router.api_telemetry_forces("rc"))
        self.assertTrue(before["has_data"])
        good_trust = asyncio.run(self.router.api_telemetry_trust("rc"))
        self.failure = "timed out after 60s"
        self.expire()
        after = asyncio.run(self.router.api_telemetry_forces("rc"))
        self.assertEqual(after["drag_avg"], before["drag_avg"])
        self.assertTrue(after["remote_status"]["transient"] and after["remote_status"]["held"])
        self.assertEqual(asyncio.run(self.router.api_telemetry_trust("rc"))["verdict"], good_trust["verdict"])
        self.failure = ""
        self.expire()
        self.assertTrue(asyncio.run(self.router.api_telemetry_forces("rc"))["remote_status"]["ok"])

    def test_a_case_missing_on_the_cluster_is_still_reported_as_that(self):
        self.failure = "no matching files"
        res = asyncio.run(self.router.api_telemetry_forces("rc"))
        self.assertNotIn("transient", res["remote_status"])
        self.assertIn("no matching files", res["message"])

    def test_submitted_case_while_disconnected_gets_no_verdict(self):
        case = self.root / "cases" / "rc"
        case.mkdir(parents=True)
        self.connected = False
        self.assertEqual(asyncio.run(self.router.api_telemetry_forces("rc"))["remote_status"], {})
        svc.record_cluster_submission(case, {"success": True, "job_id": "1"})
        res = asyncio.run(self.router.api_telemetry_forces("rc"))
        self.assertIn("Not connected", res["message"])
        self.assertEqual(asyncio.run(self.router.api_telemetry_trust("rc"))["verdict"], "unavailable")

    def test_cluster_only_case_opened_after_the_connection_dropped_gets_no_verdict(self):
        self.connected = False
        with patch.object(svc.ssh_client, "host", ""):  # never connected: a plain local case
            self.assertEqual(asyncio.run(self.router.api_telemetry_forces("rc"))["remote_status"], {})
        with patch.object(svc.ssh_client, "host", "cluster"):
            self.assertIn("Not connected", asyncio.run(self.router.api_telemetry_forces("rc"))["message"])
            self.assertEqual(asyncio.run(self.router.api_telemetry_trust("rc"))["verdict"], "unavailable")


class TailLinesTest(unittest.TestCase):
    def test_matches_tail_n(self):
        self.assertEqual(svc._tail_lines("a\nb\nc\n", 2), "b\nc\n")
        self.assertEqual(svc._tail_lines("a\nb\nc", 2), "b\nc")
        self.assertEqual(svc._tail_lines("a\nb\n", 5), "a\nb\n")
        self.assertEqual(svc._tail_lines("", 3), "")


if __name__ == "__main__":
    unittest.main()
