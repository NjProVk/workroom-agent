"""A chat saved to a file is made to be read elsewhere: the user's secrets are not in it."""
import base64
import json
import time

import pytest
from PySide6.QtWidgets import QFileDialog

from sim_gui.services.outputs import Outputs
from test_qt_bridge import bridge_with_chat

WORD, TOKEN = "cupcake_" + "now", "ghp_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8"


def ask(app, bridge, method, **args):
    answers = []
    bridge.response.connect(lambda raw: answers.append(json.loads(raw)))
    bridge.request(json.dumps({"id": "one", "method": method, "args": args}))
    until = time.monotonic() + 20
    while not any(row["id"] == "one" and "result" in row for row in answers) and time.monotonic() < until:
        app.processEvents()
        time.sleep(0.01)
    answer = next(row for row in answers if row["id"] == "one")
    assert not answer.get("error"), answer
    return answer["result"]


@pytest.fixture
def chat(tmp_path):
    app, bridge, session = bridge_with_chat(tmp_path)
    bridge.lock_desk.secret_desk.call("secrets_save", {"name": "shop password", "kind": "password", "source": "kept", "value": WORD}, str(tmp_path))
    runtime = bridge.settings.directory / "runtime" / session["id"]
    long = Outputs(runtime).capture({"name": "read_file", "content": f"DB_PASSWORD={WORD}\n" + "line\n" * 9000})
    settings = {"type": "tool", "name": "read_file", "state": "done", "args": {"path": ".env"}, "result": f"DB_PASSWORD={WORD}\nGIT={TOKEN}\n"}
    session["messages"] = [
        {"id": "m1", "role": "user", "text": f"the shop's password={WORD}", "attachments": [], "images": []},
        {"id": "m2", "role": "assistant", "blocks": [settings, {"type": "tool", "name": "read_file", "state": "done", "args": {"path": "big.env"}, "result": long["content"], "output": long["output"]},
                                                     {"type": "content", "text": "The password is [[SECRET:shop_password]]."}]}]
    session["subagents"] = {"a1": {"id": "a1", "name": "helper", "messages": [{"id": "m3", "role": "assistant", "blocks": [dict(settings)]}]}}
    (runtime / "memory.json").write_text(json.dumps({"messages": [{"role": "tool", "content": settings["result"], "name": "read_file", "tool_call_id": "c1"}]}), encoding="utf-8")
    yield app, bridge, session
    bridge.close()


@pytest.mark.parametrize("kind", ["md", "html", "json"])
def test_a_saved_chat_has_the_names_of_secrets_and_not_their_values(chat, tmp_path, monkeypatch, kind):
    app, bridge, session = chat
    before, path = json.dumps(session), tmp_path / f"chat.{kind}"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: (str(path), ""))
    told = ask(app, bridge, "export", id=session["id"])
    assert told == {"path": str(path), "hidden": 2}
    text = path.read_text(encoding="utf-8")
    assert WORD not in text and TOKEN not in text and text.count("[[SECRET:shop_password]]") >= 4 and "[[SECRET_" in text
    assert json.dumps(session) == before  # the chat itself stays as it is
    if kind == "json":
        saved = json.loads(text)
        whole = base64.b64decode(saved["outputs"][session["messages"][1]["blocks"][1]["output"]["id"]]).decode()
        assert whole.startswith("DB_PASSWORD=[[SECRET:shop_password]]\n") and whole.count("line\n") == 9000
        assert saved["memory"]["messages"][0]["tool_call_id"] == "c1" and saved["session"]["messages"][1]["id"] == "m2"


def test_a_chat_without_secrets_is_saved_as_it_is(tmp_path, monkeypatch):
    app, bridge, session = bridge_with_chat(tmp_path)
    try:
        path = tmp_path / "chat.md"
        monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: (str(path), ""))
        assert ask(app, bridge, "export", id=session["id"]) == {"path": str(path), "hidden": 0}
        assert "fix the parser" in path.read_text(encoding="utf-8")
        monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: ("", ""))
        assert ask(app, bridge, "export", id=session["id"]) is None
    finally:
        bridge.close()
