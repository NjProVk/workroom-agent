"""Planner node: converts a specification into an ordered task list."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, AsyncIterator

from agent_sim.core.runtime import create_runtime_agent as create_agent
from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage
from langchain_core.tools import BaseTool
from agent_sim.core.chat_client import ChatOpenAI
from agent_sim.core.config import build_chat_extra_body, llm_api_key, llm_base_url

from agent_sim.core import StreamEvent, get_settings
from agent_sim.models.base import load_prompt_from_model_dir
from agent_sim.tools import get_agent_tools
from agent_sim.core.debug import ignored as _ignored

_MODEL_DIR = Path(__file__).resolve().parent


class PlannerAgent:
    """Team lead agent for decomposition into executable tasks."""

    def __init__(
        self,
        model: str,
        use_think: bool = False,
        mcp_tools: list[BaseTool] | None = None,
    ):
        settings = get_settings()
        self._system_prompt = load_prompt_from_model_dir(_MODEL_DIR, "system")
        self._planning_prompt = load_prompt_from_model_dir(_MODEL_DIR, "planning")
        self.last_result: list[str] = []

        self._tools = list(get_agent_tools(include_rag=False, rag_manager=None))
        self._tools.extend(mcp_tools or [])

        extra_body = build_chat_extra_body(use_think)

        self._agent_llm = ChatOpenAI(
            model=model,
            base_url=llm_base_url(),
            api_key=llm_api_key(),
            temperature=0.6,
            stream_usage=True,
            top_p=0.95,
            presence_penalty=0.0,
            extra_body=extra_body,
        )

        self._json_llm = ChatOpenAI(
            model=model,
            base_url=llm_base_url(),
            api_key=llm_api_key(),
            temperature=0.6,
            stream_usage=True,
            top_p=0.95,
            presence_penalty=0.0,
            extra_body=extra_body,
        )

    def _build_system_prompt(self) -> str:
        system_prompt = self._system_prompt.strip()
        if self._planning_prompt:
            system_prompt = f"{system_prompt}\n\n{self._planning_prompt}".strip()
        return system_prompt

    @staticmethod
    def _extract_json_block(text: str) -> str:
        fence_match = re.search(r"```(?:json)?\s*(.*?)\s*```", text, re.DOTALL | re.IGNORECASE)
        if fence_match:
            return fence_match.group(1).strip()
        return text.strip()

    @staticmethod
    def _normalize_text(value: Any) -> str:
        if value is None:
            return ""
        if isinstance(value, str):
            return value
        if isinstance(value, list):
            parts: list[str] = []
            for block in value:
                if isinstance(block, str):
                    parts.append(block)
                elif isinstance(block, dict) and block.get("type") == "text":
                    parts.append(str(block.get("text", "")))
            return "".join(parts)
        return str(value)

    @classmethod
    def _parse_tasks(cls, raw: str) -> list[str]:
        payload = cls._extract_json_block(raw)

        try:
            parsed = json.loads(payload)
            if isinstance(parsed, list):
                out = [str(item).strip() for item in parsed if str(item).strip()]
                if out:
                    return out
            if isinstance(parsed, dict):
                tasks = parsed.get("tasks")
                if isinstance(tasks, list):
                    out = [str(item).strip() for item in tasks if str(item).strip()]
                    if out:
                        return out
        except Exception as error:
            _ignored("models/orchestrator/planner/agent.py:108", error)

        lines = []
        for line in raw.splitlines():
            cleaned = re.sub(r"^\s*(?:[-*]|\d+[.)])\s+", "", line).strip()
            if cleaned:
                lines.append(cleaned)
        return lines

    @staticmethod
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

    async def plan_stream(
        self,
        spec: str,
        max_retries: int = 3,
    ) -> AsyncIterator[StreamEvent]:
        """Stream planner exploration + task drafting live."""
        agent_payload = (
            "You are the Planner. First, use your tools to inspect the project directory, "
            "read existing core files, and understand the architecture.\n\n"
            "Then, based on the specification below and your findings, write a highly detailed, "
            "sequential implementation plan. You do not need to format it as JSON yet, just write clear text.\n\n"
            f"Specification:\n{spec.strip()}"
        )

        from agent_sim.core.tool_errors import catch_tool_errors_middleware

        agent = create_agent(
            model=self._agent_llm,
            tools=self._tools,
            system_prompt=self._build_system_prompt(),
            middleware=[catch_tool_errors_middleware()],
        )

        messages: list[BaseMessage] = [HumanMessage(content=agent_payload)]
        draft_plan = ""
        content_buffer = ""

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
                async for event in stream:
                    yield event
            except Exception as e:
                from agent_sim.core.tool_errors import is_fatal_tool_error

                if is_fatal_tool_error(e):
                    raise
                yield ("__mcp_tool_crash__", e)

        async for event in _guarded_stream():
            if isinstance(event, tuple) and event and event[0] == "__mcp_tool_crash__":
                from agent_sim.core.tool_errors import format_tool_error

                err = format_tool_error("mcp", event[1])
                yield StreamEvent(type="thinking", payload=f"\n[planner] MCP/tool error (continuing):\n{err}\n")
                if not draft_plan.strip():
                    draft_plan = f"Tool error during planning: {err}"
                continue

            event_type = None
            event_data = event
            if isinstance(event, tuple) and len(event) == 2:
                event_type, event_data = event

            if event_type == "messages":
                msg_chunk, _meta = (
                    event_data if isinstance(event_data, tuple) else (event_data, None)
                )
                reasoning = ""
                if hasattr(msg_chunk, "additional_kwargs") and msg_chunk.additional_kwargs:
                    reasoning = msg_chunk.additional_kwargs.get("reasoning_content", "") or ""
                if reasoning:
                    yield StreamEvent(type="thinking", payload=reasoning)

                chunk_text = self._normalize_text(getattr(msg_chunk, "content", ""))
                if chunk_text:
                    content_buffer += chunk_text
                    if len(content_buffer) >= 24 or chunk_text.endswith(("\n", ".", "!", "?")):
                        yield StreamEvent(type="thinking", payload=content_buffer)
                        draft_plan += content_buffer
                        content_buffer = ""

                # Stream tool arg generation briefly
                chunks = getattr(msg_chunk, "tool_call_chunks", None) or []
                if chunks:
                    for tc in chunks:
                        name = (
                            tc.get("name")
                            if isinstance(tc, dict)
                            else getattr(tc, "name", None)
                        )
                        if name:
                            yield StreamEvent(
                                type="thinking",
                                payload=f"\n[planner tool] {name}…\n",
                            )
                continue

            if not isinstance(event_data, dict):
                continue

            for node_name, update in event_data.items():
                if not isinstance(update, dict):
                    continue
                msgs = update.get("messages", []) or []

                if node_name == "tools":
                    if content_buffer:
                        yield StreamEvent(type="thinking", payload=content_buffer)
                        draft_plan += content_buffer
                        content_buffer = ""
                    for msg in msgs:
                        if isinstance(msg, dict):
                            name = str(msg.get("name", "tool"))
                            content = self._normalize_text(msg.get("content", ""))
                        else:
                            name = str(getattr(msg, "name", "tool"))
                            content = self._normalize_text(getattr(msg, "content", ""))
                        yield StreamEvent(
                            type="tool_result",
                            payload={"name": name, "content": content},
                        )
                    continue

                for msg in msgs:
                    tool_calls = getattr(msg, "tool_calls", None)
                    if tool_calls:
                        if content_buffer:
                            yield StreamEvent(type="thinking", payload=content_buffer)
                            draft_plan += content_buffer
                            content_buffer = ""
                        for call in tool_calls:
                            name, args = self._normalize_tool_call(call)
                            yield StreamEvent(
                                type="tool_call",
                                payload={"name": name, "args": args},
                            )

                for msg in reversed(msgs):
                    content = self._normalize_text(getattr(msg, "content", ""))
                    if content and not getattr(msg, "tool_calls", None):
                        if event_type != "messages":
                            # updates-only fallback: show final text once
                            if content not in draft_plan:
                                yield StreamEvent(type="thinking", payload=content)
                            draft_plan = content
                        elif content:
                            draft_plan = content if not draft_plan else draft_plan
                        break

        if content_buffer:
            yield StreamEvent(type="thinking", payload=content_buffer)
            draft_plan += content_buffer
            content_buffer = ""

        if not draft_plan.strip():
            draft_plan = "No plan generated."

        # === Stage 2: format to JSON (stream visible text) ===
        yield StreamEvent(
            type="thinking",
            payload="\n[planner] Formatting task list as JSON…\n",
        )

        formatter_system = (
            "You are a strict data formatter. Convert the provided text plan into a STRICT JSON array of strings. "
            "Each string must describe a single actionable task including specific file paths.\n"
            "Output ONLY valid JSON. No markdown, no explanations."
        )

        raw_json = ""
        tasks: list[str] = []
        format_input = draft_plan

        for attempt in range(max_retries):
            try:
                raw_json = ""
                async for chunk in self._json_llm.astream(
                    [
                        SystemMessage(content=formatter_system),
                        HumanMessage(content=format_input),
                    ]
                ):
                    text = self._normalize_text(getattr(chunk, "content", ""))
                    if text:
                        raw_json += text
                        yield StreamEvent(type="thinking", payload=text)

                tasks = self._parse_tasks(raw_json.strip())
                if tasks:
                    break

                if attempt < max_retries - 1:
                    format_input = (
                        f"Previous attempt produced no valid tasks. "
                        f"Raw output was: {raw_json[:500]}\n\n"
                        f"Please produce a STRICT JSON array of task strings now."
                    )
                    yield StreamEvent(
                        type="thinking",
                        payload=f"\n[planner] Retry JSON format ({attempt + 2}/{max_retries})…\n",
                    )
            except Exception:
                if attempt < max_retries - 1:
                    format_input = (
                        f"LLM call failed on attempt {attempt + 1}. "
                        f"Please retry producing a STRICT JSON array of task strings."
                    )

        if not tasks:
            lines = []
            for line in draft_plan.splitlines():
                cleaned = re.sub(r"^\s*(?:[-*]|\d+[.)])\s+", "", line).strip()
                if cleaned:
                    lines.append(cleaned)
            tasks = lines if lines else ["Resolve user request end-to-end."]

        self.last_result = tasks

    async def plan(self, spec: str, max_retries: int = 3) -> list[str]:
        """Return a list of concrete sequential development tasks."""
        async for _ in self.plan_stream(spec, max_retries=max_retries):
            pass
        return self.last_result
