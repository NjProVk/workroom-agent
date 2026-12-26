"""Session tool timings, repeat detection and measured/configured LLM cost."""
from __future__ import annotations

from collections import deque
import json
import threading
import time


class SessionMetrics:
    def __init__(self):
        self._lock = threading.RLock()
        self.calls = deque(maxlen=1000)
        self.total_tool_calls = 0
        self.total_tool_seconds = 0.0
        self._last = None
        self._repeat = 0
        self._last_error = None
        self._error_repeat = 0
        self.input_tokens = self.output_tokens = 0
        self.cost = 0.0
        self.cost_known = False
        self._messages = set()
        self.activity = ""
        self._active = {}

    def begin(self, name, args):
        signature = (name, json.dumps(args, sort_keys=True, ensure_ascii=False, default=str))
        started = time.perf_counter()
        with self._lock:
            self._repeat = self._repeat + 1 if signature == self._last else 1
            self._last = signature
            detail = next((args[key] for key in ("path", "file_path", "cmd_command", "query", "task_id") if args.get(key)), "")
            self.activity = (f"{name}: {detail}" if detail else name)[:50]
            self._active[started] = self.activity
            # Waiting for the same task once more is no loop: the wait before had its time, or a message cut it short.
            warning = "Repeated identical tool call; change the approach or reuse the earlier result." if self._repeat >= 2 and name != "task_wait" else ""
        return started, warning

    def end(self, name, args, started, error=""):
        with self._lock:
            duration = time.perf_counter() - started
            self.total_tool_calls += 1
            self.total_tool_seconds += duration
            self.calls.append({"name": name, "duration_seconds": duration,
                               "error": str(error)[:300], "summary": self._active.get(started, name[:50])})
            signature = (name, str(error)) if error else None
            self._error_repeat = self._error_repeat + 1 if signature and signature == self._last_error else (1 if error else 0)
            self._last_error = signature
            self._active.pop(started, None)
            self.activity = next(reversed(self._active.values()), "")
            return "The same tool error occurred three times. Stop repeating it and ask for guidance." if self._error_repeat >= 3 else ""

    def record_usage(self, message):
        usage = getattr(message, "usage_metadata", None) or {}
        metadata = getattr(message, "response_metadata", None) or {}
        if not usage and "cost" not in metadata:
            return
        identifier = getattr(message, "id", None) or id(message)
        with self._lock:
            if identifier in self._messages:
                return
            self._messages.add(identifier)
            incoming, outgoing = int(usage.get("input_tokens", 0)), int(usage.get("output_tokens", 0))
            self.input_tokens += incoming
            self.output_tokens += outgoing
            measured = metadata.get("cost")
            if measured is not None:
                self.cost += float(measured)
                self.cost_known = True
            else:
                from agent_sim.core.config import get_settings
                settings = get_settings()
                input_price = float(getattr(settings, "input_cost_per_million", 0))
                output_price = float(getattr(settings, "output_cost_per_million", 0))
                if input_price or output_price:
                    self.cost += (incoming * input_price + outgoing * output_price) / 1_000_000
                    self.cost_known = True

    def snapshot(self):
        with self._lock:
            return {"tool_calls": self.total_tool_calls, "tool_seconds": round(self.total_tool_seconds, 3),
                    "input_tokens": self.input_tokens, "output_tokens": self.output_tokens,
                    "cost_usd": round(self.cost, 8) if self.cost_known else None,
                    "activity": self.activity, "recent_tools": list(self.calls)[-10:]}


session_metrics = SessionMetrics()
