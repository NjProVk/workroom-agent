"""workroom serve: the app on a computer without a screen, for as long as this runs. Its page is seen in a browser at the other end of an SSH line,
by a code that lets one in once (sim_gui/served_page.py); webhooks, the schedule and the notifications work as they do in the window.
"""
from __future__ import annotations

from datetime import datetime
import getpass
import os
import queue
import re
import socket
import sys
import time

from .keys import Keys, latin
from .link import Link, Refused, reach_beside
from .paper import Nobody, Paper
from .screen import Look, Screen, colours
from .surroundings import of_this_terminal
from .text import At, cut, width, wrap
from .words import Words
from sim_gui.services import container
from sim_gui.version import VERSION

WAIT = 60  # seconds between two looks at what has no news of its own: the next task, a webhook


def way_here(environment=os.environ) -> tuple[str, str]:
    """(who@where, the port when it is another than usual), as the user's own ssh has reached this computer; else by its name."""
    try:
        user = getpass.getuser()
    except (OSError, KeyError, ImportError):
        user = "user"
    parts = (environment.get("SSH_CONNECTION") or "").split()
    where, port = (parts[2], parts[3]) if len(parts) == 4 else (socket.gethostname(), "22")
    return f"{user}@{f'[{where}]' if ':' in where else where}", "" if port == "22" else port


