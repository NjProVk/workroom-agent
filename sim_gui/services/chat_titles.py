"""A chat's title, written by the model at the start of its first answer (Settings -> Agent):

    <chat_title>Build error on Windows</chat_title>

It is asked for with the user's own message, like everything the app adds to one, and never in a request
of its own: a server that holds one conversation would lose the chat's cache to it. The mark is taken out
while the answer streams, before the page gets a word of it. The engine's history keeps both the request
and the answer as they were, so the next request begins with this one, character for character.

The chat remembers whose its title is, "title_by": "words" (the beginning of the user's message, until
there is a better one), "model" or "user". A chat the app named itself (a goal, a schedule, a webhook, a
scheme's block, an import) has none, and its model is never asked.
"""
from __future__ import annotations

import re
import unicodedata

ASK = ("Begin your answer with the line <chat_title>…</chat_title>: two to six words in the user's language that say "
       "what this chat is about, without quotes or a full stop. Write it once and never mention it: the app takes the "
       "line out of your answer. No topic yet (only a greeting): leave the line out.")
ASKED_AT_MOST = 3
LONGEST = 60

OPEN, CLOSE = "<chat_title>", "</chat_title>"
INSIDE = 200  # a mark not closed after this many characters is ordinary text
MARK = re.compile(OPEN + "(.{0,%d}?)" % INSIDE + CLOSE, re.S | re.I)
# Where a mark begins, or may, at the end of what has come so far: every other "<" is the answer's own.
BEGINS = re.compile(OPEN + "|(?:" + "|".join(OPEN[:size] for size in range(len(OPEN) - 1, 0, -1)) + r")\Z", re.I)
FENCES = ("```", "~~~")
CODE = re.compile(r"^ {0,3}(`{3,}|~{3,})[^\n]*\n(?:.*?\n)??[ \t]{0,3}\1[`~]*[ \t]*$", re.S | re.M)
QUOTED = re.compile(r"[\"«“„]([^\"«»“”„]*)[\"»”“]\.?")
# What makes a message something other than the user's own words (Bridge.send_message).
NOT_TYPED = {"automatic", "scheduled", "goal", "check", "facts", "advice", "skill", "command"}
# Events after which the answer's text begins anew, as another block.
BLOCK_ENDS = {"thinking", "thinking_done", "tool_call", "tool_result", "cancelled", "error", "done"}


# -- The chat --------------------------------------------------------------------------------------
def wanted(session: dict) -> bool:
    """Whether the message just added asks for a title too. The first one does, sent again or changed
    as well; while the model leaves the title out, so do the next ones, three in all."""
    messages = session["messages"]
    asked = messages[-1] if messages else {}
    if asked.get("role") != "user" or str(asked.get("text") or "").startswith("/") or NOT_TYPED & asked.keys():
        return False
    if session.get("title_by") not in {"words", "model"}:
        return False
    if sum(row["role"] == "user" for row in messages) == 1:
        session.update(title_by="words", title_asks=0)
    if session["title_by"] != "words" or session.get("title_asks", 0) >= ASKED_AT_MOST:
        return False
    session["title_asks"] = session.get("title_asks", 0) + 1
    return True


def beginning(text: str) -> str:
    """The first name of a chat: its message's own words, and the code only when there is nothing else."""
    if CODE.search(text):
        words = " ".join(CODE.sub("\n", text).split())
        text = words or " ".join(line for line in text.split("\n") if not line.lstrip().startswith(FENCES))
    return text.replace("\n", " ")[:75]


def take(session: dict, title) -> bool:
    """The model's title, unless the chat has one already."""
    title = clean(title)
    if not title or session.get("title_by") != "words":
        return False
    session.update(title=title, title_by="model")
    return True


def rename(session: dict, title: str) -> None:
    """The user's own title stays for good; an emptied one leaves the chat to be named again."""
    session.update(title=title, title_by="user" if title else "words", title_asks=0)


def clean(text) -> str:
    """One plain line of at most sixty characters, or "" when no name is in it."""
    text = "".join(" " if unicodedata.category(sign)[0] == "C" and sign not in "\u200c\u200d" else sign for sign in str(text or ""))
    text = " ".join(re.sub(r"<[^>]*>|\*\*|`", "", text).split())
    text = re.sub(r"^(?:#+|[-*•])\s+", "", text)
    quoted = QUOTED.fullmatch(text)
    text = (quoted.group(1) if quoted else text).strip().rstrip(".…:;, ")
    if len(text) > LONGEST:
        text = (text[:LONGEST + 1].rpartition(" ")[0] or text)[:LONGEST].rstrip(".…:;, ")
    return text if any(sign.isalnum() for sign in text) else ""


