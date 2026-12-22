"""The locks through the app's real bridge: what the page asks and gets, and how chats are started."""
from __future__ import annotations

import json
import time

import pytest
from PySide6.QtCore import QCoreApplication

from sim_gui.services.proxy_relay import RELAY
from test_program_hub import app, chat, program, say  # noqa: F401

CLOUD = {"ollama_host": "https://api.example.com/v1", "model": "big-model"}


@pytest.fixture
def page(app):  # noqa: F811
    """The page's side: a request and its answer."""
    answers = {}
    app.response.connect(lambda raw: answers.update({(row := json.loads(raw))["id"]: row}))

    def ask(method, **args):
        number = f"r{len(answers)}-{method}"
        app.request(json.dumps({"id": number, "method": method, "args": args}))
        until = time.monotonic() + 20
        while number not in answers and time.monotonic() < until:
            QCoreApplication.processEvents()
            time.sleep(0.01)
        row = answers[number]
        if row["error"]:
            raise ValueError(row["error"])
        return row["result"]
    app.ask = ask
    (app.shop / ".env").write_text("DB_PASSWORD=made-up-Phrase-81\n")
    (app.shop / "app.py").write_text("print(1)\n")
    (app.shop / "keys").mkdir()
    (app.shop / "keys" / "a.txt").write_text("a key of the test")
    return app


def test_closing_and_opening_from_the_page(page):
    session = chat(page, page.shop)
    assert page.ask("locks_view", id=session["id"], brief=True)["enabled"] is False
    view = page.ask("locks_switch", id=session["id"], on=True)
    assert view["suggestions"] == [".env"] and page.settings.values["locks_enabled"] is True
    view = page.ask("locks_add", id=session["id"], paths=[".env", "keys"])
    assert [row["rule"] for row in view["rules"]] == ["/.env", "/keys/"] and view["count"] == 2 and not view["suggestions"]
    files = {row["name"]: row.get("locked") for row in page.ask("files", id=session["id"], path="")}
    assert files[".env"] and files["keys"] and not files["app.py"]
    assert page.ask("locks_check", id=session["id"], path="KEYS/../.env")["lock"]["rule"] == "/.env"
    number = view["rules"][0]["id"]
    view = page.ask("locks_rule", id=session["id"], lock=number, rule="/.env", who="own", programs=True, hide=False)
    assert view["rules"][0]["who"] == "own"
    view = page.ask("locks_remove", id=session["id"], lock=number)
    assert [row["rule"] for row in view["rules"]] == ["/keys/"]
    page.ask("locks_add", id=session["id"], paths=[".env"])
    view = page.ask("locks_remove", id=session["id"], path="keys")
    assert [row["rule"] for row in view["rules"] if row["source"] == "user"] == ["/.env"]
    assert page.ask("locks_view", id=session["id"], brief=True)["files"] == [".env"]
    (page.shop / ".aiignore").write_text("keys/\n")
    time.sleep(1.1)
    view = page.ask("locks_rule", id=session["id"], rule="keys/", who="nobody", programs=False, hide=True)
    assert [(row["who"], row["programs"], row["hide"]) for row in view["rules"] if row["rule"] == "keys/"] == [("nobody", False, True)]
    assert page.ask("locks_check", id=session["id"], path="keys/a.txt")["lock"]["who"] == "nobody"


def test_what_an_ignore_file_lost(page):
    session = chat(page, page.shop)
    (page.shop / ".aiignore").write_text("keys/\n*.pem\n")
    page.ask("locks_switch", id=session["id"], on=True)
    (page.shop / ".aiignore").write_text("*.pem\n")
    time.sleep(1.1)
    view = page.ask("locks_view", id=session["id"])
    assert view["waiting"] == [{"file": ".aiignore", "gone": ["keys/"], "excepted": []}] and "keys/a.txt" in view["files"]
    view = page.ask("locks_accept", id=session["id"], file=".aiignore", keep=True)
    assert not view["waiting"] and "keys/a.txt" in view["files"] and any(row["rule"] == "keys/" and row["source"] == "user" for row in view["rules"])


