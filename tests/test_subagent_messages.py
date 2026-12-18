"""Writing to a subagent while it works (Settings -> Subagents, on as it comes): the message waits for the
subagent's step to end, joins its own conversation at the end (nothing before it rewritten), can be
taken back until then, and is never lost when the subagent finishes first. The app's bridge, the
real engine behind a scripted model server, a model without tools, and the page."""
from __future__ import annotations

import asyncio
import json
import os

import pytest

from sim_gui.services.settings import DEFAULT_ENGINE
from test_qt_bridge import FakeProcess, bridge_with_chat
from test_worker_integration import Client, api  # noqa: F401 (fixture: a scripted model server)

ENGINE = pytest.mark.skipif(not DEFAULT_ENGINE.exists(), reason="The engine (agent_sim/) is missing")
TEXT = "Look at b.py as well"
# A tool call long enough to write to the subagent while it runs.
SLOW = "Start-Sleep -Milliseconds 2500; Write-Output 'slept'" if os.name == "nt" else "sleep 2.5; echo slept"


# -- The bridge --------------------------------------------------------------------------------------
def chat_with_subagent(tmp_path):
    app, bridge, session = bridge_with_chat(tmp_path)  # the settings as they come
    process = FakeProcess()
    bridge.processes[session["id"]] = process
    session["status"] = "running"
    session["subagents"] = {"w1": {"id": "w1", "name": "Worker", "status": "running", "stats": {}, "messages": [
        {"id": "a1", "role": "assistant", "complete": False, "blocks": [{"type": "content", "text": "Reading a.py."}]}]}}
    responses = []
    bridge.response.connect(lambda raw: responses.append(json.loads(raw)))

    def call(method, **args):
        bridge.request(json.dumps({"id": method, "method": method, "args": {"id": session["id"], "subagent_id": "w1", **args}}))
        return responses[-1] if responses and responses[-1]["id"] == method else None
    return bridge, session, process, call, responses


def roles(session):
    return [(row["role"], bool(row.get("pending")), bool(row.get("left"))) for row in session["subagents"]["w1"]["messages"]]


@ENGINE
def test_writing_to_subagents_is_on_as_it_comes_and_its_switch_turns_it_off(tmp_path):
    from sim_gui.services.settings import DEFAULTS, Settings, profile_values
    assert DEFAULTS["subagents_messages"] is True
    # Settings saved before the switch existed do not hold it: it is on for them too.
    earlier = tmp_path / "earlier"
    earlier.mkdir()
    (earlier / "settings.json").write_text(json.dumps({"theme": "dark", "subagents_enabled": True}), encoding="utf-8")
    assert Settings(earlier).values["subagents_messages"] is True
    # A profile keeps it with the other settings of subagents: a model that takes a message in the
    # middle of its report badly has it off, another has it on.
    assert profile_values(Settings(earlier).values)["subagents_messages"] is True
    bridge, session, process, call, _ = chat_with_subagent(tmp_path)
    try:
        assert bridge.settings.values["subagents_messages"] is True
        assert call("subagent_send", text=TEXT)["result"] == {"ok": True}
        written = list(process.written)
        # Switched off (Settings -> Subagents): nothing is taken for a subagent, and the error says where the switch is.
        bridge.settings.save({"subagents_messages": False})
        assert "Settings -> Subagents" in call("subagent_send", text="One more")["error"]
        assert process.written == written and len(written) == 1 and sum(role == "steering" for role, _, _ in roles(session)) == 1
        with pytest.raises(ValueError):
            bridge.settings.save({"subagents_messages": "yes"})
        # On again, it works at once: no new engine is needed for it.
        bridge.settings.save({"subagents_messages": True})
        assert call("subagent_send", text="One more")["result"] == {"ok": True}
    finally:
        bridge.close()


