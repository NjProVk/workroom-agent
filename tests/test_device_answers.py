"""Who may let a call go to the user's other machines: a person at this computer alone. The phone's page, Telegram, the
channels and a channel's own webhook tell of such a card and answer none, whichever gate asks: its yes is the call's
only one. A button that is there all the same, an old one or a forged one, answers nothing either."""
from __future__ import annotations

import time

import pytest

from sim_gui.services import notifications
from sim_gui.services.channels import Card, Reply
from test_branch_bulk_slots import FakeReplies
from test_phone import phone_app  # noqa: F401 (fixture)
from test_qt_bridge import FakeProcess, bridge_with_chat, spin_until

RUN = {"name": "machine_run", "args": {"command": "reboot", "on": ["web1"]}}


def card(kind, **more):
    return {"kind": kind, "message": "Run?", "view": {"title": "Run this command on your devices?", "rows": [["$", "reboot"], ["Devices", "web1"]], "notes": [],
                                                      "options": {}}, **more}


# About a call to another machine: by the card's own kind, as the gate before such calls marks it, or by the tool's name.
HERE = [card("machine"), card("machine_add"), card("secret_use", at_computer=True, call={"name": "use_tool", "args": {}}),
        *(card(kind, call=RUN) for kind in ("lock_net", "program", "secret_use", "trifecta", "tool_confirm")), card("program", call={**RUN, "name": "pilot__machine_copy_2"})]
AFAR = [card("program", call={"name": "run_command", "args": {"cmd_command": "nmap example.com"}}), card("tool_confirm")]


def ask(bridge, session, number, question):
    """The engine asks, and what is delivered to it is counted from here."""
    process = bridge.processes[session["id"]] = FakeProcess()
    session["status"] = "running"
    bridge.receive(session["id"], {"type": "question", "payload": {"id": f"q{number}", **question}})
    return f"q{number}", lambda: [row["value"] for row in process.written if row["type"] == "answer"]


def test_the_phones_page(phone_app):  # noqa: F811
    _app, bridge, session, _port, call, pair = phone_app
    key, sid = pair(), session["id"]
    for number, question in enumerate([*HERE, *AFAR]):
        here = question in HERE
        identifier, answers = ask(bridge, session, number, question)
        shown = call("GET", "/api/chat?id=" + sid, cookie=key)["json"]["question"]
        assert shown["local_only"] is here and ["Devices", "web1"] in shown["rows"], question
        told = call("POST", "/api/answer", {"id": sid, "question": identifier, "value": "y"}, cookie=key)
        assert (told["status"], answers()) == ((403, []) if here else (200, ["y"])), question
        assert not here or "за компьютером" in told["json"]["error"]


def test_words_are_no_yes(monkeypatch):
    """A typed answer may come from the phone: whatever it says, it lets no call go. A card's yes does."""
    from types import SimpleNamespace
    from agent_sim.core.tool_control import ToolCallControl, _current_tool_call
    from sim_gui.engine import worker as engine
    from sim_gui.engine.device_tools import DeviceGate
    worker, call = engine.Worker(), ToolCallControl("call-1", "machine_run", None)
    worker.device_gate = gate = DeviceGate(worker)
    gate.rows, call.on_machines = {"m-1": {"id": "m-1", "name": "web1"}}, SimpleNamespace(name="machine_run", args={"command": "reboot", "on": ["m-1"]}, agreed=False)
    told = []

    def emit(kind, payload=None):
        if kind == "question":
            told.append(payload)
            worker.pending[payload["id"]]["value"] = "y"
            worker.pending[payload["id"]]["event"].set()
    monkeypatch.setattr(engine, "emit", emit)
    token = _current_tool_call.set(call)
    try:
        assert worker.question("text", "Why not?") == "y" and not call.on_machines.agreed
        assert worker.question("program", "Let it out?\n\ny — run once · n — refuse") == "y" and call.on_machines.agreed
    finally:
        _current_tool_call.reset(token)
    assert not told[0].get("at_computer") and told[1]["at_computer"] is True and ["Devices", "web1"] in told[1]["view"]["rows"]


