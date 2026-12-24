"""Console/shell execution tool (LangChain @tool).

Aims:
  * like a real terminal: output in order, the real exit code, UTF-8;
  * never hang: stdin closed, pagers/editors/progress bars off, a hard timeout and a
    guaranteed kill of the whole tree (Job Object / killpg);
  * cheap and readable for the model: ANSI/CLIXML/progress cleaned, head+tail cut,
    the full output in a log file;
  * never kill the agent itself: a guard that knows PowerShell aliases and nested commands.

Optional: pip install psutil (orphaned grandchildren killed exactly, descendants tracked)
"""
from __future__ import annotations

import base64
import html
import locale
import math
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from langchain_core.tools import tool

from agent_sim.core import get_files_base_path
from agent_sim.core.child_env import without_secrets
from agent_sim.core.cmd_allow import skip_cmd_confirmation
from agent_sim.core.command_split import nested_payloads as _nested_payloads, split_top_level as _split_top_level
from agent_sim.core.confirmation import require_confirmation
from agent_sim.core.tool_control import register_tool_process, stop_process_tree
from agent_sim.core.debug import ignored as _ignored

IS_WINDOWS = sys.platform == "win32"

# ======================================================================================
# SETTINGS (every key is optional: what Settings lacks takes the default here)
# ======================================================================================
_DEFAULTS = {
    "command_default_timeout_ms": 120_000,
    "command_max_timeout_ms": 600_000,
    "command_max_output_chars": 24_000,             # the output budget for the model
    "command_capture_limit_bytes": 8 * 1024 * 1024,  # the memory ceiling per stream
    "command_kill_grace_seconds": 3.0,
    "command_merge_stderr": True,                    # as in a real terminal
    "command_guard_enabled": True,
    "command_block_interactive": True,
    "command_reap_orphans": True,                    # finish off surviving children of a foreground command
    "command_log_dir": "",
    "command_log_ttl_hours": 72,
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
# SHELL: pwsh 7 over powershell 5.1; bash over sh
# ======================================================================================
def _detect_shell() -> Tuple[str, str]:
    if IS_WINDOWS:
        # Not shutil.which: it tries every ending Windows knows in every folder, a thousand questions to the disk.
        pwsh = next((path for folder in os.get_exec_path() for ending in (".exe", ".cmd", ".bat")
                     if os.path.isfile(path := os.path.join(folder, "pwsh" + ending))), None)
        if pwsh:
            return pwsh, "pwsh"
        return "powershell", "powershell"
    bash = shutil.which("bash")
    return (bash or "/bin/sh"), ("bash" if bash else "sh")


SHELL_PATH, SHELL_KIND = _detect_shell()
SHELL_LABEL = {
    "pwsh": "PowerShell 7+ (pwsh)",
    "powershell": "Windows PowerShell 5.1 (powershell.exe)",
    "bash": "bash",
    "sh": "POSIX sh",
}[SHELL_KIND]

# ======================================================================================
# DOCUMENTATION FOR THE AGENT
# ======================================================================================
_PS_COMMON = r"""
POWERSHELL RULES:
- The command is passed as -EncodedCommand, so quotes/$/unicode are safe: write normal PowerShell, do NOT escape for Python.
- Always NON-INTERACTIVE: add -Force / -Confirm:$false / -Quiet where applicable. Never launch GUI apps (notepad, explorer, code).
- Objects are not text: pipe complex output to `| Format-List` (fl), `| Format-Table -AutoSize` (ft) or `| ConvertTo-Json -Depth 3`.
- Each call is a FRESH shell: `cd`, `$env:X`, variables and functions do NOT persist. Use the `cwd` / `env` arguments or chain in one command.
- The real exit code of the last native command / cmdlet failure is propagated.
- In Windows PowerShell 5.1 `curl` and `wget` are ALIASES for Invoke-WebRequest, not the real tools. Use `curl.exe` explicitly.
"""

_PS51_ONLY = r"""- `&&` and `||` are NOT supported in PowerShell 5.1. Use `;` for sequencing and `if ($?) { ... }` for conditions.
- The tool already passes -ExecutionPolicy Bypass for this session.
"""

_PWSH_ONLY = r"""- `&&` / `||` ARE supported here (PowerShell 7+); `;` + `if ($?) { ... }` also works.
"""

_UNIX_DOC = r"""
SHELL RULES:
- Non-interactive flags always: `apt-get -y`, `npm install --yes`, `rm -f`, `--no-input`, `--batch`.
- stdin is /dev/null and there is NO TTY: anything asking for a password/confirmation fails or hangs until timeout. `sudo` will not work.
- Each call is a FRESH shell: `cd`, `export`, shell variables do NOT persist. Use the `cwd` / `env` arguments or chain with `&&`.
- Prefer `grep`/`tail`/`head`/`sed -n` over dumping whole files.
"""

_FATAL_WARNING = r"""
FATAL - SELF-PRESERVATION: you ARE a Python process. NEVER kill by generic name (aliases count too):
  BAD:  pkill python | killall python | pkill -f python | taskkill /F /IM python.exe
  BAD:  Get-Process python | Stop-Process | gps python | spps | kill -Name python | ps python | kill
  GOOD: pkill -f "my_server.py"
  GOOD: Get-CimInstance Win32_Process | Where-Object {$_.CommandLine -match 'my_server.py'} | Stop-Process -Force
The tool hard-blocks generic python-kill commands, catastrophic ones (rm -rf /, mkfs, dd of=/dev/sd*,
shutdown, format) and interactive TUI programs. It also inspects nested payloads (bash -c "...",
python -c "...", -EncodedCommand). Do not try to bypass the guard - stop a specific PID instead.
"""

# The longest a background task may run (seconds); also its limit when none is given.
BACKGROUND_MAX_SECONDS = 24 * 3600

_SHARED_RULES = r"""
GIT SAFETY: never change git config; never use push --force, reset --hard, checkout ., restore .,
clean -f, branch -D, --no-verify or --no-gpg-sign unless the human explicitly requested that exact
action. Do not infer permission from the general coding task.

LONG-RUNNING COMMANDS: see "RUN IN THE BACKGROUND" at the top; never append '&' or use Start-Process
to detach. A foreground command's WHOLE tree is killed on timeout, and surviving children are reaped at
the end of the call - a server started in the foreground does not survive.

PARALLELISM: independent read-only calls may run in parallel; keep mutations in their original order.

OUTPUT CONTRACT: you get the echoed command, cwd, cleaned output, an optional [stderr] block and a
footer `[exit code: N | duration: Xs]`. Exit code 0 alone is not proof of success - read the text.
Very long output is truncated (head+tail) and the FULL raw output is saved to a log file whose path is
printed: inspect that file (file tool / grep / Select-String / tail) instead of re-running the command.

SECURITY: cwd is validated against the configured project roots, but this is NOT an OS sandbox -
commands can touch anything the OS account can access. Obfuscated commands (base64 / eval / variable
indirection) are escalated to human confirmation. Never exfiltrate secrets.
"""

_ARGS_DOC = r"""
Args:
  cmd_command: The command to execute (PowerShell or shell syntax, see rules above).
  timeout: Seconds to wait in the foreground. Small (10-20) for a quick "does it start?" probe.
      Values above the max are clamped. Anything that may need more than about a minute: background=True.
  cwd: Optional project-relative working directory; it must already exist (missing dir = error).
  description: Optional, 3-8 words in the user's language saying what the command is for ("Dev server
      for the site", "Run all the tests"). The user sees it beside the command (the chat, the list of
      background commands, the approval card); the command itself is always shown too.
  background: Start the command and return a task_id at once; its output goes to a session-local file.
      For servers/watchers and anything that may take over a minute (see the top). No time limit unless
      timeout is given (at most a day). task_wait(task_id) gives its result like a normal call.
  run_in_background: Same as background.
  wait_for: Background only (it implies background=True): wait until this text appears in the output
      (a case-insensitive regular expression such as "Listening on|ready in"), then return with
      ready=true and the matching line. Returns early with ready=false when the command exits first.
  wait_timeout: Seconds wait_for may wait (default 60, at most 600). The command keeps running after it.
  env: Optional extra environment variables for this call only, e.g. {"NODE_ENV": "production"}.
      A None value removes the variable.
  merge_stderr: True (default) merges stderr into stdout in real chronological order, like a terminal.
      False gives a separate [stderr] block.

Returns:
  Text: echoed command, cwd, cleaned output, exit code and duration; or an "Error: ..." explanation.
"""


# First in the description: models read the start of a long description most carefully, and the
# choice between foreground and background is made before anything else about a command.
_BACKGROUND_RULE = r"""
RUN IN THE BACKGROUND (background=True) when the command
- does not exit by itself: dev/web servers, watchers, `npm run dev`/`start`, a `python app.py` server,
  `docker compose up`, `tail -f`, `ping -t`;
- may take longer than about a minute: installs (npm/pip/apt/choco), full builds, test suites, downloads,
  training or benchmark scripts;
- or runs while you have other work to do (edit files, read docs, start a second service).
It returns a task_id at once and does not block you. When you need its result, call task_wait(task_id):
it blocks exactly like a normal call and returns the same output; task_output(task_id) peeks without
waiting, task_stop(task_id) stops it. Unsure whether it ends within a minute? Use background=True and
then task_wait - you lose nothing, and the call cannot be killed by the foreground timeout.
Starting a server you then use? Add wait_for with the text it prints when ready, e.g.
wait_for="Listening on|ready in|Running on": the call returns once that line appears (or the server
exits), so you never guess a sleep or poll its output.
Use the foreground only for quick commands whose output you need right away.
"""


def _build_doc() -> str:
    default_s = _num("command_default_timeout_ms") / 1000
    max_s = _num("command_max_timeout_ms") / 1000
    limit = int(_num("command_max_output_chars"))
    header = (
        f"Execute a command in {SHELL_LABEL} and return its output, exit code and duration.\n"
        f"Runs non-interactively: stdin closed, no TTY, pagers/colors/progress-bars disabled, UTF-8 enforced.\n"
        f"Foreground timeout: default {default_s:g}s, maximum {max_s:g}s. Output budget: ~{limit} chars "
        f"(then head+tail truncation with a full-output log path).\n"
    )
    body = (_PS_COMMON + (_PWSH_ONLY if SHELL_KIND == "pwsh" else _PS51_ONLY)) if IS_WINDOWS else _UNIX_DOC
    return header + _BACKGROUND_RULE + body + _FATAL_WARNING + _SHARED_RULES + _ARGS_DOC


def _build_args():
    """The parameters with their own descriptions: many models read a parameter's description in the
    schema and not the long text above it; a bare 'background: boolean' was seldom chosen."""
    from pydantic import BaseModel, Field, create_model

    default_s = _num("command_default_timeout_ms") / 1000
    max_s = _num("command_max_timeout_ms") / 1000
    return create_model(
        "run_command",
        __base__=BaseModel,
        cmd_command=(str, Field(description="The command to execute (see the shell rules).")),
        timeout=(Optional[float], Field(None, description=(
            f"Seconds to wait in the foreground (default {default_s:g}, max {max_s:g}). For anything that may "
            "need more than about a minute, use background=True instead of a large timeout."))),
        cwd=(Optional[str], Field(None, description="Project-relative working directory; it must already exist.")),
        description=(Optional[str], Field(None, description=(
            "3-8 words in the user's language: what the command is for, e.g. \"Dev server for the site\". "
            "Shown to the user beside the command; most useful for background and long commands."))),
        background=(bool, Field(False, description=(
            "true: start the command and get a task_id at once, without waiting. Use it for servers and "
            "watchers (they never exit) and for installs, builds, test suites or downloads that may take "
            "over a minute. Then keep working, or call task_wait(task_id) to get its result like a normal call."))),
        run_in_background=(bool, Field(False, description="Same as background.")),
        wait_for=(Optional[str], Field(None, description=(
            "For a server or watcher: the text it prints when it is ready, e.g. \"Listening on|ready in\" "
            "(a case-insensitive regular expression). Implies background=true. The call waits until that "
            "text appears and returns ready=true with the line, or ready=false if the command exits or "
            "wait_timeout passes first. Use it instead of sleeping or polling task_output."))),
        wait_timeout=(Optional[float], Field(None, description=(
            "Seconds wait_for may wait (default 60, max 600). The command keeps running after that."))),
        env=(Optional[Dict[str, str]], Field(None, description=(
            "Extra environment variables for this call only, e.g. {\"NODE_ENV\": \"production\"}."))),
        merge_stderr=(Optional[bool], Field(None, description=(
            "true (default): stderr merged into stdout in order; false: a separate [stderr] block."))),
    )


WINDOWS_DOC = _PS_COMMON + _PS51_ONLY   # names kept for backward compatibility
UNIX_DOC = _UNIX_DOC
DYNAMIC_DOC = _build_doc()
RUN_COMMAND_ARGS = _build_args()
# A foreground command that ran this long is told it could have run in the background.
FOREGROUND_NUDGE_SECONDS = 60

# ======================================================================================
# OUTPUT CLEANUP: ANSI / OSC / CLIXML / \r progress / control characters
# ======================================================================================
_ANSI_RE = re.compile(
    r"\x1b(?:"
    r"\[[0-?]*[ -/]*[@-~]"                  # CSI
    r"|\][^\x07\x1b]*(?:\x07|\x1b\\)"       # OSC (hyperlinks among them)
    r"|[PX^_][^\x1b]*(?:\x1b\\)"            # DCS/SOS/PM/APC
    r"|[@-Z\\-_]"                           # other escapes
    r")"
)
_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_CLIXML_S_RE = re.compile(r"<S\b[^>]*>(.*?)</S>", re.S)
_CLIXML_OBJS_RE = re.compile(r"<Objs\b.*?</Objs>", re.S)
_HEX_ESC_RE = re.compile(r"_x([0-9A-Fa-f]{4})_")


def _unwrap_clixml(text: str) -> str:
    """PowerShell 5.1 sends redirected stderr as CLIXML: unwrapped to text."""
    if "CLIXML" not in text and "<Objs" not in text:
        return text
    parts = _CLIXML_S_RE.findall(text)
    if parts:
        joined = "".join(parts)
        joined = _HEX_ESC_RE.sub(lambda m: chr(int(m.group(1), 16)), joined)
        return html.unescape(joined)
    return _CLIXML_OBJS_RE.sub("", text)


def clean_ansi(text: str) -> str:
    """The whole output cleanup (the name is kept for compatibility)."""
    if not text:
        return ""
    text = _unwrap_clixml(text)
    text = _ANSI_RE.sub("", text).replace("\x1b", "")
    text = text.replace("\r\n", "\n")

    # \r progress (pip/npm/curl): keep only a line's last state
    lines: List[str] = []
    for line in text.split("\n"):
        if "\r" in line:
            segments = [s for s in line.split("\r") if s.strip()]
            line = segments[-1] if segments else ""
        lines.append(line)
    text = _CTRL_RE.sub("", "\n".join(lines))

    # fold the noise: repeated lines in a row and long runs of blank lines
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


def _fallback_encodings() -> List[str]:
    encs: List[str] = []
    if IS_WINDOWS:
        encs += ["cp866", "cp1251"]
    pref = locale.getpreferredencoding(False)
    if pref and pref.lower() not in ("utf-8", "utf8"):
        encs.append(pref)
    return encs


def _decode(raw: bytes) -> str:
    """UTF-8; when it is clearly an OEM/1251 code page (ipconfig, ping, old programs), the encoding is guessed."""
    if not raw:
        return ""
    text = raw.decode("utf-8", errors="replace")
    bad = text.count("\ufffd")
    if bad >= 3 and bad / max(1, len(text)) > 0.002:
        best = text
        for enc in _fallback_encodings():
            try:
                cand = raw.decode(enc)
            except (UnicodeDecodeError, LookupError):
                continue
            if cand.count("\ufffd") < best.count("\ufffd"):
                best = cand
        return best
    return text


# ======================================================================================
# OUTPUT CAPTURE: streamed through read1, with a memory ceiling
# ======================================================================================
class _Capture:
    __slots__ = ("_parts", "_size", "dropped", "limit", "_lock", "_write")

    def __init__(self, limit: int):
        self._parts: List[bytes] = []
        self._size = 0
        self.dropped = 0
        self.limit = limit
        self._lock = threading.Lock()
        self._write = None

    def hand_over(self, write) -> None:
        """What was captured, and all that comes from now on, goes to write()."""
        with self._lock:
            write(b"".join(self._parts))
            self._parts, self._write = [], write

    def feed(self, data: bytes) -> None:
        with self._lock:
            if self._write is not None:
                self._write(data)
                return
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


def _wait(proc: subprocess.Popen, timeout: float) -> bool:
    """Until the command ends; True when the user has sent it to the background first. TimeoutExpired as proc.wait()."""
    from agent_sim.core.tool_control import _current_tool_call
    call, until = _current_tool_call.get(), time.monotonic() + timeout
    if call is None:
        proc.wait(timeout=timeout)
        return False
    call.movable = True
    try:
        while True:
            try:
                proc.wait(timeout=min(0.15, max(0.0, until - time.monotonic())))
                return False
            except subprocess.TimeoutExpired:
                if call.move_requested.is_set():
                    return True
                if time.monotonic() >= until:
                    raise
    finally:
        call.movable = False


def _to_background(proc, caps, readers, let_go, started, label, description, where) -> str:
    """The command goes on as a background task, the same process with the output it has written so far. let_go: what the
    foreground held of it."""
    from agent_sim.core.background_tasks import background_tasks
    from agent_sim.core.tool_results import get_session_dir
    import uuid
    folder = get_session_dir() / "background-tasks"
    folder.mkdir(parents=True, exist_ok=True)
    output, one_at_a_time = folder / (uuid.uuid4().hex[:12] + ".txt"), threading.Lock()
    destination = output.open("ab", buffering=0)

    def write(data: bytes) -> None:
        with one_at_a_time:
            if data and not destination.closed:
                destination.write(data)
    for cap in caps:
        cap.hand_over(write)

    def finish():
        for thread in readers:
            thread.join(timeout=2.0)
        let_go()
        with one_at_a_time:
            destination.close()
    task = background_tasks.adopt(proc, output, BACKGROUND_MAX_SECONDS, label=label, description=description, started=started, finish=finish)
    said = clean_ansi(background_tasks.tail(task, 3000)).strip()
    told = "You will be told automatically when it ends, with its status and last output. " if background_tasks.notifies else ""
    return (f"$ {label if len(label) <= 400 else label[:400] + ' ...[command truncated]'}\n[cwd: {where}]\n\n{said or '(no output yet)'}\n\n"
            f"[The user moved this command to the background after {time.monotonic() - started:.0f}s; it goes on as background task {task.id}. "
            f"Go on with the rest of the work meanwhile. {told}To block until it ends, like a normal call: task_wait(\"{task.id}\"); "
            f"to look in on it: task_output(\"{task.id}\"); to stop it: task_stop(\"{task.id}\").]")


def _pump(pipe, cap: _Capture) -> None:
    """read1() returns the bytes there are at once and never touches the fd itself (no reuse race)."""
    reader = getattr(pipe, "read1", None) or pipe.read
    while True:
        try:
            chunk = reader(65536)
        except (OSError, ValueError):
            return
        if not chunk:
            return
        cap.feed(chunk)


# ======================================================================================
# WINDOWS JOB OBJECT: kills the whole tree at once, with no PID races
# ======================================================================================
def _win_job_assign(proc: subprocess.Popen):
    if not IS_WINDOWS:
        return None
    handle = getattr(proc, "_handle", None)
    if not handle:
        return None
    try:
        import ctypes
        from ctypes import wintypes

        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateJobObjectW.restype = wintypes.HANDLE
        k32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
        k32.SetInformationJobObject.restype = wintypes.BOOL
        k32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        k32.AssignProcess.restype = wintypes.BOOL
        k32.AssignProcess.argtypes = [wintypes.HANDLE, wintypes.HANDLE]

        class IO_COUNTERS(ctypes.Structure):
            _fields_ = [(n, ctypes.c_ulonglong) for n in (
                "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
                "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]

        class BASIC(ctypes.Structure):
            _fields_ = [("PerProcessUserTimeLimit", ctypes.c_longlong),
                        ("PerJobUserTimeLimit", ctypes.c_longlong),
                        ("LimitFlags", wintypes.DWORD),
                        ("MinimumWorkingSetSize", ctypes.c_size_t),
                        ("MaximumWorkingSetSize", ctypes.c_size_t),
                        ("ActiveProcessLimit", wintypes.DWORD),
                        ("Affinity", ctypes.c_size_t),
                        ("PriorityClass", wintypes.DWORD),
                        ("SchedulingClass", wintypes.DWORD)]

        class EXT(ctypes.Structure):
            _fields_ = [("BasicLimitInformation", BASIC), ("IoInfo", IO_COUNTERS),
                        ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                        ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]

        job = k32.CreateJobObjectW(None, None)
        if not job:
            return None
        info = EXT()
        # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE: the children die even if the agent crashes
        info.BasicLimitInformation.LimitFlags = 0x2000 if bool(_cfg("command_reap_orphans")) else 0
        if not k32.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info)):
            k32.CloseHandle(job)
            return None
        if not k32.AssignProcess(job, wintypes.HANDLE(int(handle))):
            k32.CloseHandle(job)
            return None
        return job
    except Exception as error:
        _ignored("tools/console_tools.py:454", error)
        return None


def _win_job_kill(job) -> None:
    try:
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.TerminateJobObject.restype = wintypes.BOOL
        k32.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
        k32.TerminateJobObject(wintypes.HANDLE(int(job)), 1)
    except Exception as error:
        _ignored("tools/console_tools.py:466", error)


def _win_job_close(job) -> None:
    try:
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CloseHandle.restype = wintypes.BOOL
        k32.CloseHandle.argtypes = [wintypes.HANDLE]
        k32.CloseHandle(wintypes.HANDLE(int(job)))
    except Exception as error:
        _ignored("tools/console_tools.py:478", error)


# ======================================================================================
# PROCESS TREE: the pgid is taken BEFOREHAND, plus a tracker of descendants (pid + create_time)
# ======================================================================================
class _ProcHandle:
    __slots__ = ("proc", "pgid", "job", "_known", "_lock", "_stop", "_thread")

    def __init__(self, proc: subprocess.Popen):
        self.proc = proc
        self._known: Dict[int, float] = {}
        self._lock = threading.Lock()
        self.job = _win_job_assign(proc)

        self.pgid: Optional[int] = None
        if not IS_WINDOWS:
            # IMPORTANT: take the pgid before any wait/reap; with start_new_session=True it equals the pid
            try:
                self.pgid = os.getpgid(proc.pid)
            except Exception:
                self.pgid = proc.pid

        try:
            import psutil
            self._remember(proc.pid, psutil.Process(proc.pid).create_time())
        except Exception as error:
            _ignored("tools/console_tools.py:505", error)

        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._watch, daemon=True)
        self._thread.start()

    def _remember(self, pid: int, ctime: float) -> None:
        if pid == os.getpid():
            return
        with self._lock:
            self._known.setdefault(pid, ctime)

    def snapshot(self) -> Dict[int, float]:
        with self._lock:
            return dict(self._known)

    def _watch(self) -> None:
        try:
            import psutil
        except Exception as error:
            _ignored("tools/console_tools.py:525", error)
            return
        while not self._stop.wait(0.4):
            roots = []
            try:
                roots.append(psutil.Process(self.proc.pid))
            except Exception:
                for pid in self.snapshot():   # the parent is reaped: work from the ones already known
                    try:
                        roots.append(psutil.Process(pid))
                    except Exception as error:
                        _ignored("tools/console_tools.py:535", error)
                        continue
            for root in roots:
                try:
                    for child in [root] + root.children(recursive=True):
                        try:
                            self._remember(child.pid, child.create_time())
                        except Exception as error:
                            _ignored("tools/console_tools.py:542", error)
                except Exception as error:
                    _ignored("tools/console_tools.py:544", error)

    def stop_watch(self) -> None:
        self._stop.set()
        try:
            self._thread.join(timeout=0.6)
        except Exception as error:
            _ignored("tools/console_tools.py:551", error)

    def close(self) -> None:
        self.stop_watch()
        if self.job:
            _win_job_close(self.job)   # KILL_ON_JOB_CLOSE finishes off the rest
            self.job = None


