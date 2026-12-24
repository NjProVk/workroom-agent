"""The turn's timeline: what its time went on (the "Turn timeline" built-in extension's tab).

Each turn is a set of spans on lanes: the model ("model": waiting for the model, reading the
prompt, reasoning, writing, a refusal and the pause after it), tools ("tools"), the user ("you": an
approval or a question), and one lane per subagent ("agent:<id>", its model calls and its tools).
Times are wall-clock seconds. The app gets the turn while it runs (at most once a second) and when it
ends. What goes on right now, a call to the model or a card the user has not answered, is in it with no
end yet. A subagent may work on after the answer: what it does then belongs to no turn, and the turn only
says that it did ("after"). In a long turn the short steps of its beginning are folded together, a stretch of each lane into
one span ("steps") that says how much of it went on what.
"""
from __future__ import annotations

import re
import threading
import time
import uuid

SPANS = 600  # more than this, and the short steps of the turn's beginning are folded
FOLDED = 400  # to about this many
NEWEST = 150  # the steps that are never folded yet
SHORT = {"prompt", "think", "write", "tool", "queue", "slot", "steps"}
CODE = re.compile(r"(?:code|status|HTTP)[: ]+([45]\d\d)\b", re.I)  # in what a server's refusal says


def read_again(record):
    """How many tokens of a prompt the server read once more though it had them: of what it held after this agent's last
    request, what it did not find now. New text is no loss, however long; nor are the few thousand a turn's end costs."""
    cached, fresh, held = record.get("cached") or 0, record.get("fresh") or 0, record.get("held") or 0
    again = min(fresh, held - cached)
    return again if again > 2000 and again > 0.1 * (cached + fresh) else 0


def folded(spans, started, now):
    """The turn's spans with the short steps of its beginning folded: no second is lost and nothing is moved, there is only
    less detail where the picture is too small to show it. A step that took long keeps a span of its own."""
    old, new = spans[:-NEWEST], spans[-NEWEST:]
    size = max(0.5, (now - started) / 120)  # about the hundredth part of the picture
    while True:
        result, last = [], {}
        for span in sorted(old, key=lambda row: row["start"]):
            if span["kind"] not in SHORT or span["end"] is None or span["end"] - span["start"] >= size:
                result.append(span)
                if span["kind"] in SHORT:
                    last.pop(span["lane"], None)
                continue
            place = last.get(span["lane"])
            if place is not None and max(result[place]["end"], span["end"]) - result[place]["start"] <= size:
                result[place] = joined(result[place], span)
            else:
                last[span["lane"]] = len(result)
                result.append(span)
        if len(result) + len(new) <= FOLDED or len(result) <= 1:
            return result + new
        size *= 1.6


def joined(first, second):
    made = {"lane": first["lane"], "kind": "steps", "start": min(first["start"], second["start"]),
            "end": max(first["end"], second["end"]), "label": "", "sums": {}, "steps": 0, "calls": 0, "cached": 0, "fresh": 0, "failed": 0,
            "losses": 0, "again": 0, "causes": {}}
    for span in (first, second):
        whole = span["kind"] == "steps"
        for kind, seconds in (span["sums"] if whole else {span["kind"]: span["end"] - span["start"]}).items():
            made["sums"][kind] = made["sums"].get(kind, 0) + seconds
        made["steps"] += span["steps"] if whole else 1
        made["calls"] += span["calls"] if whole else span["kind"] == "prompt"
        for name in ("cached", "fresh", "failed", "again"):
            made[name] += int(span.get(name) or 0)
        made["losses"] += span.get("losses", 0) if whole else bool(span.get("again"))
        for cause, tokens in (span.get("causes", {}) if whole else {span.get("cause") or "": span["again"]} if span.get("again") else {}).items():
            made["causes"][cause] = made["causes"].get(cause, 0) + tokens
    return made


