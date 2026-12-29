"""The agent's question in place of the message field: a permission, or something only the user knows.

It is answered with a digit alone. What was being typed when it came goes on into the message and is no answer (Hand); Enter chooses nothing;
and in its first second, before anybody can have read it, it takes no digit either. What is asked about is shown whole, as it will be run:
a long command is scrolled, and the card says so.
"""
from __future__ import annotations

import json
import re
from statistics import median

from sim_gui import server_said

from .field import Field
from .keys import Key
from .markdown import Answer
from .steps import COMMANDS, EDITS, HUNK, Steps
from .text import At, at_home, clean, cut_begin, cut_line, exact, one_line, row, said, width, wrap

READ = 1.0  # seconds in which nobody can have read it
WRITES = {"text", "paste", "alt-enter", "shift-enter", "backspace", "ctrl-backspace", "alt-backspace", "ctrl-w", "ctrl-u"}  # the message, while the question stands
CUT = re.compile(r"\n… \(\+(\d+)\)\Z")  # turn_support.question_view: a very long command
DIGITS = "1234567890"
TOO_SOON = 2.0  # seconds it is said that a digit came before the question could be read
PILLAR = 24     # columns in which what is said of an answer may go on over several lines beside it
# A place outside of the project's folder is allowed for ever, in every chat, and for the tool that asks alone.
OUTSIDE = {"read_file": "askAlwaysRead", "get_file_stats": "askAlwaysRead", "file_diff": "askAlwaysRead", "view_image": "askAlwaysRead", "list_directory": "askAlwaysList", "grep_search": "askAlwaysSearch",
           "find_files": "askAlwaysSearch", "write_file": "askAlwaysWrite", "edit_file": "askAlwaysEdit", "multi_edit": "askAlwaysEdit", "apply_patch": "askAlwaysEdit"}
OUT = {"path_read_confirm", "path_write_confirm"}


class Hand:
    """How this user types. A digit in the rhythm of the words before it belongs to them; one after a pause that is long for this hand is
    meant for the question: who looks for each letter on the keyboard does not see yet that there is one."""
    PAUSE, LONGEST = 0.6, 3.0  # seconds

    def __init__(self):
        self.last, self.gaps = 0.0, []

    def wrote(self, now: float) -> None:
        """A key that changed the message."""
        gap, self.last = now - self.last, now
        self.gaps = [*self.gaps[-7:], gap] if gap < self.LONGEST else self.gaps

    def writes(self, now: float) -> bool:
        return now - self.last < min(self.LONGEST, max(self.PAUSE, 2.5 * median(self.gaps or [0])))


class Digits:
    """What is answered with a digit, while the rest that is typed goes on into the message."""
    def __init__(self, words, now: float, hand: Hand | None = None):
        """now: when it is first shown (the clock of the day); 0: the user has asked for it just now, and nothing has to be waited for."""
        self.words, self.since, self.hand, self.stands = words, now, Hand() if hand is None or not now else hand, False
        self.choices = []    # [(the answer's words, what stands beside them, what it does)], by their digits
        self.chosen = None   # the one that was taken: the app has it
        self.early = None    # a digit that answered nothing, and when: with words after it, it was their beginning
        self.hurried = 0.0   # when a digit came before anybody could have read the question
        self.draft = ""      # the message that waits meanwhile

    def seen_at(self, now: float) -> None:
        """It stands on the screen for the first time: until now nobody could read it, however long ago it came."""
        self.stands, self.since = True, now if self.since and not self.stands else self.since

    def before_it(self, now: float) -> bool:
        """Whether a key was pressed when the question did not stand there yet: it was meant for what stood there then."""
        return bool(self.since) and (not self.stands or now < self.since)

    def taken(self, key: Key, now: float) -> int | tuple | None:
        """The number of the choice; ("draft", keys) for the message; None: neither."""
        writes, early = self.hand.writes(now), self.early and now - self.early[1] < Hand.LONGEST and self.early[0]
        if key.name not in WRITES or not (writes or early or self.draft or key.text.strip()):
            return None
        if key.name == "text" and key.text.isdecimal() and not writes:
            number = DIGITS.find(key.text) if len(key.text) == 1 else -1
            if 0 <= number < len(self.choices) and now - self.since >= READ * bool(self.since) and self.chosen is None:
                self.chosen, self.early = number, None
                return number
            self.early = key, now
            self.hurried = now if 0 <= number < len(self.choices) and self.chosen is None else self.hurried
            return None
        self.early = None
        return "draft", [*([early] if early and key.name == "text" else []), key]

    def digits(self) -> str:
        """"1, 2 or 3"."""
        digits = DIGITS[:len(self.choices)]
        return f"{', '.join(digits[:-1])} {self.words('consoleOr')} {digits[-1]}" if len(digits) > 1 else digits

    def sign(self, number: int) -> tuple:
        return ("✓", "g") if number == self.chosen else (DIGITS[number], "b" if self.chosen is None else "d")


