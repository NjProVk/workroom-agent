"""What the model's context is made of: each part of a request, counted.

Parts: the conversation (messages, tool results among them), the schemas of built-in and MCP
tools that every request carries, the system prompt, the skills catalog inside it, and the
"memory files" (the project's instructions and notes, the notebook). Tools whose schemas wait
for tool_search are counted apart: they are not in the context until found.

Counts are the engine's estimate, sized to what the model server counted when it can be (the
history between turns: the first request of the last turn plus its answer), or, on request,
exact: the model server's own /tokenize (llama.cpp, Strata). The skills catalog is only
measured, never read out or shown.

Unless Settings -> Agent keeps the whole turn, a finished turn joins the history as its answer
alone: its tool calls and their results stay in the chat to read but leave the model's context.
They are counted apart ("dropped"), so the figures add up with what the chat shows.
"""
from __future__ import annotations

import json
import time

PARTS = ("messages", "system_tools", "mcp_tools", "system_prompt", "skills", "memory_files")
EXACT_LIMIT = 8_000_000  # characters sent for exact counting at most
PICTURE = 1024  # tokens set aside for a message with one, as the engine's estimate does (estimate_tokens)


def tool_pool(model):
    """The tools the agent's requests offer, each once."""
    from agent_sim import embed
    seen = {}
    for pool in embed.tool_pools(model):
        for tool in pool:
            seen.setdefault(tool.name, tool)
    return list(seen.values())


def is_mcp(tool):
    from agent_sim.core.tool_meta import get_tool_meta
    metadata = getattr(tool, "metadata", None) or {}
    return bool(metadata.get("is_mcp") or metadata.get("mcp_server") or get_tool_meta(tool.name).is_mcp)


def schema_text(tool):
    from langchain_core.utils.function_calling import convert_to_openai_tool
    try:
        return json.dumps(convert_to_openai_tool(tool), ensure_ascii=False)
    except Exception:
        return f"{tool.name} {tool.description or ''}"


def server_tokenizer(host, api_key="", timeout=30.0):
    """Exact counts from the model server, or None when it has no /tokenize."""
    import httpx
    from agent_sim.core.hosts import tls

    root = str(host or "").rstrip("/")
    root = root[:-3] if root.endswith("/v1") else root
    if not root.startswith(("http://", "https://")):
        return None
    headers = {"Authorization": "Bearer " + api_key} if api_key else {}

    def count(text):
        if not text:
            return 0
        response = httpx.post(root + "/tokenize", json={"content": text, "add_special": False}, headers=headers,
                              timeout=timeout, follow_redirects=False, verify=tls())
        response.raise_for_status()
        tokens = response.json().get("tokens")
        if not isinstance(tokens, list):
            raise ValueError("no tokens in the answer")
        return len(tokens)

    try:
        count("probe")
    except Exception:
        return None
    return count


def server_figure(worker):
    """The history's size as the model server counted it, between turns; None while a turn runs
    (its messages are not in the history yet) or before the first answer."""
    if getattr(worker, "meter", None) is not None:
        return None
    figure = getattr(worker, "next_start", None)
    return int(figure) if figure else None


def dropped_calls(worker) -> list[dict]:
    """The last turn's tool calls with their results, which left the context when it ended."""
    kept = (getattr(worker, "options", None) or {}).get("keep_turn_tools")
    return [] if kept else getattr(worker, "previous_tools", None) or []


def dropped_text(worker) -> list[str]:
    """Those calls and results in words, without their pictures."""
    rows = []
    for call in dropped_calls(worker):
        rows.append(json.dumps({"name": call.get("name"), "args": call.get("args") or {}}, ensure_ascii=False, default=str))
        rows.append(str(call.get("result") or ""))
    return [row for row in rows if row]


