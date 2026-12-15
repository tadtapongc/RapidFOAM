"""Regression: an idle Web Studio cluster session must not stay dropped.

The SSH session had no keepalive, so NAT/firewalls/the server dropped it after idle time,
and every call then failed with "Not connected" until the user reconnected by hand. Now the
transport sends keepalives and a key-based login is restored once, transparently; a password
login is never replayed (the password is not kept).
"""

from __future__ import annotations

import asyncio
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from rapidfoam.web import ssh_client as mod  # noqa: E402
from rapidfoam.web.ssh_client import ClusterSSHClient  # noqa: E402


class _FakeParamiko:
    """Stands in for the paramiko module: every SSHClient() is a fresh mock with a live transport."""

    def __init__(self, fail_connect=False):
        self.clients = []
        self.fail_connect = fail_connect
        self.RSAKey = MagicMock()
        self.Ed25519Key = MagicMock()
        self.ECDSAKey = MagicMock()
        self.AutoAddPolicy = MagicMock()

    def SSHClient(self):  # noqa: N802 - mirrors paramiko's name
        client = MagicMock()
        transport = MagicMock()
        transport.is_active.return_value = True
        client.get_transport.return_value = transport
        if self.fail_connect:
            client.connect.side_effect = OSError("network unreachable")
        self.clients.append(client)
        return client


class SSHReconnectTest(unittest.TestCase):
    def setUp(self):
        self.fake = _FakeParamiko()
        patches = [
            patch.object(mod, "paramiko", self.fake),
            patch.object(mod, "PARAMIKO_AVAILABLE", True),
            # connect() ends with an environment check over SSH; not under test here.
            patch.object(ClusterSSHClient, "test_connection", return_value={"connected": True}),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.c = ClusterSSHClient()

    def _drop(self):
        """The idle session dies: the transport is no longer active."""
        self.fake.clients[-1].get_transport.return_value.is_active.return_value = False

    def test_keepalive_is_set_after_connect(self):
        self.c.connect(host="hpc", username="u", key_data="-----KEY-----")
        transport = self.fake.clients[-1].get_transport.return_value
        transport.set_keepalive.assert_called_once_with(mod.SSH_KEEPALIVE_INTERVAL_S)
        self.assertEqual(mod.SSH_KEEPALIVE_INTERVAL_S, 30)

    def test_dropped_key_session_reconnects_before_a_command(self):
        self.c.connect(host="hpc", username="u", key_path="~/.ssh/id_ed25519", port=2222,
                       remote_repo_path="/repo")
        self.assertTrue(self.c.can_auto_reconnect)
        self._drop()
        self.assertFalse(self.c.is_connected)

        sftp = self.c.get_sftp()  # a command after the drop

        self.assertEqual(len(self.fake.clients), 2, "one transparent reconnect")
        new = self.fake.clients[-1]
        self.assertIs(sftp, new.open_sftp.return_value)
        kwargs = new.connect.call_args.kwargs
        self.assertEqual((kwargs["hostname"], kwargs["port"], kwargs["username"]), ("hpc", 2222, "u"))
        self.assertNotIn("password", kwargs)
        new.get_transport.return_value.set_keepalive.assert_called_once_with(mod.SSH_KEEPALIVE_INTERVAL_S)
        self.assertEqual(self.c.remote_repo_path, "/repo")
        self.assertTrue(self.c.is_connected)

    def test_run_command_reconnects_with_key(self):
        self.c.connect(host="hpc", username="u", key_data="-----KEY-----")
        self._drop()
        new_client = {}

        def exec_command(cmd, timeout=None):
            stdout = MagicMock()
            stdout.read.return_value = b"ok"
            stdout.channel.recv_exit_status.return_value = 0
            stderr = MagicMock()
            stderr.read.return_value = b""
            return None, stdout, stderr

        real_factory = self.fake.SSHClient

        def factory():
            client = real_factory()
            client.exec_command.side_effect = exec_command
            new_client["c"] = client
            return client

        with patch.object(self.fake, "SSHClient", factory):
            code, out, _ = self.c.run_command("echo ok")
        self.assertEqual((code, out), (0, "ok"))
        self.assertIn("c", new_client)

    def test_no_auto_reconnect_after_a_password_login(self):
        self.c.connect(host="hpc", username="u", password="secret")
        self.assertFalse(self.c.can_auto_reconnect)
        self.assertIsNone(self.c._reconnect_params, "nothing from a password login is kept")
        self._drop()

        self.assertFalse(self.c.ensure_connected())
        with self.assertRaisesRegex(ConnectionError, "Not connected"):
            self.c.run_command("echo hi")
        self.assertEqual(len(self.fake.clients), 1, "no reconnect attempt")

    def test_key_with_passphrase_is_not_replayed(self):
        self.c.connect(host="hpc", username="u", key_data="-----KEY-----", password="passphrase")
        self.assertFalse(self.c.can_auto_reconnect)

    def test_disconnect_on_purpose_is_not_undone(self):
        self.c.connect(host="hpc", username="u", key_data="-----KEY-----")
        self.c.disconnect()
        self.assertFalse(self.c.ensure_connected())
        self.assertEqual(len(self.fake.clients), 1)

    def test_failed_reconnect_backs_off(self):
        self.c.connect(host="hpc", username="u", key_data="-----KEY-----")
        self._drop()
        self.fake.fail_connect = True
        self.assertFalse(self.c.ensure_connected())
        self.assertFalse(self.c.ensure_connected())
        self.assertEqual(len(self.fake.clients), 2, "second call within the backoff does not retry")
        self.assertTrue(self.c.can_auto_reconnect, "a network failure keeps the key login for later")

    def test_status_route_reconnects_and_reports_it(self):
        from rapidfoam.web.routers import cluster

        with patch.object(cluster.ssh_client, "ensure_connected", return_value=False) as ensure:
            res = asyncio.run(cluster.api_cluster_status())
        ensure.assert_called_once_with()
        self.assertFalse(res["connected"])
        self.assertIn("auto_reconnect", res)


if __name__ == "__main__":
    unittest.main()
