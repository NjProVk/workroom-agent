"""SSH execution tools (LangChain @tools).

What they do:
  * host keys checked safely (trust on first use, a hard refusal when a key changes), the fingerprint in the answer;
  * a remote command always ends: the remote `timeout` and a kill of its tree by PID;
  * the real exit code, output in order, ANSI cleaned, cut with the full log kept;
  * keepalive, connect/banner/auth timeouts, a thread-safe session;
  * SFTP upload/download with local paths checked and a size limit.

Needs: pip install paramiko
"""
from __future__ import annotations

import atexit
import base64
import hashlib
import math
import os
import posixpath
import re
import shlex
import socket
import threading
import time
import uuid
from dataclasses import dataclass, field
from importlib.util import find_spec
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from agent_sim.core.debug import ignored as _ignored

if find_spec("paramiko") is None:  # pragma: no cover
    raise ImportError("Please install paramiko: pip install paramiko")

from langchain_core.tools import tool

from agent_sim.core import get_files_base_path
from agent_sim.core.confirmation import require_confirmation

# ======================================================================================
# SETTINGS (every key is optional)
# ======================================================================================
_DEFAULTS = {
    "ssh_connect_timeout_s": 15,
    "ssh_default_timeout_ms": 120_000,
    "ssh_max_timeout_ms": 600_000,
    "ssh_keepalive_s": 30,
    "ssh_host_key_policy": "accept_new",      # accept_new | known_hosts | reject | auto
    "ssh_known_hosts_path": "~/.agent_sim/ssh_known_hosts",
    "ssh_max_output_chars": 24_000,
    "ssh_capture_limit_bytes": 8 * 1024 * 1024,
    "ssh_drain_grace_seconds": 5.0,
    "ssh_max_transfer_mb": 100,
    "ssh_guard_enabled": True,
    "ssh_block_interactive": True,
    "ssh_log_dir": "",
    "ssh_log_ttl_hours": 72,
}


def _cfg(name: str, default=None):
    fallback = _DEFAULTS.get(name, default)
    try:
        from agent_sim.core.config import get_settings
        value = getattr(get_settings(), name, None)
    except Exception:
        value = None
    if value is None or value == "":
        return fallback
    return value


def _num(name: str) -> float:
    try:
        return float(_cfg(name))
    except (TypeError, ValueError):
        return float(_DEFAULTS[name])


# ======================================================================================
# OUTPUT: ANSI, encodings, the memory limit, cutting, the full log
# ======================================================================================
_ANSI_RE = re.compile(
    r"\x1b(?:"
    r"\[[0-?]*[ -/]*[@-~]"
    r"|\][^\x07\x1b]*(?:\x07|\x1b\\)"
    r"|[PX^_][^\x1b]*(?:\x1b\\)"
    r"|[@-Z\\-_]"
    r")"
)
_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def clean_ansi(text: str) -> str:
    if not text:
        return ""
    text = _ANSI_RE.sub("", text).replace("\x1b", "").replace("\r\n", "\n")
    lines: List[str] = []
    for line in text.split("\n"):
        if "\r" in line:
            segments = [s for s in line.split("\r") if s.strip()]
            line = segments[-1] if segments else ""
        lines.append(line)
    text = _CTRL_RE.sub("", "\n".join(lines))
    out: List[str] = []
    prev, run = None, 0
    for line in text.split("\n"):
        if line == prev and line.strip():
            run += 1
            if run == 4:
                out.append("[... previous line repeated more times ...]")
            if run >= 4:
                continue
        else:
            prev, run = line, 0
        if not line.strip() and out and not out[-1].strip():
            continue
        out.append(line)
    return "\n".join(out).strip()


def _decode(raw: bytes) -> str:
    if not raw:
        return ""
    text = raw.decode("utf-8", errors="replace")
    bad = text.count("\ufffd")
    if bad >= 3 and bad / max(1, len(text)) > 0.002:
        best = text
        for enc in ("cp1251", "cp866", "latin-1"):
            try:
                cand = raw.decode(enc)
            except (UnicodeDecodeError, LookupError):
                continue
            if cand.count("\ufffd") < best.count("\ufffd"):
                best = cand
        return best
    return text


class _Capture:
    __slots__ = ("_parts", "_size", "_head", "dropped", "limit", "_lock")

    def __init__(self, limit: int):
        self._parts: List[bytes] = []
        self._size = 0
        self._head = b""
        self.dropped = 0
        self.limit = limit
        self._lock = threading.Lock()

    def feed(self, data: bytes) -> None:
        with self._lock:
            if len(self._head) < 256:
                self._head += data[: 256 - len(self._head)]
            room = self.limit - self._size
            if room <= 0:
                self.dropped += len(data)
                return
            if len(data) <= room:
                self._parts.append(data)
                self._size += len(data)
            else:
                self._parts.append(data[:room])
                self._size += room
                self.dropped += len(data) - room

    def raw(self) -> bytes:
        with self._lock:
            return b"".join(self._parts)

    def head(self) -> bytes:
        with self._lock:
            return self._head


_pruned = False
_prune_lock = threading.Lock()


def _log_dir() -> Path:
    configured = str(_cfg("ssh_log_dir") or "")
    if configured:
        base = Path(configured).expanduser()
    else:
        from agent_sim.core import paths
        base = paths.ssh_logs_dir()
    base.mkdir(parents=True, exist_ok=True)
    return base


