"""The open chat as a terminal tells it: what is finished is printed once and stays (go_on), what is under way stands under it (under_way).

Between two pieces is one empty line; steps that follow each other stand close. A message the user wrote while the agent worked is told
when the agent has read it, at the place where the answer was then (steps.HEARD).
"""
from __future__ import annotations

import re

from sim_gui.services import turn_facts

from .markdown import Answer
from .steps import HEARD, SIGN, WAITS, Steps, looks, seen
from .text import clean, cut_line, one_line, row, wrap

WIDEST = 110  # cells of a line of words: a wider one is hard to follow with the eye, whatever the window has
LONG = 14   # lines of a message of the user's; a pasted log is not printed once more
LATEST = 6  # messages told of a chat that was there already, and steps of each of their answers
CLOSE = {"steps", "note"}  # pieces of these kinds stand close to one of their own
# A model's server that is gone is told once, however many blocks there are of it: tries of one request, the error, the turn begun again.
GAVE_UP, AGAIN, INSTEAD = "modelRetryGaveUp", "retryScheduled", {"retryScheduled", "fallbackStarted", "retryDropped"}
TRIES = re.compile(r"(\d+)/(\d+)")
OFFLINE = re.compile(r"connect(ion)?[ _]?(error|refused|reset|aborted|closed)|APIConnectionError|ConnectError|ConnectTimeout|ReadTimeout|timed? ?out|disconnected|peer closed|actively refused", re.I)
# Notices that something went wrong and somebody may have to act; the others only tell.
TROUBLE = ("retry", "mcpServer", "contextToo", "model", "step", "hook", "connection", "engine", "approvalTimed", "questionTimed", "answerCut", "lock", "secretsMissing", "secretWritten", "field",
           "fallback")


TAIL = 200  # signs of a text by which its place is found again
OF_THE_APP = {"compact_context"}  # steps that are the app's own work, and no turn of the agent's
FROM_THE_ENGINE = re.compile(r"^\[[^\]\d\s]+(?: [^\]\d\s]+)?\]\s+")  # "[System] ", as the engine marks its lines in each language (agent_sim/locales)
CLASS = re.compile(r"^(?:Planning failed: )?(?:[\w.]*(?:Error|Exception): )*(?=\S)")  # what Python calls it


def in_words(detail: str) -> str:
    """Why, as a person would say it: the name of an error in the code says nothing, and that nobody answers is said already."""
    detail = CLASS.sub("", detail)
    return "" if len(detail) < 60 and OFFLINE.match(detail) else detail


def told_later(blocks: list, number: int) -> bool:
    """Whether what follows says the same, and more."""
    block, after = blocks[number], blocks[number + 1:number + 3]
    if block.get("key") == GAVE_UP:
        return any(one.get("type") == "error" or one.get("key") in INSTEAD for one in after)
    return block.get("type") == "error" and any(one.get("key") in INSTEAD for one in after[:1])


