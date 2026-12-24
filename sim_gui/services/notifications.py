"""Messages to the user's phone through their own Telegram bot.

The app sends them, not the engine: the bot's token stays in this process and is never part of
an error text, a chat or the page. Formatting is Telegram's own: plain text, "Markdown" (the
simple kind: *bold*, _italic_, `code`, ```pre```, [link](url)) or HTML (<b>, <i>, <code>, <pre>,
<a href>, <blockquote> ...). When Telegram cannot parse the formatting, the same text goes again
as plain text, so the message still arrives.
"""
from __future__ import annotations

import base64
import json
import re
import threading

API = "https://api.telegram.org"
LIMIT, CAPTION = 4096, 1024
FORMATS = {"text": None, "plain": None, "markdown": "Markdown", "html": "HTML"}


def _hide(text: str, token: str) -> str:
    text = str(text)
    if token:
        text = text.replace(token, "***")
    return re.sub(r"bot\d{5,20}:[A-Za-z0-9_-]{20,}", "bot***", text)


def _code(description: str) -> dict:
    """The page's own words for what Telegram most often says of a bot being set up (locales/*.json)."""
    said = str(description).lower()
    if "unauthorized" in said or said == "not found":
        return {"code": "notifyBadToken"}
    if "chat not found" in said or "can't initiate conversation" in said:
        return {"code": "notifyNoChat"}
    return {}


def _clip(text: str) -> str:
    text = str(text or "").strip()
    return text if len(text) <= LIMIT else text[:LIMIT - 30].rstrip() + "\n… (message shortened)"


def send(token: str, chat_id: str, text: str, fmt: str = "text", silent: bool = False,
         api: str = API, timeout: float = 15.0, reply_markup: dict | None = None, reply_to: int | None = None, photo: bytes = b"") -> dict:
    """Returns {"ok": True, "message_id": ...} or {"ok": False, "error": ...}; "plain": True when
    the formatting was dropped so the message could go. reply_markup asks for a reply, reply_to
    answers one of the user's messages. photo: a JPEG the text goes under; should it not go, the text does."""
    import httpx

    text = _clip(text)
    if not token or not chat_id:
        return {"ok": False, "code": "notifyNotSet", "error": "Notifications are not set up: enter the bot token and the chat ID in Settings -> Notifications."}
    if not text:
        return {"ok": False, "error": "The message is empty."}
    fmt = str(fmt or "text").lower()
    if fmt not in FORMATS:
        return {"ok": False, "error": "format must be text, markdown or html."}

    def post(parse_mode):
        body = {"chat_id": chat_id, "text": text, "disable_notification": bool(silent),
                "link_preview_options": {"is_disabled": True}}
        if parse_mode:
            body["parse_mode"] = parse_mode
        if reply_markup:
            body["reply_markup"] = reply_markup
        if reply_to:
            body["reply_parameters"] = {"message_id": int(reply_to), "allow_sending_without_reply": True}
        response = httpx.post(f"{api.rstrip('/')}/bot{token}/sendMessage", json=body, timeout=timeout,
                              follow_redirects=False)
        try:
            data = response.json()
        except ValueError:
            data = {"ok": False, "description": f"HTTP {response.status_code}"}
        return data

    def pictured():
        body = {"chat_id": str(chat_id), "caption": text, "disable_notification": "true" if silent else "false",
                **({"reply_markup": json.dumps(reply_markup)} if reply_markup else {})}
        return httpx.post(f"{api.rstrip('/')}/bot{token}/sendPhoto", data=body, files={"photo": ("page.jpg", photo, "image/jpeg")}, timeout=timeout, follow_redirects=False).json()

    def sent(data):
        return (data.get("result") or {}).get("message_id") if isinstance(data.get("result"), dict) else None

    if photo and len(text) <= CAPTION:  # a longer text goes whole and alone: a question cut short is another question
        try:
            data = pictured()
            if data.get("ok"):
                return {"ok": True, "message_id": sent(data)}
        except Exception:
            pass  # the words alone then
    try:
        data = post(FORMATS[fmt])
        if data.get("ok"):
            return {"ok": True, "message_id": sent(data)}
        description = str(data.get("description") or "unknown error")
        if FORMATS[fmt] and "parse" in description.lower():
            again = post(None)
            if again.get("ok"):
                return {"ok": True, "plain": True, "error": _hide(description, token), "message_id": sent(again)}
            description = str(again.get("description") or description)
        return {"ok": False, **_code(description), "error": "Telegram: " + _hide(description, token)}
    except Exception as exc:  # network trouble: the URL (and the token in it) must not leak
        return {"ok": False, "code": "notifyNoNetwork", "error": "Telegram could not be reached: " + _hide(f"{type(exc).__name__}: {exc}", token)}


