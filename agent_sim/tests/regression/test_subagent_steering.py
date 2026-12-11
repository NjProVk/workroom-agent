"""The operator writes to a subagent while it works: the message joins the subagent's own
conversation at its next step boundary, as a tool result at the end (nothing before it is
rewritten, so a model server's cache of the earlier request still holds), and a message that
could not be delivered is reported, never lost."""
from __future__ import annotations

import asyncio
import threading

import pytest
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.tools import StructuredTool
from pydantic import Field

from agent_sim.core import config, tool_results
from agent_sim.core.permissions import PermissionContext, isolated_permissions
from agent_sim.core.subagents import OPERATOR_NOTE, SubagentManager


class StepModel(BaseChatModel):
    """Calls the tool `rounds` times, then answers; keeps every request it got, and runs
    `during(number of the request)` while it "writes" each answer."""
    rounds: int = 1
    seen: list = Field(default_factory=list)
    during: object = None

    @property
    def _llm_type(self):
        return "offline-subagent-steering"

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self.seen.append([(message.type, str(message.content), [call["name"] for call in getattr(message, "tool_calls", None) or []])
                          for message in messages])
        if self.during is not None:
            self.during(len(self.seen))
        done = sum(isinstance(message, ToolMessage) and message.name == "get_time" for message in messages)
        if done < self.rounds:
            message = AIMessage(content=f"Step {done}", tool_calls=[{"name": "get_time", "args": {}, "id": f"call-{done}"}])
        else:
            steered = sum(isinstance(message, ToolMessage) and message.name == "user_steering" for message in messages)
            message = AIMessage(content=f"Report after {done} calls and {steered} messages")
        return ChatResult(generations=[ChatGeneration(message=message)])


@pytest.fixture(autouse=True)
def local_settings(monkeypatch, tmp_path):
    settings = config.Settings(files_base_path=str(tmp_path))
    settings.context_compression_enabled = False
    monkeypatch.setattr(config, "get_settings", lambda: settings)
    monkeypatch.setattr(tool_results, "_session_dir", tmp_path / "session")
    with isolated_permissions(PermissionContext()):
        yield settings


def build(model, in_tool=None):
    """A manager whose tool runs in_tool(manager, job id) each time it is called."""
    told = []

    def clock() -> str:
        """The time."""
        if in_tool is not None:
            in_tool(manager, next(iter(manager.jobs)))
        return "12:00"

    manager = SubagentManager(model, [StructuredTool.from_function(clock, name="get_time")])
    manager.set_enabled(True)
    manager.on_steering = lambda job, kind, rows, steering, call_id: told.append(
        (kind, [row["key"] for row in rows], steering, call_id))
    return manager, told


def test_a_message_joins_the_conversation_between_steps_and_rewrites_nothing():
    def write(manager, identifier):
        if not manager.jobs[identifier]["steered"]:
            assert manager.steer(identifier, "Look at b.py as well", "m1") is True

    model = StepModel(rounds=2)
    manager, told = build(model, write)
    result = asyncio.run(manager.delegate("Check the time twice", name="clock"))
    first, second = model.seen[0], model.seen[1]
    # The request after the message is the one before it, the step it ended with, and the message
    # as a tool result at the very end.
    assert second[:len(first)] == first
    assert [row[0] for row in second[len(first):]] == ["ai", "tool", "ai", "tool"]
    assert second[-2][2] == ["user_steering"] and second[-1][1].endswith("Look at b.py as well")
    assert OPERATOR_NOTE in second[-1][1] and "Mid-run user steering" in second[-1][1]
    # The tool call that was under way finished with its own result: nothing was cut off.
    assert second[len(first) + 1][1].startswith("12:00")
    # Every later request starts with the one before it.
    for earlier, later in zip(model.seen, model.seen[1:]):
        assert later[:len(earlier)] == earlier
    assert "Report after 2 calls and 1 messages" in result
    # The agent that gave the task hears that the user wrote to its subagent.
    assert 'the user wrote to it directly: "Look at b.py as well"' in result
    kind, keys, steering, call_id = told[0]
    assert (kind, keys) == ("delivered", ["m1"]) and steering == second[-1][1] and call_id.startswith("user_steering_")
    assert len(told) == 1


