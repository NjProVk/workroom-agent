"""Actions shown once, kept and run by the app (sim_gui/shown_hub.py): the questions a run asks, wherever they are answered,
and what it remembers. The browser is stood in for; the real one is in tests/test_shown_browser.py."""
from __future__ import annotations

from datetime import datetime, timedelta
import json
import time

import pytest

from a_folder import what_is_in
from fake_server import Api
from sim_gui import shown_hub
from sim_gui.services import notifications, schedules, shown
from sim_gui.services.channels import Channel
from test_qt_bridge import FakeProcess, bridge_with_chat
from test_shown import SALT, place, visit

PICTURE = "data:image/jpeg;base64,/9j/AAAA"
PASSWORD = "Sunny-Harbor-91!"


class Browser:
    """What the app asks of the browser, and what it hears back: a site where every step works, unless a test says else."""

    def __init__(self):
        self.asked, self.finds, self.acts, self.checks, self.steps, self.on = [], {}, {}, {}, [], True

    def __call__(self, runtime, action="frame", arguments=None):
        self.asked.append((action, dict(arguments or {})))
        step = (arguments or {}).get("step") or {}
        if action == "state":
            return {"connected": True, "active": "tab"} if self.on else {"available": True, "connected": False, "tabs": []}  # as browser_server.py says it
        if action in {"record_start", "record_take", "record_stop"}:
            return {"on": action != "record_stop", "steps": self.steps}
        if action == "replay_seek":
            told = self.finds.get(step["n"])
            told = told(step) if callable(told) else told
            return told or {"state": "sure", "place": step["place"], "risky": bool(shown.risky(step)), "picture": PICTURE}
        if action == "replay_act":
            return self.acts.get(step["n"], {"ok": True})
        if action == "replay_check":
            told = self.checks.get(step["n"], {"done": True})
            return told(step) if callable(told) else told
        return {}

    def did(self, action):
        return [arguments for name, arguments in self.asked if name == action]


@pytest.fixture
def desk(tmp_path, monkeypatch):
    app, bridge, session = bridge_with_chat(tmp_path)
    browser, sent = Browser(), []
    monkeypatch.setattr(shown_hub, "relay_request", browser)
    monkeypatch.setattr(notifications, "send", lambda token, chat, text, **more: sent.append((text, more)) or {"ok": True, "message_id": len(sent)})
    bridge.processes[session["id"]] = FakeProcess()
    session["browser_connected"] = True
    hub = bridge.shown
    hub.PAUSE = 0.01
    hub.downloads = lambda: tmp_path / "Downloads"  # never the real one
    hub.app, hub.session, hub.browser, hub.sent = app, session, browser, sent
    yield hub
    hub.close()
    bridge.close()


def until(hub, check, seconds=8):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        hub.app.processEvents()
        found = check()
        if found:
            return found
        time.sleep(0.005)
    raise AssertionError("it did not come: " + json.dumps([hub.view(row) for row in hub.rows], ensure_ascii=False, default=str)[:1500])


def keep(hub, steps=None, **more):
    row = shown.begin(steps or visit(), [], SALT, datetime(2026, 12, 23, 21, 0))
    row.update(name="Invoice", **more)
    for step in row["steps"]:
        if (step.get("value") or {}).get("secret"):
            step["value"] = {"kind": "text", "text": "pass"}
    return hub.save(row)


def go(hub, row, **more):
    done = []
    hub.run(row["id"], chat=hub.session["id"], done=done.append, **more)
    return done


def asked(hub):
    return until(hub, lambda: hub.session.get("question"))


def answer(hub, words, **more):
    question = hub.session["question"]
    hub.bridge.request(json.dumps({"id": "a", "method": "answer", "args": {"id": hub.session["id"], "question_id": question["id"], "value": words, **more}}))


def whole(text):
    """A model's answer that does not come by pieces."""
    return {"headers": {"Content-Type": "application/json"}, "body": [(json.dumps({"choices": [{"message": {"role": "assistant", "content": text}}]}).encode(), 0)]}


def label(hub, key):
    return hub.bridge.settings.text(key)


# The recording ----------------------------------------------------------------------------------------------

