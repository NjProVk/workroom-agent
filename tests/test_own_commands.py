"""The user's own slash commands (Settings -> Commands): a name, a text with places for what is
typed after it, and what the app does with the text."""
from __future__ import annotations

from datetime import date
import json

import pytest

from sim_gui.services import commands
from sim_gui.services.settings import DEFAULT_ENGINE
from sim_gui.services.transfers import MESSAGE_MARK, cut_memory
from test_qt_bridge import FakeProcess, bridge_with_chat

ENGINE = pytest.mark.skipif(not DEFAULT_ENGINE.exists(), reason="The engine (agent_sim/) is missing")
REVIEW = {"name": "review", "description": "Review a file", "action": "send",
          "text": "Review {{1}} for bugs. Focus: {{2|correctness}}. Project: {{project}}."}


def test_a_command_is_kept_with_a_name_of_its_own_and_a_text():
    rows = commands.clean([{"name": " /Review ", "description": "  Review   a file ", "text": " Review {{1}} ", "action": "fly"},
                           {"name": "ship-it", "text": "Release {{args}}", "action": "chat"}])
    assert rows == [{"name": "review", "description": "Review a file", "text": "Review {{1}}", "action": "send"},
                    {"name": "ship-it", "description": "", "text": "Release {{args}}", "action": "chat"}]
    for bad, word in (([{"name": "my command", "text": "x"}], "Latin letters"), ([{"name": "compact", "text": "x"}], "of the app itself"),
                      ([{"name": "a", "text": "x"}, {"name": "a", "text": "y"}], "Two commands"), ([{"name": "a", "text": " "}], "needs a text"),
                      ([{"name": "goal", "text": "x"}], "of the app itself"), ("nope", "At most")):
        with pytest.raises(ValueError, match=word):
            commands.clean(bad)


def test_the_places_of_a_text_are_filled_from_what_was_typed():
    context = {"project": "C:/work/shop", "file": "src/cart.py"}
    assert commands.expand(REVIEW, 'src/cart.py "the totals"', context) == \
        "Review src/cart.py for bugs. Focus: the totals. Project: C:/work/shop."
    assert commands.expand(REVIEW, "src/cart.py", context) == "Review src/cart.py for bugs. Focus: correctness. Project: C:/work/shop."
    assert commands.words("C:\\dir\\file.py 'two words' \"and more\" last") == ["C:\\dir\\file.py", "two words", "and more", "last"]
    everything = {"name": "x", "action": "send", "text": "Open {{ file }} on {{date}}; asked: {{args}}; {{unknown}} and {{ 9 | none }}."}
    assert commands.expand(everything, "be quick", context) == \
        f"Open src/cart.py on {date.today().isoformat()}; asked: be quick; {{{{unknown}}}} and none."
    # A text with no place for the user's words gets them at its end; with nothing typed it is itself.
    plain = {"name": "standup", "action": "send", "text": "Write the standup note from today's commits."}
    assert commands.expand(plain, "in Polish") == "Write the standup note from today's commits.\n\nin Polish"
    assert commands.expand(plain, "") == "Write the standup note from today's commits."


def test_a_call_is_told_from_other_lines_and_the_agent_reads_what_it_stands_for():
    rows = [REVIEW, {"name": "probe", "action": "subagent", "text": "Probe {{args}}", "description": ""}]
    assert commands.invocation("/review src/a.py  tests ", rows) == (REVIEW, "src/a.py  tests")
    assert commands.invocation("/review", rows) == (REVIEW, "") and commands.invocation("/Review x", rows) == (REVIEW, "x")
    for text in ("/reviewer x", "review x", "/compact", "say /review x", ""):
        assert commands.invocation(text, rows) is None
    text = commands.prompt(REVIEW, "src/a.py", "/review src/a.py", {"project": "P"})
    assert text.startswith("Added by the desktop app: the user ran their own command /review.")
    assert '<command name="review">\nReview src/a.py for bugs. Focus: correctness. Project: P.\n</command>' in text
    assert text.endswith(MESSAGE_MARK + "/review src/a.py")
    handed = commands.prompt(rows[1], "the login form", "/probe the login form")
    assert "delegate_task" in handed and "<task>\nProbe the login form\n</task>" in handed