def photo(picture) -> bytes:
    """A question's picture as a file; nothing for one that is no JPEG."""
    head, _, data = str(picture or "").partition(",")
    try:
        return base64.b64decode(data, validate=True) if head == "data:image/jpeg;base64" else b""
    except ValueError:
        return b""


def call(token: str, method: str, body: dict, api: str = API, timeout: float = 15.0) -> dict:
    """One Bot API method; {"ok": False, "error"} with the token hidden when it fails."""
    import httpx

    try:
        data = httpx.post(f"{api.rstrip('/')}/bot{token}/{method}", json=body, timeout=timeout, follow_redirects=False).json()
    except Exception as exc:
        return {"ok": False, "error": _hide(f"{type(exc).__name__}: {exc}", token)}
    if not isinstance(data, dict) or not data.get("ok"):
        return {"ok": False, "error": "Telegram: " + _hide(str((data or {}).get("description") or "unknown error"), token)}
    return {"ok": True}


def buttons(rows) -> dict:
    """An inline keyboard: rows of (label, callback data)."""
    return {"inline_keyboard": [[{"text": str(label)[:64], "callback_data": str(data)[:64]} for label, data in row]
                                for row in rows if row]}


def answer_button(token: str, callback_id: str, text: str = "", api: str = API) -> dict:
    """Telegram shows a pressed button as busy until it is answered; text appears as a short note."""
    return call(token, "answerCallbackQuery", {"callback_query_id": str(callback_id), "text": str(text)[:190]}, api)


def clear_buttons(token: str, chat_id: str, message_id: int, api: str = API) -> dict:
    """The buttons under a message go once its question is answered, here or in the app."""
    return call(token, "editMessageReplyMarkup", {"chat_id": chat_id, "message_id": int(message_id),
                                                  "reply_markup": {"inline_keyboard": []}}, api)


def updates(token: str, offset: int, timeout: int = 20, api: str = API) -> list:
    """New messages and button presses (long polling). Raises with the token hidden."""
    import httpx

    try:
        response = httpx.get(f"{api.rstrip('/')}/bot{token}/getUpdates", timeout=timeout + 15, follow_redirects=False,
                             params={"offset": offset, "timeout": timeout,
                                     "allowed_updates": json.dumps(["message", "callback_query"])})
        data = response.json()
    except Exception as exc:
        raise ConnectionError(_hide(f"{type(exc).__name__}: {exc}", token)) from None
    if not data.get("ok"):
        raise ConnectionError("Telegram: " + _hide(str(data.get("description") or f"HTTP {response.status_code}"), token))
    return [row for row in data.get("result") or [] if isinstance(row, dict) and isinstance(row.get("update_id"), int)]