def test_a_recording_ends_as_an_action_and_the_password_is_nowhere(desk, tmp_path):
    desk.bridge.lock_desk.secret_desk.save({"name": "Office", "kind": "password", "source": "kept", "value": PASSWORD})
    replies = []
    desk.bridge.response.connect(lambda raw: replies.append(json.loads(raw)))

    def page(action, **args):
        replies.clear()
        desk.bridge.request(json.dumps({"id": "r", "method": "shown", "args": {"action": action, **args}}))
        until(desk, lambda: replies)
        assert replies[0]["error"] is None, replies[0]["error"]
        return replies[0]["result"]
    page("record_start", chat=desk.session["id"])
    salt = desk.browser.did("record_start")[0]["salt"]
    import hashlib
    import hmac
    steps = visit()
    steps[2]["print"] = hmac.new(salt.encode(), PASSWORD.encode(), hashlib.sha256).hexdigest()
    desk.browser.steps = steps
    said = page("record_state", chat=desk.session["id"])
    assert said["on"] and [step["words"] for step in said["steps"]][1] == desk.bridge.settings.text("shownType").format(text='"maria@example.com"', place=desk.words.place(steps[1]["place"]))
    row = page("record_stop", chat=desk.session["id"])["action"]
    assert row["steps"][2]["value"]["kind"] == "secret" and "Office" in row["steps"][2]["words"]
    assert page("list")["actions"] == []  # nothing is kept until the person says so
    row = page("save", row={**row, "name": "Invoice"})["action"]
    assert [one["name"] for one in page("list")["actions"]] == ["Invoice"]
    files = [path for path in (tmp_path / "data").rglob("*") if PASSWORD.encode() in what_is_in(path)]
    assert files == [] and PASSWORD not in json.dumps(replies) and salt not in json.dumps(row)


# A run ------------------------------------------------------------------------------------------------------

def test_a_run_goes_through_the_steps_and_puts_the_file_where_it_belongs(desk, tmp_path):
    came = tmp_path / "invoice-1203.pdf"
    came.write_bytes(b"%PDF")
    desk.browser.checks[8] = {"done": True, "download": {"name": "invoice-1203.pdf", "path": str(came), "size": 4}}
    row = keep(desk, folder=str(tmp_path / "Invoices"))
    row["steps"][6]["value"] = {"kind": "date", "what": "month", "back": 1, "like": "November 2026", "was": {"y": 2026, "m": 11}}
    desk.save(row)
    done = go(desk, row)
    until(desk, lambda: done)
    assert done[0]["state"] == "done" and done[0]["files"] == [str(tmp_path / "Invoices" / "invoice-1203.pdf")]
    assert (tmp_path / "Invoices" / "invoice-1203.pdf").read_bytes() == b"%PDF"
    acts = desk.browser.did("replay_act")
    assert [one["step"]["n"] for one in acts] == [1, 2, 3, 4, 7, 8]  # what was put aside is not done
    y, m = shown.month_back(datetime.now(), 1)
    assert acts[4]["value"] == {"date": {"y": y, "m": m}, "text": ""}
    assert desk.browser.asked[-1][0] == "replay_close" and "question" not in desk.session
    [run] = desk.find(row["id"])["runs"]
    assert run["state"] == "done" and run["files"] == ["invoice-1203.pdf"] and run["seconds"] >= 0


def test_a_second_run_of_the_same_waits_its_turn_and_a_stopped_one_says_so(desk):
    desk.browser.finds[2] = {"state": "none"}
    row = keep(desk)
    done = go(desk, row)
    asked(desk)
    with pytest.raises(ValueError, match="running"):
        desk.run(row["id"], chat=desk.session["id"])
    desk.stop(row["id"])
    until(desk, lambda: done)
    assert done[0]["state"] == "stopped" and "question" not in desk.session and desk.browser.did("replay_close")


def changed(step):
    """The office made over: "Download" is "Save as" now, till the action knows it."""
    new = place("Save as", "link")
    same = step["place"]["name"] == "Save as"
    return {"state": "sure" if same else "unsure", "figure": 0.6, "place": new, "risky": False, "picture": PICTURE}


