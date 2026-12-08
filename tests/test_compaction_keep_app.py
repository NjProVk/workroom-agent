"""What the app asks every compaction to keep: the messages the user pinned in the chat, their
standing instructions from Settings, and the replaced messages in a file. It goes to the engine
with each message, and at once when a message is pinned while the agent works."""
from __future__ import annotations

import re

import pytest

from sim_gui.services.settings import DEFAULT_ENGINE
from test_qt_bridge import FakeProcess, bridge_with_chat

ENGINE = pytest.mark.skipif(not DEFAULT_ENGINE.exists(), reason="The engine (agent_sim/) is missing")
ANSWER = {"id": "a1", "role": "assistant", "complete": True,
          "blocks": [{"type": "content", "text": "The port is 8443."}, {"type": "tool", "name": "read_file", "args": {}},
                     {"type": "content", "text": "Not 443."}]}


@ENGINE
def test_pinned_messages_and_the_instructions_ride_on_each_message(tmp_path, monkeypatch):
    from sim_gui.engine.process import AgentProcess
    monkeypatch.setattr(AgentProcess, "start", lambda self: None)
    app, bridge, session = bridge_with_chat(tmp_path, {"compact_instructions": "  Keep every command that was run.  "})
    sid = session["id"]
    session["messages"].append(dict(ANSWER))
    try:
        assert bridge.settings.values["compact_instructions"] == "Keep every command that was run."
        assert bridge.settings.values["compact_archive"] is True
        assert bridge.set_pin({"id": sid, "message_id": "m1", "value": True}) is True
        assert bridge.set_pin({"id": sid, "message_id": "a1", "value": True}) is True
        assert session["messages"][0]["pinned"] and session["messages"][1]["pinned"]
        bridge.send_message({"id": sid, "text": "go on"})
        keep = bridge.processes[sid].outbox[-1]["keep"]
        # An answer is pinned as its text: what it wrote between its tool calls, not the calls.
        assert keep == {"instructions": "Keep every command that was run.", "archive": True,
                        "pinned": [{"role": "user", "text": "fix the parser"},
                                   {"role": "assistant", "text": "The port is 8443.\n\nNot 443."}]}
        # Unpinned and switched off: the next message says so.
        session["status"] = "idle"
        assert bridge.set_pin({"id": sid, "message_id": "m1", "value": False}) is False
        bridge.settings.save({"compact_archive": False, "compact_instructions": ""})
        bridge.send_message({"id": sid, "text": "/compact keep the port numbers"})
        sent = bridge.processes[sid].outbox[-1]
        assert sent["type"] == "command" and sent["text"] == "/compact keep the port numbers"
        assert sent["keep"] == {"instructions": "", "archive": False,
                                "pinned": [{"role": "assistant", "text": "The port is 8443.\n\nNot 443."}]}
        with pytest.raises(ValueError):
            bridge.set_pin({"id": sid, "message_id": "gone", "value": True})
        with pytest.raises(ValueError):
            bridge.settings.save({"compact_instructions": "x" * 4001})
    finally:
        bridge.close()


@ENGINE
def test_a_working_engine_learns_of_a_pin_at_once_and_a_chat_holds_thirty(tmp_path):
    app, bridge, session = bridge_with_chat(tmp_path)
    sid, process = session["id"], FakeProcess()
    bridge.processes[sid] = process
    try:
        session["status"] = "running"
        bridge.set_pin({"id": sid, "message_id": "m1", "value": True})
        assert process.written[-1] == {"type": "keep", "keep": {"instructions": "", "archive": True,
                                                                "pinned": [{"role": "user", "text": "fix the parser"}]}}
        session["messages"] += [{"id": f"u{number}", "role": "user", "text": f"note {number}", "attachments": [], "images": []}
                                for number in range(30)]
        for number in range(29):
            bridge.set_pin({"id": sid, "message_id": f"u{number}", "value": True})
        with pytest.raises(ValueError, match="At most 30"):
            bridge.set_pin({"id": sid, "message_id": "u29", "value": True})
        assert len(process.written[-1]["keep"]["pinned"]) == 30
    finally:
        bridge.close()


