"""SSH and SFTP client manager for interacting with remote HPC clusters."""

from __future__ import annotations

import base64
import functools
import importlib.util
import io
import json
import logging
import os
import re
import shlex
import shutil
import sys
import tarfile
import tempfile
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Optional

log = logging.getLogger(__name__)

try:
    import paramiko
    PARAMIKO_AVAILABLE = True
    PARAMIKO_IMPORT_ERROR: Optional[str] = None
except ImportError as _exc:
    PARAMIKO_AVAILABLE = False
    PARAMIKO_IMPORT_ERROR = str(_exc)
    paramiko = None  # type: ignore


def _runtime_script_path(name: str) -> Path:
    """Path of a standalone ``rapidfoam.runtime`` script, found without importing it.

    Importing a runtime script would run its top-level code in the web server.
    """
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        bundled = Path(meipass) / "rapidfoam" / "runtime" / f"{name}.py"
        if bundled.is_file():
            return bundled
    spec = importlib.util.find_spec(f"rapidfoam.runtime.{name}")
    if spec is not None and spec.origin and Path(spec.origin).is_file():
        return Path(spec.origin)
    direct = Path(__file__).resolve().parents[1] / "runtime" / f"{name}.py"
    if direct.is_file():
        return direct
    raise FileNotFoundError(f"rapidfoam.runtime.{name} not found")


def _synchronized(method):
    """Serialize access to the shared Paramiko session.

    Paramiko's SSHClient/SFTPClient are not thread-safe, but the FastAPI
    server dispatches cluster calls through the default thread pool.
    """

    @functools.wraps(method)
    def wrapper(self, *args, **kwargs):
        with self._lock:
            return method(self, *args, **kwargs)

    return wrapper


# Delimiters used by read_remote_bundle to frame each file in one SSH stream.
FILE_BEGIN = "__RAPIDFOAM_FILE_BEGIN__"
FILE_END = "__RAPIDFOAM_FILE_END__"
# Key suffix for mode "refinement_cap" entries, so they never collide with a tail of the same file.
REFINEMENT_CAP_SUFFIX = "::refinement_cap"
# SSH keepalive interval (s): an idle session otherwise gets dropped by NAT, firewalls or the server.
SSH_KEEPALIVE_INTERVAL_S = 30
# After a failed automatic reconnect, wait this long (s) before trying again, so a dead
# network does not hold the shared session lock for a connect timeout on every call.
SSH_RECONNECT_BACKOFF_S = 30.0
# The line snappyHexMesh prints when refinement stops at maxGlobalCells (fixed text, grep -F).
_REFINEMENT_CAP_LINE = "No cells marked for refinement since reached limit"
# Key suffix for mode "since" entries: "<path>::since:<size>:<offset>" (see read_remote_bundle).
SINCE_SUFFIX = "::since:"

# Persistent shell. Every exec channel makes sshd start a new login shell, and on the cluster
# that shell sources ~/.bashrc (OpenFOAM's etc/bashrc plus a `module load`): ~0.9 s of the
# ~1.2 s every command cost. Short commands therefore go through one long-lived channel that
# runs the loop below in the login shell, so ~/.bashrc is sourced once per session. Each
# command arrives as one line "<token> <base64 script>"; it runs in a subshell (cwd and
# variables start fresh every time, `exit` ends only the subshell) with stdin from /dev/null,
# so it can never read the protocol stream. Its end is framed by "<marker><token>:<status>"
# on stdout and "<marker><token>" on stderr; the token is random per command.
_SHELL_MARKER = "__RAPIDFOAM_CMD_END__"
_SHELL_LOOP = (
    "while IFS= read -r __rf_line; do "
    "__rf_tok=${__rf_line%% *}; "
    '( eval "$(printf %s "${__rf_line#* }" | base64 -d)" ) </dev/null; '
    "__rf_rc=$?; "
    f'printf "{_SHELL_MARKER}%s:%s\\n" "$__rf_tok" "$__rf_rc"; '
    f'printf "{_SHELL_MARKER}%s\\n" "$__rf_tok" >&2; '
    "done"
)
# Budget (s) for starting the persistent shell (login shell + ~/.bashrc + one probe command).
SSH_SHELL_START_TIMEOUT_S = 30.0
# Idle wait (s) between checks of the shell channel while a command runs.
_SHELL_POLL_S = 0.002


class _ShellUnavailable(Exception):
    """The persistent shell could not take the command; it was not started, so exec it instead."""


