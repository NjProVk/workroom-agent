"""The turn's timeline: what its time went on (the "Turn timeline" built-in extension's tab).

Each turn is a set of spans on lanes: the model ("model": waiting for the model, reading the
prompt, reasoning, writing), tools ("tools"), the user ("you": an approval or a question), and one
lane per subagent ("agent:<id>", its model calls and its tools). Times are wall-clock seconds.
The app gets the turn while it runs (at most once a second) and when it ends.
"""
from __future__ import annotations

import threading
import time
import uuid

SPANS = 600  # a turn longer than this keeps its newest spans


class TurnTimeline:
    def __init__(self, emit):
        self.emit = emit
        self.lock = threading.Lock()
        self.turn = None
        self.calls = {}  # tool call id -> its open span
        self.names = {}  # subagent id -> its name
        self.changed = False
        self.sent_at = 0.0

    # The turn --------------------------------------------------------------------------------
    def begin(self, text=""):
        if self.turn is not None and self.turn["ended"] is None:
            self.end()  # a turn that ended without saying so
        with self.lock:
            self.turn = {"id": uuid.uuid4().hex[:12], "started": time.time(), "ended": None,
                         "title": " ".join(str(text or "").split())[:120], "spans": []}
            self.calls = {}
            self.changed = True
        self.publish(force=True)

    def end(self):
        with self.lock:
            if self.turn is None:
                return
            now = time.time()
            self.turn["ended"] = now
            for span in self.turn["spans"]:
                if span["end"] is None:
                    span["end"] = now  # a tool left running when the turn ended
            self.changed = True
        self.publish(force=True)

    def add(self, span):
        with self.lock:
            if self.turn is None:
                return None
            spans = self.turn["spans"]
            spans.append(span)
            if len(spans) > SPANS:
                del spans[: len(spans) - SPANS]
            self.changed = True
            return span

    def publish(self, force=False):
        """The turn as it is now, at most once a second while it runs."""
        now = time.monotonic()
        with self.lock:
            if self.turn is None or not self.changed or (not force and now - self.sent_at < 1.0):
                return
            self.changed, self.sent_at = False, now
            turn = {**self.turn, "spans": [dict(span) for span in self.turn["spans"]]}
        self.emit("turn_timeline", turn)

    # What happened ------------------------------------------------------------------------------
    def lane(self, agent):
        return "model" if agent is None else "agent:" + str(agent)

    def model_call(self, record):
        """One call to the model (sim_gui.engine.model_gate.Timeline): its phases as spans."""
        if record.get("check"):
            return  # the app's own /goal check is not the agent's work
        agent = record.get("agent")
        lane = self.lane(agent)
        sent, end = record.get("sent"), record.get("end")
        if not sent or not end:
            return
        info = {key: record.get(key) for key in ("cached", "fresh", "prompt", "cause") if record.get(key) is not None}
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
            if span is not None:
                span["end"] = time.time()
                if failed:
                    span["failed"] = True
                self.changed = True

    def waiting(self, kind, start, end, label=""):
        """The user was waited for: an approval card or a question."""
        self.add({"lane": "you", "kind": "question" if kind == "text" else "approval", "start": start, "end": end,
                  "label": str(label or "")[:120]})

    def subagent(self, info):
        """A subagent's run, as its own lane."""
        identifier = str(info.get("id") or "")
        if not identifier:
            return
        self.names[identifier] = str(info.get("name") or identifier)
        lane = self.lane(identifier)
        with self.lock:
            if self.turn is None:
                return
            run = next((span for span in reversed(self.turn["spans"]) if span["lane"] == lane and span["kind"] == "run"), None)
            if info.get("status") == "running" and (run is None or run["end"] is not None):
                self.turn["spans"].append({"lane": lane, "kind": "run", "start": time.time(), "end": None,
                                           "label": self.names[identifier]})
            elif info.get("status") != "running" and run is not None and run["end"] is None:
                run["end"] = time.time()
                run["status"] = str(info.get("status") or "")
            self.changed = True
