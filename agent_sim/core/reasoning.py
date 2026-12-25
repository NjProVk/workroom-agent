"""What becomes of a model's reasoning in the requests that come after it.

The chat template of a local server renders the reasoning of all earlier answers, or of the last turn only, or none; most take
it beside the answer (reasoning_content) and write their own <think> around it. A history that leaves out what the template
would render changes the middle of the prompt, and the server reads everything after that place anew. The server says what
its template does (server_probe.template_facts), and the history goes by that.
"""
from __future__ import annotations

import re

from langchain_core.messages import AIMessage, BaseMessage

# In additional_kwargs of a finished turn's answer: the fields its reasoning goes back in, to a server that renders them.
KEPT = "kept_reasoning"
THINK = re.compile(r"\s*<think>(.*?)</think>\s*", re.S | re.I)


def template_of(llm) -> dict:
    """server_probe.template_facts of a client's server; {} for a cloud and a server that does not say."""
    base = str(getattr(llm, "openai_api_base", None) or "")
    if not base:
        return {}
    from agent_sim.core import hosts
    from agent_sim.core.config import get_api_provider
    from agent_sim.core.server_probe import template_facts

    if hosts.is_cloud(base) or get_api_provider(base) not in ("strata", "llamacpp"):
        return {}
    key = getattr(llm, "openai_api_key", None)
    return template_facts(base, key.get_secret_value() if hasattr(key, "get_secret_value") else "", str(getattr(llm, "model_name", "") or ""))


def apart(content) -> tuple[str, object]:
    """(the reasoning at the start of an answer, the answer without it)"""
    found = THINK.match(content) if isinstance(content, str) else None
    return (found.group(1).strip(), content[found.end():]) if found else ("", content)


def keep(message: AIMessage) -> AIMessage:
    """A finished turn's answer as the history holds it for a server that renders its reasoning."""
    inside, content = apart(message.content)
    extra = dict(message.additional_kwargs or {})
    fields = {name: value for name in ("reasoning_content", "reasoning") if (value := extra.pop(name, None))}
    if inside and not fields:
        fields = {"reasoning_content": inside}
    return message.model_copy(update={"content": content, "additional_kwargs": {**extra, KEPT: fields} if fields else extra})


def put_back(row: dict, message: AIMessage, llm) -> None:
    """The reasoning of an answer on its row of a request. The server is asked only when there is something to put there."""
    kept = message.additional_kwargs.get(KEPT)
    if isinstance(kept, dict):
        if template_of(llm).get("keeps"):
            row.update(kept)
        return
    inside, content = apart(row.get("content"))
    if inside and "reasoning_content" not in row and template_of(llm).get("field"):
        row.update(reasoning_content=inside, content=content)


def kept_text(message: BaseMessage) -> str:
    """The reasoning that a message of a finished turn takes room for."""
    kept = message.additional_kwargs.get(KEPT) if isinstance(message, AIMessage) else None
    return "\n".join(str(value) for value in kept.values()) if isinstance(kept, dict) else ""


def without(message: BaseMessage) -> BaseMessage:
    if not kept_text(message):
        return message
    return message.model_copy(update={"additional_kwargs": {key: value for key, value in message.additional_kwargs.items() if key != KEPT}})
