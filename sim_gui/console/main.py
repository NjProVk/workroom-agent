"""workroom: Workroom Agent in a terminal. The first words after the name say what is wanted; anything else is a message.

    workroom                    a new chat in this folder
    workroom "fix the tests"    ... and its first message
    workroom continue           the last chat of this folder
"""
from __future__ import annotations

import os
from pathlib import Path
import queue
import sys

from . import place
from .words import Words, of_the_system

COMMANDS = ("continue",)


class Wrong(Exception):
    """The words after the name mean nothing: (a key of the locales, its values)."""


def read(arguments: list[str]) -> dict:
    """What is asked for: {"command", "words", "data", "folder", ...}."""
    out, rest, plain = {"command": "", "words": [], "data": None}, list(arguments), False
    while rest:
        one = rest.pop(0)
        name, given, value = one.partition("=")
        if plain or not one.startswith("-") or one == "-":
            if not out["command"] and not out["words"] and one in COMMANDS and not plain:
                out["command"] = one
            else:
                out["words"].append(one)
        elif one == "--":
            plain = True
        elif name == "--data-dir":
            if not given and not rest:
                raise Wrong("consoleNoValue", {"name": name})
            out["data"] = value if given else rest.pop(0)
        elif one in ("-h", "--help"):
            out["command"] = "help"
        elif one in ("-V", "--version"):
            out["command"] = "version"
        else:
            raise Wrong("consoleNoSuch", {"name": one})
    return out


def main(arguments: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    words = Words(of_the_system())
    try:
        asked = read(sys.argv[1:] if arguments is None else arguments)
        data = place.data_folder(asked["data"])
        words.language = place.language_of(data) or words.language
    except Wrong as error:
        print(words(error.args[0], **error.args[1]), file=sys.stderr)
        return 2
    if asked["command"] == "version":
        from sim_gui.version import VERSION
        print(f"Workroom Agent {VERSION}")
        return 0
    from . import tty
    from .talk import Talk
    inbox = queue.SimpleQueue()
    terminal = tty.Terminal(inbox)
    tty.signals(inbox)
    folder = Path(os.path.realpath(os.getcwd()))
    return Talk(terminal, words, str(folder), data, chat="last" if asked["command"] == "continue" else "", text=" ".join(asked["words"]), branch=place.branch_of(folder)).run()


if __name__ == "__main__":
    sys.exit(main())
