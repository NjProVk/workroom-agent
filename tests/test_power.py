"""The computer stays awake while an agent works, and falls asleep or turns off once everything is done, when asked to (sim_gui/power.py)."""
from __future__ import annotations

import time

import pytest

from sim_gui.power import LEFT, Power, serves
from sim_gui.services import power as system
from test_frontend import page, preload  # noqa: F401 (fixture)
from test_retry_tray_icons import ENGINE, bridge_with_chat


def test_nothing_here_touches_the_computer_under_a_check():
    with pytest.raises(OSError):
        system.sleep()
    with pytest.raises(OSError):
        system.shut_down()
    held = system.Awake()
    held.set(True)
    assert held.on and held.process is None


def test_what_keeps_other_systems_awake(monkeypatch):
    monkeypatch.setattr(system.sys, "platform", "darwin")
    assert system.holder(42) == ["caffeinate", "-i", "-w", "42"]
    monkeypatch.setattr(system.sys, "platform", "linux")
    monkeypatch.setattr(system.shutil, "which", lambda name: "/usr/bin/" + name)
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "ubuntu:GNOME")
    assert system.holder(42)[:3] == ["gnome-session-inhibit", "--inhibit", "suspend"] and "kill -0 42" in system.holder(42)[-1]
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "KDE")
    assert system.holder(42)[:2] == ["systemd-inhibit", "--what=idle"]
    monkeypatch.setattr(system.shutil, "which", lambda name: None)
    assert system.holder(42) is None


@pytest.fixture()
def desk(tmp_path, monkeypatch):
    app, bridge, session = bridge_with_chat(tmp_path)
    did, told = [], []
    monkeypatch.setattr(system, "sleep", lambda: did.append("sleep"))
    monkeypatch.setattr(system, "shut_down", lambda: did.append("off"))
    monkeypatch.setattr(system, "battery", lambda: None)
    bridge.run_task = lambda work, done=None: done(*_run(work)) if done else work()
    bridge.notify = lambda kind, payload: told.append((kind, payload))
    bridge.notifier = lambda *said: did.append(said[1])
    yield bridge, session, bridge.power, did, told
    bridge.close()


def _run(work):
    try:
        return work(), None
    except OSError as error:
        return None, error


@pytest.mark.parametrize("said, more, server", [
    ("npm run dev", {}, True), ("python -m http.server 8000", {}, True), ("uvicorn app:api --reload", {}, True), ("npx vite", {}, True), ("docker compose up", {}, True), ("tail -f app.log", {}, True),
    ("npm run build", {}, False), ("npm run build:server", {}, False), ("pytest tests/server", {}, False), ("python train.py", {}, False), ("cargo test --watch", {}, False),
    ("node api.js", {"serves": True}, True), ("npm run dev", {"status": "completed"}, False)])
def test_a_server_is_told_from_work(said, more, server):
    assert serves({"label": said, "status": "running", **more}) is server


@ENGINE
def test_a_server_an_agent_has_left_does_not_keep_the_computer_on(desk, monkeypatch):
    bridge, session, power, did, _told = desk
    monkeypatch.setattr("sim_gui.power.LEFT", 0)
    session.update(background_running=2, background_tasks=[{"id": "a", "label": "npm run dev", "status": "running"}, {"id": "b", "label": "npm run build", "status": "running"}])
    power.choose("shutdown")
    power.look()
    assert power.awake.on and power.ends is None and bridge.at_work()
    session["background_tasks"][1]["status"], session["background_running"] = "completed", 1
    power.look()
    assert not power.awake.on and power.ends is not None, "the build is done, the server has no end"
    power.look()
    assert "off" in did