def _prune_logs(base: Path) -> None:
    global _pruned
    with _prune_lock:
        if _pruned:
            return
        _pruned = True
    try:
        cutoff = time.time() - _num("ssh_log_ttl_hours") * 3600
        for file in base.glob("*.log"):
            try:
                if file.stat().st_mtime < cutoff:
                    file.unlink()
            except OSError:
                pass
    except Exception as error:
        _ignored("tools/ssh_tools.py:205", error)


def _spill(host: str, cmd: str, out_raw: bytes, err_raw: bytes) -> Optional[str]:
    try:
        base = _log_dir()
        _prune_logs(base)
        path = base / f"{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:8]}.log"
        with path.open("wb") as fh:
            fh.write(f"[{host}] $ {cmd}\n\n".encode("utf-8", "replace"))
            fh.write(out_raw)
            if err_raw:
                fh.write(b"\n\n===== STDERR =====\n")
                fh.write(err_raw)
        return str(path)
    except Exception as error:
        _ignored("tools/ssh_tools.py:221", error)
        return None


def _truncate(text: str, limit: int, log_path: Optional[str], dropped: int = 0) -> str:
    if limit <= 0 or len(text) <= limit:
        return text
    head_n = int(limit * 0.4)
    tail_n = limit - head_n
    head = text[:head_n]
    cut = head.rfind("\n")
    if cut > head_n * 0.5:
        head = head[:cut + 1]
    tail = text[-tail_n:]
    cut = tail.find("\n")
    if 0 <= cut < tail_n * 0.5:
        tail = tail[cut + 1:]
    omitted = len(text) - len(head) - len(tail)
    info = f"[OUTPUT TRUNCATED: {omitted} of {len(text)} chars omitted"
    if dropped:
        info += f"; {dropped} bytes beyond the capture cap were dropped"
    if log_path:
        info += f". FULL output: {log_path}"
    return head + "\n\n... " + info + "] ...\n\n" + tail


# ======================================================================================
# HOST KEYS: trust on first use, and a hard refusal when a key changes
# ======================================================================================
def _fingerprint(key) -> str:
    digest = hashlib.sha256(base64.b64decode(key.get_base64())).digest()
    return "SHA256:" + base64.b64encode(digest).decode("ascii").rstrip("=")


class _Paramiko:
    """The library, loaded at the first connection: most chats make none, and it is a tenth of the engine's start."""
    def __getattr__(self, name):
        import paramiko as library
        return getattr(library, name)


paramiko = _Paramiko()


class _HostKeyPolicy:
    def __init__(self, mode: str, store: Path):
        self.mode = mode
        self.store = store
        self.status = ""
        self.fingerprint = ""

    def missing_host_key(self, client, hostname, key):
        fp = _fingerprint(key)
        self.fingerprint = fp
        if self.mode in ("known_hosts", "reject"):
            raise paramiko.SSHException(
                f"Host key for {hostname} is UNKNOWN and policy is '{self.mode}'. Fingerprint {fp}. "
                "Verify it with the server owner, add it to known_hosts, or set "
                "ssh_host_key_policy='accept_new'."
            )
        client.get_host_keys().add(hostname, key.get_name(), key)
        try:
            self.store.parent.mkdir(parents=True, exist_ok=True)
            client.save_host_keys(str(self.store))
        except Exception as error:
            _ignored("tools/ssh_tools.py:275", error)
        self.status = f"NEW host key accepted (trust-on-first-use), {fp}"


# ======================================================================================
# SESSION STATE
# ======================================================================================
@dataclass
class _Caps:
    posix: bool = False
    os_name: str = "unknown"
    shell: str = "sh"
    timeout_bin: str = ""
    pgrep: bool = False
    home: str = ""
    probed: bool = False


@dataclass
class _Session:
    lock: threading.RLock = field(default_factory=threading.RLock)
    client: Optional[paramiko.SSHClient] = None
    host: str = ""
    port: int = 22
    username: str = ""
    auth: str = ""
    fingerprint: str = ""
    host_key_status: str = ""
    connected_at: float = 0.0
    last_used: float = 0.0
    caps: _Caps = field(default_factory=_Caps)

    def label(self) -> str:
        return f"{self.username}@{self.host}:{self.port}" if self.client else "(not connected)"

    def alive(self) -> bool:
        client = self.client
        if client is None:
            return False
        transport = client.get_transport()
        return bool(transport and transport.is_active())

    def reset(self) -> None:
        client, self.client = self.client, None
        self.host, self.username, self.auth = "", "", ""
        self.fingerprint, self.host_key_status = "", ""
        self.connected_at = self.last_used = 0.0
        self.caps = _Caps()
        if client is not None:
            try:
                client.close()
            except Exception as error:
                _ignored("tools/ssh_tools.py:327", error)


_ssh = _Session()


def _active() -> Tuple[Optional[paramiko.SSHClient], Optional[str]]:
    with _ssh.lock:
        if _ssh.client is None:
            return None, "Error: no SSH connection. Call ssh_connect first."
        if not _ssh.alive():
            _ssh.reset()
            return None, ("Error: the SSH connection is dead (network drop / server closed it). "
                          "Call ssh_connect again.")
        _ssh.last_used = time.time()
        return _ssh.client, None


@atexit.register
def _cleanup_at_exit() -> None:
    with _ssh.lock:
        _ssh.reset()


