"""What every notification channel is made of: the fields it asks for in Settings, what it is sent,
how it answers, and the helpers the built-in channels share.

A channel either only receives notifications (Slack, Discord, e-mail...) or can also answer the
agent (`interactive = True`): an approval or the agent's question goes out as a card, and the
person's reply comes back through `listen()`. Your own channel is a Python file in the data
folder's `channels` folder with a subclass of `Channel` (docs/CHANNELS.en.md).

Secrets (tokens, passwords, webhook URLs) stay in the app's Python process: the page sees only
whether one is saved, and they are hidden in every error text a channel produces.
"""
from __future__ import annotations

import json
import re
import threading
from dataclasses import dataclass, field as dataclass_field
from typing import Callable

# What a channel can be told about; each channel picks the ones it wants in Settings.
EVENTS = ("finished", "failed", "approval", "question", "agent", "webhook", "workflow", "watch")


class ChannelError(Exception):
    """A channel could not deliver: the text is shown to the person, with secrets hidden."""


def localized(value, language: str = "en") -> str:
    """A label, help or description in the language: a channel's own {"en": ..., "de": ...}, or an
    English text, which the interface's translations may have (channelTexts)."""
    if isinstance(value, dict):
        return str(value.get(language) or value.get("en") or next(iter(value.values()), ""))
    from sim_gui.i18n import phrase
    return phrase(language, str(value or ""))


@dataclass
class Field:
    """One thing a channel asks for in Settings.

    kind: text, url, secret (a password field; saved protected, never shown again), number,
    select (choices: [(value, label)]), toggle, textarea, secret_textarea.
    label/help: English, or {"en": ..., "de": ...} for your own channel's languages. The built-in
    channels write English; their other languages are in the interface's translations
    (channelTexts in sim_gui/frontend/locales/*.json).
    """
    name: str
    label: str | dict
    kind: str = "text"
    required: bool = False
    default: str | int | bool = ""
    help: str | dict = ""
    placeholder: str = ""
    choices: list = dataclass_field(default_factory=list)

    @property
    def secret(self) -> bool:
        return self.kind in {"secret", "secret_textarea"}

    def public(self, language: str = "en") -> dict:
        def text(value):
            return localized(value, language)
        return {"name": self.name, "label": text(self.label), "kind": self.kind, "required": self.required,
                "default": self.default, "help": text(self.help), "placeholder": self.placeholder,
                "choices": [[str(value), text(label)] for value, label in self.choices]}


@dataclass
class Note:
    """A notification. text is plain text; markdown, when a channel can show it, is the same
    text with **bold** and `code`."""
    event: str
    title: str
    text: str
    chat: str = ""
    chat_id: str = ""
    priority: str = "normal"  # low, normal, high
    markdown: str = ""
    extra: dict = dataclass_field(default_factory=dict)

    def as_dict(self) -> dict:
        return {"event": self.event, "title": self.title, "text": self.text, "chat": self.chat,
                "chat_id": self.chat_id, "priority": self.priority, **({"extra": self.extra} if self.extra else {})}


@dataclass
class Card(Note):
    """An approval or a question the person can answer from this channel.

    key: short and unique; a reply names it (a button's value "<key>:<value>", or a reply to the
    message `ask()` returned a reference for). choices: (label, value) pairs — ("Approve", "y"),
    ("Deny", "n") for an approval, the agent's offered answers for a question. free_text: a
    question that takes the person's own words too. answer_hint: how to answer by text here."""
    key: str = ""
    choices: list = dataclass_field(default_factory=list)
    free_text: bool = False
    answer_hint: str = ""
    answer_url: str = ""
    answer_token: str = ""


@dataclass
class Reply:
    """What came back from the person: a pressed button (key + value, and the card's one-time
    token when the button carries it), or words (text), with the channel's reference of the
    message it replies to (ref) when the channel knows it."""
    key: str = ""
    value: str = ""
    token: str = ""
    text: str = ""
    ref: str = ""
    sender: str = ""
    error: str = ""


@dataclass
class Context:
    """What the app lends a channel: its data folder, the address of its own webhook server
    (empty when that is off: a channel answering through it is then one-way), and the app's name."""
    data: str = ""
    answer_url: str = ""
    app: str = "Workroom Agent"