def _wait_exit(proc: subprocess.Popen, timeout: float) -> bool:
    try:
        proc.wait(timeout=max(0.0, timeout))
        return True
    except Exception:
        return proc.poll() is not None


def _kill_known(known: Dict[int, float]) -> None:
    """Kill one process, safe from PID reuse (create_time is compared)."""
    try:
        import psutil
    except Exception as error:
        _ignored("tools/console_tools.py:573", error)
        return
    targets = []
    for pid, ctime in known.items():
        if pid == os.getpid():
            continue
        try:
            proc = psutil.Process(pid)
            if abs(proc.create_time() - ctime) < 1.0:
                targets.append(proc)
        except Exception as error:
            _ignored("tools/console_tools.py:583", error)
            continue
    for proc in reversed(targets):
        try:
            proc.kill()
        except Exception as error:
            _ignored("tools/console_tools.py:588", error)


def _kill_tree(handle: _ProcHandle, grace: Optional[float] = None) -> None:
    proc = handle.proc
    grace = _num("command_kill_grace_seconds") if grace is None else grace
    handle.stop_watch()

    # 1) the project's own mechanism, in a watchdog thread so the tool cannot hang
    def _safe_stop():
        try:
            stop_process_tree(proc)
        except Exception as error:
            _ignored("tools/console_tools.py:601", error)

    worker = threading.Thread(target=_safe_stop, daemon=True)
    worker.start()
    worker.join(timeout=grace)

    # 2) Windows: the whole tree at once
    if handle.job:
        _win_job_kill(handle.job)

    # 3) POSIX: the group by the pgid saved beforehand (never our own)
    if not IS_WINDOWS and handle.pgid and handle.pgid > 1 and handle.pgid != os.getpgrp():
        for sig, wait_for in ((signal.SIGTERM, grace), (signal.SIGKILL, 1.0)):
            try:
                os.killpg(handle.pgid, sig)
            except Exception:
                break
            if _wait_exit(proc, wait_for):
                break

    # 4) finish off everyone seen (orphaned grandchildren included)
    _kill_known(handle.snapshot())
    if not _wait_exit(proc, 2.0):
        try:
            proc.kill()
        except Exception as error:
            _ignored("tools/console_tools.py:627", error)