def of_server(t, chat: dict) -> dict | None:
    """A chat whose model server does not answer, as a question with what can be done about it: the window has a card for it."""
    card = chat.get("server")
    if not card:
        return None
    words = server_said.said(t, card)
    return {"id": f"server-{card['state']}-{card.get('since')}", "kind": "server", "choices": words["choices"],
            "view": {"title": words["title"], "rows": [], "notes": [one_line(note, 400) for note in words["notes"]], "options": {}}}


class Asking(Digits):
    def __init__(self, words, question: dict, folder: str, now: float, hand: Hand | None = None, wanted: bool = False):
        """wanted: the user has asked for it just now, by the digit before."""
        super().__init__(words, 0.0 if wanted else now, hand)
        self.question, self.folder, self.steps = question, folder, Steps(words, folder)
        self.kind, self.view, self.call = question.get("kind"), question.get("view") or {}, question.get("call") or {}
        self.now, self.at, self.page, self.end = now, 0, 1, 0
        self.field = None  # an answer in the user's own words
        self.piece, self.accepted = None, []  # of a review of edits: which of them is asked about, and those taken
        self.choices = self.chosen_from()
        if self.kind == "text" and not self.choices:
            self.field = Field()

    # What may be answered ----------------------------------------------------------------------------------------------------
    def chosen_from(self) -> list[tuple]:
        """[(the answer's words, what stands beside them, what it does)], by their digits."""
        t, question, options = self.words, self.question, self.view.get("options") or {}
        if self.kind == "text":
            given = [(one_line(option), "", ("answer", option)) for option in question.get("options") or []]
            return given and [*given, (t("askOwnWords"), "", ("write",)), (t("questionSkip"), t("askSkipped"), ("answer", ""))]
        if self.kind == "hunks":
            count = len((question.get("hunks") or {}).get("items") or [])
            return [(t("hunkAcceptAll"), "", ("answer", self.review(range(count)))), (t("hunkRejectAll"), "", ("answer", self.review([]))),
                    *([(t("askOneByOne"), "", ("pieces",))] if count > 1 else [])]

        if self.kind == "server":
            return [(words, "", ("server", act)) for act, words in question["choices"]]

        def rows(*given):
            return [(t(key), "", ("answer", value)) for value, key in given if key]
        if self.kind == "lock_again":
            return rows(("n", "lockStop"), ("y", "lockGoOn"))
        if self.kind == "lock":
            return rows(("y", "lockOnce"), ("a", "lockThisChat"), ("n", "lockRefuse"))
        if self.kind == "lock_add":
            taken, care = question.get("taken"), question.get("care")
            return rows(("y", "lockReplace" if taken else "lockAdd"), ("a", "" if taken or care else "lockAddThisChat"), ("n", "lockRefuse"))
        if self.kind == "lock_script":
            return rows(("n", "lockRefuse"), ("y", "lockOnce"))
        if self.kind in ("lock_rules", "lock_net"):
            return rows(("y", "lockOnce"), ("n", "lockRefuse"))
        if self.kind == "secret_use":
            return rows(("y", "secretPut"), ("a", "secretAlways" if question.get("keep") else ""), ("n", "lockRefuse"))
        out = rows(("y", "talkSend" if question.get("purpose") == "chat_talk" else "approve"))
        if lasting := self.lasting(options) if not question.get("same_call") else None:
            out.append(lasting)
        # To refuse is always the next digit after those that allow, and what holds for ever stands last: a digit pressed by habit on another
        # card never allows more than was meant.
        out += rows(("n", "denyAction"), ("r", "denyReason"))
        if question.get("local_address"):
            out.append((t("allowAddressAlways"), "", ("address",)))
        elif question.get("mcp") and question.get("purpose") != "mcp_change":
            out.append((t("allowTool"), "", ("mcp_allow",)))
        elif question.get("devices"):
            out.append((t("devicesTrustHere"), "", ("answer", "t")))
        return out + self.for_good()

    def for_good(self) -> list[tuple]:
        """What the window has in its menu "Always...", as the engine said it with the card."""
        t, call, project = self.words, self.call, re.split(r"[\\/]", self.folder.rstrip("\\/"))[-1]
        if self.kind != "tool_confirm" or self.question.get("same_call"):
            return []
        own = re.fullmatch(r"chat-\d{8}-\d{6}-[0-9a-f]{6}", project)  # a folder made for one chat is no project
        rule, rows = exact(", ".join(call.get("always") or [])).replace("\n", " "), []
        if rule:
            rows.append((t("alwaysAnywhere", rule=rule), "everywhere") if own else (t("alwaysInProject", rule=rule, project=one_line(project)), "project"))
        elif not own:
            rows += [(t("alwaysInProject", rule=exact(one), project=one_line(project)), where) for one, where in zip(call.get("files") or [], ("file", "folder"))]
        if call.get("looks"):
            rows.append((t("alwaysLooks"), "looks"))
        return [(t("askAlways", what=what), "", ("allow_lasting", where)) for what, where in rows]

    def lasting(self, options) -> tuple | None:
        """The answer that holds longer than this once: its words say what it opens, neither less nor more. None: there is none. "Any command"
        is never offered here: that is the mode of rights, where it is seen all the time."""
        t, name, mcp = self.words, str(self.call.get("name") or ""), self.question.get("mcp") or {}
        said = one_line(options.get("a"))  # the engine's own words
        if self.kind in OUT:
            return (t(OUTSIDE[name]) if name in OUTSIDE else said[:1].upper() + said[1:], t("askEveryChat"), ("answer", "a")) if name in OUTSIDE or said else None
        if self.kind != "tool_confirm" or self.question.get("purpose") in ("mcp_change", "chat_talk"):
            return (said[:1].upper() + said[1:], "", ("answer", "a")) if said else None
        if address := one_line(self.question.get("local_address")):
            return t("askAllowAddress", address=address), "", ("answer", "a")
        if name in ("run_command", "terminal_run"):
            if allow := self.call.get("allow"):
                return t("askAllowSuch"), exact(", ".join(allow)).replace("\n", " "), ("allow_here",)
            return (t("askAllowThis"), "", ("allow_here",)) if self.call.get("same") else None
        if name in EDITS:
            return t("askAllowEdits"), t("askInProject"), ("accept_edits",)
        if name == "create_directory":
            return t("askAllowFolders"), "", ("answer", "a")
        return (t("askAllowTool", tool=self.tool()), "", ("answer", "a")) if mcp.get("tool") else None

    @staticmethod
    def review(accepted) -> str:
        return json.dumps({"accept": list(accepted), "note": ""})

    def tool(self) -> str:
        mcp = self.question.get("mcp") or {}
        return self.steps.tool(f"mcp__{mcp['server']}__{mcp['tool']}" if mcp.get("tool") else str(self.call.get("name") or ""))

    # The keys ----------------------------------------------------------------------------------------------------------------
    def press(self, key: Key, now: float) -> tuple | None:
        """What is to be done: ("answer", value), ("allow_here",), ("allow_lasting", where), ("server", action), ("accept_edits",), ("mcp_allow",), ("address",), ("stop",), ("before",);
        ("draft", keys) for the message, no word of which is lost; None: nothing, or what this card does itself."""
        if key.name == "pgup" and not (self.at and self.field is None):
            return "before",
        if self.field is not None:
            return self.write(key, now)
        if key.name == "esc":
            return ("stop",)
        did = self.taken(key, now)
        if did is not None:
            return self.choose(self.choices[did][2]) if isinstance(did, int) else did
        move = {"up": -1, "down": 1, "pgup": -self.page, "pgdn": self.page, "home": -self.end, "end": self.end}.get(key.name, self.page if key.text == " " else None)
        if move is not None:
            self.at = max(0, min(self.end, self.at + move))
        return None

    def choose(self, act: tuple) -> tuple | None:
        if act[0] == "write":
            self.field, self.since, self.hand, self.chosen = Field(), 0.0, Hand(), None
            return None
        if act[0] == "pieces":
            self.piece, self.at, self.chosen = 0, 0, None
            self.choices = [(self.words("askTakeOne"), "", ("piece", True)), (self.words("askLeaveOne"), "", ("piece", False))]
            return None
        if act[0] == "piece":
            self.accepted += [self.piece] if act[1] else []
            if self.piece + 1 == len(self.question["hunks"]["items"]):
                return "answer", self.review(self.accepted)
            self.piece, self.at, self.chosen = self.piece + 1, 0, None
            return None
        return act

    def write(self, key: Key, now: float) -> tuple | None:
        """The answer in words. What goes on being typed since before the question goes on into the message."""
        if self.chosen is not None:
            return ("draft", [key]) if key.name in WRITES else None
        if key.name == "esc":
            if not self.choices:
                return ("stop",)
            self.field = None
            return None
        writes = not self.field.text and self.hand.writes(now)
        if writes and key.name in WRITES:
            return "draft", [key]
        if key.name == "tab" and not writes and now - self.since >= READ and not self.choices:
            return "answer", ""
        if key.name in ("text", "paste") or self.field.text:
            if self.field.press(key, max(8, self.room - 3)) == "send" and self.field.text.strip():
                self.chosen = -1
                return "answer", self.field.text.strip()
        return None

    # On the screen --------------------------------------------------------------------------------------------------------------
    room = 80

    def lines(self, room: int, rows: int, now: float | None = None) -> tuple[list, tuple | None]:
        """All of it in a window of so many lines, and where the cursor stands (None: there is nothing to write)."""
        self.room, self.now = room, self.now if now is None else now
        most = max(4, rows - 1)
        for tight in range(3):
            head, body, foot, cursor = self.parts(room, tight, most)
            free = most - len(head) - len(foot)
            if free >= min(len(body), 6):
                break
        free = max(1, free)
        self.end, self.page = max(0, len(body) - free), max(1, free - 1)
        self.at = min(self.at, self.end)
        shown = body[self.at:self.at + free]
        lines = [*head, *shown, *foot]
        if self.end and (told := next((number for number, line in enumerate(foot) if line is self.told), None)) is not None:
            foot_at = len(head) + len(shown) + told
            cut = [piece for piece in self.told if piece[1] == "y"]  # what is not here at all is told with it
            lines[foot_at] = cut_line([("  ", ""), (self.words("askSeen", begin=self.at + 1, end=self.at + len(shown), count=len(body)), "y"), *([(". ", "y")] if cut else []), *cut], room)
        over = max(0, len(lines) - most)
        lines = lines[over:]
        return lines, (len(lines) - len(foot) + cursor[0], cursor[1]) if cursor else None

    told = None  # the line that says how much of what is asked about is seen

    def parts(self, room: int, tight: int, most: int) -> tuple[list, list, list, tuple | None]:
        """tight: how little room there is: 0 all of it; 1 without the empty lines; 2 only what is needed to answer."""
        t, gap = self.words, [[]] if not tight else []
        head = [row([(self.title(), "yb")], [(self.about(), "d")], room), *gap]
        inner = room - 2
        if tight < 2:
            if purpose := one_line((self.call.get("args") or {}).get("description")) if self.kind != "text" else "":
                head += [*self.inside(wrap([(t("askWhy", text="") if t("askWhy", text="x").endswith("x") else "", "d"), (purpose, "")], inner)), *gap]
            if note := one_line(self.question.get("note")):
                head += [*self.inside(wrap([(t("parentLeftToYou") + ": ", "d"), (note, "")], inner)), *gap]
        body = self.inside(self.body(inner))
        seen = self.seen(inner)
        # The line that says whether all of it is seen; it is there too when a card without one has more than the window holds.
        foot = [*gap, cut_line([("  ", ""), *seen], room)] if seen and (tight < 2 or len(body) > 1) else [[("", "")]] if len(body) > max(4, most - 9 - len(self.choices)) else []
        self.told = foot[-1] if foot else None
        if self.question.get("deadline") and tight < 2:
            left = max(0, round(self.question["deadline"] - self.now))
            foot.append(cut_line([("  ", ""), (t("questionDeadline", time=f"{left // 60}:{left % 60:02d}"), "d")], room))
        foot += gap
        cursor = None
        if self.field is not None:
            lines, place, above, below = self.field.draw(max(1, room - 3), max(1, min(8, most // 3)))
            if self.question.get("secret"):
                lines = [[("•" * width(said(line)), "")] for line in lines]
            foot.append(rule(room, t, above))
            cursor = (len(foot) + place[0], place[1] + 2)
            foot += [[("› " if not number else "  ", "g"), *line] for number, line in enumerate(lines)]
            foot.append(rule(room, t, below, True))
        else:
            answers = self.answers(room, tight)
            if len(answers) > most - 5:  # no room for all of them: they are scrolled with the rest
                body, answers = body + gap + answers, []
            foot += answers + gap
            if self.draft.strip() and tight < 2:
                foot += [cut_line([("  ", ""), (t("askDraft", text=one_line(self.draft)), "d")], room), *gap]
            foot.append(rule(room))
        foot.append(self.hints(room))
        return head, body, foot, cursor

    @staticmethod
    def inside(lines) -> list:
        return [[("  ", ""), *(At(piece.column + 2) if isinstance(piece, At) else piece for piece in line)] if line else [] for line in lines]

    def title(self) -> str:
        t, question, purpose = self.words, self.question, self.question.get("purpose")
        if self.kind == "text":
            return t("denyReason") if purpose == "deny_reason" else t("shownAsks", name=one_line(question.get("shown_name"))) if question.get("shown") else t("agentQuestion")
        if self.kind == "hunks":
            return t("hunkTitle")
        if purpose == "mcp_change" and question.get("mcp"):
            return t("mcpChanged", name=self.tool())
        plain = self.kind in ("tool_confirm", "confirm", *OUT) and not question.get("plan")
        return t("askTitle") if plain or not self.view.get("title") else one_line(self.view["title"])

    def about(self) -> str:
        """At the right edge: what kind of thing it is, and who asks."""
        t, name = self.words, str(self.call.get("name") or "")
        key = "askOutside" if self.kind in OUT else {"run_command": "askCommand", "terminal_run": "askCommand", "write_file": "askWrite", "delete_file": "askDelete",
                                                         "create_directory": "askFolderNew"}.get(name) or ("askEdit" if name in EDITS else "")
        parts = [t(key) if key else self.tool() if self.question.get("mcp") or self.kind in ("tool_confirm", "confirm") and name and not self.question.get("plan") else ""]
        if agent := one_line(self.question.get("subagent_name")):
            parts.append(t("askSubagent", name=agent))
        return ", ".join(filter(None, parts))

    def body(self, room: int) -> list:
        """What is asked about, whole."""
        question, view, out = self.question, self.view, []
        if self.kind == "text":
            return wrap([(self.words("denyReasonAsk") if question.get("purpose") == "deny_reason" else clean(question.get("message")).strip().replace("\n", " \n "), "")], room) \
                if "\n" not in str(question.get("message") or "").strip() else [line for part in clean(question["message"]).strip().split("\n") for line in wrap([(part, "")], room)]
        if self.kind == "hunks":
            data = question.get("hunks") or {}
            items = data.get("items") or []
            shown = items if self.piece is None else items[self.piece:self.piece + 1]
            place = [] if self.piece is None else [(self.words("askPiece", number=self.piece + 1, count=len(items)), "d")]
            out.append(row([(self.steps.name(data.get("path") if data.get("path") != "apply_patch" else ""), "b")], place or counted(shown), room))
            for number, item in enumerate(shown):
                out += ([[]] if number else []) + changed([item.get("header") or "", *(item.get("lines") or [])], room)
            return out
        if question.get("plan"):
            return Answer(room).feed(clean(question["plan"]), whole=True)
        first = len(view.get("rows") or []) - int(view.get("args") or 0)
        name = str(self.call.get("name") or "")
        for number, (key, value) in enumerate(view.get("rows") or []):
            value = str(value)
            if key == "$":
                out += [line for part in exact(CUT.sub("", self.command())).split("\n") for line in whole(part, room)]
            elif number >= first or not (value == name or value.replace("\\", "/") == self.folder.replace("\\", "/")):
                if view.get("diff") and len(value.split("\n")) == 1:  # the file an edit is of
                    marks = [line[:1] for line in view["diff"]]
                    counts = [piece for piece in ((f"+{marks.count('+')}", "g") if "+" in marks else None, (" ", "") if {"+", "-"} <= set(marks) else None, (f"−{marks.count('-')}", "r") if "-" in marks else None) if piece]
                    out.append(row([(self.steps.name(value), "b")], counts, room))
                    continue
                key = one_line(key)
                for at, part in enumerate(exact(value).split("\n")):
                    lead = f"{key}: " if not at else " " * (width(key) + 2)
                    lead = lead if width(lead) < room // 2 or not at else "  "
                    out += [[(lead, "d"), *line] if not wrapped else [(" " * min(width(lead), room // 2), ""), *line] for wrapped, line in enumerate(whole(part, max(4, room - width(lead))))]
        if view.get("diff"):
            out += changed(view["diff"], room)
        if question.get("change_lines"):
            out += changed(question["change_lines"], room)
        for note in view.get("notes") or [] if name not in COMMANDS or self.kind != "tool_confirm" else []:
            out += ([[]] if out else []) + wrap([(clean(note), "d" if out else "")], room)
        return out or wrap([(clean(question.get("message")), "")], room)

    def command(self) -> str | None:
        """As it will be run. The engine sends a very long one beside its beginning, which is all that the window's card has room for."""
        return self.view.get("command") or next((str(value) for key, value in self.view.get("rows") or [] if key == "$"), None)

    def seen(self, room: int) -> list:
        """Under it: where it will be done, and whether all of it is seen. That is said in any window: of a long folder the end stands there."""
        t, args = self.words, self.call.get("args") or {}
        command = self.command()
        if command is None:
            return []
        folder = one_line(args.get("cwd") or "")
        folder = self.folder if folder in ("", ".") else folder if re.match(r"[/~\\]|\w:", folder) else f"{self.folder.rstrip('/')}/{folder}"
        cut = CUT.search(command)
        told = t("askCut", count=self.words.number(int(cut[1]))) if cut else t("askWhole", lines=t.count("layerLines", len(command.replace("\r\n", "\n").split("\n"))))
        free = room - width(told) - width(t("askFolder", folder="")) - 1
        folder = at_home(folder)
        return [*([(t("askFolder", folder=cut_begin(folder, free)) + " ", "d")] if free > 8 else []), (told, "y" if cut else "d")]

    def answers(self, room: int, tight: int) -> list:
        longest = max(width(label) for label, _note, _act in self.choices)
        column = 5 + (longest if longest <= 32 else max((width(label) for label, note, _act in self.choices if note), default=0)) + 6
        out = []
        for number, (label, note, _act) in enumerate(self.choices):
            lead = [("  ", ""), self.sign(number), ("  ", "")]
            if note and not tight and 5 + width(label) + 2 <= column and column + min(width(note), PILLAR) <= room:
                out += beside([*lead, (label, "")], note, column, room)
            elif tight:
                out.append(cut_line([*lead, (label, ""), *([("  " + note, "d")] if note else [])], room))
            else:
                out += wrap([(label, ""), *([("  " + note, "d")] if note else [])], room, lead, [("     ", "")])
        return out

    def hints(self, room: int) -> list:
        t = self.words
        if self.chosen is not None:
            return hint([t("askSent")], room)
        if self.hurried and self.now - self.hurried < TOO_SOON:
            return cut_line([(t("askTooSoon"), "y")], room)
        if self.field is not None:
            reason = self.question.get("purpose") == "deny_reason"
            skip = [] if self.choices else [t("askKeyNoReason") if reason else t("askKeySkip")]
            return hint([t("askKeySend") if reason else t("askKeyAnswer"), *skip, t("askKeyBack") if self.choices else t("askKeyBefore"), *([] if self.choices else [t("askKeyStop")])], room)
        return hint([t("askPress", digits=self.digits()), *([t("askKeyScroll")] if self.end else []), t("askKeyBefore"), t("askKeyStop")], room)


class Pick(Digits):
    """A question of the console's own: answered with a digit too, and by Esc with a no."""
    def __init__(self, words, title: str, text: str, choices: list[tuple], back=lambda: None, now: float = 0.0, hand: Hand | None = None):
        """choices: [(its words, what stands beside them, what it does)]. back(): Esc. now: when it is first shown, if it comes by itself; to an
        act of the user's a moment ago it is answered at once."""
        super().__init__(words, now, hand)
        self.title, self.text, self.choices, self.back = title, text, choices, back

    def press(self, key: Key, now: float) -> tuple | bool:
        """Whether it is answered; ("draft", keys) for the message."""
        did = self.taken(key, now)
        if key.name == "esc" or isinstance(did, int):
            (self.back if key.name == "esc" else self.choices[did][2])()
            return True
        return did or False

    def lines(self, room: int, rows: int) -> tuple[list, None]:
        column = 5 + max(width(label) for label, *_ in self.choices) + 4
        text = wrap([(self.text, "")], room - 2) if self.text else []
        head = [cut_line([(self.title, "yb")], room), [], *([[("  ", ""), *line] for line in text] + [[]] if text else [])]
        foot = [[], rule(room), hint([self.words("askPress", digits=self.digits()), self.words("askKeyEsc")], room)]
        answers = [beside([("  ", ""), self.sign(number), ("  ", ""), (label, "")], note if column + min(width(note), PILLAR) <= room else "", column, room) for number, (label, note, _act) in enumerate(self.choices)]
        if len(head) + sum(map(len, answers)) + len(foot) >= rows:  # a low window: one line for each, and the beginning of what stands beside it
            answers = [[cut_line(lines[0] + ([("…", "d")] if len(lines) > 1 else []), room)] for lines in answers]
        return [*head, *(line for lines in answers for line in lines), *foot][-max(1, rows - 1):], None


def beside(left: list, note: str, column: int, room: int) -> list[list]:
    """The words of an answer, and what is said of it at the column, whole: over as many lines as it needs."""
    first, *rest = wrap([(note, "d")], room - column) if note else [[]]
    return [cut_line([*left, *([At(column), *first] if first else [])], room), *([At(column), *line] for line in rest)]


def hint(parts: list[str], room: int) -> list:
    """The keys that work now, the most needed first; what has no room is left out whole."""
    out, at = [], 0
    for part in parts:
        if at and at + 3 + width(part) > room:
            break
        out.append(("   " if at else "", "")) if at else None
        out.append((part, "d"))
        at += (3 if at else 0) + width(part)
    return cut_line(out, room)


def rule(room: int, words=None, hidden: int = 0, below: bool = False) -> list:
    """The line over the field and under it; and how much of the message is out of sight there."""
    if not hidden:
        return [("─" * room, "d")]
    told = f"── {words('fieldBelow' if below else 'fieldAbove', lines=words.count('layerLines', hidden))} "
    return cut_line([(told + "─" * max(0, room - width(told)), "d")], room)


def whole(words: str, room: int) -> list:
    """A line of what will be run, with every sign of it; one that goes over the edge goes on after a mark."""
    out, first = [], True
    while True:
        free = room if first else room - 2
        fits = at = space = 0
        while fits < len(words) and at + width(words[fits]) <= free:
            at += width(words[fits])
            fits += 1
            space = fits if words[fits - 1] == " " else space
        if fits < len(words) and space > fits // 2:
            fits = space
        fits = max(fits, 1)
        out.append(([] if first else [("↳ ", "d")]) + ([(words[:fits], "")] if words else []))
        words, first = words[fits:], False
        if not words:
            return out


def counted(items) -> list:
    added, removed = (sum(int(item.get(key) or 0) for item in items) for key in ("added", "removed"))
    return ([(f"+{added}", "g")] if added else []) + ([(" ", "")] if added and removed else []) + ([(f"−{removed}", "r")] if removed else [])


def changed(lines: list[str], room: int) -> list:
    """The lines of a change with their numbers; those that only stand around are grey."""
    out, old, new = [], 1, 1
    size = max((len(number) for line in lines if (found := HUNK.match(line)) for number in (found[1], found[3])), default=2) + 1
    for line in lines:
        if found := HUNK.match(line):
            if out:
                out.append([("…", "d")])
            old, new = int(found[1]), int(found[3])
            continue
        mark, words = line[:1], clean(line[1:])
        number = old if mark == "-" else new
        out += [[(f"{number:>{size}} {mark if mark in '+-' and mark else ' '}  " if not over else " " * (size + 4), style := {"-": "r", "+": "g"}.get(mark, "d")), *([(piece[0][0], style)] if piece else [])]
                for over, piece in enumerate([[one for one in part if one[0] != "↳ "] for part in whole(words, max(4, room - size - 4))])]
        old, new = old + (mark != "+"), new + (mark != "-")
    return out