@ENGINE
def test_a_message_to_a_subagent_waits_then_stands_where_it_was_read(tmp_path):
    bridge, session, process, call, _ = chat_with_subagent(tmp_path)
    sid, messages = session["id"], session["subagents"]["w1"]["messages"]
    try:
        assert call("subagent_send", text="  " + TEXT + "  ")["result"] == {"ok": True}
        waiting = next(row for row in messages if row["role"] == "steering")
        assert process.written == [{"type": "subagent_inject", "id": "w1", "text": TEXT, "message": waiting["id"]}]
        # It waits above the answer being written, which stays last: the stream goes on joining it.
        assert roles(session) == [("steering", True, False), ("assistant", False, False)]
        bridge.receive(sid, {"type": "subagent_event", "payload": {"id": "w1", "event": {"type": "content", "payload": " Done with a.py."}}})
        assert messages[-1]["blocks"][0]["text"] == "Reading a.py. Done with a.py."
        # Read by the subagent: its answer so far ends there, and what it writes next comes under the message.
        bridge.receive(sid, {"type": "subagent_steering", "payload": {"id": "w1", "kind": "delivered", "ids": [waiting["id"]]}})
        assert roles(session) == [("assistant", False, False), ("steering", False, False)] and messages[0]["complete"] is True
        for kind, payload in (("tool_call", {"name": "user_steering", "args": {"source": "user"}, "call_id": "s1"}),
                              ("tool_result", {"name": "user_steering", "call_id": "s1", "content": "…" + TEXT}),
                              ("content", "Now b.py.")):
            bridge.receive(sid, {"type": "subagent_event", "payload": {"id": "w1", "event": {"type": kind, "payload": payload}}})
        assert [row["role"] for row in messages] == ["assistant", "steering", "assistant"]
        assert [block["type"] for block in messages[-1]["blocks"]] == ["tool", "content"]
        assert call("subagent_take", message_id=waiting["id"])["result"] == {"ok": False}  # too late: it was read
        # An empty message, an unknown subagent.
        assert "empty" in call("subagent_send", text="   ")["error"]
        assert call("subagent_send", subagent_id="nobody", text=TEXT)["result"] == {"ok": False}
    finally:
        bridge.close()


@ENGINE
def test_a_message_is_taken_back_only_while_the_subagent_has_not_read_it(tmp_path):
    bridge, session, process, call, responses = chat_with_subagent(tmp_path)
    sid, messages = session["id"], session["subagents"]["w1"]["messages"]
    try:
        call("subagent_send", text=TEXT)
        first = next(row for row in messages if row["role"] == "steering")
        assert call("subagent_take", message_id=first["id"]) is None  # the engine is asked first
        assert process.written[-1] == {"type": "subagent_inject_cancel", "id": "w1", "message": first["id"]}
        bridge.receive(sid, {"type": "subagent_steering", "payload": {"id": "w1", "kind": "taken", "ids": [first["id"]], "ok": True}})
        assert responses[-1]["result"] == {"ok": True, "text": TEXT} and roles(session) == [("assistant", False, False)]
        # The engine says it is too late: the message stays where it is.
        call("subagent_send", text="Second thought")
        second = next(row for row in messages if row["role"] == "steering")
        call("subagent_take", message_id=second["id"])
        bridge.receive(sid, {"type": "subagent_steering", "payload": {"id": "w1", "kind": "taken", "ids": [second["id"]], "ok": False}})
        assert responses[-1]["result"] == {"ok": False} and second in messages
    finally:
        bridge.close()


@ENGINE
def test_a_message_the_subagent_never_read_is_marked_and_comes_back_on_request(tmp_path):
    bridge, session, process, call, _ = chat_with_subagent(tmp_path)
    sid, agent = session["id"], session["subagents"]["w1"]
    try:
        call("subagent_send", text=TEXT)
        waiting = next(row for row in agent["messages"] if row["role"] == "steering")
        bridge.receive(sid, {"type": "subagent_status", "payload": {"id": "w1", "name": "Worker", "status": "completed"}})
        bridge.receive(sid, {"type": "subagent_steering", "payload": {"id": "w1", "kind": "left", "ids": [waiting["id"]]}})
        # Not lost: it stands under the finished answer, marked as not delivered.
        assert roles(session) == [("assistant", False, False), ("steering", False, True)]
        # A finished subagent takes no new message, and nothing is written to the engine for it.
        written = list(process.written)
        assert call("subagent_send", text="Anyone there?")["result"] == {"ok": False}
        # The one left behind comes back with no engine to ask.
        assert call("subagent_take", message_id=waiting["id"])["result"] == {"ok": True, "text": TEXT}
        assert process.written == written and roles(session) == [("assistant", False, False)]
    finally:
        bridge.close()