class _PersistentShell:
    """One long-lived exec channel running ``_SHELL_LOOP`` (caller holds the session lock)."""

    def __init__(self, client: Any, start_timeout: float = SSH_SHELL_START_TIMEOUT_S) -> None:
        self.client = client
        self.channel = client.get_transport().open_session()
        try:
            self.channel.exec_command(_SHELL_LOOP)
            # The first command also waits out ~/.bashrc; whatever it printed is discarded.
            code, _out, _err = self.run("true", start_timeout)
        except Exception:
            self.close()
            raise
        if code != 0:
            self.close()
            raise RuntimeError(f"persistent shell probe exited {code}")

    @property
    def alive(self) -> bool:
        channel = self.channel
        return not (channel.closed or channel.exit_status_ready())

    def close(self) -> None:
        try:
            self.channel.close()
        except Exception:
            pass

    def run(self, command: str, timeout: Optional[float]) -> tuple[int, str, str]:
        """Run one command; ``_ShellUnavailable`` if it could not be sent (so it never ran)."""
        channel = self.channel
        token = uuid.uuid4().hex
        line = f"{token} {base64.b64encode(command.encode('utf-8')).decode('ascii')}\n"
        if not self.alive:
            raise _ShellUnavailable("shell channel is closed")
        try:
            channel.sendall(line.encode("ascii"))
        except Exception as exc:
            raise _ShellUnavailable(f"could not send to the shell: {exc}") from exc

        deadline = (time.monotonic() + timeout) if timeout else None
        out_end = f"{_SHELL_MARKER}{token}:".encode("ascii")
        err_end = f"{_SHELL_MARKER}{token}\n".encode("ascii")
        out = bytearray()
        err = bytearray()
        out_scan = err_scan = 0
        out_len: Optional[int] = None
        err_len: Optional[int] = None
        exit_code: Optional[int] = None
        while exit_code is None or err_len is None:
            progressed = False
            if channel.recv_ready():
                chunk = channel.recv(1 << 16)
                if chunk:
                    out += chunk
                    progressed = True
            if channel.recv_stderr_ready():
                chunk = channel.recv_stderr(1 << 16)
                if chunk:
                    err += chunk
                    progressed = True
            if exit_code is None:
                index = out.find(out_end, out_scan)
                if index >= 0:
                    newline = out.find(b"\n", index)
                    if newline >= 0:
                        out_len = index
                        try:
                            exit_code = int(out[index + len(out_end):newline])
                        except ValueError:
                            exit_code = -1
                else:
                    out_scan = max(0, len(out) - len(out_end))
            if err_len is None:
                index = err.find(err_end, err_scan)
                if index >= 0:
                    err_len = index
                else:
                    err_scan = max(0, len(err) - len(err_end))
            if progressed:
                continue
            if channel.closed or (channel.exit_status_ready() and not channel.recv_ready()
                                  and not channel.recv_stderr_ready()):
                raise ConnectionError("the remote shell closed while the command ran")
            if deadline is not None and time.monotonic() > deadline:
                raise TimeoutError(f"remote command timed out after {timeout}s")
            time.sleep(_SHELL_POLL_S)
        return (
            exit_code,
            bytes(out[:out_len]).decode("utf-8", errors="replace"),
            bytes(err[:err_len]).decode("utf-8", errors="replace"),
        )


def _parse_marked_bundle(text: str) -> dict[str, str]:
    """Split a ``read_remote_bundle`` stream into ``{path: content}``."""
    files: dict[str, str] = {}
    current: Optional[str] = None
    buffer: list[str] = []
    for line in text.splitlines():
        if line.startswith(FILE_BEGIN):
            current = line[len(FILE_BEGIN):]
            buffer = []
        elif line.startswith(FILE_END):
            if current is not None:
                files[current] = "\n".join(buffer)
            current = None
            buffer = []
        elif current is not None:
            buffer.append(line)
    return files


def _since_segment(pattern: str, tail_lines: Optional[int], known: dict[str, tuple[int, int]]) -> str:
    """Shell loop of one ``read_remote_bundle`` spec in mode ``"since"``."""
    lines = max(1, int(tail_lines)) if tail_lines else 0
    whole = f'head -c "$s" "$f" | tail -n {lines}' if lines else 'head -c "$s" "$f"'
    cases = "".join(
        f"{shlex.quote(path)}) c={int(size)}; o={int(offset)};; "
        for path, (size, offset) in sorted(known.items())
        if int(offset) > 0
    )
    lookup = f'case "$f" in {cases}esac; ' if cases else ""
    return (
        f"for f in {pattern}; do "
        f'if [ -f "$f" ]; then '
        f's=$(wc -c < "$f"); s=$((s + 0)); c=0; o=0; {lookup}'
        # A file smaller than what was read before was rewritten: read it whole.
        f'if [ "$s" -lt "$c" ]; then o=0; fi; '
        f'printf "{FILE_BEGIN}%s{SINCE_SUFFIX}%s:%s:{lines}\\n" "$f" "$s" "$o"; '
        f'if [ "$o" -gt 0 ]; then tail -c +$((o + 1)) "$f" | head -c $((s - o)); else {whole}; fi; '
        f'printf "\\n{FILE_END}\\n"; '
        f"fi; done"
    )


