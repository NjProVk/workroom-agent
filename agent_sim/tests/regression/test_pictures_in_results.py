"""A picture from a tool travels written in letters. They are for the program that shows it: no reader is given them for words, and
no model that is told of the result once more (by the journal of past turns, by a recall, by the note of a turn without an answer)."""
import asyncio
import importlib
import itertools
import json
import os
from types import SimpleNamespace

import pytest
from langchain_core.messages import ToolMessage
from langchain_core.tools import StructuredTool

from agent_sim.core import config, paths, session_history, tool_results
from agent_sim.core.permissions import PermissionContext, isolated_permissions
from agent_sim.core.working_memory import WorkingMemory, tap_stream
from agent_sim.models import get_model
from agent_sim.tests.console_terminal import Played

LETTERS = "iVBORw0KGgoAAAANSUhEUg" * 2000
WORDS = "The screen: one window, a table of 12 rows."
NAMED = "[Media attachment, not repeated here]"
LOOK = [{"type": "text", "text": WORDS, "id": "lc_1"}, {"type": "image", "base64": LETTERS, "mime_type": "image/png", "id": "lc_2"}]
TIMES = itertools.count(1)  # no two looks are alike: the engine puts a note into the result of a call made again and again


def look(time: int) -> list:
    """The screen as a picture."""
    return LOOK


@pytest.fixture
def played(tmp_path, monkeypatch):
    """start(mode, play, **options): that mode of the engine in front of a played model, with a tool `look` that returns a picture.
    Its say(message) gives the events of one turn; its requests are what the model was sent."""
    path, servers = tmp_path / "config.ini", []
    monkeypatch.setattr(config, "CONFIG_PATHS", [path])
    for name in [name for name in os.environ if name.startswith("AGENT_SIM_") and name != "AGENT_SIM_HOME"]:
        monkeypatch.delenv(name)

    def start(mode, play, **options):
        servers.append(Played(play))
        path.write_text(f"[agent_sim]\nollama_host = {servers[-1].url}\napi_provider = llamacpp\nmodel = played\n", encoding="utf-8")
        config.get_settings.cache_clear()
        model = get_model(mode)(use_skills=False, mcp_tools=[StructuredTool.from_function(look)], **options)
        model.planning = False

        async def turn(message):
            with isolated_permissions(PermissionContext(mode="bypassPermissions")):
                return [event async for event in tap_stream(model.stream(message), model)]
        return SimpleNamespace(model=model, requests=servers[-1].requests, say=lambda message: asyncio.run(turn(message)))
    yield start
    for server in servers:
        server.close()
    config.get_settings.cache_clear()


def looks_once(request, words, planning, last, answer="One window."):
    """A model that looks at the screen and answers."""
    return answer if any(row["role"] == "tool" for row in request["messages"]) else ("look", {"time": next(TIMES)})


def orchestrated(request, words, planning, last):
    """The same model in each of the orchestrator's parts: the planner looks too."""
    if "strict data formatter" in str(request["messages"][0]["content"]):
        return '["Say what is on the screen"]'
    if "Validate whether developer output" in words:
        return '{"status": "ok", "feedback": ""}'
    return looks_once(request, words, planning, last) if request.get("tools") else "Say what is on the screen."


@pytest.mark.parametrize("mode,play,looks", [("agent", looks_once, 1), ("orchestrator", orchestrated, 2)])
def test_a_picture_goes_to_the_program_that_shows_it_and_nowhere_else(played, mode, play, looks):
    events = played(mode, play).say("What is on the screen?")
    results = [event.payload["content"] for event in events if event.type == "tool_result" and event.payload["name"] == "look"]
    assert results == [str(LOOK)] * looks  # as the app takes the picture out of it (sim_gui/services/outputs.py)
    others = [event for event in events if event.type != "tool_result"]
    assert not [event.type for event in others if LETTERS[:22] in str(event.payload)]
    # Nor are the words of a result the model's own: they stand in the result alone.
    assert not [event.type for event in others if WORDS in str(event.payload)]


@pytest.mark.parametrize("silent,asked", [("You are the Planner", "strict data formatter"),
                                          ("Execute ONLY the current task", "Validate whether developer output")])
def test_the_results_stand_for_the_answer_of_one_who_ends_without_a_word(played, silent, asked):
    """The orchestrator's planner or developer: the next one gets what the tools said, with the picture named."""
    def play(request, words, planning, last):
        looked = any(row["role"] == "tool" for row in request["messages"])
        return "" if looked and silent in str(request["messages"]) else orchestrated(request, words, planning, last)
    team = played("orchestrator", play)
    team.say("What is on the screen?")
    given = next(text for text in (str(request["messages"]) for request in team.requests) if asked in text)
    assert WORDS in given and NAMED in given and LETTERS[:22] not in given


def test_the_next_message_tells_of_a_picture_by_its_words(played):
    agent = played("agent", looks_once, persistent_memory=True)
    agent.say("What is on the screen?")
    agent.say("And now?")
    asked = str(agent.requests[-1]["messages"][-1]["content"])
    assert f"look: {WORDS} {NAMED}" in asked and LETTERS[:22] not in asked