def private_chats(token: str, api: str = API) -> dict:
    """Who has written to the bot of late: {"ok": True, "chats": [{"id", "name"}]}, the newest first. One request,
    which leaves the messages where they are: whoever listens to the bot still gets them."""
    if not token:
        return {"ok": False, "code": "telegramFindToken", "error": "Enter the bot token first."}
    try:
        rows = updates(token, 0, 0, api)
    except ConnectionError as exc:
        said = str(exc)
        found = _code(said.removeprefix("Telegram: ")) if said.startswith("Telegram: ") else {"code": "notifyNoNetwork"}
        return {"ok": False, **found, "error": said}
    chats = {}
    for row in reversed(rows):
        chat = (row.get("message") or {}).get("chat") or {}
        if chat.get("type") == "private" and chat.get("id") and str(chat["id"]) not in chats:
            name = " ".join(str(chat.get(part) or "") for part in ("first_name", "last_name")).strip()
            nick = f"@{chat['username']}" if chat.get("username") else ""
            chats[str(chat["id"])] = " ".join(part for part in (name, nick) if part) or str(chat["id"])
    if not chats:
        return {"ok": False, "code": "telegramFindNone", "error": "Nobody has written to this bot yet."}
    return {"ok": True, "chats": [{"id": key, "name": name[:80]} for key, name in list(chats.items())[:6]]}


class ReplyWatcher:
    """Listens to the bot while a question of the agent waits for an answer from the phone.

    Only text messages and button presses from the configured chat count. Messages sent before
    the watch began are skipped: an old message is not an answer to a new question. deliver is
    called on this watcher's own thread with {"text", "message_id", "reply_to"}, a button press
    {"button", "callback_id", "message_id"}, or {"error"}.
    """

    def __init__(self, deliver, api: str = API, timeout: int = 20):
        self.deliver, self.api, self.timeout = deliver, api, timeout
        self.lock = threading.Lock()
        self.thread = None
        self.wanted = False
        self.token = self.chat = ""
        self.closed = threading.Event()

    def watch(self, token: str, chat_id: str):
        with self.lock:
            self.token, self.chat, self.wanted = token, str(chat_id), True
            if self.thread is None or not self.thread.is_alive():
                self.thread = threading.Thread(target=self.run, daemon=True, name="telegram-replies")
                self.thread.start()

    def pause(self):
        """No question waits any more: the watch ends after the current request."""
        self.wanted = False

    def close(self):
        self.wanted = False
        self.closed.set()

    def run(self):
        offset, failures = None, 0
        while self.wanted and not self.closed.is_set():
            token, chat = self.token, self.chat
            try:
                if offset is None:
                    stale = updates(token, -1, 0, self.api)
                    offset = stale[-1]["update_id"] + 1 if stale else 0
                rows = updates(token, offset, self.timeout, self.api)
                failures = 0
            except ConnectionError as exc:
                failures += 1
                if failures in {1, 10}:
                    self.deliver({"error": str(exc)})
                self.closed.wait(min(30, 2 * failures))
                continue
            for row in rows:
                offset = max(offset, row["update_id"] + 1)
                pressed = row.get("callback_query")
                if isinstance(pressed, dict):
                    # A button under one of the app's own messages in this chat, pressed by this person.
                    source = pressed.get("message") or {}
                    if (str((source.get("chat") or {}).get("id")) == chat and str((pressed.get("from") or {}).get("id")) == chat
                            and isinstance(pressed.get("data"), str)):
                        self.deliver({"button": pressed["data"], "callback_id": pressed.get("id"),
                                      "message_id": source.get("message_id")})
                    continue
                message = row.get("message") or {}
                if str((message.get("chat") or {}).get("id")) != chat or not isinstance(message.get("text"), str):
                    continue
                self.deliver({"text": message["text"], "message_id": message.get("message_id"),
                              **({"stranger": True} if str((message.get("from") or {}).get("id")) != chat else {}),  # another member of a group
                              "reply_to": (message.get("reply_to_message") or {}).get("message_id")})
        with self.lock:
            # A later watch skips what arrived meanwhile.
            if self.thread is threading.current_thread():
                self.thread = None
        if self.wanted and not self.closed.is_set():
            self.watch(self.token, self.chat)  # asked again just as this one was ending
