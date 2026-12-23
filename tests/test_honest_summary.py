"""The honest summary (Settings -> Experimental): the facts of a turn kept on its answer, told to the page, the
notification channels, webhooks and schemes, and once, when asked for, to the agent."""
from __future__ import annotations

import json

import pytest

from sim_gui.engine.process import AgentProcess
from sim_gui.services import turn_facts
from test_nothing_lost import answer, asked, chat, rpc  # noqa: F401 (fixture)
from test_qt_bridge import FakeProcess, spin_until
from test_turn_facts import BAD, edit, out, run, tell


@pytest.fixture
def summed(chat):  # noqa: F811
    bridge, session, _ = chat
    bridge.settings.values["turn_facts"] = True
    process = FakeProcess()
    bridge.processes[session["id"]] = process
    bridge.process_options[session["id"]] = bridge.engine_options(session, {})
    return bridge, session, process


def play(bridge, session, *blocks, files=(), end=True, text="Do it"):
    """A turn with these calls, as the engine tells of it."""
    sid = session["id"]
    if text:
        bridge.send_message({"id": sid, "text": text})
    for index, block in enumerate(blocks):
        call = {"name": block["name"], "args": block["args"], "call_id": f"c{index}"}
        bridge.receive(sid, {"type": "tool_call", "payload": call})
        bridge.receive(sid, {"type": "tool_result", "payload": {**call, "content": block["result"]}})
    bridge.receive(sid, {"type": "content", "payload": "All done."})
    bridge.receive(sid, {"type": "turn_files", "payload": {"files": list(files), "followed": True}})
    if end:
        bridge.receive(sid, {"type": "turn_finished"})
    return session["messages"][-1]


def test_an_answer_keeps_its_facts_only_when_asked_for(summed):
    bridge, session, _ = summed
    last = play(bridge, session, edit(), run())
    assert last["facts"]["state"] == "checked" and last["facts"]["check"]["passed"] == 124
    assert "facts" not in play(bridge, session)  # nothing was done: nothing to say
    bridge.settings.values["turn_facts"] = False
    assert "facts" not in play(bridge, session, edit())


def test_facts_follow_a_check_left_in_the_background(summed):
    bridge, session, _ = summed
    left = {**run("npm test", args={"background": True}), "result": '{"task_id": "t1", "status": "running"}'}
    task = {"id": "t1", "label": "npm test", "status": "running", "exit_code": None}
    last = play(bridge, session, edit(), left, end=False)
    bridge.receive(session["id"], {"type": "background_state", "payload": {"running": 1, "tasks": [task]}})
    bridge.receive(session["id"], {"type": "turn_finished"})
    assert last["facts"]["state"] == "running"
    session["messages"].append(asked("next", "and?"))  # it ends when another message is the newest
    bridge.told.clear()
    rpc(bridge, "get_session", id=session["id"])
    bridge.receive(session["id"], {"type": "background_state", "payload": {"running": 0, "tasks": [{**task, "status": "error", "exit_code": 1}]}})
    assert last["facts"]["state"] == "failed" and last["facts"]["running"] == []
    bridge.publish_dirty()
    assert any(row["type"] == "session" for row in bridge.told)  # an answer that is not the last goes with the whole chat


def test_the_projects_check_joins_the_facts(summed, tmp_path):
    bridge, session, _ = summed
    bridge.settings.values.update(answer_check=True, answer_checks=[{"folder": session["project"], "commands": ["exit 3"], "when": "always",
                                                                      "attempts": 0, "timeout": 60, "enabled": True, "id": "x"}])
    last = play(bridge, session, edit())
    assert last["facts"]["state"] == "unchecked"
    spin_until(bridge.app, lambda: last["facts"]["state"] != "unchecked", timeout=20)
    assert (last["facts"]["state"], last["facts"]["check"]["code"], last["facts"]["check"]["project"]) == ("failed", 3, True)


def test_the_agent_is_told_once_that_its_edits_were_not_checked(summed):
    bridge, session, process = summed
    over = []
    bridge.queue.chat_finished = lambda sid, stopped=False: over.append(sid)
    bridge.settings.values["turn_facts_return"] = True
    play(bridge, session, edit())
    spin_until(bridge.app, lambda: session["messages"][-1]["role"] == "user", timeout=5)
    told = session["messages"][-1]
    assert told["automatic"] and told["facts"] is True and "not checked" in told["text"] and not over
    assert told["text"] in process.written[-1]["text"]
    # Still not checked: once is enough, and the turn is over.
    play(bridge, session, edit("b.py"), text="")
    bridge.app.processEvents()
    assert session["messages"][-1]["role"] == "assistant" and over == [session["id"]]
    # The user's next message starts anew; what was checked is let be.
    play(bridge, session, edit(), run())
    assert session["messages"][-1]["role"] == "assistant" and len(over) == 2
    play(bridge, session, run(), edit())
    spin_until(bridge.app, lambda: session["messages"][-1]["role"] == "user", timeout=5)
    assert "after the last check" in session["messages"][-1]["text"]


