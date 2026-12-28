"""Agent model: plan-first ReAct with tools, optional RAG and MCP."""
import re
import json
import inspect
import time
from pathlib import Path
from typing import AsyncIterator, Any, cast

from agent_sim.core.runtime import create_runtime_agent as create_agent
from agent_sim.core.chat_client import ChatOpenAI as VisionChatOpenAI
from agent_sim.core.vision import create_view_image_tool
from langchain_core.messages import HumanMessage, AIMessage, SystemMessage, BaseMessage, ToolMessage
from langchain_core.tools import BaseTool, StructuredTool

from agent_sim.models.base import BaseModel, load_prompt_from_model_dir
from agent_sim.core import StreamEvent, get_settings, build_chat_extra_body, llm_api_key, is_openrouter_host
from agent_sim.core.config import llm_base_url
from agent_sim.core.model_retry import words
from agent_sim.core.subagents import too_long
from agent_sim.core.llm_stream import (
    extract_prompt_cache_tokens,
    extract_tokens,
    TurnUsage,
    extract_reasoning_delta,
    attach_plan_to_last_human,
    new_openrouter_session_id,
)
from agent_sim.core.think_stream import (
    ThinkStream, advance_line_col, classify_think_close, split_partial_tag, think_close_is_midline,
)
from agent_sim.rag import RAGManager
from agent_sim.tools import get_agent_tools, get_planning_tools

_MODEL_DIR = Path(__file__).resolve().parent


# What the history keeps of a turn that ended without the answer it should have (the reader is told in
# their own language).
ENDED_NOTES = {
    "empty": "[The answer is empty: the model wrote no text.]",
    "content_filter": "[No answer: the model server's content filter withheld it.]",
    "length": "[The answer was cut off at the model's output limit.]",
    "too_long": "[No answer: the conversation is longer than the model's context.]",
}
HOW_ENDED = {"length": "length", "max_tokens": "length", "content_filter": "content_filter", "safety": "content_filter",
             "refusal": "content_filter"}


def _how_ended(message) -> str:
    metadata = getattr(message, "response_metadata", None) or {}
    return HOW_ENDED.get(str(metadata.get("finish_reason") or metadata.get("stop_reason") or "").lower(), "")


async def _no_plan():
    """Stands in for the planning step when planning is off: no events, no plan."""
    return
    yield  # an async generator that yields nothing


def _with_call(payload: dict, source: Any, key: str) -> dict:
    """The event with its call's id (a tool call's "id", a tool message's "tool_call_id"), when the
    model server gave one: two calls of one tool in a step then keep their own results apart. A
    result that came as an error says so ("failed"); an MCP server's always says which it is."""
    found = source.get(key) if isinstance(source, dict) else getattr(source, key, None)
    if isinstance(source, ToolMessage):
        from agent_sim.core.tool_meta import get_tool_meta
        if source.status == "error" or get_tool_meta(str(source.name or "")).is_mcp:
            payload = {**payload, "failed": source.status == "error"}
    return {**payload, "call_id": str(found)} if found else payload


