"""Settings -> Devices on the app's side (sim_gui/device_host.py) with the real hub of machine-pilot, a process of
its own, and the real program for the other machines, all on 127.0.0.1 and in folders of the test."""
from __future__ import annotations

import json
import os
import socket
import sys
import threading
import time
from types import SimpleNamespace

import pytest

from sim_gui.services import machine_pilot
from test_qt_bridge import bridge_with_chat, spin_until

pytestmark = pytest.mark.skipif(not machine_pilot.available(), reason="machine-pilot's own packages are not installed (setup installs them)")


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


@pytest.fixture
def app(tmp_path, monkeypatch):
    _client, device = machine_pilot.load()
    monkeypatch.setenv(device.HOME_VARIABLE, str(tmp_path / "pilot"))
    hub = tmp_path / "pilot" / "hub"
    hub.mkdir(parents=True)
    (hub / "config.json").write_text(json.dumps({"listen": "127.0.0.1", "port": free_port(), "name": "DESK"}), encoding="utf-8")
    qt, bridge, _chat = bridge_with_chat(tmp_path)
    bridge.qt, bridge.told, bridge.answers = qt, [], {}
    bridge.changed.connect(lambda raw: bridge.told.append(json.loads(raw)))
    bridge.response.connect(lambda raw: bridge.answers.update({json.loads(raw)["id"]: json.loads(raw)}))
    bridge.hub_file = hub / "hub.json"
    yield bridge
    bridge.close()


def ask(app, action, wait=60, **args):
    """A request of the page's, and what it was answered."""
    number = f"d{time.monotonic_ns()}"
    app.request(json.dumps({"id": number, "method": "devices", "args": {"action": action, **args}}))
    spin_until(app.qt, lambda: number in app.answers, wait)
    answer = app.answers.pop(number)
    assert answer["error"] is None, answer["error"]
    return answer["result"]


def seen(app, holds, wait=40):
    """What the page shows, once this holds."""
    spin_until(app.qt, lambda: holds(app.devices.view()), wait)
    return app.devices.view()


def switch_on(app):
    ask(app, "enable", on=True)
    return seen(app, lambda view: view["state"] == "on")


class Other:
    """Another machine: the real program with somebody at it, who says yes or no."""

    def __init__(self, tmp_path, monkeypatch, app, name="laptop", answer="y"):
        _client, self.module = machine_pilot.load()
        self.lines, self.questions = [], []
        other = self

        class Someone(self.module.Person):
            def present(self):
                return True

            def say(self, text=""):
                other.lines.append(text)

            tell = say

            def ask(self, question, interrupted):
                other.questions.append(question)
                return answer() if callable(answer) else answer
        with monkeypatch.context() as patch:
            patch.setenv(self.module.HOME_VARIABLE, str(tmp_path / name))
            port = json.loads((app.hub_file.parent / "config.json").read_text(encoding="utf-8"))["port"]
            self.device = self.module.Device(person=Someone(), hub=f"127.0.0.1:{port}", name=name)
        self.threads = []

    def run(self, work):
        thread = threading.Thread(target=self._quietly, args=(work,), daemon=True)
        self.threads.append(thread)
        thread.start()
        return self

    def _quietly(self, work):
        try:
            work()
        except self.module.PairError as exc:
            self.lines.append(str(exc))

    def close(self):
        self.device.stop()
        for thread in self.threads:
            thread.join(10)


@pytest.fixture
def other(tmp_path, monkeypatch, app):
    made = []

    def make(name="laptop", answer="y"):
        made.append(Other(tmp_path, monkeypatch, app, name, answer))
        return made[-1]
    yield make
    for one in made:
        one.close()


def by_line(app, other, name="laptop"):
    """A machine added by a line, and connected."""
    line = ask(app, "line")["line"]["text"]
    machine = other(name)
    machine.run(lambda: (machine.device.pair_by_line(line), machine.device.serve()))
    view = seen(app, lambda view: any(row["online"] and row["name"] == name for row in view["machines"]))
    return machine, next(row for row in view["machines"] if row["name"] == name)


def test_off_as_it_comes_nothing_is_started(app):
    view = ask(app, "state")
    assert view["on"] is False and view["state"] == "off" and view["machines"] == []
    assert not app.hub_file.exists() and app.devices.following is None
    assert ask(app, "open")["trouble"]["reason"] == "off"


def test_switched_on_the_hub_runs_and_nothing_listens_yet(app):
    view = switch_on(app)
    assert view["hub"]["name"] == "DESK" and view["hub"]["listening"] == [] and view["hub"]["others"] == []
    assert app.settings.values["devices_enabled"] is True
    pid = json.loads(app.hub_file.read_text(encoding="utf-8"))["pid"]
    ask(app, "enable", on=False)
    assert app.devices.view()["state"] == "off"
    spin_until(app.qt, lambda: not app.hub_file.exists())  # nobody else used it
    assert pid


