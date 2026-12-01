"""agent_sim.embed: what an app that runs the engine may rely on."""
from __future__ import annotations

from types import SimpleNamespace

from agent_sim import embed
from agent_sim.core import paths
from agent_sim.core.memory import ChatMemory


class Member(SimpleNamespace):
    pass


def test_agents_and_their_tool_lists():
    planner, developer = Member(_tools=["p"], _system_prompt="plan"), Member(_tools=["d"], _system_prompt="dev")
    model = Member(_tools=["m"], _planner=planner, _developer=developer)
    assert embed.agents(model) == [model, developer, planner]
    assert embed.tool_pools(model) == [["m"], ["d"], ["p"]]
    embed.tool_pools(model)[0].append("added")
    assert model._tools == ["m", "added"]  # the lists themselves
    assert embed.system_prompt_targets(model) == [developer, planner]
    embed.set_system_prompt(developer, "changed")
    assert embed.system_prompt(developer) == "changed"


def test_context_limit_reaches_memory():
    model = Member(_ctx_limit=0, memory=ChatMemory(system_prompt="s"))
    embed.set_context_limit(model, 32768)
    assert embed.context_limit(model) == 32768 and model.memory._context_token_limit == 32768


def test_planning_switch_only_where_the_mode_plans():
    agent, chat = Member(planning=True), Member()
    embed.set_planning(agent, False)
    embed.set_planning(chat, False)
    assert agent.planning is False and not embed.plans(chat)


def test_prompt_options_and_paths(tmp_path):
    from agent_sim.core.runtime import PROMPT_OPTIONS
    from agent_sim.core.tool_search import STABLE_TOOLS
    before = (PROMPT_OPTIONS.get("plan_mode"), STABLE_TOOLS.get("enabled"))
    try:
        embed.configure_prompts(permission_mode_in_system_prompt=False, stable_tool_list=True)
        assert PROMPT_OPTIONS["plan_mode"] is False and STABLE_TOOLS["enabled"] is True
    finally:
        PROMPT_OPTIONS["plan_mode"], STABLE_TOOLS["enabled"] = before
    embed.configure_paths(sessions=tmp_path)
    assert paths.sessions_dir() == tmp_path


def test_no_subagent_outside_one():
    assert embed.running_subagent() is None
    assert embed.current_tool_call() is None
    assert embed.text_of("plain answer") == "plain answer"
    assert embed.count_tokens("one two three") > 0