@ENGINE
def test_awake_while_something_works(desk, monkeypatch):
    bridge, session, power, _did, _told = desk
    power.look()
    assert not power.awake.on
    session["status"] = "running"
    power.look()
    assert power.awake.on
    # Waiting for the user is no work; a queue that begins at one in the morning needs the computer.
    session.update(status="waiting", question={"id": "q"})
    power.look()
    assert not power.awake.on
    bridge.queue.run.update(state="scheduled")
    power.look()
    assert power.awake.on
    monkeypatch.setattr(system, "battery", lambda: 20)
    power.look()
    assert not power.awake.on
    monkeypatch.setattr(system, "battery", lambda: 21)
    power.look()
    assert power.awake.on
    bridge.settings.values["keep_awake"] = False
    power.look()
    assert not power.awake.on
    bridge.queue.run.update(state="idle")


@ENGINE
def test_sleep_when_everything_is_done(desk):
    bridge, session, power, did, told = desk
    power.choose("sleep")
    power.look()
    assert power.ends is None, "nothing has been at work since it was asked for"
    session["status"] = "running"
    power.look()
    session["status"] = "idle"
    power.look()
    assert LEFT - 2 < power.ends - time.time() <= LEFT and told[-1][1]["after"] == "sleep" and len(did) == 1, "the notification of a window that is not in front"
    # Something begins meanwhile: the minute starts anew after it.
    session["status"] = "running"
    power.look()
    assert power.ends is None and power.after == "sleep"
    session["status"] = "idle"
    power.look()
    power.ends = time.time() - 1
    did.clear()
    power.look()
    assert did == ["sleep"] and (power.after, power.ends) == ("none", None), "once, and not every night"


@ENGINE
def test_off_not_while_a_question_waits_and_not_when_the_user_is_back(desk, monkeypatch):
    bridge, session, power, did, told = desk
    session["status"] = "running"
    power.choose("shutdown")
    session.update(status="waiting", question={"id": "q"})
    power.look()
    assert power.ends is None, "the question would be gone with the app"
    session.update(status="idle")
    session.pop("question")
    power.look()
    assert power.ends is not None
    monkeypatch.setattr(bridge, "start_process", lambda *_a: (_ for _ in ()).throw(RuntimeError("no engine here")))
    with pytest.raises(RuntimeError):
        bridge.send_message({"id": session["id"], "text": "one more thing"})
    assert (power.after, power.ends) == ("none", None)
    # Cancelled by its button; "now" does nothing when nothing is counted down.
    did.clear()
    power.action({"now": True})
    power.action({"after": "shutdown"})
    power.action({"now": True})
    assert did == []
    power.ends = time.time() + 30
    power.action({"now": True})
    assert did == ["off"]
    monkeypatch.setattr(system, "shut_down", lambda: (_ for _ in ()).throw(OSError("not allowed")))
    power.after, power.ends, session["status"] = "shutdown", time.time(), "idle"
    power.look()
    assert told[-1][0] == "power" and told[-1][1]["failed"] == "not allowed"
    with pytest.raises(ValueError):
        power.action({"after": "explode"})


def test_the_choice_and_the_last_minute_on_the_page(page):  # noqa: F811
    from test_interface_additions import setting
    page.set_default_timeout(8000)
    setting(page, task_queue=True)
    page.locator("#tasks-link").click()
    if page.locator('[data-action="tasks-tab"][data-tab="queue"]').count():
        page.locator('[data-action="tasks-tab"][data-tab="queue"]').first.click()
    options = page.locator(".power-options button")
    options.first.wait_for()
    assert options.all_inner_texts() == ["Ничего", "Усыпить", "Выключить"] and options.first.get_attribute("aria-pressed") == "true"
    options.nth(1).click()
    page.wait_for_function("document.querySelectorAll('.power-options button')[1].getAttribute('aria-pressed') === 'true'")
    page.evaluate("window.__fixture.send('power', { after: 'sleep', ends: Date.now() / 1000 + 48, done: 3 })")
    bar = page.locator("#power-bar")
    bar.wait_for()
    assert "Всё готово. Компьютер уснёт через 4" in bar.inner_text() and bar.locator(".btn").all_inner_texts() == ["Сейчас", "Отмена"]
    bar.locator('[data-action="power-cancel"]').click()
    page.wait_for_function("!document.querySelector('#power-bar') && document.querySelector('.power-options button').getAttribute('aria-pressed') === 'true'")