def _reap_leftovers(handle: _ProcHandle) -> int:
    """After a clean exit, leave no orphaned servers behind (the foreground tree belongs to the tool)."""
    if not bool(_cfg("command_reap_orphans")):
        return 0
    known = handle.snapshot()
    root_pid = handle.proc.pid
    living: Dict[int, float] = {}
    try:
        import psutil
    except Exception:
        psutil = None
    if psutil is not None:
        for pid, ctime in known.items():
            if pid == root_pid:
                continue
            try:
                proc = psutil.Process(pid)
                if proc.is_running() and abs(proc.create_time() - ctime) < 1.0:
                    living[pid] = ctime
            except Exception as error:
                _ignored("tools/console_tools.py:650", error)
                continue
    if living:
        _kill_known(living)
    if handle.job:
        _win_job_kill(handle.job)
    # Linux and macOS: the command ran in a session of its own, so whatever is still in its group
    # after a clean exit was left behind by it (`server > log 2>&1 &`), seen in a snapshot or not.
    elif not IS_WINDOWS and handle.pgid and handle.pgid > 1 and handle.pgid != os.getpgrp():
        try:
            os.killpg(handle.pgid, signal.SIGKILL)
        except Exception as error:
            _ignored("tools/console_tools.py:659", error)
    return len(living)


