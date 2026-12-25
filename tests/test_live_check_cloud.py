"""Faults found when the app was tried on a cloud model (25 December 2026)."""
from __future__ import annotations

import pytest

from fake_server import text_plan, tool_plan
from test_cancel_sent import app, ended  # noqa: F401 (app: a bridge with the real engine)
from test_chat_titles import answering


def tools(session):
    return [block for block in session["messages"][-1]["blocks"] if block["type"] == "tool"]


def test_answers_of_calls_made_at_once_while_planning_are_each_calls_own(app):  # noqa: F811
    """Two files read in one step: each card has its own file, not the other's."""
    for name in ("first", "second", "third"):
        (app.project / f"{name}.txt").write_text(f"the {name} file", encoding="utf-8")
    app.settings.save({"planning_enabled": True})
    answering(app, tool_plan([(f"c{n}", "read_file", {"path": f"{name}.txt"}) for n, name in enumerate(("first", "second", "third"))], text="I look at the files."),
              text_plan("Now the plan. <plan>1. Answer.</plan>"), text_plan("Done."))
    session = app.send_message({"text": "What is in the files?"})
    assert ended(app, session)
    read = {block["args"]["path"]: block["result"] for block in tools(session) if block["name"] == "read_file"}
    assert {path: f"the {path[:-4]} file" in result for path, result in read.items()} == {"first.txt": True, "second.txt": True, "third.txt": True}
    # What the model says before and after them are two paragraphs of the plan.
    plan = next(block for block in tools(session) if block["name"] == "planning")
    assert "I look at the files.\n\nNow the plan." in plan["result"]


def test_a_call_with_an_argument_of_nearly_the_right_name_is_made(app):  # noqa: F811
    """Models call the command "cmd": the call was refused, and made again a step later."""
    answering(app, tool_plan([("c1", "run_command", {"cmd": "echo hello-there", "description": "Say hello"})]), text_plan("Said."))
    session = app.send_message({"text": "Say hello"})
    assert ended(app, session)
    card = tools(session)[0]
    assert card["state"] == "done" and "hello-there" in card["result"].split("[cwd", 1)[1] and card["args"]["cmd_command"] == "echo hello-there"


LONG = "The road was long and the weather was fine, and nothing of note took place that day. "
MORE = "The next day was like the one before, only the wind had turned to the north by noon. "


def told(tokens, answer=40):
    return {"prompt_tokens": tokens, "completion_tokens": answer, "total_tokens": tokens + answer}


def compactions(session):
    return [str(block["result"]) for message in session["messages"] for block in message.get("blocks") or [] if block.get("name") == "compact_context"]


@pytest.mark.parametrize("mode", ["agent", "chat"])
def test_a_talk_that_has_room_is_not_compacted(app, mode):  # noqa: F811
    """The server counts the system prompt and the tools too. A place that weighed the messages alone took the difference
    for a tokenizer three times as greedy: the talk was compacted at two thirds of its limit, by code and not by the model."""
    app.settings.save({"mode": mode, "context_compression_enabled": True, "context_auto": False, "model_context_tokens": 40000, "compact_trigger_percent": 70})
    answering(app, text_plan("Ostrin.", usage=told(17000)))
    session = app.send_message({"text": "Which town is the capital?\n" + LONG * 100})
    assert ended(app, session)
    answering(app, text_plan("Forty-seven.", usage=told(25200)))
    app.send_message({"id": session["id"], "text": "How many members?\n" + LONG * 420})
    assert ended(app, session)
    assert compactions(session) == [] and len(app.api.requests) == 2
    assert LONG * 100 in str(app.api.requests[-1]["messages"])  # the first message went whole


@pytest.mark.parametrize("mode", ["agent", "chat"])
def test_a_talk_without_room_is_compacted_once_and_by_the_model(app, mode):  # noqa: F811
    app.settings.save({"mode": mode, "context_compression_enabled": True, "context_auto": False, "model_context_tokens": 40000, "compact_trigger_percent": 60})
    answering(app, text_plan("Ostrin.", usage=told(27000)))
    first, second = (420, 0) if mode == "agent" else (1000, 450)  # a plain chat carries no tools beside its messages
    session = app.send_message({"text": "Which town is the capital?\n" + LONG * first})
    assert ended(app, session)
    answering(app, text_plan("## Task and intent\nThe capital of the country is Ostrin; the user asks about it in one line."), text_plan("Forty-seven.", usage=told(17000)))
    app.send_message({"id": session["id"], "text": "How many members?\n" + MORE * second})
    assert ended(app, session)
    done = compactions(session)
    assert len(done) == 1 and "summary written by the model" in done[0] and "The capital of the country is Ostrin" in done[0]
    # Three requests: the answer, the summary, the answer. The last one has the summary, and of the long message its beginning at most.
    last = str(app.api.requests[-1]["messages"])
    assert len(app.api.requests) == 3 and "The capital of the country is Ostrin" in last and last.count(LONG.strip()) < first / 2