class Serve:
    def __init__(self, terminal, words: Words, data, person: bool, folder: str = "", clock=time.time, environment=os.environ):
        """person: somebody sits before it, and what changes can be drawn over; else it is told once, for the journal of a service."""
        self.terminal, self.words, self.data, self.person, self.clock, self.environment = terminal, words, data, person, clock, environment
        self.folder = folder  # where the page's new chats begin
        self.inbox = terminal.inbox
        self.look = Look(colours(environment) if person else 0)
        self.screen = Screen(terminal.write, terminal.size, self.look) if person else Paper(lambda text: (sys.stdout.write(text), sys.stdout.flush()))
        self.keys = Keys(terminal.erase)
        self.link: Link | None = None     # the line to the app, once it is found or has started
        self.state, self.over, self.code, self.said = None, False, 0, False
        self.told = False                 # it has said itself why it ends
        self.moved = False                # the app goes, and another one comes in its place
        self.theirs, self.stays = "", False  # the other version of the app that was found, and whether it goes on
        self.asked = 0.0

    def run(self) -> int:
        self.terminal.enter()
        try:
            self.reach()
            self.draw()
            while not self.over:
                self.heard(*self.take())
                if not self.over:
                    self.draw()
            self.end()
        finally:
            self.terminal.leave()
        return self.code

    def reach(self) -> None:
        self.link, self.state, self.said = None, None, False
        reach_beside(self.data, self.inbox)

    def reached(self, line) -> None:
        self.link = Link(line, self.inbox)
        try:
            begun = self.link.wait("bootstrap", incremental=True)
            self.words.follow(begun["settings"])
            if self.makes_room(begun.get("version")):
                return
            self.link.wait("terminal", values=of_this_terminal(self.environment))
            self.state = self.link.wait("serve_page", action="open", folder=self.folder)
            self.asked = self.clock()
        except ConnectionError:
            pass  # that it is gone is heard next
        except (Refused, TimeoutError) as error:
            self.finish([*self.note(200), [("✗ ", "r"), (self.words("serveNoPage"), "")], [("  " + str(error), "d")]], 1)

    def makes_room(self, theirs) -> bool:
        """Whether an app of another version goes, for one of this version to come in its place (Bridge.step_aside). One that stays is told of."""
        if theirs in (None, VERSION) or self.theirs:
            return False
        self.theirs = theirs
        try:
            if self.link.wait("step_aside", seconds=10) is True:
                return True
        except (Refused, TimeoutError):
            pass
        self.stays = True
        return False

    def note(self, room: int) -> list:
        from .talk import two_versions
        return two_versions(self.words, self.theirs, room) if self.stays else []

    def take(self) -> tuple:
        if self.state is None:
            return self.inbox.get()
        until = self.asked + WAIT
        try:
            return self.inbox.get(timeout=max(0.05, until - self.clock()))
        except queue.Empty:
            return "look", None

    def heard(self, kind: str, value) -> None:
        if kind == "keys":
            for key in self.keys.feed(value[0] if isinstance(value, tuple) else value):
                if key.name in ("ctrl-c", "ctrl-d") or key.name == "text" and latin(key.text) == "q":
                    self.over = True
        elif kind == "reached":
            self.reached(value)
        elif kind == "unreachable":
            from .talk import no_app
            self.finish(no_app(self.words, value, "serve"), 1)
        elif kind == "answer":
            self.link.answered(value)
        elif kind == "news":
            if value.get("type") == "app_gone" and value.get("payload") == "update":
                self.finish([[("· ", "d"), (self.words("consoleUpdating", command="workroom serve"), "")]], 0)
            elif value.get("type") == "app_gone":
                self.moved = value.get("payload") == "moved"
            elif value.get("type") in ("served", "settings", "webhooks"):
                if value["type"] == "settings":
                    self.words.follow(value["payload"])
                self.ask()
        elif kind == "look":
            self.ask()
        elif kind == "gone" and self.moved:  # another one takes its place: that of somebody who has opened the app at this computer, or a newer one
            self.moved = False
            self.reach()
        elif kind == "gone":
            self.finish([[("✗ ", "r"), (self.words("serveAppGone"), "")]], 1)
        elif kind in ("end", "hangup"):
            self.over = True

    def ask(self) -> None:
        self.asked = self.clock()
        if self.state is None:
            return

        def came(result, refused):
            if not refused and result.get("page"):
                self.state = result
        self.link.ask("serve_page", came, action="state")

    def finish(self, lines: list, code: int) -> None:
        self.over = self.told = True
        self.code = code
        if self.person:
            self.screen.close()
        for line in lines:
            (sys.stderr if code else sys.stdout).write((self.look.paint(line, 200) if self.person else "".join(words for words, _style in line)) + "\n")

    def end(self) -> None:
        if self.link is not None:
            self.link.close()  # the page goes with it (Bridge.leave)
        if self.told:
            return
        if self.person:
            self.screen.close()
        if self.state is not None:
            self.terminal.write(self.words("serveStopped") + ("\r\n" if self.person else "\n"))

    # On the screen ----------------------------------------------------------------------------------------------------------------
    def draw(self) -> None:
        if self.person:
            if self.screen.resized():
                self.screen.settle(None)
            self.screen.draw(self.lines(min(self.screen.columns, 110)) if self.state else [[("· ", "d"), (self.words("consoleStarting"), "")]])
            return
        if self.state is not None and not self.said:  # the codes that come after this one are not written there: nobody may read it for days
            self.said = True
            self.screen.print(self.lines)

    def rows(self) -> list[tuple]:
        """[(what it is, the address or what is known, its style, what is beside it)]."""
        t, state = self.words, self.state
        page, hooks, soon = state["page"], state["webhooks"], state["schedule"]
        inside = ", " + t("serveInside", count=page["visitors"]) if page["visitors"] else ""
        rows = [(t("servePage"), page["url"], "g", t("serveOnce") + inside)]
        if hooks["on"]:
            rows.append((t("webhooks"), hooks["url"], "", t("serveHooks", count=hooks["count"])))
        else:
            rows.append((t("webhooks"), hooks["error"] or t("settingOff"), "r" if hooks["error"] else "d", "" if hooks["error"] else t("serveHooksHow")))
        if soon["on"] and soon["next"]:
            rows.append((t("schedules"), self.when(soon["next"]), "", f"«{soon['name']}»" if t.language in ("ru", "uk", "fr") else f"“{soon['name']}”"))
        else:
            rows.append((t("schedules"), t("serveNoTasks") if soon["on"] else t("settingOff"), "d", ""))
        if state.get("phone"):
            rows.append((t("mobileTitle"), state["phone"], "", ""))
        if state.get("channels"):
            rows.append((t("notifications"), ", ".join(state["channels"]), "", ""))
        return rows

    def when(self, moment: str) -> str:
        then = datetime.fromisoformat(moment)
        days, t, time = (then.date() - datetime.now().date()).days, self.words, f"{then:%H:%M}"
        if not days:
            return t("serveNext", time=time)
        return t("serveNextDay", day=t("consoleTomorrow") if days == 1 else t("consoleDay", day=then.day, month=t("consoleMonths").split()[then.month - 1]), time=time)

    def typed_beside(self) -> str:
        """What shows the same in a terminal of this computer: that of a container is outside of it."""
        name = socket.gethostname()  # Docker gives a container its own number for a name, unless it is asked for another
        return f"docker exec -it {name if re.fullmatch('[0-9a-f]{12}', name) else 'CONTAINER'} workroom serve" if self.environment.get("WORKROOM_CONTAINER") else "workroom serve"

    def lines(self, room: int) -> list:
        t, rows, port = self.words, self.rows(), self.state["page"]["port"]
        lead = max(width(name) for name, *_ in rows) + 5
        middle = lead + max(width(about) for _name, about, *_ in rows) + 5
        minutes = max(1, round((self.state["page"]["until"] - self.clock()) / 60))
        runs = t("serveRuns") if self.person else t("serveJournal", minutes=minutes, command=self.typed_beside())
        out = [[], *([*self.note(room), []] if self.stays else []), [("  " + runs, "")], []]
        for name, about, style, beside in rows:
            line = [("  " + name, "d"), At(lead), (about, style)]
            if beside and middle + width(beside) <= room:
                line += [At(middle), (beside, "d")]
            out.append(line)
            if beside and middle + width(beside) > room:
                out.append([("", ""), At(lead), (cut(beside, room - lead), "d")])
        who, other = way_here(self.environment)
        opened = [one for one in (self.state["webhooks"]["url"] if self.state["webhooks"].get("open") else "", self.state.get("phone") or "") if one]
        if self.environment.get("WORKROOM_CONTAINER"):  # nobody comes into it by SSH, and what its ports are opened to is not known in there
            opened, said = [], t("serveStaysInside", option=f"-e {container.PUBLISHED}=1")
            if self.state["page"].get("open"):
                said = t("serveByPorts", alone=f"-p 127.0.0.1:{port}:{port}", all=f"-p {port}:{port}")
        else:
            out += [[], [("  " + t("serveFromAfar"), "b")], [("    " + f"ssh -L {port}:127.0.0.1:{port} {f'-p {other} ' if other else ''}{who}", "")], [("    " + t("serveThenOpen"), "")]]
            said = t("serveOpened", list=", ".join(opened)) if opened else t("serveClosed")
        return [*out, [], *wrap([(said, "y" if opened else "d")], room, [("  ", "")], [("  ", "")]), []]


def run(inbox, words: Words, data, folder: str) -> int:
    from . import tty
    person = tty.there() and os.environ.get("TERM") != "dumb"
    terminal = tty.Terminal(inbox) if person else Nobody(inbox)
    tty.signals(inbox)
    return Serve(terminal, words, data, person, folder).run()
