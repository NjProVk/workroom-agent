"""Owned background shell tasks with disk output and bounded retrieval."""
from __future__ import annotations

from dataclasses import dataclass, field
import json
from pathlib import Path
import subprocess
import threading
import time
import uuid

from langchain_core.tools import tool

from agent_sim.core.tool_control import stop_process_tree
from agent_sim.core.debug import ignored as _ignored


@dataclass
class BackgroundTask:
    id: str
    process: subprocess.Popen
    output: Path
    timeout: float
    started: float = field(default_factory=time.monotonic)
    status: str = "running"
    error: str = ""
    done: threading.Event = field(default_factory=threading.Event)
    label: str = ""
    # What the command is for, in the agent's words, for the user ("Dev server for the site").
    description: str = ""
    # The agent already has the result (task_wait, or task_output after it ended): no notice.
    delivered: bool = False
    waiting: int = 0
    # The person let it go on after the program that started it.
    kept: bool = False
    # Its output showed the line it was waited for: a server that is ready, which has no end of its own.
    serves: bool = False
    # A command that began in the foreground: what is to be let go of once it has ended, its last output first.
    finish: object = None


class BackgroundTaskManager:
    def __init__(self):
        self.tasks: dict[str, BackgroundTask] = {}
        self._lock = threading.RLock()
        # Called with the task when it ends, from the task's own thread. A host that tells the
        # agent about finished tasks registers here and sets notifies.
        self.listeners = []
        self.notifies = False

    def notice(self, task: BackgroundTask, max_chars: int = 3000) -> str:
        """What the agent is told when a task it started in the background has ended."""
        try:
            with task.output.open("rb") as source:
                source.seek(0, 2)
                length = source.tell()
                source.seek(max(0, length - max_chars * 4))
                tail = source.read().decode("utf-8", errors="replace")[-max_chars:].strip()
        except OSError:
            tail = ""
        code = task.process.poll()
        return (f"[Background task {task.id} has finished: {task.status}"
                + (f", exit code {code}" if code is not None else "")
                + f", after {round(time.monotonic() - task.started)}s.\n"
                + (f"Command: {task.label}\n" if task.label else "")
                + ("Last output:\n" + tail + "\n" if tail else "No output.\n")
                + f"Full output: task_output(\"{task.id}\") or the file {task.output}]")

    def start(self, command, kwargs: dict, timeout: float, label: str = "", description: str = "") -> str:
        from agent_sim.core.tool_results import get_session_dir

        with self._lock:
            running = sum(not task.done.is_set() for task in self.tasks.values())
            if running >= 20:
                return "Error: background task limit (20) reached; stop or wait for an existing task."
            identifier = uuid.uuid4().hex[:12]
            output_dir = get_session_dir() / "background-tasks"
            output_dir.mkdir(parents=True, exist_ok=True)
            output_path = output_dir / (identifier + ".txt")
            options = dict(kwargs)
            options.update(stdout=None, stderr=subprocess.STDOUT)
            with output_path.open("wb") as destination:
                options["stdout"] = destination
                process = subprocess.Popen(command, **options)
            task = BackgroundTask(identifier, process, output_path, timeout, label=str(label or "")[:500],
                                  description=" ".join(str(description or "").split())[:120])
            self.tasks[identifier] = task
            threading.Thread(target=self._monitor, args=(task,), daemon=True,
                             name="agent-sim-task-" + identifier).start()
            note = ("It runs on while you work. " + ("You will be told automatically when it ends, with its status "
                    "and last output. " if self.notifies else "")
                    + "To block until it ends, like a normal call, use task_wait(task_id); to look in on it, "
                    "task_output(task_id); to stop it, task_stop(task_id).")
            return json.dumps({"task_id": identifier, "status": task.status, "output_file": str(output_path),
                               "timeout_seconds": timeout, "note": note})

    def adopt(self, process, output: Path, timeout: float, label: str = "", description: str = "", started: float | None = None, finish=None) -> BackgroundTask:
        """A command that ran in the foreground goes on here: the same process, whose output is written to this file by
        whoever read it so far. finish: called once it has ended, before anybody is told."""
        task = BackgroundTask(output.stem, process, output, timeout, label=str(label or "")[:500], description=" ".join(str(description or "").split())[:120], finish=finish)
        if started is not None:
            task.started = started
        with self._lock:
            self.tasks[task.id] = task
        threading.Thread(target=self._monitor, args=(task,), daemon=True, name="agent-sim-task-" + task.id).start()
        return task

    def _monitor(self, task: BackgroundTask) -> None:
        try:
            task.process.wait(timeout=task.timeout)
            with self._lock:
                if task.status == "running":
                    task.status = "completed" if task.process.returncode == 0 else "error"
        except subprocess.TimeoutExpired:
            with self._lock:
                task.status = "timeout"
            try:
                stop_process_tree(task.process)
            except Exception as exc:
                task.error = str(exc)
        except Exception as exc:
            task.status, task.error = "error", str(exc)
        finally:
            if task.finish is not None:
                try:
                    task.finish()
                except Exception as error:
                    _ignored("core/background_tasks.py:finish", error)
            task.done.set()
            with self._lock:
                finished = [key for key, value in self.tasks.items() if value.done.is_set()]
                for key in finished[:-100]:
                    self.tasks.pop(key, None)
                listeners = list(self.listeners)
            for listener in listeners:
                try:
                    listener(task)
                except Exception as error:
                    _ignored("core/background_tasks.py:112", error)

    def output(self, task_id: str, max_chars: int = 12000, wait_seconds: float = 0) -> str:
        with self._lock:
            task = self.tasks.get(task_id)
        if task is None:
            return "Error: unknown background task ID."
        if max_chars < 1 or max_chars > 50000 or wait_seconds < 0 or wait_seconds > 30:
            return "Error: max_chars must be 1..50000; wait_seconds must be 0..30."
        task.done.wait(wait_seconds)
        if task.done.is_set():
            task.delivered = True
        # Read bytes from the end rather than materializing the entire log.
        with task.output.open("rb") as source:
            source.seek(0, 2)
            length = source.tell()
            source.seek(max(0, length - max_chars * 4))
            result = source.read(max_chars * 4).decode("utf-8", errors="replace")
        truncated = len(result) > max_chars or length > max_chars * 4
        result = result[-max_chars:]
        header = {"task_id": task.id, "status": task.status, "exit_code": task.process.poll(),
                  "output_file": str(task.output), "truncated": truncated,
                  "elapsed_seconds": round(time.monotonic() - task.started, 3)}
        if task.error:
            header["error"] = task.error
        return json.dumps(header, ensure_ascii=False) + "\n" + result

    def tail(self, task: BackgroundTask, max_chars: int = 3000) -> str:
        try:
            with task.output.open("rb") as source:
                source.seek(0, 2)
                length = source.tell()
                source.seek(max(0, length - max_chars * 4))
                return source.read().decode("utf-8", errors="replace")[-max_chars:]
        except OSError:
            return ""

    def wait_for(self, task_id: str, pattern: str, timeout: float) -> dict:
        """Block until the task's output shows pattern (a case-insensitive regular expression;
        text that is not one is matched as it is), the task ends, or timeout seconds pass.
        The task itself keeps running in every case."""
        import codecs
        import re
        from agent_sim.core.run_control import get_active_control
        from agent_sim.core.tool_control import _current_tool_call

        with self._lock:
            task = self.tasks.get(task_id)
        if task is None:
            return {"ready": False, "reason": "unknown background task ID"}
        try:
            regex = re.compile(pattern, re.IGNORECASE)
        except re.error:
            regex = re.compile(re.escape(pattern), re.IGNORECASE)
        decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
        call, started, position, text = _current_tool_call.get(), time.monotonic(), 0, ""
        task.waiting += 1  # its end is reported here, not again as a notice
        try:
            while True:
                ended = task.done.is_set()
                try:
                    with task.output.open("rb") as source:
                        source.seek(position)
                        chunk = source.read(1 << 20)
                except OSError:
                    chunk = b""
                position += len(chunk)
                # A line split between two reads is still found: the window keeps the end.
                text = (text + decoder.decode(chunk))[-65536:]
                found = regex.search(text) if text else None
                waited = round(time.monotonic() - started, 1)
                if found:
                    start = text.rfind("\n", 0, found.start()) + 1
                    end = text.find("\n", found.end())
                    line = text[start:end if end >= 0 else len(text)].strip()
                    # A shell that cannot run the command repeats it in its error: a failure right
                    # after the match means the text was not the program's own "ready" line.
                    task.done.wait(0.3)
                    code = task.process.poll()
                    if task.done.is_set() and code not in (0, None):
                        task.delivered = True
                        return {"ready": False, "matched_line": line[:500], "waited_seconds": waited,
                                "reason": f"the command failed (exit code {code}) right after; the text was likely part of an error"}
                    task.serves = code is None
                    return {"ready": True, "matched_line": line[:500], "waited_seconds": waited}
                if ended and not chunk:
                    task.delivered = True
                    return {"ready": False, "waited_seconds": waited,
                            "reason": f"the command ended ({task.status}, exit code {task.process.poll()}) before the text appeared"}
                if waited >= timeout:
                    return {"ready": False, "waited_seconds": waited,
                            "reason": f"not seen within {timeout:g}s; the command is still running"}
                control = get_active_control()
                if control is not None and control.cancel.is_set():
                    return {"ready": False, "waited_seconds": waited, "reason": "the run was cancelled; the command keeps running"}
                if call is not None and call.stop_requested.is_set():
                    return {"ready": False, "waited_seconds": waited,
                            "reason": "the user stopped the wait; the command keeps running"}
                if control is not None and control.message_waiting:
                    return {"ready": False, "waited_seconds": waited,
                            "reason": "the wait was cut short: a message has come for you, read it first; the command keeps running"}
                if not chunk:
                    time.sleep(0.2)
        finally:
            task.waiting -= 1

    def stop(self, task_id: str) -> str:
        with self._lock:
            task = self.tasks.get(task_id)
            if task is None:
                return "Error: unknown background task ID."
            if task.done.is_set():
                return f"Task {task_id} already finished ({task.status})."
            if task.process.poll() is not None:
                task.status = "completed" if task.process.returncode == 0 else "error"
                return f"Task {task_id} already finished ({task.status})."
            task.status = "stopped"
        try:
            stop_process_tree(task.process)
        except Exception as exc:
            task.status, task.error = "error", str(exc)
            return f"Error stopping task {task_id}: {exc}"
        task.done.wait(3)
        return f"Stopped task {task_id}; its owned process tree was terminated."


    def running(self) -> list[BackgroundTask]:
        with self._lock:
            return [task for task in self.tasks.values() if not task.done.is_set() and not task.kept]

    def keep(self, tasks) -> None:
        for task in tasks:
            task.kept = True

    def stop_all(self) -> int:
        """Every command still running in the background, stopped: the engine is closing, and a
        command it no longer knows would keep its port and its files with nobody to stop it."""
        running = self.running()
        for task in running:
            self.stop(task.id)
        return len(running)