def compute(worker, exact=False) -> dict:
    from agent_sim.core.config import get_settings, use_full_tool_schemas
    from agent_sim.core.reasoning import kept_text
    from agent_sim.core.summarize import GAUGE, count_tokens, message_text
    from agent_sim.core.tool_meta import get_tool_meta
    from agent_sim.core.tool_results import media_summary
    from langchain_core.messages import SystemMessage, ToolMessage

    settings = get_settings()
    model = worker.model
    texts = {key: [] for key in PARTS}
    fixed = dict.fromkeys(PARTS, 0)  # pictures: the server counts them its own way
    memory_items = []

    base = str(worker.base_system.content) if getattr(worker, "base_system", None) else ""
    skills = str(getattr(model, "_skills_catalog", "") or "")
    if skills and skills in base:
        base = base.replace(skills, "", 1)
        texts["skills"].append(skills)
    texts["system_prompt"].append(base)
    for kind, text in worker.context_parts():
        if kind.startswith("memory:"):
            texts["memory_files"].append(text)
            memory_items.append({"key": kind.split(":", 1)[1], "text": text})
        else:
            texts["system_prompt"].append(text)

    used_names, tool_results, tool_pictures, message_count = set(), [], 0, 0
    for message in model.memory.get_all() if getattr(model, "memory", None) else []:
        if isinstance(message, SystemMessage) and message.name != "context_summary":
            continue
        text = message_text(message)
        texts["messages"].append("\n".join(filter(None, (text, kept_text(message)))))
        message_count += 1
        picture = media_summary(message.content) is not None
        fixed["messages"] += picture * PICTURE
        if isinstance(message, ToolMessage):
            tool_results.append(text)
            tool_pictures += picture
        for call in getattr(message, "tool_calls", None) or []:
            used_names.add(call.get("name"))

    full = use_full_tool_schemas(settings)
    deferred = {"system_tools": [], "mcp_tools": []}
    tools = {"system_tools": [], "mcp_tools": []}
    for tool in tool_pool(model):
        part = "mcp_tools" if is_mcp(tool) else "system_tools"
        text = schema_text(tool)
        if full or get_tool_meta(tool.name).always_load or tool.name in used_names:
            texts[part].append(text)
            tools[part].append((tool.name, text))
        else:
            deferred[part].append(text)

    counter, method = None, "estimate"
    if exact:
        size = sum(len(text) for items in texts.values() for text in items)
        if size <= EXACT_LIMIT:
            counter = server_tokenizer(worker.model_host, worker.api_key)
        method = "exact" if counter else "estimate"

    def counted(items):
        if counter is not None:
            return counter("\n".join(items))
        return GAUGE.scale(sum(count_tokens(text) for text in items))

    parts = [{"key": key, "tokens": counted(texts[key]) + fixed[key]} for key in PARTS]
    used = sum(part["tokens"] for part in parts)
    # The estimate's tokenizer is not the model's: sized to the server's count where there is one.
    factor = 1.0
    real = None if counter is not None else server_figure(worker)
    if real and used:
        factor = min(4.0, max(0.25, real / used))
        method = "server"
        parts = [{"key": part["key"], "tokens": round(part["tokens"] * factor)} for part in parts]
        used = sum(part["tokens"] for part in parts)

    def measure(items, pictures=0):
        """Counted, then sized like the parts."""
        return round((counted(items) + pictures * PICTURE) * factor)

    limit = int(getattr(getattr(worker, "control", None), "ctx_limit", 0) or getattr(model, "_ctx_limit", 0) or 0)
    compress = bool(getattr(settings, "context_compression_enabled", False))
    ratio = float(getattr(settings, "compact_trigger_ratio", 0.8) or 0.8)
    buffer = round(limit * (1 - ratio)) if compress and limit else 0

    def listed(rows):
        return sorted(({"name": name, "tokens": measure([text])} for name, text in rows),
                      key=lambda row: -row["tokens"])

    return {
        "parts": parts,
        "deferred": {key: measure(items) for key, items in deferred.items()},
        "deferred_count": {key: len(items) for key, items in deferred.items()},
        "tool_results": measure(tool_results, tool_pictures),
        "message_count": message_count,
        "tools": {key: listed(rows)[:300] for key, rows in tools.items()},
        "memory": [{"key": row["key"], "tokens": measure([row["text"]])} for row in memory_items],
        "used": used,
        "limit": limit,
        "buffer": buffer,
        "until_compact": max(0, round(limit * ratio) - used) if compress and limit else None,
        "free": max(0, limit - used - buffer) if limit else None,
        "server_used": getattr(worker, "server_tokens", None),
        "dropped": measure(dropped_text(worker), sum(bool(call.get("media")) for call in dropped_calls(worker))),
        "method": method,
        "exact_requested": bool(exact),
        "time": time.time(),
    }
