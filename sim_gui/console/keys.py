"""The keys of a terminal by their names, from the signs it sends: "enter", "ctrl-g", "shift-tab", "alt-left"; "text" is what was typed,
"paste" what was put in from the clipboard, in one piece whatever lines it has.

One reader for every system: Windows sends the same signs once it is asked to (tty.py). A terminal is also asked to tell Enter from
Ctrl+Enter and Shift+Enter, which many can by now, each in one of three ways; for the others they are one key.
"""
from __future__ import annotations

import re
from typing import NamedTuple


class Key(NamedTuple):
    name: str
    text: str = ""


LETTERS = {"A": "up", "B": "down", "C": "right", "D": "left", "H": "home", "F": "end", "P": "f1", "Q": "f2", "R": "f3", "S": "f4", "Z": "shift-tab", "M": "enter", "E": "center"}
NUMBERS = {1: "home", 2: "insert", 3: "delete", 4: "end", 5: "pgup", 6: "pgdn", 7: "home", 8: "end", 11: "f1", 12: "f2", 13: "f3", 14: "f4", 15: "f5", 17: "f6",
           18: "f7", 19: "f8", 20: "f9", 21: "f10", 23: "f11", 24: "f12"}
SIGNS = {9: "tab", 13: "enter", 27: "esc", 127: "backspace", 8: "backspace", 32: "space"}
WINDOWS = {8: "backspace", 9: "tab", 13: "enter", 27: "esc", 33: "pgup", 34: "pgdn", 35: "end", 36: "home", 37: "left", 38: "up", 39: "right", 40: "down", 45: "insert",
           46: "delete", **{111 + number: f"f{number}" for number in range(1, 13)}}
SEQUENCE = re.compile(r"\x1b(?:\[([?<>=]?)([0-9;:]*)([ -/]*)([@-~])|O([ -~])|\]([^\x07\x1b]*)(?:\x07|\x1b\\))")
BEGUN = re.compile(r"\x1b(?:\[[?<>=]?[0-9;:]*[ -/]*|O|\][^\x07\x1b]*(?:\x1b)?)?")
PASTED = "\x1b[201~"
# The same key of a keyboard that writes Cyrillic letters: a command of one letter is pressed without a change of the layout.
CYRILLIC = dict(zip("йцукенгшщзфывапролдячсмитьі", "qwertyuiopasdfghjklzxcvbnms"))


def latin(letter: str) -> str:
    letter = letter.lower()
    return CYRILLIC.get(letter, letter)


def named(base: str, shift=False, alt=False, ctrl=False) -> str:
    return ("ctrl-" if ctrl else "") + ("alt-" if alt else "") + ("shift-" if shift else "") + base