def test_a_machine_of_this_network_is_added_by_six_digits(app, other):
    switch_on(app)
    view = ask(app, "open")
    assert view["window_until"] > time.time() + 60 and view["hub"]["listening"] == ["127.0.0.1"]
    laptop = other()
    laptop.run(lambda: (laptop.device.pair_by_digits(), laptop.device.serve()))
    view = seen(app, lambda view: view["requests"])
    (request,) = view["requests"]
    assert request["how"] == "digits" and request["name"] == "laptop" and len(request["digits"]) == 7
    assert any(request["digits"] in question for question in [*laptop.questions, *laptop.lines])
    ask(app, "answer", request=request["id"], yes=True, name="maria-pc", labels=["home"])
    view = seen(app, lambda view: view["machines"] and view["machines"][0]["online"])
    (row,) = view["machines"]
    assert (row["name"], row["labels"], row["kind"], row["state"], row["trust"]) == ("maria-pc", ["home"], "device", "online", "ask")
    assert row["system"] and row["user"] and not view["requests"]
    assert any(told.get("type") == "devices" and (told["payload"].get("news") or {}).get("added") == "maria-pc" for told in app.told)


def test_a_no_on_the_other_side_is_told(app, other):
    switch_on(app)
    ask(app, "open")
    thought = threading.Event()
    laptop = other(answer=lambda: "n" if thought.wait(30) else "")
    laptop.run(laptop.device.pair_by_digits)
    (request,) = seen(app, lambda view: view["requests"])["requests"]
    assert ask(app, "answer", request=request["id"], yes=True)["requests"][0]["answered"] is True  # and now the other side
    thought.set()
    view = seen(app, lambda view: view["failed"])
    assert view["failed"]["reason"] == "refused_there" and view["failed"]["name"] == "laptop" and view["machines"] == []
    assert ask(app, "dismiss")["failed"] is None


def test_a_line_adds_a_machine_and_has_a_code_for_a_phone(app, other):
    switch_on(app)
    line = ask(app, "line")["line"]
    assert line["text"].startswith("mp1:") and line["until"] > time.time() + 500
    assert line["commands"]["windows"] == f"uvx machine-pilot-device pair {line['text']}"
    assert all(len(rows) == len(rows[0]) for rows in line["qr"].values()) and set(line["qr"]) == {"android", "ios"}
    _laptop, row = by_line(app, other)
    assert row["how"] == "line"
    assert app.devices.view()["line"] is None  # it is good for one


def test_who_comes_by_a_line_is_told_and_the_line_is_used_up(app, other):
    switch_on(app)
    by_line(app, other)
    by_line(app, other, "nas")  # not the first machine of the list
    assert app.devices.view()["line"] is None
    news = [told["payload"]["news"] for told in app.told if told.get("type") == "devices" and told["payload"].get("news")]
    assert news == [{"added": "laptop", "line": True}, {"added": "nas", "line": True}]


def engine(app, kind, wait=60, **payload):
    """What a chat's engine is told when it asks the app."""
    (sid,), told = app.sessions, []
    app.processes[sid] = SimpleNamespace(write=told.append, alive=lambda: False, shutdown=lambda *_: None, stop_later=lambda *_: None)
    try:
        app.receive(sid, {"type": kind, "payload": {"id": "q1", **payload}})
        spin_until(app.qt, lambda: told, wait)
    finally:
        app.processes.pop(sid)
    assert told[0]["type"] == "answer" and told[0]["id"] == "q1"
    return told[0]["value"]


def test_a_chats_gate_hears_of_the_machines_and_answers_for_a_new_one(app, other):
    assert "off" in engine(app, "device_rows")["error"]
    switch_on(app)
    _laptop, row = by_line(app, other)
    told = engine(app, "device_rows")
    assert [(one["id"], one["name"], one["state"], one["trust"]) for one in told["machines"]] == [(row["id"], "laptop", "online", "ask")]
    assert told["requests"] == [] and told["port"] and not told["window_until"]
    assert app.program_hub.machines() == [{"id": row["id"], "name": "laptop", "system": row["system"], "online": True}]
    ask(app, "open")
    nas = other("nas")
    nas.run(lambda: (nas.device.pair_by_digits(), nas.device.serve()))
    seen(app, lambda view: view["requests"])
    (request,) = engine(app, "device_rows")["requests"]
    assert (request["how"], request["machine"], request["address"]) == ("digits", "nas", "127.0.0.1") and len(request["digits"]) == 7
    added = engine(app, "device_answer", request=request["id"], yes=True, name="storage", labels=["home"])
    assert (added["machine"]["name"], added["machine"]["labels"]) == ("storage", ["home"]) and added["machine"]["system"]
    assert engine(app, "device_answer", request=request["id"], yes=True)["error"]  # it is answered


def test_the_chats_own_servers_are_not_others(app):
    switch_on(app)
    status = {"clients": [{"name": "Workroom Agent", "pid": 1}, {"name": "claude-code", "pid": 2}, {"name": "", "pid": 3}]}
    assert app.devices.others(status) == ["claude-code"]