@ENGINE
def test_messages_waiting_when_the_engine_goes_are_marked_as_not_delivered(tmp_path):
    bridge, session, process, call, _ = chat_with_subagent(tmp_path)
    try:
        call("subagent_send", text=TEXT)
        bridge.receive(session["id"], {"type": "worker_exit", "payload": {}})
        assert session["subagents"]["w1"]["status"] == "interrupted"
        assert ("steering", False, True) in roles(session) and not any(pending for _, pending, _ in roles(session))
    finally:
        bridge.close()


# -- The real engine -----------------------------------------------------------------------------------
# The subagent may ask (full access says yes for it): these tests are about messages, not approvals.
SUBAGENTS = {"subagents_enabled": True, "subagents_can_ask": True}


def delegating(api, background=False):  # noqa: F811
    """The main agent delegates one task; the subagent runs a slow command, then reports."""
    api.subagent_scenario, api.child_rounds = True, 2
    api.child_tool = ("run_command", {"cmd_command": SLOW})

    def main(messages):
        if not any(message.get("role") == "tool" for message in messages):
            return "delegate_task", {"task": "Inspect input.txt and report", "name": "Live worker", "agent": "general-purpose",
                                     "background": background}
        return None
    api.main_script = main


def subagent_running(client, name="run_command"):
    """The id of the subagent, once it has begun the tool call named."""
    while True:
        row = client.until({"subagent_event", "question"}, timeout=90)
        if row["type"] == "question":
            client.send(type="answer", id=row["payload"]["id"], value="y")
            continue
        payload = row["payload"]
        if payload["event"]["type"] == "tool_call" and payload["event"]["payload"].get("name") == name:
            return payload["id"]


def steering(client):
    """What the engine next tells about a message to a subagent."""
    return client.until("subagent_steering", timeout=60)["payload"]


def of_subagent(api):  # noqa: F811
    return [request for request in api.requests
            if any("You have a separate conversation" in str(message.get("content")) for message in request["messages"])]


@ENGINE
@pytest.mark.parametrize("background", [False, True])
def test_a_working_subagent_reads_the_users_message_after_its_tool_call(tmp_path, api, background):  # noqa: F811
    delegating(api, background)
    client = Client(tmp_path, api, mode="agent", permission="bypassPermissions", extra_options=SUBAGENTS)
    try:
        client.send(type="send", text="Delegate a task", planning=False)
        child = subagent_running(client)
        client.send(type="subagent_inject", id=child, text=TEXT, message="m1")
        assert steering(client) == {"id": child, "kind": "delivered", "ids": ["m1"]}
        if not any(event["type"] == "turn_finished" for event in client.seen):
            client.until("turn_finished", timeout=90)
        while not any(event["type"] == "subagent_status" and event["payload"].get("status") == "completed" for event in client.seen):
            client.until("subagent_status", timeout=60)
        first, second = of_subagent(api)[:2]
        # The request after the message: the one before it word for word, the step it ended with,
        # and the message as a tool result at the very end. A server's cache of the first still holds.
        assert second["messages"][:len(first["messages"])] == first["messages"] and second["tools"] == first["tools"]
        added = second["messages"][len(first["messages"]):]
        assert [row["role"] for row in added] == ["assistant", "tool", "assistant", "tool"]
        assert added[0]["tool_calls"][0]["function"]["name"] == "run_command" and "slept" in str(added[1]["content"])
        assert added[2]["tool_calls"][0]["function"]["name"] == "user_steering"
        assert TEXT in str(added[3]["content"]) and "from the human user" in str(added[3]["content"])
        # In its tab: the command's result, then the message as a step of its own, told to the app first.
        inner = [(event["type"], (event["payload"].get("event") or {}).get("type"),
                  ((event["payload"].get("event") or {}).get("payload") or {}).get("name") if isinstance(
                      (event["payload"].get("event") or {}).get("payload"), dict) else None)
                 for event in client.seen if event["type"] in {"subagent_event", "subagent_steering"}]
        assert inner.index(("subagent_event", "tool_result", "run_command")) < inner.index(("subagent_steering", None, None)) \
            < inner.index(("subagent_event", "tool_call", "user_steering")) < inner.index(("subagent_event", "tool_result", "user_steering"))
        assert inner.count(("subagent_event", "tool_result", "user_steering")) == 1
        if not background:
            # The agent that gave the task hears that the user wrote to its subagent.
            result = next(event["payload"]["content"] for event in client.seen
                          if event["type"] == "tool_result" and event["payload"].get("name") == "delegate_task")
            assert f'the user wrote to it directly: "{TEXT}"' in result
    finally:
        client.close()


