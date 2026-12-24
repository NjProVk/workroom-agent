"""A watcher in the user's words: what it looks at, when it tells, what it does. The page, the agent's card and the
messages in the channels all say it the same way."""
from __future__ import annotations

import json
from pathlib import Path
import re

from PySide6.QtCore import QLocale

from . import i18n
from .services import connections

PLAIN = re.compile(r"-?\d+(\.\d+)?")


class Words:
    def __init__(self, bridge):
        self.bridge = bridge

    @property
    def language(self) -> str:
        return self.bridge.settings.values.get("language") or "en"

    def text(self, key, **values) -> str:
        words = self.bridge.settings.text(key)
        for name, value in values.items():
            words = words.replace("{" + name + "}", str(value))
        return words

    def number(self, value) -> str:
        """90000 as the reader's language writes it; a value that is no plain number stays as it was."""
        said = f"{value:.10f}".rstrip("0").rstrip(".") if isinstance(value, float) else str(value or "")
        if not PLAIN.fullmatch(said):
            return said
        written = [QLocale(language).toString(float(said), "f", len(said.partition(".")[2])) for language in (self.language, "en")]
        return written[0] if any(sign in "0123456789" for sign in written[0]) else written[1]  # the page writes Western digits in Arabic too

    def source(self, row) -> str:
        source, kind = row["source"], row["source"]["kind"]
        if kind.startswith("own:"):
            return kind.removeprefix("own:")
        if kind == "folder":
            return source["folder"] + (f" ({source['mask']})" if source.get("mask") else "")
        if kind == "mcp":
            return f"{source['server']} / {source['tool']}"
        return source.get("address") or source.get("command") or ""

    def place(self, row) -> str:
        """What is looked at, with all that picks it out."""
        source = row["source"]
        more = [source.get("path"), *(source.get("place") or {}).values(), source.get("cwd"), json.dumps(source.get("args") or source.get("config"), ensure_ascii=False) if source.get("args") or source.get("config") else ""]
        return " · ".join(filter(None, [self.kind(row), self.source(row), *(str(one) for one in more if one)]))

    def kind(self, row) -> str:
        kind = row["source"]["kind"]
        return self.source(row) if kind.startswith("own:") else self.text("watchKind_" + kind)

    def when(self, row) -> str:
        parts = [self.text("watchWhen_" + one["is"], value=self.number(one.get("value")), times=i18n.count(self.language, "watchTimes", one["times"]) if "times" in one else "") for one in row["when"]]
        said = self.text("watchAnd" if row["match"] == "all" else "watchOr").join(parts)
        return said + (self.text("watchIfMatters", ask=row["judge"]["ask"]) if row["judge"]["on"] else "")

    def by(self, part) -> str:
        """The model a part of a watcher names, with the connection it goes with."""
        if not part.get("model"):
            return ""
        row = connections.find(self.bridge.settings.values, part.get("connection"))
        return self.text("watchDo_by", model=part["model"], connection=row["name"] if row else "?")

    def step(self, step, whole=False) -> str:
        """whole: with every word of a task, for whoever is to say yes to it."""
        if step["do"] == "channel":
            name = "Telegram" if step["to"] == "telegram" else next((one["name"] for one in self.bridge.channels.rows() if one["id"] == step["to"]), "?")
            return self.text(("watchDo_channel" if step["to"] else "watchDo_channels") + ("Later" if step["after"] else ""), name=name, minutes=step["after"])
        if step["do"] == "agent":
            return self.text("watchDo_agent", task=step["task"] if whole else short(step["task"])) + (self.text("watchDo_in", folder=step["folder"]) if whole and step["folder"] else "") + (self.by(step) if whole else "")
        if step["do"] == "scheme":
            return self.text("watchDo_scheme", name=next((one["name"] for one in self.bridge.schemes.rows() if one["id"] == step["scheme"]), "?")) + (f": {step['task']}" if whole and step["task"] else "")
        if step["do"] == "shown":
            return self.text("watchDo_shown", name=next((one["name"] for one in self.bridge.shown.rows if one["id"] == step["action"]), "?"))
        return self.text("watchDo_" + step["do"], address=step.get("address", ""))

    def steps(self, row) -> list[str]:
        """Every step with all its words, a line of its own each."""
        return [said[:1].upper() + said[1:] for said in (self.step(step, whole=True) for step in row["do"])]

    def every(self, row) -> str:
        minutes = row["every"]
        unit, size = ("Days", 1440) if minutes % 1440 == 0 else ("Hours", 60) if minutes % 60 == 0 else ("Minutes", 1)
        count = minutes // size
        return self.text("watchEvery" + (unit if count > 1 else unit[:-1]), n=count)

    def all(self, row) -> dict:
        when, steps = self.when(row), "; ".join(map(self.step, row["do"]))
        return {"kind": self.kind(row), "steps": self.steps(row), "source": self.source(row), "when": when[:1].upper() + when[1:], "do": steps[:1].upper() + steps[1:], "every": self.every(row), "waits": self.text("watchWaits", when=when)}

    def trouble(self, code, detail="") -> str:
        key = "watchTrouble_" + code
        words = self.text(key, detail=detail)
        return self.text("watchTrouble_failed", detail=detail or code) if words == key else words

    def event(self, event) -> str:
        """What happened, for a message."""
        if "up" in event["why"] or "down" in event["why"]:
            return self.text("watchUp" if "up" in event["why"] else "watchDown") + (f" ({event['to']})" if event["to"] else "")
        if event["items"] or event.get("left"):
            rows = [f"• {item['title']}" + (f"\n{item['link']}" if item.get("link") else "") for item in event["items"][:5]]
            rows += [f"• {self.text('watchLeft')}: {Path(path).name}" for path in (event.get("left") or [])[:max(0, 5 - len(rows))]]
            more = len(event["items"]) + len(event.get("left") or []) - len(rows)
            return "\n".join([*rows, *([self.text("watchMore", n=more)] if more > 0 else [])])
        before, after = self.number(event["from"]), self.number(event["to"])
        if before and after and len(before + after) < 200 and "\n" not in before + after:
            return f"{before} → {after}"
        return after[:900] or f"{self.text('watchLeft')}: {before[:600]}"

    def facts(self, row) -> list[list[str]]:
        """All that a yes to a watcher is a yes to, word for word."""
        when = self.when(row)
        return [[self.text("watchCardWatch"), self.place(row)], [self.text("watchCardWhen"), when[:1].upper() + when[1:]], [self.text("watchCardDo"), "\n".join(self.steps(row))], [self.text("watchFactOften"), self.every(row)]]

    def card(self, row, saw) -> dict:
        """The question before the agent sets one up."""
        watch, *rest = self.facts(row)
        return {"title": self.text("watchCardTitle", name=row["name"]), "rows": [watch, *([[self.text("watchCardNow"), self.number(saw)[:200]]] if saw else []), *rest]}

    def changes(self, old, new) -> list[list[str]]:
        """What was and what will be, of every fact that changes."""
        pairs = zip([[self.text("watchName"), old["name"]], *self.facts(old)], [[self.text("watchName"), new["name"]], *self.facts(new)])
        return [[self.text(key, field=name), said] for (name, was), (_name, will) in pairs if was != will for key, said in (("watchCardWas", was), ("watchCardWill", will))]


def short(text, most=160) -> str:
    text = " ".join(text.split())
    return text if len(text) <= most else text[:most].rstrip() + "…"