def test_the_worker_hands_what_to_keep_to_the_engine():
    from agent_sim.core.summarize import KEEP
    from sim_gui.engine.worker import Worker
    before = dict(KEEP)
    try:
        Worker.compaction_keep({"instructions": "Keep the ports.", "archive": True,
                                "pinned": [{"role": "user", "text": "Never push to main."}, "junk", {"role": "user", "text": " "}]})
        assert KEEP == {"instructions": "Keep the ports.", "archive": True, "pinned": [{"role": "user", "text": "Never push to main."}]}
        Worker.compaction_keep(None)  # a message from an older app: nothing changes
        assert KEEP["instructions"] == "Keep the ports."
    finally:
        KEEP.clear()
        KEEP.update(before)


def test_the_compaction_step_says_what_was_kept():
    from sim_gui.engine.compaction import CompactionView
    events = []

    class Stub:
        summary_writer = None

        def event(self, kind, payload):
            events.append((kind, payload))

        def compacted(self, after):
            pass
    view = CompactionView(Stub(), lambda *_values: None)
    view.started({"trigger": "manual", "before_tokens": 9000, "context_tokens": 32000})
    view.finished({"before_tokens": 9000, "after_tokens": 2000, "method": "model", "pinned": 2,
                   "archive": "C:/chat/core/compacted/20261207-101500-001.md", "summary": "## Task and intent\nFix it."})
    text = events[-1][1]["content"]
    assert "2 pinned messages kept word for word" in text
    assert "replaced messages saved to C:/chat/core/compacted/20261207-101500-001.md" in text


# -- The page ----------------------------------------------------------------------------------

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from test_frontend import page, preload  # noqa: F401,E402 (fixture)


def test_a_message_is_pinned_from_its_buttons_and_from_the_menu(page):  # noqa: F811
    page.locator('[data-action="session"][data-id="fixture-session"]').click()
    answer = page.locator('.message.assistant').first
    answer.hover()
    answer.locator('.message-actions [data-action="message-pin"]').click()
    expect(answer).to_have_class(re.compile(r"\bpinned\b"))
    expect(answer.locator('.message-actions [data-action="message-pin"]')).to_have_class(re.compile(r"\bon\b"))
    assert page.evaluate("window.__fixture.calls.filter((row) => row.method === 'pin_message').length") == 1
    # The menu of the message offers the way back.
    answer.click(button="right")
    page.locator('#popover [data-action="message-pin"]').click()
    expect(answer).not_to_have_class(re.compile(r"\bpinned\b"))
    calls = page.evaluate("window.__fixture.calls.filter((row) => row.method === 'pin_message').map((row) => row.args.value)")
    assert calls == [True, False]


def test_the_command_takes_words_and_settings_hold_the_standing_ones(page):  # noqa: F811
    page.locator('[data-action="session"][data-id="fixture-session"]').click()
    page.locator('#prompt').fill('/comp')
    row = page.locator('#command-picker [data-action="command-select"]').first
    expect(row.locator('span')).to_have_text('/compact')
    row.click()
    # A space after it: what to keep and what to shorten is typed right there.
    assert page.locator('#prompt').input_value() == '/compact '
    page.locator('#prompt').fill('')
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="agent"]').click()
    words = page.locator('#setting-compact_instructions')
    expect(words).to_have_value('')
    expect(page.locator('#toggle-compact_archive')).to_be_checked()
    words.fill('Keep every command that was run, word for word.')
    page.locator('#toggle-compact_archive').uncheck()
    page.locator('[data-action="save-settings"]').click()
    saved = page.evaluate("window.__fixture.calls.filter((row) => row.method === 'save_settings').pop().args")
    assert saved["compact_instructions"] == 'Keep every command that was run, word for word.' and saved["compact_archive"] is False