# ======================================================================================
# FULL OUTPUT LOGS (written only when needed: output cut or a timeout)
# ======================================================================================
_pruned = False
_prune_lock = threading.Lock()


def _log_dir() -> Path:
    configured = str(_cfg("command_log_dir") or "")
    base = Path(configured) if configured else Path(tempfile.gettempdir()) / "agent_sim_console"
    base.mkdir(parents=True, exist_ok=True)
    return base


def _prune_logs(base: Path) -> None:
    global _pruned
    with _prune_lock:
        if _pruned:
            return
        _pruned = True
    try:
        cutoff = time.time() - _num("command_log_ttl_hours") * 3600
        for file in base.glob("*.log"):
            try:
                if file.stat().st_mtime < cutoff:
                    file.unlink()
            except OSError:
                pass
    except Exception as error:
        _ignored("tools/console_tools.py:692", error)


def _spill(cmd: str, out_raw: bytes, err_raw: bytes) -> Optional[str]:
    try:
        base = _log_dir()
        _prune_logs(base)
        path = base / f"{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:8]}.log"
        with path.open("wb") as fh:
            fh.write(f"$ {cmd}\n\n".encode("utf-8", "replace"))
            fh.write(out_raw)
            if err_raw:
                fh.write(b"\n\n===== STDERR =====\n")
                fh.write(err_raw)
        return str(path)
    except Exception as error:
        _ignored("tools/console_tools.py:708", error)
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
        info += f". FULL output: {log_path} - inspect that file instead of re-running"
    return head + "\n\n... " + info + "] ...\n\n" + tail