class ClusterSSHClient:
    """Manages an SSH/SFTP session to the OpenFOAM compute cluster."""

    def __init__(self) -> None:
        self._client: Optional[Any] = None
        self._sftp: Optional[Any] = None
        self._lock = threading.RLock()
        self.host: str = ""
        self.port: int = 22
        self.username: str = ""
        self.remote_repo_path: str = ""
        # Parameters of the last successful key-based connect, kept in memory only so a
        # dropped session can come back by itself. Never set after a password login and
        # never written to disk or logged.
        self._reconnect_params: Optional[dict[str, Any]] = None
        self._last_reconnect_failure: float = 0.0
        # The persistent shell short commands run through (None until first used), and the
        # client on which it could not start: that session then runs every command with its
        # own exec channel, as before. A reconnect brings a new client, so it tries again.
        self._shell: Optional[_PersistentShell] = None
        self._shell_refused_by: Optional[Any] = None

    @property
    def is_connected(self) -> bool:
        """Check if active SSH transport exists and is active."""
        # Read the client once: disconnect() may set it to None between two reads.
        client = self._client
        if not client:
            return False
        transport = client.get_transport()
        return transport is not None and transport.is_active()

    @_synchronized
    def connect(
        self,
        host: str,
        username: str,
        password: Optional[str] = None,
        key_path: Optional[str] = None,
        key_data: Optional[str] = None,
        port: int = 22,
        remote_repo_path: str = "",
        timeout: float = 15.0,
    ) -> dict[str, Any]:
        """Connect to the remote cluster via SSH.

        A key-based login (no password or passphrase given) is remembered in memory so
        ``ensure_connected`` can restore a dropped session without asking again.
        """
        # A new login replaces whatever the last one was; a failed one leaves nothing to reuse.
        self._reconnect_params = None
        self._last_reconnect_failure = 0.0
        result = self._open(
            host=host,
            username=username,
            password=password,
            key_path=key_path,
            key_data=key_data,
            port=port,
            remote_repo_path=remote_repo_path,
            timeout=timeout,
        )
        if not password:
            self._reconnect_params = {
                "host": host,
                "username": username,
                "key_path": key_path,
                "key_data": key_data,
                "port": port,
                "remote_repo_path": remote_repo_path,
                "timeout": timeout,
            }
        return result

    @property
    def can_auto_reconnect(self) -> bool:
        """True when a dropped session would be restored by ``ensure_connected`` (last login used a key)."""
        return self._reconnect_params is not None

    @_synchronized
    def ensure_connected(self) -> bool:
        """True if the session is up, reconnecting once with the remembered key if it dropped.

        Only a key-based login is restored: after a password login this returns False so the
        user enters it again. A failed attempt is not retried for ``SSH_RECONNECT_BACKOFF_S``.
        """
        if self.is_connected:
            return True
        params = self._reconnect_params
        if not params:
            return False
        if time.time() - self._last_reconnect_failure < SSH_RECONNECT_BACKOFF_S:
            return False
        log.info("SSH session to %s@%s dropped; reconnecting with the saved key", params["username"], params["host"])
        try:
            self._open(**params)
        except Exception as exc:
            self._last_reconnect_failure = time.time()
            log.warning("SSH auto-reconnect to %s@%s failed: %s", params["username"], params["host"], exc)
            return False
        self._last_reconnect_failure = 0.0
        return self.is_connected

    def _open(
        self,
        host: str,
        username: str,
        password: Optional[str] = None,
        key_path: Optional[str] = None,
        key_data: Optional[str] = None,
        port: int = 22,
        remote_repo_path: str = "",
        timeout: float = 15.0,
    ) -> dict[str, Any]:
        """Open a new session (caller holds the lock); keeps ``_reconnect_params`` untouched."""
        if not PARAMIKO_AVAILABLE:
            raise RuntimeError(
                "Paramiko is not installed. Please install it using: pip install paramiko"
            )

        self._close()

        client = paramiko.SSHClient()
        client.set_missing_host_key_policy(paramiko.AutoAddPolicy())

        pkey = None
        if key_data:
            pkey_file = io.StringIO(key_data.strip())
            for key_cls in (paramiko.RSAKey, paramiko.Ed25519Key, paramiko.ECDSAKey):
                try:
                    pkey_file.seek(0)
                    pkey = key_cls.from_private_key(pkey_file, password=password)
                    break
                except Exception:
                    continue
        elif key_path:
            expanded = os.path.expanduser(key_path)
            if os.path.isfile(expanded):
                for key_cls in (paramiko.RSAKey, paramiko.Ed25519Key, paramiko.ECDSAKey):
                    try:
                        pkey = key_cls.from_private_key_file(expanded, password=password)
                        break
                    except Exception:
                        continue

        connect_kwargs: dict[str, Any] = {
            "hostname": host,
            "port": port,
            "username": username,
            "timeout": timeout,
            "banner_timeout": timeout,
        }
        if pkey is not None:
            connect_kwargs["pkey"] = pkey
        elif password:
            connect_kwargs["password"] = password
        else:
            # Fall back to default user SSH keys
            connect_kwargs["look_for_keys"] = True

        try:
            client.connect(**connect_kwargs)
        except Exception as exc:
            log.error("SSH connection failed to %s@%s: %s", username, host, exc)
            raise ConnectionError(f"Failed to connect to {username}@{host}: {exc}") from exc

        transport = client.get_transport()
        if transport is not None:
            transport.set_keepalive(SSH_KEEPALIVE_INTERVAL_S)
        self._client = client
        self.host = host
        self.port = port
        self.username = username
        self.remote_repo_path = remote_repo_path or f"/work/home/{username}/Rapidamente/cfd/RapidFOAM"

        return self.test_connection()

    @_synchronized
    def disconnect(self) -> None:
        """Close SFTP and SSH connections; a session closed on purpose is not restored."""
        self._reconnect_params = None
        self._close()

    def _close(self) -> None:
        """Close the shell, SFTP and SSH handles (caller holds the lock)."""
        self._close_shell()
        self._shell_refused_by = None
        if self._sftp:
            try:
                self._sftp.close()
            except Exception:
                pass
            self._sftp = None

        if self._client:
            try:
                self._client.close()
            except Exception:
                pass
            self._client = None

    @_synchronized
    def get_sftp(self) -> Any:
        """Get or create SFTP client."""
        if not self.ensure_connected():
            raise ConnectionError("Not connected to cluster SSH server.")
        if self._sftp is None:
            self._sftp = self._client.open_sftp()
        return self._sftp

    @_synchronized
    def run_command(self, command: str, timeout: Optional[float] = 60.0) -> tuple[int, str, str]:
        """Execute a command on the remote cluster; returns ``(exit_code, stdout, stderr)``.

        Runs through the session's persistent shell (``~/.bashrc`` sourced once, not per
        command), in a subshell started from the home directory with stdin at EOF. If the
        shell cannot start, or cannot take the command, the command gets its own exec
        channel instead. A timeout (``TimeoutError``) or a shell that dies while the command
        runs (``ConnectionError``) closes the shell; it is never replayed, because it may
        have run, and the next command starts a fresh shell.
        """
        if not self.ensure_connected():
            raise ConnectionError("Not connected to cluster SSH server.")
        shell = self._get_shell()
        if shell is not None:
            try:
                return shell.run(command, timeout)
            except _ShellUnavailable as exc:
                log.info("persistent shell unavailable (%s); running the command on its own channel", exc)
                self._close_shell()
            except Exception:
                self._close_shell()
                raise
        return self._exec_command(command, timeout)

    def _get_shell(self) -> Optional[_PersistentShell]:
        """The live persistent shell of the current client, started if needed (caller holds the lock)."""
        client = self._client
        shell = self._shell
        if shell is not None and shell.client is client and shell.alive:
            return shell
        self._close_shell()
        if client is None or self._shell_refused_by is client:
            return None
        try:
            self._shell = _PersistentShell(client, SSH_SHELL_START_TIMEOUT_S)
        except Exception as exc:
            log.warning("could not start a persistent remote shell (%s); using one channel per command", exc)
            self._shell_refused_by = client
            return None
        return self._shell

    def _close_shell(self) -> None:
        shell, self._shell = self._shell, None
        if shell is not None:
            shell.close()

    def _exec_command(self, command: str, timeout: Optional[float]) -> tuple[int, str, str]:
        """Run a command on its own exec channel (caller holds the lock).

        Reads stdout/stderr *before* ``recv_exit_status()`` so the SSH channel
        window is drained; calling ``recv_exit_status`` first deadlocks once the
        remote output exceeds the channel window (~2 MiB), and neither the exec
        ``timeout`` nor any read timeout bounds that. A wall-clock deadline also
        caps the total time so a stalled transport cannot hang the shared lock
        forever.
        """
        deadline = (time.time() + timeout) if timeout else None
        _stdin, stdout, stderr = self._client.exec_command(command, timeout=timeout)
        channel = stdout.channel
        if deadline is not None:
            channel.settimeout(max(0.1, deadline - time.time()))
        try:
            out_str = stdout.read().decode("utf-8", errors="replace")
            err_str = stderr.read().decode("utf-8", errors="replace")
            try:
                exit_code = channel.recv_exit_status()
            except Exception:
                exit_code = -1
        except Exception as exc:
            try:
                channel.close()
            except Exception:
                pass
            raise TimeoutError(f"remote command timed out or failed: {exc}") from exc
        return exit_code, out_str, err_str

    @_synchronized
    def test_connection(self) -> dict[str, Any]:
        """Test SSH connection and check environment on cluster."""
        if not self.is_connected:
            return {"connected": False, "error": "Not connected"}

        # Run environment checks with safely quoted paths
        quoted_repo = shlex.quote(self.remote_repo_path)
        cmd = (
            f"echo 'HOSTNAME='$(hostname) && "
            f"which sbatch >/dev/null 2>&1 && echo 'SLURM=available' || echo 'SLURM=missing' && "
            f"which python3 >/dev/null 2>&1 && echo 'PYTHON='$(which python3) || echo 'PYTHON=missing' && "
            f"[ -d {quoted_repo} ] && echo 'REPO=exists' || echo 'REPO=missing'"
        )
        _, out, _ = self.run_command(cmd, timeout=15)
        lines = dict(item.split("=", 1) for item in out.strip().splitlines() if "=" in item)

        repo_exists = lines.get("REPO") == "exists"
        slurm_ok = lines.get("SLURM") == "available"

        return {
            "connected": True,
            "host": self.host,
            "username": self.username,
            "remote_host": lines.get("HOSTNAME", self.host),
            "remote_repo_path": self.remote_repo_path,
            "repo_exists": repo_exists,
            "slurm_available": slurm_ok,
            "remote_python": lines.get("PYTHON", "missing"),
            "raw_test_output": out.strip(),
        }

    @_synchronized
    def ensure_remote_dir(self, remote_dir: str) -> None:
        """Recursively create remote directory if it doesn't exist."""
        sftp = self.get_sftp()
        target = remote_dir.replace("\\", "/")
        # Usually the folder exists already (every upload of a case's files):
        # one stat answers that instead of one round trip per path level.
        try:
            sftp.stat(target)
            return
        except IOError:
            pass
        parts = target.split("/")
        curr = ""
        for part in parts:
            if not part:
                curr = "/"
                continue
            curr = f"{curr}/{part}" if curr != "/" else f"/{part}"
            try:
                sftp.stat(curr)
            except IOError:
                try:
                    sftp.mkdir(curr)
                except IOError:
                    pass

    @_synchronized
    def upload_file(self, local_path: str | Path, remote_path: str) -> None:
        """Upload a local file to remote cluster via SFTP."""
        local_p = Path(local_path)
        if not local_p.is_file():
            raise FileNotFoundError(f"Local file not found: {local_path}")

        remote_dir = os.path.dirname(remote_path.replace("\\", "/"))
        self.ensure_remote_dir(remote_dir)

        sftp = self.get_sftp()
        sftp.put(str(local_p), remote_path.replace("\\", "/"))

    @_synchronized
    def upload_text(self, text_content: str, remote_path: str) -> None:
        """Upload a string content directly as a remote file."""
        remote_dir = os.path.dirname(remote_path.replace("\\", "/"))
        self.ensure_remote_dir(remote_dir)

        sftp = self.get_sftp()
        bio = io.BytesIO(text_content.encode("utf-8"))
        sftp.putfo(bio, remote_path.replace("\\", "/"))

    @_synchronized
    def _remote_dir_size(self, remote_dir: str) -> int:
        """Best-effort apparent size in bytes of a remote directory."""
        quoted = shlex.quote(remote_dir)
        code, out, _ = self.run_command(f"du -sb {quoted} 2>/dev/null", timeout=20)
        if code != 0 or not out.strip():
            code, out, _ = self.run_command(f"du -sk {quoted} 2>/dev/null", timeout=20)
            if code != 0 or not out.strip():
                return 0
            try:
                return int(out.split()[0]) * 1024
            except (ValueError, IndexError):
                return 0
        try:
            return int(out.split()[0])
        except (ValueError, IndexError):
            return 0

    def download_directory(
        self,
        remote_dir: str,
        local_dir: str | Path,
        progress: Any = None,
    ) -> dict[str, Any]:
        """Recursively download a remote directory by streaming a remote tar.

        Runs ``tar -C <dir> -cf - .`` over the SSH exec channel and extracts the
        stream locally. This is much faster than per-file SFTP because it avoids
        the 32 KiB SFTP request/response round trips; it approaches raw SSH
        throughput.

        ``progress``, when provided, is called with a stats snapshot
        (``files``, ``dirs``, ``bytes``, ``total_bytes``) at the start and
        periodically during extraction.

        Deliberately not decorated with ``@_synchronized``: the stream can take
        a long time and must not hold the shared session lock. Only the initial
        ``exec_command`` is briefly locked.
        """
        if not self.ensure_connected():
            raise ConnectionError("Not connected to cluster SSH server.")

        remote_root = remote_dir.rstrip("/")
        local_root = Path(local_dir).resolve()
        local_root.parent.mkdir(parents=True, exist_ok=True)

        # Extract into a sibling staging directory and publish it atomically on
        # success. A disconnect (or any read error) mid-stream then never leaves
        # a partially written case at the destination path.
        staging_root = Path(
            tempfile.mkdtemp(prefix=f".{local_root.name}.download-", dir=local_root.parent)
        )
        resolved_root = staging_root.resolve()

        total_bytes = self._remote_dir_size(remote_root)
        stats = {"files": 0, "dirs": 0, "bytes": 0, "total_bytes": total_bytes}
        if progress is not None:
            progress(dict(stats))

        # gzip level 1 halves a download on the team's link: a 482 MB binary mesh
        # file came over in 10.8 s instead of 21.4 s (199 MB on the wire). The
        # default level 6 is no smaller there but CPU-bound: 43 s, slower than no
        # compression. tar -z runs gzip itself and reports its failure in its own
        # exit status (a `| gzip` pipe would hide it). The level goes through the
        # GZIP variable because the cluster's tar 1.26 cannot pass options via
        # --use-compress-program; `env` keeps it independent of the login shell.
        cmd = f"env GZIP=-1 tar -C {shlex.quote(remote_root)} -czf - ."
        # Capture the client used for this transfer so a concurrent disconnect
        # does not leave us dereferencing a closed/replaced session.
        with self._lock:
            client = self._client
            if client is None:
                raise ConnectionError("Not connected to cluster SSH server.")
            _stdin, stdout, stderr = client.exec_command(cmd)

        exit_code: Optional[int] = None
        err_text = ""
        try:
            with tarfile.open(fileobj=stdout, mode="r|gz") as tar:
                for member in tar:
                    if member.name in (".", "./") or member.islnk():
                        continue
                    target = (resolved_root / member.name).resolve()
                    if not target.is_relative_to(resolved_root):
                        continue  # guard against path traversal
                    if member.isdir():
                        target.mkdir(parents=True, exist_ok=True)
                        stats["dirs"] += 1
                    elif member.isfile():
                        target.parent.mkdir(parents=True, exist_ok=True)
                        src = tar.extractfile(member)
                        if src is None:
                            continue
                        checkpoint = stats["bytes"]
                        with open(target, "wb") as out:
                            while True:
                                chunk = src.read(1024 * 1024)
                                if not chunk:
                                    break
                                out.write(chunk)
                                stats["bytes"] += len(chunk)
                                if progress is not None and stats["bytes"] - checkpoint >= 8 * 1024 * 1024:
                                    checkpoint = stats["bytes"]
                                    progress(dict(stats))
                        stats["files"] += 1
                        if progress is not None:
                            progress(dict(stats))
                    # Symlinks and special files are skipped to avoid loops.
            if progress is not None:
                progress(dict(stats))
            # recv_exit_status must be called after the stream is consumed.
            try:
                exit_code = stdout.channel.recv_exit_status()
            except Exception:
                exit_code = -1
            if exit_code not in (0, None):
                try:
                    err_text = stderr.read().decode("utf-8", errors="replace").strip()
                except Exception:
                    err_text = ""
                raise RuntimeError(err_text or f"remote tar failed (exit {exit_code})")

            # Publish atomically: replace any previous (overwrite-approved) copy.
            if local_root.exists():
                shutil.rmtree(local_root, ignore_errors=True)
            os.replace(staging_root, local_root)
            staging_root = None  # type: ignore[assignment]
            return stats
        finally:
            for stream in (stdout, stderr):
                try:
                    stream.close()
                except Exception:
                    pass
            if staging_root is not None:
                shutil.rmtree(staging_root, ignore_errors=True)

    @_synchronized
    def read_remote_text(self, remote_path: str, max_lines: Optional[int] = None) -> str:
        """Read a remote text file via SFTP or tail command."""
        if max_lines is not None:
            safe_lines = max(1, min(int(max_lines), 2000))
            quoted_path = shlex.quote(remote_path)
            cmd = f"tail -n {safe_lines} {quoted_path}"
            code, out, _ = self.run_command(cmd, timeout=10)
            if code == 0:
                return out
            return ""

        sftp = self.get_sftp()
        try:
            with sftp.open(remote_path.replace("\\", "/"), "r") as f:
                content = f.read().decode("utf-8", errors="replace")
                return content
        except Exception as exc:
            log.warning("Could not read remote file %s: %s", remote_path, exc)
            return ""

    def read_remote_bundle(
        self,
        specs: list[tuple],
        timeout: float = 10.0,
        report: Optional[dict] = None,
    ) -> dict[str, str]:
        """Read many remote files/globs in a *single* SSH command.

        Batching avoids one round-trip per file, which dominates remote
        telemetry latency. Glob patterns are relative to the remote repo path.

        Args:
            specs: list of ``(glob_pattern, tail_lines)`` or
                ``(glob_pattern, tail_lines, mode)``. ``tail_lines=None``
                reads the whole file; otherwise only the last N lines. Mode
                ``"base64"`` returns the file base64-encoded, for binary
                fields (e.g. snappy's layer fields) that must survive the text
                transport; mode ``"size"`` returns only the file's size in
                bytes, so a caller can decide whether a fetch is affordable;
                mode ``"refinement_cap"`` greps the *whole* file for the line
                snappyHexMesh prints when it stops at ``maxGlobalCells`` (it
                sits mid-log, out of reach of a tail) and keys the result
                ``<path>::refinement_cap`` so it never replaces a tail of the
                same file. Mode ``"since"`` takes a fourth item, ``{path:
                (known_size, offset)}``, and returns only the bytes from
                ``offset`` on for a listed file that has not shrunk below
                ``known_size``; any other file comes back whole, or as its last
                ``tail_lines`` lines. Each entry is keyed
                ``<path>::since:<size>:<offset>:<tail_lines or 0>``, where size is
                the file's size in bytes when read and offset 0 means not a
                partial read. Size and content come from one ``wc -c`` so bytes
                appended meanwhile wait for the next read.
            report: optional dict populated with diagnostics on failure, e.g.
                ``{"ok": False, "reason": "cd failed", "stderr": "..."}``.

        Returns:
            Mapping of matched relative path -> file content (marker headers
            stripped). Empty when disconnected or no matches.
        """
        def _fail(reason: str, **extra: Any) -> dict[str, str]:
            if report is not None:
                report.clear()
                report.update({"ok": False, "reason": reason, **extra})
            return {}

        if not self.ensure_connected():
            return _fail("not connected")
        if not specs:
            return _fail("no specs")

        segments: list[str] = []
        for spec in specs:
            pattern, tail_lines = spec[0], spec[1]
            encoding = spec[2] if len(spec) > 2 else None
            key_suffix = ""
            if encoding == "since":
                segments.append(_since_segment(pattern, tail_lines, spec[3] if len(spec) > 3 else {}))
                continue
            if encoding == "base64":
                cat_cmd = 'base64 -w0 "$f"'
            elif encoding == "size":
                cat_cmd = 'wc -c < "$f"'
            elif encoding == "refinement_cap":
                cat_cmd = f'grep -F "{_REFINEMENT_CAP_LINE}" "$f" | tail -n 3 || true'
                key_suffix = REFINEMENT_CAP_SUFFIX
            elif tail_lines:
                cat_cmd = f'tail -n {max(1, int(tail_lines))} "$f"'
            else:
                cat_cmd = 'cat "$f"'
            segments.append(
                f'for f in {pattern}; do '
                f'if [ -f "$f" ]; then '
                f'printf "{FILE_BEGIN}%s{key_suffix}\\n" "$f"; {cat_cmd}; '
                f'printf "\\n{FILE_END}\\n"; '
                f"fi; done"
            )
        # Fail loudly if the repo path does not exist rather than running the
        # globs in the wrong cwd (which silently matches nothing).
        quoted_repo = shlex.quote(self.remote_repo_path)
        prelude = (
            f"if [ ! -d {quoted_repo} ]; then "
            f"echo '__RAPIDFOAM_ERR__no such remote repo: {self.remote_repo_path}'; "
            f"exit 3; fi; cd {quoted_repo} || exit 3; "
        )
        cmd = prelude + " ; ".join(segments)
        code, out, err = self.run_command(cmd, timeout=timeout)
        if "__RAPIDFOAM_ERR__" in out:
            return _fail("remote repo not found", remote_repo_path=self.remote_repo_path)
        if code != 0:
            return _fail(f"remote command failed (exit {code})", stderr=(err or "").strip()[:300])
        if not out:
            return _fail("no matching files")
        files = _parse_marked_bundle(out)
        if report is not None:
            report.clear()
            report.update({"ok": True, "files": len(files)})
        return files

    @_synchronized
    def get_slurm_queue(self, username: Optional[str] = None) -> list[dict[str, str]]:
        """Query SLURM squeue for user jobs."""
        user = username or self.username
        if not user or not re.match(r"^[A-Za-z0-9_.-]+$", user):
            return []

        quoted_user = shlex.quote(user)
        cmd = f"squeue -u {quoted_user} --format='%i|%j|%P|%T|%M|%l|%D|%R' --noheader"
        code, out, _ = self.run_command(cmd, timeout=15)
        if code != 0:
            return []

        jobs: list[dict[str, str]] = []
        for line in out.strip().splitlines():
            line = line.strip()
            if not line:
                continue
            parts = [p.strip() for p in line.split("|")]
            if len(parts) >= 7:
                jobs.append({
                    "job_id": parts[0],
                    "name": parts[1],
                    "partition": parts[2],
                    "state": parts[3],
                    "time_used": parts[4],
                    "time_limit": parts[5],
                    "nodes": parts[6],
                    "reason": parts[7] if len(parts) > 7 else "",
                })
        return jobs

    @_synchronized
    def remote_file_exists(self, remote_path: str) -> bool:
        """Check if a remote file or directory exists via SFTP."""
        if not self.ensure_connected():
            return False
        try:
            sftp = self.get_sftp()
            sftp.stat(remote_path.replace("\\", "/"))
            return True
        except (IOError, OSError):
            return False

    @staticmethod
    def _job_is_active(job: dict[str, Any]) -> bool:
        return str(job.get("state", "")).upper() in ("R", "RUNNING", "PD", "PENDING", "CF", "CONFIGURING")

    @_synchronized
    def is_case_running(self, case_name: str) -> bool:
        """Check if a case currently has an active (RUNNING or PENDING) SLURM job."""
        if not self.ensure_connected():
            return False
        try:
            jobs = self.get_slurm_queue()
            for job in jobs:
                # Match the exact job name (optionally with the cfd_ prefix), or
                # a scheduler-truncated prefix of at least 8 characters. Plain
                # substring matching produced false positives (e.g. "R" vs "RP14").
                jname = job.get("name", "")
                if jname == case_name or jname == f"cfd_{case_name}":
                    if self._job_is_active(job):
                        return True
                    continue
                if len(jname) >= 8 and case_name.startswith(jname) and self._job_is_active(job):
                    # A job named exactly after another remote case is that case's
                    # job, not a scheduler truncation of this one (job
                    # "alpha_run" must not make the finished "alpha_run_fast"
                    # look running). A genuinely truncated name has no directory.
                    if not self.remote_file_exists(f"{self.remote_repo_path}/cases/{jname}"):
                        return True
        except Exception:
            pass
        return False

    @_synchronized
    def submit_job(self, case_name: str) -> dict[str, Any]:
        """Submit sbatch run.sh for a case on the cluster."""
        if not re.match(r"^[A-Za-z0-9_-]+$", case_name):
            return {"success": False, "error": f"Invalid case name: {case_name}"}

        remote_case_dir = f"{self.remote_repo_path}/cases/{case_name}"
        quoted_case_dir = shlex.quote(remote_case_dir)
        cmd = f"cd {quoted_case_dir} && sbatch run.sh"
        code, out, err = self.run_command(cmd, timeout=20)
        if code != 0:
            return {"success": False, "error": err or out or "Failed to execute sbatch"}

        # Typical output: 'Submitted batch job 1234567'
        job_id = None
        for token in out.split():
            if token.isdigit():
                job_id = token
                break

        return {
            "success": True,
            "job_id": job_id,
            "raw_output": out.strip(),
            "case_dir": remote_case_dir,
        }

    def _job_state_and_name(self, job_id: str) -> tuple[str, str]:
        """Return (state, job_name) for a SLURM job, or ("", "") if unknown."""
        code, out, _ = self.run_command(
            f"squeue -h -j {shlex.quote(job_id)} -o '%T|%j' 2>/dev/null", timeout=10
        )
        if code == 0 and out.strip():
            for line in out.strip().splitlines():
                if "|" in line:
                    state, _, name = line.partition("|")
                    return state.strip().upper(), name.strip()
        return "", ""

    def _request_graceful_stop(self, job_name: str) -> bool:
        """Ask a running solver to write its current state and exit.

        Only meaningful once simpleFoam has started; returns True when the case
        controlDict was successfully switched to ``stopAt writeNow``.
        """
        if not job_name:
            return False
        case_dir = f"{self.remote_repo_path}/cases/{job_name}"
        control_dict = f"{case_dir}/system/controlDict"
        solver_log = f"{case_dir}/log.simpleFoam"
        code, _, _ = self.run_command(
            f"[ -f {shlex.quote(solver_log)} ] && [ -f {shlex.quote(control_dict)} ]", timeout=10
        )
        if code != 0:
            return False
        code, _, _ = self.run_command(
            f"sed -i 's/^stopAt .*/stopAt          writeNow;/' {shlex.quote(control_dict)}",
            timeout=10,
        )
        return code == 0

    def _wait_for_job_exit(self, job_id: str, timeout: float, poll: float) -> bool:
        """Poll the SLURM queue until the job is gone or the timeout elapses."""
        deadline = time.monotonic() + max(0.0, timeout)
        while True:
            code, out, _ = self.run_command(
                f"squeue -h -j {shlex.quote(job_id)} 2>/dev/null", timeout=10
            )
            if code != 0 or not out.strip():
                return True
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return False
            time.sleep(min(poll, remaining))

    def cancel_job(self, job_id: str, timeout: float = 60.0, poll: float = 5.0) -> dict[str, Any]:
        """Cancel a SLURM job, preferring a graceful solver stop.

        For a job that is actively solving, request a clean write-and-exit by
        setting ``stopAt writeNow`` in the case controlDict, then wait for the
        job to leave the queue so ``run.sh`` can reconstruct the results. If it
        does not stop within ``timeout`` seconds (or is still meshing/queued),
        fall back to ``scancel``.

        Deliberately not decorated with ``@_synchronized``: the wait can block
        for up to ``timeout`` and must not hold the shared SSH session lock.
        Every individual ``run_command`` is still serialized internally.
        """
        job_id_str = str(job_id).strip()
        if not re.match(r"^[0-9]+$", job_id_str):
            return {"success": False, "job_id": job_id_str, "error": "Job ID must be numeric"}

        state, job_name = self._job_state_and_name(job_id_str)
        graceful = False
        if state in ("RUNNING", "COMPLETING", "R", "CG"):
            graceful = self._request_graceful_stop(job_name)
            if graceful and self._wait_for_job_exit(job_id_str, timeout=timeout, poll=poll):
                return {
                    "success": True,
                    "job_id": job_id_str,
                    "mode": "graceful",
                    "message": "Solver wrote the current iteration and exited; results reconstructed.",
                }

        code, _, err = self.run_command(f"scancel {shlex.quote(job_id_str)}", timeout=15)
        return {
            "success": code == 0,
            "job_id": job_id_str,
            "mode": "graceful-cancel" if graceful else "cancel",
            "error": err if code != 0 else None,
        }

    @_synchronized
    def list_remote_cases(self) -> list[dict[str, Any]]:
        """List cases in cases/ folder on the cluster."""
        cases_dir = f"{self.remote_repo_path}/cases"
        quoted_dir = shlex.quote(cases_dir)
        cmd = (
            f"[ -d {quoted_dir} ] && "
            f"ls -l --time-style=+%Y-%m-%d\\ %H:%M:%S {quoted_dir} || echo ''"
        )
        code, out, _ = self.run_command(cmd, timeout=15)
        cases: list[dict[str, Any]] = []
        if code != 0 or not out.strip():
            return cases

        for line in out.strip().splitlines():
            line = line.strip()
            if not line.startswith("d"):
                continue
            tokens = line.split()
            if len(tokens) >= 8:
                cname = tokens[-1]
                mtime = f"{tokens[5]} {tokens[6]}"
                cases.append({
                    "name": cname,
                    "modified": mtime,
                })
        return cases

    @_synchronized
    def list_remote_cases_detailed(self) -> list[dict[str, Any]]:
        """Extract detailed metadata, simulation status, and aerodynamic forces for all remote cases."""
        if not self.ensure_connected():
            return []

        # Locate the script without importing it: it is a standalone program for
        # the cluster, not a library.
        remote_script = _runtime_script_path("remote_cases").read_text(encoding="utf-8")
        try:
            b64 = base64.b64encode(remote_script.encode("utf-8")).decode("ascii")
            quoted_repo = shlex.quote(self.remote_repo_path or ".")
            py_code = f"import base64; exec(base64.b64decode('{b64}').decode('utf-8'))"
            cmd = f"python3 -c {shlex.quote(py_code)} {quoted_repo}"
            code, out, err = self.run_command(cmd, timeout=15)
            if code == 0 and "__CASE_JSON_START__" in out:
                payload = out.split("__CASE_JSON_START__")[1].split("__CASE_JSON_END__")[0]
                return json.loads(payload)
            log.warning("list_remote_cases_detailed remote script returned code %s: %s", code, err or out[:200])
        except Exception as exc:
            log.warning("list_remote_cases_detailed failed: %s", exc)

        # Fallback to basic list_remote_cases
        basic = self.list_remote_cases()
        return [
            {
                "name": c["name"],
                "modified": c.get("modified", ""),
                "modified_ts": 0,
                "status": "Cluster Job",
                "fidelity": "--",
                "velocity": "--",
                "direction": "--",
                "n_procs": 0,
                "stl_name": "--",
                "has_forces": False,
                "has_residuals": False,
                "has_mesh": False,
                "latest_iter": None,
                "converged": False,
                "downforce": None,
                "drag": None,
                "ld_ratio": None,
                "is_running_loc": False,
            }
            for c in basic
        ]

