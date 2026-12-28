"""workroom: Workroom Agent in a terminal. The first word after the name says what is wanted; anything else is a message.

    workroom                    a new chat in this folder
    workroom "fix the tests"    ... and its first message
    workroom run "..."          one task for a script: the answer goes to stdout, and the exit code says how it ended
    workroom continue           the last chat of this folder
    workroom chats [words]      all of them, or those with these words
    workroom check              what is well and what is not: the model, its key, this folder, the network
    workroom serve              no screen: the page for a browser at the other end of an SSH line, webhooks, the schedule
"""
from __future__ import annotations

import os
from pathlib import Path
import queue
import sys

from . import place
from .words import Words, of_the_system

# The commands, and the options each of them takes: with a value (True), or by themselves.
COMMANDS = {"run": {"--allow": True, "--timeout": True, "--json": False}, "continue": {}, "chats": {}, "check": {}, "serve": {}, "help": {}}
EVERYWHERE = {"--data-dir": True, "--plain": False, "-h": False, "--help": False, "-V": False, "--version": False}
MISUSED = 64  # the exit code of a command that was typed wrong: 1, 2 and 3 say how a task has ended


class Wrong(Exception):
    """What was typed means nothing: (a key of the locales, its values)."""


def read(arguments: list[str]) -> dict:
    """What is asked for: {"command", "words", "data", "allow", "timeout", "json"}."""
    out, rest, plain = {"command": "", "words": [], "data": None, "allow": [], "timeout": "", "json": False, "plain": False}, list(arguments), False
    while rest:
        one = rest.pop(0)
        name, given, value = one.partition("=")
        if plain or not one.startswith("-") or one == "-":
            if not out["command"] and not out["words"] and one in COMMANDS and not plain:
                out["command"] = one
            else:
                out["words"].append(one)
            continue
        if one == "--":
            plain = True
            continue
        takes = {**EVERYWHERE, **COMMANDS.get(out["command"], {})}
        if name not in takes:
            raise Wrong("consoleNoSuch", {"name": name, "command": meant(name)})
        if takes[name] and not given:
            if not rest:
                raise Wrong("consoleNoValue", {"name": name})
            value = rest.pop(0)
        elif given and not takes[name]:
            raise Wrong("consoleNoSuch", {"name": one, "command": meant(name)})
        if name == "--data-dir":
            out["data"] = value
        elif name == "--allow":
            out["allow"].append(value)
        elif name == "--timeout":
            out["timeout"] = value
        elif name in ("--json", "--plain"):
            out[name.lstrip("-")] = True
        elif name in ("-h", "--help"):
            out["words"], out["command"] = [out["command"]] if out["command"] else [], "help"
            return out
        else:
            out["command"] = "version"
    return out


def meant(name: str) -> str:
    """What was probably wanted: --continue is a word here, and --allow belongs to run."""
    bare = name.lstrip("-")
    if bare in COMMANDS:
        return f"workroom {bare}"
    return next((f'workroom {command} "..." {name}' for command, options in COMMANDS.items() if name in options), "workroom help")


def main(arguments: list[str] | None = None) -> int:
    """The program; what breaks in it is told in words, for the chats and the agent are the app's and go on."""
    try:
        return begin(arguments)
    except KeyboardInterrupt:
        return 130
    except Exception:
        import traceback
        log = Path(os.environ.get(place.VARIABLE) or Path.home()) / "workroom-error.log"
        try:
            folder = place.data_folder()
            folder.mkdir(parents=True, exist_ok=True)
            log, language = folder / "terminal-error.log", place.language_of(folder)
        except (OSError, RuntimeError):
            language = ""
        words = Words()
        words.speak(language or of_the_system())
        try:
            log.write_text(traceback.format_exc(), encoding="utf-8")
        except OSError:
            traceback.print_exc()
        print("\n" + words("consoleBroke", command="workroom continue"), words("consoleBrokeWhere", path=log), sep="\n", file=sys.stderr)
        return 1


def begin(arguments: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    words, arguments = Words(), sys.argv[1:] if arguments is None else arguments
    words.speak(of_the_system())
    try:
        given = next((after for one, after in zip(arguments, arguments[1:]) if one == "--data-dir"), None)
        words.speak(place.language_of(place.data_folder(given)))  # what is typed wrong is told in the app's language too
        asked = read(arguments)
        data = place.data_folder(asked["data"])
        if asked["timeout"]:
            from .run import seconds_of
            if not seconds_of(asked["timeout"]):
                raise Wrong("runBadTime", {"value": asked["timeout"]})
    except Wrong as error:
        print(words(error.args[0], **error.args[1]), file=sys.stderr)
        return MISUSED
    if asked["command"] == "version":
        from sim_gui.version import VERSION
        print(f"Workroom Agent {VERSION}")
        return 0
    if asked["command"] == "help":
        from .help import told
        print(told(words, asked["words"][0] if asked["words"] else "", os.get_terminal_size(sys.stdout.fileno()).columns if sys.stdout.isatty() else 0))
        return 0
    from . import piped, tty
    inbox, folder = queue.SimpleQueue(), Path(os.path.realpath(os.getcwd()))
    if asked["command"] == "check":
        from .check import run as check
        return check(data, words, str(folder), place.branch_of(folder))
    if asked["command"] == "serve":
        from .serve import run as serve
        return serve(inbox, words, data)
    text, given = " ".join(asked["words"]), piped.kind()
    about = {"branch": place.branch_of(folder)}
    if asked["command"] == "run":
        from .paper import Nobody
        from .run import Run, seconds_of
        person = tty.person(given)
        terminal = tty.Terminal(inbox) if person else Nobody(inbox)
        tty.signals(inbox)
        return Run(terminal, words, str(folder), data, text, person=person, allow=asked["allow"], seconds=seconds_of(asked["timeout"]) if asked["timeout"] else 0, as_json=asked["json"], piped=given, **about).run()
    if asked["command"] == "chats" and not tty.there():
        from . import once
        return once.chats(data, words, str(folder), text)
    if not tty.there():
        print(words("consoleNoTerminal", command='workroom run "..."'), file=sys.stderr)
        return MISUSED
    if asked["command"] == "chats":
        from .chat_list import ChatList
        query, text = text, ""
        about["listing"] = lambda talk: ChatList(talk, query, alone=True)
    if (asked["plain"] or os.environ.get("TERM") == "dumb") and not given:
        from . import plain
        talk, terminal = plain.Plain, plain.Terminal(inbox)
    else:
        from .talk import Talk as talk
        terminal = tty.Terminal(inbox)
    tty.signals(inbox)
    return talk(terminal, words, str(folder), data, chat="last" if asked["command"] == "continue" else "", text=text, piped=given, **about).run()


if __name__ == "__main__":
    sys.exit(main())
