"""The engine's surface for an app that runs it in a process of its own (the desktop app does).

Everything such an app needs beyond the console goes through here. When something inside the
engine changes, this file changes with it and the app keeps working; the app never reaches into
the engine's modules for private names.

    from agent_sim import embed
    embed.configure_paths(sessions=..., external_access=..., runtime_project=...)
    embed.configure_prompts(permission_mode_in_system_prompt=False, stable_tool_list=True)
    model = get_model("agent")(...)
    embed.set_planning(model, False)
    embed.set_context_limit(model, 32768)
"""
from __future__ import annotations

from typing import Any

from agent_sim.core.i18n import set_language  # noqa: F401  (re-exported: the app's interface language)
from agent_sim.core.paths import configure as configure_paths  # noqa: F401  (re-exported)


# Prompts ---------------------------------------------------------------------------------------
def configure_prompts(*, permission_mode_in_system_prompt: bool | None = None,
                      stable_tool_list: bool | None = None) -> None:
    """permission_mode_in_system_prompt: the runtime tells the agent its permission mode in the
    system prompt (an app that says it with the user's message turns this off, so the server's
    prompt cache survives a mode change). stable_tool_list: the tool list stays the same between
    requests, which also keeps the prompt cache."""
    if permission_mode_in_system_prompt is not None:
        from agent_sim.core.runtime import PROMPT_OPTIONS
        PROMPT_OPTIONS["plan_mode"] = bool(permission_mode_in_system_prompt)
    if stable_tool_list is not None:
        from agent_sim.core.tool_search import STABLE_TOOLS
        STABLE_TOOLS["enabled"] = bool(stable_tool_list)


# The model and the agents it is made of ----------------------------------------------------------
def agents(model) -> list:
    """The model and the agents inside it (the orchestrator's developer and planner), each once."""
    found = [model]
    for name in ("_developer", "_planner"):
        member = getattr(model, name, None)
        if member is not None and member not in found:
            found.append(member)
    return found


def tool_pool(member) -> list | None:
    """The list of tools a model or agent offers the model server; changing it changes the next request."""
    pool = getattr(member, "_tools", None)
    return pool if isinstance(pool, list) else None


def tool_pools(model) -> list[list]:
    return [pool for pool in map(tool_pool, agents(model)) if pool is not None]


def system_prompt_targets(model) -> list:
    """The agents whose system prompt is a string of their own (the orchestrator's)."""
    return [member for member in agents(model)[1:] if isinstance(getattr(member, "_system_prompt", None), str)]


def system_prompt(member) -> str:
    return getattr(member, "_system_prompt", "")


def set_system_prompt(member, text: str) -> None:
    member._system_prompt = text


def conversation(model) -> list:
    """The model's history as LangChain messages; the list itself, so an app may edit it in place."""
    return model.memory._messages


def state(model) -> dict:
    """The conversation as it is now, for go_back(): a message may be cancelled after its turn has begun."""
    from agent_sim.core.session_history import archive_size
    journal = getattr(model, "working_memory", None)
    return {"messages": model.memory.get_all(), "compaction": model.memory.last_compaction, "archive": archive_size(),
            "journal": list(journal.turns) if hasattr(journal, "turns") else None,
            "own": {name: _copied(getattr(model, name)) for name in
                    ("_past_tool_executions", "_pending_skill_inject", "_restored_session_context") if hasattr(model, name)}}


def go_back(model, before: dict) -> None:
    """The conversation as state() found it; what the turn since then wrote into the session's archive goes too."""
    from agent_sim.core.session_history import archive_back_to, save_session_snapshot
    model.memory.restore(before["messages"], before["compaction"])
    for name, value in before["own"].items():
        setattr(model, name, value)
    if before["journal"] is not None:
        model.working_memory.clear()
        model.working_memory.turns = before["journal"]
    save_session_snapshot(model)
    archive_back_to(before["archive"])


def _copied(value):
    return list(value) if isinstance(value, list) else value


def context_limit(model) -> int:
    return int(getattr(model, "_ctx_limit", 0) or 0)


def set_context_limit(model, tokens: int) -> None:
    """The context the model server runs with; compaction and the catalog budgets follow it."""
    if hasattr(model, "_ctx_limit"):
        model._ctx_limit = int(tokens)
    memory = getattr(model, "memory", None)
    if hasattr(memory, "set_context_limit"):
        memory.set_context_limit(int(tokens))


# Planning (the agent mode plans before it acts) --------------------------------------------------
def plans(model) -> bool:
    return hasattr(model, "planning")


def set_planning(model, enabled: bool) -> None:
    """Off: the agent acts on each message at once, without its separate planning step."""
    if plans(model):
        model.planning = bool(enabled)


def set_summary_writer(writer) -> None:
    """The application's own way to have the model write a compaction's summary: an async
    callable(rules=, budget=, ctx_limit=, older=, progress=) returning the summary's text, or
    nothing for the engine's usual way (the older history as a conversation of its own). None
    takes it away."""
    from agent_sim.core.summarize import SUMMARY_WRITER
    SUMMARY_WRITER["write"] = writer


def set_compaction_keep(*, instructions: str | None = None, pinned: list | None = None,
                        archive: bool | None = None) -> None:
    """What every compaction keeps, whoever starts it. instructions: the user's standing word
    on what a summary keeps in full and what it shortens. pinned: messages as {"role", "text"}
    that stay word for word in every summary. archive: the messages a summary replaces are
    saved in full in the session's folder, and the agent is told where. A value left out is
    not changed."""
    from agent_sim.core.summarize import KEEP
    if instructions is not None:
        KEEP["instructions"] = str(instructions).strip()
    if pinned is not None:
        KEEP["pinned"] = [row for row in pinned if isinstance(row, dict) and str(row.get("text") or "").strip()]
    if archive is not None:
        KEEP["archive"] = bool(archive)


def set_shared_plan_prefix(model, enabled: bool) -> None:
    """Planning sends the same prompt prefix as acting, so the server's prompt cache serves both."""
    if hasattr(model, "_plan_shared"):
        model._plan_shared = bool(enabled)


# The call in progress, subagent definitions, text helpers -----------------------------------------
def current_tool_call() -> Any:
    """The tool call running in this context (its name, id, stop flag), or None."""
    from agent_sim.core.tool_control import _current_tool_call
    return _current_tool_call.get()


def running_subagent():
    """The definition of the subagent this code runs in (its name, tools, limits), or None in the main agent."""
    from agent_sim.core.subagents import _definition
    return _definition.get()


def text_of(content) -> str:
    """The text of a message's content, whatever its shape (a string or content blocks)."""
    from agent_sim.core.summarize import _text
    return _text(content)


def quiet(model, max_tokens: int):
    """The same model with thinking off, a short answer and a steady temperature, for side requests."""
    from agent_sim.core.summarize import _quiet
    return _quiet(model, max_tokens)


def count_tokens(text: str) -> int:
    from agent_sim.core.summarize import count_tokens as engine_count
    return engine_count(text)