@pytest.fixture
def chat(tmp_path, monkeypatch):
    app, bridge, session = bridge_with_chat(tmp_path, {"language": "en", "notifications_enabled": True, "telegram_chat_id": "42", "telegram_token": "123456789:" + "E" * 35})
    bridge.qt, bridge.replies, bridge.window_focused, bridge.sent, bridge.toasts = app, FakeReplies(), False, [], []

    def send(token, chat, text, fmt="text", silent=False, **extra):
        bridge.sent.append({"text": text, **extra})
        return {"ok": True, "message_id": 100 + len(bridge.sent)}
    monkeypatch.setattr(notifications, "send", send)
    monkeypatch.setattr(notifications, "answer_button", lambda token, callback, text="": bridge.toasts.append(text) or {"ok": True})
    monkeypatch.setattr(notifications, "clear_buttons", lambda *_: {"ok": True})
    yield bridge, session
    bridge.close()


def test_telegram(chat):
    bridge, session = chat
    for number, question in enumerate([*HERE, *AFAR]):
        here, count = question in HERE, len(bridge.sent)
        identifier, answers = ask(bridge, session, number, question)
        # The word on the question before this one ("Approved") may come later than this card.
        card = lambda: next((row for row in bridge.sent[count:] if "$: reboot" in row["text"]), None)  # noqa: E731
        spin_until(bridge.qt, card, timeout=5)
        told = card()
        assert "$: reboot" in told["text"] and "Devices: web1" in told["text"], question
        assert (not told.get("reply_markup"), "at the computer" in told["text"]) == (here, here), question
        # A button of an earlier version of the app, or one made up, and a reply in words.
        bridge.telegram_buttons["old"] = {"sid": session["id"], "qid": identifier, "choices": None, "message_id": 7}
        bridge.telegram_received({"text": "y", "message_id": 8, "reply_to": 100 + len(bridge.sent)})
        assert answers() == [], question
        bridge.telegram_received({"button": "a:old:y", "callback_id": "c", "message_id": 7})
        assert answers() == ([] if here else ["y"]), question
        if here:
            spin_until(bridge.qt, lambda: bridge.toasts, timeout=5)
            assert "at the computer" in bridge.toasts[-1]
        bridge.toasts.clear()


def test_the_channels_and_their_webhook(chat):
    bridge, session = chat
    channels, sent = bridge.channels, []
    channels.rows = lambda: [{"id": "phone", "name": "Phone", "kind": "ntfy", "enabled": True, "events": ["approval"], "config": {}}]
    channels.send = lambda row, note, card=False: sent.append((note, card))
    channels.start_listener, channels.confirm, channels.say = lambda row: None, lambda *_: None, lambda row, words: sent.append((words, False))
    for number, question in enumerate([*HERE, *AFAR]):
        here = question in HERE
        for way in ("reply", "webhook"):
            sent.clear()
            identifier, answers = ask(bridge, session, f"{number}{way}", question)
            (note, with_buttons), = sent
            assert (with_buttons, "at the computer" in note.text) == (not here, here) and "Devices: web1" in note.text, question
            old = Card("approval", "T", "Run?", key="ab12", choices=[("Approve", "y"), ("Deny", "n")], answer_token="token")
            channels.cards = {"ab12": {"sid": session["id"], "qid": identifier, "card": old, "sent": {"phone": "r"}, "created": time.time()}}
            if way == "reply":
                channels.on_reply(("phone", Reply(key="ab12", token="token", value="y")))
            else:
                told = channels.answer_by_token("token", "y")
                assert told["ok"] is not here and (not here or "at the computer" in told["error"]), question
            assert answers() == ([] if here else ["y"]), (way, question)
