"""Qt-side process lifecycle with bounded diagnostics and cooperative cancellation."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import subprocess
import os
import time

from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, QTimer, Signal


def worker_python(options: dict) -> str:
    if options.get("python_path"):
        return options["python_path"]
    root = Path(__file__).resolve().parents[2]
    local = root / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    fallback = Path(sys.executable)
    if fallback.name.lower() == "pythonw.exe" and fallback.with_name("python.exe").is_file():
        fallback = fallback.with_name("python.exe")
    return str(local) if local.is_file() else str(fallback)


START_LIMIT = 180_000  # ms: the engine's libraries and its servers may take their time on a computer just turned on


# Processes of the window the page runs in (an Edge app window), added when it opens: with this
# app's own process, the desktop tools never act on their windows.
WINDOW_PIDS = set()


def protected_pids(given: str) -> str:
    """DESKTOP_PILOT_PROTECTED_PIDS for an engine: the ones already named, this app's own process
    and the window's."""
    named = {part.strip() for part in str(given or "").split(",") if part.strip()}
    return ",".join(sorted(named | {str(os.getpid()), *(str(pid) for pid in WINDOW_PIDS)}))


def can_preload(options: dict) -> bool:
    """Whether an engine may load its libraries before it hears its options: only the app's own
    engine, since the options may name another folder with another one."""
    from sim_gui.services.settings import DEFAULT_ENGINE
    given = options.get("engine_path")
    return not given or Path(given).resolve() == DEFAULT_ENGINE.resolve()


def launch(options: dict, parent, data: Path | None = None) -> QProcess:
    """An engine's process, ready to be started. data: the app's data folder, where the engines keep
    their code in one file (code_file.py). It finds the app's modules by the folder it starts in; PYTHONPATH stays the
    user's own, since the servers, the hooks and the agent's commands inherit it and run in the project's folder."""
    process = QProcess(parent)
    environment = QProcessEnvironment.systemEnvironment()
    root = str(Path(__file__).resolve().parents[2])
    if environment.value("PYTHONSAFEPATH"):  # the user's: Python does not look in the folder it starts in
        environment.insert("PYTHONPATH", os.pathsep.join(filter(None, [root, environment.value("PYTHONPATH")])))
    environment.insert("PYTHONIOENCODING", "utf-8")
    environment.insert("PYTHONUNBUFFERED", "1")
    if can_preload(options):
        environment.insert("WORKROOM_PRELOAD", "1")
    if data is not None:
        environment.insert("WORKROOM_CODE_FILES", str(data / "engine-code"))
    process.setProcessEnvironment(environment)
    process.setWorkingDirectory(root)
    process.setProgram(worker_python(options))
    process.setArguments(["-u", "-m", "sim_gui.engine.worker"])
    return process


