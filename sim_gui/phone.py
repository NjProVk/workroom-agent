"""The page for a phone on the local network (Settings -> Phone, off until switched on).

A small web server of the app's own, apart from the interface's: the phone opens the computer's
address in its browser and sees the chats, what each one is doing, an approval to answer, the
changes; it can write to a chat, stop a turn and put a turn's files back, unless the page is set
to look only.

A phone is let in by a pairing code the computer shows: six digits, good for five minutes and for
one phone, dead after five wrong tries. A paired phone carries a random key in a cookie; the app
keeps only its hash, and the user can take a phone's access back at any time. Every address but
the page itself and the pairing asks for that cookie. The address a request names must be this
computer's own (a page of another site cannot reach the server under a name of its own).

The server speaks plain HTTP: it is for the user's own network, not for the internet. The pages
are served from frontend/phone/; they keep nothing but that cookie.
"""
from __future__ import annotations

import hashlib
from http.server import BaseHTTPRequestHandler
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import socket
import threading
import time
from urllib.parse import parse_qs, urlparse

from PySide6.QtCore import QObject, Signal

from . import i18n, task_queue
from .server_said import said
from .engine.subagent_questions import at_computer
from .services import own_port, points

PAGES = Path(__file__).resolve().parent / "frontend" / "phone"
FILES = {"/": ("index.html", "text/html; charset=utf-8"), "/phone.js": ("phone.js", "text/javascript; charset=utf-8"),
         "/aim.js": ("../aim.js", "text/javascript; charset=utf-8"),  # the window's own: a touch meant for what stood there before goes nowhere
         "/way.js": ("../way.js", "text/javascript; charset=utf-8"),  # the window's own: which way a line is read
         "/change_lines.js": ("../change_lines.js", "text/javascript; charset=utf-8"),  # and how the change of a file is shown
         "/phone.css": ("phone.css", "text/css; charset=utf-8")}
POLICY = "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:; base-uri 'none'; form-action 'none'"
COOKIE = "workroom_phone"
HOST = "0.0.0.0"  # from any device of the local network
# The interface's own words the phone page uses too.
SHARED_TEXTS = {"back", "changes", "answer", "approve", "denyAction", "untitled", "answerPlaceholder", "turnRevert", "turnFiles", "diffLine", "diffLines", "hunkNewFile", "hunkCut"}
CODE_LIFE = 300
CODE_TRIES = 5
DEVICES = 20
BODY = 64 * 1024
CHATS = 40
RECENT = 7 * 24 * 3600
STEPS = 14
ANSWER = 6000
DIFF_FILES = 20
DIFF_LINES = 240


def addresses() -> list[str]:
    """This computer's addresses on its networks, the one the system would use first."""
    found = []
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("10.255.255.255", 1))  # no packet is sent: only the route is asked for
            found.append(probe.getsockname()[0])
    except OSError:
        pass
    try:
        for row in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            found.append(row[4][0])
    except OSError:
        pass
    result = []
    for address in found:
        try:
            parsed = ipaddress.ip_address(address)
        except ValueError:
            continue
        if not parsed.is_loopback and not parsed.is_link_local and address not in result:
            result.append(address)
    return result


def device_name(agent: str) -> str:
    """What a browser calls its device, in a few words."""
    agent = str(agent or "")
    if "iPhone" in agent:
        return "iPhone"
    if "iPad" in agent:
        return "iPad"
    inside = re.search(r"\(([^)]*)\)", agent)
    parts = [part.strip() for part in inside.group(1).split(";")] if inside else []
    if "Android" in agent:
        model = next((part.split(" Build")[0] for part in reversed(parts) if part and not part.startswith(("Linux", "Android", "wv", "U")) and len(part) < 40), "")
        return model if model and model != "K" else "Android"
    for name in ("Windows", "Macintosh", "Linux"):
        if name in agent:
            return {"Macintosh": "Mac"}.get(name, name)
    return "Browser"


