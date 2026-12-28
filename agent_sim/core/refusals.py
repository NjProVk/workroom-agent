"""What kind of refusal a model server's error is, by its words, for whoever tells the reader of it (the console here, the chats
of the app): they say what it means and where it is put right, with the server's own words beside it."""
from __future__ import annotations

import re

from agent_sim.core.model_retry import EMPTY_STREAM, NO_MONEY, WEB_PAGE

CODE = re.compile(r"\bError code: (\d{3})\b")
NOBODY = re.compile(r"\bconnection error\b|connection refused|connection attempts failed|name or service not known|getaddrinfo|"
                    r"no route to host|WinError 1006\d|actively refused", re.I)


def kind_of(text: str) -> str:
    """web_page, nothing, no_money, key, access, model, path or offline; "" when only the server's own words say anything."""
    found = CODE.search(text)
    code = int(found[1]) if found else 0
    if WEB_PAGE in text:
        return "web_page"
    if EMPTY_STREAM in text:
        return "nothing"
    if code == 402 or code in {403, 429} and NO_MONEY.search(text):
        return "no_money"
    if code in {401, 403}:
        return "key" if code == 401 else "access"
    if code == 404:
        return "model" if "model" in text[found.end():].lower() else "path"
    return "offline" if not code and NOBODY.search(text) else ""
