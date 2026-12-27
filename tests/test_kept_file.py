"""The app's own files when another program holds them, or they are damaged: nothing of them is lost (sim_gui/services/kept_file.py)."""
from __future__ import annotations

import json
import os
import re
import threading
import time

import pytest

from sim_gui.services import kept_file, settings, shown
from sim_gui.services.talks import Talks
from test_qt_bridge import bridge_with_chat


@pytest.fixture
def hold(monkeypatch):
    """hold(path) as an antivirus does: nobody else reads the file until the returned word is given."""
    monkeypatch.setattr(kept_file, "WAIT", 0.2)
    held, real = set(), kept_file.Path.read_text

    def read_text(self, *args, **more):
        if self in held:
            raise PermissionError(13, "Permission denied", str(self))
        return real(self, *args, **more)
    monkeypatch.setattr(kept_file.Path, "read_text", read_text)

    def take(path):
        held.add(path)
        return lambda: held.discard(path)
    return take


def app(tmp_path):
    return bridge_with_chat(tmp_path, {"task_queue": True, "watchers": True, "show_once": True})[1]


def queued(bridge, *texts):
    for text in texts:
        bridge.queue.tasks.append(bridge.queue.clean({"text": text, "folder": ""}))
    bridge.queue.save()


def test_a_file_held_for_a_moment_is_waited_for(tmp_path, hold):
    path = tmp_path / "a.json"
    path.write_text('{"tasks": [1]}', encoding="utf-8")
    let_go = hold(path)
    threading.Timer(0.3, let_go).start()
    assert kept_file.read(path, lambda data: data["tasks"], 5) == ([1], "read")
    hold(path)
    with pytest.raises(kept_file.Held):
        kept_file.read(path, lambda data: data["tasks"], 0.1)
    assert kept_file.read(tmp_path / "none.json", lambda data: data) == (None, "new")


def test_a_damaged_file_gives_way_to_the_copy_before_it(tmp_path):
    path = tmp_path / "a.json"
    settings.atomic_json(path, {"tasks": [1]}, keep_previous=True)
    settings.atomic_json(path, {"tasks": [1, 2]}, keep_previous=True)
    path.write_text('{"tasks": [1, 2', encoding="utf-8")
    assert kept_file.read(path, lambda data: data["tasks"]) == ([1], "restored")
    [aside] = tmp_path.glob("a.damaged-*.json")
    assert aside.read_text(encoding="utf-8") == '{"tasks": [1, 2' and not path.exists()
    path.write_text('"not what it should be"', encoding="utf-8")
    (tmp_path / "a.json.bak").unlink()
    assert kept_file.read(path, lambda data: data["tasks"]) == (None, "lost")


def test_the_queue_keeps_its_tasks_when_its_file_was_held_at_the_start(tmp_path, hold):
    first = app(tmp_path)
    queued(first, "one", "two", "three")
    path = first.queue.path
    first.close()
    let_go = hold(path)
    again = app(tmp_path)
    try:
        assert again.queue.held and again.queue.tasks == []
        queued(again, "four")
        assert [row["text"] for row in json.loads(path.read_bytes())["tasks"]] == ["one", "two", "three"]
        let_go()
        again.queue.tick()
        assert [row["text"] for row in again.queue.tasks] == ["one", "two", "three", "four"]
        assert [row["text"] for row in json.loads(path.read_bytes())["tasks"]] == ["one", "two", "three", "four"]
    finally:
        again.close()


def test_a_damaged_queue_is_told_of_and_put_aside(tmp_path, monkeypatch):
    first = app(tmp_path)
    queued(first, "one", "two")
    queued(first, "three")
    first.close()
    first.queue.path.write_bytes(b'{"tasks": [{"id"')
    said = []
    monkeypatch.setattr("sim_gui.bridge.Bridge.tell_of_file", lambda _bridge, what, how: said.append((what, how)))
    again = app(tmp_path)
    try:
        assert [row["text"] for row in again.queue.tasks] == ["one", "two"] and said == [("queueTitle", "restored")]
        assert list(first.queue.path.parent.glob("task-queue.damaged-*.json"))
    finally:
        again.close()