def test_an_answer_to_a_command_is_written_again_from_the_engines_own_memory(tmp_path):
    typed = "/review src/a.py"
    sent = commands.prompt(REVIEW, "src/a.py", typed, {})
    twice = "Added by the desktop app, not typed by the user:\n\n<permission_mode>ask</permission_mode>" + MESSAGE_MARK + sent
    for content in (sent, twice, sent + '\n\n<attached_file path="a.py">\nx\n</attached_file>'):
        path = tmp_path / "memory.json"
        path.write_text(json.dumps({"messages": [{"role": "user", "content": "earlier"}, {"role": "assistant", "content": "ok"},
                                                 {"role": "user", "content": content}, {"role": "assistant", "content": "done"}]}),
                        encoding="utf-8")
        kept = cut_memory(path, typed)
        assert kept is not None and [row["content"] for row in kept["messages"]] == ["earlier", "ok"]


@ENGINE
def test_the_bridge_fills_a_command_in_and_keeps_the_line_as_it_was_typed(tmp_path, monkeypatch):
    from sim_gui.engine.process import AgentProcess
    monkeypatch.setattr(AgentProcess, "start", lambda self: None)
    app, bridge, session = bridge_with_chat(tmp_path, {"custom_commands": [
        REVIEW, {"name": "probe", "action": "subagent", "text": "Probe {{args}} in {{file}}"},
        {"name": "note", "action": "insert", "text": "Note about {{args}}:\n- "}]})
    sid = session["id"]
    responses = []
    bridge.response.connect(lambda raw: responses.append(json.loads(raw)))
    try:
        bridge.send_message({"id": sid, "text": "/review src/cart.py totals"})
        sent = bridge.processes[sid].outbox[-1]
        # A turn like any message, not a command of the engine's; the chat shows what was typed.
        assert sent["type"] == "send" and sent["text"].endswith(MESSAGE_MARK + "/review src/cart.py totals")
        assert f"Review src/cart.py for bugs. Focus: totals. Project: {session['project']}." in sent["text"]
        assert session["messages"][-1]["text"] == "/review src/cart.py totals" and session["messages"][-1]["command"] == "review"
        # While the agent works, the user's own command steers it as a message does.
        process = FakeProcess()
        bridge.processes[sid], session["status"] = process, "running"
        bridge.send_message({"id": sid, "text": "/probe the login form", "open_file": "web/login.js"})
        steer = process.written[-1]
        assert steer["type"] == "inject" and "<task>\nProbe the login form in web/login.js\n</task>" in steer["text"]
        with pytest.raises(ValueError, match="Stop the current turn"):
            bridge.send_message({"id": sid, "text": "/stats"})
        # For the message field: the text alone.
        bridge.request(json.dumps({"id": "e", "method": "command_expand", "args": {"id": sid, "text": "/note the cache"}}))
        assert responses[-1]["result"] == {"name": "note", "text": "Note about the cache:\n-"}
        bridge.request(json.dumps({"id": "e2", "method": "command_expand", "args": {"id": sid, "text": "/nope"}}))
        assert "No such command" in responses[-1]["error"]
        with pytest.raises(ValueError, match="of the app itself"):
            bridge.settings.save({"custom_commands": [{"name": "plan", "text": "x"}]})
    finally:
        bridge.close()


# -- The page ----------------------------------------------------------------------------------

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from test_frontend import page, preload  # noqa: F401,E402 (fixture)
from test_interface_additions import setting  # noqa: E402


def sends(page):  # noqa: F811
    return page.evaluate("window.__fixture.calls.filter((row) => row.method === 'send').map((row) => row.args)")