# ======================================================================================
# TOKENIZER: PowerShell-aware (quotes, `escape, ()/[]/{}) instead of shlex
# ======================================================================================
def _statements(cmd: str) -> List[str]:
    """Statements WITHOUT splitting pipelines: filters must stay next to kill."""
    return _split_top_level(cmd, split_pipes=False)


def _first_token(segment: str) -> Tuple[Optional[str], str]:
    text = re.sub(r"^(?:&|\.|\+)\s*", "", segment.strip())
    if not text or text[0] in "$(@":       # dynamic: cannot be read statically
        return None, ""
    match = re.match(r"\"([^\"]+)\"|'([^']+)'|(\S+)", text)
    if not match:
        return None, ""
    token = next(g for g in match.groups() if g is not None)
    name = re.split(r"[\\/]", token)[-1].lower()
    for ext in (".exe", ".com", ".bat", ".cmd"):
        if name.endswith(ext):
            name = name[: -len(ext)]
            break
    return name, text[match.end():].strip()


# ======================================================================================
# GUARD: the agent killing itself, disasters, interactive programs, nested payloads
# ======================================================================================
_PS_ALIASES = {
    "kill": "stop-process", "spps": "stop-process",
    "ps": "get-process", "gps": "get-process",
    "saps": "start-process", "start": "start-process",
    "iex": "invoke-expression",
    "ri": "remove-item", "del": "remove-item", "erase": "remove-item",
    "rd": "remove-item", "rmdir": "remove-item", "rm": "remove-item",
}
_PY = r"python(?:\d(?:\.\d+)?)?(?:\.exe)?\*?"


def _normalize_aliases(cmd: str) -> str:
    low = cmd.lower()
    if IS_WINDOWS:      # on POSIX kill/rm are real commands and must not be mapped
        for alias, canonical in _PS_ALIASES.items():
            low = re.sub(rf"(?<![\w.-]){re.escape(alias)}(?![\w-])", canonical, low)
    return low


def _self_kill_reason(cmd: str) -> Optional[str]:
    for stmt in _statements(cmd):
        low = _normalize_aliases(stmt)
        has_filter = ("commandline" in low) or ("win32_process" in low and "-match" in low)

        # POSIX: pkill / killall
        for match in re.finditer(r"\b(pkill|killall)\b([^;\n]*)", low):
            args = match.group(2).strip()
            if re.search(r"(?:^|\s)-\w*f", args):
                if re.fullmatch(rf"(?:-\w+\s+)*['\"]?{_PY}['\"]?", args) or "agent_sim" in args:
                    return "Generic python/agent_sim pattern for pkill -f kills the agent itself."
            elif re.search(rf"\b{_PY}\b", args):
                return "This kills EVERY python process, including the agent."

        # kill $(pgrep python) / pgrep python | xargs kill / pidof
        if re.search(rf"\b(?:pgrep|pidof)\b[^;\n]*\b{_PY}\b", low) and re.search(r"\bkill\b|xargs", low):
            if not has_filter:
                return "pgrep/pidof python + kill targets the agent too."

        # Stop-Process / taskkill / wmic / CIM / .Kill()
        killish = re.search(r"\bstop-process\b|\btaskkill\b|\binvoke-cimmethod\b|\bwmic\b|\.kill\s*\(", low)
        if killish and not has_filter:
            by_name = (
                re.search(rf"-name\s+['\"]?{_PY}", low)
                or re.search(rf"/im\s+['\"]?{_PY}", low)
                or re.search(rf"\bget-process\b[^;\n]*\b{_PY}\b", low)
                or re.search(rf"\bstop-process\s+['\"]?{_PY}", low)
                or re.search(rf"getprocess(?:es)?byname\s*\(\s*['\"]{_PY}", low)
                or re.search(rf"name\s*=\s*['\"]?{_PY}", low)
                or re.search(rf"\bprocessname\b[^;\n]*{_PY}", low)
            )
            if by_name:
                return ("Name-based python kill terminates the agent. Filter by CommandLine "
                        "(Get-CimInstance Win32_Process) or stop a specific PID.")

        if re.search(r"\bkill\s+(?:-\w+\s+)?-1\b", low):
            return "`kill -1` signals every process on the system."
    return None


_DESTRUCTIVE: List[Tuple[str, str]] = [
    (r"\brm\s+(?:-\w+\s+)*-rf?\s+(?:/|/\*|~|\$home)(?:\s|$)", "rm -rf on a root/home path"),
    (r"\brm\s+[^;\n]*--no-preserve-root", "rm --no-preserve-root"),
    (r"\bmkfs(?:\.\w+)?\b", "filesystem format"),
    (r"\bdd\b[^;\n]*\bof=/dev/(?:sd|nvme|hd|disk)", "raw write to a block device"),
    (r"\b(?:shutdown|reboot|poweroff|halt)\b|\bstop-computer\b|\brestart-computer\b", "host shutdown/reboot"),
    (r"\bformat\s+[a-z]:|\bdiskpart\b", "disk format / partitioning"),
    (r":\(\)\s*\{[^}]*\}\s*;\s*:", "fork bomb"),
    (r"\bchmod\s+-r\s+(?:777|000)\s+/(?:\s|$)", "recursive chmod on /"),
    (r"\bremove-item\b[^;\n]*-recurse[^;\n]*-force[^;\n]*['\"]?[a-z]:\\?['\"]?(?:\s|$)", "recursive delete of a drive root"),
]

_ALWAYS_INTERACTIVE = {
    "vim", "vi", "nano", "emacs", "pico", "less", "more", "htop", "btop", "watch",
    "telnet", "ftp", "read-host", "out-gridview", "get-credential", "pause", "choice",
}
_BARE_INTERACTIVE = {
    "python", "python3", "py", "node", "nodejs", "irb", "php", "mysql", "psql", "sqlite3",
    "redis-cli", "mongo", "mongosh", "bash", "sh", "zsh", "fish", "cmd", "powershell", "pwsh", "ssh",
}


