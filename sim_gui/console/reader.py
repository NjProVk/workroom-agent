"""The whole conversation on the terminal's other screen, with every step opened: what it was given and what it brought back. Reached by
Ctrl+O, and by PgUp from a question, to see what led to it.

A long chat is drawn from its end as far as somebody goes back in it, and the words of its older steps, which the app keeps until they are
asked for (page_view.py), are asked for when they come into sight.
"""
from __future__ import annotations

from .asking import hint, rule, whole
from .keys import Key, latin
from .markdown import Answer
from .steps import COMMANDS, DELEGATES, EDITS, HEARD, OF_A_SUBAGENT, Steps, looks
from .story import WIDEST, Story
from .text import clean, cut, cut_line, exact, one_line, row, wrap

MOST, LONGEST = 1500, 2000  # lines of one step's words, and signs of one line


class Reader:
    def __init__(self, talk, chat: dict, message: str = ""):
        """message: the one it is opened at; "": its end."""
        self.talk, self.words, self.back, self.page, self.sought = talk, talk.words, 0, 10, message
        self.steps, self.told = {}, {}      # the words that came: {(message, number): the step}; the lines of a message: {message: (what they were made of, lines)}
        self.asked, self.folder = set(), chat.get("project") or ""

    def news(self, _event) -> None:
        pass  # the chat is read from the talk with each drawing

    def press(self, key: Key) -> str | None:
        name = key.name
        if name in ("esc", "ctrl-o", "ctrl-c", "ctrl-d", "left") or name == "text" and latin(key.text) == "q":
            return "close"
        move = {"up": 1, "down": -1, "pgup": self.page, "pgdn": -self.page, "home": 10 ** 9, "end": -10 ** 9, "ctrl-u": self.page // 2, "ctrl-d": -self.page // 2}.get(name)
        if name == "text" and key.text == " ":
            move = -self.page
        if move:
            self.back = max(0, self.back + move)
        return None

    def lines(self, columns: int, rows: int) -> tuple[list, None]:
        chat, room, height = self.talk.chats.open or {"messages": []}, min(columns, WIDEST), max(1, rows - 4)
        self.page = max(1, height - 2)
        out, seen = [], []
        if self.sought:
            after = [self.message(message, room) for message in chat["messages"][next((number for number, one in enumerate(chat["messages"]) if one["id"] == self.sought), len(chat["messages"])):]]
            self.back, self.sought = max(0, sum(len(lines) + 1 for lines in after if lines) - 1 - height), ""
        for message in reversed(chat["messages"]):
            lines = self.message(message, room)
            out = lines + ([[]] if lines and out else []) + out
            if len(out) - self.back - height < len(lines) and len(out) > self.back:
                seen.append(message)
            if len(out) >= self.back + height:
                break
        self.back = max(0, min(self.back, len(out) - height))
        for message in seen:
            self.want(chat, message)
        shown = out[max(0, len(out) - self.back - height):len(out) - self.back]
        shown += [[]] * (height - len(shown))
        below = self.words("readerBelow", lines=self.words.count("layerLines", self.back)) if self.back else ""
        head = row([(one_line(chat.get("title")) or self.words("untitled"), "b")], [(self.words("readerTitle"), "d")], room)
        return [head, rule(room), *(cut_line(line, columns) for line in shown), rule(room),
                row(hint([self.words("readerKeys"), self.words("readerBegin"), self.words("askKeyEsc")], room), [(below, "d")], room)], None

    def want(self, chat: dict, message: dict) -> None:
        """The words of its steps that the app has kept back."""
        for number, block in enumerate(message.get("blocks") or []):
            key = message["id"], number
            if "held" in block and key not in self.asked and block.get("name") not in ("planning", "todo_write"):
                self.asked.add(key)

                def came(result, refused, key=key):
                    if not refused:
                        self.steps[key] = result
                        self.told.pop(key[0], None)
                self.talk.ask("chat_step", came, id=chat["id"], message_id=message["id"], index=number)

    # A message whole ---------------------------------------------------------------------------------------------------------
    def message(self, message: dict, room: int) -> list:
        mark = room, bool(message.get("complete")), bool(message.get("pending"))
        if message["role"] != "assistant" or message.get("complete"):  # else it is still being written
            kept = self.told.get(message["id"])
            if kept and kept[0] == mark:
                return kept[1]
        lines = self.answer(message, room) if message["role"] == "assistant" else self.said(message, room)
        self.told[message["id"]] = mark, lines
        return lines

    def said(self, message: dict, room: int) -> list:
        if message.get("automatic") or message.get("chat"):
            return [line for piece in Story(self.words, self.folder).said(message) for line in piece(room)]
        out = []
        for number, line in enumerate(clean(message.get("text")).strip("\n").split("\n")):
            out += wrap([(line, "")], room, [("›" if not number else " ", "g"), (" ", "")], [("  ", "")])
        return out

    def answer(self, message: dict, room: int) -> list:
        story, steps, out = Story(self.words, self.folder), Steps(self.words, self.folder), []
        for number, block in enumerate(message.get("blocks") or []):
            block, kind, name = self.steps.get((message["id"], number), block), block.get("type"), block.get("name")
            if name in ("planning", "todo_write", HEARD):
                continue
            if kind == "content":
                lines = Answer(room).feed(str(block.get("text") or ""), whole=True)
            elif kind == "thinking":
                lines = [[(self.words("thinking"), "d")], *(line for part in clean(block.get("text")).strip().split("\n") for line in wrap([(part, "d")], room, [("  ", "")], [("  ", "")]))] \
                    if str(block.get("text") or "").strip() else []
            elif kind == "tool" and looks(block):
                said, went = steps.together([block])
                lines = [story.sign("y" if block.get("state") == "running" else "r" if went and went[0][1] == "r" else "d", said, went, room, block.get("state") == "running"), *self.brought(block, room)]
            elif kind == "tool":
                sign, said, went, changed = steps.line(block, MOST)
                lines = [story.sign(sign, said, went, room, block.get("state") == "running"), *(changed if name in EDITS else self.inside(block, room))]
            else:
                lines = story.unit([block], kind, room)
            out += ([[]] if out and lines else []) + lines
        if message.get("complete"):
            story.last = "text"
            out += [line for piece in story.ended(message) for line in piece(room)]
        return out

    def inside(self, block: dict, room: int) -> list:
        """What the step was given, and what it brought back."""
        args, name, out = block.get("args") or {}, str(block.get("name") or "").rsplit("__", 1)[-1], []
        if name in COMMANDS:
            for number, line in enumerate(exact(args.get("cmd_command") or args.get("command")).split("\n")):
                out += wrap([(line, "")], room, [("  $ " if not number else "    ", "d")], [("    ", "")])
        elif name in DELEGATES:
            out += [line for part in clean(args.get("task") or args.get("message")).strip().split("\n") for line in wrap([(part, "")], room, [("  ", "")], [("  ", "")])]
        else:
            for key, value in args.items():
                value = value if isinstance(value, str) else repr(value)
                out += wrap([(f"{one_line(key)}: ", "d"), (one_line(value, 600), "")], room, [("  ", "")], [("    ", "")])
        return out + self.brought(block, room)

    def brought(self, block: dict, room: int) -> list:
        name = str(block.get("name") or "").rsplit("__", 1)[-1]
        if "held" in block:
            return [[("  …", "d")]]
        result = clean(OF_A_SUBAGENT.sub("", str(block.get("result") or "")) if name in DELEGATES else block.get("result")).strip("\n")
        if name in COMMANDS:  # its head repeats the command, and its end what stands at the right
            result = "\n".join(line for number, line in enumerate(result.split("\n")) if not (number < 40 and line.startswith(("$ ", "[cwd: ")) or line.startswith("[exit code: "))).strip("\n") \
                if result.startswith("$ ") else result
        rows = result.split("\n") if result.strip() else []
        out = [[("  ", ""), *((words, "d") for words, _style in part)] for line in rows[:MOST] for part in whole(cut(line, LONGEST), max(10, room - 2))]
        if len(rows) > MOST:
            out.append([("  " + self.words("stepMoreLines", lines=self.words.count("layerLines", len(rows) - MOST)), "d")])
        return out
