"""A request field the model does not take.

OpenAI-style servers differ in what they accept: a reasoning model refuses `temperature`, another
wants `max_completion_tokens` in place of `max_tokens`, a third does not know `stream_options`. The
server names the field in its answer; it is left out from then on and the request is sent again.
Nothing of an answer has arrived by then, and any other refusal is raised as it is.
"""
from __future__ import annotations

import json
import re

# Only fields an answer can do without: never the messages, the model or the tools.
OPTIONAL = {"temperature", "top_p", "top_k", "min_p", "presence_penalty", "frequency_penalty", "repetition_penalty",
            "repeat_penalty", "seed", "reasoning", "reasoning_effort", "reasoning_format", "chat_template_kwargs", "thinking",
            "parallel_tool_calls", "stream_options", "usage", "max_tokens", "max_completion_tokens", "id_slot", "cache_prompt"}
REFUSES = re.compile(r"unsupported|not support|unrecogni[sz]ed|unknown|extra (?:inputs?|fields?)|extra_forbidden|not permitted|"
                     r"not allowed|unexpected|not compatible", re.I)


# Fields a program around the engine puts into its requests on their way out (the user's own
# generation parameters): refused like any other, and the user is told.
ADDED: set[str] = set()
# Kept among a model's refused fields: it takes a system message only as the first one, a rule of some
# chat templates (Qwen3.5: "System message must be at the beginning."). A compacted conversation has a
# second, the summary, which is then joined to the first. Only for a model that refused: for the
# others the beginning of the request, and the server's cache of it, stays as it was.
ONE_SYSTEM = "a second system message"
_ONE_SYSTEM = re.compile(r"system (?:message|role|prompt)s?\b[^.]{0,60}\b(?:beginning|begin|first|start)|"
                         r"(?:only|multiple|more than one|single|one) system (?:message|prompt|role)", re.I)


def wants_one_system(exc) -> bool:
    status, body = _details(exc)
    return status in (400, 422, 500) and bool(_ONE_SYSTEM.search(str(body or "") + " " + str(exc)))


def _details(exc):
    """The status and the server's words, from an OpenAI client error or an HTTP response."""
    response = getattr(exc, "response", None) if isinstance(exc, BaseException) else exc
    status = getattr(exc, "status_code", None) or getattr(response, "status_code", None)
    body = getattr(exc, "body", None)
    if body is None and response is not None:
        try:
            body = response.json()
        except Exception:
            body = getattr(response, "text", "")
    return status, body


def refused_field(exc, sent) -> str | None:
    """The optional field of `sent` (a request body) this error is about, or None."""
    status, body = _details(exc)
    if status not in (400, 422):
        return None
    inner = body.get("error", body) if isinstance(body, dict) else body
    text = body if isinstance(body, str) else json.dumps(body, ensure_ascii=False, default=str)
    if not REFUSES.search(text or str(exc)):
        return None
    fields = OPTIONAL & set(sent)
    named = str(inner.get("param") or "").split(".")[0].split("[")[0] if isinstance(inner, dict) else ""
    if named:
        return named if named in fields else None
    plain = re.sub(r"([a-z])([A-Z])", r"\1_\2", text or str(exc)).lower()  # presencePenalty -> presence_penalty
    found = [name for name in fields if re.search(rf"(?<![a-z_]){re.escape(name)}(?![a-z_])", plain)]
    return max(found, key=len) if found else None


def drop(body: dict, refused) -> None:
    """Take the refused fields out of a request body, in place; the answer's limit changes its name."""
    for name in refused:
        if name not in body:
            continue
        value = body.pop(name)
        if name == "max_tokens" and value and "max_completion_tokens" not in refused:
            body.setdefault("max_completion_tokens", value)