def _interactive_reason(cmd: str, _depth: int = 0) -> Optional[str]:
    for seg in _split_top_level(cmd, split_pipes=True):
        name, rest = _first_token(seg)
        if name:
            if IS_WINDOWS:
                name = _PS_ALIASES.get(name, name)
            if name in _ALWAYS_INTERACTIVE:
                if name in ("top", "htop") and "-b" in rest:
                    continue
                return f"`{name}` needs a TTY / user input; stdin is closed here."
            if name in _BARE_INTERACTIVE and not rest:
                return f"`{name}` without arguments starts an interactive REPL."
            if name == "out-host" and re.search(r"-paging", rest, re.I):
                return "`Out-Host -Paging` waits for keypresses."
            if IS_WINDOWS and name == "timeout":
                return "Windows `timeout` fails with redirected stdin; use Start-Sleep -Seconds N."
            if name == "cmd" and re.search(r"(?:^|\s)/k", rest, re.I):
                return "`cmd /k` keeps an interactive shell open; use `cmd /c`."
        if _depth < 2:      # script blocks: % { vim $_ }, if (...) { nano ... }
            for inner in re.findall(r"\{([^{}]*)\}", seg):
                reason = _interactive_reason(inner, _depth + 1)
                if reason:
                    return reason
    return None


def _guard(cmd: str, _depth: int = 0) -> Optional[str]:
    if not bool(_cfg("command_guard_enabled")):
        return None

    reason = _self_kill_reason(cmd)
    if reason:
        return (f"Error: blocked for self-preservation. {reason} "
                'Use: pkill -f "my_server.py" / Get-CimInstance Win32_Process | '
                "Where-Object {$_.CommandLine -match 'my_server.py'} | Stop-Process -Force")

    for text in (cmd.lower(), _normalize_aliases(cmd)):
        for pattern, label in _DESTRUCTIVE:
            if re.search(pattern, text, re.I):
                return (f"Error: blocked destructive command ({label}). "
                        "Ask the human for explicit confirmation and let them run it manually.")

    if bool(_cfg("command_block_interactive")):
        reason = _interactive_reason(cmd)
        if reason:
            return (f"Error: blocked interactive command. {reason} "
                    "Use a non-interactive form: `python -c ...`, `python script.py`, `top -b -n 1`, "
                    '`ssh host "cmd"`, or read files with the file tool.')

    if _depth < 2:
        for payload in _nested_payloads(cmd):
            nested = _guard(payload, _depth + 1)
            if nested:
                return nested.replace("Error: blocked", "Error: blocked (nested payload)", 1)
    return None


_OBFUSCATION_RE = re.compile(
    r"-(?:e|en|enc|encodedcommand)\s|FromBase64String|\binvoke-expression\b|\biex\b|\beval\b"
    r"|base64\s+(?:-d|--decode)|\$\w+\s*=\s*['\"]?(?:rm|pkill|kill|taskkill)"
    r"|\b(?:bash|sh|python\d?|pwsh|powershell)\s+-c\b", re.I)


def command_needs_human(cmd_command: str, **_kw) -> bool:
    """Ask instead of guessing: anything obfuscated always needs the user's confirmation.

    Used by agent_sim/core/cmd_allow.py (imported lazily, to avoid a cycle):
        from agent_sim.tools.console_tools import command_needs_human
        if command_needs_human(cmd_command): return False
    """
    return bool(_OBFUSCATION_RE.search(cmd_command or ""))


# ======================================================================================
# HINTS FOR THE AGENT ON COMMON FAILURES
# ======================================================================================
_HINTS: List[Tuple[str, str]] = [
    (r"command not found|not recognized as (?:an internal|the name)|CommandNotFoundException",
     "Executable not found: check the name/PATH, or call the project's venv / node_modules/.bin explicitly."),
    (r"ModuleNotFoundError|No module named",
     "Missing dependency for THIS interpreter: use `python -m pip install ...` with the same python you run."),
    (r"EADDRINUSE|address already in use|port is already allocated",
     "Port busy: find the owning PID (netstat -ano / lsof -i) and stop that exact process, or change the port."),
    (r"Permission denied|EACCES|Access is denied",
     "Permission problem: stay inside the project roots, do not escalate."),
    (r"running scripts is disabled|ExecutionPolicy",
     "Script policy: run `powershell -ExecutionPolicy Bypass -File script.ps1`."),
    (r"fatal: not a git repository", "Wrong cwd: pass cwd pointing at the repository root."),
    (r"terminal prompts disabled|could not read Username|Authentication failed",
     "Git wants interactive credentials: ask the human to configure auth, do not retry blindly."),
    (r"No space left on device|ENOSPC", "Disk is full."),
]

_SERVICE_RE = re.compile(
    r"\b(uvicorn|gunicorn|hypercorn|vite|webpack-dev-server|nodemon|flask\s+run|manage\.py\s+runserver|"
    r"npm\s+(?:run\s+)?(?:dev|start|serve)|yarn\s+(?:dev|start)|pnpm\s+(?:dev|start)|next\s+dev|ng\s+serve|"
    r"dotnet\s+(?:run|watch)|cargo\s+run|go\s+run|php\s+artisan\s+serve|docker\s+compose\s+up|"
    r"node\s+\S*(?:server|app|index)\.\w+|python\s+\S*(?:app|server|main|manage)\.py)\b", re.I)


def _hint(text: str, returncode: Optional[int]) -> Optional[str]:
    for pattern, message in _HINTS:
        if re.search(pattern, text, re.I):
            return message
    if returncode == 127:
        return "Exit 127 = command not found."
    return None


# ======================================================================================
# THE CHILD'S ENVIRONMENT: as non-interactive as possible, and UTF-8
# ======================================================================================
# What a host program adds to every command's environment (a desktop app: the proxy the user chose
# for commands, as an address on this computer). Commands only: not the engine's own requests.
COMMAND_ENV: Dict[str, str] = {}
# A PowerShell statement run before each command, for what the environment cannot say there (the
# same proxy for PowerShell's own web requests). Set by the host with COMMAND_ENV.
POWERSHELL_SETUP = ""


def _build_env(extra: Optional[Dict[str, str]]) -> Dict[str, str]:
    env = without_secrets(os.environ)
    env.update({
        "PYTHONUNBUFFERED": "1",
        "PYTHONIOENCODING": "utf-8",
        "PYTHONUTF8": "1",
        "PIP_NO_INPUT": "1",
        "PIP_DISABLE_PIP_VERSION_CHECK": "1",
        "PIP_PROGRESS_BAR": "off",
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_PAGER": "cat",
        "GIT_EDITOR": "true",
        "GIT_MERGE_AUTOEDIT": "no",
        "GCM_INTERACTIVE": "never",
        "PAGER": "cat",
        "LESS": "FRX",
        "TERM": "dumb",
        "NO_COLOR": "1",
        "FORCE_COLOR": "0",
        "CLICOLOR": "0",
        "DEBIAN_FRONTEND": "noninteractive",
        "NPM_CONFIG_UPDATE_NOTIFIER": "false",
        "NPM_CONFIG_FUND": "false",
        "NPM_CONFIG_AUDIT": "false",
        "DOTNET_CLI_TELEMETRY_OPTOUT": "1",
        "DOTNET_NOLOGO": "1",
        "POWERSHELL_UPDATECHECK": "Off",
        "POWERSHELL_TELEMETRY_OPTOUT": "1",
        "HF_HUB_DISABLE_PROGRESS_BARS": "1",
    })
    # CI=1 is deliberately NOT set: Yarn Berry turns on immutable installs and `yarn add` breaks.
    env.update(COMMAND_ENV)
    if extra:
        for key, value in extra.items():
            if value is None:
                env.pop(str(key), None)
            else:
                env[str(key)] = str(value)
    return env


