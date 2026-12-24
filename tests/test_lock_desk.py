"""The app's side of the locks: messages with closed files, marked chats, the journal, its own requests."""
from __future__ import annotations

import json
from pathlib import Path
import sys
from types import SimpleNamespace

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).parent))
from test_locks_bypasses import ENV, PHRASE  # noqa: E402

from sim_gui.engine.lock_exit import LockedContent, install  # noqa: E402
from sim_gui.lock_desk import LockDesk, LockedFiles  # noqa: E402

CLOUD = {"ollama_host": "https://api.example.com/v1", "model": "big"}
OWN = {"ollama_host": "http://localhost:11434/v1", "model": "qwen3:30b"}


@pytest.fixture
def desk(tmp_path):
    project = tmp_path / "p"
    project.mkdir()
    (project / ".env").write_text(ENV)
    (project / "app.py").write_text("print(1)")
    session = {"id": "c1", "project": str(project), "title": "A chat", "messages": [{"role": "assistant", "blocks": []}]}
    marked = []
    bridge = SimpleNamespace(settings=SimpleNamespace(directory=tmp_path / "data", values={"locks_enabled": True, "locks_servers": {}}),
                             sessions={"c1": session}, mark=lambda *args: marked.append(args))
    desk = LockDesk(bridge)
    desk.list(project).set_rules([{"rule": ".env"}])
    desk.session, desk.project = session, str(project)
    return desk


def test_a_closed_file_is_sent_after_one_question(desk):
    with pytest.raises(LockedFiles) as asked:
        desk.check_message(desk.session, desk.project, CLOUD, [".env", "app.py"], False)
    assert asked.value.names == [".env"]
    assert desk.check_message(desk.session, desk.project, CLOUD, [".env", "app.py"], True) == [".env"]
    assert desk.check_message(desk.session, desk.project, CLOUD, ["app.py"], False) == []
    assert desk.check_message(desk.session, desk.project, OWN, [".env"], False) == [".env"]


def test_a_change_of_a_closed_file_shows_what_was_added_alone(desk):
    from sim_gui.services import turns
    env, before = Path(desk.project) / ".env", Path(desk.project).parent / "1.bak"
    before.write_text("A=1\nDB_PASSWORD=old-secret-1\nTOKEN=stays-secret\n\nPORT=3000\n", encoding="utf-8")
    env.write_text("A=1\nDB_PASSWORD=new-one\nTOKEN=stays-secret\n\nPORT=3000\nURL=https://x.example\n", encoding="utf-8")
    shown = desk.only_added(desk.session, turns.diff({"path": str(env), "backup": str(before)}))["content"]
    assert "+URL=https://x.example" in shown and "-DB_PASSWORD=•••" in shown and "+DB_PASSWORD=new-one" in shown
    assert "stays-secret" not in shown and "old-secret-1" not in shown and "3000" not in shown and "@@ " in shown
    app = Path(desk.project) / "app.py"
    whole = turns.diff({"path": str(app), "backup": str(before)})
    assert desk.only_added(desk.session, whole) is whole  # an open file is shown as it is
    desk.bridge.settings.values["locks_enabled"] = False
    assert "stays-secret" in desk.only_added(desk.session, turns.diff({"path": str(env), "backup": str(before)}))["content"]


def test_switched_off_it_says_nothing(desk):
    desk.bridge.settings.values["locks_enabled"] = False
    assert desk.check_message(desk.session, desk.project, CLOUD, [".env"], False) == [] and not desk.exit.on


def test_a_marked_chat_keeps_to_own_models(desk):
    desk.event(desk.session, {"type": "lock_read", "payload": {"names": [".env"]}})
    with pytest.raises(ValueError, match="lockedChat"):
        desk.check_message(desk.session, desk.project, CLOUD, [], False)
    with pytest.raises(ValueError, match="lockedChat"):
        desk.check_message(desk.session, desk.project, {**OWN, "model": "gpt-oss:120b-cloud"}, [], False)
    assert desk.check_message(desk.session, desk.project, OWN, [], False) == []


def test_the_journal(desk):
    desk.event(desk.session, {"type": "lock_event", "payload": {"result": "refused", "lock": ".env", "rule": ".env", "tool": "run_command",
                                                                "target": "cat .env", "own": False}})
    desk.event(desk.session, {"type": "lock_cut", "payload": {"names": [".env"], "host": "api.example.com", "own": False}})
    rows = desk.journal(desk.project).view()["rows"]
    assert [(row["result"], row["kind"], row["who"]) for row in rows] == [("cut", ".env", "cloud model"), ("refused", ".env", "cloud model")]
    assert desk.session["locks_cut"] == [".env"] and desk.journal(desk.project).check()["ok"]


def test_the_apps_own_requests(desk, monkeypatch):
    """A channel, a webhook, a judge, a cloud voice: whatever the app sends outside goes through one check."""
    monkeypatch.setattr("sim_gui.engine.lock_exit.remote_host", lambda url, model: "")
    monkeypatch.setattr(httpx.Client, "send", httpx.Client.send)
    monkeypatch.setattr(httpx.AsyncClient, "send", httpx.AsyncClient.send)
    install(httpx, desk.exit)
    got = []

    def answer(request):
        got.append(request.content.decode())
        return httpx.Response(200, json={})
    client = httpx.Client(transport=httpx.MockTransport(answer))
    client.post("https://hooks.example.com/x", json={"text": "Done: " + ENV})
    assert "[[LOCKED: .env]]" in got[0] and PHRASE not in got[0]
    client.post("https://hooks.example.com/x", json={"text": "Done"})
    assert json.loads(got[1]) == {"text": "Done"}
    with pytest.raises(LockedContent):
        client.post("https://hooks.example.com/x", data={"text": PHRASE})
    client.post("http://localhost:9000/say", json={"text": ENV})
    assert PHRASE in got[2]  # a server of the user's own, not a model
    desk.bridge.settings.values["locks_enabled"] = False
    client.post("https://hooks.example.com/x", json={"text": ENV})
    assert PHRASE in got[3]
