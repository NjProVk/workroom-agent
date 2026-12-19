"""A subagent's conversation stays within its model's context as the main agent's does: compacted as it
nears the limit, or, with that off, results too large for what is left shown shorter; and a request
that still does not fit ends the run with what it did, not with an error."""
from __future__ import annotations

import asyncio

import pytest
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.tools import StructuredTool
from pydantic import Field

from agent_sim.core import config, summarize, tool_results
from agent_sim.core.permissions import PermissionContext, isolated_permissions
from agent_sim.core.run_control import RunControl
from agent_sim.core.subagents import SubagentManager

LIMIT = 20_000  # tokens of the subagent's model


class TooLong(Exception):
    """What a server answers to a request longer than the model's context."""
    status_code = 400


class WorkModel(BaseChatModel):
    """Reads a large file `rounds` times, then answers; asked for a compaction summary, writes one."""
    rounds: int = 10
    overflow_at: int = 0
    calls: list = Field(default_factory=lambda: [0])  # shared with the copy the subagent works with
    sizes: list = Field(default_factory=list)  # tokens of each request, counted as the engine counts them

    @property
    def _llm_type(self):
        return "offline-subagent-context"

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        text = "\n".join(str(message.content) for message in messages)
        if "You are compacting the working memory" in text:
            return ChatResult(generations=[ChatGeneration(message=AIMessage(content="Summary: the file was read."))])
        self.sizes.append(summarize.count_tokens(text))
        self.calls[0] += 1
        calls = self.calls[0]
        if self.overflow_at and calls >= self.overflow_at:
            raise TooLong(f"This model's maximum context length is {LIMIT} tokens; your request has {LIMIT + 500}.")
        if calls <= self.rounds:
            message = AIMessage(content=f"Reading {calls}", tool_calls=[{"name": "read_big", "args": {}, "id": f"call-{calls}"}])
        else:
            message = AIMessage(content="Done reading")
        return ChatResult(generations=[ChatGeneration(message=message)])


def reader(size):
    def read_big() -> str:
        """A large file."""
        return "word " * size
    return StructuredTool.from_function(read_big, name="read_big")


@pytest.fixture(autouse=True)
def local_settings(monkeypatch, tmp_path):
    settings = config.Settings(files_base_path=str(tmp_path))
    settings.context_compression_enabled = False  # the main agent's switch: subagents have their own
    settings.model_context_tokens = 1_000_000
    monkeypatch.setattr(config, "get_settings", lambda: settings)
    monkeypatch.setattr(tool_results, "_session_dir", tmp_path / "session")
    with isolated_permissions(PermissionContext(mode="bypassPermissions")):  # its reads need no approval here
        yield settings


def manager_for(model, size, compaction):
    manager = SubagentManager(model, [reader(size)])
    manager.context_limit, manager.compaction = (lambda: LIMIT), compaction
    return manager


def test_a_long_subagent_compacts_its_conversation_and_finishes():
    # Ten reads of ~6,000 tokens each: twice the context, never sent whole.
    model = WorkModel(rounds=10)
    assert asyncio.run(manager_for(model, 6000, True)._execute("Read it", RunControl())) == "Done reading"
    assert model.calls[0] == 11 and max(model.sizes) < LIMIT


def test_without_compaction_results_too_large_for_what_is_left_are_shown_shorter():
    # Reads that would together pass the context: the newest are shown shorter, their whole text in files.
    model = WorkModel(rounds=6)
    assert asyncio.run(manager_for(model, 4000, False)._execute("Read it", RunControl())) == "Done reading"
    assert max(model.sizes) < LIMIT


def test_a_request_that_does_not_fit_returns_what_was_done():
    model = WorkModel(rounds=10, overflow_at=3)
    result = asyncio.run(manager_for(model, 10, False)._execute("Read it", RunControl()))
    assert "no longer fit" in result and "read_big ×2" in result and "Reading 2" in result