# ======================================================================================
# GUARD: disasters and losing access to the server
# ======================================================================================
_CATASTROPHIC: List[Tuple[str, str]] = [
    (r"\brm\s+(?:-\w+\s+)*-rf?\s+(?:/|/\*|~|\$HOME)(?:\s|$)", "rm -rf on root/home"),
    (r"\brm\s+[^;\n]*--no-preserve-root", "rm --no-preserve-root"),
    (r"\bmkfs(?:\.\w+)?\b", "filesystem format"),
    (r"\bdd\b[^;\n]*\bof=/dev/(?:sd|nvme|hd|disk|vd)", "raw write to a block device"),
    (r"\b(?:shutdown|reboot|poweroff|halt)\b|\bsystemctl\s+(?:reboot|poweroff)\b", "remote host shutdown/reboot"),
    (r":\(\)\s*\{[^}]*\}\s*;\s*:", "fork bomb"),
    (r"\bchmod\s+-R\s+(?:777|000)\s+/(?:\s|$)", "recursive chmod on /"),
    (r"\bchown\s+-R\s+[^;\n]*\s+/(?:\s|$)", "recursive chown on /"),
    (r">\s*/dev/(?:sd|nvme|hd|vd)", "redirect to a block device"),
]

_LOCKOUT: List[Tuple[str, str]] = [
    (r"\bsystemctl\s+(?:stop|disable|mask)\s+(?:ssh|sshd)\b", "stops/disables sshd - you lose access"),
    (r"\bservice\s+sshd?\s+stop\b", "stops sshd - you lose access"),
    (r"\biptables\s+(?:-F|--flush)\b", "flushes the firewall ruleset"),
    (r"\biptables\s+-P\s+INPUT\s+(?:DROP|REJECT)\b", "default-deny INPUT without allow rules"),
    (r"\bufw\s+(?:--force\s+)?reset\b", "resets the firewall"),
    (r"\bufw\s+default\s+(?:deny|reject)\b", "default-deny firewall policy"),
    (r"\brm\s+-rf\s+/etc/ssh\b", "deletes SSH server config/keys"),
]

_ALWAYS_INTERACTIVE = {"vim", "vi", "nano", "emacs", "pico", "less", "more", "htop", "btop",
                       "top", "watch", "telnet", "ftp", "screen", "tmux"}
_BARE_INTERACTIVE = {"python", "python3", "node", "irb", "php", "mysql", "psql", "sqlite3",
                     "redis-cli", "mongo", "mongosh", "bash", "sh", "zsh", "fish", "ssh"}


def _segments(cmd: str) -> List[str]:
    parts, buf, quote = [], [], None
    i, n = 0, len(cmd)
    while i < n:
        ch = cmd[i]
        if quote:
            buf.append(ch)
            if ch == "\\" and quote == '"' and i + 1 < n:
                buf.append(cmd[i + 1]); i += 2; continue
            if ch == quote:
                quote = None
            i += 1; continue
        if ch in "'\"":
            quote = ch; buf.append(ch); i += 1; continue
        if ch == "\\" and i + 1 < n:
            buf.append(ch); buf.append(cmd[i + 1]); i += 2; continue
        if ch in ";\n|&":
            parts.append("".join(buf)); buf = []; i += 1; continue
        buf.append(ch); i += 1
    parts.append("".join(buf))
    return [p.strip() for p in parts if p.strip()]


def _guard(cmd: str) -> Optional[str]:
    if not bool(_cfg("ssh_guard_enabled")):
        return None
    low = cmd.lower()
    for pattern, label in _CATASTROPHIC:
        if re.search(pattern, low, re.I):
            return (f"Error: blocked destructive remote command ({label}). "
                    "This is someone's server - ask the human to run it explicitly.")
    for pattern, label in _LOCKOUT:
        if re.search(pattern, low, re.I):
            return (f"Error: blocked lockout-risk command ({label}). "
                    "Ask the human for explicit confirmation; you would lose the SSH session.")
    if bool(_cfg("ssh_block_interactive")):
        for seg in _segments(cmd):
            tokens = seg.split()
            if not tokens:
                continue
            name = tokens[0].rsplit("/", 1)[-1].lower()
            if name in _ALWAYS_INTERACTIVE:
                if name in ("top", "htop") and "-b" in tokens:
                    continue
                return (f"Error: `{name}` is interactive/TUI and there is no PTY over this channel. "
                        "Use a non-interactive form (e.g. `top -b -n 1`, read files with cat/grep).")
            if name in _BARE_INTERACTIVE and len(tokens) == 1:
                return f"Error: `{name}` without arguments starts an interactive REPL (stdin is closed)."
    return None


# ======================================================================================
# REMOTE EXECUTION
# ======================================================================================
_PID_MARKER = "__AGENTSIM_PID__"
_PID_RE = re.compile(rf"^{_PID_MARKER}=(\d+)\r?\n")

_ENV_EXPORTS = (
    "export TERM=dumb NO_COLOR=1 CLICOLOR=0 PAGER=cat GIT_PAGER=cat GIT_TERMINAL_PROMPT=0 "
    "GIT_EDITOR=true DEBIAN_FRONTEND=noninteractive PIP_NO_INPUT=1 PIP_DISABLE_PIP_VERSION_CHECK=1 "
    "PIP_PROGRESS_BAR=off PYTHONUNBUFFERED=1 PYTHONIOENCODING=utf-8; "
)

