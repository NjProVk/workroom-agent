"""A model request that waits to be repeated is one line in the answer, rewritten at each try, in
the reader's language with its numbers; the browser says why it has no window."""
from __future__ import annotations

import asyncio

from sim_gui.engine.turn_support import retry_notice
from sim_gui.services import export
from sim_gui.services.store import apply_event


def chat():
    session = {"messages": []}
    apply_event(session, {"type": "content", "payload": "Starting"})
    return session


def test_each_try_rewrites_the_one_line():
    session = chat()
    for attempt, wait in ((1, 5), (2, 10)):
        info = {"reason": "rate_limit", "wait": wait, "attempt": attempt, "attempts": 4, "detail": "429 · Provider returned error"}
        apply_event(session, {"type": "notice", "payload": retry_notice(info)})
    blocks = session["messages"][-1]["blocks"]
    assert [block["type"] for block in blocks] == ["content", "notice"]
    assert blocks[-1]["key"] == "modelRetryLimit" and blocks[-1]["params"] == {"wait": 10, "attempt": 2, "attempts": 4}
    apply_event(session, {"type": "notice", "payload": retry_notice({"reason": "rate_limit", "gave_up": True, "attempt": 4})})
    assert len(blocks) == 2 and blocks[-1]["key"] == "modelRetryGaveUp" and blocks[-1]["params"] == {"attempts": 4}
    # A later wait, after the model wrote more, is a line of its own.
    apply_event(session, {"type": "content", "payload": "\n\nMore"})
    apply_event(session, {"type": "notice", "payload": retry_notice({"reason": "busy", "wait": 5, "attempt": 1, "attempts": 4})})
    assert [block["type"] for block in session["messages"][-1]["blocks"]][-2:] == ["content", "notice"]
    # Other notices are never replaced.
    apply_event(session, {"type": "notice", "payload": {"key": "hookFailed", "detail": "a"}})
    apply_event(session, {"type": "notice", "payload": {"key": "hookFailed", "detail": "b"}})
    assert [block.get("detail") for block in session["messages"][-1]["blocks"][-2:]] == ["a", "b"]


def test_a_daily_limit_says_until_when():
    notice = retry_notice({"reason": "rate_limit", "long": True, "until": "03:00", "detail": "429"})
    assert notice["key"] == "modelRetryLong" and notice["params"] == {"until": "03:00"}
    assert retry_notice({"reason": "unreachable", "wait": 2, "attempt": 1, "attempts": 3})["key"] == "modelRetryOffline"


def test_the_page_gets_the_rewritten_line_whole():
    from sim_gui.bridge import Bridge
    session = chat()
    apply_event(session, {"type": "notice", "payload": retry_notice({"reason": "rate_limit", "wait": 5, "attempt": 1, "attempts": 4, "detail": "429"})})
    message = session["messages"][-1]
    previous = {"id": message.get("id"), "count": len(message["blocks"]), "watch": set(),
                "blocks": {index: dict(block) for index, block in enumerate(message["blocks"])}}
    apply_event(session, {"type": "notice", "payload": retry_notice({"reason": "rate_limit", "wait": 10, "attempt": 2, "attempts": 4, "detail": "429"})})
    delta, _ = Bridge.tail_delta(session, previous)
    # The same text with other numbers: not an "append" of nothing, the block itself.
    assert delta["blocks"] == [(1, message["blocks"][1])] and delta["blocks"][0][1]["params"]["attempt"] == 2


def test_exports_put_the_numbers_into_the_words():
    labels = export.labels_from(lambda key: {"modelRetryLimit": "Limit: again in {wait} s, try {attempt} of {attempts}"}.get(key, key))
    session = chat()
    apply_event(session, {"type": "notice", "payload": retry_notice({"reason": "rate_limit", "wait": 5, "attempt": 1, "attempts": 4, "detail": "429"})})
    session.update(title="t", project="p")
    assert "Limit: again in 5 s, try 1 of 4 — 429" in export.to_markdown(session, labels)


def test_the_browser_says_it_has_no_window_of_its_own():
    from sim_gui.engine.browser_server import embedded_session

    class Original:
        def __init__(self):
            self.settings = {}

        async def initialize(self, proxy_string="", headless=False, *rest, **kwargs):
            return {"status": "success", "headless": headless}

    async def run():
        registry = {}
        session = embedded_session(Original, registry)()
        assert registry["session"] is session and session.settings["headless"] is True
        asked_window = await session.initialize("", False, 15)
        asked_nothing = await session.initialize(headless=True)
        return asked_window, asked_nothing

    asked_window, asked_nothing = asyncio.run(run())
    assert asked_window["headless"] is True and "Browser panel" in asked_window["window"]
    assert "window" not in asked_nothing


def test_a_chat_keeps_its_openrouter_session_across_engine_starts(tmp_path):
    from sim_gui.engine.turn_support import chat_session_id
    first = chat_session_id(tmp_path)
    assert first == chat_session_id(tmp_path) and len(first) == len("agent-sim-") + 32
    other = tmp_path / "another chat"
    other.mkdir()
    assert chat_session_id(other) != first
    (tmp_path / "openrouter-session.txt").write_text("something else", encoding="utf-8")
    replaced = chat_session_id(tmp_path)
    assert replaced != first and replaced == chat_session_id(tmp_path)


def test_the_cache_marks_switch_rides_on_each_message(tmp_path, monkeypatch):
    import pytest
    from sim_gui.engine.process import AgentProcess
    from test_qt_bridge import bridge_with_chat
    monkeypatch.setattr(AgentProcess, "start", lambda self: None)
    app, bridge, session = bridge_with_chat(tmp_path)
    sid = session["id"]
    try:
        assert bridge.settings.values["prompt_cache_marks"] is False  # off as it comes
        bridge.send_message({"id": sid, "text": "Hello"})
        assert bridge.processes[sid].outbox[-1]["cache_marks"] is False
        session["status"] = "idle"
        bridge.settings.save({"prompt_cache_marks": True})
        bridge.send_message({"id": sid, "text": "Again"})
        assert bridge.processes[sid].outbox[-1]["cache_marks"] is True
        with pytest.raises(ValueError):
            bridge.settings.save({"prompt_cache_marks": "yes"})
    finally:
        bridge.close()
