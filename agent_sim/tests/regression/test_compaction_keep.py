"""What a compaction keeps whatever the model writes: the messages the user pinned, the user's
word on what to keep and what to shorten, where large results are saved, and the replaced
messages in a file the agent can search."""
import asyncio
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

import agent_sim.core.summarize as summarize
from agent_sim import embed
from agent_sim.core import tool_results
from agent_sim.core.summarize import (
    CLEARED_MARK, GAUGE, KEEP, PINNED_HEAD, SUMMARY_NAME, acompact_messages, clear_old_tool_results, compact_messages,
)
from test_context_compaction_pipeline import SUMMARY, Summarizer, paired, turn

RULE = "Never touch the vendor folder: the client's lawyers audit it. " * 3


@pytest.fixture(autouse=True)
def quiet_environment(monkeypatch, tmp_path):
    events = []
    monkeypatch.setattr(summarize, "_encoding", lambda: None)
    monkeypatch.setattr(summarize, "_clear_read_cache", lambda: None)
    monkeypatch.setattr(summarize, "_hook", lambda event, payload: events.append((event, payload)) or {})

    async def ahook(event, payload):
        events.append((event, payload))
        return {}
    monkeypatch.setattr(summarize, "_ahook", ahook)
    GAUGE.ratio, GAUGE.samples = 1.0, 0
    before, folder = dict(KEEP), tool_results._session_dir
    tool_results.set_session_dir(tmp_path)
    yield events
    KEEP.clear()
    KEEP.update(before)
    tool_results.set_session_dir(folder)


def summary_of(result):
    return next(m for m in result.messages if m.name == SUMMARY_NAME).content


def compact(messages, model=None, **values):
    return asyncio.run(acompact_messages(messages, threshold_tokens=6000, keep_tokens=1000, model=model, force=True, **values))


def test_a_pinned_message_stays_word_for_word_whoever_writes_the_summary():
    embed.set_compaction_keep(pinned=[{"role": "user", "text": RULE}, {"role": "assistant", "text": "The port is 8443, not 443."}])
    messages = [SystemMessage(content="Policy"), HumanMessage(content=RULE), AIMessage(content="Noted."), *turn(60, size=200)]
    by_model = compact(messages, Summarizer())
    by_code = compact_messages(messages, threshold_tokens=6000, keep_tokens=1000, force=True)
    for result in (by_model, by_code):
        text = summary_of(result)
        assert result.compacted and PINNED_HEAD in text
        assert f"1. [user] {RULE.strip()}" in text and "2. [assistant] The port is 8443, not 443." in text
        assert text.count(PINNED_HEAD) == 1 and paired(result.messages)


def test_the_model_is_told_about_the_pins_and_the_event_counts_them(quiet_environment):
    embed.set_compaction_keep(pinned=[{"role": "user", "text": RULE}])
    model = Summarizer()
    compact([SystemMessage(content="Policy"), HumanMessage(content=RULE), AIMessage(content="Noted."), *turn(60, size=200)], model)
    assert "The messages the user pinned are attached separately" in model.calls[0][-1].content
    done = [payload for event, payload in quiet_environment if event == "post_compact"]
    assert done[-1]["pinned"] == 1


def test_a_subagents_summary_carries_none_of_the_chats_pins():
    from agent_sim.core.subagents import _definition
    embed.set_compaction_keep(pinned=[{"role": "user", "text": RULE}])
    messages = [SystemMessage(content="Policy"), *turn(60, size=200)]
    token = _definition.set({"name": "helper"})
    try:
        model = Summarizer()
        inside = compact(messages, model)
        assert inside.compacted and PINNED_HEAD not in summary_of(inside)
        assert "pinned are attached" not in model.calls[0][-1].content
    finally:
        _definition.reset(token)
    assert PINNED_HEAD in summary_of(compact(messages, Summarizer()))


def test_a_pinned_message_that_is_still_whole_among_the_recent_ones_is_not_repeated():
    recent = "Deploy only after the smoke test passes on the staging host, and never on a Friday evening."
    embed.set_compaction_keep(pinned=[{"role": "user", "text": recent}])
    messages = [SystemMessage(content="Policy"), *turn(60, size=200), HumanMessage(content=recent)]
    result = compact(messages, Summarizer())
    assert result.compacted and PINNED_HEAD not in summary_of(result)
    assert any(isinstance(m, HumanMessage) and m.content == recent for m in result.messages)


def test_a_second_compaction_carries_the_pins_once_and_an_unpinned_one_goes(quiet_environment):
    embed.set_compaction_keep(pinned=[{"role": "user", "text": RULE}])
    first = compact([SystemMessage(content="Policy"), HumanMessage(content=RULE), AIMessage(content="Noted."), *turn(60, size=200)],
                    Summarizer())
    model = Summarizer()
    second = compact([*first.messages, *turn(60, size=200)], model)
    text = summary_of(second)
    assert text.count(PINNED_HEAD) == 1 and RULE.strip() in text
    # The summary the model is given to update comes without the pinned section: code attaches it.
    assert PINNED_HEAD not in model.calls[0][-1].content
    embed.set_compaction_keep(pinned=[])
    third = compact([*second.messages, *turn(60, size=200)], Summarizer())
    assert PINNED_HEAD not in summary_of(third)


