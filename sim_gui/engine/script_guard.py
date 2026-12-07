"""Foreign scripts in the model's answer and look-alike letters in its calls (Settings -> Experimental).

The answer is watched as it streams, below the engine. A word in a script the reader does not use,
standing in running text and seen nowhere in the conversation, never reaches the engine: the stream
is cut right before it and a second request goes on from there, as a stopped reasoning does. The
engine, the chat and the history get one unbroken answer. Wide punctuation is made plain in place.
What is "the reader's own" and what counts as a slip: sim_gui/services/scripts.py."""
from __future__ import annotations

import json
from pathlib import Path

from sim_gui.services import scripts

MODES = ("off", "mark", "fix")
WAYS = ("auto", "prefill", "message")
# Servers known to go on with an answer that was started for them (the last message is the assistant's).
PREFILL_PROVIDERS = {"llamacpp"}
MAX_CUTS = 6  # in one answer; a model that slips more often than that is left alone
NOTE = ("[Note from the app, not from the user] Your answer above was cut right before a word in a script the "
        "user does not read (“{run}”). Go on with the answer from exactly where it stops: do not repeat what is "
        "already written and do not mention this note. Write that word and the rest in the language of the "
        "answer so far.]")
CALL_NOTE = ("The app held this call back: “{word}” has {script} letters ({letters}) among letters of another "
             "alphabet, and they look the same. If you meant “{fixed}”{exists}, repeat the call with the name "
             "typed in one alphabet. If the mixed name is right, repeat the call as it is and it will run.")


class Guard:
    """The settings as they came with the latest message, and where to report what was found."""

    def __init__(self):
        self.mode, self.own, self.words, self.way = "off", set(scripts.EVERYONES), (), "message"
        self.broken = False  # the server could not go on with a cut answer: only looking from then on
        self.report = lambda owner, kind, text: None

    def configure(self, values, texts=(), provider=""):
        """values: the app's settings for this message; texts: what the user wrote in this chat."""
        values = values if isinstance(values, dict) else {}
        mode = values.get("mode") if values.get("mode") in MODES else "off"
        if mode != self.mode:
            self.broken = False
        self.mode = mode
        if mode == "off":
            return
        self.own = scripts.own_scripts(texts, values.get("scripts") or ())
        self.words = tuple(word for word in (str(row).strip() for row in values.get("words") or ()) if word)[:200]
        way = values.get("way") if values.get("way") in WAYS else "auto"
        self.way = way if way != "auto" else "prefill" if provider in PREFILL_PROVIDERS else "message"

    def cleaner(self, body, owner=None):
        return Cleaner(self, body, owner) if self.mode != "off" else None


GUARD = Guard()