def test_the_site_has_changed_and_a_yes_is_remembered(desk):
    desk.browser.finds[8] = changed
    row = keep(desk)
    done = go(desk, row)
    question = asked(desk)
    assert "Save as" in question["message"] and "Download" in question["message"] and "8" not in question["options"]
    assert question["picture"] == PICTURE and question["options"][0] == label(desk, "shownYes")
    assert desk.view(desk.find(row["id"]))["run"]["asks"]["message"] == question["message"]  # and in the window of actions
    answer(desk, label(desk, "shownYes"))
    until(desk, lambda: done)
    assert done[0]["state"] == "done" and desk.browser.did("replay_act")[-1]["place"]["name"] == "Save as"
    kept = desk.find(row["id"])["steps"][7]
    assert kept["place"]["name"] == "Save as" and kept["was"] == ["Download"]
    done = go(desk, row)
    until(desk, lambda: done or desk.session.get("question"))
    assert done and done[0]["state"] == "done"  # not asked again
    assert not desk.bridge.processes[desk.session["id"]].written  # the chat's agent heard nothing of it


def test_a_no_leads_to_showing_it(desk):
    desk.browser.finds[8] = lambda step: {**changed(step), "place": {**changed(step)["place"], "name": step["place"]["name"] if step["place"]["name"] == "Export" else "Save as"},
                                          "state": "sure" if step["place"]["name"] == "Export" else "unsure"}
    row = keep(desk)
    done = go(desk, row)
    asked(desk)
    answer(desk, label(desk, "shownNo"))
    question = until(desk, lambda: (desk.session.get("question") or {}).get("on_page") and desk.session["question"])
    assert desk.browser.did("replay_show")  # its tab is the one in the panel now
    item = {**place("Export", "link"), "label": "link Export"}
    answer(desk, "here", points=[{"note": "", "url": "https://office.example/", "title": "", "items": [item]}])
    until(desk, lambda: done)
    assert done[0]["state"] == "done" and desk.find(row["id"])["steps"][7]["place"]["name"] == "Export"
    assert question["id"] != desk.session.get("question", {}).get("id")


def test_it_tries_by_itself_only_where_it_was_told_to_and_never_with_what_cannot_be_undone(desk):
    desk.browser.finds[8] = changed
    row = keep(desk, alone=True)
    done = go(desk, row)
    until(desk, lambda: done)
    assert done[0]["state"] == "done" and desk.find(row["id"])["steps"][7]["place"]["name"] == "Save as"
    assert "Save as" in desk.find(row["id"])["runs"][0]["note"]  # said, though not asked
    # The same switch on, and a step that pays.
    steps = visit()
    steps[7]["place"] = place("Pay")
    desk.browser.finds[8] = {"state": "unsure", "figure": 0.9, "place": place("Pay everything"), "risky": True, "picture": PICTURE}
    row = keep(desk, steps, alone=True)
    done = go(desk, row)
    question = asked(desk)
    assert not done and "Pay everything" in question["message"]
    desk.stop(row["id"])
    until(desk, lambda: done)


def test_what_cannot_be_undone_is_asked_about_every_time(desk):
    steps = visit()
    steps[7]["place"], steps[7]["effect"] = place("Delete"), {}
    row = keep(desk, steps, alone=True)
    for words, state, times in ((label(desk, "shownDoIt"), "done", 1), (label(desk, "shownStop"), "stopped", 1), (label(desk, "shownDoIt"), "done", 2)):
        done = go(desk, row)
        question = asked(desk)
        assert "Delete" in question["message"] and question["picture"] == PICTURE
        answer(desk, words)
        until(desk, lambda: done)
        assert done[0]["state"] == state and len([one for one in desk.browser.did("replay_act") if one["step"]["n"] == 8]) == times


def test_nobody_answers(desk):
    desk.WAIT = 0.2
    desk.browser.finds[8] = {"state": "none"}
    row = keep(desk)
    done = go(desk, row, by="schedule")
    until(desk, lambda: done)
    assert done[0]["state"] == "unanswered" and "question" not in desk.session
    assert desk.find(row["id"])["runs"][0]["step"] == 8  # how far it came


