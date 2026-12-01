"""Catch tool/MCP exceptions and turn them into tool results for the model."""
from __future__ import annotations

import asyncio
from typing import Any, Callable

from langchain.agents.middleware.types import AgentMiddleware, ToolCallRequest
from langchain_core.messages import ToolMessage
from langgraph.types import Command

_FATAL_GRAPH_ERRORS = frozenset({
    "GraphBubbleUp",
    "GraphInterrupt",
    "GraphRecursionError",
    "NodeInterrupt",
})


def is_fatal_tool_error(exc: BaseException) -> bool:
    """Errors that must still abort the run (cancel, interrupts, recursion)."""
    if isinstance(exc, (KeyboardInterrupt, SystemExit, GeneratorExit, asyncio.CancelledError)):
        return True
    return type(exc).__name__ in _FATAL_GRAPH_ERRORS


def format_tool_error(name: str, exc: BaseException) -> str:
    """Human + model readable error text for a failed tool call."""
    detail = f"{type(exc).__name__}: {exc}".strip() or type(exc).__name__
    nested = getattr(exc, "exceptions", None)
    if nested:
        extra = []
        for inner in list(nested)[:8]:
            extra.append(f"  - {type(inner).__name__}: {inner}")
        if extra:
            detail = detail + "\n" + "\n".join(extra)
    return (
        f"Tool '{name}' failed with an error (the chat continues; this is a tool result, not a crash):\n"
        f"{detail}\n"
        "Do not retry the exact same call unless you changed arguments. "
        "Continue the task with another approach, or explain the failure to the user."
    )


def error_tool_message(request: Any, exc: BaseException) -> ToolMessage:
    call = getattr(request, "tool_call", None) or {}
    if not isinstance(call, dict):
        call = {}
    name = str(call.get("name") or "tool")
    tid = str(call.get("id") or "unknown")
    return ToolMessage(
        content=format_tool_error(name, exc),
        tool_call_id=tid,
        name=name,
        status="error",
    )


class CatchToolErrorsMiddleware(AgentMiddleware):
    """LangGraph default re-raises ToolException/MCP errors; this returns them to the model."""

    def wrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], ToolMessage | Command[Any]],
    ) -> ToolMessage | Command[Any]:
        try:
            return handler(request)
        except BaseException as exc:
            if is_fatal_tool_error(exc):
                raise
            return error_tool_message(request, exc)

    async def awrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], Any],
    ) -> ToolMessage | Command[Any]:
        try:
            from agent_sim.core.run_control import get_active_control

            control = get_active_control()
            if control is None:
                return await handler(request)
            from agent_sim.core.tool_control import run_cancellable_tool

            result = await run_cancellable_tool(request, handler, control)
            if isinstance(result, ToolMessage) and "was cancelled by the user" in str(result.content):
                from agent_sim.core.session_history import record_tool_result
                record_tool_result(result, request.tool_call.get("name", "tool"), request.tool_call.get("args", {}))
            return result
        except BaseException as exc:
            if is_fatal_tool_error(exc):
                raise
            return error_tool_message(request, exc)


def catch_tool_errors_middleware() -> CatchToolErrorsMiddleware:
    return CatchToolErrorsMiddleware()


# Errors of the model's answer stream itself, not of any tool.
STREAM_ERRORS = frozenset({"StreamChunkTimeoutError", "APITimeoutError", "APIConnectionError", "ReadTimeout",
                           "ReadError", "RemoteProtocolError", "ConnectError", "InternalServerError", "APIError"})


def is_stream_failure(exc: BaseException) -> bool:
    return type(exc).__name__ in STREAM_ERRORS or type(exc).__module__.split(".")[0] in {"openai", "httpx", "httpx2"}


def leaked_error(exc: BaseException, messages: list, trace: list) -> tuple[str, list]:
    """An error that escaped the tool loop, told to the model as a result it can act on.

    Most come from a tool and keep the old "mcp" result name. A broken answer stream (the model
    server stopped sending) is told as what it is: under a tool name the model would go looking
    for a tool that does not exist."""
    from agent_sim.core.run_control import apply_tool_error

    if is_fatal_tool_error(exc):
        raise exc
    if not is_stream_failure(exc):
        err = format_tool_error("mcp", exc)
        trace.append({"name": "mcp", "content": err})
        return err, apply_tool_error(messages, err)
    first_line = (str(exc).splitlines() or [""])[0][:300]
    err = (f"Your previous response was cut off because the model server stopped sending data "
           f"({type(exc).__name__}: {first_line}). This is not a tool failure and no tool named "
           "model_stream exists. Nothing from the cut-off response was executed. Continue the task from "
           "where you were; if you were writing something very long, split it into smaller steps.")
    trace.append({"name": "model_stream", "content": err})
    return err, apply_tool_error(messages, err, tool_name="model_stream")
