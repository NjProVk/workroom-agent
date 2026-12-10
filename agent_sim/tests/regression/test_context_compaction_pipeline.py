"""The staged compaction pipeline: clearing, server-anchored sizes, the model's summary,
isolation from the chat stream, and the last-resort cut."""
import asyncio
from pathlib import Path
import sys

import pytest
from pydantic import Field

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, RemoveMessage, SystemMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langgraph.graph.message import REMOVE_ALL_MESSAGES

import agent_sim.core.summarize as summarize
from agent_sim.core.summarize import (
    CLEARED_MARK, GAUGE, SUMMARY_NAME, ContextCompactionMiddleware, acompact_messages,
    clear_old_tool_results, measure,
)

SUMMARY = ("## Task and intent\nFix the parser so it keeps UTF-8.\n## Files and code\nsrc/parser_main.py holds the parser.\n"
           "## Current work\nWas about to run the tests.\n## Next step\nRun pytest tests/test_parser.py.")


@pytest.fixture(autouse=True)
def quiet_environment(monkeypatch):
    events = []
    monkeypatch.setattr(summarize, "_encoding", lambda: None)
    monkeypatch.setattr(summarize, "_clear_read_cache", lambda: None)
    monkeypatch.setattr(summarize, "_hook", lambda event, payload: events.append((event, payload)) or {})

    async def ahook(event, payload):
        events.append((event, payload))
        return {}
    monkeypatch.setattr(summarize, "_ahook", ahook)
    GAUGE.ratio, GAUGE.samples = 1.0, 0
    return events


class Summarizer(BaseChatModel):
    calls: list = Field(default_factory=list)
    reply: str = SUMMARY

    @property
    def _llm_type(self):
        return "summarizer"

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self.calls.append(messages)
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content=self.reply))])


def turn(cycles=40, size=120):
    messages = [HumanMessage(content="Fix the parser in this project. It must keep UTF-8. Work only inside the project.")]
    for index in range(cycles):
        messages.append(AIMessage(content="", tool_calls=[{"name": "read_file", "args": {"path": f"src/file_{index}.py"},
                                                          "id": f"c{index}", "type": "tool_call"}]))
        body = ("Found parser in src/parser_main.py\n" if index == 2 else "") + "def code():\n    pass\n" * size
        messages.append(ToolMessage(content=body, tool_call_id=f"c{index}", name="read_file"))
    return messages


def paired(messages):
    calls = {call["id"] for m in messages if isinstance(m, AIMessage) for call in m.tool_calls}
    return all(m.tool_call_id in calls for m in messages if isinstance(m, ToolMessage))


def test_old_results_become_notes_and_the_newest_stay_whole():
    messages = turn(10)
    cleared, count = clear_old_tool_results(messages, keep_last=4, min_tokens=50)
    results = [m for m in cleared if isinstance(m, ToolMessage)]
    assert count == 6 and all(m.content.startswith(CLEARED_MARK) for m in results[:6])
    assert results[-1].content == messages[-1].content
    note = results[2].content
    assert 'read_file(path="src/file_2.py")' in note and "Found parser in src/parser_main.py" in note
    assert "Call the tool again" in note and paired(cleared)


def test_size_is_anchored_on_the_servers_count():
    messages = turn(3, size=10)
    last_call = messages[-2]
    messages[-2] = last_call.model_copy(update={"usage_metadata": {"input_tokens": 5000, "output_tokens": 40, "total_tokens": 5040}})
    tail = summarize.estimate_tokens(messages[-1:])
    assert measure(messages) == 5040 + GAUGE.scale(tail)
    # What the server counted teaches the estimate for requests it has not counted yet.
    assert GAUGE.samples == 1 and GAUGE.ratio > 1


def test_automatic_compaction_clears_results_first_when_that_is_enough(quiet_environment):
    messages = turn(30, size=200)
    result = asyncio.run(acompact_messages(messages, threshold_tokens=16000, keep_tokens=3000, model=Summarizer()))
    assert result.compacted and result.method == "cleared" and result.cleared >= 20
    assert not any(m.name == SUMMARY_NAME for m in result.messages if isinstance(m, SystemMessage))
    assert result.after_tokens <= 8000 and paired(result.messages)
    assert ("post_compact", ) == tuple(event for event, _ in quiet_environment if event == "post_compact")


