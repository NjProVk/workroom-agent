"""Agent planning phase with read-only file tools (--plan-read)."""
from __future__ import annotations

import re
from typing import Any, AsyncIterator, Callable

from agent_sim.core.runtime import create_runtime_agent as create_agent
from langchain_core.messages import BaseMessage, ToolMessage
from langchain_core.tools import BaseTool

from agent_sim.core.llm_stream import extract_prompt_cache_tokens, extract_reasoning_delta
from agent_sim.core.tool_args_stream import iter_tool_args_events, iter_tool_calls_preview
from agent_sim.core.tool_errors import (
    catch_tool_errors_middleware,
    format_tool_error,
    is_fatal_tool_error,
)

_FALLBACK_PLAN = (
    "Use the right tool to carry out the user's task."
)

PLAN_READ_REMINDER = (
    "\n\n[SYSTEM: You are in the PLANNING PHASE with FILE ACCESS. "
    "Call list_directory / read_file / grep_search / find_files / get_file_stats "
    "to inspect the working project. Then output a complete <plan> ... </plan> and STOP. "
    "Do NOT write files, edit files, or run commands in this phase. "
    "Do NOT answer the user yet.]"
)

_PLAN_READ_RULES = """
CRITICAL RULES FOR PLANNING WITH FILE ACCESS (highest priority):
These rules REPLACE the usual "no tools during planning" / "plain text only" protocol.
They also REPLACE "ZERO STALLING / NEVER explore first".

1. YOU ARE THE PLANNER. You MUST call read-only tools NOW, before writing <plan>.
2. Allowed now: list_directory, read_file, grep_search, find_files, get_file_stats.
3. FORBIDDEN now: write_file, edit_file, create_directory, run_command, SSH, MCP, or any mutating action.
4. Start with list_directory on the working project (or the relevant subfolder), then read only what you need.
5. Keep exploration short — a handful of lookups, not a full audit. Then write the complete <plan>.
6. Cite real paths you observed. Do not invent files or folders that were not listed.
7. Put key findings (paths, structure, signatures) inside the <plan> so the executor can use them.
8. After </plan>, STOP. Do not execute the plan. Do not write a final user-facing answer.
9. Execution-phase tools (write_file, run_command, MCP, …) belong in the plan as future steps — do not call them now.
""".strip()

_OPENER_NO_TOOLS = re.compile(
    r"Before executing ANY tool,[^\n]*",
    re.IGNORECASE,
)
_CLOSER_NO_TOOLS = re.compile(
    r"Once the `?</plan>`? tag is closed,\s*"
    r"(?:STOP\.\s*Do not generate any tool calls, XML, or JSON\.[^\n]*"
    r"|immediately execute the VERY FIRST tool call[^\n]*)",
    re.IGNORECASE,
)
_REPLACEMENT_OPENER = (
    "Before writing files, running commands, or generating a final response, "
    "first inspect the working project with read-only file tools, "
    "then write the plan inside <plan> XML tags."
)
_REPLACEMENT_CLOSER = (
    "Call read-only file tools FIRST. Then write <plan> from what you observed. "
    "Once the </plan> tag is closed, STOP. Do not write files, run commands, or answer the user."
)


def adapt_planning_prompt_for_file_access(planning_prompt: str) -> str:
    """Rewrite planning.md lines that forbid (or delay) tool use during this phase."""
    text = planning_prompt or ""
    text = _OPENER_NO_TOOLS.sub(_REPLACEMENT_OPENER, text, count=1)
    text = _CLOSER_NO_TOOLS.sub(_REPLACEMENT_CLOSER, text)
    return text