def test_a_command_is_made_in_settings_and_kept_with_save(page):  # noqa: F811
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="commands"]').click()
    expect(page.locator('#settings-main .prompt-card')).to_have_count(0)
    page.locator('[data-action="command-new"]').click()
    page.locator('[data-action="command-done"]').click()
    expect(page.locator('#command-name-error')).not_to_be_empty()  # a name first
    page.locator('#command-name').fill('/Review')
    page.locator('#command-text').fill('Review {{1}} for bugs.')
    page.locator('#command-description').fill('Review a file')
    page.locator('#command-action').select_option('subagent')
    page.locator('[data-action="command-done"]').click()
    card = page.locator('#settings-main .prompt-card[data-command="review"]')
    expect(card).to_contain_text('/review')
    expect(card).to_contain_text('Review a file')
    # A second one with the same name is refused; edited, the first keeps its place.
    page.locator('[data-action="command-new"]').click()
    page.locator('#command-name').fill('review')
    page.locator('#command-text').fill('x')
    page.locator('[data-action="command-done"]').click()
    expect(page.locator('#command-name-error')).not_to_be_empty()
    page.locator('[data-action="command-cancel"]').click()
    card.locator('[data-action="command-edit"]').click()
    page.locator('#command-action').select_option('send')
    page.locator('[data-action="save-settings"]').click()  # Save keeps an editor that is still open
    saved = page.evaluate("window.__fixture.calls.filter((row) => row.method === 'save_settings').pop().args")
    assert saved["custom_commands"] == [{"name": "review", "description": "Review a file", "text": "Review {{1}} for bugs.",
                                         "action": "send"}]


def test_own_commands_are_offered_and_do_what_they_were_made_for(page):  # noqa: F811
    setting(page, custom_commands=[
        {"name": "review", "description": "Review a file", "text": "Review {{1}}", "action": "send"},
        {"name": "note", "description": "", "text": "Note about {{args}}:", "action": "insert"},
        {"name": "side", "description": "In a chat of its own", "text": "Look into {{args}}", "action": "chat"}])
    page.locator('[data-action="session"][data-id="fixture-session"]').click()
    expect(page.locator('#session-topline')).to_be_visible()  # loaded: what is sent next is for this chat
    prompt = page.locator('#prompt')
    prompt.fill('/re')
    row = page.locator('#command-picker [data-action="command-select"]', has_text='/review')
    expect(row.locator('.command-skill')).to_be_visible()  # marked as the user's own
    expect(row).to_contain_text('Review a file')
    row.click()
    assert prompt.input_value() == '/review '
    # Sent like a message, in the open chat: the app fills the text in.
    prompt.fill('/review src/cart.py')
    prompt.press('Enter')
    page.wait_for_function("window.__fixture.calls.some((row) => row.method === 'send')")
    assert sends(page)[-1]["id"] == "fixture-session" and sends(page)[-1]["text"] == "/review src/cart.py"
    # The field takes the next command once the message is in the chat (while it is still being
    # sent, Enter does nothing, and the field is emptied when the sending ends).
    expect(page.locator('#messages')).to_contain_text('/review src/cart.py')
    # One that fills the field: nothing is sent, the text waits to be finished.
    count = len(sends(page))
    prompt.fill('/note the cache')
    prompt.press('Enter')
    expect(prompt).to_have_value('Note about the cache:')
    assert len(sends(page)) == count
    # One that starts a chat of its own: sent without the open chat's id.
    prompt.fill('/side the flaky test')
    prompt.press('Enter')
    page.wait_for_function(f"window.__fixture.calls.filter((row) => row.method === 'send').length > {count}")
    assert "id" not in sends(page)[-1] or sends(page)[-1]["id"] is None
    assert sends(page)[-1]["text"] == "/side the flaky test"


def test_a_message_the_app_sends_by_itself_keeps_the_chats_own_mode_and_model(tmp_path, monkeypatch):
    # A background command's end, a retry or a goal's next step sends a message with no mode: it
    # once took the app-wide mode (here full access) over the stricter one the user chose for the chat.
    from sim_gui.engine.process import AgentProcess
    monkeypatch.setattr(AgentProcess, "start", lambda self: None)
    app, bridge, session = bridge_with_chat(tmp_path, {"permission_mode": "bypassPermissions", "model": "global-model"})
    session["options"] = {"permission_mode": "default", "model": "chat-model"}
    try:
        bridge.send_message({"id": session["id"], "text": "the build finished"})
        assert session["options"]["permission_mode"] == "default" and session["options"]["model"] == "chat-model"
        # The user's own message names its mode, and that one counts.
        bridge.processes[session["id"]].stopping = True
        session["status"] = "idle"
        bridge.send_message({"id": session["id"], "text": "go on", "permission_mode": "plan"})
        assert session["options"]["permission_mode"] == "plan"
    finally:
        bridge.close()
