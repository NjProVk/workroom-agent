"""Developer node: executes one task with tool access and live streaming."""
from __future__ import annotations

from pathlib import Path
from typing import Any, AsyncIterator

from agent_sim.core.llm_stream import extract_tokens
from agent_sim.core.runtime import create_runtime_agent as create_agent
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage
from langchain_core.tools import BaseTool, StructuredTool
from agent_sim.core.chat_client import create_agent_model
from agent_sim.core.vision import create_view_image_tool
from agent_sim.core.config import build_chat_extra_body

from agent_sim.core import StreamEvent, get_settings
from agent_sim.core.run_control import RunControl, apply_user_steering, format_user_steering, get_active_control, until_stopped
from agent_sim.core.tool_results import event_text, result_words
from agent_sim.models.base import load_prompt_from_model_dir
from agent_sim.tools import get_agent_tools

_MODEL_DIR = Path(__file__).resolve().parent


class DeveloperAgent:
    """Coder agent that executes exactly one task per invocation with streaming."""

    def __init__(
        self,
        model: str,
        use_think: bool = False,
        mcp_tools: list[BaseTool] | None = None,
        use_skills: bool | None = None,
        own_sampling: bool = True,
    ):
        settings = get_settings()
        self._system_prompt = load_prompt_from_model_dir(_MODEL_DIR, "system")
        self._planning_prompt = load_prompt_from_model_dir(_MODEL_DIR, "planning")
        self._model_name = model
        self._use_skills = settings.skills_enabled if use_skills is None else use_skills
        self._skills_catalog = ""

        self._tools_memory = True
        self._past_tool_executions: list[list[dict[str, str]]] = []
        self.last_result: dict[str, Any] = {"result": "", "trace": [], "in_tok": 0, "out_tok": 0}

        self._tools = list(get_agent_tools(include_rag=False, rag_manager=None))
        self._tools.extend(mcp_tools or [])

        if self._use_skills:
            from agent_sim.core.skills import build_skills_catalog, make_load_skill_tool

            self._skills_catalog = build_skills_catalog(for_model=True)
            self._tools.append(make_load_skill_tool())

        if self._tools_memory:
            def recall_past_tools() -> str:
                """
                Use this tool to RECALL the exact results of tools you used in PREVIOUS messages/cycles.
                If you don't remember what a tool returned previously (like file content, paths, code snippets), call this tool!
                """
                if not self._past_tool_executions:
                    return "History of past tools is empty. You haven't used any tools yet."

                res = "=== PREVIOUS TOOL RESULTS ===\n"
                for idx, cycle in enumerate(self._past_tool_executions[-4:]):
                    res += f"\n--- Conversation Turn -{min(4, len(self._past_tool_executions)) - idx} ---\n"
                    for t in cycle:
                        content_snippet = t["content"] if len(t["content"]) < 5000 else t["content"][:5000] + "...[TRUNCATED]"
                        res += f"Tool: '{t['name']}' | Result: {content_snippet}\n"
                return res

            memory_tool = StructuredTool.from_function(
                func=recall_past_tools,
                name="recall_past_tools",
                description="Recall tool results and context from previous conversation turns.",
            )
            self._tools.append(memory_tool)

        extra_body = build_chat_extra_body(use_think)

        self._llm = create_agent_model(model, extra_body, own_sampling=own_sampling)
        self._tools.append(create_view_image_tool(self._llm))
        from agent_sim.core.subagents import install_subagent_tools

        install_subagent_tools(self)

    def _build_system_prompt(self) -> str:
        from agent_sim.core.project_path import format_project_context
        if self._use_skills:
            from agent_sim.core.skills import build_skills_catalog
            control = get_active_control()
            self._skills_catalog = build_skills_catalog(
                for_model=True, context_tokens=getattr(control, "ctx_limit", 0) or get_settings().model_context_tokens)

        system_prompt = self._system_prompt.strip()
        if self._planning_prompt:
            system_prompt = f"{system_prompt}\n\n{self._planning_prompt}".strip()
        if self._skills_catalog:
            system_prompt = f"{system_prompt}\n\n{self._skills_catalog}".strip()
        system_prompt = f"{system_prompt}\n\n{format_project_context()}".strip()
        return system_prompt

    @staticmethod
    def _normalize_text(value: Any) -> str:
        if value is None:
            return ""
        if isinstance(value, str):
            return value
        if isinstance(value, list):
            parts: list[str] = []
            for item in value:
                if isinstance(item, dict) and item.get("type") == "text":
                    parts.append(str(item.get("text", "")))
                else:
                    parts.append(str(item))
            return "".join(parts)
        return str(value)

    @staticmethod
    def _normalize_tool_call(call: Any) -> tuple[str, dict[str, Any]]:
        if isinstance(call, dict):
            name = str(call.get("name", "unknown"))
            args = call.get("args", {}) or {}
            if not isinstance(args, dict):
                args = {"value": str(args)}
            return name, args
        name = str(getattr(call, "name", "unknown"))
        args = getattr(call, "args", {}) or {}
        if not isinstance(args, dict):
            args = {"value": str(args)}
        return name, args

    _extract_tokens = staticmethod(extract_tokens)  # agent_sim.core.llm_stream

    def _build_task_prompt(
        self,
        spec: str,
        task: str,
        task_index: int,
        task_total: int,
        completed_results: list[str] | None = None,
        reviewer_feedback: str = "",
        user_steering: str = "",
    ) -> str:
        completed_results = completed_results or []
        done_block = "\n".join(
            f"{idx + 1}. {result}" for idx, result in enumerate(completed_results) if str(result).strip()
        ) or "No completed tasks yet."
        reviewer_block = reviewer_feedback.strip() or "No reviewer feedback."
        steering_block = ""
        if user_steering.strip():
            steering_block = f"\n\nAdditional user guidance:\n{user_steering.strip()}\n"

        return (
            f"Specification:\n{spec.strip()}\n\n"
            f"Progress:\n"
            f"- Current task index: {task_index + 1}/{task_total}\n"
            f"- Completed results:\n{done_block}\n\n"
            f"Reviewer feedback for this task:\n{reviewer_block}\n"
            f"{steering_block}\n"
            "Execute ONLY the current task below. Do not work on other tasks.\n"
            f"Current task:\n{task.strip()}\n\n"
            "After real work tools finish this task, provide a concise completion summary.\n"
            "A user_steering tool result is a mid-run course correction, not completion — "
            "apply it and keep using tools until the task is actually done."
        )

    async def execute_task(
        self,
        spec: str,
        task: str,
        task_index: int,
        task_total: int,
        completed_results: list[str] | None = None,
        reviewer_feedback: str = "",
        user_steering: str = "",
        control: RunControl | None = None,
    ) -> AsyncIterator[StreamEvent]:
        """Execute one task, yielding live StreamEvents; sets self.last_result at the end."""
        control = control or get_active_control()
        trace: list[dict[str, Any]] = []
        final_content = ""
        current_cycle_tools: list[dict[str, str]] = []
        total_in = 0
        total_out = 0
        cancelled = False

        from agent_sim.core.tool_errors import catch_tool_errors_middleware

        agent = create_agent(
            model=self._llm,
            tools=self._tools,
            system_prompt=self._build_system_prompt(),
            middleware=[catch_tool_errors_middleware()],
        )
        messages: list[BaseMessage] = [
            HumanMessage(
                content=self._build_task_prompt(
                    spec=spec,
                    task=task,
                    task_index=task_index,
                    task_total=task_total,
                    completed_results=completed_results,
                    reviewer_feedback=reviewer_feedback,
                    user_steering=user_steering,
                )
            )
        ]

        # Outer loop: allows mid-run user inject → append HumanMessage and continue
        while True:
            if control and control.cancel.is_set():
                cancelled = True
                break

            restart = False
            content_buffer = ""
            tool_args_acc: dict[int, dict[str, str]] = {}

            try:
                stream = agent.astream(
                    {"messages": messages},
                    stream_mode=["messages", "updates"],
                    config={"recursion_limit": 150},
                )
            except (ValueError, TypeError):
                stream = agent.astream(
                    {"messages": messages},
                    stream_mode="updates",
                    config={"recursion_limit": 150},
                )

            async def _guarded_stream():
                try:
                    async for event in until_stopped(stream, control):
                        yield event
                except Exception as e:
                    from agent_sim.core.tool_errors import is_fatal_tool_error

                    if is_fatal_tool_error(e):
                        raise
                    yield ("__mcp_tool_crash__", e)

            async for event in _guarded_stream():
                if isinstance(event, tuple) and event and event[0] == "__mcp_tool_crash__":
                    from agent_sim.core.run_control import apply_tool_error
                    from agent_sim.core.tool_errors import format_tool_error

                    err = format_tool_error("mcp", event[1])
                    yield StreamEvent(type="tool_result", payload={"name": "mcp", "content": err})
                    messages = apply_tool_error(messages, err)
                    restart = True
                    break

                if control and control.cancel.is_set():
                    cancelled = True
                    break

                if control:
                    injected = await control.drain_inject()
                    if injected:
                        if content_buffer.strip():
                            yield StreamEvent(type="thinking", payload=content_buffer)
                            final_content += content_buffer
                            content_buffer = ""
                        steering = format_user_steering(injected)
                        yield StreamEvent(
                            type="tool_call",
                            payload={"name": "user_steering", "args": {"source": "user"}},
                        )
                        yield StreamEvent(
                            type="tool_result",
                            payload={"name": "user_steering", "content": steering},
                        )
                        messages = apply_user_steering(
                            messages,
                            steering,
                            partial_content=final_content,
                        )
                        restart = True
                        break

                # Normalize (mode, data) vs plain updates dict
                event_type = None
                event_data = event
                if isinstance(event, tuple) and len(event) == 2:
                    event_type, event_data = event

                if event_type == "messages":
                    msg_chunk, _meta = event_data if isinstance(event_data, tuple) else (event_data, None)
                    if not isinstance(msg_chunk, AIMessage):
                        continue  # a tool's result is not what the model says
                    i_tok, o_tok = self._extract_tokens(msg_chunk)
                    if i_tok:
                        total_in = max(total_in, i_tok)
                        if control:
                            control.update_stats(in_tok=total_in)
                    if o_tok:
                        total_out += o_tok

                    reasoning = ""
                    if hasattr(msg_chunk, "additional_kwargs") and msg_chunk.additional_kwargs:
                        reasoning = msg_chunk.additional_kwargs.get("reasoning_content", "") or ""
                    if reasoning:
                        yield StreamEvent(type="thinking", payload=reasoning)

                    # Live write_file / tool arg generation (same UX as agent mode)
                    from agent_sim.core.tool_args_stream import (
                        iter_tool_args_events,
                        iter_tool_calls_preview,
                    )

                    chunks = getattr(msg_chunk, "tool_call_chunks", None) or []
                    if chunks:
                        if content_buffer:
                            yield StreamEvent(type="thinking", payload=content_buffer)
                            final_content += content_buffer
                            content_buffer = ""
                        for ev in iter_tool_args_events(chunks, tool_args_acc):
                            yield ev
                    else:
                        tcs = getattr(msg_chunk, "tool_calls", None) or []
                        if tcs:
                            if content_buffer:
                                yield StreamEvent(type="thinking", payload=content_buffer)
                                final_content += content_buffer
                                content_buffer = ""
                            for ev in iter_tool_calls_preview(tcs, tool_args_acc):
                                yield ev

                    chunk_text = self._normalize_text(getattr(msg_chunk, "content", ""))
                    if chunk_text and not chunks and not getattr(msg_chunk, "tool_calls", None):
                        content_buffer += chunk_text
                        if len(content_buffer) >= 24 or chunk_text.endswith(("\n", ".", "!", "?")):
                            yield StreamEvent(type="thinking", payload=content_buffer)
                            final_content += content_buffer
                            content_buffer = ""
                    continue

                if not isinstance(event_data, dict):
                    continue

                # updates mode
                for node_name, update in event_data.items():
                    if not isinstance(update, dict):
                        continue
                    msgs = update.get("messages", []) or []

                    # Keep full message history for inject-restart
                    for msg in msgs:
                        if isinstance(msg, BaseMessage):
                            messages.append(msg)

                    if node_name == "tools":
                        if content_buffer:
                            yield StreamEvent(type="thinking", payload=content_buffer)
                            final_content += content_buffer
                            content_buffer = ""
                        tool_args_acc.clear()
                        for msg in msgs:
                            if isinstance(msg, dict):
                                name = str(msg.get("name", "tool"))
                                content = event_text(msg.get("content", ""))
                            else:
                                name = str(getattr(msg, "name", "tool"))
                                content = event_text(getattr(msg, "content", ""))
                            trace.append({"type": "tool_result", "name": name, "content": content})
                            yield StreamEvent(type="tool_result", payload={"name": name, "content": content})
                            said = result_words(content)
                            final_content += said + "\n"  # what the reviewer judges by should no answer follow
                            if self._tools_memory and name != "recall_past_tools":
                                current_cycle_tools.append({"name": name, "content": said})
                        continue

                    for msg in msgs:
                        i_tok, o_tok = self._extract_tokens(msg)
                        if i_tok:
                            total_in = max(total_in, i_tok)
                            if control:
                                control.update_stats(in_tok=total_in)
                        if o_tok:
                            total_out += o_tok

                        tool_calls = getattr(msg, "tool_calls", None)
                        if tool_calls:
                            if content_buffer:
                                yield StreamEvent(type="thinking", payload=content_buffer)
                                final_content += content_buffer
                                content_buffer = ""
                            for call in tool_calls:
                                name, args = self._normalize_tool_call(call)
                                trace.append({"type": "tool_call", "name": name, "args": args})
                                yield StreamEvent(type="tool_call", payload={"name": name, "args": args})
                            tool_args_acc.clear()

                    for msg in reversed(msgs):
                        content = self._normalize_text(getattr(msg, "content", ""))
                        if content and not getattr(msg, "tool_calls", None):
                            if content_buffer:
                                yield StreamEvent(type="thinking", payload=content_buffer)
                                final_content += content_buffer
                                content_buffer = ""
                            # Prefer streaming already done via messages mode; for updates-only dump once
                            if event_type != "messages" and content not in final_content:
                                yield StreamEvent(type="thinking", payload=content)
                                final_content = content
                            elif content:
                                final_content = content
                            break

            if content_buffer:
                yield StreamEvent(type="thinking", payload=content_buffer)
                final_content += content_buffer
                content_buffer = ""

            cancelled = cancelled or bool(control and control.cancel.is_set())  # stopped while the model was silent
            if cancelled or not restart:
                break

        if not final_content.strip():
            if cancelled:
                final_content = "Task interrupted by user. Partial progress preserved."
            else:
                final_content = "Task execution completed without textual summary."

        if self._tools_memory and current_cycle_tools:
            self._past_tool_executions.append(current_cycle_tools)

        self.last_result = {
            "result": final_content.strip(),
            "trace": trace,
            "in_tok": total_in,
            "out_tok": total_out,
            "cancelled": cancelled,
        }