def test_the_answer_may_come_from_telegram_and_from_a_channel(desk, monkeypatch):
    bridge = desk.bridge
    monkeypatch.setattr(type(bridge.settings), "telegram_answers_ready", lambda self: True)
    monkeypatch.setattr(type(bridge.settings), "telegram_token", lambda self: "1:a")
    monkeypatch.setattr(bridge.replies, "watch", lambda *_: None)
    desk.browser.finds[8] = changed
    row = keep(desk)
    done = go(desk, row)
    asked(desk)
    until(desk, lambda: desk.sent)
    text, more = desk.sent[0]
    assert text.startswith(label(desk, "shownAsks").format(name="Invoice"))
    assert "Save as" in text and more["photo"].startswith(b"\xff\xd8\xff")  # with the picture of the place
    button = more["reply_markup"]["inline_keyboard"][0][0]
    assert button["text"] == label(desk, "shownYes")
    bridge.telegram_received({"button": button["callback_data"], "callback_id": "1", "message_id": 1})
    until(desk, lambda: done)
    assert done[0]["state"] == "done" and desk.find(row["id"])["steps"][7]["place"]["name"] == "Save as"

    # A channel of the user's own that answers.
    asks = []

    class Pigeon(Channel):
        kind, title, interactive, fields = "pigeon", "Pigeon", True, []

        def ask(self, card):
            asks.append(card)
            return ""

        def confirm(self, card, words, ref=""):
            pass
    monkeypatch.setattr(bridge.channels, "kinds", lambda: ({"pigeon": Pigeon}, []))
    bridge.settings.values["notify_channels"] = [{"id": "p1", "kind": "pigeon", "name": "Pigeon", "enabled": True, "events": ["question"], "background_only": False, "config": {}}]
    monkeypatch.setattr(type(bridge.settings), "telegram_answers_ready", lambda self: False)
    row = keep(desk)
    done = go(desk, row)
    asked(desk)
    card = until(desk, lambda: asks)[0]
    assert card.text.startswith(label(desk, "shownAsks").format(name="Invoice")) and card.extra["picture"] == PICTURE and card.choices[0][0] == label(desk, "shownYes")
    bridge.channels.answer(bridge.channels.cards[card.key], card.choices[-1][1], "Pigeon")
    until(desk, lambda: done)
    assert done[0]["state"] == "stopped"


def test_a_code_is_asked_for_and_kept_nowhere(desk):
    steps = visit()
    steps[2] = {**steps[2], "secret": "code", "place": place("Code", "field", "text")}
    row = desk.save({**shown.begin(steps, [], SALT), "name": "Code"})
    done = go(desk, row)
    question = asked(desk)
    assert "Code" in question["message"] and not question.get("at_computer") and question["secret"] == "code"
    answer(desk, "904412")
    until(desk, lambda: done)
    assert desk.browser.did("replay_act")[2]["value"] == {"text": "904412"}
    assert "904412" not in json.dumps([desk.rows, desk.session], default=str)
    # A password is for the computer alone: no phone and no channel is asked for it.
    row = desk.save({**shown.begin(visit(), [], SALT), "name": "Password"})
    go(desk, row)
    assert asked(desk)["at_computer"] is True
    desk.stop(row["id"])


def test_a_check_for_people_and_a_page_that_is_another(desk):
    seen = iter([{"state": "robot", "picture": PICTURE}])
    desk.browser.finds[4] = lambda step: next(seen, None)
    desk.browser.checks[4] = {"done": False, "why": "page", "url": "https://office.example/news", "title": "News"}
    desk.LOAD = 0.1
    row = keep(desk)
    done = go(desk, row)
    assert asked(desk)["message"] == label(desk, "shownRobot")
    answer(desk, label(desk, "shownReady"))
    question = until(desk, lambda: "News" in (desk.session.get("question") or {}).get("message", "") and desk.session["question"])
    assert question["options"] == [label(desk, "shownGoOn"), label(desk, "shownStop")]
    answer(desk, label(desk, "shownGoOn"))
    until(desk, lambda: done)
    assert done[0]["state"] == "done" and desk.find(row["id"])["steps"][3]["effect"]["url"] == "https://office.example/news"


def test_its_own_question_waits_while_the_agent_asks(desk):
    from sim_gui.services.store import apply_event
    desk.browser.finds[8] = changed
    apply_event(desk.session, {"type": "question", "payload": {"id": "agents", "kind": "text", "message": "Which file?"}})
    row = keep(desk)
    done = go(desk, row)
    until(desk, lambda: desk.view(desk.find(row["id"]))["run"].get("asks"))
    assert desk.session["question"]["id"] == "agents"
    # Answered in the window of actions all the same.
    desk.answer(row["id"], label(desk, "shownYes"))
    until(desk, lambda: done)
    assert done[0]["state"] == "done" and desk.session["question"]["id"] == "agents"