_PROBE = (
    'printf "OS=%s\\n" "$(uname -s 2>/dev/null || echo unknown)"; '
    'printf "SHELL=%s\\n" "$(command -v bash 2>/dev/null || command -v sh 2>/dev/null)"; '
    'printf "TIMEOUT=%s\\n" "$(command -v timeout 2>/dev/null || command -v gtimeout 2>/dev/null)"; '
    'printf "PGREP=%s\\n" "$(command -v pgrep 2>/dev/null)"; '
    'printf "HOME=%s\\n" "$HOME"'
)


def _exec_simple(client: paramiko.SSHClient, command: str, timeout: float) -> Tuple[str, str, int]:
    """A short helper command (a probe, or kill-tree)."""
    stdin, stdout, stderr = client.exec_command(command, timeout=timeout)
    try:
        stdin.close()
    except Exception as error:
        _ignored("tools/ssh_tools.py:460", error)
    channel = stdout.channel
    channel.settimeout(timeout)
    try:
        out = stdout.read()
    except Exception:
        out = b""
    try:
        err = stderr.read() if channel.recv_stderr_ready() else b""
    except Exception:
        err = b""
    try:
        rc = channel.recv_exit_status()
    except Exception:
        rc = -1
    return _decode(out), _decode(err), rc


def _probe_caps(client: paramiko.SSHClient) -> _Caps:
    caps = _Caps()
    try:
        out, _err, _rc = _exec_simple(client, _PROBE, 10)
    except Exception:
        return caps
    values: Dict[str, str] = {}
    for line in out.splitlines():
        if "=" in line:
            key, _, value = line.partition("=")
            values[key.strip()] = value.strip()
    if "OS" not in values:
        return caps                      # probably Windows or an unusual shell
    caps.probed = True
    caps.os_name = values.get("OS", "unknown")
    caps.posix = caps.os_name.lower() not in ("unknown", "windows", "")
    caps.shell = values.get("SHELL") or "sh"
    caps.timeout_bin = values.get("TIMEOUT", "")
    caps.pgrep = bool(values.get("PGREP"))
    caps.home = values.get("HOME", "")
    return caps


def _build_remote_command(cmd: str, caps: _Caps, timeout: float, merge: bool) -> str:
    if not caps.posix:
        return cmd                        # Windows or an unknown remote: passed on as it is
    body = "{ " + cmd + "\n; } 2>&1" if merge else cmd
    inner = _ENV_EXPORTS + body
    runner = f"{shlex.quote(caps.shell)} -c {shlex.quote(inner)}"
    if caps.timeout_bin:
        runner = f"{shlex.quote(caps.timeout_bin)} -k 5 {int(math.ceil(timeout))} {runner}"
    script = f'printf "{_PID_MARKER}=%s\\n" $$; exec {runner}'
    return f"sh -c {shlex.quote(script)}"


def _remote_kill(client: paramiko.SSHClient, pid: int, caps: _Caps) -> None:
    """Best effort: kill the remote process's tree (POSIX)."""
    if not caps.posix or pid <= 1:
        return
    if caps.pgrep:
        script = (
            'kt() { for c in $(pgrep -P "$1" 2>/dev/null); do kt "$c" "$2"; done; '
            'kill -"$2" "$1" 2>/dev/null; }; '
            f"kt {pid} TERM; sleep 2; kt {pid} KILL"
        )
    else:
        script = f"kill -TERM {pid} 2>/dev/null; sleep 2; kill -KILL {pid} 2>/dev/null"
    try:
        _exec_simple(client, script, 10)
    except Exception as error:
        _ignored("tools/ssh_tools.py:528", error)


def _read_channel(channel, out_cap: _Capture, err_cap: _Capture,
                  deadline: float) -> Tuple[bool, Optional[int], bool, Optional[int]]:
    """Returns (timed_out, exit_code, orphan_pipe, remote_pid)."""
    timed_out, orphan, exit_code, pid = False, False, None, None
    idle = 0.01
    while True:
        got = False
        while channel.recv_ready():
            data = channel.recv(65536)
            if not data:
                break
            out_cap.feed(data)
            got = True
        while channel.recv_stderr_ready():
            data = channel.recv_stderr(65536)
            if not data:
                break
            err_cap.feed(data)
            got = True
        if pid is None:
            match = _PID_RE.match(out_cap.head().decode("utf-8", "replace"))
            if match:
                pid = int(match.group(1))
        if channel.exit_status_ready():
            exit_code = channel.recv_exit_status()
            break
        if time.monotonic() > deadline:
            timed_out = True
            break
        if not got:
            time.sleep(idle)
            idle = min(0.05, idle * 1.5)
        else:
            idle = 0.01

    # read the tail up to EOF (or the output of quick commands is lost)
    grace = _num("ssh_drain_grace_seconds")
    channel.settimeout(grace)
    while True:
        try:
            data = channel.recv(65536)
        except socket.timeout:
            orphan = True
            break
        except Exception:
            break
        if not data:
            break
        out_cap.feed(data)
    try:
        while channel.recv_stderr_ready():
            data = channel.recv_stderr(65536)
            if not data:
                break
            err_cap.feed(data)
    except Exception as error:
        _ignored("tools/ssh_tools.py:587", error)
    return timed_out, exit_code, orphan, pid