def test_watchers_and_actions_are_not_written_over_by_their_older_copy(tmp_path, hold):
    # Held at the start, the healthy file was taken for a damaged one: the copy before it came back, and the next change
    # wrote that over it. Of four watchers three were left.
    data = tmp_path / "data"
    watchers = [{"id": f"w{number}", "name": f"w{number}", "source": {}, "do": [], "judge": {}} for number in range(4)]
    actions = [shown.clean({"name": f"a{number}", "steps": [{"do": "open", "url": "https://shop.example/"}]}) for number in range(2)]
    for name, whole, older in (("watchers.json", watchers, watchers[:3]), ("shown.json", {"actions": actions}, {"actions": actions[:1]})):
        settings.atomic_json(data / name, older, keep_previous=True)
        settings.atomic_json(data / name, whole, keep_previous=True)
    before = {name: (data / name).read_bytes() for name in ("watchers.json", "shown.json")}
    free = [hold((data / name).resolve()) for name in before]
    bridge = app(tmp_path)
    try:
        assert bridge.watchers.held and bridge.shown.held and bridge.watchers.damaged is None
        bridge.watchers.keep()
        bridge.shown.keep()
        assert {name: (data / name).read_bytes() for name in before} == before
        for let_go in free:
            let_go()
        assert bridge.watchers.let_go() and bridge.shown.let_go()
        assert [row["id"] for row in bridge.watchers.rows] == ["w0", "w1", "w2", "w3"] and [row["name"] for row in bridge.shown.rows] == ["a0", "a1"]
    finally:
        bridge.close()


def test_a_course_held_at_the_start_comes_a_moment_later(tmp_path, hold, monkeypatch):
    bridge = app(tmp_path)
    try:
        folder = bridge.study.folder
        for name in ("c1", "c2"):
            settings.atomic_json(folder / name / "course.json", {"id": name, "steps": [1]})
        monkeypatch.setattr("sim_gui.study_hub.PLAIN_COURSE", re.compile("c[12]"))
        real, asked = kept_file.text, []
        let_go = hold(folder / "c1" / "course.json")
        monkeypatch.setattr(kept_file, "text", lambda path, wait=0.2: asked.append(path.parent.name) or real(path, min(wait, 0.2)))
        assert set(bridge.study.load()) == {"c2"} == set(bridge.study.load())
        let_go()
        assert set(bridge.study.load()) == {"c1", "c2"}
        count = len(asked)
        assert bridge.study.load() and len(asked) == count  # all are known: read once
    finally:
        bridge.close()


def test_what_chats_agreed_on_is_kept(tmp_path, hold):
    path = tmp_path / "talks.json"
    first = Talks(path)
    first.agree("a", "b", always=True)
    let_go = hold(path)
    again = Talks(path)
    assert again.held and not again.agreed("a", "b")
    again.agree("a", "c", always=True)
    let_go()
    again.agree("b", "c")
    assert again.agreed("a", "b") and again.agreed("a", "c") and Talks(path).agreed("b", "c")
    path.write_text("{", encoding="utf-8")
    assert Talks(path).agreed("a", "b")  # from the copy before


@pytest.mark.skipif(os.name != "nt", reason="only there a file being read cannot be replaced")
def test_a_file_somebody_reads_this_moment_is_replaced_a_moment_later(tmp_path):
    path = tmp_path / "a.json"
    settings.atomic_json(path, {"a": 1})
    reader = open(path, encoding="utf-8")
    threading.Timer(0.3, reader.close).start()
    began = time.monotonic()
    settings.atomic_json(path, {"a": 2})
    assert json.loads(path.read_text(encoding="utf-8")) == {"a": 2} and time.monotonic() - began < 3