def icon_png(size=180) -> bytes:
    """The app's logo for the phone's tab and its home screen, drawn on the window's thread."""
    try:
        from PySide6.QtCore import QBuffer, QIODevice
        from . import brand
        buffer = QBuffer()
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        brand.image(size).save(buffer, "PNG")
        return bytes(buffer.data())
    except Exception:
        return b""


def handler_for(server: "PhoneServer"):
    class Handler(BaseHTTPRequestHandler):
        server_version = "WorkroomAgent"
        protocol_version = "HTTP/1.1"
        # A device that opens a connection and sends nothing (or slowly) is let go.
        timeout = 20

        def log_message(self, *_args):
            pass

        def send(self, status, body, kind="application/json; charset=utf-8", cookie=""):
            data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy", POLICY)
            if cookie:
                self.send_header("Set-Cookie", cookie)
            self.end_headers()
            self.wfile.write(data)

        def own_host(self) -> bool:
            """The address the request names is this computer's: a number, or its own name."""
            host = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]").lower()
            if host in {"localhost", socket.gethostname().lower()}:
                return True
            try:
                ipaddress.ip_address(host)
                return True
            except ValueError:
                return False

        def key(self) -> str:
            for part in (self.headers.get("Cookie") or "").split(";"):
                name, _, value = part.strip().partition("=")
                if name == COOKIE:
                    return value
            return ""

        def do_GET(self):
            url = urlparse(self.path)
            if not self.own_host():
                return self.send(403, {"error": "forbidden"})
            if url.path == "/icon.png":
                return self.send(200, server.icon, "image/png") if server.icon else self.send(404, {"error": "not found"})
            if url.path in FILES:
                name, kind = FILES[url.path]
                try:
                    return self.send(200, (PAGES / name).read_bytes(), kind)
                except OSError:
                    return self.send(404, {"error": "not found"})
            if not url.path.startswith("/api/"):
                return self.send(404, {"error": "not found"})
            query = {key: values[0] for key, values in parse_qs(url.query).items()}
            self.answer(url.path[5:], query)

        def do_POST(self):
            url = urlparse(self.path)
            if not self.own_host() or not url.path.startswith("/api/"):
                return self.send(403, {"error": "forbidden"})
            # A form of another site cannot send this header; the page's own requests do.
            if self.headers.get("X-Workroom") != "1":
                return self.send(403, {"error": "forbidden"})
            try:
                length = int(self.headers.get("Content-Length") or 0)
                if length > BODY:
                    return self.send(413, {"error": "too large"})
                if length < 0:  # read() of a negative length reads without end
                    raise ValueError
                data = json.loads(self.rfile.read(length).decode("utf-8") or "{}") if length else {}
                if not isinstance(data, dict):
                    raise ValueError
            except (ValueError, UnicodeDecodeError):
                return self.send(400, {"error": "bad request"})
            self.answer(url.path[5:], data, post=True)

        def answer(self, name, data, post=False):
            payload = {"name": name, "data": data, "post": post, "key": self.key(), "ip": self.client_address[0],
                       "agent": self.headers.get("User-Agent") or ""}
            status, body, cookie = server.call(payload)
            if status == 200 and isinstance(body, dict) and body.get("_changes"):
                # The files' differences are read here, off the window's thread.
                body = server.changes(body["_changes"])
            self.send(status, body, cookie=cookie)

    return Handler