# By itself ----------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("name", ["बिल", "বিল", "straße", "счёт"])
def test_a_command_is_named_in_any_script(desk, monkeypatch, name):
    """Hindi and Bengali write vowels as marks of their own, which are no letters to a pattern."""
    row = keep(desk, command=name)
    assert desk.find(row["id"])["command"] == name
    monkeypatch.setattr(desk, "run", lambda identifier, data=None, by="person", chat="", done=None: identifier)
    assert desk.command(f"/{name} Globex") == {"id": row["id"], "name": "Invoice"}
    assert desk.save({**desk.find(row["id"]), "command": "\u093fx"})["command"] == ""  # a mark with no letter before it


def test_a_schedule_a_command_and_a_watcher_start_it(desk, monkeypatch):
    row = keep(desk, command="счёт", schedule={"repeat": "monthly", "day": 1, "time": "10:00", "enabled": True})
    started = []
    monkeypatch.setattr(desk, "run", lambda identifier, data=None, by="person", **more: started.append((identifier, data, by)))
    assert desk.command("/счёт Globex") == {"id": row["id"], "name": "Invoice"} and desk.command("/счета") is None and started == [(row["id"], {"1": "Globex"}, "person")]
    desk.since = datetime(2026, 12, 1)
    desk.find(row["id"])["schedule"]["created"] = "2026-12-02T00:00:00"
    desk.tick(datetime(2026, 12, 31, 23))
    assert len(started) == 1
    desk.tick(datetime(2027, 1, 1, 10, 1))
    desk.tick(datetime(2027, 1, 1, 10, 2))
    assert started[1:] == [(row["id"], None, "schedule")]
    # The clock ran ahead for a while and was put right: the day it was planned for is not passed over.
    desk.tick(datetime(2027, 6, 1, 10, 1))
    desk.tick(datetime(2027, 1, 2, 12))
    assert len(started) == 3
    desk.tick(datetime(2027, 2, 1, 10, 1))
    assert started.pop() == started.pop() == (row["id"], None, "schedule") and len(started) == 2
    # A command the person made themselves (Settings -> Commands) stays theirs.
    desk.bridge.settings.save({"custom_commands": [{"name": "review", "description": "", "text": "Review", "action": "send"}]})
    assert desk.save({**desk.find(row["id"]), "command": "review"})["command"] == ""
    desk.save({**desk.find(row["id"]), "command": "invoice"})
    desk.bridge.settings.save({"custom_commands": [{"name": "invoice", "description": "", "text": "Mine", "action": "send"}]})
    assert desk.command("/invoice") is None and len(started) == 2
    row = desk.save({**desk.find(row["id"]), "command": "goal"})  # the app's own
    assert row["command"] == ""


def test_an_action_switched_on_waits_for_its_next_hour(desk, monkeypatch):
    row = keep(desk, schedule={"repeat": "daily", "time": "10:00", "enabled": True})
    started = []
    monkeypatch.setattr(desk, "run", lambda identifier, *_data, **_more: started.append(identifier))
    today = datetime.now().replace(hour=9, minute=0, second=0, microsecond=0) + timedelta(days=1)
    desk.find(row["id"])["schedule"]["since"], desk.since = "", today
    # Everything planned was off at ten o'clock, and on again at eleven.
    desk.bridge.settings.save({"schedules_enabled": False})
    desk.tick(today.replace(hour=11))
    desk.bridge.settings.save({"schedules_enabled": True})
    desk.tick(today.replace(hour=11, second=20))
    assert started == []
    # The action itself given an hour that has passed.
    plan = desk.find(row["id"])["schedule"]
    monkeypatch.setattr(schedules, "datetime", type("Clock", (datetime,), {"now": classmethod(lambda _cls: today.replace(hour=12))}))
    desk.save({**desk.find(row["id"]), "schedule": {**plan, "time": "11:30"}})
    desk.tick(today.replace(hour=12, second=10))
    assert started == []
    desk.tick(today.replace(hour=11, minute=30, second=5) + timedelta(days=1))
    assert started == [row["id"]]


def test_without_an_open_browser_it_opens_its_own_and_closes_it(desk, monkeypatch):
    opened = []

    def start(session, options):
        opened.append(session["id"])
        desk.bridge.processes[session["id"]] = FakeProcess()
    monkeypatch.setattr(desk.bridge, "start_process", start)
    desk.bridge.settings.save({"use_mcp": True, "mcp_enabled": ["browser"]})
    row, done = keep(desk), []
    desk.run(row["id"], done=done.append, by="schedule")
    until(desk, lambda: done)
    chat = desk.find(row["id"])["chat"]
    assert done[0]["state"] == "done" and opened == [chat] and desk.bridge.sessions[chat]["title"] == "Invoice"
    assert ("close", {}) in desk.browser.asked and not desk.bridge.sessions[chat]["browser_connected"]
    # With the browser switched off in Settings it says what is missing.
    desk.bridge.settings.save({"mcp_enabled": []})
    with pytest.raises(ValueError, match="shownNoBrowser"):
        desk.run(row["id"])


