"""A tool result too large for the model is saved whole and shown in part, with context compaction
or without it; without it, results are also fitted into what is left of the context."""
import asyncio
from pathlib import Path
import sys

import pytest
from pydantic import Field
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.tools import StructuredTool

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

import agent_sim.core.summarize as summarize  # noqa: E402
from agent_sim.core import run_control, tool_meta, tool_results  # noqa: E402
from agent_sim.core.permissions import PermissionContext, isolated_permissions  # noqa: E402
from agent_sim.core.runtime import create_runtime_agent  # noqa: E402
from agent_sim.core.summarize import GAUGE  # noqa: E402
from agent_sim.core.tool_meta import define  # noqa: E402


class ScriptedModel(BaseChatModel):
    responses: list = Field(default_factory=list)
    requests: list = Field(default_factory=list)

    @property
    def _llm_type(self):
        return "offline-result-room"

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self.requests.append(list(messages))
        return ChatResult(generations=[ChatGeneration(message=self.responses.pop(0))])

    async def _agenerate(self, messages, stop=None, run_manager=None, **kwargs):
        return self._generate(messages, stop=stop, run_manager=run_manager, **kwargs)


@pytest.fixture(autouse=True)
def uncompacted(monkeypatch, tmp_path):
    """Context compaction off, as the engine comes; a context of 400,000 tokens."""
    from agent_sim.core.config import get_settings
    monkeypatch.setattr(get_settings(), "context_compression_enabled", False)
    monkeypatch.setattr(get_settings(), "model_context_tokens", 400_000)
    monkeypatch.setattr(run_control, "_active_control", None)
    monkeypatch.setattr(tool_meta, "TOOL_META", dict(tool_meta.TOOL_META))
    monkeypatch.setattr(tool_results, "_session_dir", tmp_path)
    monkeypatch.setattr(tool_results, "_persisted", tool_results.OrderedDict())
    monkeypatch.setattr(summarize, "_encoding", lambda: None)
    GAUGE.ratio, GAUGE.samples = 1.0, 0
    with isolated_permissions(PermissionContext(mode="bypassPermissions")):
        yield tmp_path


def lines(count, width=60):
    return "".join(f"{index:07d} " + "x" * (width - 9) + "\n" for index in range(count))


def saved(folder):
    return sorted((folder / "tool-results").glob("*.txt"))


def test_a_result_larger_than_twenty_thousand_tokens_is_saved_and_its_start_shown(uncompacted):
    small = ToolMessage(content=lines(1000), name="remote_dump", tool_call_id="small")  # 60,000 characters
    assert tool_results.bound_tool_message(small) is small and not saved(uncompacted)
    text = lines(33_000)  # about 2,000,000 characters: some 500,000 tokens from one call
    result = tool_results.bound_tool_message(ToolMessage(content=text, name="remote_dump", tool_call_id="huge"))
    shown = result.content
    assert shown.startswith("<persisted-output>\nFull output (1980000 characters) saved to: ")
    assert 70_000 < len(shown) <= 80_000  # about 20,000 tokens in the model's hands, never more
    assert saved(uncompacted)[0].read_text(encoding="utf-8") == text  # and nothing is lost
    # Whole lines, and where to read on: the line after the last one shown.
    body = shown.split("grep_search.\n", 1)[1].removesuffix("\n</persisted-output>")
    assert text.startswith(body) and text[len(body)] == "\n"
    count = body.count("\n") + 1
    assert f"the first {len(body)} characters ({count} lines)" in shown and f"read_file from line {count + 1} " in shown
    # What is shown is a result like any other afterwards: it is not saved a second time.
    again = tool_results.bound_message_batch([result])[0]
    assert again is result and len(saved(uncompacted)) == 1


def test_a_small_context_gets_less_of_a_result_in_hand(uncompacted, monkeypatch):
    control = run_control.RunControl()
    control.update_stats(ctx_limit=8000)  # 32,000 characters: a result may take a quarter of it
    monkeypatch.setattr(run_control, "_active_control", control)
    assert tool_results.in_hand_limit() == 8000
    result = tool_results.bound_tool_message(ToolMessage(content=lines(400), name="remote_dump", tool_call_id="c"))
    assert "<persisted-output>" in result.content and len(result.content) <= 8000
    assert tool_results.bound_tool_message(ToolMessage(content=lines(100), name="remote_dump", tool_call_id="d")).content == lines(100)


