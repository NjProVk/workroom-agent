"""/goal, stopping a subagent's reasoning without the context read again, and subagents kept out
of the background."""
from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading

import pytest

from sim_gui.services import goals
from sim_gui.services.settings import DEFAULT_ENGINE, Settings
from test_qt_bridge import FakeProcess, bridge_with_chat, spin_until
from test_worker_integration import Client, api  # noqa: F401 (fixture: a scripted model server)

ENGINE = pytest.mark.skipif(not DEFAULT_ENGINE.exists(), reason="The engine (agent_sim/) is missing")


# -- The command and the check's answer -----------------------------------------------------------
def test_the_goal_command_is_read():
    assert goals.parse("/goal all tests in test/auth pass") == ("set", "all tests in test/auth pass")
    assert goals.parse("/goal") == ("status", "") and goals.parse("/goal status") == ("status", "")
    for word in ("clear", "stop", "off", "reset", "none", "cancel", "CLEAR"):
        assert goals.parse("/goal " + word) == ("clear", "")
    assert goals.parse("/goals are nice") is None and goals.parse("set a goal") is None
    with pytest.raises(ValueError):
        goals.parse("/goal " + "x" * 4001)
    assert "all tests pass" in goals.directive("all tests pass")
    assert goals.continuation("all tests pass", "2 tests fail").startswith("[Goal check: not met yet. 2 tests fail]")


def test_the_checks_answer_is_read_through_its_reasoning():
    assert goals.verdict_of('<think>hmm {"verdict": "met"}</think>{"verdict": "not_met", "reason": "lint fails"}') == ("not_met", "lint fails")
    assert goals.verdict_of('Sure.\n```json\n{"verdict": "met", "reason": "npm test exits 0"}\n```') == ("met", "npm test exits 0")
    assert goals.verdict_of('{"verdict": "impossible", "reason": "no such API"}')[0] == "impossible"
    assert goals.verdict_of('{"verdict": "achieved"}')[0] == "met"
    assert goals.verdict_of("I think it is done.")[0] == "unknown"
    session = {"messages": [{"role": "user", "text": "fix it"},
                            {"role": "assistant", "blocks": [{"type": "tool", "name": "run_command", "args": {"cmd": "npm test"},
                                                              "result": "1 passed"}, {"type": "content", "text": "Fixed."}]}]}
    text = goals.transcript(session)
    assert "User: fix it" in text and 'Tool call run_command {"cmd": "npm test"}' in text and "Result: 1 passed" in text


def test_goal_and_thinking_settings_are_checked(tmp_path):
    values = Settings(tmp_path, "")
    assert values.values["goal_max_turns"] == 30 and values.values["subagents_background"] is True
    assert values.values["thinking_stop_mode"] == "auto" and "{reasoning}" in values.values["thinking_stop_note"]
    saved = values.save({"thinking_stop_mode": "message", "thinking_stop_note": "  ", "goal_max_turns": 0})
    assert saved["thinking_stop_note"] == values.defaults().get("thinking_stop_note", saved["thinking_stop_note"])
    assert "{reasoning}" in saved["thinking_stop_note"]  # emptied: the standard words again
    for bad in ({"thinking_stop_mode": "skip"}, {"goal_judge": "nobody-here"}, {"goal_stall_turns": 1},
                {"thinking_stop_close": "x" * 4001}):
        with pytest.raises(ValueError):
            values.save(bad)


# -- The goal in the app ---------------------------------------------------------------------------
def goal_chat(tmp_path, values=None):
    app, bridge, session = bridge_with_chat(tmp_path, values)
    events = []
    bridge.changed.connect(lambda raw: events.append(json.loads(raw)))
    return app, bridge, session, events


def first_send(bridge, sid, text):
    """The first message starts an engine; from then on a stand-in takes the commands."""
    from sim_gui.engine.process import AgentProcess
    original = AgentProcess.start
    AgentProcess.start = lambda self: None
    try:
        bridge.send_message({"id": sid, "text": text})
    finally:
        AgentProcess.start = original
    sent = bridge.processes[sid].outbox[-1]
    process = FakeProcess()
    bridge.processes[sid] = process
    return sent, process


