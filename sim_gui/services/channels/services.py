"""The notification services that come with the app.

Answer from the channel (interactive):
- ntfy: buttons under the notification publish the answer to a second topic the app listens to.
- Matrix, Zulip: reply with words (yes / no, a number, your answer) or, in Matrix, a 👍 / 👎 reaction.
- Generic webhook: your server posts the answer back to the app's webhook server, when that is on.
Notifications only: Gotify, Pushover, Slack, Discord, e-mail, Lark, Feishu, Mattermost.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import html
import json
import secrets as random
import smtplib
import ssl
import threading
import time
from email.message import EmailMessage
from urllib.parse import quote, urlparse

from .base import (Card, Channel, ChannelError, Field, Note, Reply, approval_word, card_lines,
                   render_template)

PRIORITY = [("low", "Low"), ("normal", "Normal"),
            ("high", "High")]
ANSWERS = Field("answers", "Answer the agent from here", "toggle", default=True,
                help="Approvals and the agent's questions come here as cards you can answer.")


def plain(note: Note, limit: int = 4000) -> str:
    text = f"{note.title}\n\n{card_lines(note) if isinstance(note, Card) else note.text}".strip()
    return text if len(text) <= limit else text[:limit - 20].rstrip() + "\n… (shortened)"


def body_of(note: Note, limit: int = 4000) -> str:
    text = card_lines(note) if isinstance(note, Card) else note.text
    return text if len(text) <= limit else text[:limit - 20].rstrip() + "\n… (shortened)"


def emails(value: str) -> list[str]:
    return [part.strip() for part in str(value or "").replace(";", ",").split(",") if part.strip()]


# ------------------------------------------------------------------------------- generic webhook

class WebhookChannel(Channel):
    kind = "webhook"
    title = "Generic webhook"
    description = ("A JSON POST to your own URL. With the app's webhook server on, your server can answer approvals "
                   "by posting back to the answer URL in the notification.")
    interactive = True
    fields = [
        Field("url", "URL", "secret", required=True, placeholder="https://example.com/hooks/agent",
              help="Kept like a password: it often carries a token."),
        Field("method", "Method", "select", default="POST", choices=[("POST", "POST"), ("PUT", "PUT")]),
        Field("headers", "Headers", "secret_textarea", placeholder="Authorization: Bearer …",
              help="One per line: Name: value."),
        Field("template", "Body template (JSON)", "textarea",
              placeholder='{"text": "{{title}}: {{text}}"}',
              help=("Empty: the whole notification as JSON. Placeholders: {{title}} {{text}} {{event}} {{chat}} "
                    "{{chat_id}} {{priority}} {{time}}, and \"{{json}}\" for all of it.")),
        ANSWERS,
    ]

    def can_answer(self):
        return bool(self.value("answers") and self.context.answer_url)

    def headers(self):
        rows = {}
        for line in str(self.value("headers") or "").splitlines():
            name, sep, value = line.partition(":")
            if sep and name.strip():
                rows[name.strip()] = value.strip()
        return rows

    def payload(self, note: Note) -> dict:
        data = {"app": self.context.app, **note.as_dict(), "time": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
        if isinstance(note, Card) and self.can_answer():
            data["answer"] = {"url": self.context.answer_url, "token": note.answer_token, "key": note.key,
                              "choices": [{"label": label, "value": value} for label, value in note.choices],
                              "free_text": note.free_text}
        return data

    def send(self, note: Note) -> None:
        data = self.payload(note)
        template = str(self.value("template") or "").strip()
        body = render_template(template, {**data, "json": data}) if template else data
        self.post(self.value("url"), json_body=body, headers=self.headers(), method=self.value("method") or "POST")

    def ask(self, card: Card) -> str:
        self.send(card)
        return ""


# ------------------------------------------------------------------------------------------ ntfy

class NtfyChannel(Channel):
    kind = "ntfy"
    title = "ntfy"
    description = ("Push notifications through ntfy.sh or your own ntfy server. Approve or deny with the buttons "
                   "under a notification.")
    interactive = True
    fields = [
        Field("server", "Server", "url", default="https://ntfy.sh", required=True),
        Field("topic", "Topic", "text", required=True, placeholder="my-agent-x7k2",
              help="On ntfy.sh anyone who knows a topic can read it: choose a name hard to guess."),
        Field("token", "Access token", "secret",
              help="Only for a server with access control."),
        Field("priority", "Priority", "select", default="normal", choices=PRIORITY),
        Field("answers", "Answer the agent from here", "toggle", default=True,
              help="Approvals and the agent's questions come here as cards you can answer. On ntfy.sh this "
                   "needs an access token: anyone who knows a topic there can publish to it."),
        Field("reply_topic", "Answers topic", "text",
              help="Where the buttons publish answers. Empty: the topic name with -answers."),
    ]

    def server(self):
        return str(self.value("server") or "https://ntfy.sh").rstrip("/")

    def auth(self):
        token = self.value("token")
        return {"Authorization": f"Bearer {token}"} if token else {}

    def reply_topic(self):
        return str(self.value("reply_topic") or "").strip() or f"{self.value('topic')}-answers"

    def can_answer(self):
        # Answers, approvals among them, only when switched on, and on the public ntfy.sh only with
        # an access token: there anyone who knows a topic can read it and publish to it.
        public = (urlparse(self.server()).hostname or "").lower() in {"ntfy.sh", "www.ntfy.sh"}
        return bool(self.value("answers") and (self.value("token") or not public))

    def message(self, note: Note) -> dict:
        level = {"low": 2, "normal": 3, "high": 4}.get(note.priority if note.priority != "normal" else self.value("priority"), 3)
        # Markdown: the agent's answers are written in it, and ntfy's apps show it.
        return {"topic": self.value("topic"), "title": note.title[:250], "message": body_of(note, 3800), "markdown": True,
                "priority": level, "tags": ["robot"] if note.event not in {"approval", "question"} else ["question"]}

    def send(self, note: Note) -> None:
        self.post(self.server(), json_body=self.message(note), headers=self.auth())

    def ask(self, card: Card) -> str:
        data = self.message(card)
        target = f"{self.server()}/{self.reply_topic()}"
        data["actions"] = [{"action": "http", "label": str(label)[:40], "url": target, "method": "POST",
                            # The card's one-time token goes with each answer: the four-letter key
                            # alone could be guessed by anyone who can publish to the answers topic.
                            "body": f"{card.key}:{card.answer_token}:{value}", "headers": self.auth(), "clear": True}
                           for label, value in card.choices[:3]]
        self.post(self.server(), json_body=data, headers=self.auth())
        return ""

    def confirm(self, card: Card, label: str, ref: str = "") -> None:
        try:
            self.post(self.server(), json_body={"topic": self.value("topic"), "title": card.title[:250],
                                                "message": "✓ " + label, "priority": 2}, headers=self.auth())
        except ChannelError:
            pass

    def listen(self, deliver, stop: threading.Event) -> None:
        import httpx

        since = str(int(time.time()))
        url = f"{self.server()}/{self.reply_topic()}/json"
        failures = 0
        while not stop.is_set():
            try:
                # Polled, not streamed: the watch then ends within seconds of being stopped.
                response = httpx.get(url, params={"poll": "1", "since": since}, headers=self.auth(), timeout=20)
                if response.status_code >= 400:
                    raise ChannelError(self.hide(f"ntfy: HTTP {response.status_code}"))
                failures = 0
                for line in response.text.splitlines():
                    try:
                        row = json.loads(line)
                    except ValueError:
                        continue
                    if row.get("event") != "message":
                        continue
                    since = str(row.get("id") or since)
                    parts = str(row.get("message") or "").split(":", 2)
                    if len(parts) == 3:  # key:token:value, as the card's buttons publish it
                        deliver(Reply(key=parts[0].strip(), token=parts[1].strip(), value=parts[2].strip()))
            except Exception as exc:
                failures += 1
                if failures in {1, 10}:
                    deliver(Reply(error=self.hide(str(exc))))
            stop.wait(4 if not failures else min(30, 4 * failures))


# ---------------------------------------------------------------------------------------- Gotify

class GotifyChannel(Channel):
    kind = "gotify"
    title = "Gotify"
    description = "Your own Gotify server. Notifications only."
    fields = [
        Field("server", "Server", "url", required=True, placeholder="https://gotify.example.com"),
        Field("token", "Application token", "secret", required=True),
        Field("priority", "Priority", "select", default="normal", choices=PRIORITY),
    ]

    def send(self, note: Note) -> None:
        level = note.priority if note.priority != "normal" else self.value("priority")
        self.post(str(self.value("server")).rstrip("/") + "/message", headers={"X-Gotify-Key": self.value("token")},
                  json_body={"title": note.title, "message": body_of(note),
                             "priority": {"low": 2, "normal": 5, "high": 8}.get(level, 5)})


# -------------------------------------------------------------------------------------- Pushover

class PushoverChannel(Channel):
    kind = "pushover"
    title = "Pushover"
    description = "Pushover on your phone. Notifications only."
    fields = [
        Field("user", "User key", "secret", required=True),
        Field("token", "Application token", "secret", required=True),
        Field("device", "Device (optional)", "text"),
        Field("priority", "Priority", "select", default="normal", choices=PRIORITY),
    ]
    api = "https://api.pushover.net/1/messages.json"

    def send(self, note: Note) -> None:
        level = note.priority if note.priority != "normal" else self.value("priority")
        data = {"token": self.value("token"), "user": self.value("user"), "title": note.title[:250],
                "message": body_of(note, 1000), "priority": str({"low": -1, "normal": 0, "high": 1}.get(level, 0))}
        if self.value("device"):
            data["device"] = self.value("device")
        self.post(self.api, data=data)


# ---------------------------------------------------------------------- Slack, Discord, Mattermost

class SlackChannel(Channel):
    kind = "slack"
    title = "Slack"
    description = "A Slack incoming webhook. Notifications only."
    fields = [Field("url", "Webhook URL", "secret", required=True,
                    placeholder="https://hooks.slack.com/services/…")]

    def send(self, note: Note) -> None:
        self.post(self.value("url"), json_body={"text": f"*{note.title}*\n{body_of(note, 3500)}"})


class DiscordChannel(Channel):
    kind = "discord"
    title = "Discord"
    description = "A Discord channel webhook. Notifications only."
    fields = [Field("url", "Webhook URL", "secret", required=True,
                    placeholder="https://discord.com/api/webhooks/…"),
              Field("username", "Name shown", "text", default="Workroom Agent")]

    def send(self, note: Note) -> None:
        content = f"**{note.title}**\n{body_of(note, 1800)}"
        self.post(self.value("url"), json_body={"username": self.value("username"), "content": content[:2000]})


class MattermostChannel(Channel):
    kind = "mattermost"
    title = "Mattermost"
    description = "A Mattermost incoming webhook. Notifications only."
    fields = [Field("url", "Webhook URL", "secret", required=True,
                    placeholder="https://mattermost.example.com/hooks/…"),
              Field("username", "Name shown", "text", default="Workroom Agent"),
              Field("channel", "Channel (optional)", "text", placeholder="town-square")]

    def send(self, note: Note) -> None:
        data = {"text": f"#### {note.title}\n{body_of(note, 3800)}", "username": self.value("username")}
        if self.value("channel"):
            data["channel"] = self.value("channel")
        self.post(self.value("url"), json_body=data)


# ---------------------------------------------------------------------------------------- e-mail

class EmailChannel(Channel):
    kind = "email"
    title = "Email (SMTP)"
    description = "A letter through your mail server. Notifications only."
    fields = [
        Field("host", "SMTP server", "text", required=True, placeholder="smtp.example.com"),
        Field("port", "Port", "number", default=587),
        Field("security", "Encryption", "select", default="starttls",
              choices=[("starttls", "STARTTLS"), ("ssl", "SSL/TLS"), ("none", "None")]),
        Field("username", "Login", "text"),
        Field("password", "Password", "secret"),
        Field("sender", "From", "text", required=True, placeholder="agent@example.com"),
        Field("to", "To", "text", required=True, placeholder="me@example.com, team@example.com"),
    ]

    def send(self, note: Note) -> None:
        letter = EmailMessage()
        letter["Subject"] = note.title[:200]
        letter["From"] = self.value("sender")
        letter["To"] = ", ".join(emails(self.value("to")))
        letter.set_content(body_of(note, 20000))
        host, port, security = self.value("host"), int(self.value("port") or 587), self.value("security")
        try:
            if security == "ssl":
                server = smtplib.SMTP_SSL(host, port, timeout=20, context=ssl.create_default_context())
            else:
                server = smtplib.SMTP(host, port, timeout=20)
            with server:
                if security == "starttls":
                    server.starttls(context=ssl.create_default_context())
                if self.value("username"):
                    server.login(self.value("username"), self.value("password"))
                server.send_message(letter)
        except (OSError, smtplib.SMTPException) as exc:
            raise ChannelError(self.hide(f"Email: {type(exc).__name__}: {exc}")) from None


# ---------------------------------------------------------------------------------- Lark, Feishu

class LarkChannel(Channel):
    kind = "lark"
    title = "Lark"
    description = "A Lark group bot (custom bot webhook). Notifications only."
    fields = [Field("url", "Webhook URL", "secret", required=True,
                    placeholder="https://open.larksuite.com/open-apis/bot/v2/hook/…"),
              Field("secret", "Signing secret (optional)", "secret",
                    help="When the bot has signature verification on.")]

    def send(self, note: Note) -> None:
        data = {"msg_type": "text", "content": {"text": plain(note, 3800)}}
        secret = self.value("secret")
        if secret:
            stamp = str(int(time.time()))
            digest = hmac.new(f"{stamp}\n{secret}".encode("utf-8"), b"", digestmod=hashlib.sha256).digest()
            data.update(timestamp=stamp, sign=base64.b64encode(digest).decode("ascii"))
        answer = self.post(self.value("url"), json_body=data)
        try:
            result = answer.json()
        except ValueError:
            return
        if isinstance(result, dict) and result.get("code") not in (None, 0):
            raise ChannelError(self.hide(f"{self.title}: {result.get('msg') or result.get('code')}"))


class FeishuChannel(LarkChannel):
    kind = "feishu"
    title = "Feishu"
    description = "A Feishu (飞书) group bot (custom bot webhook). Notifications only."
    fields = [Field("url", "Webhook URL", "secret", required=True,
                    placeholder="https://open.feishu.cn/open-apis/bot/v2/hook/…"),
              LarkChannel.fields[1]]


# ---------------------------------------------------------------------------------------- Matrix

class MatrixChannel(Channel):
    kind = "matrix"
    title = "Matrix"
    description = ("A Matrix room (Element and other clients). Answer by replying yes / no, a number or your words, "
                   "or with a 👍 / 👎 reaction.")
    interactive = True
    fields = [
        Field("homeserver", "Homeserver", "url", required=True, default="https://matrix.org"),
        Field("token", "Bot's access token", "secret", required=True),
        Field("room", "Room ID", "text", required=True, placeholder="!abcdef:matrix.org"),
        ANSWERS,
        Field("allowed", "Answers only from", "text", placeholder="@me:matrix.org",
              help="Your Matrix ID (several: comma-separated). Without it nobody can answer."),
    ]

    def base(self):
        return str(self.value("homeserver")).rstrip("/") + "/_matrix/client/v3"

    def auth(self):
        return {"Authorization": f"Bearer {self.value('token')}"}

    def can_answer(self):
        return bool(self.value("answers") and emails(self.value("allowed")))

    def message(self, text: str, title: str = "", reply_to: str = "") -> str:
        room = quote(str(self.value("room")), safe="")
        content = {"msgtype": "m.text", "body": (f"{title}\n\n{text}" if title else text)}
        if title:
            content["format"] = "org.matrix.custom.html"
            content["formatted_body"] = f"<b>{html.escape(title)}</b><br>" + html.escape(text).replace("\n", "<br>")
        if reply_to:
            content["m.relates_to"] = {"m.in_reply_to": {"event_id": reply_to}}
        response = self.post(f"{self.base()}/rooms/{room}/send/m.room.message/{random.token_hex(8)}",
                             json_body=content, headers=self.auth(), method="PUT")
        return str(response.json().get("event_id") or "")

    def send(self, note: Note) -> None:
        self.message(body_of(note), note.title)

    def ask(self, card: Card) -> str:
        return self.message(body_of(card), card.title)

    def confirm(self, card: Card, label: str, ref: str = "") -> None:
        try:
            self.message("✓ " + label, reply_to=ref)
        except ChannelError:
            pass

    def listen(self, deliver, stop: threading.Event) -> None:
        import httpx

        allowed = set(emails(self.value("allowed")))
        room = str(self.value("room"))
        failures, since = 0, None
        while not stop.is_set():
            try:
                if since is None:
                    # Where the room is now: what was said before the watch began is not an answer.
                    first = httpx.get(f"{self.base()}/sync", headers=self.auth(), timeout=30,
                                      params={"timeout": "0", "filter": json.dumps({"room": {"timeline": {"limit": 0}}})})
                    if first.status_code >= 400:
                        raise ChannelError(self.hide(f"Matrix: HTTP {first.status_code}"))
                    since = first.json().get("next_batch")
                wanted = {"room": {"rooms": [room], "timeline": {"types": ["m.room.message", "m.reaction"]}},
                          "presence": {"types": []}, "account_data": {"types": []}}
                response = httpx.get(f"{self.base()}/sync", headers=self.auth(), timeout=40,
                                     params={"since": since, "timeout": "15000", "filter": json.dumps(wanted)})
                if response.status_code >= 400:
                    raise ChannelError(self.hide(f"Matrix: HTTP {response.status_code}"))
                data = response.json()
                since = data.get("next_batch") or since
                failures = 0
                events = (((data.get("rooms") or {}).get("join") or {}).get(room) or {}).get("timeline", {}).get("events", [])
                for event in events:
                    if event.get("sender") not in allowed:
                        continue
                    content = event.get("content") or {}
                    relation = content.get("m.relates_to") or {}
                    if event.get("type") == "m.reaction" and relation.get("rel_type") == "m.annotation":
                        deliver(Reply(text=str(relation.get("key") or ""), ref=str(relation.get("event_id") or ""),
                                      sender=event["sender"]))
                    elif event.get("type") == "m.room.message":
                        # A reply quotes the message it answers in lines starting with ">": they are not the answer.
                        lines = str(content.get("body") or "").splitlines()
                        while lines and (lines[0].startswith(">") or not lines[0].strip()):
                            lines.pop(0)
                        deliver(Reply(text="\n".join(lines).strip(), sender=event["sender"],
                                      ref=str((relation.get("m.in_reply_to") or {}).get("event_id") or "")))
            except Exception as exc:
                failures += 1
                if failures in {1, 10}:
                    deliver(Reply(error=self.hide(str(exc))))
                stop.wait(min(30, 3 * failures))


# ----------------------------------------------------------------------------------------- Zulip

class ZulipChannel(Channel):
    kind = "zulip"
    title = "Zulip"
    description = ("A Zulip stream topic or private messages from a bot. Answer by replying yes / no, a number or "
                   "your words in the same topic.")
    interactive = True
    fields = [
        Field("site", "Zulip address", "url", required=True, placeholder="https://chat.example.com"),
        Field("email", "Bot's email", "text", required=True),
        Field("key", "Bot's API key", "secret", required=True),
        Field("target", "Send to", "select", default="stream",
              choices=[("stream", "A stream topic"),
                       ("private", "Private messages")]),
        Field("stream", "Stream", "text", placeholder="general"),
        Field("topic", "Topic", "text", default="Workroom Agent"),
        Field("to", "Private recipients", "text", placeholder="me@example.com"),
        ANSWERS,
        Field("allowed", "Answers only from", "text", placeholder="me@example.com",
              help="Your Zulip email (several: comma-separated). Without it nobody can answer."),
    ]

    def site(self):
        return str(self.value("site")).rstrip("/") + "/api/v1"

    def auth(self):
        return (self.value("email"), self.value("key"))

    def can_answer(self):
        return bool(self.value("answers") and emails(self.value("allowed")))

    def send_text(self, content: str) -> str:
        if self.value("target") == "private":
            data = {"type": "private", "to": json.dumps(emails(self.value("to")))}
        else:
            data = {"type": "stream", "to": self.value("stream"), "topic": self.value("topic") or "Workroom Agent"}
        response = self.post(f"{self.site()}/messages", data={**data, "content": content[:9000]}, auth=self.auth())
        result = response.json()
        if result.get("result") != "success":
            raise ChannelError(self.hide(f"Zulip: {result.get('msg') or result}"))
        return str(result.get("id") or "")

    def send(self, note: Note) -> None:
        self.send_text(f"**{note.title}**\n{body_of(note)}")

    def ask(self, card: Card) -> str:
        return self.send_text(f"**{card.title}**\n{body_of(card)}")

    def confirm(self, card: Card, label: str, ref: str = "") -> None:
        try:
            self.send_text("✓ " + label)
        except ChannelError:
            pass

    def listen(self, deliver, stop: threading.Event) -> None:
        import httpx

        allowed = {value.casefold() for value in emails(self.value("allowed"))}
        own = str(self.value("email")).casefold()
        if self.value("target") == "private":
            narrow = [["is", "private"]]
        else:
            narrow = [["stream", self.value("stream")], ["topic", self.value("topic") or "Workroom Agent"]]
        queue, last, failures = None, -1, 0
        while not stop.is_set():
            try:
                if queue is None:
                    registered = self.post(f"{self.site()}/register", auth=self.auth(), data={
                        "event_types": json.dumps(["message"]), "narrow": json.dumps(narrow), "apply_markdown": "false"}).json()
                    if registered.get("result") != "success":
                        raise ChannelError(self.hide(f"Zulip: {registered.get('msg')}"))
                    queue, last = registered["queue_id"], registered.get("last_event_id", -1)
                response = httpx.get(f"{self.site()}/events", auth=self.auth(), timeout=20,
                                     params={"queue_id": queue, "last_event_id": last, "dont_block": "true"})
                data = response.json()
                if data.get("result") != "success":
                    if data.get("code") == "BAD_EVENT_QUEUE_ID":
                        queue = None  # the queue expired: register again
                        continue
                    raise ChannelError(self.hide(f"Zulip: {data.get('msg')}"))
                failures = 0
                for event in data.get("events") or []:
                    last = max(last, int(event.get("id", last)))
                    message = event.get("message") or {}
                    sender = str(message.get("sender_email") or "").casefold()
                    if event.get("type") != "message" or sender == own or sender not in allowed:
                        continue
                    text = str(message.get("content") or "")
                    # A quote-and-reply starts with the quoted message: the answer is after it.
                    if "```quote" in text:
                        text = text.rsplit("```", 1)[-1]
                    deliver(Reply(text=text.strip(), sender=sender))
            except Exception as exc:
                failures += 1
                if failures in {1, 10}:
                    deliver(Reply(error=self.hide(str(exc))))
            stop.wait(3 if not failures else min(30, 3 * failures))


BUILTIN = [WebhookChannel, NtfyChannel, GotifyChannel, PushoverChannel, SlackChannel, DiscordChannel, EmailChannel,
           LarkChannel, FeishuChannel, MattermostChannel, MatrixChannel, ZulipChannel]

# Kept here so a plugin can import everything from one place.
__all__ = ["BUILTIN", "Card", "Channel", "ChannelError", "Field", "Note", "Reply", "approval_word"]
