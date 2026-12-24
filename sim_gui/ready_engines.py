"""Engines started before they are needed (Settings -> Agent, "Engine at the ready").

An engine takes seconds to start: its libraries load, its MCP servers start, the model server is
asked about the model. None of that needs the message, so it happens while the message is typed:

- the spare: one process with the libraries loaded, waiting to be told which chat it is for;
- the chat's own engine, started when the user begins to type in it;
- the draft: the engine of a chat that does not exist yet, started the same way. The first message
  makes the chat, and the engine becomes its own.

An engine started this way says nothing in the chat: what it has to say (an MCP server that did not
start) is kept until the message it was started for. If the start fails, it is forgotten, and the
message starts an engine in the usual way and tells of the failure.
"""
from __future__ import annotations

from pathlib import Path
import os
import tempfile
import uuid

from PySide6.QtCore import QObject, QProcess, QTimer

from .engine import process as engine_process

# The least free memory, in bytes, at which a process is kept without being asked for.
FREE_MEMORY = 1_500_000_000
# How long after one engine starts the next spare does, in milliseconds: not at the same moment.
NEXT_SPARE = 6000
# ... and how long after the page got what it draws first.
PAGE_DRAWN = 200
# Events that write into the chat; the rest (the tools, the context's size) only describe the engine.
SPOKEN = {"content", "thinking", "thinking_done", "tool_args", "tool_call", "tool_result", "error", "cancelled", "done",
          "notice", "thinking_stopped"}


def memory_to_spare() -> bool:
    try:
        import psutil
        return psutil.virtual_memory().available > FREE_MEMORY
    except Exception:  # noqa: BLE001 - not known: assume there is
        return True


