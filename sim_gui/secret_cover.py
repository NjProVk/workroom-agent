"""Secrets on the user's own screen (Settings -> Locks -> Secrets, "Hide on the screen too").

What a tool brought back stands in the chat as it was, for the user. With this on, the page gets it as the chat's model
did: a value the model did not see is a sign with its name, and opens with a click. The value is not in the page before
that, so it is on no picture of the screen and in no copy of the text. The chat itself is never changed here.
"""
from __future__ import annotations

import threading
import time

from sim_gui.engine.secret_mask import PLACEHOLDER, Mask, chat_salt
from sim_gui.services import external_models, named_secrets

AROUND = 4200  # a value has at most 4,000 letters: as much is read on both sides of a part, to see one that its edge cuts
FRESH = 3.0    # seconds that the values are believed: a step at work goes to the page several times a second


class SecretCover:
    def __init__(self, desk):
        self.desk = desk
        self.lock = threading.RLock()  # an output's next part is read in a thread of its own
        self.masks = {}  # chat -> what hides its secrets; it also knows what each sign stands for
        self.known = (0.0, 0, None)  # until when, the settings they come from, what they say

    @property
    def settings(self):
        return self.desk.bridge.settings

    def wanted(self) -> dict | None:
        """What is to be hidden from models; None when nothing is, or when it is all shown here."""
        values = self.settings.values
        if not values.get("secrets_covered", True) or not (self.desk.rows or values.get("secret_mask", "off") != "off"):
            return None
        until, state, told = self.known
        if time.monotonic() > until or state != self.state():
            told = self.desk.request_mask()
            told["keys"] = external_models.keys(values["external_agents"]).values()
            self.known = (time.monotonic() + FRESH, self.state(), told)
        return told

    def forget(self):
        """A secret has another value."""
        self.known = (0.0, 0, None)

    def state(self) -> int:
        """Another number when a step the page has may look different now."""
        values = self.settings.values
        return hash(repr([values.get(key) for key in ("secrets_covered", "secrets_mode", "secret_mask", "secret_mask_words", "own_secrets")]))

    def of(self, session):
        """(the chat's mask, whether it hides what looks like a key, whether it hides the user's own); None: nothing is covered."""
        told = self.wanted()
        if told is None:
            return None
        own = self.desk.bridge.lock_desk.own(session.get("options") or {})
        formats, names = (mode == "all" or mode == "cloud" and not own for mode in (told["mode"], told["names_mode"] if told["secrets"] else "off"))
        if not formats and not names:
            return None
        mask = self.masks.setdefault(session["id"], Mask())
        runtime = self.settings.directory / "runtime" / session["id"]
        salt = chat_salt(runtime) if runtime.is_dir() else session["id"].encode()  # that of its engine, once it had one
        key = self.settings.connection_key((session.get("options") or {}).get("connection"))
        mask.configure(told["mode"], told["words"], [key, *told["keys"]], salt, told["secrets"], told["names_mode"])
        return mask, formats, names

    # On the way to the page ---------------------------------------------------------------------------------------
    def part(self, session, text, start=0, size=None, path="") -> tuple[str, int]:
        """(a part of a text with signs in place of the secrets, where the part ends). One that the edge of a part cuts
        belongs to the part it begins in, so no half of it is ever shown."""
        with self.lock:
            seen = self.of(session)
            end = len(text) if size is None else min(len(text), start + size)
            if seen is None:
                return text[start:end], end
            mask, formats, names = seen
            low, high = max(0, start - AROUND), min(len(text), end + AROUND)
            marks = [(low + left, low + right, mark) for left, right, mark in mask.marks(text[low:high], path, formats, names)]
        for left, right, _mark in marks:
            start = right if left < start < right else start
            end = right if left < end < right else end
        parts, at = [], start
        for left, right, mark in marks:
            if at <= left and right <= end:
                parts += [text[at:left], mark]
                at = right
        return "".join([*parts, text[at:end]]), max(end, start)

    def block(self, session, block):
        """A step of the chat as the page gets it."""
        if block.get("type") != "tool" or self.wanted() is None:
            return block
        args = block.get("args") if isinstance(block.get("args"), dict) else {}
        path = str(args.get("path") or args.get("file_path") or "")
        shown = {**block, "args": self.words(session, args, path)}
        result, output = block.get("result"), block.get("output")
        if isinstance(result, str) and result:
            if output:  # the beginning of a long answer; the rest is in a file
                try:
                    from sim_gui.services.outputs import Outputs
                    whole = Outputs(self.settings.directory / "runtime" / session["id"]).path(output["id"]).read_text(encoding="utf-8")
                except (OSError, ValueError):
                    whole = result
                shown["result"], end = self.part(session, whole, 0, output["preview_chars"], path)
                shown["output"] = {**output, "preview_chars": end}
            else:
                shown["result"] = self.part(session, result, path=path)[0]
        return shown

    def words(self, session, value, path=""):
        """The texts in what a call was given."""
        if isinstance(value, str):
            return self.part(session, value, path=path)[0]
        if isinstance(value, list):
            return [self.words(session, item, path) for item in value]
        if isinstance(value, dict):
            return {key: self.words(session, item, path) for key, item in value.items()}
        return value

    def page(self, session, outputs, identifier, offset=0, limit=24000, path="") -> dict:
        """The next part of a long answer (services/outputs.py, read)."""
        found = outputs.read(identifier, offset, limit)
        if self.wanted() is None:
            return found
        whole = outputs.path(identifier).read_text(encoding="utf-8")
        text, end = self.part(session, whole, found["offset"], found["next_offset"] - found["offset"], path)
        return {**found, "text": text, "next_offset": end, "remaining_chars": len(whole) - end, "remaining_bytes": len(whole[end:].encode("utf-8"))}

    # A click on a sign ----------------------------------------------------------------------------------------------
    def value(self, session, mark) -> str:
        """What a sign stands for; "" when nobody knows any more."""
        with self.lock:
            seen = self.of(session)
            if seen is None:
                return ""
            mask = seen[0]
            own, found = named_secrets.PLACEHOLDER.fullmatch(mark), PLACEHOLDER.fullmatch(mark)
            look = (lambda: mask.value(own[1], own[2])) if own else (lambda: mask.known.get(found[1])) if found else (lambda: "")
            if look() is None:  # one that the model wrote: where it was read from is seen again
                for owner in [session, *(session.get("subagents") or {}).values()]:
                    for message in owner.get("messages") or []:
                        for block in message.get("blocks") or []:
                            self.block(session, block)
                            if look() is not None:
                                return look()
            return look() or ""
