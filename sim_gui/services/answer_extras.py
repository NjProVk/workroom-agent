"""What the agent may add at the end of an answer for the user (Settings -> Experimental):

    <suggest>Run the tests</suggest>
        the message the user will probably send next: the message box shows it greyed out, and Tab
        puts it in, to send as it is or to change first;
    <choices><question>How should the report look?</question><option>A table</option>
             <option>Plain text</option></choices>
        a short question with two to four answers: a card over the message box, where a click sends
        the answer as the user's message. It goes when the user sends anything.

The marks are taken out of the answer the chat shows and keeps (exports, copies); a mark inside a
code block is left as written. The engine's own history keeps the answer as the model wrote it.
"""
from __future__ import annotations

import re

# Each goes no further than the next mark of its kind: one that is not closed would be read to the end from every mark.
SUGGEST = re.compile(r"<suggest>((?:(?!<suggest>).)*?)</suggest>", re.S | re.I)
CHOICES = re.compile(r"<choices>((?:(?!<choices>).)*?)</choices>", re.S | re.I)
QUESTION = re.compile(r"<question>((?:(?!<question>).)*?)</question>", re.S | re.I)
OPTION = re.compile(r"<option>((?:(?!<option>).)*?)</option>", re.S | re.I)
FENCE = re.compile(r"(```[\s\S]*?(?:```|$)|~~~[\s\S]*?(?:~~~|$))")
SUGGEST_LIMIT, QUESTION_LIMIT, OPTION_LIMIT = 500, 200, 120

# What the agent is told, one part for each switch (sim_gui/engine/worker.py, context_parts).
SUGGEST_NOTE = ("At the end of an answer, when it helps, add on a line of its own <suggest>the short message the user "
                "would most likely send you next</suggest>: in the user's language, written as they would write it "
                "(\"Run the tests\", not \"You could run the tests\"). The app shows it to the user as a suggestion and "
                "removes it from your answer. At most one; leave it out when there is no clear next step.")
CHOICES_NOTE = ("When the user should choose how to go on (an idea to take or leave, a way to do something, a next "
                "step), you may end the answer with <choices><question>one short line</question><option>…</option>"
                "<option>…</option></choices>: two to four short options in the user's language. The app shows them "
                "as buttons; the one clicked comes to you as the user's message. At most one such block, for a real "
                "choice only; never inside code.")


def take(text: str) -> tuple[str, str, dict | None]:
    """(the answer without the marks, the suggestion or "", the choices or None). The last of each
    counts; marks inside code blocks stay as written."""
    suggestion, choices = "", None
    parts = FENCE.split(str(text or ""))
    for index in range(0, len(parts), 2):
        part = parts[index]
        for found in SUGGEST.finditer(part):
            suggestion = " ".join(found.group(1).split())[:SUGGEST_LIMIT]
        for found in CHOICES.finditer(part):
            body = found.group(1)
            options = [" ".join(option.split())[:OPTION_LIMIT] for option in OPTION.findall(body)]
            options = [option for option in options if option][:4]
            question = QUESTION.search(body)
            if len(options) >= 2:
                choices = {"question": " ".join(question.group(1).split())[:QUESTION_LIMIT] if question else "",
                           "options": options}
        parts[index] = CHOICES.sub("", SUGGEST.sub("", part))
    clean = "".join(parts)
    if clean != text:
        clean = re.sub(r"(?<![ \t])[ \t]+\n", "\n", clean)
        clean = re.sub(r"\n{3,}", "\n\n", clean).rstrip()
    return clean, suggestion, choices


def apply(message: dict) -> bool:
    """The marks of a finished answer: taken out of its text blocks, kept on the message
    ("suggestion", "choices"). True when anything changed."""
    changed = False
    for block in message.get("blocks") or []:
        if block.get("type") != "content" or "<" not in str(block.get("text") or ""):
            continue
        clean, suggestion, choices = take(block["text"])
        if clean != block["text"]:
            block["text"] = clean
            changed = True
        if suggestion:
            message["suggestion"] = suggestion
        if choices:
            message["choices"] = choices
    return changed
