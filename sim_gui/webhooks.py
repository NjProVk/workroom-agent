"""Webhooks: the agent started from outside.

Each webhook has its own address and token, a folder to work in, its own instructions (a system
prompt for what to do with what arrives), a permission mode, and what to do once the agent is done:
commit and push with Git, run a command, notify the channels, stop the chat's engine.

    POST /hooks/<id>          Authorization: Bearer <token>
    {"message": "The parser broke: ...", "files": [{"name": "run.log", "content": "..."}], "wait": false}

starts a chat in the webhook's folder; the message and the files (saved in
<folder>/.workroom/incoming/<run>/) are its first message. The answer names the chat and a status
address; with "wait": true it comes when the agent is done. POST /answer is where the generic
webhook channel's server answers approvals. The server runs on the app's own thread pool; each
request that touches chats is handed to the window's thread and answered from there.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import secrets
import subprocess
import threading
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from PySide6.QtCore import QObject, Signal

from .services import connections, own_port
from .services.secrets import forget_key, protect, unprotect
from .services.workspace import SAFE_GIT
from .services.wrong import Wrong

LIMIT = 20 * 2 ** 20          # one request's body
INLINE = 20000                # files up to this many characters go into the message itself
NAME = re.compile(r"[\w .,()'&+/-]{1,60}")
FILE = re.compile(r"[^\w.\-]+")
MODES = {"default", "acceptEdits", "bypassPermissions", "plan"}
GIT = {"none", "commit", "push"}


def keyring_name(hook_id: str) -> str:
    return f"webhook:{hook_id}"


def handler_for(server: "WebhookServer"):
    class Handler(BaseHTTPRequestHandler):
        server_version = "WorkroomAgent"
        # A caller that opens a connection and sends nothing (or slowly) is let go.
        timeout = 20

        def log_message(self, *_args):
            pass

        def reply(self, status, body):
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def token(self, query):
            header = self.headers.get("Authorization", "")
            if header.lower().startswith("bearer "):
                return header[7:].strip()
            return self.headers.get("X-Workroom-Token", "") or (query.get("token") or [""])[0]

        def body(self):
            length = int(self.headers.get("Content-Length") or 0)
            if length > LIMIT:
                raise ValueError("The request is larger than 20 MB")
            if length < 0:  # read() of a negative length reads without end
                raise ValueError("Content-Length cannot be negative")
            raw = self.rfile.read(length) if length else b""
            if "json" in (self.headers.get("Content-Type") or "") or raw[:1] in (b"{", b"["):
                data = json.loads(raw.decode("utf-8") or "{}")
                if not isinstance(data, dict):
                    raise ValueError("Send a JSON object")
                return data
            return {"message": raw.decode("utf-8", errors="replace")}

        def do_GET(self):
            url = urlparse(self.path)
            parts = [part for part in url.path.split("/") if part]
            if parts == ["health"]:
                return self.reply(200, {"ok": True, "app": "Workroom Agent"})
            if len(parts) == 2 and parts[0] == "runs":
                status, body = server.call("status", {"chat": parts[1], "token": self.token(parse_qs(url.query))})
                return self.reply(status, body)
            self.reply(404, {"ok": False, "error": "Unknown address"})

        def do_POST(self):
            url = urlparse(self.path)
            parts = [part for part in url.path.split("/") if part]
            if len(parts) == 2 and parts[0] == "hooks" and not server.token_ok(parts[1], self.token(parse_qs(url.query))):
                # The token first: the body of a caller without it is never read.
                return self.reply(404, {"ok": False, "error": "Unknown webhook or wrong token"})
            try:
                data = self.body()
            except (ValueError, UnicodeDecodeError) as exc:
                return self.reply(400, {"ok": False, "error": str(exc)})
            if len(parts) == 2 and parts[0] == "hooks":
                # How long to wait is checked before anything starts: a refused call never leaves a
                # run behind that the caller, retrying, would start twice.
                wait = 0
                if data.get("wait"):
                    try:
                        wait = min(3600, max(5, int(float(data.get("timeout") or 600))))
                    except (TypeError, ValueError):
                        return self.reply(400, {"ok": False, "error": "timeout: a number of seconds, such as 600"})
                status, body = server.call("run", {"hook": parts[1], "token": self.token(parse_qs(url.query)), "data": data})
                if status == 202 and wait:
                    body = server.wait(body["chat_id"], wait)
                    status = 200
                return self.reply(status, body)
            if parts == ["answer"]:
                status, body = server.call("answer", {"token": str(data.get("token") or self.token(parse_qs(url.query))),
                                                      "value": data.get("value")})
                return self.reply(status, body)
            self.reply(404, {"ok": False, "error": "Unknown address"})

    return Handler


class WebhookServer(QObject):
    asked = Signal(object)

    def __init__(self, bridge):
        super().__init__()
        self.bridge = bridge
        self.httpd = None
        self.trouble = None  # why it does not listen: an OSError
        self.box_lock = threading.Lock()  # a call taken up by the window, or given up by its caller
        self.preparing = 0  # calls whose branch is being made
        self.runs: dict[str, dict] = {}
        self.history: dict[str, dict] = {}
        self.asked.connect(self.on_asked)

    @property
    def settings(self):
        return self.bridge.settings

    # The server ----------------------------------------------------------------------------
    def apply(self, force=False):
        """Start, stop or move the server as Settings say (force: the server mode's --server)."""
        wanted, place = bool(self.settings.values.get("webhooks_enabled") or force), self.place()
        if self.httpd is not None and (not wanted or self.httpd.server_address[:2] != place):
            self.stop()
        if not wanted:
            self.trouble = None
        elif self.httpd is None:
            try:
                self.httpd, self.trouble = own_port.serve(place, handler_for(self), "webhooks"), None
            except OSError as exc:
                self.trouble = exc
                print("Webhooks: " + self.error)

    def place(self) -> tuple[str, int]:
        return str(self.settings.values.get("webhooks_host") or "127.0.0.1"), int(self.settings.values.get("webhooks_port") or 8787)

    @property
    def error(self) -> str:
        return own_port.refused(self.trouble, self.place(), self.settings.values.get("language")) if self.trouble else ""

    def stop(self):
        if self.httpd is not None:
            self.httpd.shutdown()
            self.httpd.server_close()
            self.httpd = None

    def base_url(self) -> str:
        public = str(self.settings.values.get("webhooks_public_url") or "").rstrip("/")
        if public:
            return public
        if self.httpd is None:
            return ""
        host, port = self.httpd.server_address[:2]
        return f"http://{'127.0.0.1' if host in {'0.0.0.0', ''} else host}:{port}"

    def answer_url(self) -> str:
        return self.base_url() + "/answer" if self.httpd is not None else ""

    # The webhooks ----------------------------------------------------------------------------
    def rows(self) -> list[dict]:
        return list(self.settings.values.get("webhook_hooks") or [])

    def public(self, token: str = "") -> dict:
        base = self.base_url()
        values = self.settings.values
        hooks = []
        for row in self.rows():
            hooks.append({**row, "url": f"{base}/hooks/{row['id']}" if base else "",
                          "last": self.history.get(row["id"]),
                          "running": [chat for chat, run in self.runs.items() if run["hook"] == row["id"]]})
        result = {"enabled": bool(values.get("webhooks_enabled")), "host": values.get("webhooks_host"),
                  "port": values.get("webhooks_port"), "public_url": values.get("webhooks_public_url"),
                  "running": self.httpd is not None, "error": self.error, "base_url": base, "hooks": hooks,
                  # What a webhook can run besides the agent.
                  "schemes": [{"id": row["id"], "name": row["name"]} for row in self.bridge.schemes.rows()]}
        if token:
            result["token"] = token  # shown once, right after it is made
        return result

    def configure(self, args: dict) -> dict:
        """The server's own settings: on, the address it listens on, the address others use."""
        host = str(args.get("host") or "127.0.0.1").strip()
        if not re.fullmatch(r"[A-Za-z0-9.:\-]{1,100}", host):
            raise Wrong("Webhooks: enter an address such as 127.0.0.1 or 0.0.0.0", "wrongWebhookHost", field="host")
        port = int(args.get("port") or 8787)
        if not 1 <= port <= 65535:
            raise Wrong("Webhooks: the port is a number from 1 to 65535", "wrongNumber", field="port", low=1, high=65535)
        public = str(args.get("public_url") or "").strip().rstrip("/")
        if public and not re.fullmatch(r"https?://[^\s/@]+(/[^\s]*)?", public):
            raise Wrong("Webhooks: the public address is an http(s) address", "wrongAddress", field="public_url")
        self.settings.values.update(webhooks_enabled=bool(args.get("enabled")), webhooks_host=host,
                                    webhooks_port=port, webhooks_public_url=public)
        self.settings.keep()
        self.apply()
        return self.public()

    def save(self, args: dict) -> dict:
        rows = self.rows()
        identifier = str(args.get("id") or "")
        old = next((row for row in rows if row["id"] == identifier), None)
        if identifier and old is None:
            raise Wrong("This webhook no longer exists", "wrongWebhookGone")
        name = " ".join(str(args.get("name") or "").split())[:60]
        if not NAME.fullmatch(name):
            raise Wrong("Give the webhook a name: letters, digits and simple punctuation", "wrongWebhookName", field="name")
        # What a call runs: the agent with the settings below, or one of the schemes, which brings
        # its own folder, blocks, checks and steps after the work.
        scheme = str(args.get("scheme") or "")
        if scheme and not any(row["id"] == scheme for row in self.bridge.schemes.rows()):
            raise Wrong("This scheme no longer exists", "wrongWebhookScheme", field="scheme")
        raw = str(args.get("project") or "").strip()
        folder = Path(raw).expanduser() if raw else None  # Path("") would be the current folder
        if not scheme and not (folder and folder.is_dir()):
            raise Wrong("Choose an existing folder for the webhook to work in", "wrongWebhookFolder", field="project")
        mode = str(args.get("permission_mode") or "acceptEdits")
        git = str(args.get("git") or "none")
        if mode not in MODES or git not in GIT:
            raise ValueError("Unknown permission mode or Git step")
        row = {"id": identifier or secrets.token_hex(5), "name": name, "enabled": bool(args.get("enabled", True)),
               "scheme": scheme, "project": str(folder.resolve()) if folder and folder.is_dir() else "",
               "instructions": str(args.get("instructions") or "")[:20000],
               "permission_mode": mode, "model": str(args.get("model") or "").strip()[:200], "git": git,
               "after_command": str(args.get("after_command") or "")[:2000], "notify": bool(args.get("notify", True)),
               "worktree": bool(args.get("worktree")),
               "close_engine": bool(args.get("close_engine", True))}
        row["connection"] = connections.chosen_with(self.settings.values, {**row, "connection": args.get("connection")}, old)
        token = ""
        stored = dict(self.settings.values.get("protected_hook_tokens") or {})
        if old is None or args.get("new_token"):
            token = secrets.token_urlsafe(24)
            if row["id"] in stored:
                forget_key(stored[row["id"]], keyring_name(row["id"]))
            stored[row["id"]] = protect(token, keyring_name(row["id"]))
        rows = [row if item["id"] == row["id"] else item for item in rows] if old else rows + [row]
        if len(rows) > 50:
            raise Wrong("At most 50 webhooks", "wrongTooMany", most=50)
        self.settings.values["webhook_hooks"] = rows
        self.settings.values["protected_hook_tokens"] = stored
        self.settings.keep()
        return {"id": row["id"], **self.public(token)}

    def delete(self, identifier: str) -> dict:
        stored = dict(self.settings.values.get("protected_hook_tokens") or {})
        if identifier in stored:
            forget_key(stored.pop(identifier), keyring_name(identifier))
        self.settings.values["webhook_hooks"] = [row for row in self.rows() if row["id"] != identifier]
        self.settings.values["protected_hook_tokens"] = stored
        self.settings.keep()
        return self.public()

    def token_ok(self, hook_id: str, token: str) -> bool:
        stored = (self.settings.values.get("protected_hook_tokens") or {}).get(hook_id)
        return bool(stored and token and secrets.compare_digest(unprotect(stored, keyring_name(hook_id)), token))

    # From the server's threads to the window's ----------------------------------------------
    def call(self, kind: str, payload: dict, timeout: float = 30):
        box = {"kind": kind, "payload": payload, "done": threading.Event(), "result": (500, {"ok": False, "error": "No answer"})}
        self.asked.emit(box)
        if not box["done"].wait(timeout):
            with self.box_lock:
                if not box.get("started"):
                    # Never taken up: it never will be, so the caller may safely try again.
                    box["abandoned"] = True
                    return 503, {"ok": False, "error": "The app is busy; try again"}
            # Taken up and still starting (a large repository's branch): a "try again" would start
            # the same run twice, so the caller waits for it.
            if not box["done"].wait(300):
                return 202, {"ok": True, "status": "starting"}
        return box["result"]

    def on_asked(self, box):
        with self.box_lock:
            if box.get("abandoned"):
                return  # the caller was told to try again; this one must not start as well
            box["started"] = True
        self.answer(box, lambda: getattr(self, "handle_" + box["kind"])(box["payload"]))

    def answer(self, box, handle):
        """handle() has the answer, or (work, then): what takes long is done aside, and then(its result, its error) has it."""
        try:
            result = handle()
            if callable(result[0]):
                work, then = result
                return self.bridge.run_task(work, lambda made, error: self.answer(box, lambda: then(made, error)))
            box["result"] = result
        except ValueError as exc:
            box["result"] = (400, {"ok": False, "error": str(exc)})
        except Exception as exc:  # the caller gets the reason, the app goes on
            box["result"] = (500, {"ok": False, "error": f"{type(exc).__name__}: {exc}"})
        box["done"].set()

    def handle_answer(self, payload):
        result = self.bridge.channels.answer_by_token(payload["token"], payload["value"])
        return (200 if result["ok"] else 409), result

    def handle_status(self, payload):
        chat = str(payload["chat"])
        run = self.runs.get(chat) or next((row for row in self.history.values() if row.get("chat_id") == chat), None)
        if run is None or not self.token_ok(run["hook"], payload["token"]):
            return 404, {"ok": False, "error": "Unknown run"}
        return 200, self.status_of(chat, run)

    def status_of(self, chat: str, run: dict) -> dict:
        # A scheme's run answers from the scheme's own chat once it exists.
        session = self.bridge.sessions.get(run.get("chat") or chat) or {}
        answer = next((block.get("text", "") for message in reversed(session.get("messages") or [])
                       if message.get("role") == "assistant" for block in reversed(message.get("blocks") or [])
                       if block.get("type") == "content"), "")
        last = next((message for message in reversed(session.get("messages") or []) if message.get("role") == "assistant"), {})
        facts = {"facts": {**last["facts"], **self.bridge.facts_line(last)}} if last.get("facts") else {}  # Settings -> Agent
        return {"ok": True, "chat_id": chat, "status": run.get("status", "running"), "answer": answer[-8000:], **facts,
                "after": run.get("after") or [], "started": run.get("started"), "finished": run.get("finished")}

    def handle_run(self, payload):
        hook = next((row for row in self.rows() if row["id"] == payload["hook"]), None)
        if hook is None or not self.token_ok(hook["id"], payload["token"]):
            return 404, {"ok": False, "error": "Unknown webhook or wrong token"}
        if not hook.get("enabled", True):
            return 409, {"ok": False, "error": "This webhook is switched off"}
        if len(self.runs) + self.preparing >= 4:
            return 429, {"ok": False, "error": "Four webhook runs are working already; try again later"}

        def begun(branch=None):
            chat, base = self.start(hook, payload["data"], branch), self.base_url()
            return 202, {"ok": True, "chat_id": chat, "status_url": f"{base}/runs/{chat}" if base else ""}
        if not hook.get("worktree") or hook.get("scheme") or not Path(hook["project"]).is_dir():
            return begun()

        def made(branch, error):
            self.preparing -= 1
            if error is not None:
                raise ValueError(error)
            try:
                return begun(branch)
            except Exception:
                self.bridge.drop_branch(branch)
                raise
        self.preparing += 1
        return lambda: self.own_branch(hook), made

    def own_branch(self, hook: dict) -> dict | None:
        """Each call on a branch of its own: what arrived and the agent's work stay in its worktree. None: no repository."""
        from .services import worktrees
        if not worktrees.top(hook["project"]):
            return None
        key = secrets.token_hex(4)
        return worktrees.create(self.settings.directory, hook["project"], f"hook-{key}", f"{worktrees.PREFIX}{worktrees.slug(hook['name'])}-{key}")

    # A run -----------------------------------------------------------------------------------
    def start(self, hook: dict, data: dict, branch: dict | None = None) -> str:
        """One call: the agent in the webhook's folder (branch: in its own copy of it), or the webhook's scheme."""
        if hook.get("scheme"):
            return self.start_scheme(hook, data)
        project = Path(hook["project"])
        if not project.is_dir():
            raise ValueError("The webhook's folder is gone: " + hook["project"])
        try:
            self.bridge.its_connection(hook)
        except ValueError as exc:  # whoever called hears it too, and may be a program
            self.bridge.channels.notify("failed", f"Workroom Agent · {hook['name']}", str(exc))
            raise
        own = str(project)
        if branch:
            project = Path(branch["path"])
        parts, first = self.incoming(hook, data, project, "This chat was started by")
        session = self.bridge.store.create(str(project), self.settings.public())
        if branch:
            session["worktree"] = branch
        space = self.bridge.workspace_of(project=own)
        session.update(title=f"⚡ {hook['name']}: {first}", workspace_id=space["id"] if space else "")
        self.bridge.sessions[session["id"]] = session
        self.runs[session["id"]] = {"hook": hook["id"], "status": "running", "started": time.time(),
                                    "event": threading.Event(), "first": first, "chat_id": session["id"], "project": str(project),
                                    # What was already changed: the Git step afterwards leaves it out.
                                    "git_before": at_start(str(project)) if hook.get("git") in {"commit", "push"} else None}
        self.bridge.send_message({"id": session["id"], "text": "\n\n".join(parts), "scheduled": "webhook " + hook["name"],
                                  "permission_mode": hook["permission_mode"], "model": hook.get("model") or None, "connection": hook.get("connection") or ""})
        self.bridge.channels.notify("webhook", f"Workroom Agent · {hook['name']}",
                                    self.settings.text("webhookStarted").replace("{name}", hook["name"]) + "\n\n" + first,
                                    session, "low")
        return session["id"]

    def start_scheme(self, hook: dict, data: dict) -> str:
        """The scheme works in its own folder, with its own blocks, checks and steps after the work;
        what arrived and the webhook's instructions are its task. The run's id stands for it in
        /runs/<id> until the scheme's chat exists (a first run may wait for the engine's tools)."""
        scheme = next((row for row in self.bridge.schemes.rows() if row["id"] == hook["scheme"]), None)
        if scheme is None:
            raise ValueError("The webhook's scheme no longer exists")
        project = Path(scheme.get("project") or self.settings.values.get("default_project", ""))
        if not str(project) or not project.is_dir():
            raise ValueError("Choose a folder for the scheme to work in")
        parts, first = self.incoming(hook, data, project, "This task was sent by")
        key = "scheme-" + secrets.token_hex(6)
        run = {"hook": hook["id"], "status": "running", "started": time.time(), "event": threading.Event(),
               "first": first, "chat_id": key, "scheme": scheme["id"], "chat": ""}
        self.runs[key] = run

        def started(scheme_run):
            run["chat"] = scheme_run["chat"]

        def failed(reason):
            self.close_run(key, "failed", [{"step": "start", "ok": False, "output": reason}])

        def done(scheme_run):
            steps = (scheme_run.get("checks") or []) + (scheme_run.get("after") or [])
            ok = scheme_run["status"] == "done" and all(row["ok"] for row in steps)
            self.close_run(key, "done" if ok else "failed", steps)
        try:
            self.bridge.schemes.start(scheme["id"], "\n\n".join(parts),
                                      {"title": first, "started": started, "failed": failed, "done": done, "hook": hook["id"]})
        except Exception:
            self.runs.pop(key, None)
            raise
        self.bridge.channels.notify("webhook", f"Workroom Agent · {hook['name']}",
                                    self.settings.text("webhookStarted").replace("{name}", hook["name"]) + "\n\n" + first,
                                    self.bridge.sessions.get(run["chat"]), "low")
        return key

    def incoming(self, hook: dict, data: dict, project: Path, opening: str) -> tuple[list[str], str]:
        """What a call brought, as the text the agent or the scheme starts from: the webhook's
        instructions, the message, the data, and the files (saved in the project's
        .workroom/incoming, never committed; short text files also inline)."""
        message = str(data.get("message") or data.get("text") or "").strip()
        extra = data.get("data")
        files = data.get("files") if isinstance(data.get("files"), list) else []
        if not message and not files and extra is None:
            raise ValueError("Send a message, files or data")
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        saved, inline = [], []
        incoming = project / ".workroom" / "incoming" / f"{stamp}-{secrets.token_hex(2)}"
        for row in files[:20]:
            if not isinstance(row, dict):
                continue
            name = FILE.sub("_", str(row.get("name") or "file.txt")).strip("._")[:100] or "file.txt"
            raw = base64.b64decode(row.get("content") or "") if row.get("base64") else str(row.get("content") or "").encode("utf-8")
            incoming.mkdir(parents=True, exist_ok=True)
            # What arrives (logs, dumps) is never committed by the Git step: .workroom ignores itself.
            ignore = project / ".workroom" / ".gitignore"
            if not ignore.exists():
                ignore.write_text("*\n", encoding="utf-8")
            target = incoming / name
            target.write_bytes(raw)
            relative = target.relative_to(project).as_posix()
            saved.append(relative)
            text = raw.decode("utf-8", errors="replace") if not row.get("base64") else ""
            if text and sum(len(part) for part in inline) + len(text) <= INLINE:
                inline.append(f"<incoming_file path={json.dumps(relative)}>\n{text}\n</incoming_file>")
        parts = [f"[{opening} the webhook \"{hook['name']}\" at {datetime.now():%Y-%m-%d %H:%M}. "
                 "Nobody is watching it live: do the work, then say in a few lines what you did and how it ended.]"]
        if hook.get("instructions"):
            parts.append(f"<webhook_instructions>\n{hook['instructions']}\n</webhook_instructions>")
        if message:
            parts.append(f"<incoming_message>\n{message[:100000]}\n</incoming_message>")
        if extra is not None:
            parts.append("<incoming_data>\n" + json.dumps(extra, ensure_ascii=False, indent=1)[:50000] + "\n</incoming_data>")
        if saved:
            parts.append("Files that came with it (in the project): " + ", ".join(saved))
        parts += inline
        return parts, (message.splitlines() or [hook["name"]])[0][:60]

    def wait(self, chat: str, seconds: float) -> dict:
        run = self.runs.get(chat)
        if run is not None:
            run["event"].wait(seconds)
        status, body = self.call("status_any", {"chat": chat})
        return body

    def handle_status_any(self, payload):
        chat = payload["chat"]
        run = self.runs.get(chat) or next((row for row in self.history.values() if row.get("chat_id") == chat), None)
        return 200, self.status_of(chat, run or {"status": "unknown"})

    def finished(self, chat: str, failed: bool = False):
        """The run's turn is over (Bridge.receive): the steps after it, then the report."""
        run = self.runs.get(chat)
        if run is None or run.get("finishing") or run.get("scheme"):
            return  # a scheme's run ends when the scheme says so
        hook = next((row for row in self.rows() if row["id"] == run["hook"]), None)
        run["finishing"] = True
        if hook is None:
            self.close_run(chat, "failed" if failed else "done", [])
            return
        project = run.get("project") or hook["project"]  # its own branch's folder, when it has one

        def after():
            return [] if failed else steps_after(project, f"{hook['name']}: {run['first']}", hook.get("git"), run.get("git_before"),
                                                 [hook["after_command"]] if hook.get("after_command") else [], self.settings.values.get("secret_guard", True))

        def done(steps, error):
            steps = steps or ([{"step": "after", "ok": False, "output": str(error)}] if error else [])
            self.close_run(chat, "failed" if failed or any(not row["ok"] for row in steps) else "done", steps)
        self.bridge.run_task(after, done)

    def close_run(self, chat: str, status: str, steps: list):
        run = self.runs.pop(chat, None)
        if run is None:
            return
        run.update(status=status, after=steps, finished=time.time())
        self.history[run["hook"]] = {key: value for key, value in run.items() if key not in {"event", "finishing"}}
        hook = next((row for row in self.rows() if row["id"] == run["hook"]), {})
        session = self.bridge.sessions.get(chat)
        if run.get("scheme") and run.get("chat"):
            # The scheme ran: it tells the channels and closes its engines by its own settings.
            run["event"].set()
            return
        # The agent's run, or a scheme that never started: the webhook tells the channels.
        if hook.get("notify", True) and (session is not None or run.get("scheme")):
            told = self.status_of(chat, run)
            lines = [self.settings.text("webhookDone" if status == "done" else "webhookFailed").replace("{name}", hook.get("name", "")),
                     "", told["answer"][-1500:]]
            lines += ["", told["facts"]["text"]] if told.get("facts") else []
            lines += [step_line(row) for row in steps]
            self.bridge.channels.notify("webhook", f"Workroom Agent · {hook.get('name', '')}", "\n".join(lines).strip(),
                                        session, "normal" if status == "done" else "high")
        if hook.get("close_engine", True) and session is not None and session.get("status") == "idle":
            self.bridge.replace_process(chat)
        run["event"].set()

    def close(self):
        self.stop()
        for run in self.runs.values():
            run["event"].set()


# Nobody watches a run's steps: git never stops to ask for a password or open a sign-in window.
QUIET_GIT = {"GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never", "GIT_EDITOR": "true"}


def run_shell(folder: str, line: list | str, timeout: int = 600, given: str | None = None) -> tuple[bool, str]:
    try:
        result = subprocess.run(line, cwd=folder, shell=isinstance(line, str), capture_output=True, text=True,
                                encoding="utf-8", errors="replace", timeout=timeout, input=given,
                                env={**os.environ, **QUIET_GIT})
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, f"{type(exc).__name__}: {exc}"
    return result.returncode == 0, ((result.stdout or "") + (result.stderr or "")).strip()[-4000:]


def changed_files(folder: str) -> dict[str, str] | None:
    """The files git sees changed in the folder (untracked ones too), each with a fingerprint of
    its content ("-" when deleted); None when the folder is no git repository."""
    try:
        result = subprocess.run(["git", *SAFE_GIT, "status", "--porcelain", "-z", "--untracked-files=all"], cwd=folder,
                                capture_output=True, timeout=60, env={**os.environ, **QUIET_GIT})
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode != 0:
        return None
    paths, rows = [], result.stdout.decode("utf-8", "replace").split("\0")
    index = 0
    while index < len(rows):
        row = rows[index]
        index += 1
        if len(row) < 4:
            continue
        paths.append(row[3:])
        if row[0] in "RC" and index < len(rows):  # a rename: the old path comes next
            paths.append(rows[index])
            index += 1
    found = {}
    for path in paths:
        target = Path(folder) / path
        try:
            found[path] = hashlib.sha1(target.read_bytes()).hexdigest() if target.is_file() else "-"
        except OSError:
            found[path] = "?"
    return found


def head(folder: str) -> str:
    """The commit the folder is on; "" before the first one."""
    ok, said = run_shell(folder, ["git", *SAFE_GIT, "rev-parse", "--verify", "-q", "HEAD"], timeout=60)
    found = re.search(r"\b[0-9a-f]{40,64}\b", said) if ok else None  # its warnings come along
    return found.group() if found else ""


def at_start(folder: str) -> dict | None:
    """What git sees as a run begins: the files changed already, and the commit it is on. None when git does not say."""
    files = changed_files(folder)
    return None if files is None else {"files": files, "head": head(folder)}


def keys_in(folder: str, *shown, but=()) -> str:
    """Where the lines git shows (a diff, a log) hold what looks like a key: "config.py:3 (...)", or "". The agent's own commit
    asks the user about one (engine/secret_guard.py); here nobody is asked, so it does not go."""
    from .engine.secret_guard import added, git
    hits = [hit for hit in added(git(Path(folder), "-c", "core.quotepath=off", *shown, "-U0", "--no-color", "--no-ext-diff") or "") if hit[0] not in but]
    return ", ".join(f"{path}:{line} ({label})" for path, line, label in list(dict.fromkeys(hits))[:5])


KEY = "It would carry what looks like a key: {}. Move it into a file git ignores, such as .env. "


def git_steps(folder: str, message: str, push: bool, before: dict | None, keys: bool = True) -> list[dict]:
    """What the run changed, in one commit, then the push. Only the run's own files go in: before (at_start()) names what
    was already changed then (the user's own work, files never meant for git), which stays out; a file changed before and
    by the run stays out too, and the step says so. Nothing of the run's to commit is fine, and then nothing is pushed
    either: what else is on the branch is the user's. keys: what looks like a key is neither committed nor pushed."""
    steps = []
    now = changed_files(folder)
    if now is None:
        return [{"step": "git status", "ok": False, "output": "Not a git repository, or git did not answer"}]
    if before is None:
        return [{"step": "git status", "ok": False, "output": "Git did not say what was changed already when the run began, so the run's work cannot be told "
                                                              "from yours. Nothing was committed" + (" or pushed" if push else "")}]
    files = before["files"]
    mine = sorted(path for path in now if path not in files)
    left = sorted(path for path in now if path in files and files[path] != now[path])
    note = ("Left out, changed before the run too: " + ", ".join(left[:20]) + (" …" if len(left) > 20 else "")) if left else ""
    if mine:
        listed, listing = "\0".join(mine) + "\0", ["--pathspec-from-file=-", "--pathspec-file-nul"]
        ok, output = run_shell(folder, ["git", *SAFE_GIT, "add", "-A", *listing], given=listed)
        steps.append({"step": "git add", "ok": ok, "output": output})
        if not ok:
            return steps
        found = keys_in(folder, "diff", "--cached", but=files) if keys else ""
        if found:
            run_shell(folder, ["git", *SAFE_GIT, "reset", "-q", *listing], given=listed)
            return [*steps[:-1], {"step": "git commit", "ok": False, "output": KEY.format(found) + "Nothing was committed" + (" or pushed" if push else "")}]
        ok, output = run_shell(folder, ["git", *SAFE_GIT, "commit", "-m", message, *listing], given=listed)
        steps.append({"step": "git commit", "ok": ok, "output": "\n".join(part for part in (output, note) if part)})
        if not ok:
            return steps
    else:
        steps.append({"step": "git commit", "ok": True, "output": "\n".join(part for part in ("nothing to commit", note) if part)})
    if push and head(folder) == before["head"]:  # the agent may have committed by itself
        steps.append({"step": "git push", "ok": True, "output": "nothing new to push"})
    elif push:
        found = keys_in(folder, "log", "-p", "HEAD", "--not", "--remotes") if keys else ""
        if found:
            return [*steps, {"step": "git push", "ok": False, "output": KEY.format(found) + "Nothing was pushed"}]
        # The branch goes as it is, and with it what the user had committed and not pushed yet: said.
        _, count = run_shell(folder, ["git", "rev-list", "--count", before["head"], "--not", "--remotes"]) if before["head"] else (True, "0")
        line = ["git", "push"]
        # A branch never pushed has no upstream: it goes to origin (or the only remote there is)
        # under its own name, and tracks it from then on.
        tracked, _ = run_shell(folder, ["git", "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}"])
        if not tracked:
            _, remotes = run_shell(folder, ["git", "remote"])
            names = remotes.split()
            remote = "origin" if "origin" in names else names[0] if len(names) == 1 else ""
            if remote:
                line = ["git", "push", "--set-upstream", remote, "HEAD"]
        ok, output = run_shell(folder, line)
        along = f"Commits made before the run went along: {count}" if ok and count.isdigit() and int(count) else ""
        steps.append({"step": "git push", "ok": ok, "output": "\n".join(part for part in (output, along) if part)})
    return steps


def steps_after(folder: str, message: str, git: str | None, before: dict | None, commands: list[str], keys: bool = True) -> list[dict]:
    """The steps after a run, one after another: the commit, the push, the commands. The first that fails is the last one
    run: a deploy after a push that did not go would put the old work out."""
    steps = []
    if git in {"commit", "push"} and (Path(folder) / ".git").exists():
        steps += git_steps(folder, message, git == "push", before, keys)
    for line in commands:
        failed = next((row["step"] for row in steps if not row["ok"]), "")
        steps.append({"step": line[:80], "ok": False, "output": f"Not run: {failed} failed"} if failed else command(folder, line))
    return steps


def step_line(row: dict) -> str:
    """One step of the steps after a run, for a notification: its mark, its name, its output."""
    output = str(row.get("output") or "").strip()
    return f"{'✓' if row['ok'] else '✗'} {row['step']}" + (f": {output[-300:]}" if output else "")


def command(folder: str, line: str) -> dict:
    ok, output = run_shell(folder, line)
    return {"step": line[:80], "ok": ok, "output": output}