class Story:
    def __init__(self, words, project: str = ""):
        self.words, self.steps = words, Steps(words, project)
        self.told = set()      # the messages told whole
        self.now = ""          # the answer that is being told
        self.at = 0            # how many of its blocks were told
        self.answer = None     # its open text: (the block's number, Answer)
        self.last = ""         # the kind of the piece printed last
        self.skipped = {}      # answers told from a later step on: {message: (that block, how many steps stand before it)}
        self.counts = {}       # answers told whole: {message: (how many of its blocks, the end of the text told last)}
        self.raw = ""          # the text of the answer that is being told, as it was written
        self.resumed, self.many = "", 0  # the answer that goes on after a stop; and how many blocks it had
        self.host = ""         # where the chat's model is
        self.agents = {}       # the chat's subagents, for the steps that wait for them
        self.time = None       # the clock of the day, for steps at work

    # What is finished ---------------------------------------------------------------------------------------------------
    def opens(self, chat: dict, most: int = LATEST) -> list[tuple]:
        """A chat that was there already is told from its last messages on. What of them the app has kept back (page_view.py) and is told here:
        [(message, the number of its step)]."""
        rows = [row for row in chat["messages"] if row["role"] != "steering" or not row.get("pending")]
        begins = [number for number, message in enumerate(rows) if message["role"] == "user" and not message.get("automatic")]
        first = next((number for number in reversed(begins) if len(rows) - number >= min(most, len(rows))), 0) if begins else max(0, len(rows) - most)
        self.told = {message["id"] for message in rows[:first]}
        wanted = []
        for message in rows[first:]:
            blocks = message.get("blocks") or []
            units = self.units(blocks, 0)
            if len(units) > 2 * LATEST:
                units, before = units[-LATEST:], len(units) - LATEST
                self.skipped[message["id"]] = (units[0][0], before)
            wanted += [(message["id"], number) for begin, end, _kind in units for number in range(begin, end) if "held" in blocks[number] and seen(blocks[number])]
        return wanted

    def begin(self, chat: dict) -> list:
        """The first pieces of such a chat."""
        first = sum(message["id"] in self.told for message in chat["messages"])
        out = [self.piece("earlier", lambda room: wrap([(self.words("consoleEarlier", messages=self.words.count("messagesCount", first)), "d")], room))] if first else []
        return out + self.go_on(chat)

    def go_on(self, chat: dict) -> list:
        """What is finished since the last time, as pieces for Screen.print."""
        out, meanwhile, again = [], [], (chat.get("retry") or {}).get("message")
        self.host = re.sub(r"//[^/@]*@", "//", str((chat.get("options") or {}).get("ollama_host") or ""))
        for message in chat["messages"]:
            if message["id"] in self.told and message["role"] == "assistant" and not message.get("complete") and message["id"] in self.counts:
                self.goes_on(message)
            if message["id"] in self.told:
                continue
            if message["role"] == "assistant":
                over = bool(message.get("complete")) and message["id"] != again  # else it goes on in a moment, by itself
                out += self.answered(message, meanwhile, over)
                if not over:
                    break
                self.told.add(message["id"])
                self.counts[message["id"]] = len(message.get("blocks") or []), self.raw
                out += self.heard(meanwhile, len(meanwhile))  # its turn was over before it read them: they begin the next one
            elif message["role"] == "steering":
                if not message.get("pending"):
                    meanwhile.append(message)
            else:
                out += self.said(message)
                self.told.add(message["id"])
        return out

    def goes_on(self, message: dict) -> None:
        """An answer that was cut off and told so far is taken up again (Bridge.continue_last): what comes now is told after it."""
        count, raw = self.counts.pop(message["id"])
        self.told.discard(message["id"])
        self.now, self.at, self.answer, self.raw, self.resumed, self.many = message["id"], count, None, raw, message["id"], 0
        blocks = message.get("blocks") or []
        self.at = min(self.at, len(blocks))
        if raw and self.at and blocks[self.at - 1].get("type") == "content":
            self.at -= 1  # it may go on in the same block

    def heard(self, meanwhile: list, count: int) -> list:
        out = []
        for message in meanwhile[:count]:
            out += self.said(message)
            self.told.add(message["id"])
        del meanwhile[:count]
        return out

    def piece(self, kind: str, lines):
        gap = [[]] if self.last and not (kind == self.last and kind in CLOSE) else []
        self.last = kind
        return lambda room: gap + lines(min(room, WIDEST))

    def answered(self, message: dict, meanwhile: list, whole: bool) -> list:
        """meanwhile: what the user wrote while this answer was under way, and the agent has it by now. whole: nothing more comes of it."""
        blocks, out = message.get("blocks") or [], []
        if self.now != message["id"]:
            self.now, (self.at, before), self.answer, self.raw = message["id"], self.skipped.pop(message["id"], (0, 0)), None, ""
            if before:
                out.append(self.piece("steps", lambda room: wrap([(self.words("consoleSteps", steps=self.words.count("stepsCount", before)), "d")], room, [("· ", "d")])))
        self.at = min(self.at, len(blocks))  # a step that broke off is begun again, and what it had written is no answer any more
        if self.resumed == message["id"]:
            if len(blocks) < self.many:  # the part before the stop and the one after it are one text now
                joined = next((number for number in reversed(range(len(blocks))) if self.raw and self.raw in str(blocks[number].get("text") or "")), None)
                self.at, self.answer = (self.at, self.answer) if joined is None else (joined, None)
            self.many = len(blocks)
        units = self.units(blocks, self.at)
        for number, (first, end, kind) in enumerate(units):
            over = whole or number < len(units) - 1
            if kind == "content":
                out += self.text(str(blocks[first].get("text") or ""), first, over)
                if not over:
                    return out
            elif kind == HEARD:  # one of them may bring several messages: the last one brings what is left
                out += self.heard(meanwhile, 1 if any(later[2] == HEARD for later in units[number + 1:]) else len(meanwhile))
            elif any(block.get("state") == "running" for block in blocks[first:end]) or (kind in ("looks", "error") or blocks[first].get("group") or blocks[first].get("key") == AGAIN) and not over:
                return out  # it is under way, or what comes next says more of it
            else:
                out.append(self.piece("steps" if kind in ("looks", "tool") else "note", lambda room, rows=blocks[first:end], kind=kind: self.unit(rows, kind, room)))
            self.at = end
        if whole:
            self.at = len(blocks)
            out += self.ended(message)
        return out

    @staticmethod
    def units(blocks, start) -> list[tuple]:
        """What has a place of its own among the blocks: (first, end, kind). Steps that only look, one after another, are one."""
        out = []
        for number in range(start, len(blocks)):
            block = blocks[number]
            if not seen(block) or told_later(blocks, number):
                continue
            kind = "looks" if looks(block) else HEARD if block.get("name") == HEARD else block.get("type")
            if kind == "looks" and out and out[-1][2] == "looks":
                out[-1] = (out[-1][0], number + 1, kind)
            else:
                out.append((number, number + 1, kind))
        return out

    def text(self, text: str, number: int, over: bool) -> list:
        if self.answer is None or self.answer[0] != number or self.answer[1].at > len(text):
            self.answer = (number, Answer(80))
            if self.raw and (at := text.rfind(self.raw)) >= 0:  # the part before a stop, which it goes on from
                self.answer[1].at, self.answer[1].began = at + len(self.raw), True
        answer = self.answer[1]
        before = answer.state()
        lines = answer.feed(text, over)
        self.raw = text[max(0, answer.at - TAIL):answer.at] or self.raw
        if not lines:
            return []
        told = text[:answer.at]
        begun = before["began"]

        def lines(room):
            again = Answer(min(room, WIDEST))
            again.__dict__.update(before)
            return again.feed(told, whole=True)
        if begun:  # it goes on, and says itself where an empty line is due
            self.last = "text"
            return [lines]
        return [self.piece("text", lines)]

    # One piece ----------------------------------------------------------------------------------------------------------
    def unit(self, blocks: list[dict], kind: str, room: int) -> list:
        """The lines of some steps, a notice or an error."""
        if kind == "looks":
            blocks = [block for block in blocks if looks(block)]
            said, went = self.steps.together(blocks)
            running = any(block.get("state") == "running" for block in blocks)
            return [self.sign("y" if running else "r" if went and went[0][1] == "r" else "d", said, went, room, running)]
        block = blocks[0]
        if kind == "tool":
            sign, said, went, lines = self.steps.line(block)
            if block.get("state") == "running":
                went = went or self.steps.going(block, self.time, self.agents)
            return [self.sign(sign, said, went, room, block.get("state") == "running"), *(cut_line(line, room) for line in lines)]
        if kind == "error":
            return self.error(block, room)
        if kind == "check":
            return self.check(block, room)
        return self.notice(block, room)

    @staticmethod
    def sign(style, said, went, room, running=False) -> list:
        return row([(WAITS if running else SIGN, style), (" ", ""), *said], went, room)

    def notice(self, block: dict, room: int) -> list:
        key, detail = str(block.get("key") or ""), in_words(clean(block.get("detail")).strip())
        if key == AGAIN and (tries := TRIES.match(detail)):
            return wrap([(self.words("consoleRetried", attempt=tries[1], attempts=tries[2]), "")], room, [("!", "y"), (" ", "")], [("  ", "")])
        text = self.words(key, **(block.get("params") or {})) if key and self.words.has(key) else FROM_THE_ENGINE.sub("", clean(block.get("text")).strip())
        bad = key.startswith(TROUBLE)
        said = [(" ".join(text.split()), "" if bad else "d")] + ([(". " if text[-1:] not in ".!?:" else " ", "d"), (one_line(detail, 300), "d")] if key and detail else [])
        return wrap(said, room, [("!" if bad else "·", "y" if bad else "d"), (" ", "")], [("  ", "")])

    def error(self, block: dict, room: int) -> list:
        """What happened, why, and what to do about it."""
        t, key = self.words, str(block.get("key") or "")
        detail = CLASS.sub("", one_line(block.get("detail") if key else block.get("text"), 400))
        if not key and OFFLINE.search(detail):
            key, detail = "consoleOffline", self.host or detail
        what = t(key) if key and t.has(key) else t("consoleModelFailed")
        out = wrap([(what, "")], room, [("✗", "r"), (" ", "")], [("  ", "")])
        if detail:
            out += wrap([(detail, "d")], room, [("  ", "")], [("  ", "")])
        if advice := self.advice(key):
            out += wrap([(advice, "")], room, [("  ", "")], [("  ", "")])
        return out

    def advice(self, key: str) -> str:
        return self.words(next(name for name in (f"consoleDo_{key}", "consoleDo_model") if self.words.has(name)))

    def check(self, block: dict, room: int) -> list:
        text = self.words(block["key"], **(block.get("params") or {})) if block.get("key") and self.words.has(block["key"]) else clean(block.get("text"))
        return wrap([(one_line(text), "")], room, [(SIGN, "g" if block.get("ok", True) else "r"), (" ", "")], [("  ", "")])

    def said(self, message: dict) -> list:
        """What the user wrote; what the app itself sent to the agent is only named."""
        t = self.words
        if message.get("automatic") or message.get("chat") or message.get("advice"):
            chat = message.get("chat") or {}
            key = "goalContinueLabel" if message.get("goal") else "checkFixLabel" if message.get("check") else "factsAskLabel" if message.get("facts") else "automaticMessage"
            text = t("consoleChatWrote", name=one_line(chat.get("title") or t("untitled"))) if chat else t(key)
            return [self.piece("note", lambda room: wrap([(text, "d")], room, [("·", "d"), (" ", "")], [("  ", "")]))]
        files = [one_line(row.get("path")) for row in message.get("attachments") or []] + [one_line(row.get("name")) for row in message.get("images") or []]
        text, scheduled = clean(message.get("text")).strip("\n"), message.get("scheduled")

        def lines(room):
            out = wrap([(t("scheduledMessage", name=one_line(scheduled)), "d")], room, [("· ", "d")], [("  ", "")]) if scheduled else []
            rows = text.split("\n")
            for number, line in enumerate(rows[:LONG]):
                out += wrap([(line, "")], room, [("›" if not number else " ", "g"), (" ", "")], [("  ", "")])
            if len(rows) > LONG:
                out.append([("  " + t("stepMoreLines", lines=t.count("layerLines", len(rows) - LONG)), "d")])
            return out + (wrap([("+ " + ", ".join(files), "d")], room, [("  ", "")], [("    ", "")]) if files else [])
        return [self.piece("user", lines)]

    def ended(self, message: dict) -> list:
        """Under an answer: how long it took and what it cost, and what the app itself knows of it that is no good news. Nothing under what the app
        did by itself: files put back, the conversation compacted."""
        t, out, usage = self.words, [], message.get("usage") or {}
        if not message.get("cancelled") and not message.get("interrupted") and (blocks := message.get("blocks") or []) and all(block.get("type") == "notice" or block.get("name") in OF_THE_APP for block in blocks):
            return []
        if facts := message.get("facts"):
            told = turn_facts.said(facts, t.language)
            if told["level"] != "ok":
                out.append(self.piece("note", lambda room: wrap([(one_line(told["text"])[2:], "")], room, [("!", "y"), (" ", "")], [("  ", "")])))
        parts = [t("consoleStopped" if message.get("cancelled") else "answerCutOff" if message.get("interrupted") else "done")]
        if message.get("elapsed"):
            parts.append(t.took(message["elapsed"]))
        if usage.get("written"):
            parts.append(t.tokens(usage["written"]))
        if usage.get("cost"):
            parts.append(f"${t.number(usage['cost'], 4)}")
        out.append(self.piece("end", lambda room: wrap([(", ".join(parts), "d")], room)))
        return out

    # What is under way ----------------------------------------------------------------------------------------------------
    def under_way(self, chat: dict, room: int) -> list:
        """The lines under the printed ones: the end of the text that is being written, the steps at work, and what the user has added and the
        agent has not read yet."""
        out, last = [], self.last

        def put(kind, lines):
            nonlocal last
            if lines and (last and not (kind == last and kind in CLOSE)) and lines[0]:
                out.append([])
            out.extend(lines)
            last = kind if lines else last
        message = next((one for one in reversed(chat["messages"]) if not one.get("pending")), {})
        if message.get("role") == "assistant" and message["id"] not in self.told:
            blocks = message.get("blocks") or []
            start = self.at if self.now == message["id"] else 0
            for first, end, kind in self.units(blocks, start):
                if kind == HEARD or blocks[first].get("key") == AGAIN and chat.get("retry"):  # the line under it counts the seconds
                    continue
                if kind == "content":
                    text = str(blocks[first].get("text") or "")
                    answer = self.answer[1] if self.answer and self.answer[0] == first and self.answer[1].at <= len(text) else Answer(room)
                    if not answer.at and self.raw and (at := text.rfind(self.raw)) >= 0:
                        answer.at, answer.began = at + len(self.raw), True
                    answer.room = room
                    put("text", answer.open(text))
                else:
                    put("steps" if kind in ("looks", "tool") else "note", self.unit(blocks[first:end], kind, room))
        for waiting in chat["messages"]:
            if waiting["role"] == "steering" and waiting["id"] not in self.told:
                put("waiting", wrap([(one_line(waiting.get("text"), 200), "")], room, [("›", "y"), (" ", "")], [("  ", "")]) +
                    [[("  " + self.words("consoleNotRead"), "d")]])
        return out
