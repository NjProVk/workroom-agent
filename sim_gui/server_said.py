"""What a chat says while its model server does not answer (server_wait.py), in words: for the console, the phone and the messengers. The window draws
its own card (frontend/server_card.js)."""
from __future__ import annotations

START = {"off": ("serverStartSend", "serverStartGo"), "failed": ("serverStartAgain", "serverStartAgain")}


def said(text, card) -> dict:
    """{"title", "notes", "choices": [(what it does, its words)]}. text: gives the words of a key."""
    state, held = card["state"], bool(card.get("held"))

    def t(key):
        words = text(key)
        for name in ("name", "address", "model"):
            words = words.replace("{" + name + "}", str(card.get(name) or ""))
        return words
    after = t("serverStartingText" if held else "serverStartingAnswer")
    title, notes = {"off": ("serverOffTitle", [t("serverOffText" if held else "serverOffAnswer"), str(card.get("address") or "")]),
                    "silent": ("serverSilentTitle", [t("serverSilentText") if held else after]),
                    "starting": ("serverStartingTitle", [after]),
                    "failed": ("serverFailedTitle", [t("serverFailedText"), str(card.get("line") or "…")[:300]]),
                    "key": ("serverKeyTitle", [t("serverKeyText")]), "model": ("serverModelTitle", [t("serverModelText")])}[state]
    does = [("start", t(START[state][not held]))] if state in START else [("stop", t("launchStop"))] if state == "starting" else []
    return {"title": t(title), "notes": notes, "choices": [*does, ("drop", t("serverDrop" if held else "serverDropAnswer"))]}