class Channel:
    """A notification service. Subclass it, set kind/title/fields, and write send(); for answers,
    set interactive = True and write ask() and listen()."""
    kind = ""
    title = ""
    description: str | dict = ""
    interactive = False
    fields: list[Field] = []

    def __init__(self, config: dict, secrets: dict, context: Context | None = None):
        self.config = dict(config or {})
        self.secrets = dict(secrets or {})
        self.context = context or Context()

    # What the app calls ------------------------------------------------------------------
    def send(self, note: Note) -> None:
        raise NotImplementedError

    def ask(self, card: Card) -> str:
        """Send a card that can be answered here; return a reference to its message ("" if none).
        A one-way channel never gets this call."""
        self.send(card)
        return ""

    def listen(self, deliver: Callable[[Reply], None], stop: threading.Event) -> None:
        """Block until stop is set, calling deliver(Reply) for each answer from the person.
        Called on a thread of its own while cards of this channel wait for an answer."""
        stop.wait()

    def confirm(self, card: Card, label: str, ref: str = "") -> None:
        """The card was answered (here or in the app): say so where it was asked, if the
        channel can. Failing quietly is fine."""

    def can_answer(self) -> bool:
        return bool(self.interactive)

    # Helpers -----------------------------------------------------------------------------
    def value(self, name: str, default=None):
        """A field's value as saved (a secret one too), else default, else the field's default."""
        row = next((item for item in self.fields if item.name == name), None)
        if default is None:
            default = row.default if row is not None else ""
        current = (self.secrets if row is not None and row.secret else self.config).get(name)
        return default if current in (None, "") else current

    def hide(self, text: str) -> str:
        """Every secret of this channel (and the URL of a secret webhook) taken out of a text."""
        text = str(text)
        for secret in sorted((str(value) for value in self.secrets.values() if value), key=len, reverse=True):
            if len(secret) >= 4:
                text = text.replace(secret, "***")
        return text

    def post(self, url: str, *, json_body=None, data=None, headers=None, auth=None, timeout: float = 15.0,
             method: str = "POST"):
        """An HTTP request whose failure is a ChannelError with the secrets hidden."""
        import httpx

        try:
            response = httpx.request(method, url, json=json_body, data=data, headers=headers or {}, auth=auth,
                                     timeout=timeout, follow_redirects=False)
        except Exception as exc:
            raise ChannelError(self.hide(f"{self.title} could not be reached: {type(exc).__name__}: {exc}")) from None
        if response.status_code >= 400:
            raise ChannelError(self.hide(f"{self.title}: HTTP {response.status_code} {response.text[:300]}"))
        return response


# Words that answer an approval on a channel without buttons. Only an exact word counts.
YES = {"y", "yes", "approve", "approved", "allow", "ok", "+", "да", "так", "tak", "ja", "oui", "sí", "si", "sim",
       "是", "好", "네", "có", "हाँ", "হ্যাঁ", "نعم", "ہاں", "👍", "✅", "✔", "✔️"}
NO = {"n", "no", "deny", "denied", "refuse", "-", "нет", "ні", "nie", "nein", "non", "não", "否", "不", "아니요",
      "không", "नहीं", "না", "لا", "نہیں", "👎", "❌", "✖", "✖️"}


ALWAYS = "always"  # the third answer of some approvals: yes, and for good in this project (Bridge.allow_lasting)


def approval_word(text: str) -> str:
    """"y" or "n" for an exact yes/no word, "" otherwise."""
    word = str(text or "").strip().strip(".!").lower()
    return "y" if word in YES else "n" if word in NO else ""


def approval(card: Card) -> bool:
    """Whether the card is a yes or a no, with or without "always" beside them."""
    return {"y", "n"} <= {value for _label, value in card.choices} <= {"y", "n", ALWAYS} and not card.free_text


def card_lines(card: Card) -> str:
    """A card as plain text for a channel without buttons: the text, numbered answers, the hint."""
    lines = [card.text.strip()]
    if card.choices and not (len(card.choices) == 2 and {value for _label, value in card.choices} == {"y", "n"}):
        lines.append("")
        lines += [f"{index}. {label}" for index, (label, _value) in enumerate(card.choices, 1)]
    if card.answer_hint:
        lines += ["", card.answer_hint]
    return "\n".join(lines).strip()


def choice_of(card: Card, text: str) -> str | None:
    """The value a typed reply chooses: yes/no for an approval, a number or an answer's own words
    for a question, or (free_text) the words themselves. None when it answers nothing."""
    text = str(text or "").strip()
    if not text:
        return None
    values = {value for _label, value in card.choices}
    if values == {"y", "n"}:
        return approval_word(text) or None
    if approval(card) and approval_word(text):
        return approval_word(text)
    if text.isdigit() and 1 <= int(text) <= len(card.choices):
        return card.choices[int(text) - 1][1]
    for label, value in card.choices:
        if text.casefold() == str(label).casefold():
            return value
    return text if card.free_text else None


PLACEHOLDER = re.compile(r"\{\{\s*([a-z_]+)\s*\}\}")


def render_template(template: str, values: dict) -> object:
    """A JSON template with {{placeholders}} inside its strings, filled in and parsed. A value is
    escaped for a JSON string; {{json}} alone in a string stands for the whole notification."""
    whole = json.dumps(values.get("json", {}), ensure_ascii=False)

    def fill(match):
        name = match.group(1)
        if name == "json":
            return "\0JSON\0"
        return json.dumps(str(values.get(name, "")), ensure_ascii=False)[1:-1]

    text = PLACEHOLDER.sub(fill, template)
    text = text.replace('"\0JSON\0"', whole).replace("\0JSON\0", json.dumps(whole, ensure_ascii=False)[1:-1])
    try:
        return json.loads(text)
    except ValueError as exc:
        raise ChannelError(f"The JSON template is not valid JSON once filled in: {exc}") from None
