"""Subagents do long work: their limits are generous, a limit reached returns the progress
instead of an error, and a subagent that may load skills is told which skills exist."""
from __future__ import annotations

import asyncio

import pytest
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.tools import StructuredTool
from pydantic import Field

from agent_sim.core import config, tool_results
from agent_sim.core.permissions import PermissionContext, isolated_permissions
from agent_sim.core.run_control import RunControl
from agent_sim.core.subagents import (AgentDefinition, DEFAULT_MAX_TURNS, SubagentManager, _definition,
                                      load_agent_definitions, recursion_limit_for)


class LoopModel(BaseChatModel):
    """Calls a tool `rounds` times, then answers."""
    rounds: int = 40
    prompts: list = Field(default_factory=list)

    @property
    def _llm_type(self):
        return "offline-subagent-loop"

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self.prompts.append(str(messages[0].content))
        done = sum(isinstance(message, ToolMessage) for message in messages)
        if done < self.rounds:
            message = AIMessage(content=f"Step {done}", tool_calls=[{"name": "get_time", "args": {}, "id": f"call-{done}"}])
        else:
            message = AIMessage(content="All rounds done")
        return ChatResult(generations=[ChatGeneration(message=message)])


def clock() -> str:
    """The time."""
    return "12:00"


@pytest.fixture(autouse=True)
def local_settings(monkeypatch, tmp_path):
    settings = config.Settings(files_base_path=str(tmp_path))
    settings.context_compression_enabled = False
    monkeypatch.setattr(config, "get_settings", lambda: settings)
    monkeypatch.setattr(tool_results, "_session_dir", tmp_path / "session")
    with isolated_permissions(PermissionContext()):
        yield settings


def tool():
    return StructuredTool.from_function(clock, name="get_time")


def test_a_subagent_runs_far_past_the_old_step_limit():
    # The old limit was 30 model calls (a recursion limit of 61): 45 rounds failed with GRAPH_RECURSION_LIMIT.
    manager = SubagentManager(LoopModel(rounds=45), [tool()])
    assert asyncio.run(manager._execute("Check the time many times", RunControl())) == "All rounds done"
    assert manager.max_steps == DEFAULT_MAX_TURNS and manager.turns_for(None) == DEFAULT_MAX_TURNS


def test_shipped_definitions_allow_long_runs():
    for definition in load_agent_definitions().values():
        assert definition.max_turns >= DEFAULT_MAX_TURNS


def test_a_reached_limit_returns_the_progress_not_an_error():
    model = LoopModel(rounds=50)
    manager = SubagentManager(model, [tool()])
    manager.max_turns = 3
    result = asyncio.run(manager._execute("Check the time", RunControl()))
    assert "used all 3 model calls" in result and "get_time ×2" in result and "Step 2" in result
    assert len(model.prompts) == 3  # it stops at its last allowed call, before more tools run


def test_the_operator_limit_overrides_a_definition_and_zero_means_none():
    manager = SubagentManager(LoopModel(rounds=5), [tool()])
    definition = AgentDefinition("short", "Short", "Work", max_turns=2)
    assert manager.turns_for(definition) == 2
    manager.max_turns = 0
    assert manager.turns_for(definition) == 0
    token = _definition.set(definition)
    try:
        assert asyncio.run(manager._execute("Check the time", RunControl())) == "All rounds done"
    finally:
        _definition.reset(token)


def test_recursion_limit_counts_every_node_of_a_round():
    class Graph:
        nodes = {"__start__": 0, "model": 0, "tools": 0, "compact.before_model": 0}
    assert recursion_limit_for(Graph(), 10) == (10 + 2) * 3 + 5
    assert recursion_limit_for(Graph(), 0) >= 10 ** 9


def test_a_subagent_with_load_skill_is_told_which_skills_exist():
    seen = []
    loader = StructuredTool.from_function(lambda skill_name: "body", name="load_skill", description="Load a skill.")
    for tools, expected in (([tool(), loader], True), ([tool()], False)):
        manager = SubagentManager(LoopModel(rounds=0), tools)
        manager.skills_catalog = "CATALOGUE-MARKER"
        manager.on_setup = lambda control, info: seen.append(info)
        asyncio.run(manager._execute("Answer", RunControl()))
        assert seen[-1]["skills"] is expected
        assert ("CATALOGUE-MARKER" in seen[-1]["prompt"]) is expected
        assert ("CATALOGUE-MARKER" in manager.llm.prompts[-1]) is expected


