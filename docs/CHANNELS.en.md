# Workroom Agent: notification channels of your own

Workroom Agent sends notifications — a turn finished, the agent waits for an approval or asks a
question, the agent's own messages — to the channels in **Settings → Notifications**. Telegram,
ntfy, Gotify, Pushover, Slack, Discord, e-mail (SMTP), Lark, Feishu, Mattermost, Matrix, Zulip and a
generic JSON webhook come with the app. Any other service is one Python file.

## Where the file goes

**Settings → Notifications → Your own channels folder** opens the folder (`channels` in the app's
data folder). Put `my_service.py` there and open Settings → Notifications again: the service is in
the list of the "Add a channel" form. A file that fails to load is listed with its error; the other
channels keep working. Change the file and reopen Settings to load it again.

## One-way: a channel that only receives

```python
from sim_gui.services.channels import Channel, Field, Note


class HomeAssistant(Channel):
    kind = "home-assistant"           # unique: lowercase letters, digits, - and _
    title = "Home Assistant"
    description = "Notifications through a Home Assistant notify service."
    fields = [
        Field("server", "Server", "url", required=True, placeholder="http://homeassistant.local:8123"),
        Field("token", "Long-lived access token", "secret", required=True),
        Field("service", "Notify service", "text", default="notify", help="notify.mobile_app_my_phone → mobile_app_my_phone"),
    ]

    def send(self, note: Note) -> None:
        server = str(self.value("server")).rstrip("/")
        self.post(f"{server}/api/services/notify/{self.value('service')}",
                  headers={"Authorization": f"Bearer {self.value('token')}"},
                  json_body={"title": note.title, "message": note.text})
```

That is a whole channel. The form in Settings is drawn from `fields`, the values are checked, and
`send()` is called on a background thread for each notification the person chose for this channel.

## Two-way: a channel that can answer the agent

Set `interactive = True` and write `ask()` and `listen()` too:

```python
import threading
from sim_gui.services.channels import Channel, Field, Card, Reply


class MyChat(Channel):
    kind = "my-chat"
    title = "My chat"
    interactive = True
    fields = [Field("url", "API address", "url", required=True), Field("token", "Token", "secret", required=True)]

    def send(self, note):
        self.post(self.value("url") + "/messages", json_body={"text": f"{note.title}\n\n{note.text}"},
                  headers={"Authorization": "Bearer " + self.value("token")})

    def ask(self, card: Card) -> str:
        # card.text already ends with how to answer by text (card.answer_hint); card.choices are
        # (label, value) pairs: ("✅ Approve", "y"), ("❌ Deny", "n") for an approval.
        answer = self.post(self.value("url") + "/messages", json_body={
            "text": f"{card.title}\n\n{card.text}\n\n{card.answer_hint}",
            "buttons": [{"label": label, "data": f"{card.key}:{value}"} for label, value in card.choices]})
        return str(answer.json()["id"])   # replies to this message are routed to this card

    def listen(self, deliver, stop: threading.Event) -> None:
        last = None
        while not stop.is_set():
            for row in self.post(self.value("url") + "/updates", method="GET", json_body=None).json():
                last = row["id"]
                if row.get("button"):                       # "<key>:<value>" from a button
                    key, _, value = row["button"].partition(":")
                    deliver(Reply(key=key, value=value))
                else:                                       # words: "yes", "2", "use the cache"
                    deliver(Reply(text=row["text"], ref=str(row.get("reply_to") or "")))
            stop.wait(3)
```

The app starts `listen()` on a thread of its own when a card of this channel waits for an answer and
sets `stop` when none waits any more. `deliver()` is safe to call from that thread.

How an answer is matched to a question:

- `Reply(key=..., value=...)` — a button: `key` is `card.key`, `value` one of the card's choice values
  (or, for a question that takes the person's own words, any text).
- `Reply(text=..., ref=...)` — words replying to the message `ask()` returned as `ref`.
- `Reply(text="ab12 yes")` — words starting with a card's key (shown in the hint when several
  questions wait).
- `Reply(text="yes")` — when only one card of this channel waits.

Words answer an approval only when they are exactly a yes or a no (`y`, `yes`, `approve`, `да`,
`👍`, `n`, `no`, `deny`, `нет`, `👎`…), a question with offered answers by the answer's number or its
words. Nothing else is ever applied. Answer only for the person: check the sender in `listen()` (the
Matrix and Zulip channels ask for "Answers only from" and ignore everyone else).

`Reply(error="...")` reports trouble; the app shows it under the channel in Settings.

## The interface

| | |
|---|---|
| `kind`, `title` | The service's id and name. `description`: a line under its form (a string, or `{"en": ..., "ru": ...}`). |
| `interactive` | `True` when the person can answer from the channel. `can_answer()` may narrow it by the settings (Matrix: only with "Answers only from" filled in). |
| `fields` | `Field(name, label, kind, required=False, default="", help="", placeholder="", choices=[])`. Kinds: `text`, `url`, `number`, `select` (choices: `[(value, label)]`), `toggle`, `textarea`, and `secret` / `secret_textarea` for tokens and passwords. |
| `send(note)` | Deliver a `Note`; raise `ChannelError("...")` (or let an exception out) when it fails. |
| `ask(card)` | Deliver a `Card` that can be answered; return a reference to its message or `""`. |
| `listen(deliver, stop)` | Two-way only: call `deliver(Reply(...))` for each answer until `stop` is set. |
| `confirm(card, label, ref)` | Optional: the card was answered (here or elsewhere) — say so where it was asked. |

`Note`: `event` (`finished`, `failed`, `approval`, `question`, `agent`, `webhook`, `workflow`, `watch`, `test`),
`title`, `text`, `chat`, `chat_id`, `priority` (`low`, `normal`, `high`), `extra` (a dict), `as_dict()`.
`Card` is a `Note` with `key`, `choices`, `free_text`, `answer_hint`.

Helpers on `self`: `value(name)` (a field's value, secret ones too), `post(url, json_body=, data=,
headers=, auth=, method=, timeout=)` (an HTTP request that raises `ChannelError` with your secrets
hidden), `hide(text)`, `context.data` (the data folder), `context.answer_url` (the app's webhook
server for answers, `""` when it is off). From the module: `card_lines(card)`, `choice_of(card, text)`,
`approval_word(text)`, `render_template(json_template, values)`.

## Secrets

Values of `secret` fields are stored encrypted (Windows DPAPI, or the system keyring) and never sent
to the window: the form only shows that one is saved. Every error text a channel raises through
`self.post()` or `ChannelError` has them replaced with `***`. Do not print them yourself.

## Asking an AI to write one

**Settings → Notifications → Copy the guide for an AI** copies this text. Paste it to an AI with the
service's API documentation and ask for a channel file; save the answer as a `.py` file in the
channels folder.