@pytest.mark.parametrize("typed,name", [("win_laptop мой ноутбук", "win_laptop-мой-ноутбук"), ("  Мой ПК  ", "Мой-ПК"), ("nas (дом)!", "nas-дом"), ("web1.example", "web1.example"), ("", ""), ("  ", ""),
                                        ("очень длинное имя для совсем обычного ноутбука дома", "очень-длинное-имя-для-совсем-обычного-но")])
def test_a_name_is_typed_as_people_write_it(typed, name):
    """The hub takes names of one word; whoever types two is not sent back for it."""
    from sim_gui.device_host import spelled
    assert spelled(typed) == name


def test_names_labels_trust_and_the_end_of_a_machine(app, other):
    switch_on(app)
    _laptop, row = by_line(app, other)
    view = ask(app, "change", id=row["id"], name="build-1", labels=["linux", "ci"], trust="full")
    (row,) = view["machines"]
    assert (row["name"], row["labels"], row["trust"]) == ("build-1", ["linux", "ci"], "full")
    assert app.settings.values["device_trust"] == {row["id"]: "full"}
    assert ask(app, "change", id=row["id"], labels=["ci"], trust="ask")["machines"][0]["labels"] == ["ci"]
    assert app.settings.values["device_trust"] == {}
    wrong = ask(app, "change", id=row["id"], name="all")
    assert wrong["trouble"]["text"] and wrong["machines"][0]["name"] == "build-1"
    assert app.devices.known() == [{"id": row["id"], "name": "build-1", "system": row["system"], "online": True}]
    entries = ask(app, "journal")["entries"]
    assert entries[0]["at"] >= entries[-1]["at"] and {"add", "rename", "label"} <= {entry["action"] for entry in entries}
    assert all(entry["by"] == "Workroom Agent" for entry in entries if entry["action"] == "rename")
    ask(app, "change", id=row["id"], trust="full")
    assert ask(app, "remove", id=row["id"])["machines"] == [] and app.settings.values["device_trust"] == {}


def test_a_machine_is_switched_off_and_on(app, other):
    switch_on(app)
    _laptop, row = by_line(app, other)
    (off,) = ask(app, "switch", id=row["id"], on=False)["machines"]
    assert off["state"] == "off" and app.devices.for_engine()["machines"][0]["state"] == "off"
    assert ask(app, "try", id=row["id"])["tried"]["trouble"]["reason"] == "off"
    (on,) = ask(app, "switch", id=row["id"], on=True)["machines"]
    assert on["state"] == "online"  # a paired one was there all the while


def test_a_server_that_does_not_let_us_in_says_so_by_a_name(app, tmp_path):
    told = "import sys; sys.exit(sys.stderr.write('maria@web1: Permission denied (publickey).\\n') and 255)"
    if sys.platform == "win32":
        ssh = tmp_path / "ssh.cmd"
        ssh.write_text(f'@"{sys.executable}" -c "{told}"\n', encoding="utf-8")
    else:
        ssh = tmp_path / "ssh"
        ssh.write_text(f"#!/bin/sh\nexec '{sys.executable}' -c \"{told}\"\n", encoding="utf-8")
        ssh.chmod(0o755)
    config = json.loads((app.hub_file.parent / "config.json").read_text(encoding="utf-8"))
    (app.hub_file.parent / "config.json").write_text(json.dumps({**config, "ssh": str(ssh)}), encoding="utf-8")
    switch_on(app)
    assert ask(app, "server", target="maria@web1", labels=["web"])["trying"]["target"] == "maria@web1"
    failed = seen(app, lambda view: view["failed"])["failed"]
    assert failed["reason"] == "not_let_in" and failed["name"] == "maria@web1" and "Permission denied" in failed["words"]
    assert app.devices.view()["trying"] is None and app.devices.view()["machines"] == []


def test_a_hub_that_dies_is_back_with_its_machines(app, other):
    switch_on(app)
    _laptop, row = by_line(app, other)
    first = json.loads(app.hub_file.read_text(encoding="utf-8"))["pid"]
    os.kill(first, 9)
    spin_until(app.qt, lambda: app.hub_file.exists() and json.loads(app.hub_file.read_text(encoding="utf-8") or "{}").get("pid") not in (None, first), 40)
    view = seen(app, lambda view: view["state"] == "on" and [one for one in view["machines"] if one["online"]])
    assert view["machines"][0]["id"] == row["id"]


def test_the_port_and_the_name_are_the_hubs_own(app):
    switch_on(app)
    port = free_port()
    view = ask(app, "config", values={"port": str(port), "name": "STUDIO"})
    assert (view["hub"]["port"], view["hub"]["name"], view["hub"]["listen"]) == (port, "STUDIO", "127.0.0.1")
    assert ask(app, "config", values={"port": "99999"})["trouble"]["text"]
    assert "127.0.0.1" not in ask(app, "connection")["addresses"]
    report = ask(app, "examine", wait=90)["report"]
    assert report and all(set(row) == {"state", "text", "advice"} for row in report)
