"""workroom check: what is well and what is not, with the app, its model, the key, this folder, the network and the command itself. Each line says
what was found; one that is wrong says why, and what to do about it.
"""
from __future__ import annotations

import os
import re
import sys

from .link import Refused
from .screen import Look, colours
from .text import At, at_home, clean, one_line, width, wrap

SIGNS = {"good": ("✓", "g"), "care": ("!", "y"), "bad": ("✗", "r"), "none": ("·", "d")}
TITLES = ("checkupApp", "checkupModel", "checkupKey", "checkupFolder", "checkupNetwork", "checkupCommand")


class Report:
    """The lines as they come: each is printed once what it says is known."""
    def __init__(self, words, out=None, tty: bool | None = None, environment=os.environ):
        self.words, self.out, self.bad = words, out or sys.stdout, 0
        self.tty = self.out.isatty() if tty is None else tty
        self.look = Look(colours(environment) if self.tty else 0)
        self.room = min(os.get_terminal_size(self.out.fileno()).columns, 110) if tty is None and self.tty else 100 if self.tty else 10_000  # in a file no line is broken
        self.lead = max(width(words(title)) for title in TITLES) + 5
        self.waits = ""

    def wait(self, title: str, words: str) -> None:
        """What is being found out just now, where a line can be written over."""
        if self.tty and self.look.depth:
            self.waits = f"· {self.words(title)}"
            self.out.write(self.waits + " " * max(1, self.lead - width(self.waits)) + words)
            self.out.flush()

    def say(self, state: str, title: str, *lines: tuple) -> None:
        """lines: (words, style), each on a line of its own."""
        self.bad += state == "bad"
        if self.waits:
            self.out.write("\r\x1b[2K")
            self.waits = ""
        sign, first = SIGNS[state], True
        for words, style in lines:
            head = [sign, (" " + self.words(title), "b" if state in ("care", "bad") else ""), At(self.lead)] if first else [At(self.lead)]
            for line in wrap([(clean(words).replace("\n", " "), style)], self.room, head, [At(self.lead)]):
                self.out.write((self.look.paint(line, self.room) if self.tty and self.look.depth else plain(line)) + "\n")
            first = False
        self.out.flush()


def plain(line) -> str:
    out = ""
    for piece in line:
        out += " " * max(0, piece.column - width(out)) if isinstance(piece, At) else piece[0]
    return out.rstrip()


def server_of(url: str) -> str:
    return re.sub(r"^https?://([^/@]*@)?|/v1/?$|/$", "", str(url or ""))


def all_of_it(once, report: Report, folder: str, branch: str, version: str) -> int:
    from .talk import command
    t = once.words
    if once.version and once.version != version:
        report.say("care", "checkupApp", (t("checkupTwoVersions", app=once.version, command=version), ""), (t("checkupTwoVersionsDo"), "d"))
    else:
        report.say("good", "checkupApp", (t("checkupAppRuns", version=once.version or version), ""))
    model(once, report)
    place = at_home(folder) + (", " + t("consoleBranch", branch=one_line(branch)) if branch else "")
    if os.access(folder, os.W_OK):
        report.say("good", "checkupFolder", (place, ""))
    else:
        report.say("bad", "checkupFolder", (place, ""), (t("checkupFolderClosed"), "d"))
    network(once, report)
    the_command(once, report)
    if report.bad:
        report.out.write("\n" + t("checkupAgain", command=command("check")) + "\n")
    return int(bool(report.bad))


def model(once, report: Report) -> None:
    t = once.words
    report.wait("checkupModel", t("checkupAsking"))
    try:
        found = once.link.wait("model_check", seconds=120)
    except (Refused, TimeoutError) as error:
        report.say("bad", "checkupModel", (t("consoleOffline"), ""), (str(error), "d"), (t("checkupDo_model"), ""))
        return
    said = ", ".join(filter(None, [one_line(re.split(r"[\\/]", found.get("model") or "")[-1]) or t("checkupNoName"), server_of(found["host"])]))
    if found.get("busy"):
        report.say("good", "checkupModel", (said, ""), (t("checkupBusy"), "d"))
        return
    if not found["ok"]:
        why, detail = found["why"], one_line(found.get("detail"), 300)
        report.say("bad", "checkupModel", (t(why) if why == "consoleNoModel" else f"{t(why)}: {said}", ""), *([(detail, "d")] if detail else []), (t(f"checkupDo_{why}") if t.has(f"checkupDo_{why}") else t("checkupDo_model"), ""))
        if why == "modelKeyRefused":
            report.say("bad", "checkupKey", (t("checkupKeyRefused" if found.get("saved_key") else "checkupKeyNone"), ""))
        return
    report.say("good", "checkupModel", (said, ""), (facts(t, found), "d"))
    if found.get("saved_key"):
        report.say("good", "checkupKey", (t("checkupKeyFits"), ""))
    else:
        report.say("good", "checkupKey", (t("checkupKeyNotNeeded"), ""))


def facts(t, found: dict) -> str:
    """"ответила за 0,8 с, контекст 128 000, видит картинки"."""
    return ", ".join(filter(None, [t("checkupAnswered", time=t.took(max(0.1, found["seconds"]))), t("checkupContext", tokens=t.number(found["context"])) if found.get("context") else "",
                                   t("checkupSees") if found.get("sees") else t("checkupBlind") if found.get("sees") is False else ""]))


def network(once, report: Report) -> None:
    """Whether GitHub is reached, which is what the app itself asks of the network: for newer versions. Not where that was switched off."""
    t = once.words
    if not once.settings.get("update_check", True):
        return report.say("none", "checkupNetwork", (t("checkupNotAsked"), ""))
    report.wait("checkupNetwork", t("checkupAskingGitHub"))
    try:
        found = once.link.wait("update_check", seconds=30)
    except (Refused, TimeoutError) as error:
        report.say("care", "checkupNetwork", (t("checkupNoGitHub"), ""), (one_line(str(error), 200), "d"), (t("checkupNoGitHubSo"), "d"))
        return
    if found.get("available"):
        report.say("good", "checkupNetwork", (t("checkupNewer", version=found["version"]), ""), (str(found.get("command") or found.get("page") or ""), "d"))
    else:
        report.say("good", "checkupNetwork", (t("checkupNewest"), ""))


def the_command(once, report: Report) -> None:
    """Whether a terminal finds workroom, and finds this one."""
    t = once.words
    try:
        from sim_gui.services import terminal_command
        now = terminal_command.state()
    except (ImportError, OSError, ValueError):
        return
    if now.get("other"):
        report.say("care", "checkupCommand", (t("checkupCommandOther", path=at_home(now["other"])), ""))
    elif now.get("line"):
        report.say("care", "checkupCommand", (t("checkupCommandLine"), ""), (now["line"], ""))
    elif now.get("on"):
        report.say("good", "checkupCommand", (t("checkupCommandOn"), ""))
    elif now.get("can"):
        report.say("care", "checkupCommand", (t("checkupCommandOff"), ""))


def run(data, words, folder: str, branch: str) -> int:
    from sim_gui.version import VERSION

    from .once import asked
    return asked(data, words, folder, lambda once: all_of_it(once, Report(words), folder, branch, VERSION), lambda: Report(words))


def app_is_not_there(report: Report, lines: list) -> None:
    """The app did not come: the same words as in a conversation, as the first line of the report."""
    said = ["".join(text for text, _style in line).strip().removeprefix("✗ ") for line in lines]
    report.say("bad", "checkupApp", *[(words, "" if number in (0, len(said) - 1) else "d") for number, words in enumerate(said) if words])