_HINTS: List[Tuple[str, str]] = [
    (r"command not found|No such file or directory", "Check the binary name/PATH on the REMOTE host."),
    (r"ModuleNotFoundError|No module named", "Install the dependency into the remote interpreter: `python3 -m pip install ...`."),
    (r"EADDRINUSE|address already in use", "Port busy on the server: find the PID (`ss -lptn` / `lsof -i`) and stop that exact process."),
    (r"Permission denied|EACCES", "Remote permissions: use a writable path or ask the human about sudo (no TTY here)."),
    (r"sudo: no tty present|sudo: a password is required", "sudo needs a TTY/password: ask the human to configure NOPASSWD or run it themselves."),
    (r"Temporary failure in name resolution|Could not resolve host", "DNS problem on the remote host."),
    (r"No space left on device", "Remote disk is full (`df -h`)."),
]


def _hint(text: str, rc: Optional[int]) -> Optional[str]:
    for pattern, message in _HINTS:
        if re.search(pattern, text, re.I):
            return message
    if rc == 127:
        return "Exit 127 = command not found on the remote host."
    if rc == 124:
        return "Exit 124 = the remote `timeout` killed the command tree."
    return None


# ======================================================================================
# DOCUMENTATION FOR THE AGENT
# ======================================================================================
def _connect_doc() -> str:
    return (
        "Connect to a remote server via SSH (password, key file, or ssh-agent).\n"
        "You MUST call this before ssh_run_command / ssh_upload_file / ssh_download_file.\n"
        "An existing connection is closed and replaced.\n"
        f"Host keys: policy='{_cfg('ssh_host_key_policy')}' - a CHANGED server key is always rejected "
        "(possible MITM); a new key under 'accept_new' is pinned and its SHA256 fingerprint is reported.\n"
        "The session uses TCP keepalive; if the network drops, reconnect.\n\n"
        "Args:\n"
        "  hostname: IP or domain of the SSH server.\n"
        "  username: SSH user.\n"
        "  password: password (omit when using a key or ssh-agent).\n"
        "  key_filepath: path to a private key on THIS machine (e.g. ~/.ssh/id_ed25519).\n"
        "  passphrase: passphrase for an encrypted private key.\n"
        "  port: SSH port (default 22).\n"
        "  timeout: connect/auth timeout in seconds (default from settings).\n\n"
        "Returns: connection summary (auth method, host key fingerprint, remote OS/shell) or 'Error: ...'."
    )


def _run_doc() -> str:
    caps = _ssh.caps
    remote = f"{caps.os_name}" if caps.probed else "unknown until you connect"
    return (
        f"Execute a command on the ACTIVE remote SSH server (remote OS: {remote}).\n"
        "Requires ssh_connect first. Non-interactive: no PTY, stdin closed, pagers/colors disabled.\n\n"
        "RULES:\n"
        "- Each call is a FRESH shell: `cd`, `export` and variables do NOT persist. Chain them "
        "(`cd /srv/app && ./run.sh`) or use absolute paths.\n"
        "- Use non-interactive flags: `apt-get -y`, `rm -f`, `--batch`, `--no-input`. sudo needs NOPASSWD.\n"
        "- The command tree is killed on timeout (remote `timeout` + kill-tree by PID). A server started "
        "in foreground does NOT survive.\n"
        "- To keep a service running, detach it explicitly: "
        "`nohup ./server > /tmp/server.log 2>&1 & echo $!` then poll with `tail -n 100 /tmp/server.log`.\n"
        "- Never kill by generic name on a shared server; target the exact PID/command line.\n"
        "- Destructive and lockout-risk commands (rm -rf /, mkfs, reboot, stopping sshd, firewall flush) "
        "are hard-blocked.\n\n"
        "Args:\n"
        "  cmd_command: the shell command to run remotely.\n"
        "  timeout: seconds; small (10-20) to probe a service, large (300-600) for builds/downloads. "
        "Clamped to the configured maximum.\n"
        "  merge_stderr: True (default) merges stderr into stdout in real order (`2>&1` on the remote side). "
        "False returns a separate [stderr] block.\n\n"
        "Returns: echoed command, output, optional [stderr], and `[exit code: N | duration: Xs]`. "
        "Long output is truncated head+tail and the FULL output is saved to a local log file whose path is printed."
    )


SSH_CONNECT_DOC = _connect_doc()
SSH_RUN_DOC = _run_doc()
SSH_DISCONNECT_DOC = ("Close the current SSH connection and free resources. "
                      "Call it when you are done with the remote server.")
SSH_STATUS_DOC = ("Show the current SSH connection: target, auth method, host key fingerprint, "
                  "remote OS/shell capabilities and idle time. Read-only, no confirmation needed.")


