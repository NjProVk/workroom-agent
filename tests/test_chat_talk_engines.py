"""Two chats that write to each other, whole: the app, two real engines and a scripted model on 127.0.0.1. Who is asked and
when, what each agent reads, and what stays in both chats."""
import json
import re
import sys
import time

import pytest

from test_qt_bridge import bridge_with_chat
from test_worker_integration import api  # noqa: F401 (fixture: a scripted model server)

ASK = "Please start no new builds: the graphics driver is being updated."


@pytest.fixture
def app(tmp_path, monkeypatch, api):  # noqa: F811
    monkeypatch.setenv("AGENT_SIM_HOME", str(tmp_path / "engine"))
    qt, bridge, site = bridge_with_chat(tmp_path, {
        "ollama_host": f"http://127.0.0.1:{api.server_port}/v1", "api_provider": "llamacpp", "model": "desktop-fixture", "mode": "agent", "use_mcp": False,
        "planning_enabled": False, "skills_enabled": False, "persistent_memory": False, "engine_ready": False, "language": "en", "loop_guard_enabled": False})
    (tmp_path / "game").mkdir()
    game = bridge.store.create(str(tmp_path / "game"), {})
    bridge.sessions[game["id"]] = game
    site.update(title="Site", messages=[])
    game.update(title="Game")
    bridge.qt, bridge.site, bridge.game, bridge.api = qt, site, game, api
    yield bridge
    bridge.close()


def play(app, site, game=(), mode="default", answers=(), text="Ask the game", patience=90):
    """Each chat's model makes its calls in turn, whatever the other does: (what the first read, what the second read, the
    cards the user saw)."""
    moves = {app.site["id"]: site, app.game["id"]: game}

    def whose(messages):
        return app.game["id"] if any("“Site” (id" in str(message.get("content")) and message.get("role") == "user" for message in messages) else app.site["id"]

    def script(messages):
        asked = max(index for index, message in enumerate(messages) if message.get("role") == "user")
        done, mine = sum(message.get("role") == "tool" for message in messages[asked:]), moves[whose(messages)]
        move = mine[done] if done < len(mine) else None
        return move(messages) if callable(move) else move
    app.api.main_script = script
    app.send_message({"id": app.site["id"], "text": text, "permission_mode": mode})
    cards, answers, end, busy = [], list(answers), time.monotonic() + patience, {"starting", "running", "waiting"}
    while (app.site["status"] in busy or app.game["status"] in busy) and time.monotonic() < end:
        app.qt.processEvents()
        for chat in (app.site, app.game):
            question = chat.get("question") or {}
            if question.get("id") and question["id"] not in {card["id"] for card in cards}:
                cards.append({**json.loads(json.dumps(question)), "chat": chat["title"]})
                app.processes[chat["id"]].write({"type": "answer", "id": question["id"], "value": answers.pop(0) if answers else "y"})
        time.sleep(0.01)
    assert time.monotonic() < end, (app.site["status"], app.game["status"], app.site["messages"][-1:], app.game["messages"][-1:])

    def read(chat):
        last = next((request for request in reversed(app.api.requests) if request.get("tools") and whose(request["messages"]) == chat["id"]), {"messages": []})["messages"]
        asked = max((index for index, message in enumerate(last) if message.get("role") == "user"), default=0)
        return [str(message["content"]) for message in last[asked:] if message.get("role") == "tool"]
    return read(app.site), read(app.game), cards


def write(text="", chat="Game", **more):
    return "message_chat", {**({"chat": chat} if chat else {}), **({"text": text} if text else {}), **more}


def back(text, **more):
    """The other agent answers the chat that wrote to it, by the id it was told."""
    return lambda messages: write(text, chat=re.search(r"“Site” \(id ([0-9a-f]{8})", next(str(one["content"]) for one in messages if "“Site” (id" in str(one.get("content")))).group(1), **more)


def talks(chat):
    return [block["talk"] for message in chat["messages"] for block in message.get("blocks") or [] if block.get("talk")]


def test_one_chat_asks_another_to_wait_and_they_come_to_terms(app):
    app.game["background_running"] = 1  # something runs there: it is asked at once, and not when it has work again
    seen, theirs, cards = play(app, [write(chat=""), write(ASK, ask_to_wait="no new builds: the driver is being updated"), write("I will wait.")],
                               [back("One build runs, two minutes more. Wait, or stop it?"), back("Built. I start no new ones.")])
    assert "“Game” (id" in seen[0] and "idle" in seen[0]
    assert "“Game” answered" in seen[1] and "One build runs" in seen[1] and "not the user's" in seen[1] and "Built." in seen[2]
    assert "I will wait." in theirs[0] and "ended its turn without an answer" in theirs[1]
    # The user is asked once: before the first of the four messages.
    (card,) = cards
    assert card["chat"] == "Site" and card["kind"] == "chat_talk" and card["view"]["title"] == "Write to another chat?" and card["view"]["options"]["a"]
    assert ["Message", ASK] in card["view"]["rows"] and ["Asks to wait", "no new builds: the driver is being updated"] in card["view"]["rows"]
    first, second = talks(app.site)
    assert [(who, text[:9]) for _at, who, text in first["rows"] + second["rows"]] == [("me", "Please st"), ("them", "One build"), ("me", "I will wa"), ("them", "Built. I ")]
    assert "waits" not in second and app.site["holds"] == app.game["holds"] != []
    begun = next(message for message in app.game["messages"] if message.get("chat"))
    assert begun["role"] == "user" and begun["chat"]["text"] == ASK and "no new builds" in begun["text"]
    # Then it is over, by the agent's own word; the other chat goes on by itself.
    seen, _theirs, cards = play(app, [write(done=True)], text="The driver is in")
    assert "may go on" in seen[0] and not cards and not app.site["holds"] and app.game["messages"][-2]["chat"]["done"] and app.game["messages"][-1]["role"] == "assistant"


