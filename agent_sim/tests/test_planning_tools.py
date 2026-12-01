"""Planning-phase read-only file tools (--plan-read)."""
from __future__ import annotations

import sys
from types import SimpleNamespace
from unittest.mock import patch

from agent_sim.models.agent.plan_read import (
    build_plan_read_system_prompt,
    extract_plan_text,
    stream_plan_with_file_tools,
)
from agent_sim.tools import PLANNING_READ_TOOL_NAMES, get_agent_tools, get_planning_tools


class TestPlanningTools:
    def test_read_only_names(self):
        names = [t.name for t in get_planning_tools()]
        assert names == list(PLANNING_READ_TOOL_NAMES)

    def test_excludes_mutating_tools(self):
        names = set(t.name for t in get_planning_tools())
        forbidden = {"write_file", "edit_file", "create_directory", "run_command"}
        assert names.isdisjoint(forbidden)

    def test_subset_of_agent_tools(self):
        agent_names = {t.name for t in get_agent_tools()}
        assert set(PLANNING_READ_TOOL_NAMES) <= agent_names


class TestExtractPlanText:
    def test_plan_tags(self):
        raw = "<think>ignore</think>\n<plan>\nStep 1: list_directory\n</plan>"
        assert extract_plan_text(raw) == "Step 1: list_directory"

    def test_fallback_strips_tags(self):
        assert "hello" in extract_plan_text("hello <tool>x</tool>")

    def test_empty_fallback(self):
        assert "tool" in extract_plan_text("")


class TestPlanReadPrompt:
    def test_does_not_include_enhanced_planning_rules(self):
        text = build_plan_read_system_prompt(
            planning_prompt="protocol",
            project_block="## Working Project Directory",
            exec_tools_description="- write_file: write",
            read_tools_description="- read_file: read",
            skills_block="",
        )
        assert "CRITICAL RULES FOR PLANNING:" not in text
        assert "DO NOT output ANY tool call syntax" not in text
        assert "NEVER say 'I will first explore" not in text
        assert "IMMEDIATELY in one go" not in text
        assert "You MUST call read-only tools NOW" in text
        assert "do NOT call these now" in text

    def test_rewrites_planning_md_no_tools_lines(self):
        from agent_sim.models.agent.plan_read import adapt_planning_prompt_for_file_access

        planning = (
            "Before executing ANY tool, writing ANY code, or generating a final response, "
            "you MUST engage in a rigorous, multi-stage analytical planning process inside <plan> XML tags.\n"
            "Keep the OBJECTIVE DECONSTRUCTION section.\n"
            "Once the </plan> tag is closed, STOP. Do not generate any tool calls, XML, or JSON. "
            "The execution will be handled by a separate process.\n"
        )
        adapted = adapt_planning_prompt_for_file_access(planning)
        assert "Before executing ANY tool" not in adapted
        assert "Do not generate any tool calls" not in adapted
        assert "OBJECTIVE DECONSTRUCTION" in adapted
        text = build_plan_read_system_prompt(
            planning_prompt=planning,
            project_block="## Working Project Directory",
            exec_tools_description="- write_file: write",
            read_tools_description="- read_file: read",
            skills_block="",
        )
        assert "Do not generate any tool calls" not in text
        assert "Before executing ANY tool" not in text
        assert "Call read-only file tools FIRST" in text

    def test_rewrites_real_planning_md(self):
        from pathlib import Path

        planning = (Path(__file__).resolve().parents[1] / "models" / "agent" / "planning.md").read_text(
            encoding="utf-8"
        )
        text = build_plan_read_system_prompt(
            planning_prompt=planning,
            project_block="## Working Project Directory",
            exec_tools_description="- write_file: write",
            read_tools_description="- read_file: read",
        )
        assert "Before executing ANY tool" not in text
        assert "Do not generate any tool calls" not in text
        assert "OBJECTIVE DECONSTRUCTION" in text


class TestCliPlanRead:
    def test_plan_read_flag(self, monkeypatch):
        monkeypatch.setattr(sys, "argv", ["main.py", "--plan-read"])
        from agent_sim.main import parse_args

        args = parse_args()
        assert args.plan_read is True
        assert args.no_plan_read is False

    def test_no_plan_read_flag(self, monkeypatch):
        monkeypatch.setattr(sys, "argv", ["main.py", "--no-plan-read"])
        from agent_sim.main import parse_args

        args = parse_args()
        assert args.no_plan_read is True


def test_stream_plan_with_file_tools_extracts_plan():
    class FakeAgent:
        async def astream(self, *args, **kwargs):
            msg = SimpleNamespace(
                content="<plan>read src/main.py then patch it</plan>",
                additional_kwargs={},
                tool_call_chunks=None,
                tool_calls=None,
                usage_metadata={"input_tokens": 10, "output_tokens": 4},
                response_metadata={},
            )
            yield ("messages", (msg, {}))

    async def _run():
        events = []
        async for item in stream_plan_with_file_tools(
            llm=object(),
            tools=[],
            system_prompt="sys",
            messages=[],
            message_text=lambda c: c or "",
            extract_tokens=lambda _m: (10, 4),
        ):
            events.append(item)
        return events

    with patch("agent_sim.models.agent.plan_read.create_agent", return_value=FakeAgent()):
        import asyncio

        events = asyncio.run(_run())

    kinds = [k for k, _ in events]
    assert "chunk" in kinds
    assert ("result", "read src/main.py then patch it") in events