def seen(messages) -> bool:
    """Whether a message of the conversation holds a mark: the model may write one again. The texts alone are looked
    through, not the pictures beside them."""
    for message in messages:
        parts = message.content if isinstance(message.content, list) else [message.content]
        texts = (part.get("text") if isinstance(part, dict) else part for part in parts)
        if any(isinstance(text, str) and OPEN in text for text in texts):
            return True
    return False


# -- The answer ------------------------------------------------------------------------------------
class TitleCutter:
    """Takes the marks out of a streamed answer. Only what may still turn out to be a mark is held
    back; a mark inside code is left as written. only_first: none was asked for, and only the one a text
    begins with is taken out."""

    def __init__(self, only_first=False):
        self.only_first = only_first
        self.alone = False  # the text that has just ended was a title and nothing else
        self.begin()

    def begin(self):
        self.held = ""
        self.line = ""  # the shown text's last line: how it begins, "" while it is blank
        self.ticks = 0  # and how many ` are in it
        self.fence = ""  # the code block it is in
        self.fresh = True  # nothing shown yet
        self.cut = self.skip = False  # a mark was taken out; the blank lines after it go too

    def events(self, kind, payload) -> list:
        """What the page gets for one event of the engine, as (kind, payload)."""
        if kind == "content":
            shown, titles = self.feed(str(payload or ""))
            return [*(("chat_title", title) for title in titles), *([("content", shown)] if shown else [])]
        if kind not in BLOCK_ENDS:
            return [(kind, payload)]
        # A stopped or broken answer: half a mark at its end is nobody's text.
        rest = "" if kind in {"cancelled", "error"} else self.held
        self.alone = self.cut and self.fresh and not rest.strip()
        self.begin()
        return [*([("content", rest)] if rest else []), (kind, split(payload)[0] if kind == "done" else payload)]

    def feed(self, text: str) -> tuple[str, list]:
        """(the text to show now, the titles that ended in it)."""
        text, self.held = self.held + text, ""
        shown, titles = [], []

        def show(piece):
            shown.append(piece)
            self.read(piece)
        while text:
            if self.skip:
                text = text.lstrip()
                self.skip = not text
                continue
            begins = BEGINS.search(text)
            before, sign, rest = (text[:begins.start()], "<", text[begins.start() + 1:]) if begins else (text, "", "")
            if before.strip() or not self.fresh:
                show(before)
                before = ""
            text = sign + rest
            if not sign:
                self.held = before  # only blank so far: shown with the first word, or gone with the mark
                break
            code = self.in_code() or self.only_first and not self.fresh
            mark = None if code else MARK.match(text)
            if mark:
                self.cut, self.skip = True, not self.line
                titles += filter(None, [clean(mark.group(1))])
                text = text[mark.end():]
            elif not code and may_open(text):
                self.held = before + text
                break
            else:
                show(before + sign)
                text = rest
        return "".join(shown), titles

    def read(self, piece: str) -> None:
        self.fresh = False
        for number, part in enumerate(piece.split("\n")):
            if number:  # the line before it has ended
                start = self.line[:3]
                if self.fence:
                    self.fence = "" if start == self.fence else self.fence
                elif start in FENCES:
                    self.fence = start
                self.line, self.ticks = "", 0
            if len(self.line) < 3:
                self.line = (self.line + part[:len(part) - len(part.lstrip()) + 3]).lstrip()
            self.ticks += part.count("`")

    def in_code(self) -> bool:
        return bool(self.fence) or self.line.startswith(FENCES) or self.ticks % 2 == 1


def may_open(text: str) -> bool:
    """Whether text, which starts with "<", may still become a mark."""
    start = text[:len(OPEN)].lower()
    return OPEN.startswith(start) and len(text) < len(OPEN) + INSIDE + len(CLOSE)


def split(text) -> tuple[str, list]:
    """A whole text without its marks, and the titles that were in them."""
    cutter = TitleCutter()
    shown, titles = cutter.feed(str(text or ""))
    return shown + cutter.held, titles