class ReadyEngines(QObject):
    def __init__(self, bridge):
        super().__init__(bridge)
        self.bridge = bridge
        self.active = False  # switched on by the app's window, so that nothing starts by itself elsewhere
        self.spare = None
        self.spare_program = ""
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.start_spare)
        self.warming = {}  # chat id -> what its engine said before its message (SPOKEN events)
        self.idle = ""     # the last chat whose engine was started ahead and has had no message yet
        self.draft = None  # {"session", "options", "process", "events"}

    def on(self) -> bool:
        return self.active and bool(self.bridge.settings.values.get("engine_ready", True))

    def activate(self, delay=1500):
        self.active = True
        self.prepare(delay)

    def page_ready(self):
        """The window shows its page: the spare need not wait any longer."""
        if self.timer.isActive():
            self.timer.start(min(self.timer.remainingTime(), PAGE_DRAWN))

    def settings_changed(self):
        if not self.on():
            self.drop_spare()
            self.drop_draft()

    # The spare ------------------------------------------------------------------------------------
    def prepare(self, delay=1500):
        if self.on() and self.spare is None and not self.timer.isActive():
            self.timer.start(delay)

    def start_spare(self):
        options = {"python_path": self.bridge.settings.values.get("python_path"), "engine_path": self.bridge.settings.values.get("engine_path")}
        if not self.on() or self.spare is not None or not engine_process.can_preload(options) or not memory_to_spare():
            return
        self.spare = engine_process.launch(options, self, Path(self.bridge.settings.directory))
        self.spare_program = self.spare.program()
        self.spare.finished.connect(self.spare_gone)
        self.spare.start()

    def spare_gone(self, *_args):
        if self.spare is not None and self.spare.state() == QProcess.ProcessState.NotRunning:
            self.spare.deleteLater()
            self.spare = None

    def take_spare(self, options):
        """The waiting process for this chat, or None when it would not be the same Python or engine."""
        spare = self.spare
        if spare is None or spare.state() == QProcess.ProcessState.NotRunning or not engine_process.can_preload(options) \
                or engine_process.worker_python(options) != self.spare_program:
            return None
        self.spare = None
        spare.finished.disconnect(self.spare_gone)
        self.prepare(NEXT_SPARE)
        return spare

    def drop_spare(self):
        self.timer.stop()
        spare, self.spare = self.spare, None
        if spare is not None:
            spare.finished.disconnect(self.spare_gone)
            spare.kill()
            spare.waitForFinished(500)
            spare.deleteLater()

    # A chat's engine, while its message is typed -----------------------------------------------------
    def warm(self, args) -> bool:
        if not self.on() or not memory_to_spare():
            return False
        return self.warm_chat(args) if args.get("id") else self.warm_draft(args)

    def warm_chat(self, args) -> bool:
        bridge, sid = self.bridge, str(args["id"])
        session = bridge.sessions.get(sid)
        if session is None or session["status"] != "idle" or not Path(session["project"]).is_dir() or sid in self.warming:
            return False
        options = bridge.engine_options(session, args)
        process = bridge.processes.get(sid)
        if process is not None:
            if bridge.same_engine(bridge.process_options.get(sid), options):
                return False
            # It holds something of the user's (a command, a browser): replaced only for a message.
            if bridge.running_work(session) or session.get("background_running") or session.get("browser_connected"):
                return False
            bridge.replace_process(sid)
        self.let_idle_go(sid)
        self.warming[sid] = []
        self.idle = sid
        bridge.start_process(session, options)
        return True

    def keep(self, sid):
        """A message was taken back before its engine was ready: the engine waits for the next one."""
        self.let_idle_go(sid)
        self.warming[sid], self.idle = [], sid

    def back_to_draft(self, session, options, process):
        """The same for a chat that went with its only message: its engine waits for the next new chat."""
        self.drop_draft()
        self.draft = {"project": "" if session.get("temporary") else session["project"], "options": options, "process": process, "events": [],
                      "session": {key: session[key] for key in ("id", "project", "workspace_id", "temporary") if key in session}}
        self.draft["session"].update(messages=[], stats={}, options={}, status="idle")
        process.event.connect(lambda event, process=process: self.draft_event(process, event))

    def let_idle_go(self, sid):
        """One engine at a time is started ahead: that of a chat left without a message ends."""
        before, self.idle = self.idle, ""
        session = self.bridge.sessions.get(before)
        if before and before != sid and session is not None and session["status"] == "idle" and not session.get("background_running") \
                and not session.get("browser_connected"):
            self.warming.pop(before, None)
            self.bridge.replace_process(before)

    def holds(self, sid, event) -> bool:
        """Whether an event of an engine started ahead stays out of the chat."""
        if sid not in self.warming:
            return False
        if event["type"] == "worker_exit" or (event["type"] == "error" and not self.bridge.process_ready(sid)):
            self.warming.pop(sid, None)
            self.bridge.forget_process(sid)
            return True
        if event["type"] in SPOKEN:
            self.warming[sid].append(event)
            return True
        return False

    def is_warming(self, sid) -> bool:
        return sid in self.warming

    def message_for(self, sid) -> list:
        """The chat got its message: its engine is an ordinary one now. What it had said so far."""
        if self.idle == sid:
            self.idle = ""
        return self.warming.pop(sid, [])

    def forget(self, sid):
        self.warming.pop(sid, None)
        if self.idle == sid:
            self.idle = ""

    # The engine of a chat not made yet ----------------------------------------------------------------
    def warm_draft(self, args) -> bool:
        bridge = self.bridge
        project = bridge.settings.values.get("default_project", "")
        if bridge.settings.values.get("worktree_mode", "off") != "off":
            return False  # the chat's folder is a branch made with its first message
        if project and not Path(project).is_dir():
            return False
        draft = self.draft
        if draft is not None and draft["project"] == project and draft["process"] is not None:
            session = draft["session"]
            session["workspace_id"] = "" if not project else bridge.settings.values["active_workspace"]
            if bridge.same_engine(draft["options"], bridge.engine_options(session, args)):
                return False
        self.drop_draft()
        session = {"id": uuid.uuid4().hex, "project": project or bridge.new_temporary_folder(), "messages": [], "stats": {}, "options": {},
                   "status": "idle", "workspace_id": "" if not project else bridge.settings.values["active_workspace"],
                   **({} if project else {"temporary": True})}
        options = bridge.engine_options(session, args)
        process = bridge.make_process(session, options)
        self.draft = {"project": project, "session": session, "options": options, "process": process, "events": []}
        process.event.connect(lambda event, process=process: self.draft_event(process, event))
        return True

    def draft_event(self, process, event):
        draft = self.draft
        if draft is None or process is not draft["process"]:
            return  # its chat was made: the bridge hears it now
        if event["type"] == "worker_exit" or (event["type"] == "error" and not draft["process"].ready):
            self.drop_draft()
            return
        draft["events"].append(event)

    def waiting_draft(self, project):
        """The engine that waits for a new chat in this folder ("": without one), or None."""
        if self.draft is None or self.draft["project"] != project or self.bridge.settings.values.get("worktree_mode", "off") != "off":
            return None
        return self.draft

    def take_draft(self):
        draft, self.draft = self.draft, None
        return draft

    def drop_draft(self):
        draft, self.draft = self.draft, None
        if draft is None:
            return
        self.leave(draft)

    def leave(self, draft):
        """A draft nobody wrote to: its engine ends, and what was made for it goes."""
        process, session = draft["process"], draft["session"]
        runtime = self.bridge.settings.directory / "runtime"

        def gone():
            process.deleteLater()
            if session["id"] not in self.bridge.sessions:
                self.bridge.program_hub.forget(session["id"])
                self.bridge.lock_desk.forget(session["id"])
            self.bridge.remove_folder(runtime / session["id"], runtime)
            folder = Path(session["project"])
            if session.get("temporary") and folder.is_dir() and not any(folder.iterdir()) \
                    and folder.resolve().is_relative_to((Path(tempfile.gettempdir()) / "AgentSim").resolve()):
                os.rmdir(folder)
        process.exited.connect(gone)
        process.stop_later()

    def close(self):
        self.active = False
        self.drop_spare()
        draft, self.draft = self.draft, None
        if draft is not None:
            draft["process"].shutdown()