def test_the_model_writes_the_summary_with_thinking_off_and_the_request_kept_verbatim(quiet_environment):
    model = Summarizer()
    messages = [SystemMessage(content="Policy"), HumanMessage(content="Earlier: indent with tabs, never spaces."),
                AIMessage(content="Noted."), *turn(60, size=200)]
    result = asyncio.run(acompact_messages(messages, threshold_tokens=6000, keep_tokens=1000, model=model, force=True,
                                           instructions="the parser"))
    assert result.compacted and result.method == "model"
    summary = next(m for m in result.messages if m.name == SUMMARY_NAME).content
    assert "Fix the parser so it keeps UTF-8" in summary  # the model's part
    assert "## User messages (verbatim)" in summary and "indent with tabs, never spaces" in summary  # kept by code
    assert "src/file_0.py" in summary  # files touched, kept by code
    assert "Context compacted at the user's request" in summary
    prompt = model.calls[0][-1].content
    assert "focus on: the parser" in prompt and "RESULT of read_file" in prompt
    # The request being worked on follows the summary word for word.
    assert isinstance(result.messages[2], HumanMessage) and "Work only inside the project" in result.messages[2].content
    assert paired(result.messages)
    stages = [payload.get("stage") for event, payload in quiet_environment if event == "compact_progress"]
    assert "summarizing" in stages


def test_a_long_history_is_folded_in_part_by_part_and_a_summary_is_updated():
    model = Summarizer()
    previous = SystemMessage(content="Earlier: the user wants UTF-8 kept.", name=SUMMARY_NAME)
    messages = [previous, *turn(80, size=300)]
    asyncio.run(acompact_messages(messages, ctx_limit=12000, threshold_tokens=6000, keep_tokens=800, model=model, force=True))
    assert len(model.calls) > 1
    first = model.calls[0][-1].content
    assert "The summary so far" in first and "Earlier: the user wants UTF-8 kept." in first
    assert "The summary so far" in model.calls[1][-1].content and SUMMARY in model.calls[1][-1].content


def test_a_hosts_own_way_to_the_summary_comes_first_and_the_usual_way_stays_behind_it(monkeypatch):
    asked = []

    async def writer(*, rules, budget, ctx_limit, older, progress):
        asked.append({"rules": rules, "budget": budget, "older": len(older)})
        return asked and writer.reply
    monkeypatch.setitem(summarize.SUMMARY_WRITER, "write", writer)
    messages = [SystemMessage(content="Policy"), *turn(60, size=200)]

    def compact(model):
        return asyncio.run(acompact_messages(messages, threshold_tokens=6000, keep_tokens=1000, model=model, force=True,
                                             instructions="the parser"))
    # The host's summary is the summary: the model is not asked the usual way at all, and what code
    # keeps (the files the work touched) is attached to it all the same.
    writer.reply = "## Task and intent\nWritten by the host application from the chat's own conversation.\n" + "Detail. " * 20
    model = Summarizer()
    result = compact(model)
    assert result.method == "model" and not model.calls
    assert "Written by the host application" in result.summary and "src/file_0.py" in result.summary
    assert "focus on: the parser" in asked[0]["rules"] and "## Next step" in asked[0]["rules"] and asked[0]["older"] > 0
    # Nothing from the host, something useless, or an error: the usual way writes it.
    for reply in (None, "ok"):
        writer.reply = reply
        model = Summarizer()
        result = compact(model)
        assert result.method == "model" and model.calls and "Fix the parser so it keeps UTF-8" in result.summary

    async def broken(**_values):
        raise RuntimeError("no server")
    monkeypatch.setitem(summarize.SUMMARY_WRITER, "write", broken)
    model = Summarizer()
    assert compact(model).method == "model" and model.calls


def test_a_useless_model_answer_falls_back_to_the_summary_built_by_code():
    result = asyncio.run(acompact_messages(turn(60, size=200), threshold_tokens=6000, keep_tokens=1000,
                                           model=Summarizer(reply="ok"), force=True))
    assert result.compacted and result.method == "extractive"
    assert "src/parser_main.py" in result.summary
    assert any(isinstance(m, HumanMessage) and "Work only inside the project" in m.content for m in result.messages)


def test_thinking_is_switched_off_for_the_summary_request():
    from agent_sim.core.chat_client import ChatOpenAI
    llm = ChatOpenAI(model="m", base_url="http://127.0.0.1:9/v1", api_key="k",
                     extra_body={"reasoning_effort": "high", "chat_template_kwargs": {"enable_thinking": True}})
    quiet = summarize._quiet(llm, 3000)
    assert quiet.extra_body["reasoning_effort"] == "none"
    assert quiet.extra_body["chat_template_kwargs"]["enable_thinking"] is False
    assert quiet.max_tokens == 3000 and quiet.streaming and llm.extra_body["reasoning_effort"] == "high"