def test_an_idle_chat_is_asked_to_wait_without_its_model(app):
    seen, _theirs, cards = play(app, [write(ASK, ask_to_wait="no new builds")])
    assert "does nothing now" in seen[0] and "“All done” here" in seen[0] and "done=true" in seen[0] and len(cards) == 1 and not app.game["messages"] and app.game["holds"]
    asked = len(app.api.requests)
    seen, _theirs, _cards = play(app, [write(done=True)], text="Done")
    assert "may go on" in seen[0] and not app.game["holds"] and not app.game["messages"] and len(app.api.requests) - asked == 2


def test_a_message_reaches_an_agent_that_only_waits_for_its_own_build(app, tmp_path):
    """Models start a long command in the background and wait for it with a call of its own: the wait ends, the build goes on."""
    (tmp_path / "build.py").write_text("import time\ntime.sleep(45)\n", encoding="utf-8")
    build, read = f'{"& " if sys.platform == "win32" else ""}"{sys.executable}" "{tmp_path / "build.py"}"', {}

    def script(messages):
        game = any("Build it" in str(one.get("content")) for one in messages if one.get("role") == "user")
        heard = read["game" if game else "site"] = [str(one["content"]) for one in messages if one.get("role") == "tool"]
        if not game:
            return None if heard else write(ASK, ask_to_wait="no new builds")
        if any("“Site” (id" in one for one in heard):
            return None if any("“Site”" in one and "“Site” (id" not in one for one in heard) else write("One still runs.", chat="Site", reply=False)
        return ("task_wait", {"task_id": json.loads(heard[0])["task_id"]}) if heard else ("run_command", {"cmd_command": build, "background": True})
    app.api.main_script = script

    def until(done, patience=40):
        end = time.monotonic() + patience
        while not done() and time.monotonic() < end:
            app.qt.processEvents()
            time.sleep(0.01)
        assert done(), (app.site["messages"][-1:], app.game["messages"][-1:])
    app.send_message({"id": app.game["id"], "text": "Build it", "permission_mode": "bypassPermissions"})
    until(lambda: any(one.get("name") == "task_wait" and one.get("state") == "running" for one in app.game["messages"][-1].get("blocks") or []))
    began = time.monotonic()
    app.send_message({"id": app.site["id"], "text": "Ask the game", "permission_mode": "bypassPermissions"})
    until(lambda: app.site["status"] == app.game["status"] == "idle")
    assert time.monotonic() - began < 35 and app.game["background_running"] == 1
    assert "a message has come" in read["game"][1] and "One still runs." in read["site"][0]


def test_a_no_sends_nothing_and_full_access_asks_nothing(app):
    seen, _theirs, cards = play(app, [write(ASK)], answers=["n"])
    assert "declined" in seen[0] and len(cards) == 1 and not app.game["messages"]
    seen, _theirs, cards = play(app, [write(ASK)], mode="bypassPermissions")
    assert not cards and "handled" in seen[0] and len(app.game["messages"]) == 2  # its last words are the answer
    # Allowed for good on the card: another day nobody is asked.
    app.talk.kept.rows.clear()
    _seen, _theirs, cards = play(app, [write("Once more")], answers=["a"])
    assert len(cards) == 1
    for row in app.talk.kept.rows.values():
        row["last"] = 1.0
    _seen, _theirs, cards = play(app, [write("And again")])
    assert not cards


def test_in_plan_mode_an_agent_only_answers(app):
    seen, _theirs, cards = play(app, [write(ASK)], mode="plan")
    assert "Plan mode" in seen[0] and not cards and not app.game["messages"]
    app.game["options"] = {**app.game["options"], "permission_mode": "plan"}
    seen, _theirs, cards = play(app, [write("Which port?")], [back("8080")])
    assert "8080" in seen[0] and len(cards) == 1


def test_the_users_rules_hold_for_messages_too(app):
    app.settings.save({"permission_deny": ["message_chat"]})
    seen, _theirs, cards = play(app, [write(ASK)], mode="bypassPermissions")
    assert not cards and not app.game["messages"] and "message_chat" in str(seen or app.site["messages"][-1])


def test_the_tool_is_the_same_words_in_every_chat_and_an_older_chat_keeps_its_own(app):
    from sim_gui.engine.talk_tool import DOC
    play(app, [])
    described = next(tool["function"] for tool in app.api.requests[-1]["tools"] if tool["function"]["name"] == "message_chat")
    assert described["description"] == DOC and len(DOC) < 1500
    app.settings.save({"chat_talk": "off"})
    engine = app.processes[app.site["id"]]
    seen, _theirs, _cards = play(app, [write(ASK)])
    assert "switched off" in seen[0] and app.processes[app.site["id"]] is engine
    assert next(tool["function"] for tool in app.api.requests[-1]["tools"] if tool["function"]["name"] == "message_chat") == described
    app.settings.save({"chat_talk": "ask"})
    # A chat of 0.10 (began 1) goes on with the tools it has: one more would make its server read it anew.
    old = app.store.create(app.game["project"], {})
    old.update(title="Old", began=1)
    app.sessions[old["id"]] = old
    app.send_message({"id": old["id"], "text": "Hello"})
    end = time.monotonic() + 60
    while old["status"] != "idle" and time.monotonic() < end:
        app.qt.processEvents()
        time.sleep(0.01)
    assert old["talk_tool"] is False and "message_chat" not in {tool["function"]["name"] for tool in app.api.requests[-1]["tools"]}