# ======================================================================================
# BUILDING THE SHELL COMMAND
# ======================================================================================
_PS_PREAMBLE = (
    "try { chcp 65001 > $null } catch {}; "
    "$ProgressPreference = 'SilentlyContinue'; "
    "$ErrorActionPreference = 'Continue'; "
    "try { [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false) } catch {}; "
    "try { $OutputEncoding = [Console]::OutputEncoding } catch {};"
)


def _wrap_powershell(cmd: str) -> str:
    # try/catch, and the real exit code carried out (powershell.exe would always return 0)
    return (
        _PS_PREAMBLE + POWERSHELL_SETUP
        + "\ntry {\n" + cmd + "\n} catch {\n"
        + "  try { [Console]::Error.WriteLine(($_ | Out-String).TrimEnd()) } catch { Write-Output $_ };\n"
        + "  exit 1;\n}\n"
        + "if (-not $?) { if ($LASTEXITCODE) { exit $LASTEXITCODE } else { exit 1 } }\n"
        + "exit 0\n"
    )


def _build_args(cmd: str) -> List[str]:
    if IS_WINDOWS:
        encoded = base64.b64encode(_wrap_powershell(cmd).encode("utf-16-le")).decode("ascii")
        if len(encoded) > 28000:      # the Windows command line limit is about 32767 characters
            raise ValueError(
                "command is too long for -EncodedCommand (Windows command-line limit). "
                "Write it to a .ps1 file with the file tool and run: "
                "powershell -ExecutionPolicy Bypass -File script.ps1"
            )
        return [SHELL_PATH, "-NoLogo", "-NoProfile", "-NonInteractive",
                "-ExecutionPolicy", "Bypass", "-OutputFormat", "Text", "-EncodedCommand", encoded]
    if len(cmd.encode("utf-8", "replace")) > 100_000:
        raise ValueError("command is too long; write it to a script file and execute the file instead.")
    return [SHELL_PATH, "-c", cmd]


# A host program's own hold around a command (Workroom Agent's strict locks): enter(argv) gives the
# command to run and what to call when it is over, or raises PermissionError with the words for the agent.
COMMAND_HOLD = {"enter": None}


def _short(path: Path, base: Path) -> str:
    try:
        rel = path.relative_to(base)
        return "." if str(rel) == "." else str(rel)
    except ValueError:
        return str(path)


# ======================================================================================
# THE TOOL
# ======================================================================================
def _shown_command_args(ctx: dict) -> dict:
    """The approval says the time limit the command will really have, not "None": the default for
    a foreground command, a day for one in the background, unless the agent gave its own."""
    if ctx.get("timeout") is None:
        background = ctx.get("background") or ctx.get("run_in_background") or ctx.get("wait_for")
        ctx["timeout"] = BACKGROUND_MAX_SECONDS if background else _num("command_default_timeout_ms") / 1000
    if isinstance(ctx["timeout"], (int, float)):
        ctx["timeout"] = f"{ctx['timeout']:g}"
    return ctx