class Keys:
    def __init__(self, erase: str = "\x7f", line_feed: str = "alt-enter"):
        """erase: the sign of the Backspace key; the other one of the two is Ctrl+Backspace. line_feed: what a bare line feed is: Ctrl+J,
        a new line, or Ctrl+Enter in a terminal of Windows."""
        self.erase, self.line_feed = erase, line_feed
        self.rest, self.pasted = "", None

    def feed(self, signs: str) -> list[Key]:
        signs, out, typed = self.rest + signs, [], ""
        self.rest, at = "", 0

        def key(name, text=""):
            nonlocal typed
            if typed:
                out.append(Key("text", typed))
                typed = ""
            if name:
                out.append(Key(name, text))
        while at < len(signs):
            if self.pasted is not None:
                end = signs.find(PASTED, at)
                if end < 0:
                    held = next((size for size in range(len(PASTED) - 1, 0, -1) if signs.endswith(PASTED[:size])), 0)
                    self.pasted += signs[at:len(signs) - held]
                    self.rest = signs[len(signs) - held:]
                    break
                text, self.pasted = self.pasted + signs[at:end], None
                at = end + len(PASTED)
                key("paste", self.plain(text))
                continue
            sign = signs[at]
            if sign != "\x1b":
                at += 1
                if sign >= " " and sign != "\x7f":
                    typed += sign
                else:
                    key(self.control(sign))
                continue
            found = SEQUENCE.match(signs, at)
            if found:
                at = found.end()
                private, numbers, between, kind, short, system = found.groups()
                if system is not None:
                    key("system", system)
                elif short:
                    key(LETTERS.get(short, ""))
                elif private or between:
                    key("answer", private + numbers + between + kind)
                elif kind == "~" and numbers == "200":
                    key("")
                    self.pasted = ""
                elif kind == "_":
                    for name, text in self.windows(numbers):
                        if name == "text":
                            typed += text
                        else:
                            key(name, text)
                else:
                    key(*self.sequence(numbers, kind))
                continue
            if BEGUN.fullmatch(signs, at):
                self.rest = signs[at:]  # its end is on the way, or it is the Esc key: flush() says so after a while
                break
            following = signs[at + 1]
            at += 2
            if following == "\x1b":
                key("esc")
                at -= 1
            elif following == "\r" or following == "\n":
                key("alt-enter")
            elif following == self.erase or following in "\x7f\x08":
                key("alt-backspace")
            elif following >= " ":
                key("alt-" + latin(following))
        key("")
        return out

    def flush(self) -> list[Key]:
        """Nothing came after an Esc for a while: it was the key."""
        rest, self.rest = self.rest, ""
        return [Key("esc")] if rest and self.pasted is None else []

    def control(self, sign):
        if sign == "\r":
            return "enter"
        if sign == "\n":
            return self.line_feed
        if sign == "\t":
            return "tab"
        if sign in "\x7f\x08":
            return "backspace" if sign == self.erase else "ctrl-backspace"
        if sign == "\0":
            return "ctrl-space"
        return "ctrl-" + chr(ord(sign) + (96 if ord(sign) < 27 else 64)).lower()

    @staticmethod
    def held(number) -> dict:
        bits = max(0, number - 1)
        return {"shift": bool(bits & 1), "alt": bool(bits & 2), "ctrl": bool(bits & 4)}

    def sequence(self, numbers, kind):
        values = [int(part.split(":")[0] or 0) for part in numbers.split(";")] if numbers else []
        first, second = (values + [0, 0])[:2]
        if kind in "IO" and not values:
            return ("focus" if kind == "I" else "blur",)
        if kind == "R" and len(values) == 2:  # the answer to the question where the cursor is; F3 with another key looks the same
            return "place", f"{first};{second}"
        if kind == "~" and first == 27 and len(values) > 2:  # xterm's way: 27, what is held, the sign
            first, second, kind = values[2], values[1], "u"
        if kind == "u":
            if ":" in numbers.split(";")[-1] and numbers.split(";")[-1].endswith(":3"):
                return ("",)  # a key let go
            held = self.held(second)
            if first in SIGNS and first != 32:
                return (named(SIGNS[first], **held),)
            sign = chr(first) if 32 <= first < 0x110000 else ""
            if held["ctrl"] or held["alt"]:
                return (named(latin(sign), alt=held["alt"], ctrl=held["ctrl"]),) if sign else ("",)
            return ("text", sign) if sign and not 0xE000 <= first < 0xF900 else ("",)
        base = NUMBERS.get(first, "") if kind == "~" else LETTERS.get(kind, "")
        return (base if base == "shift-tab" or not base else named(base, **self.held(second)),)

    def windows(self, numbers):
        """The way of Windows: the key, its place, its sign, whether it went down, what is held, how many times."""
        values = [int(part or 0) for part in numbers.split(";")]
        code, _place, sign, down, state, times = (values + [0, 0, 0, 0, 0, 1][len(values):])[:6]
        if not down and not (code == 18 and sign):  # let go; but a sign given by its number (Alt and digits) comes so
            return []
        ctrl, alt, shift = bool(state & 0x0C), bool(state & 0x03), bool(state & 0x10)
        if sign >= 32 and sign != 127 and (ctrl == alt or not ctrl and not alt):  # AltGr is both of them
            return [("text", chr(sign))] * max(1, times)
        if code in WINDOWS:
            return [(named(WINDOWS[code], shift, alt, ctrl), "")] * max(1, times)
        if ctrl and (65 <= code <= 90 or 0 < sign < 27):
            return [(named(chr(code if 65 <= code <= 90 else sign + 64).lower(), alt=alt, ctrl=True), "")]
        if alt and sign >= 32:
            return [("alt-" + latin(chr(sign)), "")]
        if ctrl and code in (32, 50):
            return [("ctrl-space", "")]
        return []

    @staticmethod
    def plain(text: str) -> str:
        """What was pasted; Windows gives a line's end in it as a key."""
        def sign(found):
            values = [int(part or 0) for part in found[1].split(";")]
            return chr(values[2]) if len(values) > 3 and values[3] and values[2] else ""
        text = re.sub(r"\x1b\[([0-9;]*)_", sign, text)
        return text.replace("\r\n", "\n").replace("\r", "\n")
