"""Two guards on a turn, run before every tool call (the engine's pre_tool_use hook).

Turn limit (Settings -> Agent, off by default): after so many minutes or tool calls of the main
agent the user is asked whether it goes on, stops, or answers at once without more tools; with
no answer in time the chosen default applies. Going on grants the same again.

Loop guard (on by default): the same call with the same arguments several times in a row. At the
first threshold the agent hears it should change its approach; at the second the user is asked.
With no answer in time the agent is told it is most likely stuck in a loop and must stop and say
so. A subagent is never asked: at the second threshold its repeated call is refused.
"""
from __future__ import annotations

import asyncio
import json
import threading
import time

CONTINUE, STOP, ANSWER = "continue", "stop", "answer"
ACTIONS = (CONTINUE, STOP, ANSWER)

ANSWER_NOW = ("SYSTEM EVENT: Stop calling tools now. Write your final answer for the user with what you have: "
              "what is done, what is not, and what you would do next.")
STOPPED = "SYSTEM EVENT: The user stopped this turn at its limit. Do not call more tools."
LOOP_HINT = ("SYSTEM EVENT: You have called {name} with exactly the same arguments {count} times in a row. "
             "Repeating it will not change the result. Use the earlier result, or change your approach: "
             "different arguments, another tool, or ask the user.")
LOOP_STUCK = ("SYSTEM EVENT: You are most likely stuck in a loop: {name} was called with the same arguments {count} "
              "times in a row and the user did not answer. Stop now. Do not call more tools. In your final answer "
              "say what you tried, where you are stuck, and what you need from the user.")
LOOP_SUBAGENT = ("SYSTEM EVENT: Refused: {name} was called with the same arguments {count} times in a row. You are most "
                 "likely stuck in a loop. Stop, and report what you tried and where you are stuck.")

# The user's question and buttons, from the interface's translations.
TEXT_KEYS = {"limit": "guardLimitQuestion", "loop": "guardLoopQuestion", CONTINUE: "turnLimit_continue",
             STOP: "turnLimit_stop", ANSWER: "turnLimit_answer", "nudge": "guardNudge"}
DEFAULTS = {"turn_limit_enabled": False, "turn_limit_minutes": 30, "turn_limit_calls": 100, "turn_limit_timeout": 300,
            "turn_limit_default": CONTINUE, "loop_guard_enabled": True, "loop_guard_warn": 3, "loop_guard_ask": 5,
            "loop_guard_timeout": 300, "language": "en"}


# Tools that run a command line, and their argument that only labels the call for the reader. A
# model that numbers its attempts there ("attempt 7") never repeated itself, and thirty runs of
# one failing command went by unnoticed.
COMMAND_TOOLS = {"run_command", "terminal_run", "ssh_run_command"}
LABELS = {"description"}


