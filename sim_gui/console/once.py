"""What a command asks the app for and prints, with nobody at a terminal to talk to: the answers are waited for one by one."""
from __future__ import annotations

import sys
import time

from .chats import Chats
from .link import Link, NoApp, Refused, reach
from .words import Words
from sim_gui.version import VERSION


class Once:
    """In place of a talk (talk.py) for a list that is only printed: what it asks for is answered at once."""
    asking, chats = None, None

    def __init__(self, line, words: Words, folder: str):
        self.link, self.words, self.folder, self.clock = Link(line), words, folder, time.time
        begun = self.link.wait("bootstrap", incremental=True)
        self.settings, self.version = begun["settings"], begun.get("version")
        words.follow(self.settings)
        self.chats = Chats(begun["sessions"])

    def makes_room(self) -> bool:
        """Whether an app of another version goes, for one of this version to come in its place (Bridge.step_aside)."""
        if self.version in (None, VERSION):
            return False
        try:
            return self.link.wait("step_aside", seconds=10) is True
        except (Refused, TimeoutError, ConnectionError):
            return False

    def ask(self, method: str, then=None, **args) -> None:
        try:
            result, refused = self.link.wait(method, **args), None
        except Refused as error:
            result, refused = None, error
        if then is not None:
            then(result, refused)


def asked(data, words: Words, folder: str, act, report=None) -> int:
    """act(once) prints what was wanted; the exit code. An app that does not come is told of as in a conversation. report(): where a check says
    so (check.py)."""
    try:
        once = Once(reach(data), words, folder)
        if once.makes_room():
            once.link.close()
            once = Once(reach(data), words, folder)
    except NoApp as error:
        from .talk import no_app
        if report is not None:
            from .check import app_is_not_there
            app_is_not_there(report(), no_app(words, error, "check"))
            return 1
        for line in no_app(words, error, "chats"):
            print("".join(text for text, _style in line), file=sys.stderr)
        return 1
    try:
        return act(once) or 0
    except (ConnectionError, TimeoutError):
        print(words("consoleLost"), file=sys.stderr)
        return 1
    finally:
        once.link.close()


def chats(data, words: Words, folder: str, query: str) -> int:
    from .chat_list import ChatList

    def act(once):
        lines = ChatList(once, query).table()
        print("\n".join(lines) if lines else words("settingsSearchNothing" if query else "consoleNoChatsYet"), file=sys.stdout if lines else sys.stderr)
    return asked(data, words, folder, act)