background_tasks = BackgroundTaskManager()


@tool
def task_output(task_id: str, max_chars: int = 12000, wait_seconds: float = 0) -> str:
    """Read bounded output and status of a background run_command task. Optional wait is at most 30s."""
    return background_tasks.output(task_id, max_chars, wait_seconds)


@tool
def task_stop(task_id: str) -> str:
    """Stop a background run_command task and its process tree by its exact task ID."""
    return background_tasks.stop(task_id)


@tool
async def task_wait(task_id: str, timeout_seconds: float = 0, max_chars: int = 12000) -> str:
    """Wait for a background run_command task to end and return its status and output, as a
    normal blocking call would. timeout_seconds=0 waits as long as the task runs (the user can
    still stop the wait); otherwise it returns after that many seconds with the task still
    running and its output so far. The task itself is never stopped by the wait."""
    import asyncio
    from agent_sim.core.run_control import get_active_control
    from agent_sim.core.tool_control import _current_tool_call

    with background_tasks._lock:
        task = background_tasks.tasks.get(task_id)
    if task is None:
        return "Error: unknown background task ID."
    if timeout_seconds < 0:
        return "Error: timeout_seconds must be 0 (no limit) or more."
    call, started = _current_tool_call.get(), time.monotonic()
    task.waiting += 1
    try:
        while not task.done.is_set():
            control = get_active_control()
            if control is not None and control.cancel.is_set():
                return f"Stopped waiting: the run was cancelled. Task {task_id} keeps running."
            if call is not None and call.stop_requested.is_set():
                return f"Stopped waiting at the user's request. Task {task_id} keeps running; task_output shows its output."
            if control is not None and control.message_waiting:
                return (f"The wait was cut short: a message has come for you, read it first. Task {task_id} keeps running; "
                        "you are told when it ends, or wait for it again.")
            if timeout_seconds and time.monotonic() - started >= timeout_seconds:
                return (f"Still running after {timeout_seconds:g}s.\n"
                        + background_tasks.output(task_id, max(1, min(50000, max_chars))))
            await asyncio.sleep(0.25)
        task.delivered = True
        return background_tasks.output(task_id, max(1, min(50000, max_chars)))
    finally:
        task.waiting -= 1
