"""Settings -> Subagents: a subagent's conversation is compacted as it nears its model's context (on as
it comes), whatever the main agent's own switch says; the engine's side is in
agent_sim/tests/regression/test_subagent_context.py."""
from __future__ import annotations

import pytest
from langchain_core.language_models import BaseChatModel

from agent_sim.core.subagents import SubagentManager
from sim_gui.engine.subagents import attach_subagents
from sim_gui.services.settings import DEFAULTS


class Quiet(BaseChatModel):
    @property
    def _llm_type(self):
        return "offline-quiet"

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        raise AssertionError("not asked here")


class Mode:
    def __init__(self):
        self._subagent_manager = SubagentManager(Quiet(), [])


def test_subagents_compact_as_it_comes():
    assert DEFAULTS["subagents_compaction"] is True


@pytest.mark.parametrize("options, compaction", [({}, True), ({"subagents_compaction": True}, True),
                                                 ({"subagents_compaction": False}, False)])
def test_a_subagent_has_its_own_switch_and_its_models_context(options, compaction):
    mode = Mode()
    managers = attach_subagents(mode, {"subagents_enabled": True, "context_compression_enabled": not compaction, **options},
                                lambda *_: None, {}, context_limit=lambda: 262_144)
    assert managers == [mode._subagent_manager]
    assert managers[0].compaction is compaction and managers[0].context_tokens() == 262_144