SHARED_PLAN_HEAD = (
    "[SYSTEM: PLANNING PHASE. This reply is only a plan for the message above; the execution phase "
    "comes next with your plan attached to this message. For this reply, the execution-phase rules of "
    "the system prompt do not apply.\n"
)
SHARED_PLAN_READ = (
    "You may call read-only tools now (list_directory, read_file, grep_search, find_files, get_file_stats, "
    "tool_search) to inspect the working project: a handful of lookups, not a full audit. Tools that change "
    "anything (files, commands, MCP actions, subagents) are refused in this phase: put them into the plan as "
    "steps. Cite real paths you observed and put key findings into the plan.\n"
)
SHARED_PLAN_NO_TOOLS = (
    "Do not call any tools in this phase. If something is unknown, make discovering it the first step of the plan.\n"
)
SHARED_PLAN_TAIL = (
    "Write the complete plan inside <plan> ... </plan>, then STOP: do not answer the user yet and do not "
    "start the work. If no tools are needed (a greeting, a plain question), the plan says so in one line."
)


def shared_planning_note(planning_prompt: str, *, read: bool) -> str:
    """The planning instructions for the end of the conversation, when the planner sends the
    executor's own system prompt and tools (so both requests share the server's cache)."""
    protocol = (adapt_planning_prompt_for_file_access(planning_prompt) if read else planning_prompt or "").strip()
    body = SHARED_PLAN_HEAD + (SHARED_PLAN_READ if read else SHARED_PLAN_NO_TOOLS) + SHARED_PLAN_TAIL
    return body + ("\n\n" + protocol if protocol else "") + "]"


def extract_plan_text(raw: str) -> str:
    """Pull the <plan> body from planner output, or a cleaned fallback."""
    raw = raw or ""
    match = re.search(r"<plan>(.*?)</plan>", raw, re.DOTALL | re.IGNORECASE)
    if match:
        return match.group(1).strip()
    clean = re.sub(
        r"<(invoke|tool_call|tool).*?>.*?</\1>",
        "",
        raw,
        flags=re.DOTALL,
    ).strip()
    clean = re.sub(r"<.*?>", "", clean).strip()
    return clean if clean else _FALLBACK_PLAN


def build_plan_read_system_prompt(
    *,
    planning_prompt: str,
    project_block: str,
    exec_tools_description: str,
    read_tools_description: str,
    skills_block: str = "",
) -> str:
    """Build the plan-read system prompt.

    Does NOT include ``enhanced_planning_prompt`` (that block forbids tool
    calls and says never to explore first). The markdown planning protocol
    is kept for structure, but its no-tools opener/closer are rewritten.
    """
    adapted = adapt_planning_prompt_for_file_access(planning_prompt).strip()
    skills = f"\n{skills_block.strip()}\n" if skills_block.strip() else ""
    return (
        f"{_PLAN_READ_RULES}\n\n"
        f"{adapted}\n\n"
        f"{project_block.strip()}\n\n"
        f"AVAILABLE TOOLS FOR THE EXECUTION PHASE (do NOT call these now):\n"
        f"{exec_tools_description}\n"
        f"{skills}\n"
        f"READ-ONLY TOOLS YOU MAY CALL NOW:\n"
        f"{read_tools_description}\n"
    )


def _with_id(payload: dict[str, Any], source: Any, key: str) -> dict[str, Any]:
    """With the call's id: calls of one tool made at once have nothing else to tell their results apart."""
    found = source.get(key) if isinstance(source, dict) else getattr(source, key, None)
    return {**payload, "call_id": str(found)} if found else payload


