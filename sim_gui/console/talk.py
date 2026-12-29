"""One conversation in a terminal. Everything that happens comes through one box, the keys, the app's news and answers, the window's size; it
is taken in the order it came, and the screen is drawn once for all of it.

The conversation itself is printed and left to the terminal (story.py). Under it stands what changes: the end of the answer that is being
written, the tasks, what the agent does, the message field and the keys that work now; or a question in place of the field (asking.py); or,
on the other screen, a list or the whole conversation (reader.py).
"""
from __future__ import annotations

import os
import queue
import re
import time

import base64

from . import tty
from .asking import TOO_SOON, Asking, Hand, Pick, of_server, rule
from .chats import Chats
from .commands import Menu, slash
from .field import Field
from .keys import Key, Keys
from .link import Link, NoApp, Refused, reach_beside
from .piped import Piped
from .reader import Reader
from .screen import Look, Screen, colours
from .steps import DELEGATES, of_block
from .story import AGAIN as AGAIN_KEY, TRIES, WIDEST, Story
from .surroundings import of_this_terminal
from .text import cut, cut_line, one_line, row, wide, width, wrap
from sim_gui.version import VERSION

from .words import Words, untouched

SPINNER = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"
FRAME, TURN = 1 / 30, 0.12  # seconds between two drawings of what the app tells; and between two turns of the spinner
ESC = 0.06      # after so many seconds without a sign an Esc was the key, and not the beginning of another one
AGAIN = 3.0     # seconds the second Ctrl+C is waited for
SILENT = 15     # seconds without a word from the model that are worth telling
TOLD = 8.0      # seconds a word of the app's stands over the field
STILL, UNTOLD = 0.06, 0.5  # seconds a window keeps its size, before it is drawn for it; and those the terminal has to say where its cursor is
RIGHTS = ("default", "acceptEdits", "plan", "bypassPermissions")
RIGHTS_WORDS = {"default": "rightsAsk", "acceptEdits": "rightsEdits", "plan": "rightsPlan", "bypassPermissions": "rightsAll"}
WAITS = {"preparing": "waitPreparing", "sending": "waitSending", "sent": "waitSent", "heard": "waitHeard"}
AT_WORK = {"running", "starting", "waiting"}
PIPED = "input.txt"  # what is led in, as the agent and the chat have it