class Cleaner:
    """One streamed answer: its events as they pass, and the request that goes on after a cut."""

    def __init__(self, guard, body, owner=None):
        self.guard, self.body, self.owner = guard, body if isinstance(body, dict) else {}, owner
        self.fix = guard.mode == "fix" and not guard.broken
        self.watch = scripts.Watch(guard.own, self.seen, self.cutting, repair=self.fix)
        self.haystack = None
        self.head, self.think, self.before, self.reasoning = "", None, "", []
        self.cuts, self.place, self.here, self.fresh = 0, -1, 0, False
        self.last = None

    def seen(self, run):
        """A run the conversation already has (the user's text, a file, a tool's result) is a quote."""
        if any(run in word for word in self.guard.words):
            return True
        if self.haystack is None:
            self.haystack = json.dumps(self.body.get("messages") or [], ensure_ascii=False)
        return run in self.haystack

    def cutting(self, run):
        if not self.fix:
            self.guard.report(self.owner, "found", run)
            return False
        place = len(self.watch.text)
        self.here = self.here + 1 if place == self.place else 1
        self.place = place
        # Written again at the same place, the word is the model's choice; so is the seventh one.
        if self.here > 2 or self.cuts >= MAX_CUTS:
            self.guard.report(self.owner, "kept", run)
            return False
        self.cuts += 1
        return True

    def thinking(self, content):
        """Reasoning streamed inside the answer as <think>…</think> is nobody's reading: not judged."""
        if self.think is False:
            return False
        self.head = (self.head + content)[-20000:]
        text = self.head.lstrip()
        if self.think is None:
            if len(text) < 7 and "<think>".startswith(text):
                return True
            self.think = text.startswith("<think>")
        if self.think and "</think>" in text:
            self.think = False
            return True
        return bool(self.think)

    @staticmethod
    def packed(data, content=None):
        if content is not None:
            data = {**data, "choices": [{**data["choices"][0], "delta": {**(data["choices"][0].get("delta") or {}), "content": content}},
                                        *data["choices"][1:]]}
        return b"data: " + json.dumps(data, ensure_ascii=False).encode("utf-8")

    def event(self, raw):
        """One event of the stream: (the events to pass on in its place, a slip the answer is cut before)."""
        lines = [line for line in raw.split(b"\n") if line.startswith(b"data:")]
        if len(lines) != 1:
            return [raw], None
        payload = lines[0][5:].strip()
        if payload == b"[DONE]":
            text, slip = self.watch.end()
            if not self.fix:
                return [raw], None
            if slip:
                return [], slip
            return ([self.packed(self.last, text)] if text and self.last else []) + [raw], None
        try:
            data = json.loads(payload)
            choice = data["choices"][0]
            delta = choice.get("delta") or {}
        except (ValueError, KeyError, IndexError, TypeError, AttributeError):
            return [raw], None
        if self.last is None:
            # The shape of this server's events, for a piece of text the app has to send itself.
            self.last = {**{key: value for key, value in data.items() if key != "usage"},
                         "choices": [{"index": choice.get("index", 0), "delta": {}, "finish_reason": None}]}
        reasoning = delta.get("reasoning_content") or delta.get("reasoning")
        if isinstance(reasoning, str):
            self.reasoning.append(reasoning)
        content = delta.get("content")
        ending = bool(delta.get("tool_calls") or delta.get("function_call") or choice.get("finish_reason"))
        shown, slip = content, None
        if isinstance(content, str) and content:
            if self.thinking(content):
                self.before += content
                return [raw], None
            if self.fresh:
                # The answer so far ends in a space and so may the request that goes on with it.
                content = content.lstrip(" ") if self.watch.text[-1:].isspace() else content
                self.fresh = not content
            shown, slip = self.watch.feed(content)
        if ending and slip is None:
            text, slip = self.watch.end()
            shown = (shown if isinstance(shown, str) else "") + text if text else shown
        if not self.fix:
            return [raw], None  # only looking: the stream stays the server's own, byte for byte
        if slip is not None:
            return ([self.packed(self.last, shown)] if shown else []), slip
        if shown == delta.get("content"):
            return [raw], None
        if not shown and not ending and set(delta) <= {"content"} and "usage" not in data:
            return [], None  # all of it is held back until the run ends
        return [self.packed(data, shown)], None

    # After a cut -------------------------------------------------------------------------------
    def ways(self):
        """How to go on, in the order to try: at the same place a second time, only by a message."""
        return ["message"] if self.guard.way == "message" or self.here > 1 else ["prefill", "message"]

    def follow(self, run, way):
        """The request that goes on with the answer after it was cut before run."""
        messages, kept = list(self.body.get("messages") or []), self.watch.text
        if way == "prefill":
            # The answer so far, its reasoning closed: the server holds all of it in its cache and
            # goes on with the same answer.
            thought = "<think>\n" + "".join(self.reasoning).rstrip() + "\n</think>\n\n" if self.reasoning else self.before
            return {**self.body, "messages": [*messages, {"role": "assistant", "content": (thought + kept).rstrip(" ")}]}
        return {**self.body, "messages": [*messages, {"role": "assistant", "content": kept.rstrip()},
                                          {"role": "user", "content": NOTE.format(run=run[:60])}]}

    def went_on(self, run):
        self.fresh = True
        self.guard.report(self.owner, "fixed", run)

    def failed(self, run):
        """The server refused to go on: the answer ends where it was cut, and nothing is cut again."""
        self.guard.broken = True
        self.guard.report(self.owner, "failed", run)
        end = {**(self.last or {"choices": [{}]})}
        end["choices"] = [{**end["choices"][0], "delta": {}, "finish_reason": "stop"}]
        return [b"data: " + json.dumps(end, ensure_ascii=False).encode("utf-8"), b"data: [DONE]"]

    def answer(self):
        return self.before + self.watch.text


# Look-alike letters in a call --------------------------------------------------------------------
PATH_KEYS = ("path", "file_path", "file", "filename", "directory", "dir", "folder", "cwd", "source", "destination", "target")
COMMAND_KEYS = ("cmd_command", "command", "cmd", "script")
SCRIPT_NAMES = {"cyrillic": "Cyrillic", scripts.LATIN: "Latin"}


class CallCheck:
    """Before a tool runs: a file name or a command with letters of another alphabet that look like
    the ones around them. The call is held back once, with the name as it was probably meant; the
    same call again runs, and so does one for a file that really has that name."""

    def __init__(self, guard, project):
        self.guard, self.project, self.passed = guard, Path(project), set()

    def exists(self, *parts):
        try:
            return self.project.joinpath(*parts).exists()
        except (OSError, ValueError):
            return False

    def odd_names(self, value):
        """The names in a path that mix alphabets and are not there on the disk as they are written."""
        parts, found = Path(value).parts, []
        for index, part in enumerate(parts):
            words = scripts.mixed_words(part)
            if words and not self.exists(*parts[:index + 1]):
                there = self.exists(*parts[:index], scripts.straighten(part))
                found += [(word, fixed, letters, there) for word, fixed, letters in words]
        return found

    def pre_tool_use(self, payload):
        if self.guard.mode == "off" or not isinstance(payload, dict):
            return None
        name, args = str(payload.get("name") or ""), payload.get("args") if isinstance(payload.get("args"), dict) else {}
        found = []
        for key in PATH_KEYS:
            value = args.get(key)
            if isinstance(value, str) and 0 < len(value) < 2000:
                found += self.odd_names(value)
        for key in COMMAND_KEYS:
            value = args.get(key)
            if isinstance(value, str) and 0 < len(value) < 20000:
                found += [(word, fixed, letters, False) for word, fixed, letters in scripts.mixed_words(value, both=False)]
        if not found:
            return None
        word, fixed, letters, exists = found[0]
        from sim_gui.engine.model_gate import agent_key
        if self.guard.mode != "fix":
            self.guard.report(agent_key(), "name", word)
            return None
        call = name + "\n" + json.dumps(args, ensure_ascii=False, sort_keys=True, default=str)
        if call in self.passed:
            return None
        self.passed.add(call)
        self.guard.report(agent_key(), "held", word)
        odd = "cyrillic" if scripts.script_of(letters[0]) == "cyrillic" else scripts.LATIN
        return {"behavior": "deny", "reason": CALL_NOTE.format(
            word=word, script=SCRIPT_NAMES[odd], letters=", ".join(letters), fixed=fixed,
            exists=", which exists" if exists else "")}