def _normalize_tool_call(call: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(call, dict):
        name = str(call.get("name", "tool"))
        args = call.get("args", {}) or {}
    else:
        name = str(getattr(call, "name", "tool"))
        args = getattr(call, "args", {}) or {}
    if not isinstance(args, dict):
        args = {"value": args}
    return name, args


def _tool_payload(msg: Any) -> tuple[str, str]:
    if isinstance(msg, dict):
        name = str(msg.get("name", "tool"))
        content = msg.get("content", "")
    else:
        name = str(getattr(msg, "name", "tool"))
        content = getattr(msg, "content", "")
    if not isinstance(content, str):
        content = str(content)
    return name, content


async def stream_plan_with_file_tools(
    *,
    llm: Any,
    tools: list[BaseTool],
    system_prompt: str,
    messages: list[BaseMessage],
    message_text: Callable[[Any], str],
    extract_tokens: Callable[[Any], tuple[int, int]],
    ctx_limit: int | None = None,
) -> AsyncIterator[tuple[str, Any]]:
    """Run a short ReAct loop with read-only file tools, then yield the <plan>."""
    agent = create_agent(
        model=llm,
        tools=tools,
        system_prompt=system_prompt,
        ctx_limit=ctx_limit,
        middleware=[catch_tool_errors_middleware()],
    )

    raw_plan = ""
    used_messages_stream = False
    tool_args_acc: dict[int, dict[str, str]] = {}

    try:
        stream = agent.astream(
            {"messages": messages},
            stream_mode=["messages", "updates"],
            config={"recursion_limit": 80},
        )
    except (ValueError, TypeError):
        stream = agent.astream(
            {"messages": messages},
            stream_mode="updates",
            config={"recursion_limit": 80},
        )

    async def _guarded_stream():
        from agent_sim.core.model_retry import gave_up
        from agent_sim.core.subagents import too_long
        try:
            async for event in stream:
                yield event
        except Exception as e:
            # Refused by the model's server for good, or given up after its repeats: the request of the work would only be
            # refused the same way, and longer. A conversation too long for the model is made shorter and planned again.
            if is_fatal_tool_error(e) or gave_up(e) or too_long(e):
                raise
            yield ("__plan_tool_crash__", e)

    async for event in _guarded_stream():
        if isinstance(event, tuple) and event and event[0] == "__plan_tool_crash__":
            err = format_tool_error("plan_read", event[1])
            yield ("tool_result", {"name": "plan_read", "content": err})
            continue  # without a plan the work goes on; the error's text is none

        event_type = None
        event_data = event
        if isinstance(event, tuple) and len(event) == 2:
            event_type, event_data = event

        if event_type == "messages":
            used_messages_stream = True
            msg_chunk, _meta = (
                event_data if isinstance(event_data, tuple) else (event_data, None)
            )
            if isinstance(msg_chunk, ToolMessage):
                continue  # a tool's result is not the model's plan

            native_think = extract_reasoning_delta(msg_chunk)
            if native_think:
                yield ("chunk", native_think)

            i_tok, o_tok = extract_tokens(msg_chunk)
            cached, cache_write = extract_prompt_cache_tokens(msg_chunk)
            if i_tok > 0 or o_tok > 0 or cached or cache_write:
                yield ("usage", {
                    "in": i_tok,
                    "out": o_tok,
                    "cached": cached,
                    "cache_write": cache_write,
                })

            chunks = getattr(msg_chunk, "tool_call_chunks", None) or []
            if chunks:
                for ev in iter_tool_args_events(chunks, tool_args_acc):
                    yield ("stream", ev)
            else:
                for ev in iter_tool_calls_preview(
                    getattr(msg_chunk, "tool_calls", None) or [],
                    tool_args_acc,
                ):
                    yield ("stream", ev)

            text = message_text(getattr(msg_chunk, "content", None))
            if text and not chunks and not getattr(msg_chunk, "tool_calls", None):
                raw_plan += text
                yield ("chunk", text)
            continue

        if not isinstance(event_data, dict):
            continue

        for node_name, update in event_data.items():
            if not isinstance(update, dict):
                continue
            msgs = update.get("messages", []) or []

            if node_name == "tools":
                tool_args_acc.clear()
                for msg in msgs:
                    name, content = _tool_payload(msg)
                    yield ("tool_result", _with_id({"name": name, "content": content}, msg, "tool_call_id"))
                continue

            if node_name in ("model", "agent"):
                for msg in msgs:
                    tool_calls = getattr(msg, "tool_calls", None)
                    if tool_calls:
                        tool_args_acc.clear()
                        for call in tool_calls:
                            name, args = _normalize_tool_call(call)
                            yield ("tool_call", _with_id({"name": name, "args": args}, call, "id"))

                if not used_messages_stream:
                    for msg in reversed(msgs):
                        content = message_text(getattr(msg, "content", None))
                        if content and not getattr(msg, "tool_calls", None):
                            if content not in raw_plan:
                                raw_plan += content
                                yield ("chunk", content)
                            break

    yield ("result", extract_plan_text(raw_plan))