def test_one_enormous_fresh_result_is_cut_to_fit_and_says_so():
    messages = [HumanMessage(content="Read the log"),
                AIMessage(content="", tool_calls=[{"name": "read_file", "args": {"path": "big.log"}, "id": "x", "type": "tool_call"}]),
                ToolMessage(content="START\n" + "line of log\n" * 40000 + "END", tool_call_id="x", name="read_file")]
    result = asyncio.run(acompact_messages(messages, ctx_limit=20000, threshold_tokens=16000, keep_tokens=8000, force=True))
    tool = next(m for m in result.messages if isinstance(m, ToolMessage))
    assert "START" in tool.content and tool.content.endswith("END")
    assert "more than the context can hold" in tool.content
    assert summarize.estimate_tokens(result.messages) < 20000


def test_compaction_tokens_never_reach_the_chat_stream():
    """The summary request runs apart from the chat's callbacks: the Subagents panel and the
    chat stream listen through them and must not receive the summary's tokens."""
    from langchain.agents import create_agent
    from langchain_core.callbacks import BaseCallbackHandler

    class Listener(BaseCallbackHandler):
        def __init__(self):
            self.text = []

        def on_llm_end(self, response, **kwargs):
            self.text += [g.text for batch in response.generations for g in batch]

    class Worker(BaseChatModel):
        @property
        def _llm_type(self):
            return "worker"

        def _generate(self, messages, stop=None, run_manager=None, **kwargs):
            return ChatResult(generations=[ChatGeneration(message=AIMessage(content="Continuing the parser fix."))])

    middleware = ContextCompactionMiddleware(model=Summarizer(reply=SUMMARY + "\nSECRET-SUMMARY-TOKEN"),
                                             threshold_tokens=6000, keep_tokens=1000)
    agent = create_agent(model=Worker(), tools=[], middleware=[middleware])

    listener = Listener()

    async def run():
        seen = []
        async for chunk, meta in agent.astream({"messages": turn(60, size=200)}, stream_mode="messages",
                                               config={"callbacks": [listener]}):
            if meta.get("langgraph_node") == "model":
                seen.append(str(chunk.content))
        return seen
    streamed = "".join(asyncio.run(run()))
    assert "Continuing the parser fix." in streamed and "SECRET-SUMMARY-TOKEN" not in streamed
    assert "Continuing the parser fix." in "".join(listener.text)
    assert not any("SECRET-SUMMARY-TOKEN" in text for text in listener.text)


def test_restarts_start_from_the_compacted_history():
    from agent_sim.core.run_control import absorb_graph_messages
    messages = [HumanMessage(content="old")]
    absorb_graph_messages(messages, {"compaction": {"messages": [RemoveMessage(id=REMOVE_ALL_MESSAGES),
                                                                 SystemMessage(content="summary", name=SUMMARY_NAME),
                                                                 HumanMessage(content="request")]}})
    assert [m.content for m in messages] == ["summary", "request"]


def test_old_results_are_folded_when_nothing_older_can_be_summarized(quiet_environment):
    """One long turn with nothing before it: there is no older history to summarize, but its old
    tool results can be folded. They were left as they were, and the same attempt came back before
    every model call and ended in "nothing to compact"."""
    calls = [{"id": f"c{number}", "name": "read_file", "args": {"path": f"part{number}.md"}, "type": "tool_call"} for number in range(7)]
    # One step that read seven files at once: a single group, which always stays whole.
    messages = [SystemMessage(content="Policy"), HumanMessage(content="Read the seven parts."), AIMessage(content="", tool_calls=calls)]
    messages += [ToolMessage(content=f"Part {call['id']}. " + "facts and figures " * 150, tool_call_id=call["id"], name="read_file")
                 for call in calls]
    before = measure(messages, 9000)
    # The system prompt and the tools (9000) fill the context; the turn itself is within what
    # stays whole, so nothing of it is "older".
    result = asyncio.run(acompact_messages(messages, threshold_tokens=before - 100, overhead=9000))
    assert result.compacted and result.method == "cleared" and result.cleared >= 1
    assert result.after_tokens < result.before_tokens and CLEARED_MARK in str([m.content for m in result.messages])
    assert [event for event, _payload in quiet_environment if event == "post_compact"] and \
        not any(payload.get("stage") == "skipped" for event, payload in quiet_environment if event == "compact_progress")
    # What is left has nothing more to fold: the next attempt starts nothing and shows nothing.
    quiet_environment.clear()
    again = asyncio.run(acompact_messages(result.messages, threshold_tokens=before - 100, overhead=9000))
    assert not again.compacted and quiet_environment == []
    # The same without the model (what the history does by itself before a turn).
    plain = summarize.compact_messages(messages, threshold_tokens=before - 100, overhead=9000)
    assert plain.compacted and plain.method == "cleared" and plain.after_tokens < plain.before_tokens
