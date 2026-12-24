"""A watcher against what a computer does to it: a damaged file, a full disk, a clock that jumped, a site that is silent while
the app closes, a slow one beside other work, and a folder its owner wants to rename."""
import json
import os
import sys
import threading
import time

import pytest

from sim_gui import watch_hub, watch_steps
from sim_gui.services import watchers
from sim_gui.services.watch_sources import Context, Trouble, read
from test_qt_bridge import FakeProcess, spin_until
from test_watch_hub import Site, ask, coin, lines, price, see, settled, site, started, watch_hub_token, world  # noqa: F401 (fixtures)


# Closing -----------------------------------------------------------------------------------------------------------
def test_the_app_closes_whatever_file_of_a_watcher_cannot_be_written(world, site, monkeypatch):  # noqa: F811
    for name in ("One", "Two"):
        world.hub.save(coin(site, name=name))
    settled(world)
    engine = world.bridge.processes[world.session["id"]] = FakeProcess()
    ended, tried = [], []
    engine.shutdown = lambda: ended.append(True)

    def full(path, *_args, **_more):
        tried.append(path.name)
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(watch_hub, "atomic_json", full)
    world.bridge.close()
    assert ended and len(set(tried)) == 3  # each of them was tried: the note of the app and both watchers
    monkeypatch.setattr(world.bridge, "close", lambda: None)


def test_a_look_goes_on_when_its_journal_cannot_be_written(world, site, monkeypatch):  # noqa: F811
    row = started(world, site)

    def busy(*_args, **_more):
        raise PermissionError(13, "in use")
    monkeypatch.setattr(watch_hub, "atomic_json", busy)
    see(world, row, price(80000))
    world.hub.tick(time.time() + 900)
    settled(world)
    assert "event" in lines(world, row) and sum(event["type"] == "watch_told" for event in world.told) == 1


@pytest.mark.parametrize("kind", ["json", "page", "feed", "alive"])
def test_a_silent_site_holds_nobody_once_the_app_closes(site, kind):  # noqa: F811
    site.delay = 20
    context = Context()
    threading.Timer(0.5, context.stop.set).start()
    began = time.monotonic()
    with pytest.raises(Trouble) as caught:
        read({"kind": kind, "local": True, "path": "", "place": {}}, site.url + "/coin", context)
    assert caught.value.code == "closing" and time.monotonic() - began < 3


def test_a_server_of_mcp_and_a_page_in_chrome_are_left_at_once_too(tmp_path, monkeypatch):
    from sim_gui.services import mcp
    from sim_gui.services.watch_sources import render
    slow = tmp_path / "slow.py"
    slow.write_text("import time\ntime.sleep(60)\n", encoding="utf-8")
    context = Context(servers={"slow": {"transport": "stdio", "command": sys.executable, "args": [str(slow)]}})
    threading.Timer(0.5, context.stop.set).start()
    began = time.monotonic()
    with pytest.raises(Trouble) as caught:
        read({"kind": "mcp", "server": "slow", "tool": "x", "args": {}}, "", context)
    assert caught.value.code == "closing" and time.monotonic() - began < 8
    monkeypatch.setattr(mcp, "bundled_servers", lambda *_args, **_more: {"network": {"command": sys.executable, "args": [str(slow)], "env": {}}})
    monkeypatch.setattr(render, "__file__", str(slow))
    stop = threading.Event()
    threading.Timer(0.5, stop.set).start()
    began = time.monotonic()
    with pytest.raises(Trouble) as caught:
        render.drawn("https://far.example/", False, {"web_render": True}, stop=stop)
    assert caught.value.code == "closing" and time.monotonic() - began < 8


def test_closing_does_not_wait_for_a_slow_look(world, site, monkeypatch):  # noqa: F811
    site.delay = 20
    world.hub.save(coin(site))
    spin_until(world.app, lambda: site.asked)
    began = time.monotonic()
    world.bridge.close()
    assert time.monotonic() - began < 5
    monkeypatch.setattr(world.bridge, "close", lambda: None)
    assert all(thread.daemon for thread in threading.enumerate() if thread.name.startswith("watch"))


def test_slow_looks_do_not_stand_in_the_way_of_other_work(world, site):  # noqa: F811
    site.delay = 4
    world.bridge.pool.setMaxThreadCount(2)
    for number in range(2):
        world.hub.save(coin(site, name=f"Slow {number}"))
    spin_until(world.app, lambda: site.now == 2)
    done, began = [], time.monotonic()
    world.bridge.run_task(lambda: 1, lambda *_: done.append(1))
    spin_until(world.app, lambda: done)
    assert time.monotonic() - began < 1


# What is on the disk -------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("damage", [b"", b"\0" * 400, b'[{"id": "half', b'{"rows": 1}'])
def test_a_damaged_file_gives_way_to_its_copy_is_kept_and_told(world, site, damage):  # noqa: F811
    for name in ("One", "Two"):
        world.hub.save(coin(site, name=name, paused=True))
    folder = world.bridge.settings.directory
    (folder / "watchers.json").write_bytes(damage)
    again = watch_hub.WatchHub(world.bridge)
    assert [row["name"] for row in again.rows] == ["One"]  # the copy is one change behind
    kept, = folder.glob("watchers.damaged-*.json")
    assert kept.read_bytes() == damage and again.view()["damaged"] == {"file": kept.name, "left": 1} and again.view()["unseen"] == 1
    assert json.loads((folder / "watchers.json").read_text(encoding="utf-8")) == again.rows
    again.request(None, {"action": "understood"})
    assert again.view()["damaged"] is None


