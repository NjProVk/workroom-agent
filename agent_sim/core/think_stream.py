"""A model's streamed text split into thinking and answer by its <think>…</think> tags.

One structural <think>…</think> per answer. </think> closes only at a line's end (or its start):
a mention in the middle of a line stays thinking. After the close, any tag is ordinary answer
text. Each method returns the events to send, as (kind, text) with kind "thinking" or "content",
and `answer` collects the answer text sent so far.
"""
from __future__ import annotations

import re

OPEN, CLOSE = "<think>", "</think>"
EMPTY_THINK = "<think> </think>"


def split_partial_tag(buf: str) -> tuple[str, str]:
    """Hold back an incomplete trailing '<...' so tags are not split across chunks."""
    match = re.search(r"<[^>]*$", buf)
    if not match:
        return buf, ""
    tail = buf[match.start():]
    if ">" in tail:
        return buf, ""
    return buf[:match.start()], tail


def advance_line_col(col: int, text: str) -> int:
    for ch in text:
        col = 0 if ch == "\n" else col + 1
    return col


def think_close_is_midline(buf: str, idx: int, line_col: int) -> bool:
    """True if </think> sits mid-line (likely a literal mention, not the end of thinking)."""
    line_start = buf.rfind("\n", 0, idx) + 1
    prefix = buf[line_start:idx]
    if prefix.strip():
        return True
    if line_start == 0:
        return line_col > 0
    return False


def classify_think_close(buf: str, idx: int, line_col: int, stream_prev: str = "") -> str:
    """How to treat </think> at idx: 'hold' | 'mention' | 'close'.

    - At a line's start (indent allowed): the structural close.
    - Mid-line after a space, backtick or quote: a literal mention, even with a newline after it
      (otherwise the thought would break on `the tag </think>\\n...`).
    - Mid-line glued to text (`done.</think>\\n`): a close when a newline follows.

    stream_prev: the last character already sent as thinking (the tag may sit at buf[0]).
    """
    after = buf[idx + len(CLOSE):]
    if not think_close_is_midline(buf, idx, line_col):
        return "close"
    prev = buf[idx - 1] if idx > 0 else stream_prev
    if prev in " \t`'\"":  # an explicit mention in prose or a code span
        return "hold" if not after else "mention"
    if not after:  # glued to the text: wait for a newline as the end of thinking
        return "hold"
    if after.startswith("\n"):
        return "close"
    return "mention"