def test_extra_tools_reach_a_subagent_whatever_its_definition_lists():
    seen = []
    ask = StructuredTool.from_function(lambda question: "yes", name="ask_parent_agent", description="Ask the parent.")
    manager = SubagentManager(LoopModel(rounds=0), [tool()])
    manager.extra_tools, manager.extra_prompt = [ask], "EXTRA-NOTE"
    manager.on_setup = lambda control, info: seen.append(info)
    token = _definition.set(AgentDefinition("reader", "Reader", "Read", tools=("get_time",)))
    try:
        asyncio.run(manager._execute("Answer", RunControl()))
    finally:
        _definition.reset(token)
    assert "ask_parent_agent" in seen[-1]["tools"] and "EXTRA-NOTE" in seen[-1]["prompt"]


class FollowUpModel(BaseChatModel):
    """Calls the tool once per request it gets, then answers that request; records what it saw."""
    seen: list = Field(default_factory=list)

    @property
    def _llm_type(self):
        return "offline-subagent-follow-up"

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self.seen.append([(message.type, str(message.content)) for message in messages])
        last = max(index for index, message in enumerate(messages) if message.type == "human")
        if not any(isinstance(message, ToolMessage) for message in messages[last:]):
            message = AIMessage(content="", tool_calls=[{"name": "get_time", "args": {}, "id": f"call-{len(self.seen)}"}])
        else:
            message = AIMessage(content="Answer to: " + str(messages[last].content))
        return ChatResult(generations=[ChatGeneration(message=message)])


def test_a_finished_subagent_continues_with_its_whole_conversation():
    import re

    async def run():
        model = FollowUpModel()
        manager = SubagentManager(model, [tool()])
        manager.set_enabled(True)
        first = await manager.delegate("What time is it?", name="clock")
        identifier = re.search(r"\((\w+)\) completed", first).group(1)
        assert "Answer to: What time is it?" in first and f'continue_subagent(subagent_id="{identifier}"' in first
        second = await manager.continue_job(identifier, "And in an hour?")
        assert "Answer to: And in an hour?" in second
        seen = model.seen[-1]
        # The follow-up sees the first task, its own tool call and result, and its answer.
        assert ("human", "What time is it?") in seen and any(kind == "tool" and text.startswith("12:00") for kind, text in seen)
        assert ("ai", "Answer to: What time is it?") in seen and seen[-1][0] == "tool"
        assert ("human", "And in an hour?") in seen
        assert manager.jobs[identifier]["run"] == 2
        # Another engine (a restart) continues it from the saved conversation.
        again = SubagentManager(model, [tool()])
        again.set_enabled(True)
        third = await again.continue_job(identifier, "And tomorrow?")
        assert "Answer to: And tomorrow?" in third
        assert ("human", "And in an hour?") in model.seen[-1]
        assert "No kept conversation" in await again.continue_job("unknown123", "Hi")
    asyncio.run(run())


def test_a_follow_up_has_its_own_step_limit():
    async def run():
        model = FollowUpModel()
        manager = SubagentManager(model, [tool()])
        manager.set_enabled(True)
        manager.max_turns = 2
        first = await manager.delegate("What time is it?")
        identifier = first.split("(")[1].split(")")[0]
        # Two calls were used before; the follow-up gets its own two.
        assert "Answer to: Later?" in await manager.continue_job(identifier, "Later?")
    asyncio.run(run())


def test_no_time_limit_by_choice():
    async def run():
        manager = SubagentManager(None, [])
        manager.set_enabled(True)
        manager.timeout = 0

        async def execute(task, control):
            await asyncio.sleep(0.05)
            return "finished"
        manager._execute = execute
        return await manager.delegate("A task")
    assert "finished" in asyncio.run(run())