class Talk:
    steers = True  # there is a message field, and what is written in it while the agent works goes to the agent
    draws = True   # what is on the screen can be drawn over

    def __init__(self, terminal, words: Words, folder: str, data, chat: str = "", text: str = "", piped: str = "", branch: str = "", listing=None, clock=time.time, environment=os.environ):
        """data: the data folder of the app. chat: the one to open ("": a new one; "last": the last one of this folder). text: a message to
        begin with. piped: what kind of an input is led in (piped.kind): it goes with the first message. listing(talk): a list to begin with."""
        self.terminal, self.words, self.folder, self.data, self.branch, self.clock, self.environment = terminal, words, folder, data, branch, clock, environment
        self.inbox = terminal.inbox
        words.environment = environment
        self.look = Look(colours(environment))
        self.screen = Screen(terminal.write, terminal.size, self.look, reflows=not (environment.get("STY") or environment.get("XTERM_VERSION") or environment.get("TERM") == "linux"))
        self.keys = Keys(terminal.erase, "ctrl-enter" if terminal.whole_keys else "alt-enter")
        self.link: Link | None = None     # the line to the app, once it is found or has started
        self.known = False                # whether the app has told of its chats and settings
        self.compared = False             # its version with this one's
        self.lost = self.moved = False    # its line is gone; and it goes on in another process
        self.chats, self.settings, self.defaults, self.drafts = Chats(), {}, {}, {}
        self.wanted, self.first, self.listing = chat, text, listing
        self.story, self.field = self.new_story(folder), Field()
        self.asking: Asking | None = None  # the agent's question
        self.pick: Pick | None = None      # the console's own
        self.page = None                   # what stands on the other screen
        self.reason = False                # the user chose to refuse with a reason, and is asked for it next
        self.rights, self.model, self.own = "", "", None
        self.connection, self.chosen = "", ""   # for a chat that has not begun: the saved connection and the model the user picked
        self.files = []                    # what goes with the next message: [{"name", "data"}]
        self.menu = Menu(self)             # the commands, while one is being typed
        self.told = None                   # (style, words, until): what the app has to say, over the field
        self.busy, self.busy_since = "", 0.0  # what is waited for besides the agent
        self.leaving = 0.0                 # when Ctrl+C was pressed, and may be followed by another
        self.hand, self.begun, self.drawn, self.warm = Hand(), None, 0.0, ""
        self.struck = 0.0                  # when the key was read that is being taken up now
        self.seen_size, self.seen_at = None, 0.0  # how much the answer has written, and since when
        self.sent = ""                     # the last message, for when it comes back
        self.piped, self.input = piped, None if piped else b""  # what is led in; None: it is on its way
        self.came_from = ""                # the chat Ctrl+G was pressed in, to go to one that waits
        self.sought = ""                   # the message a chat is being opened for
        self.titled = ""
        self.over, self.code, self.last_words, self.here = False, 0, [], True
        self.sized, self.asked_place, self.place = 0.0, 0.0, None  # when the window got another size, when the terminal was asked for its cursor, what it said

    # The loop -------------------------------------------------------------------------------------------------------------------
    def run(self) -> int:
        self.terminal.enter()
        try:
            self.begin()
            while not self.over:
                for kind, value in self.take():
                    self.heard(kind, value)
                    if self.over:
                        break
                else:
                    self.draw()
            self.end()
        finally:
            self.terminal.leave()
        return self.code

    def begin(self) -> None:
        if self.piped:
            Piped(self.inbox)
        if not self.wanted and self.listing is None:
            self.head()
        self.reach()
        self.draw()

    def end(self) -> None:
        self.screen.close()
        self.farewell()
        if self.link is not None:
            self.link.close()

    def farewell(self) -> None:
        for line in self.last_words:  # one that is longer than the window goes over by itself, and can be copied whole
            self.terminal.write(self.look.paint(line, self.screen.columns) + "\r\n")

    def take(self) -> list:
        """All that has come; waits for the first of it, and a moment more when it is only the app that speaks."""
        out, until = [], self.next_at()
        try:
            out.append(self.inbox.get(timeout=None if until is None else max(0.0, until - self.clock())))
        except queue.Empty:
            pass
        if out and out[0][0] != "keys" and (more := self.drawn + FRAME - self.clock()) > 0:
            time.sleep(min(more, FRAME))
        while len(out) < 2000:
            try:
                out.append(self.inbox.get_nowait())
            except queue.Empty:
                break
        return out

    def next_at(self) -> float | None:
        """When something has to be drawn though nothing comes."""
        now, times = self.clock(), []
        if self.begun:
            times.append(self.begun + ESC)
        if self.working() or self.busy or not self.known and not self.lost or (self.chats.open or {}).get("retry"):
            times.append(now + TURN)
        if self.told and self.told[2]:
            times.append(self.told[2])
        if self.leaving:
            times.append(self.leaving + AGAIN)
        if self.screen.unsettled:
            times.append(now + FRAME)
        if self.asking and self.asking.question.get("deadline"):
            times.append(now + 0.5)
        if self.asking and now - self.asking.hurried < TOO_SOON:
            times.append(self.asking.hurried + TOO_SOON)
        if wakes := getattr(self.page, "wakes", None):
            times.append(wakes)
        return min(times) if times else None

    def heard(self, kind: str, value) -> None:
        if kind == "keys":
            signs, self.struck = value if isinstance(value, tuple) else (value, self.clock())
            for key in self.keys.feed(signs):
                self.press(key)
            self.begun = self.struck if self.keys.rest else None
        elif kind == "news":
            self.news(value)
        elif kind == "answer":
            if self.link is not None:
                self.link.answered(value)
        elif kind == "reached":
            self.reached(value)
        elif kind == "unreachable":
            self.over, self.code, self.last_words = True, 1, no_app(self.words, value, self.typed)
        elif kind == "gone":
            self.gone()
        elif kind == "piped":
            self.input = b"" if value is None else value
            if value is None:
                self.say(self.words("runTooMuch"), "r")
            self.send_first()
        elif kind == "end":
            self.keep_draft()
            self.over = True
        elif kind == "hangup":
            self.over = True  # nobody is there to be told anything; the agent goes on

    # The app --------------------------------------------------------------------------------------------------------------------
    def reach(self) -> None:
        """Finds the app or starts it, on a thread of its own: meanwhile the message is being written."""
        self.lost, self.busy_since = False, self.clock()
        reach_beside(self.data, self.inbox)

    def ask(self, method: str, then=None, paths=None, **args) -> None:
        """A request. A refusal is told over the field, unless then(result, refused) is there to take it. paths: what a window of the system would
        have been asked for (link.Link.ask)."""
        def answered(result, refused):
            if then is not None:
                then(result, refused)
            elif refused:
                self.refuse(refused)
        if self.link is not None:
            self.link.ask(method, answered, paths=paths, **args)

    def refuse(self, refused: Refused) -> None:
        self.say(self.words.said(refused), "r")

    def say(self, words: str, style: str = "") -> None:
        """A word over the message field, for a while."""
        words = one_line(words)
        self.told = (style, words, self.clock() + TOLD) if words else None

    def reached(self, line) -> None:
        self.link = Link(line, self.inbox)
        self.ask("terminal", lambda *_: None, values=of_this_terminal(self.environment))
        self.ask("window_focus", lambda *_: None, focused=self.here)
        self.ask("bootstrap", self.began, incremental=True)

    def other_version(self, result, refused, then) -> bool:
        """The app that runs is of another version than this console: its files were replaced under it. One that nobody else needs makes room for
        this version's (Bridge.step_aside); else the user is told of both, and then(...) goes on with it as it is."""
        theirs = (result or {}).get("version")
        if refused or theirs in (None, VERSION) or self.compared:
            return False
        self.compared = True

        def aside(gone, unknown):
            if gone is True and not unknown:
                return None  # it says so itself (news), and the next one is reached
            self.screen.print(self.story.piece("note", lambda room: two_versions(self.words, theirs, room)))
            return then(result, None)
        self.ask("step_aside", aside)
        return True

    def began(self, result, refused) -> None:
        if self.other_version(result, refused, self.began):
            return None
        if refused:
            return self.refuse(refused)
        self.settings, self.defaults, self.drafts = result["settings"], result.get("defaults") or {}, result.get("drafts") or {}
        self.words.follow(self.settings)
        self.chats.rows = {row["id"]: row for row in result["sessions"]}
        self.rights = self.rights or self.settings.get("permission_mode") or "default"
        self.known = True
        self.ask("use_folder", folder=self.folder)
        if self.chats.open is not None:  # the app went, and is there again
            return self.open(self.chats.open["id"], again=True)
        if self.listing is not None:
            self.page, self.listing = self.listing(self), None
            return self.where()
        if self.wanted == "last":
            rows = [row for row in self.chats.rows.values() if same_folder(row.get("project"), self.folder) and not row.get("archived") and not row.get("parent_id")]
            self.wanted = max(rows, key=lambda row: str(row.get("updated") or ""))["id"] if rows else ""
            if not rows:
                self.head()
                self.say(self.words("consoleNoLast"))
        if self.wanted:
            return self.open(self.wanted)
        self.where()
        self.take_draft("new:" + self.folder)
        if self.fresh():
            return self.set_up_first()
        return self.send_first()

    def fresh(self) -> bool:
        return untouched(self.settings)

    def set_up_first(self) -> None:
        from .first import First
        self.page = First(self)

    def set_up(self, model: str, first: bool) -> None:
        """A model was chosen on its page (first.py)."""
        if self.chats.open is not None:
            return self.pick_model(self.settings.get("connection") or "", model)
        self.connection, self.chosen = "", ""
        self.where()
        self.say(self.words("firstDone") if first else self.words("consoleModelSet", model=one_line(model)), "g")
        return self.send_first()

    def send_first(self) -> None:
        if self.first and self.known and self.input is not None and not self.fresh():
            text, self.first = self.first, ""
            self.send(text)

    @property
    def typed(self) -> str:
        """The command that brings back what is here: the chat, or this folder's new one, with what is being written."""
        return "continue" if self.chats.open or self.wanted == "last" else "chats" if self.listing is not None else ""

    def make_way(self) -> None:
        """A newer version takes the app's place, and this program holds files of it: it ends, and what is written here waits in the chat."""
        self.keep_draft()
        self.over, self.last_words = True, [[], [("· ", "d"), (self.words("consoleUpdating", command=command(self.typed)), "")]]

    def gone(self) -> None:
        """The app has ended, or its line broke. What is being written stays."""
        self.link, self.known, self.asking, self.pick, self.busy = None, False, None, None, ""
        if self.moved:
            self.moved = False
            return self.reach()
        self.lost = True
        return None

    def news(self, event: dict) -> None:
        kind, payload, was = event.get("type"), event.get("payload"), self.chats.open
        if kind == "app_gone" and payload == "update":
            return self.make_way()
        if kind == "app_gone":
            self.moved = payload == "moved"
            return
        if kind == "settings":
            follows = was is None and self.rights == self.settings.get("permission_mode")
            self.settings, spoken = payload, self.words.language
            self.words.follow(payload)
            if self.words.language != spoken:
                self.screen.repaint()
            self.rights = payload.get("permission_mode") or self.rights if follows else self.rights
            self.where()
        elif kind == "toast":
            good = isinstance(payload, dict) and payload.get("good")
            self.say(str(good or (payload.get("text") if isinstance(payload, dict) else payload) or ""), "g" if good else "r" if isinstance(payload, str) else "y")
        elif kind == "attention":
            if not self.here and self.settings.get("desktop_notifications") and self.settings.get("desktop_notify_finished" if payload.get("kind") == "finished" else "desktop_notify_waiting"):
                self.terminal.write("\a")
        elif kind == "session_gone" and was and payload == was["id"]:
            self.chats.take(event)
            self.new_chat()
            return self.say(self.words("chatDeletedElsewhere"), "y")
        what = self.chats.take(event)
        if what == "lost" and was:
            self.open(was["id"], again=True)
        elif what == "open":
            self.changed()
        if self.page is not None:
            self.page.news(event)

    def changed(self) -> None:
        """The open chat has something new: what is finished of it is printed, and its question stands in place of the field."""
        chat = self.chats.open
        self.screen.print(*self.story.go_on(chat))
        self.rights = (chat.get("options") or {}).get("permission_mode") or self.rights
        if self.known and self.model_of(chat) != self.model:  # it was changed in the window, or on another terminal
            self.where()
        question = chat.get("question") or of_server(self.words, chat)
        if (question or {}).get("id") != (self.asking.question["id"] if self.asking else None):
            self.asking = Asking(self.words, question, chat.get("project") or self.folder, self.clock(), self.hand, wanted=self.reason and question.get("purpose") == "deny_reason") if question else None
            self.reason = False

    # The chats ------------------------------------------------------------------------------------------------------------------
    def open(self, chat: str, again: bool = False) -> None:
        """again: it is on the screen already, and something of it was missed."""
        def opened(result, refused):
            self.busy = ""
            if refused:
                return self.refuse(refused)
            if again:
                self.chats.show(result)
                return self.changed()
            self.story = self.new_story(result.get("project") or self.folder)
            return self.unwrap(result, self.story.opens(result), lambda: self.shown(result))
        if not again:
            self.goes_on()
            self.wait(self.words("loading"))
        self.ask("get_session", opened, id=chat)

    def new_story(self, folder: str) -> Story:
        return Story(self.words, folder)

    def wait(self, words: str) -> None:
        self.busy, self.busy_since = words, self.clock()

    def unwrap(self, chat: dict, wanted: list, then) -> None:
        """The steps that are told and came without their words (page_view.py) are asked for, all at once."""
        left, messages = [len(wanted)], {message["id"]: message for message in chat["messages"]}

        def came(message, number):
            def put(result, refused):
                left[0] -= 1
                if not refused and number < len(messages[message]["blocks"]):
                    messages[message]["blocks"][number] = result
                if not left[0]:
                    then()
            return put
        for message, number in wanted:
            self.ask("chat_step", came(message, number), id=chat["id"], message_id=message, index=number)
        if not wanted:
            then()

    def shown(self, chat: dict) -> None:
        self.chats.show(chat)
        self.asking = None
        self.head(one_line(chat.get("title")) or self.words("untitled"), chat)
        self.screen.print(*self.story.begin(chat))
        self.changed()
        self.where()
        self.field.past = [message["text"] for message in chat["messages"] if message["role"] in ("user", "steering") and not message.get("automatic") and message.get("text")]
        self.take_draft(chat["id"])
        if self.sought:
            message, self.sought = self.sought, ""
            self.show_all(message)
        self.send_first()

    def goes_on(self) -> None:
        """Another chat is about to stand here: the agent of this one is not stopped by that, and its place in the terminal says so."""
        if self.chats.open and (self.working() or self.agents()) and not self.asking:
            self.screen.print(self.story.piece("note", lambda room: [[("· " + self.words("consoleGoesOnHere"), "d")]]))

    def new_chat(self) -> None:
        self.goes_on()
        self.keep_draft()
        self.chats.show(None)
        self.asking, self.story = None, self.new_story(self.folder)
        self.rights = self.settings.get("permission_mode") or "default"
        self.head(gap=True)
        self.where()
        self.ask("show_session", lambda *_: None, id=None)
        self.take_draft("new:" + self.folder)

    def head(self, title: str = "", chat: dict | None = None, gap: bool = False) -> None:
        """What the conversation is and where it goes on: its first line. A new chat has no title, and is called so in the language of the moment
        it is drawn: that of a first start is chosen when this line is there already."""
        folder, t, temporary = (chat or {}).get("project") or self.folder, self.words, bool((chat or {}).get("temporary"))
        branch = ((chat or {}).get("worktree") or {}).get("branch") or (self.branch if same_folder(folder, self.folder) else "")
        again = gap or bool(self.screen.kept)

        def lines(room):
            name = t("temporaryFolder") if temporary else re.split(r"[\\/]", folder.rstrip("\\/"))[-1] or folder
            place = one_line(name) + (", " + t("consoleBranch", branch=one_line(branch)) if branch else "")
            return [*([[]] if again else []), row([(title or t("consoleNewChat"), "b")], [(place, "d")], room)]
        self.screen.print(self.story.piece("head", lines))

    def where(self) -> None:
        """The model the next message goes to, and whether it is the user's own."""
        chat = self.chats.open or {}
        self.model = self.model_of(chat)

        def told(result, refused):
            self.own = None if refused else bool(result.get("own"))
        self.ask("model_place", told, model=self.model, **({"id": chat["id"]} if chat else {"connection": self.connection} if self.connection else {}))

    def model_of(self, chat: dict) -> str:
        return str((chat.get("picked") or {}).get("model") or (chat.get("options") or {}).get("model") or not chat and self.chosen or self.settings.get("model") or "")

    def waiting(self) -> list[dict]:
        """The other chats that wait for the user, the one that does the longest first."""
        chat = self.chats.open or {}
        return sorted((one for one in self.chats.rows.values() if one.get("asks") and one["id"] != chat.get("id") and not one.get("archived")), key=lambda one: str(one.get("updated") or ""))

    # A message --------------------------------------------------------------------------------------------------------------------
    def send(self, text: str, **more) -> None:
        chat = self.chats.open

        def sent(result, refused):
            self.busy = ""
            if refused:
                self.give_back(text)
                return self.refuse(refused)
            if result.get("ask") == "background":
                return self.ask_about_work(result, text)
            if "messages" in result:
                self.chats.show(result)
                self.changed()
                self.where()
            return None
        if not self.working():
            self.wait(self.words("waitSending"))
        self.told, self.sent, self.warm = None, text, ""
        led, self.input, given, self.files = self.input or b"", b"", self.files, []
        given = [*([{"name": PIPED, "data": base64.b64encode(led).decode("ascii")}] if led.strip() else []), *given]
        start = {"permission_mode": self.rights, **({"model": self.chosen, "connection": self.connection} if self.chosen else {})}
        self.ask("send", sent, **{"text": text, "background": "ask", **({"id": chat["id"]} if chat else start), **({"files": given} if given else {}), **more})

    def told_again(self, method: str, **args) -> None:
        """The last answer goes on after a stop, or is written anew."""
        def begun(result, refused):
            self.busy = ""
            if refused:
                return self.refuse(refused)
            if isinstance(result, dict) and result.get("ask") == "background":
                return self.ask_about_work(result, "", lambda how: self.told_again(method, **{**args, "background": how}))
            if isinstance(result, dict) and "messages" in result:
                self.chats.show(result)
                self.changed()
            return None
        self.wait(self.words("waitSending"))
        self.ask(method, begun, **{"id": self.chats.open["id"], "background": "ask", **args})

    def give_back(self, text: str) -> None:
        if text and not self.field.text:
            self.field.put(text)

    def ask_about_work(self, result: dict, text: str, again=None) -> None:
        """The message needs the chat's engine started anew, and the agent has left something running in it. again(how): what is done then."""
        t, again = self.words, again or (lambda how: self.send(text, background=how))
        stay = [(t("backgroundAskStay", model=one_line(result["model"]).split("/")[-1]) if result.get("model") and result["model"] != self.model else t("backgroundAskSame"), "",
                 lambda: again("stay"))] if result.get("stay") else []
        self.pick = Pick(t, t("backgroundAsk"), t("backgroundAskText", list=", ".join(one_line(one, 60) for one in result.get("running") or [])),
                         [(t("backgroundAskStop"), "", lambda: again("stop")), *stay, (t("cancel"), "", lambda: self.give_back(text))], lambda: self.give_back(text),
                         self.clock(), self.hand)

    def keep_draft(self) -> None:
        """What is written and not sent waits in this chat, for this terminal and for the window."""
        name, text = self.chats.open["id"] if self.chats.open else "new:" + self.folder, "" if self.menu.on() else self.field.text
        if text.strip() or (self.drafts.get(name) or {}).get("text"):
            self.drafts[name] = {"text": text}
            self.ask("save_draft", lambda *_: None, id=name, text=text)
        self.field.put("")

    def take_draft(self, name: str) -> None:
        self.give_back((self.drafts.get(name) or {}).get("text") or "")

    # The keys --------------------------------------------------------------------------------------------------------------------
    def press(self, key: Key) -> None:
        now, name = self.struck, key.name
        if name in ("focus", "blur"):
            self.here = name == "focus"
            return self.ask("window_focus", lambda *_: None, focused=self.here)
        if name == "system":
            return self.ground(key.text)
        if name == "place":
            self.place = int(key.text.split(";")[0]) - 1
            return None
        if name == "answer" or not name:
            return None
        if name != "ctrl-c":
            self.leaving = 0.0
        return self.act(key, now)

    def act(self, key: Key, now: float) -> None:
        name = key.name
        if name == "ctrl-z" and os.name != "nt":
            return self.stand_still()
        if name == "ctrl-l":
            return self.screen.clear()
        if self.page is not None:
            page = self.page
            if page.press(key) == "close" and self.page is page:
                self.page, self.over = None, getattr(page, "alone", False)
            return None
        if self.pick is not None and not self.pick.before_it(now):
            return self.choose(key)
        if name == "ctrl-c":
            return self.interrupt()
        if name == "ctrl-o":
            return self.show_all()
        if name == "ctrl-g":
            return self.to_waiting()
        if name == "shift-tab":
            return self.set_rights(RIGHTS[(RIGHTS.index(self.rights) + 1) % len(RIGHTS)] if self.rights in RIGHTS else RIGHTS[0])
        if self.asking is not None and not self.asking.before_it(now):
            return self.answer(self.asking.press(key, now))
        return self.write(key)

    def choose(self, key: Key) -> None:
        pick = self.pick
        if key.name == "ctrl-c" and getattr(pick, "leaves", False):  # it has been said three times by now: the work goes on, the console goes
            return self.leave()
        if key.name == "ctrl-c":
            key = Key("esc")
        self.pick = None
        did = pick.press(key, self.struck)
        if did is not True:
            self.pick = pick
            for one in did[1] if did else ():
                self.edit(one)
        return None

    def choose_from(self, title: str, text: str, choices: list) -> None:
        """A question of the console's own, to something the user has just asked for."""
        self.pick = Pick(self.words, title, text, choices)

    # The commands ----------------------------------------------------------------------------------------------------------------
    def command(self, name: str, rest: str = "", **about) -> None:
        from .acts import ACTS
        ACTS[name](self, rest, **about)

    def own_command(self, name: str, text: str, row: dict | None) -> None:
        """A command of the user's own (row), or a skill: the app puts its words in place of its name."""
        def filled(result, refused):
            return self.refuse(refused) if refused else self.field.put(result["text"])
        if row and row.get("action") == "insert":
            return self.ask("command_expand", filled, text=text, **({"id": self.chats.open["id"]} if self.chats.open else {}))
        if row and row.get("action") == "chat":
            self.new_chat()
        return self.send(text)

    def pick_model(self, connection: str, model: str) -> None:
        """For the open chat, or for the one the next message begins."""
        def picked(result, refused):
            if refused:
                return self.refuse(refused)
            self.chats.open["picked"] = result
            self.where()
            return self.say(self.words("consoleModelSet", model=one_line(model)), "g")
        if self.chats.open and connection:
            return self.ask("pick_model", picked, id=self.chats.open["id"], connection=connection, model=model)
        self.connection, self.chosen = connection, model
        self.where()
        return self.say(self.words("consoleModelSet", model=one_line(model)), "g")

    def lend(self, work) -> None:
        """The terminal is another program's for a while."""
        self.screen.leave()
        self.screen.rest()
        tty.lend(self.terminal, work)

    def write(self, key: Key) -> None:
        name = key.name
        if self.menu.on() and self.menu.press(key):
            return None
        if name == "ctrl-n":
            return self.new_chat() if self.known else None
        if name == "ctrl-d" and not self.field.text:
            return self.leave_asked()
        if name == "esc" and self.input is None:  # what is led in is waited for no longer
            self.input = b""
            return self.send_first()
        if name == "esc":
            return self.stop()
        if name == "up" and not self.field.text and (mine := self.unread()):
            return self.take_back(mine)
        if self.edit(key) == "send":
            return self.enter()
        if name in ("text", "paste") and self.known and not self.working() and not self.menu.on() and self.warm != (chat := (self.chats.open or {}).get("id") or "new"):
            self.warm = chat  # the engine starts while the message is being written
            self.ask("warm", lambda *_: None, **({"id": chat} if self.chats.open else {}))
        return None

    def edit(self, key: Key) -> str | None:
        """A key of the message field."""
        did = self.field.press(key, max(1, self.room() - 3))
        if did:
            self.hand.wrote(self.struck)
        return did

    def enter(self) -> None:
        text = self.field.text.strip()
        if self.lost:
            return self.reach()
        if not text:
            return None
        self.field.sent()
        if not self.known or self.input is None or self.fresh():  # the app is on its way, or what is led in, or there is no model yet: the message goes then
            self.first = "\n".join(filter(None, [self.first, text]))
            return self.set_up_first() if self.known and self.input is not None else None
        return self.send(text)

    def interrupt(self) -> None:
        """Ctrl+C: what is written goes, or else the agent stops; the second one ends the program."""
        now = self.struck or self.clock()
        if self.leaving and now - self.leaving < AGAIN:
            return self.leave_asked()
        self.leaving, self.told = now, None
        if self.field.text and self.asking is None:
            self.field.keep(self.field.text)
            self.field.put("")
        elif self.working():
            self.stop()
        return None

    def stop(self) -> None:
        chat = self.chats.open or {}
        if self.working() or chat.get("retry") or chat.get("server"):
            self.ask("cancel", self.stopped, id=chat["id"])

    def stopped(self, result, refused) -> None:
        if refused:
            return self.refuse(refused)
        if isinstance(result, dict) and result.get("withdrawn"):  # it had not reached the model: the message is the user's again
            self.give_back((result.get("written") or {}).get("text") or self.sent)  # several may have waited for their server together
            self.say(self.words("consoleTakenBack"))
            if result.get("deleted"):  # and so is the chat that was made for it
                self.chats.show(None)
                self.chats.rows = {row["id"]: row for row in result.get("sessions") or []}
                self.asking = None
        return None

    def leave_asked(self) -> None:
        if not self.working() and not self.agents():
            return self.leave()
        t = self.words

        def stop():
            self.stop()
            self.leave(goes_on=False)
        self.pick = Pick(t, t("consoleStillWorks"), "", [(t("consoleLeaveIt"), t("consoleLeaveItHow", command=command("continue")), self.leave), (t("consoleStopIt"), "", stop), (t("consoleStay"), "", lambda: None)])
        self.pick.leaves = True
        return None

    def leave(self, goes_on: bool = True) -> None:
        self.keep_draft()
        self.over = True
        if self.chats.open:
            behind = [one_line(one.get("description") or one.get("label"), 60) for one in self.chats.open.get("background_tasks") or [] if one.get("status") == "running"]
            self.last_words = [[], *([[(self.words("runBehind", list=", ".join(behind)), "")]] if behind else []),
                               [(self.words("consoleGoesOn" if goes_on and (self.working() or self.agents()) else "consoleComeBack", command=command("continue")), "d")]]

    def answer(self, act: tuple | None) -> None:
        """What a digit on the question does."""
        if act is None:
            return
        if act[0] == "draft":
            for key in act[1]:
                self.edit(key)
        elif act[0] == "stop":
            self.stop()
        elif act[0] == "before":
            self.show_all()
        else:
            self.reason = act == ("answer", "r")
            self.settle(self.chats.open["id"], self.asking.question, act)

    def settle(self, chat: str, question: dict, act: tuple) -> None:
        """An answer to the question of a chat, this one or another."""
        about, kind = {"id": chat, "question_id": question["id"]}, act[0]
        if kind == "answer":
            self.ask("answer", self.answered, **about, value=act[1])
        elif kind == "allow_here":
            self.ask("allow_here", self.answered, **about)
        elif kind == "allow_lasting":
            self.ask("allow_lasting", self.answered, **about, where=act[1])
        elif kind == "server":
            self.ask("server_wait", self.stopped if act[1] == "drop" else self.answered, id=chat, action=act[1])
        elif kind == "accept_edits":
            if chat == (self.chats.open or {}).get("id"):
                self.set_rights("acceptEdits")
            else:
                self.ask("permission", id=chat, mode="acceptEdits")
            self.ask("answer", self.answered, **about, value="y")
        elif kind == "mcp_allow":
            self.ask("mcp_allow", server=question["mcp"]["server"], tool=question["mcp"]["tool"], args=None)
            self.ask("answer", self.answered, **about, value="y")
        elif kind == "address":
            self.ask("allow_local_address", address=question["local_address"])
            self.ask("answer", self.answered, **about, value="a")

    def answered(self, _result, refused) -> None:
        if refused:  # somebody was faster, in the window or on the phone
            if self.asking:
                self.asking.chosen = None
            self.say(self.words("consoleAnswered") if "no longer active" in str(refused) else self.words.said(refused), "y")

    def unread(self) -> dict | None:
        """The user's last message the agent has not read yet."""
        return next((one for one in reversed((self.chats.open or {}).get("messages") or []) if one["role"] == "steering" and one.get("pending") and not one.get("automatic")), None)

    def take_back(self, message: dict) -> None:
        def back(result, refused):
            if refused or not result.get("ok"):
                return self.say(self.words("steeringTooLate"), "y")
            return self.give_back(message.get("text") or "")
        self.ask("steering_take", back, id=self.chats.open["id"], message_id=message["id"])

    def set_rights(self, mode: str) -> None:
        self.rights = mode
        self.say(self.words(RIGHTS_WORDS[mode] + "Help"), "y" if mode == "bypassPermissions" else "")
        if self.chats.open:
            self.chats.open.setdefault("options", {})["permission_mode"] = mode
            self.ask("permission", id=self.chats.open["id"], mode=mode)

    def to_waiting(self) -> None:
        """To the chat that waits for the user the longest; when none does, back to the one this began in."""
        rows, back = self.waiting(), self.chats.rows.get(self.came_from)
        if not rows and not back:
            return self.say(self.words("consoleNoneWaits"))
        here, self.came_from = (self.chats.open or {}).get("id", ""), (self.came_from or (self.chats.open or {}).get("id", "")) if rows else ""
        if rows and self.came_from == rows[0]["id"]:
            self.came_from = here
        return self.go_to(rows[0]["id"] if rows else back["id"])

    def go_to(self, chat: str, message: str = "") -> None:
        """Another chat in place of this one. message: the one it is opened for: it is shown in the whole conversation."""
        if self.chats.open and self.chats.open["id"] == chat:
            return self.show_all(message) if message else None
        self.keep_draft()
        self.sought = message
        return self.open(chat)

    def show_all(self, message: str = "") -> None:
        if self.chats.open:
            self.page = Reader(self, self.chats.open, message)
        else:
            self.say(self.words("consoleNothingYet"))

    def stand_still(self) -> None:
        self.page = None
        self.screen.leave()
        self.screen.rest()
        tty.stop_for_a_while(self.terminal)

    def ground(self, words: str) -> None:
        """The terminal has said of what colour its ground is: the letters are painted to be read on it."""
        if found := re.match(r"11;rgba?:([0-9a-fA-F]+)/([0-9a-fA-F]+)/([0-9a-fA-F]+)", words):
            red, green, blue = (int(part, 16) / (16 ** len(part) - 1) for part in found.groups())
            light = 0.299 * red + 0.587 * green + 0.114 * blue > 0.5
            if light != self.look.light:
                self.look.light = light
                self.screen.repaint()

    # On the screen ---------------------------------------------------------------------------------------------------------------
    def working(self) -> bool:
        return (self.chats.open or {}).get("status") in AT_WORK

    def agents(self) -> list[dict]:
        """The open chat's subagents that are at work; they go on after the agent has answered."""
        return [one for one in ((self.chats.open or {}).get("subagents") or {}).values() if one.get("status") == "running"]

    def room(self) -> int:
        return min(self.screen.columns, WIDEST)

    def draw(self) -> None:
        now = self.clock()
        if self.begun and now - self.begun >= ESC and self.inbox.empty():  # else its next signs may lie there
            self.begun, self.struck = None, now
            for key in self.keys.flush():
                self.press(key)
        self.told = None if self.told and now >= self.told[2] else self.told
        self.leaving = 0.0 if self.leaving and now - self.leaving >= AGAIN else self.leaving
        if self.over:
            return
        if self.screen.resized():
            self.sized, self.asked_place, self.place = now, 0.0, None
        self.name_window()
        if self.page is not None:
            if (wakes := getattr(self.page, "wakes", None)) and now >= wakes:
                self.page.tick(now)
            self.screen.page(*self.page.lines(self.screen.columns, self.screen.rows))
        else:
            self.screen.leave()
            if not self.screen.unsettled or self.settled(now):
                self.screen.draw(*self.region(self.screen.columns, self.screen.rows))
                for question in filter(None, (self.pick, self.asking)):
                    question.seen_at(self.clock())
        self.drawn = self.clock()

    def settled(self, now: float) -> bool:
        """The window has another size, and the terminal has wrapped its lines anew. Where they stand now only the terminal knows: it is asked
        once the size stays as it is, for a window that is being pulled has many."""
        if now - self.sized < STILL:
            return False
        if not self.asked_place:
            self.asked_place = now
            self.terminal.write("\x1b[6n")
            return False
        if self.place is None and now - self.asked_place < UNTOLD:
            return False
        self.screen.settle(self.place)
        self.asked_place, self.place = 0.0, None
        return True

    def name_window(self) -> None:
        """The terminal's tab says which conversation it has, and that it waits for the user."""
        chat = self.chats.open or {}
        title = ("! " if self.asking else "") + (one_line(chat.get("title"), 60) or one_line(re.split(r"[\\/]", self.folder.rstrip("\\/"))[-1], 60))
        if title != self.titled and not self.terminal.simple:
            self.titled = title
            self.terminal.write(f"\x1b]2;{title}\x1b\\")

    def region(self, columns: int, rows: int) -> tuple[list, tuple | None]:
        """The lines that change, and where the cursor stands among them."""
        room, chat, gap = min(columns, WIDEST), self.chats.open, [[]] if self.story.last or self.screen.kept else []
        question = self.pick or self.asking
        if question is not None:
            if question is self.asking:
                question.draft = self.field.text
                lines, cursor = question.lines(room, rows - len(gap), self.clock())
            else:
                lines, cursor = question.lines(room, rows - len(gap))
            return gap + lines, (cursor[0] + len(gap), cursor[1]) if cursor else None
        self.story.time, self.story.agents = self.clock(), (chat or {}).get("subagents") or {}
        out = self.story.under_way(chat, room) if chat else []
        out = [*([] if out and not out[0] else gap), *out]
        about = [*self.tasks(room), *self.beside(room), *self.notice(room), *self.doing(room)]
        if about and out and out[-1]:
            out.append([])
        out += about
        if out and out[-1] and not about:
            out.append([])
        lines, place, above, below = self.field.draw(max(1, room - 3), max(1, min(10, rows // 3)))
        if not self.field.text:
            lines = [[(cut(self.words("steerPlaceholder" if self.working() else "placeholder"), room - 3), "d")]]
        out.append(rule(room, self.words, above))
        cursor = len(out) + place[0], place[1] + 2
        out += [[("› " if not number and not above else "  ", "g"), *line] for number, line in enumerate(lines)]
        out.append(rule(room, self.words, below, True))
        return [*out, *(self.menu.lines(room, max(3, rows - 6)) if self.menu.on() else [self.bottom(room)])], cursor

    def tasks(self, room: int) -> list:
        """The agent's list: on one line where it fits, else how many are done and those that are not."""
        answers = [message for message in (self.chats.open or {}).get("messages") or [] if message["role"] == "assistant"]
        todos = next((block["args"]["todos"] for message in reversed(answers[-2:] if self.working() else answers[-1:]) for block in reversed(message.get("blocks") or [])
                      if block.get("name") == "todo_write" and block.get("state") != "error" and isinstance((block.get("args") or {}).get("todos"), list)), [])
        rows = [(one_line(one.get("content")), one.get("status")) for one in todos if isinstance(one, dict) and one.get("content")]
        done = sum(status == "completed" for _words, status in rows)
        if not rows or done == len(rows) and not self.working():
            return []
        return [marked(self.words("todoTitle"), [(words, {"completed": ("✓", "g"), "in_progress": ("◐", "y")}.get(status, ("·", "d"))) for words, status in rows], room, done)]

    def beside(self, room: int) -> list:
        """What works beside the agent: its subagents it does not wait for, and its commands in the background."""
        chat, t, out = self.chats.open or {}, self.words, []
        waited = [of_block(block, self.agents()) for block in self.answer_now().get("blocks") or [] if block.get("state") == "running" and block.get("name") in DELEGATES]
        agents = [one_line(one.get("task") if one.get("name") in (None, "", one.get("id")) else one["name"], 40) for one in self.agents() if one not in waited]
        behind = [one_line(one.get("description") or one.get("label"), 40) for one in chat.get("background_tasks") or [] if one.get("status") == "running"]
        for title, rows in ((t("subagents"), agents), (t("consoleBehind"), behind)):
            if rows:
                out.append(marked(title, [(words, ("◐", "y")) for words in rows], room))
        return out

    def notice(self, room: int) -> list:
        """What the console or the app has to say just now."""
        out = []
        if self.first and (not self.known or self.input is None):
            out += wrap([(one_line(self.first, 200), "")], room, [("› ", "y")], [("  ", "")]) + [[("  " + self.words("consoleWillSend" if not self.known else "consoleWillSendInput"), "d")]]
        elif self.input is None:
            out.append([("· ", "d"), (self.words("consoleWillSendInput"), "d")])
        elif self.input:
            out.append([("  + " + PIPED + ", " + self.words.count("layerLines", len(self.input.splitlines())), "d")])
        if self.files:
            out.append(cut_line([("  + " + ", ".join(one_line(one["name"], 60) for one in self.files), "d")], room))
        if self.leaving:
            return [*out, [("! ", "y"), (self.words("consoleAgain"), "")]]
        if self.lost:
            return [*out, *wrap([(self.words("consoleLost"), "")], room, [("! ", "y")], [("  ", "")])]
        if self.told:
            style, words, _until = self.told
            out += wrap([(words, "")], room, [({"r": "✗ ", "g": "✓ ", "y": "! "}.get(style, "· "), style or "d")], [("  ", "")])[:4]
        return out

    def doing(self, room: int) -> list:
        """What the agent does now and for how long, and what may be pressed."""
        t, now, chat = self.words, self.clock(), self.chats.open or {}
        sign = (SPINNER[int(now / TURN) % len(SPINNER)] + " ", "y")
        if not self.known:
            return [] if self.lost or now - self.busy_since < 0.2 else [[sign, (t("consoleStarting"), "")]]
        if self.busy:
            return [[sign, (self.busy, "")]] if now - self.busy_since > 0.3 else []
        if chat.get("retry"):
            left = max(1, round((chat["retry"].get("at") or now) - now))
            planned = next((block for block in reversed(self.answer_now().get("blocks") or []) if block.get("key") == AGAIN_KEY), {})
            tries = TRIES.match(str(planned.get("detail") or ""))
            said = t("consoleRetryIn", attempt=tries[1], attempts=tries[2], time=t.took(left)) if tries else t("retryScheduled") + ", " + t.took(left)
            return [row([("! ", "y"), (said, "")], [(t("consoleKeyCancel"), "d")], room)]
        if not self.working():
            return []
        stats = chat.get("stats") or {}
        wait, servers = stats.get("model_wait") or {}, stats.get("mcp_wait") or {}
        if chat["status"] == "starting":
            names = [one_line(name, 30) for name in servers.get("names") or []] if (servers.get("until") or 0) > now else []
            what = t("waitServers", names=", ".join(names[:2] + ([f"+{len(names) - 2}"] if len(names) > 2 else []))) if names else t("waitEngine")
        elif stats.get("model_queued"):
            what = t("modelQueued")
        elif wait.get("state") in WAITS and now - (wait.get("at") or now) > 3:  # said only when it takes long enough to be asked about
            what = t(WAITS[wait["state"]])
        else:
            what = t("consoleThinks" if self.thinking() else "consoleWorks")
        left = [sign, (what, "")]
        if stats.get("turn_started"):
            left.append((", " + t.took(max(0, now - stats["turn_started"])), ""))
        if stats.get("out_tok") and chat["status"] == "running":
            left.append((", " + t.tokens(stats["out_tok"]), ""))
        if quiet := self.quiet(now):
            left.append((", " + t("subagentSilent", seconds=quiet), "y"))
        right = next((keys for keys in ([t("consoleKeyStop") + "   " + t("consoleKeySteer")] if self.steers else []) + [t("consoleKeyStop")] if wide(left) + 2 + width(keys) <= room), "")
        return [row(left, [(right, "d")], room)]

    def answer_now(self) -> dict:
        """The answer that is being written."""
        return next((one for one in reversed((self.chats.open or {}).get("messages") or []) if one["role"] == "assistant"), {})

    def thinking(self) -> bool:
        last = (self.answer_now().get("blocks") or [{}])[-1]
        return last.get("type") == "thinking" or last.get("name") == "planning" and last.get("state") == "running"

    def quiet(self, now: float) -> int:
        """For how many seconds the model has sent nothing, once that is long and no step is at work: a slow one is told from one that hangs."""
        answer, chat = self.answer_now(), self.chats.open
        blocks = answer.get("blocks") or []
        size = answer.get("id"), len(blocks), len(str(blocks[-1].get("text") or "")) if blocks else 0, (chat.get("stats") or {}).get("out_tok")
        if size != self.seen_size or chat["status"] != "running" or any(block.get("state") == "running" for block in blocks) or (chat.get("stats") or {}).get("model_queued"):
            self.seen_size, self.seen_at = size, now
        return int(now - self.seen_at) if now - self.seen_at > SILENT else 0

    def bottom(self, room: int) -> list:
        """The model, the rights, how full the context is, who waits, and where all the rest is found. What matters least goes first when there
        is no room."""
        t, chat = self.words, self.chats.open or {}
        stats, waits = chat.get("stats") or {}, len(self.waiting())
        used, limit = int(stats.get("context_used") or 0), int(stats.get("ctx_limit") or 0)
        model = one_line(re.split(r"[\\/]", self.model)[-1], 28)
        parts = [part for part in (
            (5, model + (", " + t("consoleOwn" if self.own else "consoleCloud") if self.own is not None else ""), "d") if model else
            (0, t("consoleNoModelYet", command=slash(t, "model")), "y") if self.known and self.fresh() else None,
            (3, t(RIGHTS_WORDS.get(self.rights, "rightsAsk")), "y" if self.rights == "bypassPermissions" else "d") if self.known else None,
            (4, t("consoleContext", percent=max(1, round(100 * used / limit))), "y" if used > 0.8 * limit else "d") if used and limit else None,
            (0, t("consoleWaits", chats=t.count("consoleChats", waits), key="Ctrl+G"), "y") if waits else
            (1, t("consoleBack", name=one_line(self.chats.rows[self.came_from].get("title") or t("untitled"), 24)), "d") if self.came_from in self.chats.rows and self.came_from != chat.get("id") else None,
            (2, t("consoleSlash"), "d")) if part]
        while len(parts) > 1 and sum(width(words) for _need, words, _style in parts) + 3 * (len(parts) - 1) > room:
            parts.remove(max(parts))
        out = []
        for _need, words, style in parts:
            out += ([("   ", "")] if out else []) + [(words, style)]
        return cut_line(out, room)


def marked(title: str, rows: list, room: int, done: int | None = None) -> list:
    """"Tasks  ✓ one   ◐ two" on one line; where they do not all fit, how many are done, and those that are not."""
    def line(title, rows):
        out = [(title + "  ", "d")]
        for number, (words, (sign, style)) in enumerate(rows):
            out += ([("   ", "")] if number else []) + [(sign + " ", style), (words, "d" if sign == "·" else "")]
        return out
    out = line(title, rows)
    if wide(out) > room and done is not None:
        out = line(f"{title} {done}/{len(rows)}", [one for one in rows if one[1][0] != "✓"])
    return cut_line(out, room)


def command(words: str = "") -> str:
    """The program with these words, as it is typed."""
    return f"workroom {words}".strip()


def two_versions(words: Words, theirs: str, room: int) -> list:
    """The app that runs is not of this command's version."""
    said = words("checkupTwoVersions", app=theirs, command=VERSION)
    return wrap([(said[:1].upper() + said[1:] + ". ", ""), (words("checkupTwoVersionsDo"), "d")], room, [("! ", "y")], [("  ", "")])


def same_folder(one, other) -> bool:
    return bool(one and other) and os.path.normcase(os.path.realpath(str(one))) == os.path.normcase(os.path.realpath(str(other)))


def no_app(words: Words, why: NoApp, typed: str = "") -> list:
    """The app did not come: what happened, why, and what to do. typed: the command that was wanted, for when it is worth typing again."""
    said = [line for line in str(why.words or "").splitlines() if line.strip()] if why.why == "start" or why.words != why.why else []
    do = command(typed if why.why == "update" else "check")
    if why.why == "qt":
        from sim_gui.launch import own
        do = own("--cli")
    return [[("✗ ", "r"), (words("consoleNoApp_" + why.why), "")], *([("  " + one_line(line, 160), "d")] for line in said[-6:]), [("  " + words("consoleNoAppDo_" + why.why, command=do), "")]]