class ThinkStream:
    """The state of one answer's split; reset() starts the next model step."""

    def __init__(self):
        self.answer = ""  # the answer text sent so far (kept across steps of one turn)
        self.buffer = ""
        self.reset()

    def reset(self) -> None:
        """A new model step: the next text may think again. Pending text is dropped."""
        self.buffer = ""
        self._reset_flags()

    def _reset_flags(self) -> None:
        self.thinking = False
        self.consumed = False  # the one <think> block of this step is over
        self.started = False  # answer text has begun
        self.had_thinking = False
        self.col = 0
        self.prev = ""  # the last character already sent as thinking
        self.pending_empty = False  # an empty </think>: the answer, or more thinking?

    def _content(self, events, text):
        events.append(("content", text))
        self.answer += text

    def _thinking_piece(self, events, text):
        events.append(("thinking", text))
        if text.strip():
            self.had_thinking = True

    def flush(self) -> list:
        """Send what is held back as it stands (before a pause such as the user's steering)."""
        events = []
        if self.buffer:
            if self.thinking:
                events.append(("thinking", self.buffer))
            else:
                self._content(events, self.buffer)
            self.buffer = ""
        return events

    def after_steering(self) -> None:
        """The user's message arrived mid-answer: the model answers anew."""
        self._reset_flags()

    def native_reasoning(self, text: str) -> list:
        """Reasoning the server sends in a field of its own. It is not the end of tag thinking:
        the content may still carry a real <think> block; only tag-thinking mode ends."""
        events = [("thinking", text)]
        self.had_thinking = True
        if self.thinking and self.buffer:
            events.append(("thinking", self.buffer))
            self.buffer = ""
        self.thinking = False
        self.col = 0
        return events

    def tool_chunks_started(self) -> list:
        """The model began a tool call while thinking: the thinking ends here."""
        events = []
        if not self.thinking:
            return events
        if self.buffer:
            self._thinking_piece(events, self.buffer)
            self.buffer = ""
        self.thinking = False
        self.consumed = True
        self.col = 0
        self.prev = ""
        return events

    def tool_calls_made(self) -> list:
        """The step ended in tool calls."""
        events = []
        if self.thinking and self.buffer:
            self._thinking_piece(events, self.buffer)
            self.buffer = ""
        self.thinking = False
        self.consumed = True
        self.col = 0
        self.prev = ""
        return events

    def tools_ran(self) -> list:
        """The tools returned: what was held is sent, and the next step starts fresh."""
        events = []
        if self.buffer:
            if self.thinking:
                self._thinking_piece(events, self.buffer)
            else:
                self._content(events, self.buffer)
            self.buffer = ""
        self._reset_flags()
        # What the next step writes is another paragraph of the turn's answer. The record of the
        # turn used to run the steps together ("...a test run first:All 4 tests pass now.").
        if self.answer and not self.answer.endswith("\n"):
            self.answer += "\n\n"
        return events

    def feed(self, text: str) -> list:
        """More of the model's text."""
        events = []
        self.buffer += text
        while self.buffer:
            if self.thinking:
                close_i = self.buffer.find(CLOSE)
                if close_i < 0:
                    safe, hold = split_partial_tag(self.buffer)
                    if safe:
                        self._thinking_piece(events, safe)
                        self.prev = safe[-1]
                        self.col = advance_line_col(self.col, safe)
                    self.buffer = hold
                    break
                kind = classify_think_close(self.buffer, close_i, self.col, self.prev)
                if kind == "hold":
                    keep_from = close_i if close_i == 0 else close_i - 1
                    before = self.buffer[:keep_from]
                    if before:
                        self._thinking_piece(events, before)
                        self.prev = before[-1]
                        self.col = advance_line_col(self.col, before)
                    self.buffer = self.buffer[keep_from:]
                    break
                if kind == "mention":
                    end = close_i + len(CLOSE)
                    piece = self.buffer[:end]
                    events.append(("thinking", piece))
                    self.had_thinking = True
                    self.prev = piece[-1]
                    self.col = advance_line_col(self.col, piece)
                    self.buffer = self.buffer[end:]
                    continue
                body = self.buffer[:close_i]
                self.buffer = self.buffer[close_i + len(CLOSE):]
                if body.strip():
                    events.append(("thinking", body))
                    self.had_thinking = True
                elif body and self.had_thinking:
                    events.append(("thinking", body))
                if not self.had_thinking and not body.strip():
                    # An empty block: with text after it, a literal inside thinking; at the end, the answer.
                    if self.buffer.strip():
                        literal = f"{OPEN}{body}{CLOSE}"
                        events.append(("thinking", literal))
                        self.had_thinking = True
                        self.thinking = True
                        self.prev = ">"
                        self.col = advance_line_col(0, literal)
                        continue
                    self.pending_empty = True
                    self.thinking = False
                    self.col = 0
                    self.prev = ""
                    continue
                self.thinking = False
                self.consumed = True
                self.col = 0
                self.prev = ""
                continue

            if self.pending_empty:
                if self.buffer.strip():
                    # More after an empty block: still thinking.
                    events.append(("thinking", EMPTY_THINK))
                    self.had_thinking = True
                    self.pending_empty = False
                    self.thinking = True
                    self.prev = ">"
                    self.col = advance_line_col(0, EMPTY_THINK)
                    continue
                self.buffer = ""
                break

            if self.consumed or self.started:
                self._content(events, self.buffer)
                self.started = True
                self.buffer = ""
                break

            open_at = self.buffer.find(OPEN)
            if open_at != -1:
                before = self.buffer[:open_at]
                if before.strip():
                    self._content(events, self.buffer)
                    self.started = True
                    self.consumed = True
                    self.buffer = ""
                    break
                self.buffer = self.buffer[open_at + len(OPEN):]
                self.thinking = True
                self.col = 0
                self.prev = ""
                continue

            safe, hold = split_partial_tag(self.buffer)
            if hold and (OPEN.startswith(hold) or hold.startswith("<think") or (hold.startswith("</") and ">" not in hold)):
                if safe:
                    self._content(events, safe)
                    if safe.strip():
                        self.started = True
                        self.consumed = True
                self.buffer = hold
                break

            self._content(events, self.buffer)
            if self.buffer.strip():
                self.started = True
                self.consumed = True
            self.buffer = ""
            break
        return events

    def finish(self) -> list:
        """The answer is over: the tail of the buffer, and an empty <think></think> as the whole answer."""
        events = []
        if self.thinking:
            close_i = self.buffer.find(CLOSE)
            if close_i >= 0:
                body = self.buffer[:close_i]
                self.buffer = self.buffer[close_i + len(CLOSE):]
                if body.strip():
                    events.append(("thinking", body))
                    self.had_thinking = True
                elif body and self.had_thinking:
                    events.append(("thinking", body))
                if not self.had_thinking and not body.strip():
                    self.pending_empty = True
                self.thinking = False
                self.consumed = True
        if self.pending_empty and not self.buffer.strip() and not self.answer.strip():
            self._content(events, EMPTY_THINK)
            self.pending_empty = False
        if self.buffer:
            if self.pending_empty and not self.had_thinking:
                events.append(("thinking", EMPTY_THINK))
                self.had_thinking = True
                self.pending_empty = False
                self._content(events, self.buffer)
            elif self.thinking and not self.answer.strip():
                self._content(events, self.buffer)
            elif self.thinking:
                events.append(("thinking", self.buffer))
            else:
                self._content(events, self.buffer)
            self.buffer = ""
        self.thinking = False
        return events