class AgentProcess(QObject):
    event = Signal(dict)
    exited = Signal()

    def __init__(self, session: dict, options: dict, directory: Path, api_key: str, parent=None, secrets=None,
                 spare=None, after=None, terminal=None):
        """spare(options): a process that waits with its libraries loaded, or None. after: the chat's
        engine before this one, on its way out: this one starts when that one is gone. terminal: the environment
        of the terminal the chat is written in (console/surroundings.py); None: the app's own."""
        super().__init__(parent)
        self.terminal = terminal
        self.process = launch(options, self, Path(directory).parent.parent)
        self.buffer = bytearray()
        self.diagnostics = ""
        self.ready = False
        self.stopping = False
        self.outbox = []
        self.cancel_timer = QTimer(self)
        self.cancel_timer.setSingleShot(True)
        self.cancel_timer.timeout.connect(self.force_stop)
        self.options, self.spare, self.after = options, spare, after
        self.init = {"type": "init", "project": session["project"],
                     "home_project": (session.get("worktree") or {}).get("project") or session["project"],
                     "options": options, "runtime_directory": str(directory), "api_key": api_key, "secrets": secrets or {}}
        self.listen()
        self.start_timer = QTimer(self)
        self.start_timer.setSingleShot(True)
        self.start_timer.timeout.connect(self.start_timeout)
        # FailedToStart can fire synchronously. Let the owner connect its listeners first.
        QTimer.singleShot(0, self.start)

    def listen(self):
        self.process.started.connect(self.greet)
        self.process.readyReadStandardOutput.connect(self.read)
        self.process.readyReadStandardError.connect(self.read_error)
        self.process.finished.connect(self.finished)
        self.process.errorOccurred.connect(self.error)

    def greet(self):
        """The process runs: it hears which chat it is for. The app's own windows go along (the window
        may have opened after the process did): the desktop tools never click or type where the
        approval cards and Settings are."""
        self.write({**self.init, **({"terminal": self.terminal} if self.terminal else {}), "environment": {
            "DESKTOP_PILOT_PROTECTED_PIDS": protected_pids(os.environ.get("DESKTOP_PILOT_PROTECTED_PIDS", ""))}})

    def start(self):
        if self.after is not None and self.after.alive():
            self.after.exited.connect(self.begin)  # it is being stopped, for good within seconds
            return
        self.begin()

    def begin(self):
        self.after = None
        if self.stopping:
            return
        self.start_timer.start(START_LIMIT)
        ready = self.spare(self.options) if self.spare is not None else None
        if ready is None:
            self.process.start()
            return
        self.process.deleteLater()
        self.process = ready
        ready.setParent(self)
        self.listen()
        if ready.state() == QProcess.ProcessState.Running:
            self.greet()

    def alive(self) -> bool:
        return self.process.state() != QProcess.ProcessState.NotRunning

    def write(self, command: dict):
        if self.process.state() == QProcess.ProcessState.Running:
            self.process.write((json.dumps(command, ensure_ascii=False) + "\n").encode("utf-8"))

    def send(self, command: dict):
        if self.ready:
            self.write(command)
        else:
            self.outbox.append(command)

    def read(self):
        self.buffer.extend(bytes(self.process.readAllStandardOutput()))
        while b"\n" in self.buffer:
            line, _, rest = self.buffer.partition(b"\n")
            self.buffer = bytearray(rest)
            try:
                event = json.loads(line)
            except (ValueError, UnicodeError):
                self.diagnostics = (self.diagnostics + line.decode("utf-8", errors="replace"))[-12000:]
                continue
            if event.get("type") == "ready":
                self.ready = True
                self.start_timer.stop()
                for command in self.outbox:
                    self.write(command)
                self.outbox.clear()
            if event.get("type") == "telemetry" and "mcp_wait" in event["payload"] and not self.ready:
                # The user may have given one of its servers longer than that.
                until = (event["payload"]["mcp_wait"] or {}).get("until", 0)
                self.start_timer.start(START_LIMIT + max(0, int((until - time.time()) * 1000)))
            if event.get("type") == "turn_finished":
                self.cancel_timer.stop()
            self.event.emit(event)

    def read_error(self):
        self.diagnostics = (self.diagnostics + bytes(self.process.readAllStandardError()).decode("utf-8", errors="replace"))[-12000:]

    def stop_turn(self):
        self.write({"type": "cancel"})
        # A synchronous third-party tool may not cooperate; never leave Stop stuck forever.
        self.cancel_timer.start(6000)

    def force_stop(self):
        self.outbox.clear()
        self.event.emit({"type": "notice", "payload": "The engine process was stopped. The next turn restores the last saved memory."})
        self.kill_tree()

    def kill_tree(self, wait=False):
        """End the engine with everything it started. Without wait the window goes on at once: the
        system's own command does it, and the engine alone is ended should that not have worked."""
        pid = self.process.processId()
        if pid and os.name == "nt" and not wait:
            try:
                subprocess.Popen(["taskkill", "/PID", str(pid), "/T", "/F"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
                QTimer.singleShot(3000, self, self.kill_alone)
                return
            except OSError:
                pass
        if pid and os.name == "nt":
            try:
                subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True,
                               timeout=3, creationflags=subprocess.CREATE_NO_WINDOW)
            except (OSError, subprocess.TimeoutExpired):
                pass
        elif pid:
            # Linux and macOS: the engine starts each command in a session of its own, so killing
            # the engine alone would leave them running with no owner. Its descendants go too.
            try:
                import psutil
                for child in psutil.Process(pid).children(recursive=True):
                    try:
                        child.kill()
                    except psutil.Error:
                        pass
            except Exception:  # noqa: BLE001 - no psutil, or the engine is gone already
                pass
        self.process.kill()

    def kill_alone(self):
        if self.alive():
            self.process.kill()

    def start_timeout(self):
        self.event.emit({"type": "error", "payload": "Engine startup timed out. Check the Python interpreter and MCP servers in Settings."})
        self.kill_tree()

    def error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self.start_timer.stop()
            self.event.emit({"type": "error", "payload": "Cannot start Python: " + self.process.errorString()})
            self.event.emit({"type": "worker_exit", "payload": None})
            self.exited.emit()

    def finished(self, code, _status):
        self.start_timer.stop()
        self.cancel_timer.stop()
        if code and not self.stopping:
            self.event.emit({"type": "error", "payload": f"Engine process exited ({code}). Check Activity → Diagnostics."})
        self.event.emit({"type": "worker_exit", "payload": None})
        self.exited.emit()

    def stop_later(self, patience=4000):
        """Ask the worker to exit without blocking the UI thread on its MCP cleanup."""
        self.stopping = True
        if not self.alive():  # not started yet, or gone
            QTimer.singleShot(0, self, self.exited.emit)
            return
        self.write({"type": "shutdown"})
        QTimer.singleShot(patience, self, self.kill_if_running)

    def kill_if_running(self):
        if self.process.state() != QProcess.ProcessState.NotRunning:
            self.kill_tree()

    def shutdown(self):
        self.stopping = True
        self.write({"type": "shutdown"})
        if self.alive() and not self.process.waitForFinished(1200):
            self.kill_tree(wait=True)
            self.process.waitForFinished(1200)