@ENGINE
def test_a_subagent_left_in_the_background_tells_the_agent_when_it_ends(tmp_path, api):  # noqa: F811
    """The agent answered "we go on once it is done": the subagent's end reaches the app as a background
    command's does, and the next turn starts with its report."""
    delegating(api, background=True)
    client = Client(tmp_path, api, mode="agent", permission="bypassPermissions", extra_options=SUBAGENTS)
    try:
        client.send(type="send", text="Delegate a task", planning=False)
        while (row := client.until({"question", "background_done"}, timeout=120))["type"] == "question":
            client.send(type="answer", id=row["payload"]["id"], value="y")
        assert any(event["type"] == "turn_finished" for event in client.seen)  # it had answered before
        done = row["payload"]
        assert done["key"] == "backgroundSubagentDone" and done["detail"] == "Live worker"
        assert done["text"].startswith("[Background task ") and "Live worker" in done["text"] and "completed" in done["text"]
    finally:
        client.close()


@ENGINE
def test_a_message_taken_back_or_sent_too_late_never_reaches_the_subagent(tmp_path, api):  # noqa: F811
    delegating(api)
    client = Client(tmp_path, api, mode="agent", permission="bypassPermissions", extra_options=SUBAGENTS)
    try:
        client.send(type="send", text="Delegate a task", planning=False)
        child = subagent_running(client)
        client.send(type="subagent_inject", id=child, text=TEXT, message="m1")
        client.send(type="subagent_inject_cancel", id=child, message="m1")
        assert steering(client) == {"id": child, "kind": "taken", "ids": ["m1"], "ok": True}
        client.until("turn_finished", timeout=90)
        # The subagent has finished: a message for it is left, and there is nothing to take back.
        client.send(type="subagent_inject", id=child, text=TEXT, message="m2")
        assert steering(client) == {"id": child, "kind": "left", "ids": ["m2"]}
        client.send(type="subagent_inject_cancel", id=child, message="m2")
        assert steering(client) == {"id": child, "kind": "taken", "ids": ["m2"], "ok": False}
        client.send(type="subagent_inject", id="nobody", text=TEXT, message="m3")
        assert steering(client) == {"id": "nobody", "kind": "left", "ids": ["m3"]}
        assert not any(TEXT in json.dumps(request["messages"]) for request in api.requests)
        assert not any(event["type"] == "subagent_event" and "user_steering" in json.dumps(event["payload"]) for event in client.seen)
    finally:
        client.close()


