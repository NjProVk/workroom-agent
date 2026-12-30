"""The chats' consoles on the app's side (Settings -> Console): one shell per chat, opened from the
console's tab, shared with the chat's agent.

The page asks through RPC (open, run, stop, clear) and gets the console's output as "terminal"
events, gathered for a few milliseconds so a command that prints much does not flood the page.
The agent's terminal_run and terminal_read arrive from its engine as requests and are answered
when the command ends. Output is read on the console's own threads and handed over to this one.
"""
from __future__ import annotations

import threading
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, Signal

from .services.terminal import Terminal
from .services.wrong import Wrong

AGENT_OUTPUT = 30_000  # characters of a command's output the agent gets back
DRAFT = "new:"  # a new chat's console, by its folder, until the first message makes the chat


class TerminalHost(QObject):
    arrived = Signal(str, object)  # chat id, event (from a console thread)
    answered = Signal(str, str, object)  # chat id, request id, value (from a waiting thread)

    def __init__(self, bridge):
        super().__init__(bridge)
        self.bridge = bridge
        self.terminals = {}
        self.pending = {}  # chat id -> output waiting to go to the page
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.flush)
        self.arrived.connect(self.on_event)
        self.answered.connect(self.on_answer)

    def values(self):
        return self.bridge.settings.values

    def enabled(self):
        return bool(self.values().get("terminal_enabled", True))

    def folder(self, sid):
        # A new chat has no id until its first message: its console is "new:<folder>" till then. Without
        # a project it is in the temporary folder the chat will get, where the agent will find what was made.
        if sid.startswith(DRAFT):
            project = Path(sid[len(DRAFT):] or self.bridge.next_folder())
            return project if project.is_dir() else Path.home()
        session = self.bridge.session(sid)
        project = Path(self.bridge.chat_folder(session)[0])
        if not project.is_dir():  # not the home folder instead: what is typed is meant for the project
            raise Wrong("Choose an existing project folder first", "folderGone", path=str(project))
        return project

    def terminal(self, sid, create=True):
        terminal = self.terminals.get(sid)
        if terminal is None and create:
            if not self.enabled():
                raise ValueError("The console is switched off in Settings")
            if not sid:
                raise ValueError("No chat for the console")
            # Whose console it is can change (a new chat's console goes to the chat its first
            # message makes), so its events name the owner it has when they happen.
            owner = {"sid": sid}
            terminal = Terminal(self.folder(sid), self.values().get("terminal_shell", "auto"),
                                on_event=lambda event, owner=owner: self.arrived.emit(owner["sid"], event),
                                own=lambda owner=owner: self.bridge.lock_desk.console(owner["sid"]) or self.bridge.program_hub.console(owner["sid"]))
            terminal.owner = owner
            self.terminals[sid] = terminal
        return terminal

    def adopt(self, draft, sid):
        """A new chat's console (opened before its first message) becomes the chat's own; what the
        user ran there goes with that first message."""
        if not draft.startswith(DRAFT) or not sid or sid in self.terminals or draft not in self.terminals:
            return False
        self.terminals[draft].owner["draft"] = draft
        self.hand_over(draft, sid)
        return True

    def give_back(self, sid):
        """The first message was taken back, and its chat goes with it: the console waits for the corrected one."""
        terminal = self.terminals.get(sid)
        draft = terminal.owner.pop("draft", "") if terminal is not None else ""
        if draft and draft not in self.terminals:
            self.hand_over(sid, draft)

    def hand_over(self, one, other):
        self.flush()  # output already gathered goes out under the name the page knows
        terminal = self.terminals[other] = self.terminals.pop(one)
        terminal.owner["sid"] = other
        self.bridge.program_hub.forget(one)
        self.bridge.lock_desk.forget(one)
        self.bridge.notify("terminal", {"chat": other, "kind": "adopted", "from": one})

    # -- the page ----------------------------------------------------------------------------------
    def rpc(self, method, args):
        sid = str(args.get("id") or "")
        if method == "terminal_open":
            terminal = self.terminal(sid)
            try:
                terminal.start()
            except OSError as exc:
                raise ValueError(str(exc)) from exc
            return terminal.view()
        terminal = self.terminal(sid, create=method == "terminal_run")
        if terminal is None:
            return None
        if method == "terminal_run":
            text = str(args.get("command") or "")
            if args.get("input") and terminal.current is not None:
                return {"input": terminal.send_input(text[:20000])}
            if not text.strip():
                return {"queued": None}
            return {"queued": terminal.run(text[:100000], "user")["id"]}
        if method == "terminal_stop":
            terminal.stop()
            return True
        if method == "terminal_clear":
            terminal.clear()
            self.bridge.notify("terminal", {"chat": sid, "kind": "cleared"})
            return True
        raise ValueError("Unknown console request")

    def on_event(self, sid, event):
        """A console's output, on this thread: to the page in small batches; the rest at once."""
        if event.get("kind") == "output":
            rows = self.pending.setdefault(sid, [])
            if rows and rows[-1]["id"] == event["id"] and rows[-1].get("input") == event.get("input"):
                rows[-1]["text"] += event["text"]
            else:
                rows.append(dict(event))
            if not self.timer.isActive():
                self.timer.start(40)
            return
        self.flush()
        payload = dict(event)
        if payload.get("kind") == "queued":
            payload["agent"] = payload["entry"]["source"] == "agent"
        self.bridge.notify("terminal", {"chat": sid, **payload})
        if payload.get("kind") == "queued" and payload["agent"]:
            # The agent works in the console: its tab comes up, without taking the user away.
            self.bridge.notify("terminal", {"chat": sid, "kind": "agent"})

    def flush(self):
        pending, self.pending = self.pending, {}
        for sid, rows in pending.items():
            for row in rows:
                self.bridge.notify("terminal", {"chat": sid, **row})

    # -- the agent -----------------------------------------------------------------------------------
    def request(self, sid, event):
        """terminal_run / terminal_read from the chat's engine. Returns True when handled."""
        kind = event.get("type")
        if kind not in {"terminal_run", "terminal_read", "terminal_stop"}:
            return False
        payload = event.get("payload") or {}
        request_id = str(payload.get("id") or "")
        if kind == "terminal_stop":
            terminal = self.terminals.get(sid)
            if terminal is not None and terminal.current is not None and terminal.current["source"] == "agent":
                terminal.stop("Stopped: the agent's turn was stopped.")
            return True
        if not self.enabled():
            self.on_answer(sid, request_id, {"error": "The console is switched off in Settings."})
            return True
        try:
            terminal = self.terminal(sid)
        except ValueError as exc:
            self.on_answer(sid, request_id, {"error": str(exc)})
            return True
        if kind == "terminal_read":
            lines = max(5, min(2000, int(payload.get("lines") or 80)))
            self.on_answer(sid, request_id, {"text": terminal.transcript(lines), "cwd": terminal.cwd,
                                             "running": terminal.current is not None})
            return True
        command = str(payload.get("command") or "").strip()
        if not command:
            self.on_answer(sid, request_id, {"error": "Write the command to run."})
            return True
        limit = int(self.values().get("terminal_timeout", 600) or 600)
        timeout = max(1, min(limit, int(payload.get("timeout") or limit)))
        entry = terminal.run(command[:100000], "agent")

        def wait():
            finished = entry["done"].wait(timeout)
            if not finished:
                terminal.stop(f"Stopped after {timeout} s: the command took longer than its time limit.")
                entry["done"].wait(10)
            value = {"text": terminal.text_of(entry, AGENT_OUTPUT), "exit": entry.get("exit"),
                     "cwd": entry.get("cwd_after") or terminal.cwd, "timed_out": not finished}
            self.answered.emit(sid, request_id, value)
        threading.Thread(target=wait, daemon=True, name="console-wait").start()
        return True

    def on_answer(self, sid, request_id, value):
        process = self.bridge.processes.get(sid)
        if process is not None and request_id:
            process.write({"type": "answer", "id": request_id, "value": value})

    def unseen(self, sid):
        """What the user ran in the chat's console since the agent was last told: with the message."""
        terminal = self.terminals.get(sid)
        if terminal is None or not self.values().get("terminal_share", True):
            return ""
        return terminal.unseen(int(self.values().get("terminal_share_chars", 6000) or 6000))

    def untell(self, sid):
        """The message these commands went with was taken back before the agent had it: they go with the next one."""
        if (terminal := self.terminals.get(sid)) is not None:
            terminal.untell()

    # -- the end -------------------------------------------------------------------------------------------
    def forget(self, sid):
        terminal = self.terminals.pop(sid, None)
        if terminal is not None:
            terminal.close()

    def close(self):
        self.timer.stop()
        for sid in list(self.terminals):
            self.forget(sid)