def test_a_message_sent_while_the_report_is_written_keeps_the_run_going():
    def write(number):
        if number == 1:
            identifier = next(iter(manager.jobs))
            assert manager.steer(identifier, "Name the file too", "m1") is True

    model = StepModel(rounds=0, during=write)
    manager, told = build(model)
    result = asyncio.run(manager.delegate("Say what time it is"))
    assert len(model.seen) == 2
    # The first report was not the run's end: the subagent got the message with that draft.
    assert model.seen[1][-1][0] == "tool" and "Name the file too" in model.seen[1][-1][1]
    assert "Interrupted assistant draft" in model.seen[1][-1][1] and "Report after 0 calls and 0 messages" in model.seen[1][-1][1]
    assert model.seen[1][:len(model.seen[0])] == model.seen[0]
    assert "Report after 0 calls and 1 messages" in result and [row[0] for row in told] == ["delivered"]


def test_a_message_taken_back_never_reaches_the_subagent():
    taken = []

    def write(manager, identifier):
        manager.steer(identifier, "Stop and do something else", "m1")
        taken.append(manager.take_back(identifier, "m1"))
        taken.append(manager.take_back(identifier, "m1"))

    model = StepModel(rounds=1)
    manager, told = build(model, write)
    result = asyncio.run(manager.delegate("Check the time"))
    assert taken == [True, False]
    assert not any(name == ["user_steering"] for request in model.seen for _, _, name in request)
    assert told == [] and "the user wrote to it" not in result


def test_messages_use_none_of_the_model_calls_and_the_limit_still_ends_the_run():
    def write(manager, identifier):
        manager.steer(identifier, "One more thing", "tool-" + str(len(manager.jobs[identifier]["steered"])))

    model = StepModel(rounds=50)
    manager, told = build(model, write)
    manager.max_turns = 3
    result = asyncio.run(manager.delegate("Check the time"))
    # Three model calls as without any message, though two messages joined the conversation.
    assert "used all 3 model calls" in result and "get_time ×2" in result and "user_steering" not in result.split("Its last message")[0]
    assert len(model.seen) == 3 and [row[0] for row in told] == ["delivered", "delivered"]


def test_a_message_that_finds_no_model_call_left_is_reported_as_not_delivered():
    def write(number):
        if number == 2:  # the run's last allowed call, which writes the report
            assert manager.steer(next(iter(manager.jobs)), "Too late for the limit", "m1") is True

    model = StepModel(rounds=1, during=write)
    manager, told = build(model)
    manager.max_turns = 2
    result = asyncio.run(manager.delegate("Check the time"))
    assert len(model.seen) == 2 and "Report after 1 calls and 0 messages" in result
    assert told == [("left", ["m1"], "", "")] and "the user wrote to it" not in result


def test_a_finished_or_unknown_subagent_takes_no_message():
    model = StepModel(rounds=0)
    manager, told = build(model)
    asyncio.run(manager.delegate("Say what time it is"))
    identifier = next(iter(manager.jobs))
    assert manager.jobs[identifier]["status"] == "completed"
    assert manager.steer(identifier, "Anyone there?", "m1") is False
    assert manager.steer("nobody", "Anyone there?", "m2") is False
    assert manager.take_back(identifier, "m1") is False and told == []


@pytest.mark.parametrize("ending", ["cancelled", "timeout"])
def test_a_message_waiting_when_the_run_is_cut_short_is_reported_as_not_delivered(ending):
    async def run():
        model = StepModel(rounds=1)
        started = threading.Event()

        def wait(manager, identifier):
            manager.steer(identifier, "You will never read this", "m1")
            started.set()
            threading.Event().wait(1.5)

        manager, told = build(model, wait)
        if ending == "timeout":
            manager.timeout = 0.4
            result = await manager.delegate("Check the time")
            assert "stopped after" in result
        else:
            operation = asyncio.create_task(manager.delegate("Check the time"))
            while not started.is_set():
                await asyncio.sleep(0.02)
            identifier = next(iter(manager.jobs))
            manager.cancel(identifier)
            assert "cancelled by the operator" in await operation
        assert told == [("left", ["m1"], "", "")]
        assert manager.steer(next(iter(manager.jobs)), "Still there?", "m2") is False
    asyncio.run(run())