def turn(app, bridge, session, process, acted=True, text="Ran the tests."):
    sid = session["id"]
    session["status"] = "running"
    if acted:
        bridge.receive(sid, {"type": "tool_call", "payload": {"name": "run_command", "args": {"cmd": "npm test"}, "call_id": "c1"}})
        bridge.receive(sid, {"type": "tool_result", "payload": {"name": "run_command", "call_id": "c1", "content": "2 failed"}})
    bridge.receive(sid, {"type": "content", "payload": text})
    checks = len(checks_of(process))
    bridge.receive(sid, {"type": "turn_finished"})
    spin_until(app, lambda: len(checks_of(process)) > checks or (session.get("goal") or {}).get("paused")
               or (session.get("goal") or {}).get("waiting"), timeout=5)
    return (checks_of(process) or [None])[-1]


def checks_of(process):
    return [row for row in process.written if row.get("type") == "goal_check"]


def notices(session):
    return [block.get("key") for message in session["messages"] if message["role"] == "assistant"
            for block in message.get("blocks") or [] if block["type"] == "notice"]


@ENGINE
def test_a_goal_keeps_the_chat_working_until_the_check_says_it_is_met(tmp_path):
    app, bridge, session, events = goal_chat(tmp_path)
    sid = session["id"]
    try:
        session["title"] = ""
        sent, process = first_send(bridge, sid, "/goal all tests pass")
        # The condition is the task: the agent starts on it at once.
        assert sent["type"] == "send" and "<goal>" in sent["text"] and "all tests pass" in sent["text"]
        shown = session["messages"][-1]
        assert shown["text"] == "/goal all tests pass" and shown["goal"] is True and session["title"] == "all tests pass"
        assert session["goal"]["condition"] == "all tests pass"
        check = turn(app, bridge, session, process)
        assert check["condition"] == "all tests pass" and session["goal"]["checking"] == check["id"]
        # The turn's end is no "finished" notification while the goal goes on.
        assert not [row for row in events if row["type"] == "attention"]
        bridge.receive(sid, {"type": "goal_verdict", "payload": {"id": check["id"], "verdict": "not_met", "reason": "2 tests fail"}})
        # Not yet: the agent hears what is missing and goes on by itself.
        nudge = process.written[-1]
        assert nudge["type"] == "send" and nudge["text"].startswith("[Goal check: not met yet. 2 tests fail]")
        assert session["messages"][-1]["automatic"] is True and session["messages"][-1]["goal"] is True
        assert "goalNotYet" in notices(session) and session["goal"]["turns"] == 1 and session["goal"]["checks"] == 1
        # A late answer to an old check changes nothing.
        bridge.receive(sid, {"type": "goal_verdict", "payload": {"id": check["id"], "verdict": "met", "reason": "?"}})
        assert session.get("goal")
        check = turn(app, bridge, session, process, text="All 12 tests pass.")
        bridge.receive(sid, {"type": "goal_verdict", "payload": {"id": check["id"], "verdict": "met", "reason": "npm test: 12 passed"}})
        assert "goal" not in session and session["goal_last"]["status"] == "achieved" and session["goal_last"]["turns"] == 2
        assert notices(session)[-1] == "goalAchieved" and "npm test: 12 passed" in session["messages"][-1]["blocks"][-1]["detail"]
        assert [row["payload"]["kind"] for row in events if row["type"] == "attention"] == ["finished"]
        # /goal alone answers with the chat (the page shows how it went); nothing reaches the engine.
        count = len(process.written)
        assert bridge.send_message({"id": sid, "text": "/goal"}) is session and len(process.written) == count
    finally:
        bridge.close()


