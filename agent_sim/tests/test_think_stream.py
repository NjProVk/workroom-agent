"""ThinkStream: a model's text split into thinking and answer by <think> tags, however it is chunked."""
from __future__ import annotations

import random

import pytest

from agent_sim.core.think_stream import ThinkStream, classify_think_close

TEXTS = [
    "Just an answer, no tags.",
    "<think>\nplan the work\n</think>\nThe answer.",
    "<think>\nmention the `</think>` tag here\nstill thinking\n</think>\nDone.",
    "<think>first line\nsecond</think>\nAnswer after a glued close.",
    "Answer first, then <think>not a thought</think> in the text.",
    "<think>\nunfinished thought with no close",
    "<think>\n</think>\n",
]


def run(text, sizes):
    stream, events = ThinkStream(), []
    position = 0
    for size in sizes:
        events += stream.feed(text[position:position + size])
        position += size
    events += stream.feed(text[position:])
    events += stream.finish()
    # Whitespace-only thinking around an empty block depends on where a chunk ends; it shows nothing.
    thinking = "".join(piece for kind, piece in events if kind == "thinking").strip()
    content = "".join(piece for kind, piece in events if kind == "content")
    return thinking, content, stream.answer


@pytest.mark.parametrize("text", TEXTS)
def test_chunking_does_not_change_the_split(text):
    whole = run(text, [])
    by_char = run(text, [1] * len(text))
    rng = random.Random(7)
    sizes = [rng.randint(1, 6) for _ in range(len(text))]
    assert by_char == whole
    assert run(text, sizes) == whole
    assert whole[1] == whole[2]  # answer collects exactly the content sent


def test_plain_text_is_all_answer():
    assert run(TEXTS[0], []) == ("", TEXTS[0], TEXTS[0])


def test_a_closed_block_is_thinking_and_the_rest_the_answer():
    thinking, content, _ = run(TEXTS[1], [3] * 20)
    assert "plan the work" in thinking and "</think>" not in thinking
    assert content.strip() == "The answer."


def test_a_mentioned_tag_inside_thinking_does_not_end_it():
    thinking, content, _ = run(TEXTS[2], [])
    assert "`</think>`" in thinking and "still thinking" in thinking
    assert content.strip() == "Done."


def test_text_before_a_tag_makes_the_whole_line_an_answer():
    thinking, content, _ = run(TEXTS[4], [])
    assert thinking == "" and "<think>not a thought</think>" in content


def test_a_tool_call_ends_the_thinking_and_the_next_step_may_think_again():
    stream = ThinkStream()
    events = stream.feed("<think>\nlooking")
    events += stream.tool_chunks_started()
    assert [kind for kind, _ in events] == ["thinking"] * len(events) and not stream.thinking
    stream.tools_ran()
    events = stream.feed("<think>\nagain\n</think>\nfinal")
    events += stream.finish()
    assert "again" in "".join(p for k, p in events if k == "thinking")
    assert stream.answer.strip() == "final"


def test_close_classification():
    assert classify_think_close("</think>\n", 0, 0) == "close"
    assert classify_think_close("a `</think>` b", 3, 2) == "mention"
    assert classify_think_close("done.</think>", 5, 5) == "hold"
    assert classify_think_close("done.</think>\nnext", 5, 5) == "close"