class PhoneServer(QObject):
    asked = Signal(object)

    def __init__(self, bridge):
        super().__init__()
        self.bridge = bridge
        self.httpd = None
        self.trouble = None  # why it does not listen: an OSError
        self.code = None  # {"value", "until", "tries"}
        self.icon = b""
        self.tries: dict[str, list[float]] = {}  # address -> when it tried a code
        self.asked.connect(self.on_asked)

    @property
    def settings(self):
        return self.bridge.settings

    @property
    def values(self):
        return self.bridge.settings.values

    # The server ------------------------------------------------------------------------------
    def apply(self):
        """Start, stop or move the server as the settings say."""
        wanted = bool(self.values.get("phone_page"))
        port = int(self.values.get("phone_port") or 8765)
        if self.httpd is not None and (not wanted or self.httpd.server_address[1] != port):
            self.stop()
        if not wanted:
            self.code = self.trouble = None
        if wanted and self.httpd is None:
            self.icon = self.icon or icon_png()
            try:
                self.httpd, self.trouble = own_port.serve((HOST, port), handler_for(self), "phone"), None
            except OSError as exc:
                self.trouble = exc

    @property
    def error(self) -> str:
        return own_port.refused(self.trouble, (HOST, self.port()), self.values.get("language")) if self.trouble else ""

    def stop(self):
        if self.httpd is not None:
            self.httpd.shutdown()
            self.httpd.server_close()
            self.httpd = None

    def close(self):
        self.stop()

    def port(self) -> int:
        return self.httpd.server_address[1] if self.httpd is not None else int(self.values.get("phone_port") or 8765)

    # What Settings shows and asks --------------------------------------------------------------
    def devices(self) -> list[dict]:
        return [row for row in self.values.get("protected_phone_devices") or [] if isinstance(row, dict)]

    def view(self) -> dict:
        from .services import qr
        found = addresses()
        url = f"http://{found[0]}:{self.port()}/" if found else ""
        code = self.code if self.code and self.code["until"] > time.time() and self.code["tries"] < CODE_TRIES else None
        return {"enabled": bool(self.values.get("phone_page")), "running": self.httpd is not None, "error": self.error,
                "port": self.port(), "addresses": [f"http://{address}:{self.port()}/" for address in found], "url": url,
                "qr": ["".join("1" if cell else "0" for cell in row) for row in qr.matrix(url)] if url and self.httpd is not None else [],
                "code": code["value"] if code else "", "code_until": code["until"] if code else 0,
                "view_only": bool(self.values.get("phone_view_only")),
                "devices": [{key: row.get(key) for key in ("id", "name", "added", "seen")} for row in self.devices()]}

    def action(self, args) -> dict:
        action = str(args.get("action") or "state")
        if action == "code":
            if self.httpd is None:
                raise ValueError(self.error or "Switch the phone page on first")
            self.code = {"value": f"{secrets.randbelow(10 ** 6):06d}", "until": time.time() + CODE_LIFE, "tries": 0}
        elif action == "revoke":
            self.keep([row for row in self.devices() if row.get("id") != args.get("id")])
        elif action != "state":
            raise ValueError("Unknown action")
        return self.view()

    def keep(self, rows):
        self.values["protected_phone_devices"] = rows[-DEVICES:]
        self.settings.keep()

    # From the server's threads to the window's --------------------------------------------------
    def call(self, payload, timeout=30):
        box = {"payload": payload, "done": threading.Event(), "result": (503, {"error": "busy"}, "")}
        self.asked.emit(box)
        box["done"].wait(timeout)
        return box["result"]

    def on_asked(self, box):
        try:
            box["result"] = self.handle(box["payload"])
        except ValueError as exc:
            box["result"] = (400, {"error": str(exc)}, "")
        except Exception as exc:  # the phone gets the reason, the app goes on
            box["result"] = (500, {"error": f"{type(exc).__name__}: {exc}"}, "")
        box["done"].set()

    def device(self, key: str) -> dict | None:
        identifier, _, secret = str(key or "").partition(".")
        if not identifier or not secret:
            return None
        mark = hashlib.sha256(secret.encode("utf-8")).hexdigest()
        return next((row for row in self.devices() if row.get("id") == identifier and secrets.compare_digest(str(row.get("hash") or ""), mark)), None)

    def texts(self) -> dict:
        from .i18n import strings
        language = self.values.get("language") or "en"
        english, own = strings("en"), strings(language)
        return {key: own.get(key) or value for key, value in english.items()
                if (key.startswith("phone") or key in SHARED_TEXTS) and isinstance(value, str)}

    def handle(self, payload):
        name, data, post = payload["name"], payload["data"], payload["post"]
        device = self.device(payload["key"])
        language = self.values.get("language") or "en"
        if name == "state" and not post:
            return 200, {"paired": device is not None, "view_only": bool(self.values.get("phone_view_only")), "language": language,
                         "rtl": i18n.direction(language) == "rtl", "texts": self.texts(), "device": (device or {}).get("name") or ""}, ""
        if name == "pair" and post:
            return self.pair(payload)
        if device is None:
            return 401, {"error": "not paired"}, ""
        if time.time() - float(device.get("seen") or 0) > 300:
            device["seen"] = time.time()
            self.settings.keep()
        if name == "forget" and post:
            self.keep([row for row in self.devices() if row.get("id") != device["id"]])
            return 200, {"ok": True}, f"{COOKIE}=; Path=/; Max-Age=0; HttpOnly; SameSite=Strict"
        if not post:
            if name == "chats":
                return 200, {"chats": self.chats(), "view_only": bool(self.values.get("phone_view_only"))}, ""
            if name == "chat":
                return 200, self.chat(self.session(data.get("id"))), ""
            if name == "changes":
                session = self.session(data.get("id"))
                answer = task_queue.last_answer(session)
                return 200, {"_changes": {"project": session["project"], "runtime": str(self.settings.directory / "runtime" / session["id"]),
                                          "turn": [] if answer.get("reverted") else [row.get("path") for row in answer.get("turn_files") or []],
                                          "shown": lambda change: self.bridge.lock_desk.only_added(session, change)}}, ""
            return 404, {"error": "not found"}, ""
        if self.values.get("phone_view_only"):
            return 403, {"error": self.settings.text("phoneViewOnlyRefused")}, ""
        session = self.session(data.get("id"))
        bridge = self.bridge
        if name == "answer":
            question, server = session.get("question"), session.get("server")
            if server and not question and data.get("question") == self.server_card(session)["id"]:
                act = next((act for act, words in said(self.settings.text, server)["choices"] if words == data.get("value")), None)
                if act is None:
                    raise ValueError(self.settings.text("shownPickButton"))
                bridge.server_wait.action({"id": session["id"], "action": act})
                return 200, self.chat(self.bridge.sessions[session["id"]]) if session["id"] in bridge.sessions else {"ok": True}, ""
            if not question or question.get("id") != data.get("question"):
                raise ValueError(self.settings.text("phoneQuestionGone"))
            if at_computer(question):
                return 403, {"error": self.settings.text("phoneAnswerAtComputer")}, ""
            value = data.get("value")
            if question.get("kind") != "text" and value not in {"y", "n"}:
                raise ValueError("An approval is answered with yes or no")
            process = bridge.processes.get(session["id"])
            if process:
                if not bridge.answer_from_afar(session, question["id"], str(value)[:20000] if value is not None else ""):
                    raise ValueError(self.settings.text("shownPickButton"))
        elif name == "send":
            text = str(data.get("text") or "").strip()
            if not text or len(text) > 20000:
                raise ValueError("A message of 1 to 20,000 characters")
            if text.startswith("/"):
                raise ValueError(self.settings.text("phoneNoCommands"))
            bridge.send_message({"id": session["id"], "text": text, "split": True})
        elif name == "stop":
            process = bridge.processes.get(session["id"])
            if session["status"] == "starting" and (process is None or not process.ready):
                bridge.withdraw(session, process)
            elif process:
                process.stop_turn()
        elif name == "revert":
            last = next((row for row in reversed(session["messages"]) if row.get("role") == "assistant" and row.get("turn_files")
                         and not row.get("reverted")), None)
            if last is None:
                raise ValueError(self.settings.text("phoneNothingToRevert"))
            shown = data.get("turn")
            if shown and shown != last["id"]:
                # The phone showed another turn's changes: a turn that ended meanwhile is not undone unseen.
                raise ValueError(self.settings.text("phoneRevertStale"))
            bridge.revert_turn({"id": session["id"], "message_id": last["id"]})
        else:
            return 404, {"error": "not found"}, ""
        return 200, {"ok": True}, ""

    def pair(self, payload):
        now, address = time.time(), payload["ip"]
        tried = [moment for moment in self.tries.get(address, []) if now - moment < 60]
        if len(tried) >= 8:
            return 429, {"error": self.settings.text("phoneTooManyTries")}, ""
        self.tries[address] = tried + [now]
        code = self.code
        given = re.sub(r"\D", "", str(payload["data"].get("code") or ""))
        if not code or code["until"] < now or code["tries"] >= CODE_TRIES:
            return 403, {"error": self.settings.text("phoneCodeExpired")}, ""
        if not secrets.compare_digest(given, code["value"]):
            code["tries"] += 1
            return 403, {"error": self.settings.text("phoneCodeWrong" if code["tries"] < CODE_TRIES else "phoneCodeExpired")}, ""
        self.code = None  # one phone per code
        identifier, secret = secrets.token_hex(6), secrets.token_urlsafe(32)
        name = " ".join(str(payload["data"].get("name") or "").split())[:40] or device_name(payload["agent"])
        self.keep(self.devices() + [{"id": identifier, "name": name, "hash": hashlib.sha256(secret.encode("utf-8")).hexdigest(),
                                     "added": now, "seen": now}])
        self.bridge.notify("phone", self.view())
        cookie = f"{COOKIE}={identifier}.{secret}; Path=/; Max-Age={180 * 24 * 3600}; HttpOnly; SameSite=Strict"
        return 200, {"ok": True, "device": name}, cookie

    # What a phone sees -------------------------------------------------------------------------
    def session(self, identifier) -> dict:
        session = self.bridge.sessions.get(str(identifier or ""))
        if session is None:
            raise ValueError(self.settings.text("phoneChatGone"))
        return session

    @staticmethod
    def state_of(session) -> str:
        question = session.get("question")
        if question and (session.get("status") == "waiting" or question.get("subagent_id")):
            return "waiting"
        if session.get("server"):  # its model server does not answer (server_wait.py)
            return "working" if session["server"]["state"] == "starting" else "waiting"
        if session.get("status") in {"running", "starting"} or session.get("background_running") or any(
                agent.get("status") == "running" for agent in (session.get("subagents") or {}).values()):
            return "working"
        answer = task_queue.last_answer(session)
        if answer.get("interrupted"):
            return "failed"
        if answer.get("cancelled"):
            return "stopped"
        return "done" if answer.get("complete") else "idle"

    def server_card(self, session) -> dict:
        card = session["server"]
        words = said(self.settings.text, card)
        return {"id": f"server-{card['state']}-{card['since']}", "kind": "choice", "title": words["title"], "rows": [], "notes": words["notes"], "plan": "", "diff": [],
                "options": [label for _act, label in words["choices"]], "local_only": False}

    def chats(self) -> list[dict]:
        now, rows = time.time(), []
        for session in self.bridge.sessions.values():
            if session.get("archived"):
                continue
            state = self.state_of(session)
            ended = task_queue.stamp_seconds(session.get("updated"))
            if state in {"done", "failed", "stopped", "idle"} and (not session.get("messages") or (ended and now - ended > RECENT)):
                continue
            question = session.get("question")
            rows.append({"id": session["id"], "title": session.get("title") or "", "state": state, "updated": ended,
                         "project": "" if session.get("temporary") else Path(session["project"]).name,
                         "steps": task_queue.steps(session) if state == "working" else 0,
                         "question": task_queue.asked(question)["title"] if question and state == "waiting" else self.server_card(session)["title"] if session.get("server") else ""})
        order = {"waiting": 0, "working": 1}
        rows.sort(key=lambda row: (order.get(row["state"], 2), -row["updated"]))
        return rows[:CHATS]

    def chat(self, session) -> dict:
        state = self.state_of(session)
        answer = task_queue.last_answer(session)
        blocks = answer.get("blocks") or []
        steps = []
        for block in blocks:
            if block.get("type") != "tool":
                continue
            args = block.get("args") if isinstance(block.get("args"), dict) else {}
            target = next((str(args[key]) for key in ("file_path", "path", "command", "url", "query", "pattern", "description")
                           if isinstance(args.get(key), str) and args[key].strip()), "")
            if target and any(key in args for key in ("file_path", "path")):
                target = Path(target).name
            # The planning step is the app's own: named as the window names it.
            name = self.settings.text("plan") if block.get("name") == "planning" else str(block.get("name") or "")
            steps.append({"name": name, "target": " ".join(target.split())[:120], "state": block.get("state") or "done"})
        text = "\n\n".join(block.get("text") or "" for block in blocks if block.get("type") == "content").strip()
        asked = next((row for row in reversed(session.get("messages") or []) if row.get("role") in {"user", "steering"} and not row.get("automatic")), {})
        question = session.get("question")
        card = None
        if question and state == "waiting":
            view = question.get("view") or {}
            card = {**task_queue.asked(question), "rows": [[str(key), str(value)[:4100 if key == "$" else 600]] for key, value in (view.get("rows") or [])[:6]],
                    "notes": [str(note)[:400] for note in (view.get("notes") or [])[:3]],
                    "plan": task_queue.plan_text(question, 6000), "diff": task_queue.change_lines(question, 2000, blank=True),
                    "options": [str(option)[:200] for option in (question.get("options") or [])[:6]],
                    "local_only": at_computer(question)}
        elif session.get("server"):
            card = self.server_card(session)
        errors = [block.get("text") for block in blocks if block.get("type") == "error"]
        # A turn's files put back (from here or on the computer): which ones.
        reverted = next((str(block.get("detail") or "") for block in reversed(blocks)
                         if block.get("type") == "notice" and block.get("key") == "turnReverted"), None)
        return {"id": session["id"], "title": session.get("title") or "", "state": state,
                "project": "" if session.get("temporary") else Path(session["project"]).name,
                "branch": str((session.get("worktree") or {}).get("branch") or ""),
                "asked": points.said(asked)[:600], "steps": steps[-STEPS:], "more_steps": max(0, len(steps) - STEPS),
                "phase": task_queue.doing(session)["phase"] if state == "working" else "",
                "answer": text[-ANSWER:], "cut": len(text) > ANSWER, "error": str(errors[-1])[:400] if errors else "",
                "question": card, "files": len({row.get("path") for row in answer.get("turn_files") or []}),
                "reverted": reverted[:300] if reverted is not None else None,
                "can_revert": bool(answer.get("turn_files")) and not answer.get("reverted") and session.get("status") == "idle",
                "answer_id": answer.get("id") or "",
                "view_only": bool(self.values.get("phone_view_only"))}

    @staticmethod
    def changes(paths) -> dict:
        """The chat's changed files with their differences, each cut to what a phone can show. The last turn's come first and
        say so: they are what "Revert this turn" puts back."""
        from .services.changes import ChangeTracker
        try:
            tracker = ChangeTracker(paths["project"], paths["runtime"])
            summary = tracker.summary()
        except Exception as exc:
            return {"files": [], "count": 0, "error": str(exc)[:200]}

        def place(path):
            return os.path.normcase(os.path.abspath(path))
        last, files = {place(path) for path in paths["turn"] if path}, []
        rows = sorted(({**row, "turn": place(Path(paths["project"], row["path"])) in last} for row in summary["files"]), key=lambda row: not row["turn"])
        for row in rows[:DIFF_FILES]:
            item = {"path": row["path"], "turn": row["turn"], "status": row["status"], "added": row.get("added", 0), "removed": row.get("removed", 0),
                    "binary": bool(row.get("binary")), "lines": [], "more": 0}
            if not item["binary"]:
                try:
                    lines = [line for line in paths["shown"](tracker.diff(row["path"]))["content"].splitlines() if not line.startswith(("---", "+++"))]
                    item["lines"], item["more"] = [line[:400] for line in lines[:DIFF_LINES]], max(0, len(lines) - DIFF_LINES)
                except Exception:
                    item["binary"] = True
            files.append(item)
        return {"files": files, "count": summary["count"], "added": summary.get("added", 0), "removed": summary.get("removed", 0),
                "more": max(0, summary["count"] - DIFF_FILES)}