# ======================================================================================
# TOOLS: CONNECT / STATUS / DISCONNECT
# ======================================================================================
@tool(description=SSH_CONNECT_DOC)
@require_confirmation(
    "tool.sshConnect",
    title="tool.sshConnectTitle",
    deny_result="The user declined this SSH connection.",
)
def ssh_connect(hostname: str, username: str, password: Optional[str] = None,
                key_filepath: Optional[str] = None, port: int = 22,
                passphrase: Optional[str] = None, timeout: Optional[float] = None) -> str:
    client: Optional[paramiko.SSHClient] = None
    try:
        if not isinstance(hostname, str) or not hostname.strip():
            return "Error: hostname must not be empty."
        if not isinstance(username, str) or not username.strip():
            return "Error: username must not be empty."
        hostname, username = hostname.strip(), username.strip()
        try:
            port = int(port)
        except (TypeError, ValueError):
            return "Error: port must be an integer."
        if not 1 <= port <= 65535:
            return "Error: port must be in 1..65535."

        connect_timeout = float(timeout) if timeout is not None else _num("ssh_connect_timeout_s")
        if not math.isfinite(connect_timeout) or connect_timeout <= 0:
            return "Error: timeout must be a positive number of seconds."
        connect_timeout = min(connect_timeout, 120.0)

        key_path: Optional[str] = None
        if key_filepath:
            candidate = Path(str(key_filepath)).expanduser()
            if not candidate.is_file():
                return f"Error: private key file not found on this machine: {candidate}"
            key_path = str(candidate)

        store = Path(str(_cfg("ssh_known_hosts_path"))).expanduser()
        store.parent.mkdir(parents=True, exist_ok=True)
        policy = _HostKeyPolicy(str(_cfg("ssh_host_key_policy")).lower(), store)

        client = paramiko.SSHClient()
        try:
            client.load_system_host_keys(str(Path.home() / ".ssh" / "known_hosts"))
        except Exception as error:
            _ignored("tools/ssh_tools.py:718", error)
        try:
            if store.exists():
                client.load_host_keys(str(store))
        except Exception as error:
            _ignored("tools/ssh_tools.py:723", error)
        client.set_missing_host_key_policy(policy)

        kwargs = {
            "hostname": hostname,
            "port": port,
            "username": username,
            "timeout": connect_timeout,
            "banner_timeout": connect_timeout + 10,
            "auth_timeout": connect_timeout,
            "allow_agent": True,
            "look_for_keys": True,
        }
        if key_path:
            kwargs["key_filename"] = key_path
            kwargs["look_for_keys"] = False
            if passphrase:
                kwargs["passphrase"] = passphrase
        if password:
            kwargs["password"] = password
            kwargs["allow_agent"] = False
            if not key_path:
                kwargs["look_for_keys"] = False

        with _ssh.lock:
            _ssh.reset()

        started = time.monotonic()
        client.connect(**kwargs)
        transport = client.get_transport()
        if transport is None:
            raise paramiko.SSHException("transport is not available after connect")
        transport.set_keepalive(int(_num("ssh_keepalive_s")))

        server_key = transport.get_remote_server_key()
        fingerprint = _fingerprint(server_key)
        caps = _probe_caps(client)

        auth = "key file" if key_path else ("password" if password else "ssh-agent / default keys")
        with _ssh.lock:
            _ssh.client = client
            _ssh.host, _ssh.port, _ssh.username = hostname, port, username
            _ssh.auth = auth
            _ssh.fingerprint = fingerprint
            _ssh.host_key_status = policy.status or "known host key verified"
            _ssh.connected_at = _ssh.last_used = time.time()
            _ssh.caps = caps

        lines = [
            f"Connected to {username}@{hostname}:{port} in {time.monotonic() - started:.2f}s",
            f"[auth: {auth}]",
            f"[host key: {fingerprint} | {_ssh.host_key_status}]",
        ]
        if caps.probed:
            lines.append(
                f"[remote: {caps.os_name} | shell: {caps.shell} | "
                f"timeout: {caps.timeout_bin or 'absent'} | pgrep: {'yes' if caps.pgrep else 'no'}]"
            )
            if not caps.timeout_bin:
                lines.append("[note: no `timeout` binary on the remote host - the tool kills the tree by PID instead]")
        else:
            lines.append("[remote: non-POSIX or unusual shell - commands are passed as-is, "
                         "no remote timeout wrapper]")
        return "\n".join(lines)

    except paramiko.BadHostKeyException as exc:
        if client is not None:
            try:
                client.close()
            except Exception as error:
                _ignored("tools/ssh_tools.py:793", error)
        return (f"Error: HOST KEY CHANGED for {exc.hostname}. Possible MITM or a rebuilt server. "
                f"Expected { _fingerprint(exc.expected_key) }, got { _fingerprint(exc.key) }. "
                "Verify with the server owner, then remove the old entry from known_hosts. Connection refused.")
    except paramiko.AuthenticationException:
        return ("Error: authentication failed. Check username, password, key file/passphrase, "
                "or that the key is authorized on the server.")
    except paramiko.SSHException as exc:
        return f"Error: SSH protocol failure: {exc}"
    except socket.timeout:
        return "Error: connection timed out. Check hostname, port, firewall and that sshd is running."
    except socket.gaierror as exc:
        return f"Error: cannot resolve hostname: {exc}"
    except (ConnectionRefusedError, OSError) as exc:
        return f"Error: network failure: {exc}"
    except Exception as exc:
        if client is not None:
            try:
                client.close()
            except Exception as error:
                _ignored("tools/ssh_tools.py:813", error)
        return f"Error: {type(exc).__name__}: {exc}"


@tool(description=SSH_STATUS_DOC)
def ssh_status() -> str:
    with _ssh.lock:
        if _ssh.client is None:
            return "No SSH connection. Use ssh_connect first."
        alive = _ssh.alive()
        caps = _ssh.caps
        idle = time.time() - _ssh.last_used if _ssh.last_used else 0.0
        uptime = time.time() - _ssh.connected_at if _ssh.connected_at else 0.0
        return "\n".join([
            f"target: {_ssh.label()}",
            f"state: {'active' if alive else 'DEAD - reconnect with ssh_connect'}",
            f"auth: {_ssh.auth}",
            f"host key: {_ssh.fingerprint} ({_ssh.host_key_status})",
            f"remote: {caps.os_name if caps.probed else 'unknown'} | shell: {caps.shell} | "
            f"timeout binary: {caps.timeout_bin or 'absent'} | pgrep: {'yes' if caps.pgrep else 'no'}",
            f"connected: {uptime:.0f}s ago | idle: {idle:.0f}s",
        ])


