"""Keys of the user's own (Settings -> Hotkeys). A key does what a line of the command palette does, opens a chat, a folder or
a site, puts a text into the message field, or starts a task, a scheme or an action. The page runs them
(frontend/own_keys.js); a folder, a site and a task are the app's to open (Bridge.open_own, as for the tray's items)."""
from __future__ import annotations

import re
from urllib.parse import urlparse

from .wrong import Wrong

ACTIONS = {"command", "setting", "switch", "text", "chat", "folder", "url", "task", "scheme", "shown"}
MOST = 60
HELD = ("Ctrl", "Alt", "Shift", "Meta")


def possible(keys) -> bool:
    """A press as the page writes it ("Ctrl+Alt+K"): with Ctrl, Alt or Meta, or one of F1-F12."""
    *held, key = str(keys).split("+")
    return (held == [name for name in HELD if name in held] and bool(re.fullmatch(r"[A-Za-z0-9]{1,20}", key)) and key not in HELD
            and (bool({"Ctrl", "Alt", "Meta"} & set(held)) or bool(re.fullmatch(r"F(?:[1-9]|1[0-2])", key))))


def switchable(defaults) -> set:
    """The settings a key may turn on and off: none that protects, or that lets the agent or others do more. Those a file
    may not bring unasked either (settings_transfer)."""
    from .settings_transfer import ASKED, LOCAL
    kept = LOCAL | {key for row in ASKED for key in row.settings}
    return {key for key, value in defaults.items() if isinstance(value, bool) and key not in kept and not key.startswith("protected_")}


def clean(rows, defaults) -> list:
    """The rows as they are kept. One without keys gave them to another row, and waits for new ones."""
    if not isinstance(rows, list) or len(rows) > MOST:
        raise Wrong(f"At most {MOST} shortcuts", "wrongTooMany", tab="shortcuts", most=MOST)
    result, seen, taken = [], set(), set()
    for number, row in enumerate(rows):
        if not isinstance(row, dict):
            raise ValueError("Invalid shortcut")
        item = {"id": str(row.get("id") or ""), "keys": str(row.get("keys") or ""), "action": row.get("action"), "value": str(row.get("value") or "").strip()[:20000],
                "label": " ".join(str(row.get("label") or "").split())[:200], "send": row.get("send") is True and row.get("action") == "text"}
        if not re.fullmatch(r"[a-z0-9-]{1,40}", item["id"]) or item["id"] in seen:
            raise ValueError("Invalid shortcut id")
        seen.add(item["id"])
        if item["keys"]:
            if not possible(item["keys"]) or item["keys"] in taken:
                raise ValueError(f"Shortcut keys {item['keys']}: not a press, or used twice")
            taken.add(item["keys"])
        if item["action"] not in ACTIONS:
            raise ValueError("Shortcut: unknown action")
        place = {"tab": "shortcuts", "row": number, "field": "value"}
        if not item["value"]:
            raise Wrong(f"Shortcut {item['label']}: fill in what it opens or runs", "wrongTrayEmpty", **place)
        if item["action"] == "url" and urlparse(item["value"]).scheme not in {"http", "https"}:
            raise Wrong("Shortcut: the link must start with http:// or https://", "", **place)
        # A setting that is no more is told on the page: it must not keep the others from being saved.
        if item["action"] == "switch" and item["value"] in defaults and item["value"] not in switchable(defaults):
            raise ValueError("This setting cannot be switched with a key")
        result.append(item)
    return result