# With a model -------------------------------------------------------------------------------------------------

def test_the_persons_words_clean_the_recording(desk):
    api = Api()
    try:
        desk.bridge.settings.save({"ollama_host": api.url, "api_provider": "llamacpp", "model": "desktop-fixture"})
        api.server.script = lambda request, number: whole('Here: {"name": "Last month\'s invoice", "drop": [{"step": 1, "why": "x"}, {"step": 4, "why": "an accidental click"}, {"step": 77}], '
                                                              '"change": [{"step": 7, "to": "last_month"}, {"step": 2, "to": "given", "name": "mail"}]}')
        row, done = keep(desk), []
        desk.bridge.run_task(lambda: desk.weigh(shown.clean(row), "downloaded the invoice of the last month"), lambda value, error: done.append((value, error)))
        until(desk, lambda: done)
        told, error = done[0]
        assert error is None
        assert told["name"] == "Last month's invoice" and told["steps"][3]["off"] == "model" and told["steps"][3]["why"] == "an accidental click"
        assert told["steps"][0]["off"] == ""  # the page it begins on cannot go
        assert told["steps"][6]["offer"] == {"kind": "date", "what": "month", "back": 1} and told["steps"][6]["value"]["kind"] == "text"  # offered: the person decides
        assert told["steps"][1]["offer"] == {"kind": "given", "name": "mail", "text": "maria@example.com"}
        asked = json.dumps(api.requests[-1], ensure_ascii=False)
        assert "downloaded the invoice" in asked and "maria@example.com" not in asked and "\"pass\"" not in asked  # what was typed stays here
    finally:
        api.close()


def test_what_goes_wrong_is_said_in_the_persons_language(desk, monkeypatch, tmp_path):
    """Every reason has a key of its own, and what stays among the runs is written in words."""
    from PySide6.QtWidgets import QFileDialog
    desk.bridge.settings.save({"language": "ru"})
    said = lambda key, **values: (key, label(desk, key).format(**values))  # noqa: E731

    def told(work):
        with pytest.raises(ValueError) as caught:
            work()
        return caught.value.told["key"], desk.words.why(caught.value)
    desk.browser.finds[8] = changed
    row = keep(desk, command="счёт")
    done = go(desk, row)
    asked(desk)
    assert told(lambda: desk.command("/счёт")) == said("shownAlready")
    desk.stop(row["id"])
    until(desk, lambda: done)
    assert told(lambda: desk.do("trust", {"id": "0" * 12})) == said("shownGone")
    assert told(lambda: desk.save({**row, "steps": [{**step, "off": "hand"} for step in row["steps"]]})) == said("shownNoSteps")
    for content in ("not JSON", '{"format": "another"}', '{"format": "workroom-action", "steps": [{"do": "fly"}]}'):
        file = tmp_path / "file.json"
        file.write_text(content, encoding="utf-8")
        monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_a, **_k: (str(file), ""))
        assert told(desk.bring) == said("shownNotAFile"), content
    # Its own reasons to fail, among its runs.
    steps = [dict(step) for step in row["steps"]]
    steps[1]["value"] = {"kind": "line", "path": str(tmp_path / "names.txt")}
    row = desk.save({**row, "steps": steps})
    done = go(desk, row)
    until(desk, lambda: done)
    assert done[0]["note"] == desk.find(row["id"])["runs"][0]["note"] == label(desk, "shownNoLine").format(name="names.txt")
    monkeypatch.setattr(shown_hub.time, "monotonic", lambda real=time.monotonic: real() + 1000 * len(desk.browser.did("state")))
    desk.browser.on = "starting"
    monkeypatch.setattr(shown_hub, "relay_request", lambda runtime, action="frame", arguments=None: desk.browser(runtime, action, arguments) and {"available": True, "starting": True})
    done = go(desk, keep(desk))
    until(desk, lambda: done)
    assert done[0]["state"] == "failed" and done[0]["note"] == label(desk, "shownNotStarted")