def signature(name, args):
    """What makes two calls the same call: the tool and what it is asked to do."""
    if name in COMMAND_TOOLS and isinstance(args, dict):
        args = {key: " ".join(value.split()) if key in {"cmd_command", "command"} and isinstance(value, str) else value
                for key, value in args.items() if key not in LABELS and value not in (None, "", False)}
    try:
        return name, json.dumps(args, sort_keys=True, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        return name, repr(args)


class TurnGuard:
    def __init__(self, worker):
        self.worker = worker
        self.lock = threading.RLock()
        self.options = dict(DEFAULTS)
        self.start_turn()

    def configure(self, options):
        if isinstance(options, dict):
            self.options.update({key: value for key, value in options.items() if key in DEFAULTS})

    def start_turn(self):
        with self.lock:
            self.started = time.monotonic()
            self.calls = 0
            # Where the limit is now; "go on" moves it further.
            self.minutes_at = float(self.options["turn_limit_minutes"])
            self.calls_at = int(self.options["turn_limit_calls"])
            self.finish = ""  # once set, every further tool call of the turn is refused with it
            self.last = {}  # who (main or a subagent) -> (call signature, times in a row)

    def text(self, key, **values):
        from sim_gui.i18n import text
        return text(self.options.get("language"), TEXT_KEYS[key], **values)

    # The engine calls the hook from its event loop (async tools) or a worker thread (sync ones).
    # Most calls are decided at once, with a plain answer. Only a question to the user waits: in a
    # thread when a loop runs here (the hook then returns an awaitable), inline otherwise.
    def pre_tool_use(self, payload):
        decision = self.decide(payload)
        if not callable(decision):
            return decision
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return decision()
        return asyncio.to_thread(decision)

    def check(self, payload):
        """The same decision, waiting for the user right here when one is asked."""
        decision = self.decide(payload)
        return decision() if callable(decision) else decision

    def decide(self, payload):
        """None (go ahead), a refusal, or a function that asks the user and then decides."""
        from sim_gui.engine.subagents import CURRENT_SUBAGENT
        name, args = str(payload.get("name") or "tool"), payload.get("args") or {}
        agent = CURRENT_SUBAGENT.get()
        who = str(agent.get("id")) if isinstance(agent, dict) else ("subagent" if agent else "main")
        with self.lock:
            if who == "main" and self.finish:
                return {"behavior": "deny", "reason": self.finish}
            key, count = signature(name, args), 0
            if self.options["loop_guard_enabled"]:
                previous = self.last.get(who)
                count = previous[1] + 1 if previous and previous[0] == key else 1
                self.last[who] = (key, count)
        loop = self.loop_decision(who, name, key, count) if count else None
        if loop is not None:
            return loop
        if who == "main" and self.options["turn_limit_enabled"]:
            return self.limit_decision()
        return None

    def loop_decision(self, who, name, key, count):
        warn, ask = int(self.options["loop_guard_warn"]), int(self.options["loop_guard_ask"])
        if count == warn and count < ask:
            # The call goes ahead; the agent hears it with the result.
            self.worker.guard_note(LOOP_HINT.format(name=name, count=count))
            return None
        if count < ask:
            return None
        if who != "main":
            return {"behavior": "deny", "reason": LOOP_SUBAGENT.format(name=name, count=count)}

        def asked():
            choice = self.ask(self.text("loop", name=name, count=count), [CONTINUE, STOP, "nudge"],
                              int(self.options["loop_guard_timeout"]), "loop_guard")
            with self.lock:
                if choice == CONTINUE:
                    self.last[who] = (key, 0)  # the count starts over
                    return None
                # "Have it say it is stuck", or nobody answered: the agent stops and explains.
                self.finish = STOPPED if choice == STOP else LOOP_STUCK.format(name=name, count=count)
            if choice == STOP:
                self.worker.stop_turn()
            return {"behavior": "deny", "reason": self.finish}
        return asked

    def limit_decision(self):
        with self.lock:
            minutes = (time.monotonic() - self.started) / 60
            over = self.calls >= self.calls_at or minutes >= self.minutes_at
            self.calls += 1
            done = self.calls - 1
        if not over:
            return None

        def asked():
            choice = self.ask(self.text("limit", minutes=round(minutes), calls=done), [CONTINUE, STOP, ANSWER],
                              int(self.options["turn_limit_timeout"]), "turn_limit")
            if choice is None:
                choice = self.options.get("turn_limit_default") if self.options.get("turn_limit_default") in ACTIONS else CONTINUE
            with self.lock:
                if choice == CONTINUE:
                    self.calls_at = done + int(self.options["turn_limit_calls"])
                    self.minutes_at = minutes + float(self.options["turn_limit_minutes"])
                    return None
                self.finish = STOPPED if choice == STOP else ANSWER_NOW
            if choice == STOP:
                self.worker.stop_turn()
            return {"behavior": "deny", "reason": self.finish}
        return asked

    def ask(self, message, choices, timeout, source):
        """The user's choice, or None when no answer came in time (or the turn ended)."""
        labels = [self.text(choice) for choice in choices]
        answer = self.worker.ask_choice(message, labels, timeout, source)
        control = getattr(self.worker, "control", None)
        if control is not None and control.cancel.is_set():
            return None  # Stop ended the turn: whatever came back is not the user's answer
        if isinstance(answer, str) and answer in labels:
            return choices[labels.index(answer)]
        if isinstance(answer, str) and answer.strip() and not answer.startswith("SYSTEM EVENT:"):
            # Words of the user's own: the agent goes on and hears them.
            self.worker.guard_note(answer.strip())
            return CONTINUE
        return None