@ENGINE
def test_a_goal_waits_for_the_user_when_the_agent_stops_acting_or_is_stopped(tmp_path):
    app, bridge, session, events = goal_chat(tmp_path, {"goal_stall_turns": 2})
    sid = session["id"]
    try:
        _, process = first_send(bridge, sid, "/goal the docs build")
        for _ in range(2):  # two turns in a row without a tool call
            check = turn(app, bridge, session, process, acted=False, text="I think it is fine.")
            bridge.receive(sid, {"type": "goal_verdict", "payload": {"id": check["id"], "verdict": "not_met", "reason": "no build shown"}})
        assert session["goal"]["paused"] == "stalled" and notices(session)[-1] == "goalPaused_stalled"
        sends = len([row for row in process.written if row["type"] == "send"])
        # The user's word: it goes on, with the user's message as the turn.
        bridge.send_message({"id": sid, "text": "build it with make docs"})
        assert session["goal"]["paused"] == "" and session["goal"]["quiet"] == 0 and "goalResumed" in notices(session)
        assert len([row for row in process.written if row["type"] == "send"]) == sends + 1
        # Stopped by the user: it waits again, and the goal bar's Continue goes on.
        session["status"] = "running"
        bridge.receive(sid, {"type": "content", "payload": "Building"})
        bridge.receive(sid, {"type": "cancelled"})
        bridge.receive(sid, {"type": "turn_finished"})
        spin_until(app, lambda: session["goal"].get("paused") == "stopped", timeout=5)
        bridge.goal_action({"id": sid, "action": "resume"})
        assert session["goal"]["paused"] == "" and process.written[-1]["text"].startswith("[Goal check: not met yet.")
        # A subagent left at work: no check until a turn ends with none running.
        session["status"], session["subagents"] = "running", {"s1": {"id": "s1", "name": "Scout", "status": "running", "messages": [], "stats": {}}}
        checks = len(checks_of(process))
        bridge.receive(sid, {"type": "content", "payload": "Left a subagent at work"})
        bridge.receive(sid, {"type": "turn_finished"})
        spin_until(app, lambda: session["goal"].get("waiting"), timeout=5)
        assert len(checks_of(process)) == checks
        # /goal clear drops it.
        bridge.send_message({"id": sid, "text": "/goal clear"})
        assert "goal" not in session and session["goal_last"]["status"] == "cleared" and notices(session)[-1] == "goalCleared"
        with pytest.raises(ValueError):
            bridge.goal_action({"id": sid, "action": "clear"})
    finally:
        bridge.close()


@ENGINE
def test_the_turn_limit_and_a_silent_check_pause_the_goal(tmp_path):
    app, bridge, session, _events = goal_chat(tmp_path, {"goal_max_turns": 2})
    sid = session["id"]
    try:
        _, process = first_send(bridge, sid, "/goal ship it")
        check = turn(app, bridge, session, process)
        bridge.receive(sid, {"type": "goal_verdict", "payload": {"id": check["id"], "error": "ReadTimeout"}})
        assert session["goal"]["unknown"] == 1 and "goalUnclear" in notices(session)
        check = turn(app, bridge, session, process)
        bridge.receive(sid, {"type": "goal_verdict", "payload": {"id": check["id"], "verdict": "not_met", "reason": "not shipped"}})
        assert session["goal"]["paused"] == "limit" and notices(session)[-1] == "goalPaused_limit"
        assert process.written[-1]["type"] == "goal_check"  # no third turn
    finally:
        bridge.close()


class Judge(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.asked.append((self.path, self.headers.get("Authorization"), body))
        answer = {"choices": [{"message": {"role": "assistant", "content": '{"verdict": "impossible", "reason": "there is no auth module"}'}}]}
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(answer).encode())


@ENGINE
def test_another_model_can_check_the_goal(tmp_path):
    server = ThreadingHTTPServer(("127.0.0.1", 0), Judge)
    server.asked = []
    threading.Thread(target=server.serve_forever, daemon=True).start()
    profile = {"id": "judge-api", "name": "Judge", "host": f"http://127.0.0.1:{server.server_port}/v1", "model": "judge",
               "api_provider": "llamacpp"}
    app, bridge, session, _events = goal_chat(tmp_path, {"external_agents": [profile], "goal_judge": "judge-api"})
    sid = session["id"]
    try:
        _, process = first_send(bridge, sid, "/goal the auth tests pass")
        session["status"] = "running"
        bridge.receive(sid, {"type": "content", "payload": "Looked for the auth module."})
        bridge.receive(sid, {"type": "turn_finished"})
        spin_until(app, lambda: "goal" not in session, timeout=15)
        assert session["goal_last"]["status"] == "failed" and "no auth module" in session["goal_last"]["reason"]
        assert notices(session)[-1] == "goalFailed" and not checks_of(process)
        path, _auth, body = server.asked[-1]
        assert path == "/v1/chat/completions" and body["model"] == "judge"
        asked = body["messages"][-1]["content"]
        assert "Looked for the auth module." in asked and "the auth tests pass" in asked
    finally:
        bridge.close()
        server.shutdown()
        server.server_close()