def test_a_first_start_and_an_empty_list_are_no_damage(world, site):  # noqa: F811
    assert world.hub.view()["damaged"] is None
    row = world.hub.save(coin(site, paused=True))
    world.hub.remove(row["id"])
    assert watch_hub.WatchHub(world.bridge).view()["damaged"] is None


# The clock ---------------------------------------------------------------------------------------------------------------------
def test_a_clock_that_ran_ahead_and_came_back_silences_nobody(world, site, monkeypatch):  # noqa: F811
    class Clock:
        ahead = 40 * 86400

        def __getattr__(self, name):
            return getattr(time, name)

        def time(self):
            return time.time() + self.ahead
    clock = Clock()
    for module in (watch_hub, watch_steps):
        monkeypatch.setattr(module, "time", clock)
    row = started(world, site)
    state = world.hub.state(row["id"])
    state["later"] = [{"at": clock.time() + 900, "to": "", "text": "x", "of": 0}]
    world.hub.tick()
    clock.ahead = 0
    looks = len(site.asked)
    world.hub.tick()
    settled(world)
    assert len(site.asked) == looks + 1 and 0 < state["next"] - time.time() <= 301
    world.hub.tick(time.time() + 20)
    settled(world)
    assert len(site.asked) == looks + 1 and not state["later"]  # once, and then as ever
    assert json.loads((world.hub.folder / "alive.json").read_text(encoding="utf-8"))["at"] < time.time() + 60


# A folder -----------------------------------------------------------------------------------------------------------------------------
def test_the_folder_above_can_be_renamed_and_a_file_is_met_within_a_minute(world):  # noqa: F811
    above = world.folder / "Project"
    place = above / "in"
    place.mkdir(parents=True)
    row = world.hub.save({"name": "Bills", "source": {"kind": "folder", "folder": str(place)}, "when": [{"is": "new"}], "do": [{"do": "app"}], "every": 5})
    settled(world)
    assert row["every"] == 1 and world.hub.save({**row, "id": "", "source": {**row["source"], "deep": True}})["every"] == 5
    settled(world)
    above.rename(world.folder / "Moved")
    (world.folder / "Moved").rename(above)
    (place / "bill.pdf").write_text("x", encoding="utf-8")
    os.utime(place / "bill.pdf", (time.time() - 60,) * 2)
    world.hub.tick(time.time() + 61)
    settled(world)
    assert lines(world, row)[-1] == "event"


# Telegram ------------------------------------------------------------------------------------------------------------------------------
def test_telegram_is_asked_only_while_there_are_buttons(world, site, monkeypatch):  # noqa: F811
    sent, cleared, asked = [], [], []
    monkeypatch.setattr(watch_steps.notifications, "send", lambda token, chat, text, **more: sent.append(more.get("reply_markup")) or {"ok": True, "message_id": len(sent)})
    monkeypatch.setattr(watch_steps.notifications, "clear_buttons", lambda token, chat, message: cleared.append(message) or {"ok": True})
    monkeypatch.setattr(world.bridge.replies, "watch", lambda *_: asked.append("watch"))
    monkeypatch.setattr(world.bridge.replies, "pause", lambda: asked.append("pause"))
    world.bridge.settings.values.update(notifications_enabled=True, telegram_chat_id="42", protected_telegram_token=watch_hub_token())
    row = started(world, site, do=[{"do": "channel", "to": "telegram"}])
    for value in (80000, 99000, 70000):
        see(world, row, price(value))
    assert cleared == [1] and asked[-1] == "watch"  # the newest message has the buttons, the one before has none
    world.hub.tick()
    settled(world)
    assert "pause" not in asked
    for one in world.hub.steps.phone.values():
        one["until"] = 0
    world.hub.tick()
    settled(world)
    assert cleared == [1, 2] and asked[-1] == "pause" and not world.hub.steps.phone
    see(world, row, price(99000))
    see(world, row, price(60000))
    world.hub.remove(row["id"])
    settled(world)
    assert cleared == [1, 2, 3] and asked[-1] == "pause"


# What is said ---------------------------------------------------------------------------------------------------------------------------------
def test_what_went_wrong_is_said_in_words_and_not_in_names_of_errors(world):  # noqa: F811
    look = lambda address: world.hub.read({"kind": "json", "address": address, "path": "usd", "local": True}, {})[1]  # noqa: E731
    shut, nobody = look("http://127.0.0.1:9/x"), look("http://no-such-name.invalid/x")
    assert (shut.code, nobody.code) == ("away", "noName")
    said = [world.hub.steps.words.trouble(one.code, one.detail) for one in (shut, nobody, Trouble("late"), Trouble("certificate"), Trouble("chrome"))]
    assert len(set(said)) == 5 and not any("Error" in words or "{" in words for words in said) and "no-such-name.invalid" in said[1]
    down = world.hub.read({"kind": "alive", "address": "127.0.0.1:9", "local": True}, {})[0]
    assert down.up is False and "Error" not in down.text