@pytest.mark.parametrize("way", ["off", "stopped", "plan"])
def test_the_agent_is_not_told_when_it_should_not_be(summed, way):
    bridge, session, _ = summed
    bridge.settings.values["turn_facts_return"] = way != "off"
    play(bridge, session, edit(), end=False)
    if way == "stopped":
        bridge.receive(session["id"], {"type": "cancelled"})
    if way == "plan":
        session["options"]["permission_mode"] = "plan"
    bridge.receive(session["id"], {"type": "turn_finished"})
    for _ in range(5):
        bridge.app.processEvents()
    assert session["messages"][-1]["role"] == "assistant"


def test_the_users_own_checks_may_belong_to_one_folder(summed):
    bridge, session, _ = summed
    rows = f"./all.sh*\n{session['project']}: ./smoke.sh *\nC:\\elsewhere: ./other.sh\n\n"
    bridge.settings.values["turn_facts_checks"] = rows
    assert turn_facts.patterns_for(rows, session["project"]) == ["./all.sh*", "./smoke.sh *"]
    assert play(bridge, session, edit(), run("./smoke.sh fast", "ok"))["facts"]["state"] == "checked"
    assert play(bridge, session, edit(), run("./other.sh", "ok"))["facts"]["state"] == "unchecked"


@pytest.mark.parametrize("blocks,language,level,text", [
    ([edit(), run()], "en", "ok", "✓ Checked after the last edit: pytest — 124 passed"), ([run()], "en", "ok", "✓ The check passed: pytest — 124 passed"),
    ([edit(), run(), edit("README.md")], "en", "ok", "✓ Checked, only documents changed since: pytest — 124 passed"),
    ([edit(), run(text="=== 1 failed, 123 passed in 1s ===", code=1)], "ru", "bad", "✕ Проверка не прошла: pytest — 1 упал, 123 прошло"),
    ([edit(), run("npm test", "", 1)], "ru", "bad", "✕ Проверка не прошла: npm test — код 1"),
    ([edit(), run("ruff check .", "Found 5 errors.", 1)], "ru", "bad", "✕ Проверка не прошла: ruff check . — 5 ошибок"),
    ([run(), edit()], "ru", "warn", "⚠ Проверка была до последней правки: pytest"), ([edit()], "zh", "warn", "⚠ 修改未经检查"),
    ([edit(), run("pytest | cat", "")], "ru", "warn", "? Результат проверки неизвестен: pytest"),
    ([edit(), edit("x.py", state="error", result="Tool call denied")], "ru", "warn", "⚠ Правки не проверялись · 1 действие не выполнено"),
    ([edit("x.py", state="error", result="Tool call denied"), edit("y.py", state="error", result="Tool call denied")], "pl", "warn", "⚠ 2 działania niewykonane"),
])
def test_the_facts_in_one_line(blocks, language, level, text):
    assert turn_facts.said(tell(*blocks), language) == {"level": level, "text": text}


def test_a_cut_answer_in_one_line():
    assert turn_facts.said(tell(edit(), run(**BAD), ended_as="length"), "ru")["text"] == \
        "✕ Ответ оборван: кончился лимит токенов · Проверка не прошла: pytest — 2 упало, 122 прошло"


def test_channels_and_webhooks_hear_the_facts(summed):
    bridge, session, _ = summed
    sent = []
    bridge.channels.notify = lambda event, title, text, *more, **extra: sent.append((event, text))
    play(bridge, session, edit())
    assert sent == [("finished", bridge.settings.text("notifyFinished") + "\n\nAll done.\n\n⚠ " + bridge.settings.text("factsUnchecked"))]
    status = bridge.webhooks.status_of(session["id"], {"status": "done"})
    assert status["facts"]["state"] == "unchecked" and status["facts"]["text"].startswith("⚠ ") and status["facts"]["edits"][0]["path"] == "src/a.py"
    json.dumps(status)
    bridge.settings.values["turn_facts"] = False
    play(bridge, session, edit())
    assert "facts" not in bridge.webhooks.status_of(session["id"], {"status": "done"})


def test_a_schemes_blocks_show_the_facts(summed, monkeypatch):
    bridge, session, _ = summed
    monkeypatch.setattr(AgentProcess, "start", lambda self: None)
    play(bridge, session, edit(), run("npm test", "", 1))
    saved = bridge.schemes.save({"name": "n", "project": session["project"], "blocks": [{"id": "b1", "name": "One", "start": True}, {"id": "b2", "name": "Two"}],
                                 "links": [{"from": "b1", "to": "b2", "kind": "always"}]})
    run_ = bridge.schemes.runs[bridge.schemes.start(saved["id"], "t")["run"]]
    run_["steps"] = [{"block": "b1", "chat": session["id"], "status": "done"}, {"block": "b2", "chat": "gone", "status": "done"}]
    assert bridge.schemes.run_view(run_)["facts"] == {"b1": {"level": "bad", "text": "✕ " + bridge.settings.text("factsFailed").replace("{check}", "npm test — "
                                                              + bridge.settings.text("factsExit").replace("{code}", "1"))}}