@tool(description=DYNAMIC_DOC, args_schema=RUN_COMMAND_ARGS)
@require_confirmation(
    "tool.runCommand",
    title="tool.runCommandTitle",
    deny_result="The user declined running this command.",
    skip_if=skip_cmd_confirmation,
    shown=_shown_command_args,
)
def run_command(cmd_command: str, timeout: Optional[float] = None, cwd: Optional[str] = None,
                description: Optional[str] = None, background: bool = False, run_in_background: bool = False,
                env: Optional[Dict[str, str]] = None, merge_stderr: Optional[bool] = None,
                wait_for: Optional[str] = None, wait_timeout: Optional[float] = None) -> str:
    proc: Optional[subprocess.Popen] = None
    handle: Optional[_ProcHandle] = None
    unregister = release = None
    readers: List[threading.Thread] = []
    started = time.monotonic()

    try:
        # ---------- validation ----------
        if not isinstance(cmd_command, str) or not cmd_command.strip():
            return "Error: command must not be empty."
        cmd = cmd_command.strip()

        notes: List[str] = []
        wait_for = str(wait_for).strip() if wait_for is not None else ""
        if wait_for:
            # Waiting for a "ready" line only makes sense for a command that keeps running.
            background = True
            try:
                wait_timeout = 60.0 if wait_timeout is None else float(wait_timeout)
            except (TypeError, ValueError):
                return "Error: wait_timeout must be a number of seconds."
            if not math.isfinite(wait_timeout) or wait_timeout <= 0:
                return "Error: wait_timeout must be a positive number of seconds (max 600)."
            wait_timeout = min(wait_timeout, 600.0)
        max_s = _num("command_max_timeout_ms") / 1000
        if background or run_in_background:
            # A background task is for work longer than a call may take: no limit unless asked,
            # and at most a day; it still ends with task_stop or with the session.
            max_s = BACKGROUND_MAX_SECONDS
            if timeout is None:
                timeout = BACKGROUND_MAX_SECONDS
        if timeout is None:
            timeout = _num("command_default_timeout_ms") / 1000
        if isinstance(timeout, str):
            try:
                timeout = float(timeout)
            except ValueError:
                return "Error: timeout must be a number of seconds."
        if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) \
                or not math.isfinite(timeout) or timeout <= 0:
            return f"Error: timeout must be a positive number of seconds (max {max_s:g})."
        if timeout > max_s:
            notes.append(f"timeout clamped to {max_s:g}s (requested {timeout:g}s); use background=True for longer work.")
            timeout = max_s

        blocked = _guard(cmd)
        if blocked:
            return blocked

        if env is not None and not isinstance(env, dict):
            return 'Error: env must be an object like {"NAME": "value"}.'

        base_dir = get_files_base_path().resolve()
        from agent_sim.core.permissions import resolve_file_path
        try:
            work_dir = Path(resolve_file_path(cwd or ".", base=base_dir)).resolve()
        except Exception as exc:
            return f"Error: invalid cwd {cwd!r}: {exc}"
        if not work_dir.exists():
            return f"Error: command working directory does not exist: {work_dir}"
        if not work_dir.is_dir():
            return f"Error: cwd is not a directory: {work_dir}"

        merge = bool(_cfg("command_merge_stderr")) if merge_stderr is None else bool(merge_stderr)
        child_env = _build_env(env)
        try:
            args = _build_args(cmd)
        except ValueError as exc:
            return f"Error: {exc}"

        popen_kwargs = {
            "stdout": subprocess.PIPE,
            "stderr": subprocess.STDOUT if merge else subprocess.PIPE,
            "cwd": str(work_dir),
            "stdin": subprocess.DEVNULL,
            "env": child_env,
        }
        if IS_WINDOWS:
            popen_kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
        else:
            popen_kwargs["start_new_session"] = True   # a process group of its own -> killpg

        if COMMAND_HOLD["enter"] is not None:
            try:
                args, release = COMMAND_HOLD["enter"](args)
            except PermissionError as exc:
                return f"Error: {exc}"

        # ---------- background mode: the background_tasks contract kept exactly ----------
        if background or run_in_background:
            from agent_sim.core.background_tasks import background_tasks
            bg_kwargs = dict(popen_kwargs)
            bg_kwargs["stderr"] = subprocess.PIPE      # that module expects stderr apart
            bg_kwargs.update(text=True, encoding="utf-8", errors="replace")
            started_task = background_tasks.start(args, bg_kwargs, timeout, label=cmd_command,
                                                  description=str(description or "").strip())
            import json
            begun = None if started_task.startswith("Error") else background_tasks.tasks.get(json.loads(started_task)["task_id"])
            if release is not None and begun is not None:
                over, release = release, None  # it lasts as long as the command does
                threading.Thread(target=lambda: (begun.done.wait(), over()), daemon=True).start()
            if not wait_for or started_task.startswith("Error"):
                return started_task
            info = json.loads(started_task)
            waited = background_tasks.wait_for(info["task_id"], wait_for, wait_timeout)
            task = background_tasks.tasks.get(info["task_id"])
            info.update(wait_for=wait_for, **waited, status=task.status if task else info.get("status"))
            if task is not None:
                info["output_tail"] = background_tasks.tail(task, 3000)
            info["note"] = (("Ready: the text appeared. The command keeps running in the background; "
                             "task_output(task_id) shows more, task_stop(task_id) stops it.") if waited.get("ready") else
                            ("Not ready: read output_tail for the reason. " +
                             ("The command keeps running; task_wait or task_output follow it."
                              if task is not None and not task.done.is_set() else "The command has ended.")))
            return json.dumps(info, ensure_ascii=False)

        # ---------- start ----------
        try:
            proc = subprocess.Popen(args, **popen_kwargs)
        except FileNotFoundError as exc:
            return f"Error: shell executable not found ({SHELL_PATH}): {exc}"
        except Exception as exc:
            return f"Error: failed to start command: {exc}"

        handle = _ProcHandle(proc)     # pgid / Job Object / tracker: before any wait
        try:
            unregister = register_tool_process(proc)
        except Exception:
            unregister = None

        cap_limit = int(_num("command_capture_limit_bytes"))
        out_cap, err_cap = _Capture(cap_limit), _Capture(cap_limit)
        for pipe, cap in ((proc.stdout, out_cap), (proc.stderr, err_cap)):
            if pipe is None:
                continue
            thread = threading.Thread(target=_pump, args=(pipe, cap), daemon=True)
            thread.start()
            readers.append(thread)

        timed_out = False
        orphan_pipes = False
        try:
            if _wait(proc, timeout):      # safe: the threads already drain the pipes
                kept, kept_handle, over = proc, handle, release

                def let_go():
                    for pipe in (kept.stdout, kept.stderr):
                        if pipe is not None:
                            pipe.close()
                    kept_handle.close()
                    if over is not None:
                        over()
                reply = _to_background(proc, [out_cap] if merge else [out_cap, err_cap], readers, let_go, started, cmd, description, _short(work_dir, base_dir))
                proc = handle = release = None  # the task's from here on
                return reply
        except subprocess.TimeoutExpired:
            timed_out = True
            _kill_tree(handle)

        for thread in readers:
            thread.join(timeout=2.0)
        if any(t.is_alive() for t in readers):
            # the process exited but a grandchild holds the pipe (typical of wrapper scripts)
            orphan_pipes = True
            _kill_tree(handle)
            for thread in readers:
                thread.join(timeout=2.0)

        leftover = _reap_leftovers(handle)
        returncode = proc.poll()
        duration = time.monotonic() - started

        # ---------- reading the output ----------
        out_raw, err_raw = out_cap.raw(), err_cap.raw()
        out_text = clean_ansi(_decode(out_raw))
        err_text = clean_ansi(_decode(err_raw))
        dropped = out_cap.dropped + err_cap.dropped

        budget = int(_num("command_max_output_chars"))
        need_log = bool(timed_out or dropped or len(out_text) + len(err_text) > budget)
        log_path = _spill(cmd, out_raw, err_raw) if need_log else None

        err_budget = min(len(err_text), max(1000, budget // 4))
        err_text = _truncate(err_text, err_budget, log_path, err_cap.dropped)
        out_text = _truncate(out_text, max(1000, budget - len(err_text)), log_path, out_cap.dropped)

        # ---------- building the answer ----------
        cmd_echo = cmd if len(cmd) <= 400 else cmd[:400] + " ...[command truncated]"
        lines = [f"$ {cmd_echo}", f"[cwd: {_short(work_dir, base_dir)}]"]
        body = out_text if out_text else ("(no output)" if not err_text else "")
        if body:
            lines += ["", body]
        if err_text:
            lines += ["", "[stderr]", err_text]

        if timed_out:
            notes.append(f"TIMEOUT after {timeout:g}s: the whole process tree was killed; output above is partial.")
            if _SERVICE_RE.search(cmd):
                notes.append("This looks like a long-running service: re-run it with background=True and use task_output(task_id).")
            else:
                notes.append("Re-run it with background=True, then task_wait(task_id): a background task has no such time limit.")
        elif duration >= FOREGROUND_NUDGE_SECONDS:
            notes.append(f"This command held you for {duration:.0f}s. Next time start a command like this with "
                         "background=True: you keep working meanwhile, and task_wait(task_id) gives the same result when you need it.")
        if orphan_pipes:
            notes.append("Child processes kept the output pipe open after exit; they were killed too.")
        if leftover:
            notes.append(f"{leftover} leftover child process(es) were terminated; use background=True to keep services alive.")
        hint = _hint(out_text + "\n" + err_text, returncode)
        if hint:
            notes.append("Hint: " + hint)
        if log_path:
            notes.append(f"Full raw output: {log_path}")

        if notes:
            lines += [""] + [f"[{note}]" for note in notes]
        rc_label = returncode if returncode is not None else "unknown"
        lines += ["", f"[exit code: {rc_label} | duration: {duration:.2f}s]"]
        return "\n".join(lines).strip()

    except KeyboardInterrupt:
        if handle is not None:
            _kill_tree(handle)
        elif proc is not None and proc.poll() is None:
            try:
                proc.kill()
            except Exception as error:
                _ignored("tools/console_tools.py:1320", error)
        return "Error: execution cancelled by user; process tree killed."
    except Exception as exc:
        if handle is not None:
            _kill_tree(handle)
        elif proc is not None and proc.poll() is None:
            try:
                proc.kill()
            except Exception as error:
                _ignored("tools/console_tools.py:1329", error)
        return f"Error: {type(exc).__name__}: {exc}"
    finally:
        if release is not None:
            release()
        if proc is not None:
            for pipe in (proc.stdout, proc.stderr):
                try:
                    if pipe is not None:
                        pipe.close()
                except Exception as error:
                    _ignored("tools/console_tools.py:1338", error)
        if unregister is not None:
            try:
                unregister()      # unregister ONLY after it finished or was killed
            except Exception as error:
                _ignored("tools/console_tools.py:1343", error)
        if handle is not None:
            try:
                handle.close()
            except Exception as error:
                _ignored("tools/console_tools.py:1348", error)