"""The task queue and the task board (Tasks in the sidebar; both off until switched on in
Settings -> Schedule).

The queue is a list of tasks the agent does one after another, each in a chat of its own: a text,
the folder to work in (none: a throwaway folder), a model and a permission mode. It is started by
hand or at a time, and goes on with nobody watching: a task that fails is noted and the next one
starts (or the queue stops there, as its options say); a task whose agent asks for an approval or
has a question is set aside for the user and the queue goes on (or waits, as its options say).
What became of every task is the digest: done, waiting for the user, failed. The queue is kept in
task-queue.json, so it is still there after the app was closed; a task that was running then is
marked as stopped.

The board shows the chats by what they are doing now: in the queue, working, waiting for the user,
done. It keeps nothing of its own: it is read from the chats each time it is asked for.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
import re
import time
import uuid

from .services import kept_file, schedules
from .services.settings import atomic_json
from .services.turns import work_of

LIMIT = 200
TEXT = 20000
MODES = {"", "default", "acceptEdits", "bypassPermissions", "plan"}
OVER = {"done", "failed", "stopped"}
DONE_SHOWN = 30  # finished chats on the board
DONE_AGE = 3 * 24 * 3600  # ... that ended no longer ago than this


def first_line(text: str, limit=75) -> str:
    return next((line.strip() for line in str(text).splitlines() if line.strip()), "")[:limit]


def last_answer(session) -> dict:
    return next((row for row in reversed(session.get("messages") or []) if row.get("role") == "assistant"), {})


def changed_files(session) -> int:
    """How many files the chat's turns changed with the file tools."""
    paths = set()
    for message in session.get("messages") or []:
        for row in work_of(message):
            paths.add(row.get("path"))
    return len(paths)


def steps(session) -> int:
    """Tool calls made since the user's last message."""
    count = 0
    for message in reversed(session.get("messages") or []):
        if message.get("role") == "user":
            break
        count += sum(block.get("type") == "tool" for block in message.get("blocks") or [])
    return count


def todo_progress(session) -> tuple[int, int]:
    """The agent's own task list as it last wrote it: how many are done, how many there are."""
    for message in reversed(session.get("messages") or []):
        for block in reversed(message.get("blocks") or []):
            todos = (block.get("args") or {}).get("todos") if block.get("type") == "tool" and block.get("name") == "todo_write" else None
            if isinstance(todos, list) and todos and block.get("state") != "error":
                done = sum(isinstance(row, dict) and row.get("status") == "completed" for row in todos)
                return done, len(todos)
        if message.get("role") == "user":
            break
    return 0, 0


def doing(session) -> dict:
    """What a working chat is busy with: the tool that runs and what it runs on, or the phase."""
    blocks = last_answer(session).get("blocks") or []
    running = next((block for block in reversed(blocks) if block.get("type") == "tool" and block.get("state") == "running"), None)
    if running is not None:
        args = running.get("args") if isinstance(running.get("args"), dict) else {}
        target = next((str(args[key]) for key in ("file_path", "path", "command", "url", "query", "pattern", "description")
                       if isinstance(args.get(key), str) and args[key].strip()), "")
        if target and any(key in args for key in ("file_path", "path")):
            target = Path(target).name
        return {"phase": "tool", "tool": str(running.get("name") or ""), "target": " ".join(target.split())[:80]}
    kind = blocks[-1].get("type") if blocks else ""
    return {"phase": "thinking" if kind == "thinking" else "writing" if kind == "content" else "starting", "tool": "", "target": ""}


PLAN_SHOWN = 2800  # characters of a plan a card away from the computer carries


def plan_text(question, limit=PLAN_SHOWN) -> str:
    """The plan a plan-approval card asks about, for a card away from the computer (the phone, a
    messenger): as it is written; a longer one says how much of it is left out."""
    plan = str((question or {}).get("plan") or "").strip()
    return plan if len(plan) <= limit else plan[:limit] + f"\n… (+{len(plan) - limit})"


