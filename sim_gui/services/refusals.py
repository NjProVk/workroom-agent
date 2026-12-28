"""A model server's refusal in the user's words. The engine tells the server's own ("Error code: 401 - Incorrect API key provided");
the chat says what it means and where it is put right, with these words beside it."""
from __future__ import annotations

import re

from agent_sim.core.model_retry import EMPTY_STREAM, NO_MONEY, WEB_PAGE

CODE = re.compile(r"\bError code: (\d{3})\b")


def key_of(text: str) -> str:
    """The words of the page for this error; "" when only the server's own say anything."""
    found = CODE.search(text)
    code = int(found[1]) if found else 0
    if WEB_PAGE in text:
        return "modelNotAServer"
    if EMPTY_STREAM in text:
        return "modelNothingCame"
    if code == 402 or code in {403, 429} and NO_MONEY.search(text):
        return "modelNoMoney"
    if code == 401:
        return "modelKeyRefused"
    if code == 403:
        return "modelAccessRefused"
    if code == 404:
        return "modelUnknown" if "model" in text[found.end():].lower() else "modelWrongPath"
    return ""


def block_of(text: str) -> dict:
    """The error in the chat: the words for it, with what was asked and what the server said of it."""
    key = key_of(text)
    if not key:
        return {"type": "error", "text": text}
    detail = {"modelNotAServer": text.split(WEB_PAGE)[0].strip(), "modelNothingCame": ""}.get(key, text)
    return {"type": "error", "text": text, "key": key, "detail": detail}


BROKEN = {"stepFailed", "stepStalled", "stepBrokenTimes"}


def begin_again(blocks: list, notice: dict) -> None:
    """A step broke off in the middle of its answer and is begun again. What it had written is no answer: kept apart, once, however
    often that happens; and the tries are one line with their number."""
    at = len(blocks)
    while at and (blocks[at - 1].get("type") in {"content", "thinking", "cut"} or blocks[at - 1].get("group") == "model-retry" or blocks[at - 1].get("key") in BROKEN):
        at -= 1
    before = [block for block in blocks[at:] if block.get("key") in BROKEN]
    last = max((index for index, block in enumerate(blocks[at:]) if block.get("key") in BROKEN), default=-1)
    tried = blocks[at:][last + 1:]
    text = "".join(block["text"] for block in tried if block["type"] == "content")
    cut = max([text, *(block["text"] for block in blocks[at:] if block["type"] == "cut")], key=len)
    count = sum(block.get("params", {}).get("count", 1) for block in before) + 1
    if count > 1:
        notice = {**notice, "key": "stepBrokenTimes", "params": {"count": count}}
    blocks[at:] = [*(block for block in tried if block["type"] == "thinking"), *([{"type": "cut", "text": cut}] if cut.strip() else []), notice]
