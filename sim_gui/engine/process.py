"""Qt-side process lifecycle with bounded diagnostics and cooperative cancellation."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import subprocess
import os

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


# Processes of the window the page runs in (an Edge app window), added when it opens: with this
# app's own process, the desktop tools never act on their windows.
WINDOW_PIDS = set()


def protected_pids(given: str) -> str:
    """DESKTOP_PILOT_PROTECTED_PIDS for an engine: the ones already named, this app's own process
    and the window's."""
    named = {part.strip() for part in str(given or "").split(",") if part.strip()}
    return ",".join(sorted(named | {str(os.getpid()), *(str(pid) for pid in WINDOW_PIDS)}))


class AgentProcess(QObject):
    event = Signal(dict)
    exited = Signal()

    def __init__(self, session: dict, options: dict, directory: Path, api_key: str, parent=None, secrets=None):
        super().__init__(parent)
        self.process = QProcess(self)
        self.buffer = bytearray()
        self.diagnostics = ""
        self.ready = False
        self.stopping = False
        self.outbox = []
        self.cancel_timer = QTimer(self)
        self.cancel_timer.setSingleShot(True)
        self.cancel_timer.timeout.connect(self.force_stop)
        environment = QProcessEnvironment.systemEnvironment()
        root = str(Path(__file__).resolve().parents[2])
        environment.insert("PYTHONPATH", root + (";" if sys.platform == "win32" else ":") + environment.value("PYTHONPATH"))
        environment.insert("PYTHONIOENCODING", "utf-8")
        environment.insert("PYTHONUNBUFFERED", "1")
        # The app's own windows: the desktop tools never click or type where the approval cards
        # and Settings are.
        environment.insert("DESKTOP_PILOT_PROTECTED_PIDS", protected_pids(environment.value("DESKTOP_PILOT_PROTECTED_PIDS")))
        self.process.setProcessEnvironment(environment)
        self.process.setWorkingDirectory(root)
        self.process.setProgram(worker_python(options))
        self.process.setArguments(["-u", "-m", "sim_gui.engine.worker"])
        self.process.started.connect(lambda: self.write({"type": "init", "project": session["project"],
            "home_project": (session.get("worktree") or {}).get("project") or session["project"],
            "options": options, "runtime_directory": str(directory), "api_key": api_key, "secrets": secrets or {}}))
        self.process.readyReadStandardOutput.connect(self.read)
        self.process.readyReadStandardError.connect(self.read_error)
        self.process.finished.connect(self.finished)
        self.process.errorOccurred.connect(self.error)
        self.start_timer = QTimer(self)
        self.start_timer.setSingleShot(True)
        self.start_timer.timeout.connect(self.start_timeout)
        # FailedToStart can fire synchronously. Let the owner connect its listeners first.
        QTimer.singleShot(0, self.start)

    def start(self):
        self.start_timer.start(180000)  # Model/MCP imports may take time on cold startup.
        self.process.start()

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

    def kill_tree(self):
        pid = self.process.processId()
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

    def stop_later(self):
        """Ask the worker to exit without blocking the UI thread on its MCP cleanup."""
        self.stopping = True
        self.write({"type": "shutdown"})
        QTimer.singleShot(4000, self, self.kill_if_running)

    def kill_if_running(self):
        if self.process.state() != QProcess.ProcessState.NotRunning:
            self.kill_tree()

    def shutdown(self):
        self.stopping = True
        self.write({"type": "shutdown"})
        if not self.process.waitForFinished(1200):
            self.kill_tree()
            self.process.waitForFinished(1200)