def test_a_model_that_does_not_answer_says_so(desk):
    desk.bridge.settings.save({"language": "ru", "api_provider": "llamacpp", "model": "desktop-fixture"})
    row = shown.clean(keep(desk))
    api = Api()
    try:
        desk.bridge.settings.save({"ollama_host": api.url})
        for answered, key, why in ((whole("I would rather not."), "shownModelWords", ""), ({"headers": {"Content-Type": "text/html"}, "body": [(b"<html>", 0)]}, "shownModelWords", ""), ({"status": 500, "body": [(b"{}", 0)]}, "shownModelAway", "HTTP 500")):
            api.server.script = lambda request, number, answered=answered: answered
            with pytest.raises(ValueError) as caught:
                desk.weigh(row, "")
            assert desk.words.why(caught.value) == label(desk, key).format(why=why)
    finally:
        api.close()
    with pytest.raises(ValueError) as caught:  # nobody is there
        desk.weigh(row, "")
    assert desk.words.why(caught.value).startswith(label(desk, "shownModelAway").partition("{")[0])


def test_a_strangers_action_runs_after_it_was_looked_at(desk):
    row = desk.save(shown.unpack(shown.pack({**shown.begin(visit(), [], SALT), "name": "Theirs"})))
    with pytest.raises(ValueError, match="shownLookFirst"):
        desk.run(row["id"], chat=desk.session["id"])
    assert desk.view(row)["addresses"] == ["office.example"]
    desk.trust(row["id"])
    done = go(desk, row)
    asked(desk)  # for the password that did not travel
    desk.stop(row["id"])
    until(desk, lambda: done)


def test_the_question_outlives_a_turn_of_the_chats_agent(desk, monkeypatch):
    """The person writes to the chat while an action waits there: the turn's end clears the chat's card, not the question."""
    told = []
    monkeypatch.setattr(desk.bridge, "question_to_user", lambda session, payload: told.append(payload["id"]))
    desk.browser.finds[8] = changed
    row = keep(desk)
    done = go(desk, row)
    first = asked(desk)["id"]
    desk.session.pop("question")
    assert asked(desk)["id"] == first and told == [first]  # it is there again, and the phone does not ring twice
    answer(desk, label(desk, "shownYes"))
    until(desk, lambda: done)
    assert done[0]["state"] == "done" and "question" not in desk.session


def test_a_turns_end_does_not_take_the_card_from_under_the_hands(desk):
    """The page draws the card anew when it goes, if only for a moment: a password half typed there would be lost."""
    desk.browser.finds[8] = changed
    row = keep(desk)
    done = go(desk, row)
    first, told, desk.bridge.visible = asked(desk)["id"], [], desk.session["id"]
    desk.bridge.changed.connect(lambda text: told.append(json.loads(text)))
    desk.bridge.receive(desk.session["id"], {"type": "turn_finished", "payload": {}})
    seen = [event["payload"] for event in told if event["type"] in {"session", "session_delta"}]
    assert seen and [(one.get("question") or {}).get("id") for one in seen] == [first] * len(seen)
    desk.stop(row["id"])
    until(desk, lambda: done)


@pytest.mark.parametrize("bulk", [False, True])
def test_a_deleted_chat_ends_what_goes_on_in_it(desk, bulk):
    desk.browser.finds[8] = changed
    row = keep(desk)
    done = go(desk, row)
    asked(desk)
    chat = desk.session["id"]
    if bulk:
        desk.bridge.request(json.dumps({"id": "d", "method": "session_bulk", "args": {"ids": [chat], "action": "trash"}}))
    else:
        desk.bridge.request(json.dumps({"id": "d", "method": "session_action", "args": {"id": chat, "action": "delete"}}))
    until(desk, lambda: done)
    assert chat not in desk.bridge.sessions and not desk.runs and done[0]["state"] == "stopped" and done[0]["step"] == 8
    [run] = desk.find(row["id"])["runs"]
    assert run["state"] == "stopped" and run["note"] == label(desk, "shownChatGone")  # why, for who did not mean the action


def test_an_engine_that_dies_ends_the_action(desk):
    desk.browser.finds[8] = changed
    row = keep(desk)
    done = go(desk, row)
    asked(desk)
    desk.bridge.receive(desk.session["id"], {"type": "worker_exit", "payload": {"code": 1}})
    until(desk, lambda: done)
    assert done[0]["state"] == "failed"