def test_pins_longer_than_their_share_are_shortened_equally_and_short_ones_stay_whole():
    long = "word " * 6000
    embed.set_compaction_keep(pinned=[{"role": "user", "text": "Short and whole."}, {"role": "user", "text": long},
                                      {"role": "assistant", "text": long + "tail"}])
    result = asyncio.run(acompact_messages([SystemMessage(content="Policy"), *turn(60, size=200)], ctx_limit=16000,
                                           threshold_tokens=6000, keep_tokens=1000, model=Summarizer(), force=True))
    text = summary_of(result)
    assert "1. [user] Short and whole." in text and text.count("[excerpt]") >= 2
    section = text[text.index(PINNED_HEAD):text.index("</pinned>")]
    assert len(section) // 4 <= 16000 // 8 + 64  # an eighth of the context between them


def test_the_users_standing_word_and_this_compactions_word_both_reach_the_model():
    embed.set_compaction_keep(instructions="Keep every command that was run, word for word.")
    model = Summarizer()
    compact([SystemMessage(content="Policy"), *turn(60, size=200)], model, instructions="drop the log dumps")
    prompt = model.calls[0][-1].content
    assert "standing instructions for every compaction: Keep every command that was run, word for word." in prompt
    assert "focus on: drop the log dumps" in prompt and "The user decides the level of detail" in prompt
    assert "## Leads and open threads" in prompt and "Keep every lead" in prompt
    # With nothing asked, the rules stay as they were.
    embed.set_compaction_keep(instructions="")
    plain = Summarizer()
    compact([SystemMessage(content="Policy"), *turn(60, size=200)], plain)
    assert "The user decides the level of detail" not in plain.calls[0][-1].content


def saved_result(tmp_path, call):
    body = "\n".join(f"row {number}: value {number * 7}" for number in range(9000))
    wrapped = tool_results.persist_output(body, call, name="mcp_query", force=True, shown=4000)
    return body, wrapped


def test_a_cleared_result_that_was_saved_keeps_the_path_of_its_file(tmp_path):
    body, wrapped = saved_result(tmp_path, "c0")
    path = tool_results.SAVED.match(wrapped).group(2).strip()
    messages = [HumanMessage(content="Query the table."),
                AIMessage(content="", tool_calls=[{"name": "mcp_query", "args": {"q": "all"}, "id": "c0", "type": "tool_call"}]),
                ToolMessage(content=wrapped, tool_call_id="c0", name="mcp_query"), *turn(6)[1:]]
    cleared, count = clear_old_tool_results(messages, keep_last=4, min_tokens=50)
    note = cleared[2].content
    assert count >= 1 and note.startswith(CLEARED_MARK)
    assert f"is saved to: {path} (read the part you need)" in note and f"returned {len(body)} characters" in note
    assert "row 0: value 0" in note and "<persisted-output>" not in note  # the gist is of the result, not of the wrapper
    assert Path(path).read_text(encoding="utf-8") == body


def test_the_summary_lists_where_saved_results_are(tmp_path):
    body, wrapped = saved_result(tmp_path, "s0")
    path = tool_results.SAVED.match(wrapped).group(2).strip()
    messages = [SystemMessage(content="Policy"), HumanMessage(content="Query the table."),
                AIMessage(content="", tool_calls=[{"name": "mcp_query", "args": {"q": "all"}, "id": "s0", "type": "tool_call"}]),
                ToolMessage(content=wrapped, tool_call_id="s0", name="mcp_query"), *turn(60, size=200)[1:]]
    text = summary_of(compact(messages, Summarizer()))
    assert "## Saved tool outputs" in text and f"{path} ({len(body)} characters)" in text and "mcp_query(" in text


def test_the_replaced_messages_are_saved_in_full_and_the_agent_is_told_where(quiet_environment, tmp_path):
    embed.set_compaction_keep(archive=True)
    messages = [SystemMessage(content="Policy"), HumanMessage(content="Find the odd host in the scan."),
                AIMessage(content="The host 10.0.7.13 answers on port 8081 with an old banner; not followed up yet."),
                *turn(60, size=200)]
    result = compact(messages, Summarizer())
    files = list((tmp_path / "compacted").glob("*.md"))
    assert len(files) == 1
    saved = files[0].read_text(encoding="utf-8")
    assert "10.0.7.13 answers on port 8081" in saved and "src/file_3.py" in saved and "def code():" in saved
    text = summary_of(result)
    assert f"The replaced messages are saved in full at {files[0]}" in text and "Do not read it whole" in text
    done = [payload for event, payload in quiet_environment if event == "post_compact"]
    assert done[-1]["archive"] == str(files[0])
    # The next compaction saves the summary before it too, and that one names the first file.
    second = compact([*result.messages, *turn(60, size=200)], Summarizer())
    files = sorted((tmp_path / "compacted").glob("*.md"))
    assert len(files) == 2 and str(files[0]) in files[1].read_text(encoding="utf-8")
    assert f"saved in full at {files[1]}" in summary_of(second)


def test_without_the_hosts_word_nothing_is_saved_and_a_compaction_that_changes_nothing_leaves_no_file(tmp_path):
    messages = [SystemMessage(content="Policy"), *turn(60, size=200)]
    result = compact(messages, Summarizer())
    assert result.compacted and not (tmp_path / "compacted").exists()
    assert "saved in full" not in summary_of(result)
    embed.set_compaction_keep(archive=True)
    # Not forced, and already small: nothing to do, so nothing is written.
    small = [SystemMessage(content="Policy"), HumanMessage(content="Hi"), AIMessage(content="Hello")]
    unchanged = asyncio.run(acompact_messages(small, threshold_tokens=6000, keep_tokens=1000, model=Summarizer()))
    assert not unchanged.compacted and not list((tmp_path / "compacted").glob("*.md"))