@tool(description=SSH_DISCONNECT_DOC)
def ssh_disconnect() -> str:
    with _ssh.lock:
        if _ssh.client is None:
            return "No active SSH connection to close."
        label = _ssh.label()
        _ssh.reset()
        return f"SSH connection to {label} closed."


# ======================================================================================
# TOOL: RUNNING A COMMAND
# ======================================================================================
@tool(description=SSH_RUN_DOC)
@require_confirmation(
    "tool.sshCommand",
    title="tool.sshCommandTitle",
    deny_result="The user declined running this command over SSH.",
)
def ssh_run_command(cmd_command: str, timeout: Optional[float] = None,
                    merge_stderr: Optional[bool] = None) -> str:
    channel = None
    started = time.monotonic()
    try:
        if not isinstance(cmd_command, str) or not cmd_command.strip():
            return "Error: command must not be empty."
        cmd = cmd_command.strip()

        client, error = _active()
        if error:
            return error

        blocked = _guard(cmd)
        if blocked:
            return blocked

        notes: List[str] = []
        max_s = _num("ssh_max_timeout_ms") / 1000
        if timeout is None:
            timeout = _num("ssh_default_timeout_ms") / 1000
        if isinstance(timeout, str):
            try:
                timeout = float(timeout)
            except ValueError:
                return "Error: timeout must be a number of seconds."
        if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) \
                or not math.isfinite(timeout) or timeout <= 0:
            return f"Error: timeout must be a positive number of seconds (max {max_s:g})."
        if timeout > max_s:
            notes.append(f"timeout clamped to {max_s:g}s (requested {timeout:g}s).")
            timeout = max_s

        with _ssh.lock:
            caps = _ssh.caps
            label = _ssh.label()
        merge = True if merge_stderr is None else bool(merge_stderr)

        remote_cmd = _build_remote_command(cmd, caps, timeout, merge)
        # the local deadline a little after the remote one, so the remote `timeout` can fire (exit 124)
        local_grace = 10.0 if (caps.posix and caps.timeout_bin) else 2.0
        deadline = started + timeout + local_grace

        stdin, stdout, stderr = client.exec_command(remote_cmd, timeout=timeout + local_grace,
                                                    get_pty=False)
        channel = stdout.channel
        try:
            stdin.close()               # EOF instead of hanging on a wait for input
        except Exception as error:
            _ignored("tools/ssh_tools.py:905", error)
        try:
            channel.shutdown_write()
        except Exception as error:
            _ignored("tools/ssh_tools.py:909", error)

        cap_limit = int(_num("ssh_capture_limit_bytes"))
        out_cap, err_cap = _Capture(cap_limit), _Capture(cap_limit)
        timed_out, exit_code, orphan, remote_pid = _read_channel(channel, out_cap, err_cap, deadline)

        if timed_out or orphan:
            if remote_pid:
                _remote_kill(client, remote_pid, caps)
            try:
                channel.close()
            except Exception as error:
                _ignored("tools/ssh_tools.py:921", error)

        duration = time.monotonic() - started
        out_raw, err_raw = out_cap.raw(), err_cap.raw()
        out_text = clean_ansi(_PID_RE.sub("", _decode(out_raw)))
        err_text = clean_ansi(_decode(err_raw))
        dropped = out_cap.dropped + err_cap.dropped

        budget = int(_num("ssh_max_output_chars"))
        need_log = bool(timed_out or dropped or len(out_text) + len(err_text) > budget)
        log_path = _spill(label, cmd, out_raw, err_raw) if need_log else None

        err_budget = min(len(err_text), max(1000, budget // 4))
        err_text = _truncate(err_text, err_budget, log_path, err_cap.dropped)
        out_text = _truncate(out_text, max(1000, budget - len(err_text)), log_path, out_cap.dropped)

        echo = cmd if len(cmd) <= 400 else cmd[:400] + " ...[command truncated]"
        lines = [f"[{label}] $ {echo}"]
        body = out_text if out_text else ("(no output)" if not err_text else "")
        if body:
            lines += ["", body]
        if err_text:
            lines += ["", "[stderr]", err_text]

        if timed_out:
            notes.append(f"TIMEOUT after {timeout:g}s: the remote process tree was terminated "
                         f"(pid {remote_pid}) and the channel closed; output above is partial."
                         if remote_pid else
                         f"TIMEOUT after {timeout:g}s: channel closed; output above is partial.")
            if not caps.posix:
                notes.append("Remote shell is not POSIX: the remote process may still be running - verify manually.")
        if orphan:
            notes.append("A remote child kept the channel open after exit; the tree was terminated.")
        hint = _hint(out_text + "\n" + err_text, exit_code)
        if hint:
            notes.append("Hint: " + hint)
        if log_path:
            notes.append(f"Full raw output: {log_path}")

        if notes:
            lines += [""] + [f"[{note}]" for note in notes]
        rc_label = exit_code if exit_code is not None else "unknown"
        lines += ["", f"[exit code: {rc_label} | duration: {duration:.2f}s]"]
        return "\n".join(lines).strip()

    except paramiko.SSHException as exc:
        return f"Error: SSH channel failure: {exc}. If the connection dropped, call ssh_connect again."
    except socket.timeout:
        return "Error: socket timeout while reading the remote channel. Reconnect with ssh_connect if it repeats."
    except Exception as exc:
        return f"Error executing SSH command: {type(exc).__name__}: {exc}"
    finally:
        if channel is not None:
            try:
                channel.close()
            except Exception as error:
                _ignored("tools/ssh_tools.py:977", error)


# ======================================================================================
# TOOLS: SFTP
# ======================================================================================
def _local_path(path: str) -> Path:
    from agent_sim.core.permissions import resolve_file_path
    return Path(resolve_file_path(path, base=get_files_base_path().resolve())).resolve()


def _remote_path(path: str, caps: _Caps) -> str:
    path = str(path).strip()
    if path.startswith("~") and caps.home:
        path = posixpath.join(caps.home, path[1:].lstrip("/"))
    return path


_UPLOAD_DOC = """Upload a local file to the active SSH server over SFTP.
The LOCAL path is validated against the configured project roots; the remote path is on the server.
Existing remote files are NOT overwritten unless overwrite=True. Parent directory must exist remotely.
Args:
  local_path: project-relative path of the file to upload.
  remote_path: absolute (or ~-relative) destination path on the server.
  overwrite: allow replacing an existing remote file (default False).
Returns: transferred bytes, paths and duration, or 'Error: ...'."""

_DOWNLOAD_DOC = """Download a file from the active SSH server over SFTP.
The LOCAL destination is validated against the configured project roots and is not overwritten
unless overwrite=True. Large files are refused above the configured transfer limit.
Args:
  remote_path: absolute (or ~-relative) path on the server.
  local_path: project-relative destination path on this machine.
  overwrite: allow replacing an existing local file (default False).
Returns: transferred bytes, paths and duration, or 'Error: ...'."""


def _sftp_transfer(direction: str, local_path: str, remote_path: str, overwrite: bool) -> str:
    sftp = None
    try:
        client, error = _active()
        if error:
            return error
        with _ssh.lock:
            caps = _ssh.caps
            label = _ssh.label()
        limit_bytes = int(_num("ssh_max_transfer_mb") * 1024 * 1024)

        try:
            local = _local_path(local_path)
        except Exception as exc:
            return f"Error: invalid local path {local_path!r}: {exc}"
        remote = _remote_path(remote_path, caps)
        if not remote:
            return "Error: remote_path must not be empty."

        started = time.monotonic()
        sftp = client.open_sftp()
        sftp.get_channel().settimeout(60)

        if direction == "upload":
            if not local.is_file():
                return f"Error: local file not found: {local}"
            size = local.stat().st_size
            if size > limit_bytes:
                return f"Error: file is {size / 1048576:.1f} MB, limit is {limit_bytes / 1048576:.0f} MB."
            try:
                sftp.stat(remote)
                exists = True
            except IOError:
                exists = False
            if exists and not overwrite:
                return f"Error: remote file already exists: {remote}. Pass overwrite=True to replace it."
            sftp.put(str(local), remote)
            actual = sftp.stat(remote).st_size
            return (f"Uploaded {local} -> [{label}]:{remote}\n"
                    f"[{actual} bytes | duration: {time.monotonic() - started:.2f}s]")

        try:
            stat = sftp.stat(remote)
        except IOError:
            return f"Error: remote file not found: {remote}"
        if stat.st_size and stat.st_size > limit_bytes:
            return (f"Error: remote file is {stat.st_size / 1048576:.1f} MB, "
                    f"limit is {limit_bytes / 1048576:.0f} MB. Compress/split it or read it with tail/grep.")
        if local.exists() and not overwrite:
            return f"Error: local file already exists: {local}. Pass overwrite=True to replace it."
        local.parent.mkdir(parents=True, exist_ok=True)
        sftp.get(remote, str(local))
        actual = local.stat().st_size
        return (f"Downloaded [{label}]:{remote} -> {local}\n"
                f"[{actual} bytes | duration: {time.monotonic() - started:.2f}s]")

    except Exception as exc:
        return f"Error during SFTP {direction}: {type(exc).__name__}: {exc}"
    finally:
        if sftp is not None:
            try:
                sftp.close()
            except Exception as error:
                _ignored("tools/ssh_tools.py:1077", error)


@tool(description=_UPLOAD_DOC)
@require_confirmation(
    "tool.sshUpload",
    title="tool.sshUploadTitle",
    deny_result="The user declined uploading this file.",
)
def ssh_upload_file(local_path: str, remote_path: str, overwrite: bool = False) -> str:
    return _sftp_transfer("upload", local_path, remote_path, overwrite)


@tool(description=_DOWNLOAD_DOC)
@require_confirmation(
    "tool.sshDownload",
    title="tool.sshDownloadTitle",
    deny_result="The user declined downloading this file.",
)
def ssh_download_file(remote_path: str, local_path: str, overwrite: bool = False) -> str:
    return _sftp_transfer("download", remote_path, local_path, overwrite)


__all__ = [
    "ssh_connect", "ssh_run_command", "ssh_disconnect", "ssh_status",
    "ssh_upload_file", "ssh_download_file", "clean_ansi",
]