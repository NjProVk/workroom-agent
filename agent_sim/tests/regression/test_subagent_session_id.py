"""Every subagent conversation has an OpenRouter id of its own (session_id, prompt_cache_key and the
X-Session-Id header), never its parent's and never one made from it, so the provider keeps each
conversation's cache apart; a continued subagent keeps its own."""
from __future__ import annotations

import asyncio

from agent_sim.core.chat_client import ChatOpenAI

PARENT = "agent-sim-" + "a" * 32
OWN = "agent-sim-" + "b" * 32


def openrouter_client(session_id=PARENT):
    return ChatOpenAI(model="meta/muse:free", base_url="https://openrouter.ai/api/v1", api_key="key",
                      extra_body={"usage": {"include": True}, "session_id": session_id, "prompt_cache_key": session_id},
                      default_headers={"X-Session-Id": session_id})


def test_a_subagent_has_its_own_openrouter_conversation():
    from agent_sim.core.subagents import with_session
    parent = openrouter_client()
    own = with_session(parent.model_copy(), OWN)
    assert own.extra_body["session_id"] == own.extra_body["prompt_cache_key"] == OWN
    assert own.default_headers["X-Session-Id"] == OWN
    assert own.root_client is not parent.root_client  # its requests carry the new header
    assert own.root_client.default_headers["X-Session-Id"] == OWN
    assert parent.extra_body["session_id"] == PARENT and parent.default_headers["X-Session-Id"] == PARENT
    local = ChatOpenAI(model="qwen", base_url="http://127.0.0.1:8080/v1", api_key="none", extra_body={"top_k": 20})
    assert with_session(local, OWN) is local  # a server without conversation ids is left as it is


def test_each_subagent_run_gets_its_own_id_and_a_continued_one_keeps_it():
    from agent_sim.core.subagents import SubagentManager, _job_session

    seen = []
    manager = SubagentManager(openrouter_client(), [])

    async def fake_execute(task, control, history=None):
        seen.append(_job_session.get())
        return "done"
    manager._execute = fake_execute

    async def run():
        first, second = {"id": "j1", "name": "a"}, {"id": "j2", "name": "b"}
        await manager._start(first, "one", None)
        await manager._start(second, "two", None)
        await manager._start(first, "again", None, history=["earlier"])
        return first, second
    first, second = asyncio.run(run())
    assert seen[0] == first["session_id"] and seen[1] == second["session_id"] and seen[2] == first["session_id"]
    assert first["session_id"] != second["session_id"]
    assert first["session_id"].startswith("agent-sim-") and PARENT not in first["session_id"]
    assert first["session_id"][len("agent-sim-"):] not in PARENT