@ENGINE
def test_the_app_carries_a_message_to_a_working_subagent_and_shows_where_it_was_read(tmp_path, api):  # noqa: F811
    """The whole way: the page's request, the app, its engine process, the subagent, and back."""
    from PySide6.QtCore import QCoreApplication
    from sim_gui.bridge import Bridge
    from sim_gui.services.settings import Settings
    from test_qt_bridge import spin_until

    delegating(api)
    app = QCoreApplication.instance() or QCoreApplication([])
    project = tmp_path / "project"
    project.mkdir()
    settings = Settings(tmp_path / "data")
    settings.save({"default_project": str(project), "model": "desktop-fixture", "mode": "agent", "planning_enabled": False,
                   "ollama_host": f"http://127.0.0.1:{api.server_port}/v1", "api_provider": "llamacpp",
                   "skills_enabled": False, "persistent_memory": False, **SUBAGENTS})  # writing to subagents: on as it comes
    bridge = Bridge(settings)
    responses = []
    bridge.response.connect(lambda raw: responses.append(json.loads(raw)))

    def working(session):
        """The subagent whose slow command is running now."""
        for agent in (session.get("subagents") or {}).values():
            blocks = (agent["messages"][-1].get("blocks") or []) if agent["messages"] else []
            if any(block.get("name") == "run_command" and block.get("state") == "running" for block in blocks):
                return agent
        return None
    try:
        bridge.request(json.dumps({"id": "first", "method": "send",
                                   "args": {"text": "Delegate a task", "permission_mode": "bypassPermissions"}}))
        assert responses[-1]["error"] is None
        session = bridge.sessions[responses[-1]["result"]["id"]]
        spin_until(app, lambda: working(session) is not None, timeout=90)
        agent = working(session)
        bridge.request(json.dumps({"id": "write", "method": "subagent_send",
                                   "args": {"id": session["id"], "subagent_id": agent["id"], "text": TEXT}}))
        assert responses[-1]["result"] == {"ok": True}
        assert [(row["role"], bool(row.get("pending"))) for row in agent["messages"]] == [("steering", True), ("assistant", False)]
        spin_until(app, lambda: session["status"] == "idle" and agent["status"] == "completed", timeout=120)
        # Its transcript in the order things happened: the step it was on, the message, what it did next.
        assert [row["role"] for row in agent["messages"]] == ["assistant", "steering", "assistant"]
        before, message, after = agent["messages"]
        assert message["text"] == TEXT and not message.get("pending") and not message.get("left")
        assert before["complete"] and (before["blocks"][-1]["name"], before["blocks"][-1]["state"]) == ("run_command", "done")
        assert after["blocks"][0]["name"] == "user_steering" and TEXT in after["blocks"][0]["result"]
        assert after["complete"] and any(block["type"] == "content" for block in after["blocks"])
        assert any(TEXT in json.dumps(request["messages"]) for request in api.requests)
    finally:
        bridge.close()


@ENGINE
def test_a_model_without_tools_gets_the_message_after_its_answer(tmp_path, monkeypatch):
    from langchain_core.messages import AIMessage
    from agent_sim.core import tool_results
    from agent_sim.core.permissions import PermissionContext, isolated_permissions
    from sim_gui.engine.external_agents import PLAIN_STEERING, plain_manager

    monkeypatch.setattr(tool_results, "_session_dir", tmp_path / "session")

    class Model:
        model_name = "helper"

        def __init__(self):
            self.seen = []

        async def ainvoke(self, messages):
            self.seen.append([(message.type, str(message.content)) for message in messages])
            if len(self.seen) == 1:  # the user writes while the first answer is being written
                assert manager.steer(next(iter(manager.jobs)), "Shorter, please", "m1") is True
            return AIMessage(content=f"Answer {len(self.seen)}")

    model, told = Model(), []
    manager = plain_manager()(model, [])
    manager.set_enabled(True)
    manager.on_steering = lambda job, kind, rows, text, call: told.append((kind, [row["key"] for row in rows], call))
    with isolated_permissions(PermissionContext()):
        result = asyncio.run(manager.delegate("Explain why the sky is blue", name="Helper"))
    first, second = model.seen
    # One request has no step to wait for: the message is asked next, in the same conversation.
    assert second[:len(first)] == first and second[len(first)] == ("ai", "Answer 1")
    assert second[-1][0] == "human" and second[-1][1] == PLAIN_STEERING + "\n\nShorter, please"
    assert "Answer 2" in result and 'the user wrote to it directly: "Shorter, please"' in result
    assert told == [("delivered", ["m1"], "")]
    assert manager.steer(next(iter(manager.jobs)), "Too late", "m2") is False


# -- The page --------------------------------------------------------------------------------------------
playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from test_console_stats_page import wait_call  # noqa: E402
from test_frontend import page  # noqa: F401,E402 (fixture)
from test_interface_additions import setting  # noqa: E402

WORDS = "посмотри ещё tests/test_auth.py"