def test_one_batch_of_calls_takes_half_the_context_at_most(uncompacted, monkeypatch):
    control = run_control.RunControl()
    control.update_stats(ctx_limit=20_000)  # 80,000 characters: 20,000 a result, 40,000 a batch
    monkeypatch.setattr(run_control, "_active_control", control)
    batch = [AIMessage(content="", tool_calls=[{"name": "remote_dump", "id": f"c{index}", "args": {}, "type": "tool_call"}
                                              for index in range(4)]),
             *[ToolMessage(content=lines(300), name="remote_dump", tool_call_id=f"c{index}") for index in range(4)]]
    bounded = tool_results.bound_message_batch(batch)
    sizes = [len(message.content) for message in bounded[1:]]
    assert sum(sizes) <= 40_000 and all(size >= 2000 for size in sizes)
    assert all("<persisted-output>" in message.content for message in bounded[1:])  # 18,000 each: over the batch's share
    assert len(saved(uncompacted)) == 4
    # The same batch asked for again gives the same text: the request to the model does not change.
    assert [message.content for message in tool_results.bound_message_batch(batch)[1:]] == [message.content for message in bounded[1:]]


def conversation(held, results):
    """A conversation the server counted at `held` tokens, then one batch of results it has not read."""
    counted = AIMessage(content="", tool_calls=[{"name": "remote_dump", "id": f"c{index}", "args": {}, "type": "tool_call"}
                                               for index in range(len(results))],
                        usage_metadata={"input_tokens": held, "output_tokens": 100, "total_tokens": held + 100})
    return [HumanMessage(content="Collect the pages."), counted,
            *[ToolMessage(content=text, name="remote_dump", tool_call_id=f"c{index}") for index, text in enumerate(results)]]


def test_results_are_fitted_into_what_is_left_of_the_context(uncompacted):
    # 360,000 of 400,000 tokens held, and three results of some 19,000 tokens each come back.
    results = [tool_results.bound_tool_message(ToolMessage(content=lines(1300 + index), name="remote_dump", tool_call_id=f"c{index}")).content
               for index in range(3)]
    messages = conversation(360_000, results)
    assert summarize.measure(list(messages)) > 400_000  # as they are, the request would not fit
    fitted = tool_results.fit_fresh_results(messages, ctx_limit=400_000)
    assert fitted is not None and summarize.measure(list(fitted)) <= 368_000
    assert fitted[:2] == messages[:2]  # what the server has read stays as it is
    assert all("<persisted-output>" in message.content for message in fitted[2:])
    assert {path.read_text(encoding="utf-8") for path in saved(uncompacted)} == set(results)  # whole, in files
    # It fits now: asked again, nothing changes (the next request carries the same text).
    assert tool_results.fit_fresh_results(fitted, ctx_limit=400_000) is None
    # With room for them, results are left alone; and so is a conversation with nothing new to shorten.
    assert tool_results.fit_fresh_results(conversation(100_000, results), ctx_limit=400_000) is None
    assert tool_results.fit_fresh_results(conversation(399_000, []), ctx_limit=400_000) is None
    assert tool_results.fit_fresh_results(messages, ctx_limit=0) is None


def test_the_agent_gets_a_huge_result_in_part_and_goes_on(uncompacted):
    payload = lines(33_000)  # some 500,000 tokens

    async def remote_dump() -> str:
        return payload
    define("remote_dump", read_only=True, concurrency_safe=True, always_load=True)
    tool = StructuredTool.from_function(coroutine=remote_dump, name="remote_dump", description="Everything at once")
    first = AIMessage(content="", tool_calls=[{"name": "remote_dump", "id": "dump", "args": {}, "type": "tool_call"}],
                      usage_metadata={"input_tokens": 360_000, "output_tokens": 50, "total_tokens": 360_050})
    model = ScriptedModel(responses=[first, AIMessage(content="Done.")])
    agent = create_runtime_agent(model=model, tools=[tool], ctx_limit=400_000)
    result = asyncio.run(asyncio.wait_for(agent.ainvoke({"messages": [HumanMessage(content="Dump it")]}), 20))
    message = next(message for message in result["messages"] if isinstance(message, ToolMessage))
    # 360,000 tokens were held: of the 20,000 a result may take, only what fits beside them is shown.
    assert "<persisted-output>" in message.content and len(message.content) < 40_000
    assert saved(uncompacted)[0].read_text(encoding="utf-8") == payload
    seen = next(row for row in model.requests[1] if isinstance(row, ToolMessage))
    assert seen.content == message.content  # the model read exactly what the conversation keeps
    assert result["messages"][-1].content == "Done."