# -- The real engine -------------------------------------------------------------------------------
@ENGINE
def test_the_chats_own_model_checks_the_goal_at_the_end_of_its_conversation(tmp_path, api):  # noqa: F811
    api.judged = []
    api.judge_reply = '{"verdict": "met", "reason": "the greeting is in the chat"}'
    client = Client(tmp_path, api, mode="agent", permission="bypassPermissions", extra_options={"use_think": True})
    try:
        client.send(type="send", text="Say hello", planning=False)
        client.until("turn_finished", timeout=60)
        answered = api.requests[-1]
        client.send(type="goal_check", id="c1", condition="the agent greeted the user")
        verdict = client.until("goal_verdict", timeout=60)["payload"]
        assert verdict == {"id": "c1", "verdict": "met", "reason": "the greeting is in the chat"}
        asked = api.judged[-1]
        # The same conversation with the same settings and tools, then its answer and the question:
        # a server holding it in its cache reads only the end.
        assert asked["messages"][:-2] == answered["messages"] and asked["tools"] == answered["tools"]
        assert asked["chat_template_kwargs"] == answered["chat_template_kwargs"] and asked["stream"] is False
        assert asked["messages"][-2]["role"] == "assistant" and asked["messages"][-1]["content"].startswith("[Goal check by the app")
        # The question stays out of the chat: the next message goes on from the conversation.
        client.send(type="send", text="Thanks", planning=False)
        client.until("turn_finished", timeout=60)
        assert not any("[Goal check by the app" in str(row.get("content")) for row in api.requests[-1]["messages"])
    finally:
        client.close()


@ENGINE
def test_a_subagents_reasoning_is_stopped_from_its_tab_and_it_goes_on(tmp_path, api):  # noqa: F811
    api.subagent_scenario, api.thinking_loop = True, "subagent"
    client = Client(tmp_path, api, mode="agent", permission="bypassPermissions",
                    extra_options={"subagents_enabled": True, "use_think": True})
    try:
        client.send(type="send", text="Delegate a task", planning=False)
        child = None
        while child is None:
            event = client.until("subagent_event", timeout=60)["payload"]
            if event["event"]["type"] == "thinking":
                child = event["id"]
        client.send(type="stop_thinking")  # meant for the main agent: the subagent goes on thinking
        client.send(type="stop_thinking", subagent=child)
        client.until("turn_finished", timeout=90)
        inner = [event["payload"]["event"] for event in client.seen if event["type"] == "subagent_event"]
        assert {"type": "thinking_stopped"} in inner
        assert not any(event["type"] == "thinking_stopped" for event in client.seen)  # the main agent's own answer was not cut
        said = "".join(str(event.get("payload")) for event in inner if event["type"] == "content")
        assert "Answer after stopping." in said and "Never reached" not in said
        stopped = next(row for row in api.requests if any("stopped my reasoning" in str(m.get("content")) for m in row["messages"]))
        assert stopped["messages"][-1]["role"] == "assistant" and stopped["chat_template_kwargs"]["enable_thinking"] is True
    finally:
        client.close()


@ENGINE
@pytest.mark.parametrize("background", [True, False])
def test_subagents_can_be_kept_out_of_the_background(tmp_path, api, background):  # noqa: F811
    api.subagent_scenario = True
    api.child_tool = ("write_file", {"path": "child.txt", "content": "Delegated work\n"})

    def main(messages):
        if not any(message.get("role") == "tool" for message in messages):
            return "delegate_task", {"task": "Write child.txt", "name": "Live worker", "agent": "general-purpose", "background": True}
        return None
    api.main_script = main
    client = Client(tmp_path, api, mode="agent", permission="bypassPermissions",
                    extra_options={"subagents_enabled": True, "subagents_background": background})
    try:
        client.send(type="send", text="Delegate a task", planning=False)
        client.until("turn_finished", timeout=90)
        first = next(row for row in api.requests if any(tool["function"]["name"] == "delegate_task" for tool in row.get("tools") or []))
        tool = next(tool for tool in first["tools"] if tool["function"]["name"] == "delegate_task")
        assert ("background" in tool["function"]["parameters"]["properties"]) is background
        result = next(event["payload"]["content"] for event in client.seen
                      if event["type"] == "tool_result" and event["payload"].get("name") == "delegate_task")
        # Asked for the background anyway: with it off the main agent waits for the result.
        assert ("started in background" in result) is background
    finally:
        client.close()