def open_subagent(page, status="running"):  # noqa: F811
    page.locator('[data-action="session"][data-id="fixture-session"]').click()
    expect(page.locator('#session-topline')).to_be_visible()
    page.evaluate("""(status) => { const s = window.__fixture.session; s.status = 'running';
      s.subagents = { w1: { id: 'w1', name: 'Проверка', agent: 'verification', status, task: 'Проверить вход',
        messages: [{ id: 'a1', role: 'assistant', complete: status !== 'running', blocks: [{ type: 'content', text: 'Читаю tests/test_login.py.' }] }] } };
      window.__fixture.emit(); }""", status)
    page.locator('#agent-tabs [data-action="agent-tab"]').click()
    expect(page.locator('#agent-tab-content .subagent-messages')).to_contain_text('Читаю tests/test_login.py.')
    return page.locator('#agent-tab-content .subagent-compose')


def test_the_field_under_a_subagent_is_there_as_it_comes_and_has_a_switch(page):  # noqa: F811
    compose = open_subagent(page)
    expect(compose).to_be_visible()  # nothing to switch on first
    page.locator('[data-action="settings"]').click()
    # Its switch is with the other settings of subagents, on, and no longer among the things tried out.
    page.locator('[data-action="settings-tab"][data-tab="experimental"]').click()
    expect(page.locator('[data-experiment="script_guard"]')).to_be_visible()
    expect(page.locator('[data-experiment*="subagent"]')).to_have_count(0)
    page.locator('[data-action="settings-tab"][data-tab="subagents"]').click()
    switch = page.locator('[data-setting="subagents_messages"]')
    expect(switch).to_be_checked()
    main = page.locator('#settings-main')
    expect(main).to_contain_text('Писать субагенту, пока он работает')
    expect(main).to_contain_text('Выключи, если модель плохо справляется с сообщением посреди отчёта: поле исчезнет.')
    # Switched off and saved: the field goes.
    switch.uncheck()
    page.locator('[data-action="save-settings"]').click()
    assert wait_call(page, "save_settings", lambda args: "subagents_messages" in args)["subagents_messages"] is False
    page.wait_for_function("!document.querySelector('.settings-modal')")
    expect(compose).to_be_hidden()
    setting(page, subagents_messages=True)
    expect(compose).to_be_visible()


def test_a_message_is_written_to_a_working_subagent_and_taken_back(page):  # noqa: F811
    compose = open_subagent(page)
    field = compose.locator('textarea')
    expect(field).to_have_attribute('placeholder', 'Написать этому субагенту')
    expect(compose.locator('.subagent-compose-note')).to_have_text('Субагент прочитает сообщение, когда закончит текущий шаг. До этого его можно забрать.')
    # Shift+Enter is a new line; Enter sends.
    field.fill('первая строка')
    field.press('Shift+Enter')
    field.type('вторая')
    assert page.evaluate("window.__fixture.calls.some((call) => call.method === 'subagent_send')") is False
    field.fill(WORDS)
    field.press('Enter')
    assert wait_call(page, "subagent_send") == {"id": "fixture-session", "subagent_id": "w1", "text": WORDS}
    expect(field).to_have_value('')
    waiting = page.locator('#agent-tab-content .message.steering')
    expect(waiting).to_contain_text(WORDS)
    expect(waiting.locator('.pending-label')).to_have_text('⏳ ждёт конца шага субагента — можно забрать')
    # Under the answer being written, where the reader is looking, though the app keeps it above.
    assert page.evaluate("window.__fixture.session.subagents.w1.messages.map((row) => row.role)") == ["steering", "assistant"]
    assert page.evaluate("[...document.querySelectorAll('#agent-tab-content .subagent-messages > .message')].map((node) => node.className.split(' ')[1])") == ["assistant", "steering"]
    expect(waiting.locator('[data-action="steering-now"]')).to_have_count(0)  # it waits for the step in any case
    # The same subagent in the side panel has the same field.
    page.locator('[data-action="toggle-details"]').click()
    page.locator('[data-action="details-tab"][data-tab="subagents"]').click()
    expect(page.locator('#details-content .subagent-compose textarea')).to_be_visible()
    page.locator('#details-content .subagent-compose textarea').fill('ещё мысль')
    # Taken back: out of the transcript, into the field after what is typed there.
    waiting.locator('[data-action="subagent-steering-take"]').click()
    assert wait_call(page, "subagent_take")["subagent_id"] == "w1"
    expect(waiting).to_have_count(0)
    expect(field).to_have_value('ещё мысль\n\n' + WORDS)
    expect(page.locator('#details-content .subagent-compose textarea')).to_have_value('ещё мысль\n\n' + WORDS)
    expect(page.locator('.toast').last).to_contain_text('Сообщение забрано в поле ввода')
    # The button sends too.
    compose.locator('[data-action="subagent-send"]').click()
    assert wait_call(page, "subagent_send", lambda args: args["text"].startswith('ещё мысль'))["text"] == 'ещё мысль\n\n' + WORDS
    expect(field).to_have_value('')


