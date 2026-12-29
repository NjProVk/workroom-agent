"""A model server's refusal in the user's words. The engine tells the server's own ("Error code: 401 - Incorrect API key provided");
the chat says what it means and where it is put right, with these words beside it."""
from __future__ import annotations

from agent_sim.core.model_retry import WEB_PAGE
from agent_sim.core.refusals import kind_of

KEYS = {"web_page": "modelNotAServer", "nothing": "modelNothingCame", "no_money": "modelNoMoney", "key": "modelKeyRefused",
        "access": "modelAccessRefused", "companies": "modelNoCompany", "model": "modelUnknown", "path": "modelWrongPath"}


def key_of(text: str) -> str:
    """The words of the page for this error; "" when only the server's own say anything."""
    return KEYS.get(kind_of(text), "")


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
