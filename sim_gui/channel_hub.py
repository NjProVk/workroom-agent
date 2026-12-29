"""The notification channels at work: what goes to which channel, the approvals and questions
waiting for an answer from one, and the answers coming back.

Every send runs on a pool thread, so a slow service never holds the window up. A channel that can
answer gets a card; its listener runs only while one of its cards waits. An answer is applied only
to a question that is still open, and only once: the first answer wins, from any channel, the
phone's Telegram or the app itself.
"""
from __future__ import annotations

import re
import secrets
import threading
import time
from pathlib import Path

from PySide6.QtCore import QObject, Signal

from .services import channels
from .services.channels import Card, Context, Note, Reply
from .services.channels.base import ALWAYS, approval
from .services.secrets import forget_key, protect, unprotect
from .engine.subagent_questions import at_computer
from .services.store import apply_event

NAME = re.compile(r"[\w .,()'&+/-]{1,60}")
APP = "Workroom Agent"


def keyring_name(channel_id: str, field: str) -> str:
    return f"channel:{channel_id}:{field}"


class ChannelHub(QObject):
    received = Signal(object)

    def __init__(self, bridge):
        super().__init__()
        self.bridge = bridge
        self.cards: dict[str, dict] = {}
        self.refs: dict[tuple[str, str], str] = {}
        self.listeners: dict[str, tuple[threading.Thread, threading.Event]] = {}
        self.errors: dict[str, str] = {}
        self.received.connect(self.on_reply)

    # The configuration ---------------------------------------------------------------------
    @property
    def settings(self):
        return self.bridge.settings

    def folder(self) -> Path:
        return self.settings.directory / "channels"

    def kinds(self):
        return channels.kinds(self.folder())

    def rows(self) -> list[dict]:
        return list(self.settings.values.get("notify_channels") or [])

    def context(self) -> Context:
        return Context(data=str(self.settings.directory), answer_url=self.bridge.answer_url())

    def secrets_of(self, channel_id: str) -> dict:
        stored = (self.settings.values.get("protected_channel_secrets") or {}).get(channel_id) or {}
        return {name: unprotect(value, keyring_name(channel_id, name)) for name, value in stored.items()}

    def instance(self, row: dict):
        known, _errors = self.kinds()
        cls = known.get(row.get("kind"))
        if cls is None:
            raise ValueError(f"No channel of the kind {row.get('kind')!r} (a plugin that is gone?)")
        return cls(row.get("config") or {}, self.secrets_of(row["id"]), self.context())

    def public(self) -> dict:
        language = self.settings.values.get("language", "en")
        known, errors = self.kinds()
        stored = self.settings.values.get("protected_channel_secrets") or {}
        rows = []
        for row in self.rows():
            cls = known.get(row["kind"])
            saved = sorted((stored.get(row["id"]) or {}).keys())
            try:
                answers = bool(cls and self.instance(row).can_answer())
            except Exception:
                answers = False
            rows.append({**{key: row[key] for key in ("id", "kind", "name", "enabled", "events", "background_only")},
                         "config": row.get("config") or {}, "saved_secrets": saved, "missing": cls is None,
                         "title": cls.title if cls else row["kind"], "can_answer": answers,
                         "error": self.errors.get(row["id"], "")})
        return {"channels": rows, "kinds": [channels.schema(cls, language) for cls in known.values()],
                "plugin_errors": errors, "folder": str(self.folder()), "events": list(channels.EVENTS),
                "answer_url": self.bridge.answer_url()}

    def save(self, args: dict) -> dict:
        """A new channel or a changed one. Secrets come as their own values: an empty one keeps
        what is saved, a name in clear_secrets removes it."""
        known, _errors = self.kinds()
        cls = known.get(str(args.get("kind") or ""))
        if cls is None:
            raise ValueError("Choose a service")
        rows = self.rows()
        identifier = str(args.get("id") or "")
        old = next((row for row in rows if row["id"] == identifier), None)
        if identifier and old is None:
            raise ValueError("This channel no longer exists")
        if old is not None and old["kind"] != cls.kind:
            raise ValueError("A channel's service cannot change: add a new channel")
        identifier = identifier or secrets.token_hex(6)
        name = " ".join(str(args.get("name") or cls.title).split())[:60]
        if not NAME.fullmatch(name):
            raise ValueError("A channel's name: letters, digits and simple punctuation, up to 60")
        events = [event for event in channels.EVENTS if event in (args.get("events") or [])]
        if not events:
            raise ValueError("Choose at least one thing to be notified of")
        stored = dict(self.settings.values.get("protected_channel_secrets") or {})
        mine = dict(stored.get(identifier) or {})
        incoming = args.get("secrets") if isinstance(args.get("secrets"), dict) else {}
        clear = set(args.get("clear_secrets") or [])
        secret_fields = {row.name for row in cls.fields if row.secret}
        config = channels.clean_config(cls, args.get("config") or {},
                                       lambda field: bool(str(incoming.get(field) or "").strip()) or (field in mine and field not in clear))
        for field in secret_fields:
            value = str(incoming.get(field) or "").strip()
            if field in clear and field in mine:
                forget_key(mine.pop(field), keyring_name(identifier, field))
            if value:
                mine[field] = protect(value, keyring_name(identifier, field))
        stored[identifier] = mine
        row = {"id": identifier, "kind": cls.kind, "name": name, "enabled": bool(args.get("enabled", True)),
               "events": events, "background_only": bool(args.get("background_only", False)), "config": config}
        rows = [row if item["id"] == identifier else item for item in rows] if old else rows + [row]
        if len(rows) > 40:
            raise ValueError("At most 40 channels")
        self.settings.values["notify_channels"] = rows
        self.settings.values["protected_channel_secrets"] = stored
        self.settings.keep()
        self.errors.pop(identifier, None)
        return {"id": identifier, **self.public()}

    def delete(self, identifier: str) -> dict:
        rows = [row for row in self.rows() if row["id"] != identifier]
        stored = dict(self.settings.values.get("protected_channel_secrets") or {})
        for field, value in (stored.pop(identifier, None) or {}).items():
            forget_key(value, keyring_name(identifier, field))
        self.settings.values["notify_channels"] = rows
        self.settings.values["protected_channel_secrets"] = stored
        self.settings.keep()
        self.stop_listener(identifier)
        return self.public()

    def test(self, identifier: str):
        """A test notification, sent now; the reply says whether it went (on a pool thread)."""
        row = next((row for row in self.rows() if row["id"] == identifier), None)
        if row is None:
            raise ValueError("This channel no longer exists")
        text = self.settings.text
        note = Note("test", text("channelTestTitle"), text("channelTestText"), priority="low")
        channel = self.instance(row)

        def run():
            try:
                channel.send(note)
            except Exception as exc:
                self.errors[identifier] = channel.hide(str(exc))
                raise ValueError(self.errors[identifier]) from None
            self.errors.pop(identifier, None)
            return {"ok": True}
        return run

    # Sending -------------------------------------------------------------------------------
    def wanting(self, event: str) -> list[dict]:
        focused = self.bridge.window_focused
        return [row for row in self.rows() if row.get("enabled") and event in (row.get("events") or [])
                and not (row.get("background_only") and focused)]

    def send(self, row: dict, note: Note, card: bool = False):
        """One channel, on a pool thread; a card's reference is kept for the replies to it."""
        try:
            channel = self.instance(row)
        except Exception as exc:
            self.errors[row["id"]] = str(exc)
            return

        def run():
            if card and channel.can_answer():
                return channel.ask(note)
            channel.send(note)
            return ""

        def done(value, error):
            if error:
                self.errors[row["id"]] = channel.hide(str(error))
                print(f"Channel {row['name']}: {self.errors[row['id']]}")
                return
            self.errors.pop(row["id"], None)
            if card and note.key in self.cards:
                self.cards[note.key]["sent"][row["id"]] = value or ""
                if value:
                    self.refs[(row["id"], str(value))] = note.key
        self.bridge.run_task(run, done)

    def notify(self, event: str, title: str, text: str, session: dict | None = None, priority: str = "normal",
               extra: dict | None = None) -> int:
        """A plain notification to every channel that wants this event; how many were asked."""
        if session and self.bridge.lock_desk.quiet(session, "channel"):
            return 0  # its project is closed (Settings -> Locks): nothing of it goes out
        rows = self.wanting(event)
        for row in rows:
            self.send(row, Note(event, title, text, chat=(session or {}).get("title") or "",
                                chat_id=(session or {}).get("id") or "", priority=priority, extra=extra or {}))
        return len(rows)

    def attention(self, session: dict, kind: str, question: dict | None = None, detail: str = ""):
        """The app's own notifications: a turn ended, or the agent waits (Bridge.attention)."""
        text = self.settings.text
        title = f"{APP} · {session.get('title') or text('untitled')}"
        if kind in {"finished", "failed"}:
            heading = text("notifyFailed" if kind == "failed" else "notifyFinished")
            self.notify(kind, title, f"{heading}\n\n{detail}".strip(), session)
            return
        if question:
            self.ask(session, question)

    def ask(self, session: dict, question: dict):
        """An approval or the agent's question: a card where it can be answered, a notification
        (answer in the app) where it cannot."""
        text = self.settings.text
        asking = question.get("kind") == "text"
        event = "question" if asking else "approval"
        rows = self.wanting(event)
        if not rows or self.bridge.lock_desk.quiet(session, "channel"):
            return
        view = question.get("view") or {}
        lines = [text("shownAsks").format(name=question["shown_name"]) if question.get("shown_name") else text("notifyAsked" if asking else "notifyApproval")]
        if question.get("subagent_name"):
            lines.append(f"{text('notifySubagent')}: {question['subagent_name']}")
        if asking:
            lines += ["", str(question.get("message") or "").strip()[:3000]]
        else:
            # The engine's own card, already in the interface's language.
            lines += ["", str(view.get("title") or "").strip()]
            rows_view = [row for row in view.get("rows") or [] if isinstance(row, (list, tuple)) and len(row) == 2][:10]
            lines += [f"{key}: {str(value)[:2500 if key == '$' else 400]}" for key, value in rows_view] or [str(question.get("message") or "").strip()[:2000]]
            from sim_gui.task_queue import change_lines, plan_text
            if change := change_lines(question, text=text):
                lines += ["", *change]
            if plan_text(question):
                lines += ["", plan_text(question)]  # a plan is approved as written, never unseen
        if at_computer(question):
            body = "\n".join([*(line for line in lines if line is not None), "", text("phoneAnswerAtComputer")]).strip()
            self.notify(event, f"{APP} · {session.get('title') or text('untitled')}", body, session, priority="high")
            return
        options = [str(row) for row in question.get("options") or []][:8]
        if asking:
            choices = [(option, option) for option in options]
            # An action's own question has the answers it has; one that lets something go is answered by a button alone.
            free = not (question.get("shown") and options)
            hint = text("channelButtonOnly" if question.get("button") else "channelReplyOptions" if options and free else "channelReplyChoice" if options else "channelReplyQuestion")
        else:
            choices = [(text("telegramApprove"), "y"), (text("telegramDeny"), "n")]
            if rule := self.bridge.always_here(session, question):
                choices.append((text("channelAlways"), ALWAYS))
                lines += ["", text("channelAlwaysMeans").replace("{rule}", rule)]
            hint = text("channelReplyApproval")
        key = secrets.token_hex(2)
        while key in self.cards:
            key = secrets.token_hex(2)
        if self.cards:
            hint += " " + text("channelReplyKey").replace("{key}", key)
        title = f"{APP} · {session.get('title') or text('untitled')}"
        card = Card(event, title, "\n".join(line for line in lines if line is not None).strip(), chat=session.get("title") or "",
                    chat_id=session["id"], priority="high", extra={"picture": question["picture"]} if question.get("picture") else {}, key=key, choices=choices, free_text=asking and free,
                    answer_hint=hint, answer_token=secrets.token_urlsafe(18))
        self.cards[key] = {"sid": session["id"], "qid": question.get("id"), "card": card, "sent": {}, "created": time.time(), "button": bool(question.get("button"))}
        for row in rows:
            self.send(row, card, card=True)
            self.start_listener(row)

    def offer(self, name: str, rows: list[dict], event: str, title: str, words: str, choices: list, act, lasts: float, extra: dict | None = None):
        """A message with buttons that do something in the app (a watcher's pause), where a channel can answer; act(value)
        gives the line that says it was done. The newest message of a name has the buttons."""
        self.forget(name)
        key = secrets.token_hex(2)
        while key in self.cards:
            key = secrets.token_hex(2)
        card = Card(event, title, words, extra=extra or {}, key=key, choices=choices, answer_token=secrets.token_urlsafe(18), answer_hint=self.settings.text("channelReplyOptions"))
        self.cards[key] = {"sid": "", "qid": name, "card": card, "sent": {}, "created": time.time(), "act": act, "until": time.time() + lasts}
        for row in rows:
            self.send(row, card, card=True)
            self.start_listener(row)

    def tidy(self):
        """Buttons that waited long enough: nobody listens for them any more."""
        for entry in [entry for entry in self.cards.values() if entry.get("act") and not self.open(entry)]:
            self.forget(entry["qid"])

    def open(self, entry: dict) -> bool:
        return entry["until"] > time.time() if entry.get("act") else self.bridge.question_open(entry["sid"], entry["qid"])

    # Answers -------------------------------------------------------------------------------
    def start_listener(self, row: dict):
        try:
            channel = self.instance(row)
        except Exception:
            return
        if not channel.can_answer() or row["id"] in self.listeners:
            return
        stop = threading.Event()

        def run():
            try:
                channel.listen(lambda reply: self.received.emit((row["id"], reply)), stop)
            except Exception as exc:
                self.received.emit((row["id"], Reply(error=channel.hide(str(exc)))))
        thread = threading.Thread(target=run, daemon=True, name=f"channel-{row['kind']}")
        self.listeners[row["id"]] = (thread, stop)
        thread.start()

    def stop_listener(self, identifier: str):
        entry = self.listeners.pop(identifier, None)
        if entry:
            entry[1].set()

    def forget(self, question_id=None, sid=None):
        """Cards answered elsewhere, or of a chat whose engine stopped; listeners with nothing left
        to wait for end."""
        gone = [key for key, entry in self.cards.items()
                if (question_id is None and sid is None) or entry["qid"] == question_id or entry["sid"] == sid]
        for key in gone:
            self.cards.pop(key)
        self.refs = {pair: key for pair, key in self.refs.items() if key in self.cards}
        waiting = {channel for entry in self.cards.values() for channel in entry["sent"]}
        for identifier in list(self.listeners):
            if identifier not in waiting:
                self.stop_listener(identifier)

    def waiting(self, identifier: str) -> list[dict]:
        """What bare words in a channel may answer: the agent's questions before a watcher's buttons, which wait for nobody."""
        mine = [entry for entry in self.cards.values() if identifier in entry["sent"]]
        return [entry for entry in mine if not entry.get("act")] or mine

    def card_for(self, identifier: str, reply: Reply):
        """The card a reply answers, and the reply's words with a leading card key taken off."""
        if reply.key:
            return self.cards.get(reply.key), reply.value
        text = reply.text.strip()
        key = self.refs.get((identifier, reply.ref)) if reply.ref else None
        if key in self.cards:
            return self.cards[key], text
        first, _, rest = text.partition(" ")
        if first.lower() in self.cards:
            return self.cards[first.lower()], rest.strip()
        mine = self.waiting(identifier)
        return (mine[0], text) if len(mine) == 1 else (None, text)

    def on_reply(self, payload):
        identifier, reply = payload
        row = next((row for row in self.rows() if row["id"] == identifier), None)
        if row is None:
            return
        if reply.error:
            self.errors[identifier] = reply.error
            print(f"Channel {row['name']} answers: {reply.error}")
            return
        self.errors.pop(identifier, None)
        self.cards = {key: entry for key, entry in self.cards.items() if self.open(entry)}
        entry, words = self.card_for(identifier, reply)
        text = self.settings.text
        # A pressed button answers only with its card's own token: a guessed key is ignored, unsaid.
        if reply.key and entry is not None and not secrets.compare_digest(entry["card"].answer_token, reply.token or ""):
            return
        if entry is None:
            if self.cards:
                waiting = self.waiting(identifier)
                if waiting:
                    self.say(row, text("channelWhichQuestion").replace("{key}", waiting[0]["card"].key))
            return
        card = entry["card"]
        value = words if reply.key else channels.choice_of(card, words)
        if reply.key:
            allowed = {choice for _label, choice in card.choices}
            if value not in allowed and not (card.free_text and value):
                value = None
        if value is None or entry.get("button") and not reply.key:
            self.say(row, card.answer_hint)
            return
        if self.at_computer(entry):
            self.say(row, text("phoneAnswerAtComputer"))
            return
        self.answer(entry, value, row["name"])

    def at_computer(self, entry: dict) -> bool:
        """No card with answers goes out for such a question; should there be one all the same, it answers nothing."""
        return at_computer((self.bridge.sessions.get(entry["sid"]) or {}).get("question") or {})

    def answer_by_token(self, token: str, value) -> dict:
        """The generic webhook's answer, posted to the app's own webhook server."""
        entry = next((entry for entry in self.cards.values() if secrets.compare_digest(entry["card"].answer_token, str(token))), None)
        if entry is None or not self.open(entry):
            return {"ok": False, "error": "This question is closed or unknown"}
        if self.at_computer(entry):
            return {"ok": False, "error": self.settings.text("phoneAnswerAtComputer")}
        card, value = entry["card"], str(value if value is not None else "").strip()
        if value not in {choice for _label, choice in card.choices} and not (card.free_text and value):
            return {"ok": False, "error": "Not one of the answers: " + ", ".join(choice for _label, choice in card.choices)}
        if not self.answer(entry, value, "webhook"):
            return {"ok": False, "error": "This question is closed or unknown"}
        return {"ok": True}

    def answer(self, entry: dict, value: str, source: str) -> bool:
        sid, qid, card = entry["sid"], entry["qid"], entry["card"]
        if entry.get("act"):
            done = entry["act"](value)
            for row in self.rows():
                if row["id"] in entry["sent"]:
                    self.confirm(row, card, done, entry["sent"][row["id"]])
            self.forget(qid)
            return True
        session = self.bridge.sessions.get(sid)
        process = self.bridge.processes.get(sid)
        if session is None or process is None or not self.bridge.question_open(sid, qid):
            return False
        kept, rule = self.bridge.unsaid(session, value), self.bridge.always_here(session, session.get("question") or {}) if value == ALWAYS else ""
        if not self.bridge.answer_from_afar(session, qid, value):
            return False
        yes_or_no, text = approval(card), self.settings.text
        label = (text("alwaysSaved").replace("{rule}", rule) if rule else text("telegramApproved") if value == "y" else text("telegramDenied")) if yes_or_no else kept
        key = ("channelDeniedNotice" if value == "n" else "channelApprovedNotice") if yes_or_no else "channelAnswered"
        apply_event(session, {"type": "notice", "payload": {"key": key, "detail": f"{source}: {label}"[:300]}})
        self.bridge.mark(session, True)
        self.bridge.forget_telegram_question(qid)
        for row in self.rows():
            if row["id"] in entry["sent"]:
                self.confirm(row, card, label, entry["sent"][row["id"]])
        self.forget(qid)
        return True

    def confirm(self, row: dict, card: Card, label: str, ref: str):
        try:
            channel = self.instance(row)
        except Exception:
            return
        self.bridge.run_task(lambda: channel.confirm(card, label, ref), None)

    def say(self, row: dict, words: str):
        """A short line back to a channel that can answer: which question, how to answer."""
        try:
            channel = self.instance(row)
        except Exception:
            return
        note = Note("question", APP, words, priority="low")
        self.bridge.run_task(lambda: channel.send(note), None)

    def close(self):
        for identifier in list(self.listeners):
            self.stop_listener(identifier)
