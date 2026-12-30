"""The chat's console (Settings -> Console): a shell kept running for the chat, shared by the user
and the agent.

The user types commands into the console's tab; the agent runs commands there with terminal_run
and reads it with terminal_read, and sees what the user ran with the next message. One shell
process per chat keeps its state (the current folder, variables) between commands. Commands run
one at a time: the shell reads one request line, runs the command and prints an end marker with
the exit code and the current folder. While a command runs, a line the user types goes to that
command's input (a program that asks for something).

PowerShell (Windows PowerShell or pwsh) runs a small loop script; elsewhere bash does. Nothing
here imports Qt: the app hands events over to its own thread.
"""
from __future__ import annotations

import base64
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import threading
import time
import uuid

from agent_sim.core.child_env import without_secrets

MARK = "\x01END "
OUTPUT_KEPT = 200_000  # characters kept of one command's output
ENTRIES_KEPT = 300

# One request per line: {"id": ..., "code": base64 of the command}. The command runs in the loop's
# own scope, so variables and the current folder carry over; its output streams line by line.
POWERSHELL_LOOP = r"""
$ErrorActionPreference = 'Continue'
$ProgressPreference = 'SilentlyContinue'
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch {}
try { [Console]::InputEncoding = [System.Text.Encoding]::UTF8 } catch {}
$OutputEncoding = [System.Text.Encoding]::UTF8
$__mark = [string][char]1 + 'END '
while ($true) {
  $__line = [Console]::In.ReadLine()
  if ($null -eq $__line) { break }
  try { $__request = $__line | ConvertFrom-Json } catch { continue }
  $__code = [System.Text.Encoding]::UTF8.GetString([System.Convert]::FromBase64String($__request.code))
  if ($__request.told) {
    try { . ([scriptblock]::Create([System.Text.Encoding]::UTF8.GetString([System.Convert]::FromBase64String($__request.told)))) | Out-Null } catch {}
  }
  $global:LASTEXITCODE = 0
  $__errors = $Error.Count
  $__failed = $false
  try {
    . ([scriptblock]::Create($__code)) 2>&1 | ForEach-Object {
      if ($_ -is [System.Management.Automation.ErrorRecord]) {
        if ("$($_.FullyQualifiedErrorId)" -like 'NativeCommandError*') { $_.ToString() }
        elseif ($_.InvocationInfo -and $_.InvocationInfo.MyCommand) { "$($_.InvocationInfo.MyCommand) : $($_.ToString())" }
        else { $_.ToString() }
      } else { $_ }
    } | Out-String -Stream -Width 200 | ForEach-Object { [Console]::Out.WriteLine($_.TrimEnd()); [Console]::Out.Flush() }
  } catch {
    [Console]::Out.WriteLine(($_.ToString()).TrimEnd())
    $__failed = $true
  }
  # A program's own error output is not a failure; its exit code says.
  $__new = $Error.Count - $__errors
  if ($__new -gt 0) {
    $__real = @($Error | Select-Object -First $__new | Where-Object { "$($_.FullyQualifiedErrorId)" -notlike 'NativeCommandError*' })
    if ($__real.Count -gt 0) { $__failed = $true }
  }
  $__exit = if ($global:LASTEXITCODE) { $global:LASTEXITCODE } elseif ($__failed) { 1 } else { 0 }
  [Console]::Out.WriteLine($__mark + $__request.id + ' ' + $__exit + ' ' + (Get-Location).Path)
  [Console]::Out.Flush()
}
"""
BASH_LOOP = r"""
while IFS= read -r __line; do
  __id=${__line%% *}
  __code=$(printf '%s' "${__line#* }" | base64 --decode 2>/dev/null)
  eval "$__code" 2>&1
  __status=$?
  printf '\001END %s %s %s\n' "$__id" "$__status" "$PWD"
done
"""


def shell_command(kind="auto"):
    """The program and arguments for the console's shell: (argv, family)."""
    if kind in {"auto", "powershell", "pwsh"}:
        names = (["powershell", "pwsh"] if os.name == "nt" else ["pwsh"]) if kind == "auto" else [kind]
        for name in names:
            found = shutil.which(name)
            if found:
                return [found, "-NoLogo", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                        "-Command", POWERSHELL_LOOP], "powershell"
        if kind != "auto":
            raise OSError(f"{kind} was not found")
    found = shutil.which("bash") or shutil.which("sh")
    if not found:
        raise OSError("No shell was found for the console")
    return [found, "-c", BASH_LOOP], "bash"


