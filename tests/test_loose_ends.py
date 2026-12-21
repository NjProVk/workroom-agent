"""Smaller things around a chat: a task that asked when the app closed, a late price, which calls failed,
the plan's own text, an answer nobody hears, the end that is followed again, times in the reader's language."""
from __future__ import annotations

import json
import time

import pytest

from fake_server import Api, text_plan, tool_plan
from sim_gui.engine.process import AgentProcess
from sim_gui.services.settings import DEFAULT_ENGINE
from sim_gui.services.store import apply_event
from test_model_answers import OPTIONS, Worker, refusal, said, steps
from test_nothing_lost import answer, asked, chat, rpc  # noqa: F401 (fixture)
from test_qt_bridge import FakeProcess, bridge_with_chat

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from test_chat_times_and_scroll import TOP, grow, running_chat  # noqa: E402
from test_frontend import AT_END, page, preload  # noqa: F401,E402 (fixture)

ENGINE = pytest.mark.skipif(not DEFAULT_ENGINE.exists(), reason="The engine (agent_sim/) is missing")


def test_a_task_that_asked_when_the_app_closed_asks_no_more(tmp_path):
    from sim_gui.bridge import Bridge
    from sim_gui.services.settings import Settings
    app, bridge, session = bridge_with_chat(tmp_path, {"task_queue": True})
    rpc_args = json.dumps({"id": "a", "method": "queue", "args": {"action": "add", "text": "a task", "project": str(tmp_path)}})
    bridge.request(rpc_args)
    bridge.queue.tasks[0].update(status="asking", chat=session["id"], note={"key": "queueNoteAsk", "detail": "Run?"})
    bridge.queue.save()
    bridge.close()
    again = Bridge(Settings(tmp_path / "data"))
    try:
        assert again.queue.tasks[0]["status"] == "stopped" and again.queue.tasks[0]["note"]["key"] == "queueNoteClosed"
    finally:
        again.close()


def test_a_price_that_comes_late_reaches_the_page_under_a_newer_message(chat):  # noqa: F811
    bridge, session, _ = chat
    bridge.incremental = True
    rpc(bridge, "get_session", id=session["id"])
    session["messages"].append(asked("m2", "and now?"))
    bridge.publish_dirty()
    rpc(bridge, "get_session", id=session["id"])
    bridge.told.clear()
    for event in ({"type": "extra_cost", "payload": {"usd": .5}}, {"type": "extra_tokens", "payload": {"who": "helpers", "calls": 1, "fresh": 9}}):
        bridge.told.clear()
        bridge.receive(session["id"], event)
        bridge.publish_dirty()
        shown = [row["payload"] for row in bridge.told if row["type"] == "session"]
        assert shown and next(row for row in shown[-1]["messages"] if row["id"] == "a1")["usage"]


def test_an_answer_with_no_engine_to_hear_it_says_so(chat):  # noqa: F811
    bridge, session, _ = chat
    session.update(status="waiting", question={"id": "q1", "kind": "text", "message": "Which?"})
    assert rpc(bridge, "answer", id=session["id"], question_id="q1", value="this")[1]
    bridge.processes[session["id"]] = FakeProcess()
    assert rpc(bridge, "answer", id=session["id"], question_id="q1", value="this") == (True, None)


@pytest.mark.parametrize("result,failed,state", [
    ({"content": "Errors: 0, warnings: 2"}, None, "done"), ({"content": "Error log is empty"}, None, "done"),
    ({"content": "Error: path not found: a.txt"}, None, "error"), ({"content": "Error reading image: broken"}, None, "error"),
    ({"content": "Tool call denied by the user"}, None, "error"), ({"content": "Ошибка: нет файла"}, None, "error"),
    ({"content": "Error: 3 lines found in app.log"}, False, "done"), ({"content": "Tool 'x' failed with an error"}, True, "error"),
])
def test_a_call_failed_when_it_says_so_not_when_its_text_begins_so(result, failed, state):
    session = {"messages": [], "stats": {}}
    apply_event(session, {"type": "tool_call", "payload": {"name": "t", "args": {}, "call_id": "c"}})
    apply_event(session, {"type": "tool_result", "payload": {"name": "t", "call_id": "c", **result, **({} if failed is None else {"failed": failed})}})
    assert session["messages"][0]["blocks"][0]["state"] == state