class AgentModel(BaseModel):
    """Plan-first ReAct agent: creates a plan, then executes it with tools."""

    def __init__(
            self,
            use_rag: bool = False,
            model: str | None = None,
            use_think: bool = False,
            mcp_tools: list[BaseTool] | None = None,
            tools_memory: bool = False,
            deep_research: bool = False,
            use_skills: bool | None = None,
            persistent_memory: bool = False,
            plan_read: bool | None = None,
    ):

        sys_prom_md = "system"
        sys_plan_md = "planning"
        skills = get_settings().skills_enabled if use_skills is None else use_skills

        # system_* is the executor's prompt, planning_* the planner's.
        if use_rag:
            sys_prom_md = "system_rag_mode"
            sys_plan_md = "planning_rag_mode"
        elif deep_research:
            sys_prom_md = "system_deep_research"
            sys_plan_md = "planning_deep_research_skills" if skills else "planning_deep_research"
        elif skills:
            sys_prom_md = "system_skills"
            sys_plan_md = "planning_skills"

        system_prompt = load_prompt_from_model_dir(_MODEL_DIR, sys_prom_md)

        super().__init__(system_prompt=system_prompt)
        settings = get_settings()
        model_name = model or settings.model
        from agent_sim.core.model_info import fetch_model_info
        self._model_info = fetch_model_info(preferred_id=model_name)
        self._ctx_limit = self._model_info.ctx_limit or settings.model_context_tokens

        self._model_name = model_name
        self._use_think = use_think
        self._rag_manager = RAGManager() if use_rag else None
        self._mcp_tools = mcp_tools or []
        self._planning_prompt = load_prompt_from_model_dir(_MODEL_DIR, sys_plan_md)
        self._use_skills = settings.skills_enabled if use_skills is None else use_skills
        self._plan_read = settings.plan_read if plan_read is None else bool(plan_read)
        self._planning_tools = list(get_planning_tools()) if self._plan_read else []
        # Plan with the executor's own system prompt and tools, the planning instructions at the
        # end (a host turns it on): both requests then share everything before the user's message,
        # and a server with one cache slot does not read the whole conversation twice per turn.
        self._plan_shared = False
        # Off: each message is acted on at once, without the separate planning step.
        self.planning = True
        self._skills_catalog = ""
        self._pending_skill_inject = ""

        # --- THE TOOL MEMORY ---
        self._tools_memory = tools_memory
        self._persistent_memory = persistent_memory
        self._past_tool_executions = []

        tools = list(get_agent_tools(include_rag=use_rag, rag_manager=self._rag_manager))
        tools.extend(self._mcp_tools)

        if self._use_skills:
            from agent_sim.core.skills import build_skills_catalog, make_load_skill_tool

            self._skills_catalog = build_skills_catalog(for_model=True, context_tokens=self._ctx_limit)
            tools.append(make_load_skill_tool())
            if self._skills_catalog:
                self._append_to_system_prompt(self._skills_catalog)

        if self._tools_memory:
            def recall_past_tools() -> str:
                """
                Use this tool to RECALL the exact results of tools you used in PREVIOUS messages/cycles.
                If you don't remember what a tool returned previously (like file content, paths, code snippets), call this tool!
                """
                from agent_sim.core.session_io import recall_text_for_mode

                return recall_text_for_mode(self)

            memory_tool = StructuredTool.from_function(
                func=recall_past_tools,
                name="recall_past_tools",
                description="Recall tool results and context from previous conversation turns."
            )
            tools.append(memory_tool)

        self._tools = tools
        self._display_name = self._model_info.display_name or model_name
        self.memory.set_context_limit(self._ctx_limit)
        self._is_openrouter = is_openrouter_host(settings.ollama_host)
        self._session_id = new_openrouter_session_id() if self._is_openrouter else ""

        extra_body = build_chat_extra_body(
            use_think,
            host=settings.ollama_host,
            session_id=self._session_id or None,
        )

        # OpenRouter or llama.cpp: extra_body and api_key follow ollama_host
        llm_kwargs: dict[str, Any] = {
            "model": model_name,
            "base_url": llm_base_url(),
            "api_key": llm_api_key(host=settings.ollama_host),
            "temperature": 0.6,
            "stream_usage": True,
            "top_p": 0.95,
            "presence_penalty": 0.0,
            "extra_body": extra_body,
        }
        if self._session_id:
            llm_kwargs["default_headers"] = {"X-Session-Id": self._session_id}
        self._llm = VisionChatOpenAI(**llm_kwargs)
        self._tools.append(create_view_image_tool(self._llm))
        from agent_sim.core.subagents import install_subagent_tools

        install_subagent_tools(self)

    def _append_to_system_prompt(self, extra: str) -> None:
        """Append text to the ChatMemory SystemMessage (or create one)."""
        if not extra:
            return
        msgs = self.memory._messages  # noqa: SLF001 — intentional in-package update
        for i, m in enumerate(msgs):
            if isinstance(m, SystemMessage):
                content = str(m.content).rstrip()
                msgs[i] = SystemMessage(content=f"{content}\n\n{extra}")
                return
        msgs.insert(0, SystemMessage(content=extra))

    def _execution_system(self) -> str:
        """The executor's system prompt: stable across turns (no per-turn plan) so a server's
        prompt cache keeps it."""
        from agent_sim.core.project_path import format_project_context

        base_system = ""
        for m in self.memory.get_all():
            if isinstance(m, SystemMessage):
                base_system = str(m.content)
                break
        project_block = format_project_context()
        return (
            f"{base_system.rstrip()}\n\n{project_block}\n\n"
            "## EXECUTION PHASE\n"
            "If the latest user message contains a <plan> block, execute that plan.\n"
            "CRITICAL RULES FOR EXECUTION:\n"
            "1. Call tools through the tool interface you were given; never write a tool call as text (no XML, no JSON in your reply).\n"
            "2. Calls that do not depend on each other (reading several files, a search and a listing) may go together in one step; "
            "a call that needs another's result waits for it.\n"
            "3. Wait for each tool's real result before you rely on it; never predict or invent one.\n"
            "4. If you have finished using tools and have the final answer, answer the user normally.\n"
            "5. For browser_navigate / screenshots of local HTML, use Absolute path / file:// URL "
            "from write_file results (or Working Project Directory + relative path). Never invent paths.\n"
            "6. A user_steering tool result is a mid-run course correction, not a new question "
            "and not permission to wrap up. Apply it and keep using tools until the original task is done."
        )

    def _request_overhead(self) -> int:
        """Tokens every request of a turn carries beside its messages: the system prompt and the tools."""
        try:
            from agent_sim.core.summarize import SUMMARY_NAME, overhead_of
            system = next((str(message.content) for message in self.memory.get_all()
                           if isinstance(message, SystemMessage) and message.name != SUMMARY_NAME), "")
            mark = (len(system), len(self._tools or []))
            if getattr(self, "_overhead_for", None) != mark:
                # The execution rules and the project's block that _execution_system adds: about 300.
                self._overhead_for, self._overhead = mark, overhead_of(system, self._tools) + 300
            return self._overhead
        except Exception:
            return 0

    def _build_agent(self, system_with_plan: str):
        """Build agent using the new langchain v1.0 create_agent."""
        from agent_sim.core.tool_errors import catch_tool_errors_middleware

        return create_agent(
            model=self._llm,
            tools=self._tools,
            system_prompt=system_with_plan,
            ctx_limit=self._ctx_limit,
            middleware=[catch_tool_errors_middleware()],
        )

    _extract_tokens = staticmethod(extract_tokens)  # agent_sim.core.llm_stream

    @staticmethod
    def _iter_tool_args_events(chunks, acc):
        from agent_sim.core.tool_args_stream import iter_tool_args_events

        yield from iter_tool_args_events(chunks, acc)

    @staticmethod
    def _iter_tool_calls_preview(tool_calls, acc):
        from agent_sim.core.tool_args_stream import iter_tool_calls_preview

        yield from iter_tool_calls_preview(tool_calls, acc)

    async def _create_plan_with_tools(self, user_message: str) -> AsyncIterator[tuple[str, Any]]:
        from agent_sim.core.project_path import format_project_context
        from agent_sim.models.agent.plan_read import (
            PLAN_READ_REMINDER,
            build_plan_read_system_prompt,
            stream_plan_with_file_tools,
        )

        from agent_sim.core.tool_search import format_tool_catalog_for_prompt
        exec_tools = format_tool_catalog_for_prompt(self._tools)
        read_tools = "\n".join(f"- {t.name}: {t.description}" for t in self._planning_tools)
        system_prompt = build_plan_read_system_prompt(
            planning_prompt=self._planning_prompt,
            project_block=format_project_context(),
            exec_tools_description=exec_tools,
            read_tools_description=read_tools,
            skills_block=self._skills_catalog or "",
        )

        all_msgs = self.memory.get_all()
        messages: list[BaseMessage] = []
        if len(all_msgs) > 1:
            messages.extend(all_msgs[1:-1])
            messages.append(HumanMessage(content=f"{all_msgs[-1].content}{PLAN_READ_REMINDER}"))
        else:
            messages.append(HumanMessage(content=f"{user_message}{PLAN_READ_REMINDER}"))

        async for item in stream_plan_with_file_tools(
            llm=self._llm,
            tools=self._planning_tools,
            system_prompt=system_prompt,
            messages=messages,
            message_text=self._message_text,
            extract_tokens=self._extract_tokens,
        ):
            yield item

    async def _create_plan_shared(self, user_message: str) -> AsyncIterator[tuple[str, Any]]:
        """The plan from the same request the executor sends (system prompt, tools, history),
        with the planning instructions after the user's message. Read-only tools may run when
        plan_read is on; anything else is refused by the runtime during this phase."""
        from agent_sim.core.runtime import planning_phase
        from agent_sim.core.working_memory import attach_text_to_last_human
        from agent_sim.models.agent.plan_read import shared_planning_note, stream_plan_with_file_tools

        messages = self._messages_to_langgraph()
        if not messages:
            messages = [HumanMessage(content=user_message)]
        note = shared_planning_note(self._planning_prompt, read=self._plan_read)
        messages = attach_text_to_last_human(messages, note)
        with planning_phase("read" if self._plan_read else "none"):
            async for item in stream_plan_with_file_tools(
                llm=self._llm,
                tools=self._tools,
                system_prompt=self._execution_system(),
                messages=messages,
                message_text=self._message_text,
                extract_tokens=self._extract_tokens,
                ctx_limit=self._ctx_limit,
            ):
                yield item

    async def _create_plan(self, user_message: str) -> AsyncIterator[tuple[str, Any]]:
        from agent_sim.models.agent.plan_read import extract_plan_text

        if self._plan_shared:
            async for item in self._create_plan_shared(user_message):
                yield item
            return

        if self._plan_read:
            # Separate prompt path — does not use enhanced_planning_prompt
            # (that block forbids tool calls and "explore first").
            async for item in self._create_plan_with_tools(user_message):
                yield item
            return

        from agent_sim.core.project_path import format_project_context

        from agent_sim.core.tool_search import format_tool_catalog_for_prompt
        tools_description = format_tool_catalog_for_prompt(self._tools)
        skills_block = f"\n{self._skills_catalog}\n" if self._skills_catalog else ""
        project_block = format_project_context()

        enhanced_planning_prompt = (
            f"{self._planning_prompt}\n\n"
            f"{project_block}\n\n"
            f"AVAILABLE TOOLS:\n{tools_description}\n"
            f"{skills_block}\n"
            "CRITICAL RULES FOR PLANNING:\n"
            "1. YOU ARE THE PLANNER, NOT THE EXECUTOR.\n"
            "2. DO NOT output ANY tool call syntax (no <invoke>, no <tool_call>, no JSON).\n"
            "3. You must ONLY output plain text thinking.\n"
            "4. You MUST wrap your text inside <plan> ... </plan> tags.\n"
            "5. If a skill matches the task, plan to call load_skill(name) first, then follow it.\n"
            "6. File paths are under the Working Project Directory above; "
            "never invent mcp_tools or other package paths for created files.\n"
            "7. ZERO STALLING / NO META-TALK: NEVER say 'I will first explore/inspect the project'. "
            "Plan the entire end-to-end task from start to finish IMMEDIATELY in one go.\n"
            "8. TREAT DISCOVERY AS A STEP: If something is unknown, make the discovery tool your Step 1, "
            "and immediately write all following steps based on expected outcomes.\n"
        )

        all_msgs = self.memory.get_all()
        messages = [SystemMessage(content=enhanced_planning_prompt)]

        # A strict reminder, appended to the last message
        strict_reminder = (
            "\n\n[SYSTEM: You are currently in the PLANNING PHASE. Do NOT answer the user directly yet. "
            "Your ONLY task is to output a <plan> block detailing the tools you WILL use. "
            "If no tools are needed (e.g., for general conversation or greetings), write a simple plan stating: "
            "'No tools required. I will answer the user directly in the execution phase.']"
        )

        # strict_reminder = (
        #     "\n\n[SYSTEM: You are currently in the PLANNING PHASE. Do NOT answer the user directly. "
        #     "Generate the COMPLETE end-to-end <plan> immediately. "
        #     "DO NOT stall or say you will check files first — output the entire structured plan from start to finish right now. "
        #     "If no tools are needed, write: 'No tools required. I will answer the user directly in the execution phase.']"
        # )

        if len(all_msgs) > 1:
            messages.extend(all_msgs[1:-1])
            # The user's last message, with the reminder
            last_msg = all_msgs[-1]
            messages.append(HumanMessage(content=f"{last_msg.content}{strict_reminder}"))
        else:
            messages.append(HumanMessage(content=f"{user_message}{strict_reminder}"))

        raw_plan = ""
        buffer = ""
        # The first <think>/</think> and <plan>/</plan> pair is structural.
        # </think> closes only at a line's end (not a mention in the text).
        in_think = False
        think_done = False
        think_col = 0
        think_prev = ""  # the last character already sent as thinking
        in_plan = False
        plan_done = False

        async for chunk in self._llm.astream(messages):
            native_think = extract_reasoning_delta(chunk)
            if native_think:
                yield ("chunk", native_think)

            text = self._message_text(getattr(chunk, "content", None))
            if text:
                raw_plan += text
                buffer += text

                out = ""
                while buffer:
                    if in_think:
                        close_i = buffer.find("</think>")
                        if close_i < 0:
                            safe, hold = self._split_partial_tag(buffer)
                            out += safe
                            if safe:
                                think_prev = safe[-1]
                            think_col = self._advance_line_col(think_col, safe)
                            buffer = hold
                            break
                        kind = self._classify_think_close(
                            buffer, close_i, think_col, think_prev
                        )
                        if kind == "hold":
                            keep_from = close_i if close_i == 0 else close_i - 1
                            before = buffer[:keep_from]
                            out += before
                            if before:
                                think_prev = before[-1]
                            think_col = self._advance_line_col(think_col, before)
                            buffer = buffer[keep_from:]
                            break
                        if kind == "mention":
                            end = close_i + len("</think>")
                            piece = buffer[:end]
                            out += piece
                            if piece:
                                think_prev = piece[-1]
                            think_col = self._advance_line_col(think_col, piece)
                            buffer = buffer[end:]
                            continue
                        out += buffer[:close_i]
                        out += "\n---\n"
                        buffer = buffer[close_i + len("</think>"):]
                        in_think = False
                        think_done = True
                        think_col = 0
                        think_prev = ""
                        continue

                    if in_plan:
                        idx = buffer.find("</plan>")
                        if idx == -1:
                            safe, hold = self._split_partial_tag(buffer)
                            out += safe
                            buffer = hold
                            break
                        out += buffer[:idx]
                        buffer = buffer[idx + len("</plan>"):]
                        in_plan = False
                        plan_done = True
                        continue

                    think_idx = -1 if think_done else buffer.find("<think>")
                    plan_idx = -1 if plan_done else buffer.find("<plan>")
                    candidates = [(i, t) for i, t in ((think_idx, "think"), (plan_idx, "plan")) if i != -1]
                    if not candidates:
                        match = re.search(r"<[^>]*$", buffer)
                        if match and not (think_done and plan_done):
                            tail = buffer[match.start():]
                            if (
                                "<think>".startswith(tail)
                                or "<plan>".startswith(tail)
                                or tail.startswith("<think")
                                or tail.startswith("<plan")
                                or (tail.startswith("</") and ">" not in tail)
                            ):
                                out += buffer[:match.start()]
                                buffer = buffer[match.start():]
                                break
                        out += buffer
                        buffer = ""
                        break

                    idx, kind = min(candidates, key=lambda x: x[0])
                    out += buffer[:idx]
                    if kind == "think":
                        buffer = buffer[idx + len("<think>"):]
                        in_think = True
                        think_col = 0
                        think_prev = ""
                    else:
                        buffer = buffer[idx + len("<plan>"):]
                        in_plan = True

                if out:
                    yield ("chunk", out)

            i_tok, o_tok = self._extract_tokens(chunk)
            cached, cache_write = extract_prompt_cache_tokens(chunk)
            if i_tok > 0 or o_tok > 0 or cached or cache_write:
                yield ("usage", {
                    "in": i_tok,
                    "out": o_tok,
                    "cached": cached,
                    "cache_write": cache_write,
                })

        if buffer:
            if in_think:
                close_i = buffer.find("</think>")
                if close_i >= 0:
                    # EOS: no more chunks will come; close a held </think>
                    yield (
                        "chunk",
                        buffer[:close_i] + "\n---\n" + buffer[close_i + len("</think>"):],
                    )
                else:
                    yield ("chunk", buffer)
            else:
                yield ("chunk", buffer)

        yield ("result", extract_plan_text(raw_plan))

    @staticmethod
    def _message_text(content: Any) -> str:
        """Normalize LangChain message content to plain text."""
        if content is None:
            return ""
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            parts: list[str] = []
            for block in content:
                if isinstance(block, str):
                    parts.append(block)
                elif isinstance(block, dict):
                    if block.get("type") == "text":
                        parts.append(str(block.get("text", "")))
                    elif "text" in block:
                        parts.append(str(block.get("text", "")))
                else:
                    text = getattr(block, "text", None)
                    if text:
                        parts.append(str(text))
            return "".join(parts)
        return str(content)

    # The <think> tag helpers live in agent_sim.core.think_stream (planning uses them too).
    _split_partial_tag = staticmethod(split_partial_tag)
    _advance_line_col = staticmethod(advance_line_col)
    _think_close_is_midline = staticmethod(think_close_is_midline)
    _classify_think_close = staticmethod(classify_think_close)

    def _messages_to_langgraph(self) -> list:
        all_msgs = self.memory.get_all()
        out = []
        for m in all_msgs:
            if isinstance(m, ToolMessage):
                # An image a tool returned stays in its result here: each request lays it out
                # (vision.prepare_vision_messages) after all the results of its step, and only for
                # a model that takes images. Put here as a user message right after its own result,
                # it came between the results of calls made together, and those after it answered
                # no call any more. (Results were once dropped here, and the model never saw
                # what its tools returned.)
                out.append(m)
                continue

            if isinstance(m, HumanMessage):
                out.append(m)
            elif isinstance(m, AIMessage):
                # tool_calls must be carried along:
                # (without them the server refuses a ToolMessage that answers no call)
                # Preserve vendor reasoning and native call metadata on restored
                # tool turns, as well as the call/result identifiers.
                if m.invalid_tool_calls:
                    # A chat saved before broken calls were answered (tool_call_parsing): the graph
                    # would answer them now, in the middle of another turn.
                    if not m.content and not m.tool_calls:
                        continue
                    m = m.model_copy(update={"invalid_tool_calls": []})
                out.append(m.model_copy())
            elif isinstance(m, SystemMessage) and m.name == "context_summary":
                # The static system prompt lives in the agent configuration;
                # compacted conversation facts are a separate live message.
                out.append(m)
            # The original SystemMessage is already in the agent configuration.
        return out

    @staticmethod
    def _result_text(content: Any) -> str:
        """A tool's result as text. An MCP tool returns a list of blocks; str() of it is a Python
        list, with quotes, backslash-n for line breaks and the blocks' ids. A list that carries
        anything but text (an image) stays as it was: a host program takes the picture out of it."""
        if isinstance(content, list) and content and all(
                isinstance(block, str) or (isinstance(block, dict) and block.get("type") == "text"
                                           and isinstance(block.get("text"), str)) for block in content):
            return "\n".join(block if isinstance(block, str) else block["text"] for block in content)
        return str(content)

    @staticmethod
    def _compose_memory_summary(
        content: str,
        *,
        plan: str = "",
        tool_trace: list[dict] | None = None,
        cancelled: bool = False,
        error: str | None = None,
        ended: str = "",
    ) -> str:
        """Always produce a non-empty assistant message for ChatMemory.

        Turns that finish via tools/thinking with no streamed `content` used to
        skip add_assistant → orphan HumanMessages → model redoes old tasks.
        """
        final = (content or "").strip()
        if not final and tool_trace:
            lines: list[str] = []
            for t in tool_trace[-16:]:
                name = str(t.get("name") or "tool")
                preview = str(t.get("content") or "").replace("\n", " ").strip()
                if len(preview) > 180:
                    preview = preview[:180] + "…"
                lines.append(f"- {name}: {preview}" if preview else f"- {name}")
            final = "Tools used in this turn:\n" + "\n".join(lines)
        if not final and plan.strip():
            plan_snip = plan.strip()
            if len(plan_snip) > 900:
                plan_snip = plan_snip[:900] + "…"
            final = f"The plan of this turn:\n{plan_snip}"
        notes = [final] if final else []
        if cancelled:
            notes.append("[Interrupted by user — partial results kept in memory.]")
        if error:
            notes.append(f"[Error: {error}]")
        if ended:
            notes.append(ENDED_NOTES[ended])
        return "\n\n".join(notes) or ENDED_NOTES["empty"]

    async def _make_room(self, exc: BaseException, messages: list, start: int, anchor) -> tuple[list, int] | None:
        """The server refused the conversation for its length: what it holds is less than was believed.
        The limit it names counts from here on, and the conversation is compacted for it. Returns the
        messages to ask again with and where this turn's own begin; None when compaction is off, or
        there is nothing it could make shorter."""
        from agent_sim.core.subagents import named_limit
        from agent_sim.core.summarize import GAUGE, acompact_messages, estimate_tokens

        overhead = self._request_overhead()

        def size(rows):
            return GAUGE.scale(estimate_tokens(rows) + overhead)
        limit = named_limit(exc) or max(4096, int(size(messages) * 0.8))
        self._ctx_limit = min(self._ctx_limit, limit)
        self.memory.set_context_limit(self._ctx_limit)
        if not get_settings().context_compression_enabled:
            return None
        done = await self.memory.acompact(self._llm, force=True, trigger="auto", overhead=overhead)
        whole = start and len(messages) >= start and messages[start - 1] is anchor
        if done.compacted and whole:
            kept = self._messages_to_langgraph()
            messages, start = [*kept, *messages[start:]], len(kept)
        if not (done.compacted and whole) or size(messages) > self._ctx_limit * 0.9:
            # This turn's own steps take the room.
            shorter = await acompact_messages(messages, model=self._llm, ctx_limit=self._ctx_limit, force=True, trigger="auto",
                                              overhead=overhead)
            if not shorter.compacted and not (done.compacted and whole):
                return None
            messages = shorter.messages
        return messages, start

    def _keep_turn(self, messages: list, start: int, anchor, final: str) -> bool:
        """keep_turn_tools: the turn's own messages (tool calls, their results, the answer) join the
        history instead of a one-message summary, so the next turn sees what the tools returned.
        Reasoning is kept for a server whose template renders it (core/reasoning.py) and left out for
        the others. Returns False to fall back to the summary."""
        if not getattr(get_settings(), "keep_turn_tools", False):
            return False
        if start <= 0 or len(messages) < start or messages[start - 1] is not anchor:
            return False  # the history was compacted during the turn: the summary is the safe record
        import re
        from langchain_core.messages import AIMessage, ToolMessage
        from agent_sim.core import reasoning

        kept, renders = [], reasoning.template_of(getattr(self, "_llm", None)).get("keeps")
        for message in messages[start:]:
            if isinstance(message, AIMessage) and renders:
                message = reasoning.keep(message)
                if not str(message.content).strip() and not message.tool_calls:
                    continue
            elif isinstance(message, AIMessage):
                content = message.content
                if isinstance(content, str):
                    content = re.sub(r"<think>.*?</think>\s*", "", content, flags=re.S | re.I).strip()
                extra = {key: value for key, value in (message.additional_kwargs or {}).items()
                         if key not in {"reasoning_content", "reasoning"}}
                message = message.model_copy(update={"content": content, "additional_kwargs": extra})
                if not message.content and not message.tool_calls:
                    continue
            elif not isinstance(message, ToolMessage):
                continue
            kept.append(message)
        if not kept:
            return False
        # Every call keeps a result, or the next request to the model is malformed.
        answered = {message.tool_call_id for message in kept if isinstance(message, ToolMessage)}

        def missing(calls):
            return [ToolMessage(content="[No result: the turn ended before this tool returned.]",
                                tool_call_id=str(call.get("id")), name=str(call.get("name") or "tool"))
                    for call in calls if call.get("id") and call.get("id") not in answered]

        whole, pending = [], []
        for message in kept:
            if isinstance(message, AIMessage):
                whole.extend(missing(pending))
                pending = list(message.tool_calls or [])
            whole.append(message)
        whole.extend(missing(pending))
        last = whole[-1]
        if not (isinstance(last, AIMessage) and not last.tool_calls and str(last.content).strip()):
            whole.append(AIMessage(content=final))  # the answer as the user saw it closes the turn
        for message in whole:
            self.memory.add_message(message)
        return True

    @staticmethod
    def _apply_inject(injected: list[str], messages: list, partial: str = "") -> tuple[str, list]:
        from agent_sim.core.run_control import apply_user_steering, format_user_steering

        steering = format_user_steering(injected)
        return steering, apply_user_steering(messages, steering, partial_content=partial)

    @staticmethod
    def _handle_leaked_tool_error(exc: BaseException, messages: list, turn_tool_trace: list) -> tuple[str, list]:
        from agent_sim.core.tool_errors import leaked_error

        return leaked_error(exc, messages, turn_tool_trace)

    async def stream(self, user_message: str) -> AsyncIterator[StreamEvent]:
        from agent_sim.core.run_control import get_active_control, until_stopped

        # /skill use and /recall inject ahead of the next user turn
        user_message = self.consume_pending_inject(user_message)

        self.memory.add_user(user_message)
        if get_settings().context_compression_enabled:
            # Compacted here with the model, the summary stays in memory; the graph's own
            # compaction then only handles what one long turn adds. Counted as the graph counts:
            # with the system prompt and the tools every request carries. Without them this one
            # stayed idle while the planner's graph and then the executor's each compacted the
            # same history, and nothing of it reached the memory.
            # From here on the turn reads the history as it stands (get_all): get_messages_for_llm()
            # weighs the messages alone, and would compact by code a talk that still has room.
            await self.memory.acompact(self._llm, force=False, trigger="auto", overhead=self._request_overhead())
        control = get_active_control()
        if control:
            control.update_stats(model_name=self._display_name, ctx_limit=self._ctx_limit)
        yield StreamEvent(
            type="status",
            payload={"model": self._display_name, "ctx_limit": self._ctx_limit},
        )

        full_content = ""
        think = ThinkStream()  # thinking and answer, split by <think> tags; think.answer is the answer
        ended, written = "", 0  # how the last step's answer ended, and what was written before that step

        cancelled = False

        start_time = time.time()
        usage = TurnUsage()  # input counts only the history, not again per tool step

        # This cycle's tool history
        current_cycle_tools = []
        # Always track tools for ChatMemory fallback (even without --tools-memory)
        turn_tool_trace: list[dict] = []

        # Step 1: create plan
        plan = ""
        pending_steering_texts: list[str] = []
        made_room = False  # the conversation was compacted for a server that refused its length
        while True:
            try:
                async for event_type, data in until_stopped(self._create_plan(user_message) if self.planning else _no_plan(), control):
                    if control and control.cancel.is_set():
                        cancelled = True
                        break
                    if control:
                        injected = await control.drain_inject()
                        if injected:
                            pending_steering_texts.extend(injected)
                            from agent_sim.core.run_control import format_user_steering as _fus
                            steering = _fus(injected)
                            yield StreamEvent(type="tool_call", payload={"name": "user_steering", "args": {"source": "user"}})
                            yield StreamEvent(type="tool_result", payload={"name": "user_steering", "content": steering})
                    if event_type == "chunk":
                        yield StreamEvent(type="thinking", payload=data)
                    elif event_type == "tool_call":
                        yield StreamEvent(type="tool_call", payload=data)
                    elif event_type == "tool_result":
                        name = str((data or {}).get("name") or "tool")
                        content = str((data or {}).get("content") or "")
                        turn_tool_trace.append({"name": name, "content": content})
                        if name != "recall_past_tools":
                            current_cycle_tools.append({"name": name, "content": content})
                        yield StreamEvent(type="tool_result", payload=data)
                    elif event_type == "stream":
                        yield data
                    elif event_type == "result":
                        plan = data
                    elif event_type == "usage":
                        usage.merge(data)
                        if control:
                            control.update_stats(in_tok=usage.input)
                cancelled = cancelled or bool(control and control.cancel.is_set())
                yield StreamEvent(type="thinking_done", payload="")
                break
            except Exception as e:
                if too_long(e):
                    if not made_room:
                        made_room = True
                        if await self._make_room(e, [], 0, None):
                            yield self._limit_event(control)
                            continue
                    self.memory.add_assistant(self._compose_memory_summary("", ended="too_long"))
                    yield StreamEvent(type="ended", payload={"reason": "too_long", "limit": self._ctx_limit, "detail": str(e)})
                    return
                err = f"Planning failed: {words(e)}"
                self.memory.add_assistant(self._compose_memory_summary("", error=err))
                yield StreamEvent(type="error", payload=err)
                return

        if cancelled:
            note = self._compose_memory_summary(
                think.answer,
                plan=plan,
                cancelled=True,
            )
            self.memory.add_assistant(note)
            yield StreamEvent(type="cancelled", payload=note)
            yield StreamEvent(type="done", payload=note)
            return

        agent = self._build_agent(self._execution_system())
        messages = attach_plan_to_last_human(self._messages_to_langgraph(), plan)
        if self._persistent_memory:
            # The last turn only: the history keeps each turn's block with its message (below), so the
            # turns before it are there already.
            block = self.working_memory.format_prompt_block(last_n=1)
            if block:
                from agent_sim.core.working_memory import attach_text_to_last_human

                messages = attach_text_to_last_human(messages, block)
        # The user's message as this request sends it is what the history keeps: the next turn's
        # request then starts with this one, and a model server holding it in its cache reads only
        # what came after (rewritten, the whole conversation is read again: Strata and llama.cpp on
        # hybrid models keep states only where earlier requests ended).
        if messages:
            self.memory.keep_last_user_as(messages[-1])
        # Where this turn's own messages begin, for keep_turn_tools.
        turn_start, turn_anchor = len(messages), (messages[-1] if messages else None)
        if pending_steering_texts:
            from agent_sim.core.run_control import apply_user_steering, format_user_steering as _fus
            messages = apply_user_steering(messages, _fus(pending_steering_texts))
            pending_steering_texts.clear()

        try:
            # Step 2: run executor (outer loop = resume after user inject)
            from agent_sim.core.run_control import absorb_graph_messages

            input_state = cast(Any, {"messages": messages})
            tool_error_restarts = repeats = 0
            while not cancelled:
                restart = False
                # Accumulate streaming tool-call argument fragments (write_file content, etc.)
                tool_args_acc: dict[int, dict[str, str]] = {}
                recover_exc: BaseException | None = None
                saw_graph_events = False
                try:
                    async for event in until_stopped(agent.astream(
                            input_state,
                            stream_mode=["messages", "updates", "tasks"],
                            config={"recursion_limit": 750}
                    ), control):
                        saw_graph_events = True
                        if control and control.cancel.is_set():
                            cancelled = True
                            break

                        if control:
                            injected = await control.drain_inject()
                            if injected:
                                # Micro-pause: flush partial buffers, deliver steering like a tool result
                                for kind, piece in think.flush():
                                    yield StreamEvent(type=kind, payload=piece)
                                yield StreamEvent(type="thinking_done", payload="")
                                steering, messages = self._apply_inject(
                                    injected, messages, think.answer
                                )
                                yield StreamEvent(
                                    type="tool_call",
                                    payload={"name": "user_steering", "args": {"source": "user"}},
                                )
                                yield StreamEvent(
                                    type="tool_result",
                                    payload={"name": "user_steering", "content": steering},
                                )
                                input_state = cast(Any, {"messages": messages})
                                think.after_steering()
                                restart = True
                                break

                        event_type, event_data = event

                        # print(event_type, event_data)

                        if event_type == "messages":
                            msg, metadata = event_data
                            if not isinstance(msg, AIMessage):
                                continue  # what the graph itself adds is not the model's answer
                            ended = _how_ended(msg) or ended

                            if usage.add(msg) and control:
                                control.update_stats(in_tok=usage.input)

                            if metadata.get("langgraph_node") == "model":
                                reasoning = extract_reasoning_delta(msg)

                                if reasoning:
                                    for kind, piece in think.native_reasoning(reasoning):
                                        yield StreamEvent(type=kind, payload=piece)

                                has_tools = bool(
                                    getattr(msg, "tool_call_chunks", None)
                                    or getattr(msg, "tool_calls", None)
                                )
                                if has_tools:
                                    for kind, piece in think.tool_chunks_started():
                                        yield StreamEvent(type=kind, payload=piece)

                                # Live-stream tool argument generation (e.g. write_file HTML)
                                # BEFORE the confirmation dialog appears.
                                chunks = getattr(msg, "tool_call_chunks", None) or []
                                if chunks:
                                    for ev in self._iter_tool_args_events(chunks, tool_args_acc):
                                        yield ev
                                else:
                                    # Fallback: some backends only fill tool_calls mid-stream
                                    for ev in self._iter_tool_calls_preview(
                                        getattr(msg, "tool_calls", None) or [],
                                        tool_args_acc,
                                    ):
                                        yield ev

                                text = self._message_text(getattr(msg, "content", None))
                                # Don't treat tool-call JSON noise as assistant content
                                if text and not chunks and not getattr(msg, "tool_calls", None):
                                    for kind, piece in think.feed(text):
                                        yield StreamEvent(type=kind, payload=piece)

                        elif event_type == "updates":
                            absorb_graph_messages(messages, event_data)
                            for node_name, update in event_data.items():
                                if node_name == "tools":
                                    for kind, piece in think.tools_ran():
                                        yield StreamEvent(type=kind, payload=piece)
                                    ended, written = "", len(think.answer.strip())
                                    # Next model step will generate a new tool call at index 0
                                    tool_args_acc.clear()

                                    for msg in update.get("messages", []):
                                        name = getattr(msg, "name", "tool") if hasattr(msg, "name") else msg.get("name", "tool")
                                        content = self._result_text(getattr(msg, "content", "") if hasattr(msg, "content") else msg.get("content", ""))

                                        turn_tool_trace.append({"name": name, "content": str(content)})
                                        if name != "recall_past_tools":
                                            current_cycle_tools.append({"name": name, "content": str(content)})

                                        yield StreamEvent(type="tool_result", payload=_with_call(
                                            {"name": name, "content": str(content)}, msg, "tool_call_id"))
                                elif node_name in ("model", "agent"):
                                    for msg in update.get("messages", []):
                                        # A broken call is answered like any other (tool_call_parsing).
                                        broken = getattr(msg, "invalid_tool_calls", None) or []
                                        if getattr(msg, "tool_calls", None) or broken:
                                            for kind, piece in think.tool_calls_made():
                                                yield StreamEvent(type=kind, payload=piece)
                                            for tc in [*msg.tool_calls, *broken]:
                                                args = tc["args"] if isinstance(tc["args"], dict) else {"arguments": str(tc["args"] or "")}
                                                yield StreamEvent(
                                                    type="tool_call",
                                                    payload=_with_call({"name": tc["name"] or "unknown", "args": args}, tc, "id"),
                                                )
                                            # Final tool_call emitted — clear so leftovers cannot glue
                                            tool_args_acc.clear()

                except (ValueError, TypeError) as stream_mode_err:
                    if saw_graph_events:
                        recover_exc = stream_mode_err
                    else:
                        try:
                            async for event in until_stopped(agent.astream(
                                    input_state,
                                    stream_mode="updates",
                                    config={"recursion_limit": 750}
                            ), control):
                                if control and control.cancel.is_set():
                                    cancelled = True
                                    break
                                if control:
                                    injected = await control.drain_inject()
                                    if injected:
                                        steering, messages = self._apply_inject(
                                            injected, messages, think.answer
                                        )
                                        yield StreamEvent(type="tool_call", payload={"name": "user_steering", "args": {"source": "user"}})
                                        yield StreamEvent(type="tool_result", payload={"name": "user_steering", "content": steering})
                                        input_state = cast(Any, {"messages": messages})
                                        restart = True
                                        break
                                absorb_graph_messages(messages, event)
                                for node_name, update in event.items():
                                    if node_name == "tools":
                                        for msg in update.get("messages", []):
                                            name = getattr(msg, "name", "tool") if hasattr(msg, "name") else msg.get("name", "tool")
                                            content = self._result_text(getattr(msg, "content", "") if hasattr(msg, "content") else msg.get("content", ""))

                                            turn_tool_trace.append({"name": name, "content": str(content)})
                                            if name != "recall_past_tools":
                                                current_cycle_tools.append({"name": name, "content": str(content)})

                                            yield StreamEvent(type="tool_result", payload=_with_call(
                                                {"name": name, "content": str(content)}, msg, "tool_call_id"))
                                    else:
                                        msgs = update.get("messages", [])
                                        for msg in msgs:
                                            if usage.add(msg) and control:
                                                control.update_stats(in_tok=usage.input)

                                            if hasattr(msg, "tool_calls") and msg.tool_calls:
                                                for tc in msg.tool_calls:
                                                    yield StreamEvent(type="tool_call",
                                                                      payload=_with_call({"name": tc["name"], "args": tc["args"]}, tc, "id"))
                                        for msg in reversed(msgs):
                                            if hasattr(msg, "content") and msg.content and not getattr(msg, "tool_calls", None):
                                                yield StreamEvent(type="content", payload=msg.content)
                                                think.answer += msg.content
                                                break
                        except Exception as e:
                            recover_exc = e
                except Exception as e:
                    recover_exc = e

                if control and control.cancel.is_set():
                    cancelled = True  # stopped while the model was silent, or its request waited to be repeated
                if recover_exc is not None and not cancelled and too_long(recover_exc):
                    room = None if made_room else await self._make_room(recover_exc, messages, turn_start, turn_anchor)
                    if room is None:
                        for kind, piece in think.finish():
                            yield StreamEvent(type=kind, payload=piece)
                        self.memory.add_assistant(self._compose_memory_summary(think.answer, tool_trace=turn_tool_trace, ended="too_long"))
                        yield StreamEvent(type="ended", payload={"reason": "too_long", "limit": self._ctx_limit, "detail": str(recover_exc)})
                        return
                    made_room = True
                    messages, turn_start = room
                    turn_anchor = messages[turn_start - 1] if turn_start else None
                    yield self._limit_event(control)
                    agent = self._build_agent(self._execution_system())
                    input_state = cast(Any, {"messages": messages})
                    think.reset()
                    tool_args_acc.clear()
                    continue
                if recover_exc is not None and not cancelled:
                    from agent_sim.core.model_retry import EMPTY_STREAM, apause, gave_up, reason_of
                    # The request was repeated already, after pauses (model_retry): starting
                    # the step again would only repeat all of that.
                    if tool_error_restarts >= (1 if EMPTY_STREAM in str(recover_exc) else 8) or gave_up(recover_exc):
                        raise recover_exc
                    if reason_of(recover_exc):
                        # Busy, or the connection was lost, with a part of the answer out: the usual
                        # pause first. When it was only reasoning, the same request is sent again.
                        await apause(recover_exc, repeats)
                        repeats += 1
                        if len(think.answer.strip()) == written:
                            think.reset()
                            tool_args_acc.clear()
                            continue
                    err, messages = self._handle_leaked_tool_error(
                        recover_exc, messages, turn_tool_trace
                    )
                    yield StreamEvent(type="tool_result", payload={"name": "mcp", "content": err})
                    input_state = cast(Any, {"messages": messages})
                    think.reset()
                    tool_args_acc.clear()
                    restart = True
                    tool_error_restarts += 1

                if cancelled:
                    break
                if not restart:
                    break
                continue

            # The tail of the buffer, and an empty <think></think> as the whole answer.
            for kind, piece in think.finish():
                yield StreamEvent(type=kind, payload=piece)

            if cancelled:
                ended = ""
            elif len(think.answer.strip()) == written:
                ended = ended or "empty"
            elif ended != "length":
                ended = ""
            final = self._compose_memory_summary(
                think.answer,
                plan=plan,
                tool_trace=turn_tool_trace,
                cancelled=cancelled,
                ended=ended,
            )
            if cancelled:
                yield StreamEvent(type="cancelled", payload=final)
            elif ended:
                yield StreamEvent(type="ended", payload={"reason": ended})
            if not self._keep_turn(messages, turn_start, turn_anchor, final):
                self.memory.add_assistant(final)
            yield StreamEvent(type="done", payload=final)

            # --- THIS CYCLE'S TOOLS INTO THE TOOL MEMORY ---
            if current_cycle_tools:
                self._past_tool_executions.append(current_cycle_tools)
                self._past_tool_executions = self._past_tool_executions[-50:]

            elapsed = time.time() - start_time
            tps = usage.output / elapsed if elapsed > 0 else 0
            stats = {
                "elapsed": round(elapsed, 2),
                "tps": round(tps, 1),
                "ctx_limit": self._ctx_limit,
                "in_tok": usage.input,  # the history only
                "out_tok": usage.output,
                "model": getattr(self, "_display_name", None) or self._model_name,
                "cancelled": cancelled,
            }
            if getattr(self, "_is_openrouter", False):
                stats["cached_tok"] = usage.cached
                stats["cache_write_tok"] = usage.cache_write
            yield StreamEvent(type="stats", payload=stats)

        except Exception as e:
            note = self._compose_memory_summary(
                think.answer,
                plan=plan,
                tool_trace=turn_tool_trace,
                cancelled=cancelled,
                error=words(e),
            )
            self.memory.add_assistant(note)
            yield StreamEvent(type="error", payload=words(e))

    def _limit_event(self, control) -> StreamEvent:
        if control:
            control.update_stats(ctx_limit=self._ctx_limit)
        return StreamEvent(type="status", payload={"model": self._display_name, "ctx_limit": self._ctx_limit})


MODEL_CLASS = AgentModel