PART = re.compile(r"@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


def place_of(header, text) -> str:
    """Where a part of a change stands, in words, as sim_gui/frontend/change_lines.js says it: "Lines 3–9", "new file"."""
    old, was, new, will = (1 if number is None else int(number) for number in PART.match(header).groups())
    if not old and not was:
        return text("hunkNewFile")
    first, count = (new, will) if new else (old, was)
    return text("diffLines").replace("{from}", str(first)).replace("{to}", str(first + count - 1)) if count > 1 else text("diffLine").replace("{line}", str(first))


def change_lines(question, most=30, blank=False, text=None) -> list[str]:
    """An edit's change where there is little room (a phone, a channel): its first lines, and how many more there are.
    blank: with the empty lines around the change, which a short message goes without. text: the settings' own, for a
    message to a person: the headers of the parts in words."""
    lines = [str(line)[:400] for line in (question.get("view") or {}).get("diff") or [] if blank or not str(line).isspace()]
    shown = lines if len(lines) <= most else [*lines[:most], f"… (+{len(lines) - most})"]
    return [f"[{place_of(line, text)}]" if text and PART.match(line) else line for line in shown]


def asked(question) -> dict:
    """A chat's open question, as a card shows it: an approval by its first two facts.

    partial: the card does not show the whole of what would run (a long command is cut; of an MCP
    call's arguments only the first fit). Such a card is opened in its chat, not approved from here."""
    view = question.get("view") or {}
    text = question.get("kind") == "text"
    title = str(question.get("message") or "") if text else str(view.get("title") or question.get("message") or "")
    rows = view.get("rows") or []
    detail = "" if text else " ".join(" · ".join(str(value) for _key, value in rows[:2]).split())
    arguments = int(view.get("args") or 0)
    unseen = arguments > max(0, 2 - (len(rows) - arguments))
    # A plan and an edit's change are read whole before they are approved, and the card has no room for them.
    partial = not text and (len(detail) > 200 or unseen or bool(str(question.get("plan") or "").strip() or view.get("diff")))
    return {"id": question.get("id"), "kind": "text" if text else "approval", "title": " ".join(title.split())[:200],
            "detail": detail[:200] + ("…" if len(detail) > 200 else ""), "partial": partial,
            "subagent": str(question.get("subagent_name") or "")[:80]}


CHANGES = {"edit_file", "write_file", "multi_edit", "apply_patch", "create_directory", "delete_file"}


def wants(session) -> dict | None:
    """What a chat waits for its user with, for its row in the list of chats: {"kind", "what", "since"}. None: it does not."""
    question, server = session.get("question"), session.get("server")
    if question and (session.get("status") == "waiting" or question.get("subagent_id")):
        call, view = question.get("call") or {}, question.get("view") or {}
        args = call.get("args") or {}
        command, path = args.get("cmd_command") or args.get("command"), args.get("path") or args.get("file_path") or (question.get("hunks") or {}).get("path")
        file = str(path or "").replace("\\", "/").rstrip("/").split("/")[-1]
        kind, what = ("answer", question.get("message")) if question.get("kind") == "text" else ("plan", "") if question.get("purpose") == "plan" else \
            ("review", file) if question.get("kind") == "hunks" else ("allow", command) if command else ("change", file) if file and call.get("name") in CHANGES else \
            ("allow", (question.get("mcp") or {}).get("tool") or view.get("title") or question.get("message"))
        return {"kind": kind, "what": " ".join(str(what or "").split())[:140], "since": question.get("asked") or 0}
    if server and server["state"] != "starting":
        return {"kind": "server", "what": server.get("name") or server.get("address") or "", "since": server.get("since") or 0}
    return None


def board(bridge) -> dict:
    """The chats by what they are doing now. Archived chats and chats in the trash stay out."""
    working, waiting, done = [], [], []
    now = time.time()
    for session in bridge.sessions.values():
        if session.get("archived"):
            continue
        agents = [agent for agent in (session.get("subagents") or {}).values() if agent.get("status") == "running"]
        card = {"id": session["id"], "title": session.get("title") or "", "project": "" if session.get("temporary") else Path(session["project"]).name,
                "branch": str((session.get("worktree") or {}).get("branch") or ""), "updated": session.get("updated") or "",
                "unread": bool(session.get("unread")), "queued": bool(session.get("queue_task"))}
        question = session.get("question")
        if question and session.get("status") == "waiting" or (question and question.get("subagent_id")):
            waiting.append({**card, "question": asked(question)})
        elif session.get("status") in {"running", "starting"} or agents or session.get("background_running"):
            finished, total = todo_progress(session)
            working.append({**card, **doing(session), "subagents": len(agents), "steps": steps(session),
                            "background": int(session.get("background_running") or 0), "todo_done": finished, "todo_total": total,
                            "started": (session.get("stats") or {}).get("turn_started")})
        else:
            answer = last_answer(session)
            if not answer or not answer.get("complete"):
                continue
            ended = stamp_seconds(session.get("updated"))
            if ended and now - ended > DONE_AGE:
                continue
            check = session.get("check") or {}
            done.append({**card, "files": changed_files(session), "failed": bool(answer.get("interrupted")),
                         "stopped": bool(answer.get("cancelled")), "elapsed": answer.get("elapsed"),
                         "check": check.get("status") if check.get("answer") == answer.get("id") else ""})
    done.sort(key=lambda row: str(row["updated"]), reverse=True)
    working.sort(key=lambda row: str(row["updated"]), reverse=True)
    return {"queue": [task for task in bridge.queue.view()["tasks"] if task["status"] == "waiting"] if bridge.queue.enabled() else [],
            "queue_on": bridge.queue.enabled(), "working": working, "waiting": waiting, "done": done[:DONE_SHOWN]}


def stamp_seconds(value) -> float:
    try:
        return datetime.fromisoformat(str(value)).timestamp() if value else 0.0
    except ValueError:
        return 0.0


class TaskQueue:
    def __init__(self, bridge):
        self.bridge = bridge
        self.path = bridge.settings.directory / "task-queue.json"
        self.tasks: list[dict] = []
        self.run = {"state": "idle", "id": "", "at": "", "started": None, "finished": None}
        self.options = {"continue_on_error": True, "defer_questions": True}
        self.held = False  # another program does not let the file be read: nothing is written over it
        self.load()

    # What is kept ----------------------------------------------------------------------------
    def load(self, wait=kept_file.WAIT):
        try:
            data, how = kept_file.read(self.path, lambda data: {**data, "tasks": list(data["tasks"])}, wait)
        except kept_file.Held as exc:
            if not self.held:
                print(f"Task queue: {exc}")
                self.bridge.tell_of_file("queueTitle", "held")
            self.held = True
            return
        added, self.tasks, self.held = self.tasks, [], False
        if how in {"restored", "lost"}:
            self.bridge.tell_of_file("queueTitle", how)
        if data is not None:
            self.take(data)
        self.tasks += added

    def take(self, data):
        for row in data["tasks"]:
            if isinstance(row, dict) and row.get("id") and row.get("text"):
                task = self.clean(row, row)
                task.update({key: row.get(key) for key in ("status", "chat", "started", "finished", "note", "files", "run", "created")})
                if task["status"] not in {"waiting", *OVER}:
                    # It was running, or asking, when the app closed: its chat's engine went with the app.
                    task.update(status="stopped", note={"key": "queueNoteClosed", "detail": ""}, finished=time.time())
                self.tasks.append(task)
        options = data.get("options") if isinstance(data.get("options"), dict) else {}
        self.options = {key: bool(options.get(key, default)) for key, default in self.options.items()}
        run = data.get("run") if isinstance(data.get("run"), dict) else {}
        if run.get("state") == "scheduled" and schedules.moment(run.get("at")):
            self.run.update(state="scheduled", at=run["at"])  # a start set for later is still wanted
        for key in ("id", "started", "finished"):
            self.run[key] = run.get(key) or self.run[key]
        if run.get("state") == "running":
            self.run["finished"] = self.run["finished"] or time.time()

    def save(self):
        if self.held:
            self.load(0)
        if not self.held:
            atomic_json(self.path, {"tasks": self.tasks, "run": self.run, "options": self.options}, keep_previous=True)

    def enabled(self) -> bool:
        return bool(self.bridge.settings.values.get("task_queue"))

    def changed(self):
        self.save()
        self.bridge.notify("queue", self.view())

    @staticmethod
    def clean(args, old=None) -> dict:
        text = str(args.get("text") or "").strip()
        if not text or len(text) > TEXT:
            raise ValueError(f"A task needs a text of at most {TEXT:,} characters")
        folder = str(args.get("folder") or "").strip()
        if folder and not Path(folder).is_dir() and old is None:
            raise ValueError("The folder of this task does not exist: " + folder)
        mode = str(args.get("permission_mode") or "")
        if mode not in MODES:
            raise ValueError("Unknown permission mode")
        return {"id": str((old or {}).get("id") or "task-" + uuid.uuid4().hex[:10]), "text": text,
                "folder": str(Path(folder).resolve()) if folder and Path(folder).is_dir() else folder,
                "model": str(args.get("model") or "").strip()[:200], "permission_mode": mode,
                "status": "waiting", "chat": "", "started": None, "finished": None, "note": None, "files": 0, "run": "",
                "created": (old or {}).get("created") or time.time()}

    def whose(self, task, before=None) -> str:
        """The connection a task's model was chosen with."""
        from .services.connections import chosen_with
        return chosen_with(self.bridge.settings.values, task, before)

    def find(self, identifier) -> dict:
        task = next((row for row in self.tasks if row["id"] == identifier), None)
        if task is None:
            raise ValueError("This task is no longer in the queue")
        return task

    def of_chat(self, sid) -> dict | None:
        return next((row for row in self.tasks if row["chat"] == sid and row["status"] in {"running", "asking"}), None)

    # What the page sees ----------------------------------------------------------------------
    def view(self) -> dict:
        rows = []
        for task in self.tasks:
            session = self.bridge.sessions.get(task["chat"]) if task["chat"] else None
            row = {**task, "title": first_line(task["text"]), "project": Path(task["folder"]).name if task["folder"] else "",
                   "chat_there": session is not None}
            if session is not None and task["status"] in {"running", "asking"}:
                row["steps"] = steps(session)
                if session.get("question"):
                    row["question"] = asked(session["question"])
            rows.append(row)
        counts = {name: sum(row["status"] == name for row in self.tasks) for name in ("waiting", "running", "asking", "done", "failed", "stopped")}
        return {"enabled": self.enabled(), "tasks": rows, "run": dict(self.run), "options": dict(self.options), "counts": counts}

    # What the page asks ----------------------------------------------------------------------
    def action(self, args) -> dict:
        action = str(args.get("action") or "state")
        if action != "state" and not self.enabled():
            raise ValueError("The task queue is switched off in Settings -> Schedule")
        if action == "add":
            if len(self.tasks) >= LIMIT:
                raise ValueError(f"At most {LIMIT} tasks; clear the finished ones")
            task = self.clean(args)
            self.tasks.append({**task, "connection": self.whose(task)})
            if self.run["state"] == "running":
                self.advance()
        elif action == "edit":
            task = self.find(args.get("id"))
            if task["status"] != "waiting":
                raise ValueError("Only a task that has not started can be changed")
            changed = {key: value for key, value in self.clean(args).items() if key in {"text", "folder", "model", "permission_mode"}}
            task.update(changed, connection=self.whose({**changed, "connection": args.get("connection")}, dict(task)))
        elif action == "remove":
            self.tasks.remove(self.find(args.get("id")))  # a task under way leaves its chat as it is
            if self.run["state"] == "running":
                self.advance()
        elif action == "move":
            task, before = self.find(args.get("id")), str(args.get("before") or "")
            self.tasks.remove(task)
            index = next((index for index, row in enumerate(self.tasks) if row["id"] == before), len(self.tasks))
            self.tasks.insert(index, task)
        elif action == "retry":
            task = self.find(args.get("id"))
            if task["status"] not in OVER:
                raise ValueError("This task is not over yet")
            self.tasks.remove(task)
            self.tasks.append({**task, "status": "waiting", "chat": "", "started": None, "finished": None, "note": None, "files": 0, "run": ""})
            if self.run["state"] == "running":
                self.advance()
        elif action == "clear":
            self.tasks = [row for row in self.tasks if row["status"] not in OVER]
        elif action == "options":
            self.options = {key: bool(args.get(key, value)) for key, value in self.options.items()}
            if self.run["state"] == "running":
                self.advance()
        elif action == "start":
            self.start()
            return self.view()
        elif action == "schedule":
            hour, minute = schedules.parse_time(str(args.get("time") or ""))
            when = datetime.now().replace(hour=hour, minute=minute, second=0, microsecond=0)
            if when <= datetime.now():
                when += timedelta(days=1)
            if self.run["state"] == "running":
                raise ValueError("The queue is running already")
            self.run.update(state="scheduled", at=when.isoformat())
        elif action == "stop":
            # No further task starts; the one under way goes on to its end in its chat.
            if self.run["state"] == "running":
                self.run.update(state="idle", finished=time.time())
            else:
                self.run.update(state="idle", at="")
        elif action != "state":
            raise ValueError("Unknown queue action")
        if action != "state":
            self.changed()
        return self.view()

    # The run ---------------------------------------------------------------------------------
    def tick(self, now: datetime | None = None):
        """Called every few seconds: a start set for a time happens when the time comes."""
        if self.held:
            self.load(0)
            if not self.held:
                self.changed()
        if self.run["state"] == "running" and not self.enabled():
            # Switched off in Settings while it ran: no further task starts.
            self.run.update(state="idle", finished=time.time())
            self.save()
        if self.run["state"] != "scheduled" or not self.enabled():
            return
        when = schedules.moment(self.run.get("at"))
        if when is not None and (now or datetime.now()) >= when:
            self.start()

    def start(self):
        if not any(row["status"] == "waiting" for row in self.tasks):
            raise ValueError("There is no task waiting in the queue")
        if self.run["state"] == "running":
            return
        self.run.update(state="running", id=uuid.uuid4().hex[:10], at="", started=time.time(), finished=None)
        self.advance()
        self.changed()

    def advance(self):
        """Start the next task when nothing holds the queue; end the run when none is left."""
        if self.run["state"] != "running" or not self.enabled():
            return
        while True:
            if any(row["status"] == "running" for row in self.tasks):
                return
            if not self.options["defer_questions"] and any(row["status"] == "asking" and row["run"] == self.run["id"] for row in self.tasks):
                return  # the queue waits for the user's answer
            task = next((row for row in self.tasks if row["status"] == "waiting"), None)
            if task is None:
                self.finish_run()
                return
            task.update(status="running", started=time.time(), run=self.run["id"], note=None)
            try:
                self.begin(task)
                return
            except Exception as exc:
                if not self.not_begun(task, exc):
                    return

    def not_begun(self, task, reason) -> bool:
        """Whether the queue goes on without it."""
        task.update(status="failed", finished=time.time(), note={"key": "queueNoteError", "detail": str(reason)[:300]})
        if not self.options["continue_on_error"]:
            self.finish_run()
        return self.options["continue_on_error"]

    def begin(self, task):
        """The task's own chat, with the task as its first message (open)."""
        from .bridge import temporary_folder
        bridge, values = self.bridge, self.bridge.settings.values
        folder, temporary = task["folder"], not task["folder"]
        if folder and not Path(folder).is_dir():
            raise ValueError("The folder of this task is gone: " + folder)
        bridge.its_connection(task)
        project = temporary_folder() if temporary else folder
        space = None if temporary else bridge.workspace_of(project=project)
        fresh, mode = uuid.uuid4().hex, values.get("worktree_mode", "off")
        if mode == "off" or temporary:
            return self.open(task, project, space, fresh, None, temporary)
        run = self.run["id"]

        def made(branch, error):
            if task not in self.tasks or task["status"] != "running" or task["run"] != run:
                return bridge.drop_branch(branch)  # taken out of the queue meanwhile
            try:
                if error is not None:
                    raise ValueError(error)
                self.open(task, project, space, fresh, branch)
            except Exception as exc:
                if self.not_begun(task, exc):
                    self.advance()
            self.changed()
        # A git project's task may work on a branch of its own, as a new chat does (Settings -> Agent): made aside.
        bridge.run_task(lambda: bridge.make_worktree(project, mode, fresh, space["id"] if space else ""), made)

    def open(self, task, project, space, fresh, branch, temporary=False):
        bridge = self.bridge
        session = bridge.store.create(branch["path"] if branch else project, bridge.settings.public(), fresh)
        if branch:
            session["worktree"] = branch
        session.update(title=first_line(task["text"]), workspace_id=space["id"] if space else "", queue_task=task["id"])
        if temporary:
            session["temporary"] = True
        bridge.sessions[session["id"]] = session
        try:
            bridge.send_message({"id": session["id"], "text": task["text"], "scheduled": bridge.settings.text("queueTitle"),
                                 "model": task["model"] or None, "connection": task.get("connection") or "", "permission_mode": task["permission_mode"] or None})
        except Exception:
            bridge.mark(session, True)  # the chat stays, empty, with the reason in the task's note
            raise
        task["chat"] = session["id"]

    def finish_run(self):
        self.run.update(state="idle", finished=time.time())
        mine = [row for row in self.tasks if row["run"] == self.run["id"]]
        counts = {name: sum(row["status"] == name for row in mine) for name in ("done", "asking", "failed", "stopped")}
        self.bridge.notify("queue_done", counts)
        text = self.bridge.settings.text
        line = text("queueDoneNote").replace("{done}", str(counts["done"])).replace("{asking}", str(counts["asking"])) \
            .replace("{failed}", str(counts["failed"] + counts["stopped"]))
        try:
            self.bridge.channels.notify("failed" if counts["failed"] else "finished", "Workroom Agent · " + text("queueTitle"), line)
        except Exception as exc:  # a broken channel never stops the queue
            print("Channels: " + str(exc))

    # What the chats tell ---------------------------------------------------------------------
    def chat_finished(self, sid, stopped=False):
        """The turn of a task's chat is over, with nothing more on its way. stopped: before its message
        reached the model."""
        task = self.of_chat(sid)
        session = self.bridge.sessions.get(sid)
        if task is None or session is None:
            return
        answer = last_answer(session)
        status = "stopped" if stopped or answer.get("cancelled") else "failed" if answer.get("interrupted") or not answer else "done"
        note = None
        if status == "failed":
            said = next((block.get("text") for block in reversed(answer.get("blocks") or []) if block.get("type") == "error"), "")
            note = {"key": "queueNoteError", "detail": " ".join(str(said or "").split())[:300]}
        check = session.get("check") or {}
        if status == "done" and check.get("answer") == answer.get("id") and check.get("status") == "failed":
            status, note = "failed", {"key": "queueNoteCheck", "detail": str(check.get("command") or "")[:200]}
        task.update(status=status, finished=time.time(), note=note, files=changed_files(session))
        if status != "done" and not self.options["continue_on_error"] and self.run["state"] == "running":
            self.finish_run()
        else:
            self.advance()
        self.changed()

    def chat_asked(self, sid, question):
        """A task's agent asks for an approval or has a question: the task waits for the user."""
        task = self.of_chat(sid)
        if task is None or task["status"] == "asking":
            return
        task["status"] = "asking"
        task["note"] = {"key": "queueNoteAsk", "detail": asked(question)["title"]}
        self.advance()
        self.changed()

    def chat_resolved(self, sid):
        """The user answered: the task is at work again."""
        task = self.of_chat(sid)
        session = self.bridge.sessions.get(sid)
        if task is None or task["status"] != "asking" or (session or {}).get("question"):
            return
        task.update(status="running", note=None)
        self.changed()

    def chat_gone(self, sid):
        """The chat was deleted, or its engine ended without a turn's end."""
        task = self.of_chat(sid)
        if task is None:
            return
        task.update(status="failed", finished=time.time(), note={"key": "queueNoteClosed", "detail": ""})
        if not self.options["continue_on_error"] and self.run["state"] == "running":
            self.finish_run()
        else:
            self.advance()
        self.changed()
