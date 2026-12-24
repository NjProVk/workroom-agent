"""An action's steps, its questions and its end in the interface's language: for the page, the chat's card, Telegram and
the channels alike (shown_hub.py)."""
from __future__ import annotations

from pathlib import Path

from .services import shown


BEFORE = {"stopped", "failed", "cut"}  # ends that have words of their own for a run that did no step


class Words:
    def __init__(self, bridge):
        self.bridge = bridge

    def text(self, key) -> str:
        return self.bridge.settings.text(key)

    def place(self, place) -> str:
        role, name = self.text("pointRole_" + (place.get("role") or "block")), str(place.get("name") or "")
        return self.text("pointNamed").format(role=role, name=name) if name else role

    def value(self, value) -> str:
        kind = value.get("kind")
        if kind == "secret":
            row = next((row for row in self.bridge.lock_desk.secret_desk.rows if row["id"] == value["id"]), None)
            return self.text("shownSecret").format(name=row["name"]) if row else self.text("shownSecretGone")
        if kind == "ask":
            return self.text("shownAsk_" + value["secret"] if value.get("secret") else "shownAsk")
        if kind == "date":
            back, what = value["back"], value["what"]
            return self.text(f"shown_{what}_{back}") if back in (0, 1) else self.text(f"shown_{what}_back").format(count=back)
        if kind == "given":
            return self.text("shownGiven").format(name=value["name"])
        if kind == "line":
            return self.text("shownLine").format(name=Path(value["path"]).name or "?")
        text = str(value.get("text") or "")
        return self.text("shownQuoted").format(text=text if len(text) <= 80 else text[:79] + "…")

    def step(self, step, foreign=False) -> str:
        do, place = step["do"], self.place(step["place"]) if step.get("place") else ""
        if do == "open":
            return self.text("shownOpen").format(page=not foreign and step["title"] or shown.site(step["url"]))
        if do in {"type", "choose"}:
            return self.text("shownType" if do == "type" else "shownChoose").format(text=self.value(step["value"]), place=place)
        if do == "click":
            said = self.text("shownDownload" if step["effect"].get("download") else "shownClick").format(place=place)
            return f"{said} ({self.value(step['value'])})" if (step.get("value") or {}).get("kind") == "date" else said
        if do == "check":
            return self.text("shownCheck" if step.get("on") else "shownUncheck").format(place=place)
        if do == "key":
            return self.text("shownKey").format(key=step["key"])
        return self.text("shown_" + do)

    def why(self, exc) -> str:
        """An error of ours by its key (services/wrong.py, or the key alone), another's as it came."""
        told = getattr(exc, "told", None) or {}
        return self.text(told["key"]).format(**told["values"]) if told.get("key") else self.text(str(exc)) if str(exc).startswith("shown") else str(exc)

    def failed(self, step, told) -> str:
        why = self.text("shownWhy_" + told["why"]) if told.get("why") in {"covered", "gone", "disabled", "option", "value", "address"} else ""
        return self.text("shownQFailed").format(n=step["n"], step=self.step(step), why=why).strip()

    def result(self, result) -> str:
        state, files = result["state"], ", ".join(Path(file).name for file in result["files"])
        key = "shownDone" if state == "done" else f"shownEnd_{state}_0" if not result["step"] and state in BEFORE else "shownEnd_" + state
        said = self.text(key).format(n=result["step"], seconds=round(result["seconds"]))
        return " ".join(filter(None, [said, self.text("shownFiles").format(names=files) if files else "", result["note"] if not result["note"].startswith("shown") else self.text(result["note"])]))