@ENGINE
def test_the_engine_says_which_calls_failed_and_keeps_tools_words_out_of_the_plan(tmp_path):
    api = Api()
    worker = Worker(tmp_path, api, mode="agent", permission="bypassPermissions", extra_options={**OPTIONS, "planning_enabled": True, "plan_read": True})
    (worker.project / "notes.txt").write_text("SECRET-OF-THE-FILE\n", encoding="utf-8")
    try:
        api.server.script = steps(tool_plan([("p1", "read_file", {"path": "notes.txt"})]), text_plan("1. Look at the notes\n2. Write them"),
                                  tool_plan([("c1", "read_file", {"path": {"not": "a path"}})]), text_plan("Done."))
        worker.send(type="send", text="Sum up the notes", planning=True)
        events = worker.rest()
        plan = next(event["payload"]["content"] for event in events if event["type"] == "tool_result" and event["payload"]["name"] == "planning")
        assert plan == "1. Look at the notes\n2. Write them"
        assert next(event["payload"] for event in events if event["type"] == "tool_result" and event["payload"].get("call_id") == "c1").get("failed") is True, [event for event in events if event["type"] == "tool_result"][-1]
        execution = json.dumps(api.requests[2]["messages"][-1], ensure_ascii=False)
        assert "Look at the notes" in execution and "SECRET-OF-THE-FILE" not in execution
    finally:
        worker.close()
        api.close()


@ENGINE
@pytest.mark.parametrize("bad", [refusal(500, "broken"), refusal(400, "no"), text_plan("")])
def test_a_chat_is_compacted_even_when_the_model_writes_no_summary(tmp_path, bad):
    api = Api()
    worker = Worker(tmp_path, api, mode="agent", permission="bypassPermissions", extra_options=OPTIONS)
    if bad.get("status") == 500:
        bad["headers"]["Retry-After"] = "1"
    try:
        for number in range(4):
            worker.turn(f"The word of turn {number} is ZEBRA{number}. " + "filler words " * 300)
        api.server.script = lambda request, number: bad if any("handoff summar" in str(row.get("content")) for row in request["messages"]) else text_plan("Noted.")
        worker.send(type="command", text="/compact")
        worker.rest(timeout=120)
        api.requests.clear()
        assert said(worker.turn("Which words?")) == "Noted."
        asked_again = json.dumps(api.requests[-1]["messages"], ensure_ascii=False)
        assert "ZEBRA0" in asked_again and len(asked_again) < 30000
    finally:
        worker.close()
        api.close()


def test_a_list_that_got_shorter_down_to_its_end_is_followed_again(page):  # noqa: F811
    running_chat(page)
    page.mouse.move(700, 300)
    page.mouse.wheel(0, -200)
    page.wait_for_timeout(400)
    assert not page.evaluate(AT_END)
    page.evaluate("() => { const s = window.__fixture.session; s.messages.at(-1).blocks.splice(1); s.messages.at(-1).blocks[0].text = 'Text. '.repeat(900); window.__fixture.emit(); }")
    page.wait_for_function(AT_END)
    grow(page)
    page.wait_for_function(AT_END)


def test_times_are_in_the_readers_language(page, tmp_path):  # noqa: F811
    moment = 1766318400  # 21 December 2025
    page.evaluate("""(moment) => { window.__fixture.webhooks = { enabled: true, host: '127.0.0.1', port: 8787, public_url: '', running: true, error: '',
      base_url: 'http://127.0.0.1:8787', schemes: [], hooks: [{ id: 'h1', name: 'CI', enabled: true, url: 'x', project: 'F:/work', running: [],
        last: { status: 'done', finished: moment, chat: '' } }] }; }""", moment)
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="webhooks"]').click()
    shown = page.evaluate("(moment) => new Date(moment * 1000).toLocaleString('ru')", moment)
    expect(page.locator("#settings-main")).to_contain_text(shown)


def test_a_scheduled_chat_has_a_date_anyone_reads_the_same(tmp_path, monkeypatch):
    monkeypatch.setattr(AgentProcess, "start", lambda self: None)
    app, bridge, _ = bridge_with_chat(tmp_path)
    try:
        sid = bridge.schedule_chat({"name": "Backup", "prompt": "do it", "folder": str(tmp_path)})
        assert bridge.sessions[sid]["title"].startswith("Backup · " + time.strftime("%Y-%m-%d"))
    finally:
        bridge.close()


@pytest.mark.parametrize("width", [640])
def test_the_send_button_is_in_a_narrow_window(page, width):  # noqa: F811
    page.set_viewport_size({"width": width, "height": 700})
    page.wait_for_timeout(200)
    box = page.locator("#send-button").bounding_box()
    assert box["x"] >= 0 and box["x"] + box["width"] <= width