# Added to a console's environment: the proxy chosen for commands, as an address on this computer
# (sim_gui/services/proxies.py), and what PowerShell runs for it besides. The app sets both; no login
# is ever in them. A shell already open takes a change with its next command.
EXTRA_ENV: dict = {}
SETUP = ""
NO_SETUP = "try { [Net.WebRequest]::DefaultWebProxy = [Net.WebRequest]::GetSystemWebProxy() } catch {}"


def encoded(text):
    return base64.b64encode(text.encode("utf-8")).decode("ascii")


class Terminal:
    def __init__(self, cwd, shell="auto", on_event=None, own=None):
        """own(): the (environment, setup) of this console in place of EXTRA_ENV and SETUP, or None."""
        self.cwd = str(Path(cwd))
        self.shell = shell
        self.own = own or (lambda: None)
        self.on_event = on_event or (lambda event: None)
        self.lock = threading.RLock()
        self.process = None
        self.family = ""
        self.entries = []
        self.went = []  # those the agent was told of with the last message
        self.queue = []
        self.current = None
        self.generation = 0
        self.told = ({}, "")  # the EXTRA_ENV and SETUP the shell has

    def surroundings(self) -> tuple[dict, str]:
        return self.own() or (EXTRA_ENV, SETUP)

    # -- the shell process ------------------------------------------------------------------------
    def start(self):
        with self.lock:
            if self.process is not None and self.process.poll() is None:
                return
            argv, self.family = shell_command(self.shell)
            flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
            # The app's own credentials (AGENT_SIM_API_KEY and the like) stay out: the agent types
            # here too, and printing the environment would show them.
            environment = without_secrets(os.environ)
            environment.update({"PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1", "TERM": "dumb", "NO_COLOR": "1"})
            extra, _setup = self.surroundings()
            environment.update(extra)  # the proxy chosen for commands (Settings -> Proxies)
            self.told = (dict(extra), "")
            self.process = subprocess.Popen(argv, cwd=self.cwd if Path(self.cwd).is_dir() else None,
                                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                            bufsize=0, creationflags=flags, env=environment,
                                            start_new_session=os.name != "nt")
            self.generation += 1
            threading.Thread(target=self.read, args=(self.process, self.generation), daemon=True,
                             name="console-reader").start()

    def alive(self):
        return self.process is not None and self.process.poll() is None

    def read(self, process, generation):
        decoder = __import__("codecs").getincrementaldecoder("utf-8")(errors="replace")
        pending = ""
        stream = process.stdout
        while True:
            try:
                data = stream.read1(65536) if hasattr(stream, "read1") else os.read(stream.fileno(), 65536)
            except (OSError, ValueError):
                data = b""
            if not data or generation != self.generation:
                break  # a shell that was replaced: what it still prints is no newer command's output
            pending += decoder.decode(data)
            pending = self.consume(pending)
        if pending:
            self.consume(pending + "\n")
        with self.lock:
            if generation != self.generation:
                return  # a stopped shell: its replacement carries on
            entry, self.current = self.current, None
            self.process = None
        if entry is not None:
            self.finish(entry, None, note="The console's shell ended.")
        self.on_event({"kind": "exited"})
        self.next()  # a command still queued starts a new shell

    def consume(self, text):
        """Hand the output on; an end marker closes the running command. Returns what waits for more."""
        while text:
            at = text.find(MARK)
            if at < 0:
                # A marker may be split between reads: hold back a tail that could start one.
                hold = next((size for size in range(min(len(MARK), len(text)), 0, -1) if MARK.startswith(text[-size:])), 0)
                ready, text = (text[:-hold], text[-hold:]) if hold else (text, "")
                self.output(ready)
                return text
            self.output(text[:at])
            end = text.find("\n", at)
            if end < 0:
                return text[at:]
            line, text = text[at + len(MARK):end].rstrip("\r"), text[end + 1:]
            identifier, _, rest = line.partition(" ")
            code, _, folder = rest.partition(" ")
            with self.lock:
                entry = self.current if self.current and self.current["id"] == identifier else None
                if entry is not None:
                    self.current = None
                if folder:
                    self.cwd = folder
            if entry is not None:
                self.finish(entry, int(code) if code.lstrip("-").isdigit() else None)
            self.next()
        return ""

    def output(self, text):
        if not text:
            return
        with self.lock:
            entry = self.current
            if entry is None:
                return
            entry["output"] = (entry["output"] + text)[-OUTPUT_KEPT:]
        self.on_event({"kind": "output", "id": entry["id"], "text": text})

    def finish(self, entry, code, note=""):
        entry.update(exit=code, ended=time.time(), cwd_after=self.cwd)
        if note:
            entry["output"] += ("\n" if entry["output"] and not entry["output"].endswith("\n") else "") + note + "\n"
            self.on_event({"kind": "output", "id": entry["id"], "text": note + "\n"})
        self.on_event({"kind": "end", "id": entry["id"], "exit": code, "cwd": self.cwd})
        entry["done"].set()

    # -- commands -----------------------------------------------------------------------------------
    def run(self, command, source="user"):
        """Queue a command; returns its entry (with a "done" event to wait on)."""
        command = str(command or "").rstrip()
        entry = {"id": uuid.uuid4().hex[:12], "source": source if source in {"user", "agent"} else "user",
                 "command": command, "output": "", "exit": None, "started": None, "ended": None,
                 "cwd": self.cwd, "done": threading.Event()}
        with self.lock:
            self.entries.append(entry)
            if len(self.entries) > ENTRIES_KEPT:
                del self.entries[: len(self.entries) - ENTRIES_KEPT]
            self.queue.append(entry)
        self.on_event({"kind": "queued", "entry": self.public(entry)})
        self.next()
        return entry

    def changes(self):
        """What the shell has yet to be told of EXTRA_ENV and SETUP, as statements before a command."""
        extra, now = self.surroundings()
        (env, setup), self.told = self.told, (dict(extra), now)
        wanted = {name: extra.get(name, os.environ.get(name)) for name in {**env, **extra} if env.get(name) != extra.get(name)}
        if self.family == "powershell":
            lines = [f"Remove-Item Env:{name} -ErrorAction Ignore" for name, value in wanted.items() if value is None]
            lines += ["$env:" + name + " = '" + value.replace("'", "''") + "'" for name, value in wanted.items() if value is not None]
            if setup != now:
                lines.append(now or NO_SETUP)
            return "; ".join(lines)
        return "; ".join(f"unset {name}" if value is None else f"export {name}={shlex.quote(value)}" for name, value in wanted.items())

    def next(self):
        with self.lock:
            if self.current is not None or not self.queue:
                return
            try:
                self.start()
            except OSError as exc:
                entry = self.queue.pop(0)
                entry["output"] = str(exc) + "\n"
                self.finish(entry, None)
                return
            entry = self.queue.pop(0)
            self.current = entry
            entry["started"], entry["cwd"] = time.time(), self.cwd
            told, command = self.changes(), entry["command"]
            if self.family == "powershell":
                # PowerShell runs nothing of a block that does not parse: what it is told goes on its own.
                line = json.dumps({"id": entry["id"], "code": encoded(command), "told": encoded(told)}) + "\n"
            else:
                line = f"{entry['id']} {encoded(chr(10).join(filter(None, (told, command))))}\n"
            process = self.process
        self.on_event({"kind": "start", "id": entry["id"], "cwd": entry["cwd"]})
        try:
            process.stdin.write(line.encode("utf-8"))
            process.stdin.flush()
        except (OSError, ValueError):
            pass  # the reader sees the shell end

    def send_input(self, text):
        """A line for the command that runs now (a program that reads its input)."""
        with self.lock:
            process, entry = self.process, self.current
        if process is None or entry is None:
            return False
        try:
            process.stdin.write((str(text) + "\n").encode("utf-8"))
            process.stdin.flush()
        except (OSError, ValueError):
            return False
        with self.lock:
            entry["output"] = (entry["output"] + str(text) + "\n")[-OUTPUT_KEPT:]
        self.on_event({"kind": "output", "id": entry["id"], "text": str(text) + "\n", "input": True})
        return True

    def stop(self, note="Stopped: the console's shell was restarted (its variables are gone; the folder is kept)."):
        """End the running command (and anything queued) by restarting the shell."""
        with self.lock:
            process, entry, queued = self.process, self.current, list(self.queue)
            self.process, self.current, self.queue = None, None, []
            self.generation += 1
        if process is not None:
            kill_tree(process)
        for item in ([entry] if entry else []) + queued:
            self.finish(item, None, note=note)
        self.on_event({"kind": "reset"})

    def close(self):
        with self.lock:
            process, self.process = self.process, None
            self.generation += 1
            waiting = ([self.current] if self.current else []) + self.queue
            self.current, self.queue = None, []
        for entry in waiting:
            entry["done"].set()
        if process is not None:
            kill_tree(process)

    def clear(self):
        with self.lock:
            self.entries = [entry for entry in self.entries if entry is self.current or entry in self.queue]

    # -- what the page and the agent see ------------------------------------------------------------
    @staticmethod
    def public(entry):
        return {key: entry.get(key) for key in ("id", "source", "command", "output", "exit", "started", "ended", "cwd", "cwd_after")}

    def view(self):
        with self.lock:
            return {"cwd": self.cwd, "family": self.family or ("powershell" if os.name == "nt" else "bash"),
                    "running": self.current["id"] if self.current else None, "alive": self.alive(),
                    "entries": [self.public(entry) for entry in self.entries[-ENTRIES_KEPT:]]}

    def prompt(self, folder):
        return ("PS " + folder + ">") if (self.family or ("powershell" if os.name == "nt" else "")) == "powershell" else folder + " $"

    def text_of(self, entry, limit):
        output = entry["output"]
        if len(output) > limit:
            output = f"… ({len(output) - limit} characters before this are left out)\n" + output[-limit:]
        status = ("still running" if entry["ended"] is None else
                  "exit " + str(entry["exit"]) if entry["exit"] is not None else "stopped")
        who = "" if entry["source"] == "user" else "  [you, the agent]"
        return f"{self.prompt(entry['cwd'])} {entry['command']}{who}\n{output.rstrip()}\n[{status}]"

    def transcript(self, lines=80, limit=20000):
        """The console as it looks now, newest last: for terminal_read."""
        with self.lock:
            entries = list(self.entries)
        blocks, used = [], 0
        for entry in reversed(entries):
            block = self.text_of(entry, max(500, limit // 4))
            if used + len(block) > limit and blocks:
                break
            blocks.append(block)
            used += len(block)
        text = "\n\n".join(reversed(blocks))
        rows = text.splitlines()
        if lines and len(rows) > lines:
            rows = ["…"] + rows[-lines:]
        return "\n".join(rows) if rows else "The console is empty: nothing has run there yet."

    def untell(self):
        with self.lock:
            for entry in self.went:
                entry["told"] = False
            self.went = []

    def unseen(self, limit=6000):
        """What the user ran since the agent was last told, for the user's next message; "" if nothing."""
        with self.lock:
            fresh = [entry for entry in self.entries
                     if entry["source"] == "user" and entry["ended"] is not None and not entry.get("told")]
            for entry in fresh:
                entry["told"] = True
            self.went = fresh
        if not fresh:
            return ""
        blocks, budget = [], limit
        for entry in reversed(fresh):
            block = self.text_of(entry, max(300, budget // max(1, len(fresh))))
            if len(block) > budget and blocks:
                break
            blocks.append(block[:budget])
            budget -= len(block)
        return "\n\n".join(reversed(blocks))


def kill_tree(process):
    if os.name == "nt":
        try:
            subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True, timeout=5,
                           creationflags=subprocess.CREATE_NO_WINDOW)
        except (OSError, subprocess.TimeoutExpired):
            pass
    else:
        # The shell runs in a session of its own: the whole group goes, the command it runs as well,
        # not the shell alone (which left the command running, its output landing on the next one).
        import signal
        try:
            os.killpg(os.getpgid(process.pid), signal.SIGKILL)
        except (OSError, ProcessLookupError):
            pass
    try:
        process.kill()
    except OSError:
        pass
    for stream in (process.stdin, process.stdout):
        try:
            stream.close()
        except (OSError, ValueError, AttributeError):
            pass