def test_a_chat_saved_with_the_letters_of_a_picture_is_opened_without_them():
    """Versions up to 0.14.1 left them in the journal: the result as it came, cut in the middle of the picture."""
    journal, cut, viewed = WorkingMemory(), "...[TRUNCATED]", json.dumps({"is_vision_content": True, "screenshot_base64": LETTERS, "url": "shot.png"})
    for saved, said in ((str(LOOK)[:8000] + cut, f"{WORDS} {NAMED}"), (str(LOOK), f"{WORDS} {NAMED}"),
                        (viewed[:8000] + cut, "[Image attachment, not repeated here]"), (viewed, "[Image attachment: shot.png, not repeated here]")):
        journal.load_list([{"tools": [{"name": "look", "content": saved}]}])
        assert f"look: {said}" in journal.format_prompt_block() and LETTERS[:22] not in journal.format_recall()
    # Words that only look like it stay as they were saved.
    for saved in ("HTTP 200 OK", "[1, 2, 3]", "[see {'type': 'image', 'base64': 'AAAA'}]", str([LOOK[0]] * 200)[:8000] + cut):
        journal.load_list([{"tools": [{"name": "read_file", "content": saved}]}])
        assert journal.turns[0]["tools"][0]["content"] == saved


@pytest.mark.parametrize("mode,play", [("agent", looks_once), ("orchestrator", orchestrated)])
def test_what_an_agent_recalls_of_a_picture_is_its_words(played, mode, play):
    agent = played(mode, play, tools_memory=True)
    agent.say("What is on the screen?")
    owner = agent.model if mode == "agent" else agent.model._developer
    recall = next(tool for tool in owner._tools if tool.name == "recall_past_tools")
    told = recall.invoke({})
    assert WORDS in told and NAMED in told and LETTERS[:22] not in told


@pytest.mark.parametrize("planning", [False, True])
def test_a_turn_without_an_answer_is_noted_by_the_words_of_its_results(played, planning):
    agent = played("agent", lambda *asked: "" if planning else looks_once(*asked, answer=""))
    if planning:
        async def looks_at_the_plan(message):
            yield "tool_result", {"name": "look", "content": str(LOOK)}
        agent.model.planning, agent.model._create_plan = True, looks_at_the_plan
    agent.say("What is on the screen?")
    note = str(agent.model.memory.get_all()[-1].content)
    assert f"- look: {WORDS} {NAMED}" in note and LETTERS[:22] not in note


def test_a_recalled_session_tells_of_a_picture_by_its_words():
    tool_results.set_session_dir(paths.sessions_dir() / "now")
    session_history.record_tool_result(ToolMessage(name="look", tool_call_id="c1", content=LOOK), "look", {})
    told = []
    mode = SimpleNamespace(queue_inject=told.append, _ctx_limit=32768)
    session_history.recall_sessions(mode, "current")
    assert WORDS in told[0] and NAMED in told[0] and LETTERS[:22] not in told[0]
    # The archive itself keeps the picture.
    assert LETTERS in (tool_results.get_session_dir() / "history.jsonl").read_text(encoding="utf-8")


@pytest.mark.parametrize("view", ["console", "turn_tui"])
def test_a_console_shows_the_words_of_a_result_and_names_its_picture(view):
    shown = importlib.import_module(f"agent_sim.ui.{view}")._format_tool_result({"name": "look", "content": str(LOOK)})
    assert shown.endswith(f"\n{WORDS}\n[Image]")


def test_the_words_of_a_result():
    words, picture = LOOK
    assert tool_results.result_words(LOOK) == tool_results.result_words(str(LOOK)) == f"{WORDS}\n{NAMED}"
    assert tool_results.result_words([picture, words, "and a line"]) == f"{NAMED}\n{WORDS}\nand a line"
    # What view_image returns: its file is named, so the model can look again.
    seen = json.dumps({"is_vision_content": True, "screenshot_base64": LETTERS, "url": "shot.png"})
    assert tool_results.result_words(seen) == "[Image attachment: shot.png, not repeated here]"
    # A picture given by its address: the same.
    there = "https://example.com/shot.png"
    for block in ({"type": "image", "url": there}, {"type": "image_url", "image_url": {"url": there}}, {"type": "input_image", "image_url": there}):
        assert tool_results.result_words([words, block]) == f"{WORDS}\n[Media attachment: {there}, not repeated here]"
    assert tool_results.result_words([{"type": "image_url", "image_url": {"url": "data:image/png;base64," + LETTERS}}]) == NAMED
    # Whatever holds no picture stays as it is, the letters of one that a tool gives as text too: that is what the model was given.
    for text in ("", "HTTP 200 OK", "[1, 2, 3]", "[{'type': 'text'", str([words]), json.dumps([picture])):
        assert tool_results.result_words(text) == text
    assert tool_results.result_words([words, words]) == f"{WORDS}\n{WORDS}"