def test_a_read_message_stays_and_a_finished_subagent_takes_none(page):  # noqa: F811
    compose = open_subagent(page)
    # Read by the subagent: no mark, no way back, and its next steps come under it.
    page.evaluate("""() => { const agent = window.__fixture.session.subagents.w1;
      agent.messages[0].complete = true;
      agent.messages.push({ id: 's1', role: 'steering', text: 'посмотри b.py', attachments: [], images: [] },
        { id: 'a2', role: 'assistant', complete: false, blocks: [{ type: 'content', text: 'Смотрю b.py.' }] });
      window.__fixture.emit(); }""")
    read = page.locator('#agent-tab-content .message.steering')
    expect(read).to_contain_text('посмотри b.py')
    expect(read.locator('.pending-label')).to_have_count(0)
    expect(read.locator('[data-action="subagent-steering-take"]')).to_have_count(0)
    # Finished with a message it never read: the message says so, and the field is out of use and says why.
    compose.locator('textarea').fill('не успел отправить')
    page.evaluate("""() => { const agent = window.__fixture.session.subagents.w1;
      agent.status = 'completed'; agent.messages.at(-1).complete = true;
      agent.messages.push({ id: 's2', role: 'steering', text: 'и ещё c.py', attachments: [], images: [], left: true });
      window.__fixture.emit(); }""")
    left = page.locator('#agent-tab-content .message.steering[data-message="s2"]')
    expect(left.locator('.left-label')).to_have_text('Не доставлено: субагент закончил раньше, чем смог это прочитать')
    expect(left.locator('[data-action="subagent-steering-take"]')).to_have_count(0)
    field = compose.locator('textarea')
    expect(field).to_be_disabled()
    expect(field).to_have_value('не успел отправить')  # what was typed is not lost
    expect(compose.locator('[data-action="subagent-send"]')).to_be_disabled()
    expect(compose.locator('.subagent-compose-note')).to_have_text('Субагент закончил работу и сообщений больше не принимает. Напиши основному агенту в чате.')
    # The main agent continues it: it works again, the field is back, and the message left behind can be taken.
    page.evaluate("""() => { const agent = window.__fixture.session.subagents.w1; agent.status = 'running'; agent.run = 2;
      window.__fixture.emit(); }""")
    expect(field).to_be_enabled()
    left.locator('[data-action="subagent-steering-take"]').click()
    expect(field).to_have_value('не успел отправить\n\nи ещё c.py')


def test_a_subagent_beside_the_chat_is_written_to_as_well(page):  # noqa: F811
    open_subagent(page)
    page.locator('#agent-tabs [data-action="agent-tab"]').click(button="right")
    page.locator('[data-action="split-agent"]').click()
    beside = page.locator('#split-pane .subagent-compose')
    expect(beside).to_be_visible()
    beside.locator('textarea').fill(WORDS)
    beside.locator('[data-action="subagent-send"]').click()
    assert wait_call(page, "subagent_send") == {"id": "fixture-session", "subagent_id": "w1", "text": WORDS}
    expect(page.locator('#split-pane .message.steering .pending-label')).to_have_text('⏳ ждёт конца шага субагента — можно забрать')
    # Switched off again: the field goes, in the tab and beside the chat.
    setting(page, subagents_messages=False)
    expect(beside).to_be_hidden()
    expect(page.locator('#split-pane .split-foot')).to_be_hidden()
    expect(page.locator('#agent-tab-content .subagent-compose')).to_be_hidden()
