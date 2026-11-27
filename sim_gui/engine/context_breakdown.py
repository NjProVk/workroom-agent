"""What the model's context is made of: each part of a request, counted.

Parts: the conversation (messages, tool results among them), the schemas of built-in and MCP
tools that every request carries, the system prompt, the skills catalog inside it, and the
"memory files" (the project's instructions and notes, the notebook). Tools whose schemas wait
for tool_search are counted apart: they are not in the context until found.

Counts are the engine's estimate, corrected by what the server reported (the same gauge as the
context ring), or, on request, exact: the model server's own /tokenize (llama.cpp, Strata).
The skills catalog is only measured, never read out or shown.
"""
from __future__ import annotations

import json
import time

PARTS = ("messages", "system_tools", "mcp_tools", "system_prompt", "skills", "memory_files")
EXACT_LIMIT = 8_000_000  # characters sent for exact counting at most


def tool_pool(model):
    """The tools the agent's requests offer, each once."""
    seen = {}
    for member in (model, getattr(model, "_developer", None), getattr(model, "_planner", None)):
        for tool in getattr(member, "_tools", None) or []:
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

    root = str(host or "").rstrip("/")
    root = root[:-3] if root.endswith("/v1") else root
    if not root.startswith(("http://", "https://")):
        return None
    headers = {"Authorization": "Bearer " + api_key} if api_key else {}

    def count(text):
        if not text:
            return 0
        response = httpx.post(root + "/tokenize", json={"content": text, "add_special": False}, headers=headers,
                              timeout=timeout, follow_redirects=False)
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


def compute(worker, exact=False) -> dict:
    from agent_sim.core.config import get_settings, use_full_tool_schemas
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

    used_names, tool_results, message_count = set(), [], 0
    for message in model.memory.get_all() if getattr(model, "memory", None) else []:
        if isinstance(message, SystemMessage) and message.name != "context_summary":
            continue
        text = message_text(message)
        texts["messages"].append(text)
        message_count += 1
        if media_summary(message.content) is not None:
            fixed["messages"] += 1024
        if isinstance(message, ToolMessage):
            tool_results.append(text)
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

    def measure(items):
        if counter is not None:
            return counter("\n".join(items))
        return GAUGE.scale(sum(count_tokens(text) for text in items))

    parts = [{"key": key, "tokens": measure(texts[key]) + fixed[key]} for key in PARTS]
    used = sum(part["tokens"] for part in parts)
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
        "tool_results": measure(tool_results),
        "message_count": message_count,
        "tools": {key: listed(rows)[:300] for key, rows in tools.items()},
        "memory": [{"key": row["key"], "tokens": measure([row["text"]])} for row in memory_items],
        "used": used,
        "limit": limit,
        "buffer": buffer,
        "until_compact": max(0, round(limit * ratio) - used) if compress and limit else None,
        "free": max(0, limit - used - buffer) if limit else None,
        "server_used": getattr(worker, "server_tokens", None),
        "method": method,
        "exact_requested": bool(exact),
        "time": time.time(),
    }