class TurnTimeline:
    def __init__(self, emit):
        self.emit = emit
        self.lock = threading.Lock()
        self.turn = None
        self.calls = {}  # tool call id -> its open span
        self.names = {}  # subagent id -> its name
        self.working = {}  # subagent id -> its name, while it runs
        self.live = {}  # lane -> the spans of its call to the model that goes on
        self.changed = False
        self.sent_at = 0.0
        self.cloud = False  # the model is someone else's: a cache lost there was not taken by another chat

    # The turn --------------------------------------------------------------------------------
    def begin(self, text="", asked=None):
        """asked: when the message was sent. Kept where the engine had to start or get ready first, which is no part of the turn."""
        if self.turn is not None and self.turn["ended"] is None:
            self.end()  # a turn that ended without saying so
        with self.lock:
            self.turn = {"id": uuid.uuid4().hex[:12], "started": time.time(), "ended": None,
                         "title": " ".join(str(text or "").split())[:120], "spans": []}
            if self.cloud:
                self.turn["cloud"] = True
            if type(asked) in (int, float) and self.turn["started"] - asked >= 1:
                self.turn["asked"] = asked
            self.calls = {}
            self.live = {lane: spans for lane, spans in self.live.items() if lane != "model"}
            for identifier, name in self.working.items():  # begun in a turn before, and still at it
                self.turn["spans"].append({"lane": self.lane(identifier), "kind": "run", "start": self.turn["started"], "end": None, "label": name, "carried": True})
            self.changed = True
        self.publish(force=True)

    def end(self):
        with self.lock:
            if self.turn is None:
                return
            now = time.time()
            self.turn["ended"] = now
            for span in self.turn["spans"]:
                if span["end"] is None or span["end"] > now:
                    span["end"] = now  # a tool left running, or a pause cut short, when the turn ended
            self.live.pop("model", None)
            if self.working:
                self.turn["after"] = {self.lane(identifier): {"label": name, "until": None} for identifier, name in self.working.items()}
            self.changed = True
        self.publish(force=True)

    def add(self, span):
        with self.lock:
            if self.turn is None:
                return None
            ended = self.turn["ended"]
            if ended is not None:
                if span["start"] >= ended:
                    return None  # after the answer: there is no place for it in the turn
                span["end"] = min(span["end"] or ended, ended)
            spans = self.turn["spans"]
            spans.append(span)
            if len(spans) > SPANS:
                spans[:] = folded(spans, self.turn["started"], time.time())
            self.changed = True
            return span

    def publish(self, force=False):
        """The turn as it is now, at most once a second while it runs."""
        now = time.monotonic()
        with self.lock:
            if self.turn is None or not self.changed or (not force and now - self.sent_at < 1.0):
                return
            self.changed, self.sent_at = False, now
            going = [] if self.turn["ended"] is not None else [span for spans in self.live.values() for span in spans]
            turn = {**self.turn, "spans": [dict(span) for span in (*self.turn["spans"], *going)]}
        self.emit("turn_timeline", turn)

    # What happened ------------------------------------------------------------------------------
    def lane(self, agent):
        return "model" if agent is None else "agent:" + str(agent)

    def model_call(self, record):
        """One call to the model (sim_gui.engine.model_gate.Timeline): its phases as spans. One that goes on comes at
        each of its steps, with no end, and stands beside the turn's own spans until it is over."""
        if record.get("check"):
            return  # the app's own /goal check is not the agent's work
        agent = record.get("agent")
        lane = self.lane(agent)
        sent, end = record.get("sent"), record.get("end")
        if not end:
            begun = {"queue": record.get("waits") or (record.get("queued") or [None])[0], "slot": (record.get("slot_at") or [None])[0],
                     "prompt": sent, "think": record.get("think_start"), "write": record.get("write_start")}
            going = [{"lane": lane, "kind": kind, "start": start, "end": None, "label": ""} for kind, start in begun.items() if start]
            for span, after in zip(going, going[1:]):
                span["end"] = after["start"]
            with self.lock:
                self.live[lane], self.changed = going, True
            return
        with self.lock:
            self.live.pop(lane, None)
        if not sent:
            return
        if record.get("refused") is not None:
            # The server said no, or was not there (0): the pause before the next try has a span of its own.
            self.add({"lane": lane, "kind": "retry", "start": sent, "end": end, "label": str(record["refused"] or "")})
            return
        info = {key: record.get(key) for key in ("cached", "fresh", "prompt", "cause") if record.get(key) is not None}
        if record.get("summary"):
            info["summary"] = True  # a compaction's own prompt: not the agent's conversation read again
        elif record.get("cached") is not None or record.get("fresh") is not None:
            info["again"] = read_again(record)
        if record.get("queued"):
            start, stop = record["queued"]
            self.add({"lane": lane, "kind": "queue", "start": start, "end": stop, "label": ""})
        if record.get("slot_at"):
            # The chat's cache saved to the server's disk, or loaded back (Settings -> Provider).
            start, stop = record["slot_at"]
            done = record.get("slot_cache") or {}
            self.add({"lane": lane, "kind": "slot", "start": start, "end": stop, "label": "",
                      **{key: done[key] for key in ("saved", "restored") if key in done}})
        first = record.get("first") or end
        think_start = record.get("think_start")
        write_start = record.get("write_start")
        # Until the first token the server reads the prompt (or the part not in its cache).
        reading_end = min(value for value in (think_start, write_start, first) if value)
        if not record.get("stopped") or not record.get("think_start"):
            self.add({"lane": lane, "kind": "prompt", "start": sent, "end": reading_end, "label": "", **info})
        if think_start:
            self.add({"lane": lane, "kind": "think", "start": think_start,
                      "end": record.get("stopped") or record.get("think_end") or end, "label": "",
                      **({"stopped": True} if record.get("stopped") else {})})
        if write_start:
            self.add({"lane": lane, "kind": "write", "start": write_start, "end": record.get("write_end") or end, "label": ""})

    def tool_start(self, call_id, name, agent=None):
        if not call_id:
            return
        span = self.add({"lane": "tools" if agent is None else self.lane(agent), "kind": "tool",
                         "start": time.time(), "end": None, "label": str(name or "tool")[:80]})
        if span is not None:
            # Calls without an id are paired by name, first in first out.
            self.calls.setdefault(str(call_id), []).append(span)

    def tool_end(self, call_id, failed=False):
        with self.lock:
            waiting = self.calls.get(str(call_id or "")) or []
            span = waiting.pop(0) if waiting else None
            if span is not None and self.turn["ended"] is None:
                span["end"] = time.time()
                if failed:
                    span["failed"] = True
                self.changed = True

    def retry(self, notice, agent=None):
        """The server refused a request, and the app waits before it asks again (turn_support.retry_notice)."""
        wait = (notice.get("params") or {}).get("wait")
        if wait:
            now, code = time.time(), CODE.search(str(notice.get("detail") or ""))
            label = code.group(1) if code else "429" if notice.get("key") == "modelRetryLimit" else ""
            self.add({"lane": self.lane(agent), "kind": "retry", "start": now, "end": now + float(wait), "label": label, "pause": True})

    def waiting(self, kind, start, end=None, label=""):
        """The user is waited for: an approval card or a question. It ends with answered()."""
        return self.add({"lane": "you", "kind": "question" if kind == "text" else "approval", "start": start, "end": end,
                         "label": str(label or "")[:120]})

    def answered(self, span):
        with self.lock:
            if span is not None and span["end"] is None:
                span["end"], self.changed = time.time(), True

    def subagent(self, info):
        """A subagent's run, as its own lane."""
        identifier = str(info.get("id") or "")
        if not identifier:
            return
        self.names[identifier] = str(info.get("name") or identifier)
        lane, running = self.lane(identifier), info.get("status") == "running"
        with self.lock:
            if running:
                self.working[identifier] = self.names[identifier]
            else:
                self.working.pop(identifier, None)
                self.live.pop(lane, None)
            if self.turn is None:
                return
            if self.turn["ended"] is not None:
                late = self.turn.get("after", {}).get(lane)
                if running and late is None:
                    self.turn.setdefault("after", {})[lane] = {"label": self.names[identifier], "until": None}
                elif not running and late is not None:
                    late["until"] = time.time()
                self.changed = True
                return
            run = next((span for span in reversed(self.turn["spans"]) if span["lane"] == lane and span["kind"] == "run"), None)
            if running and (run is None or run["end"] is not None):
                self.turn["spans"].append({"lane": lane, "kind": "run", "start": time.time(), "end": None,
                                           "label": self.names[identifier]})
            elif not running and run is not None and run["end"] is None:
                run["end"] = time.time()
                run["status"] = str(info.get("status") or "")
            self.changed = True