def test_a_message_with_a_closed_file(page):
    page.settings.values.update(CLOUD)
    session = chat(page, page.shop)
    page.ask("locks_switch", id=session["id"], on=True)
    page.ask("locks_add", id=session["id"], paths=[".env"])
    with pytest.raises(ValueError, match="lockedFiles: .env"):
        page.send_message({"id": session["id"], "text": "look", "attachments": [".env"]})
    assert not session["messages"]  # nothing was sent, nothing is left behind
    page.send_message({"id": session["id"], "text": "look", "attachments": [".env"], "locks_agreed": True})
    engine = page.processes[session["id"]]
    told = [row for row in engine.written if row.get("type") == "send"][-1]
    assert told["locks_sent"] == [".env"] and told["attended"] is True
    assert engine.options["locks_enabled"] is True


def test_what_the_engine_tells(page):
    session = chat(page, page.shop)
    page.ask("locks_switch", id=session["id"], on=True)
    say(page, session)
    session["messages"][-1]["complete"] = False
    for number in range(2):
        page.receive(session["id"], {"type": "lock_cut", "payload": {"names": [".env"], "host": "api.example.com", "own": False}})
    page.receive(session["id"], {"type": "lock_event", "payload": {"result": "refused", "lock": ".env", "tool": "run_command", "target": "cat .env"}})
    page.receive(session["id"], {"type": "lock_read", "payload": {"names": [".env"]}})
    keys = [(block.get("key"), block.get("detail")) for message in session["messages"] for block in message.get("blocks") or []]
    assert keys == [("lockCut", ".env"), ("lockRefused", ".env · cat .env"), ("lockRead", ".env")]
    assert session["locks_read"] == [".env"]
    rows = page.ask("locks_journal", id=session["id"])["rows"]
    assert [row["result"] for row in rows] == ["refused", "cut", "cut"]


def test_a_closed_project(page):
    session, other = chat(page, page.shop), chat(page, page.other)
    page.settings.values.update(ollama_host="http://127.0.0.1:9/v1", model="house-model")
    page.ask("locks_switch", id=session["id"], on=True)
    before = say(page, session)
    assert "home" not in before.secrets
    view = page.ask("locks_home", id=session["id"], on=True, add="git.home.lan")
    assert view["home_lock"] == {"on": True, "hosts": ["git.home.lan"]} and page.ask("locks_view", id=session["id"], brief=True)["home"]
    engine = say(page, session)
    assert engine is not before  # a new engine: its commands go out by the closed project's ports
    assert engine.options["home_lock"] and engine.secrets["home"]["url"] and all(row["program"] for row in engine.options["proxies"])
    assert page.lock_desk.console(session["id"])[0]
    assert "home_lock" not in say(page, other).options and page.lock_desk.console(other["id"]) is None
    page.settings.values.update(CLOUD)
    with pytest.raises(ValueError, match="lockedProject"):
        page.send_message({"id": session["id"], "text": "go on", "model": "big-model"})
    page.ask("locks_home", id=session["id"], on=False)
    page.settings.values.update(ollama_host="http://127.0.0.1:9/v1", model="house-model")
    assert "home_lock" not in say(page, session).options
    page.forget_session(session["id"]) if hasattr(page, "forget_session") else page.lock_desk.forget(session["id"])
    assert session["id"] not in RELAY.guards


def test_a_folder_with_a_program(page):
    program(page)
    session = chat(page, page.shop)
    page.ask("locks_switch", id=session["id"], on=True)
    with pytest.raises(ValueError, match="lockHasProgram"):
        page.ask("locks_home", id=session["id"], on=True)


def test_switched_off_a_chat_starts_as_before(page):
    engine = say(page, chat(page, page.shop))
    assert engine.options["locks_enabled"] is False and "home_lock" not in engine.options and engine.written
