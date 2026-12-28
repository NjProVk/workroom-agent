"""A document whose file was written since it was read is read again: the agent answers from what the file says now."""
from __future__ import annotations

import json
import os
from pathlib import Path
import time

import pytest

from sim_gui.services import library
from test_library import read_all, wait_ready
from test_qt_bridge import FakeProcess, bridge_with_chat, spin_until

OLD, NEW = "# Prices\n\nThe blue mug costs 450 hryvnias.", "# Prices\n\nThe blue mug costs 990 hryvnias."


def written(path, text, ago=0.0):
    Path(path).write_text(text, encoding="utf-8")
    if ago:
        os.utime(path, (time.time() - ago, time.time() - ago))


def found(shelf, words="blue mug costs"):
    return " ".join(row["text"] for row in shelf.chunks(shelf.by_words(words)))


@pytest.fixture
def shelf(tmp_path):
    written(tmp_path / "prices.md", OLD, ago=60)
    shelf = library.Shelf(tmp_path / "shelf")
    shelf.add_file(tmp_path / "prices.md")
    read_all(shelf)
    return shelf


def test_a_file_written_since_is_read_again(shelf, tmp_path):
    assert shelf.stale() == [] and "450" in found(shelf)
    written(tmp_path / "prices.md", NEW)
    assert shelf.stale(settled=2) == []  # somebody writes in it this very moment
    (row,) = shelf.stale()
    shelf.read(row["id"])
    assert "990" in found(shelf) and "450" not in found(shelf) and shelf.stale() == []
    assert [one.name for one in shelf.files.iterdir()] == [row["id"] + ".md"] and shelf.doc(row["id"])["status"] == "ready"


def test_an_earlier_file_put_back_is_read_again(shelf, tmp_path):
    """From a copy or an archive: with the time of then, and as long as the one it replaces."""
    path = tmp_path / "prices.md"
    before = path.stat()
    written(path, NEW)
    shelf.read(shelf.stale()[0]["id"])
    assert "990" in found(shelf)
    written(path, OLD)
    os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
    shelf.read(shelf.stale(settled=2)[0]["id"])
    assert "450" in found(shelf) and "990" not in found(shelf) and shelf.stale() == []


def test_a_file_only_saved_again_is_not(shelf, tmp_path, monkeypatch):
    (row,), times, read = shelf.docs(), [], library.read_text
    monkeypatch.setattr(library, "read_text", lambda *args: (times.append(1), read(*args))[1])
    written(tmp_path / "prices.md", OLD)
    assert shelf.stale()
    shelf.read(row["id"])
    assert shelf.stale() == [] and not times and "450" in found(shelf)
    shelf.read(row["id"], again=True)  # the user's own word
    assert times and "450" in found(shelf)


def test_a_library_of_an_earlier_version_is_not_read_anew_as_a_whole(shelf, tmp_path):
    """Its copies bear the time they were made at, and nothing else tells what they were made of."""
    with shelf.open() as base:
        base.execute("delete from stamps")
    assert shelf.stale() == []
    written(tmp_path / "prices.md", NEW)
    os.utime(tmp_path / "prices.md", (time.time() + 5, time.time() + 5))
    assert len(shelf.stale()) == 1


def test_a_file_that_is_gone_or_too_large_leaves_what_was_read(shelf, tmp_path, monkeypatch):
    (row,) = shelf.docs()
    monkeypatch.setattr(library, "FILE_LIMIT", 10)
    written(tmp_path / "prices.md", NEW)
    shelf.read(row["id"])
    assert shelf.doc(row["id"])["status"] == "failed" and "larger" in shelf.doc(row["id"])["error"]
    assert "450" in found(shelf) and shelf.stale() == []  # and it is not tried again and again
    (tmp_path / "prices.md").unlink()
    assert shelf.stale() == [] and "450" in found(shelf)


@pytest.fixture
def desk(tmp_path):
    project = tmp_path / "shop"
    project.mkdir()
    written(project / "prices.md", OLD, ago=60)
    app, bridge, session = bridge_with_chat(project, {"project_library": True})
    session["project"] = str(project)
    bridge.library.action({"action": "add", "folder": str(project), "paths": [str(project / "prices.md")]})
    wait_ready(app, bridge, str(project), 1)
    yield app, bridge, session, project
    bridge.close()


def asked(app, bridge, session, kind, **payload):
    process = bridge.processes.setdefault(session["id"], FakeProcess())
    count = len(process.written)
    bridge.receive(session["id"], {"type": kind, "payload": {"id": "q", **payload}})
    spin_until(app, lambda: len(process.written) > count, timeout=30)
    return process.written[-1]["value"]


def test_the_agent_is_given_what_the_file_says_now(desk):
    app, bridge, session, project = desk
    written(project / "prices.md", NEW)
    answer = asked(app, bridge, session, "library_search", query="how much is the blue mug")
    assert "990" in answer["passages"][0]["text"] and answer["late"] == []
    written(project / "prices.md", NEW.replace("990", "1200"))
    assert "1200" in asked(app, bridge, session, "library_read", document="prices.md", page=1)["text"]


def test_a_long_one_is_not_waited_for_and_the_agent_hears_of_it(desk, monkeypatch):
    app, bridge, session, project = desk
    slow = library.read_text
    monkeypatch.setattr(library, "read_text", lambda *args: (time.sleep(1.5), slow(*args))[1])
    monkeypatch.setattr("sim_gui.library_hub.PATIENCE", 0.2)
    written(project / "prices.md", NEW)
    answer = asked(app, bridge, session, "library_search", query="how much is the blue mug")
    assert "450" in answer["passages"][0]["text"] and answer["late"] == ["prices.md"]
    assert bridge.library.brief(session)["docs"] == [{"name": "prices.md", "pages": 1}]  # there all the while
    spin_until(app, lambda: not bridge.library.waiting)
    assert "990" in asked(app, bridge, session, "library_search", query="blue mug")["passages"][0]["text"]


def test_the_window_and_the_clock_look_too(desk):
    app, bridge, session, project = desk
    text = lambda: found(bridge.library.shelf(str(project)))  # noqa: E731
    written(project / "prices.md", NEW)
    bridge.library.action({"action": "state", "folder": str(project)})
    spin_until(app, lambda: "990" in text())
    written(project / "prices.md", NEW.replace("990", "1200"))
    os.utime(project / "prices.md", (time.time() + 1, time.time() + 1))
    bridge.library.last_look = 0
    spin_until(app, lambda: (bridge.library.tick(), "1200" in text())[1])


def test_a_closed_file_does_not_go_to_somebody_elses_embeddings(desk, monkeypatch):
    app, bridge, session, project = desk
    sent = []
    monkeypatch.setattr(library, "embed", lambda url, model, key, texts, **more: sent.append(texts) or [[1.0, 0.0] for _ in texts])
    bridge.lock_setting("locks_enabled", True)
    bridge.settings.save({"library_mode": "both", "library_embed_url": "https://api.example.com/v1", "library_embed_model": "e"})
    bridge.lock_desk.list(str(project)).set_rules([{"rule": "/prices.md", "who": "own"}])
    written(project / "prices.md", NEW)
    assert bridge.library.renew(str(project), patience=5) == [] and not sent and "450" in found(bridge.library.shelf(str(project)))
    bridge.settings.save({"library_embed_url": "http://127.0.0.1:8081/v1"})  # one's own
    bridge.library.renew(str(project), patience=5)
    assert "990" in found(bridge.library.shelf(str(project)))


def test_a_document_that_is_closed_is_given_to_no_model_the_lock_keeps_out(desk):
    """It was put in the library before its file was closed, and the search went on finding it."""
    app, bridge, session, project = desk
    folder = str(project)
    written(project / "plates.md", "# Plates\n\nThe blue plate costs 120 hryvnias.")
    bridge.library.action({"action": "add", "folder": folder, "paths": [str(project / "plates.md")]})
    wait_ready(app, bridge, folder, 2)
    listed = bridge.library.brief(session)
    bridge.lock_setting("locks_enabled", True)
    bridge.lock_desk.call("locks_add", {"paths": ["prices.md"]}, folder)
    session["options"] = {"ollama_host": "https://api.example.com/v1", "model": "m"}
    seen = lambda: [[row["document"] for row in asked(app, bridge, session, "library_search", query="how much is the blue one")["passages"]],  # noqa: E731
                    [row["name"] for row in asked(app, bridge, session, "library_list")["documents"]], [row["name"] for row in bridge.library.brief(session)["docs"]]]
    assert seen() == [["plates.md"]] * 3 and "error" in asked(app, bridge, session, "library_read", document="prices.md", page=1)
    assert bridge.library.news(session, listed)["gone"] == ["prices.md"]  # and the chat that knew of it hears so
    bridge.settings.save({"ollama_host": "https://api.example.com/v1", "model": "m"})
    assert {row["name"]: row.get("closed", False) for row in bridge.library.view(folder)["docs"]} == {"prices.md": True, "plates.md": False}
    # The user's own model reads it when the lock lets it do so without asking: there is nobody to ask in a search.
    session["options"] = {"ollama_host": "http://127.0.0.1:8080/v1", "model": "m"}
    for who, there in (("own", True), ("ask", False), ("nobody", False)):
        bridge.lock_desk.list(folder).set_rules([{"rule": "/prices.md", "who": who}])
        assert ("prices.md" in seen()[1]) is there


def test_a_changed_file_added_again_is_read_and_the_same_one_is_said_to_be_there(desk):
    app, bridge, _session, project = desk
    add = lambda: bridge.library.action({"action": "add", "folder": str(project), "paths": [str(project / "prices.md")]})  # noqa: E731
    assert add()["skipped"] == ["prices.md is in the library already, and the file has not changed since"]
    written(project / "prices.md", NEW)
    view = add()
    assert view["skipped"] == [] and len(view["docs"]) == 1
    spin_until(app, lambda: "990" in found(bridge.library.shelf(str(project))))


def test_what_the_app_was_closed_over_is_read_at_the_next_look(desk):
    app, bridge, _session, project = desk
    shelf = bridge.library.shelf(str(project))
    (row,) = shelf.docs()
    shelf.set(row["id"], status="parsing", progress=0.4)
    bridge.library.action({"action": "state", "folder": str(project)})
    spin_until(app, lambda: shelf.doc(row["id"])["status"] == "ready")


def test_the_tools_tell_the_agent_of_a_text_that_is_being_read_again():
    from langchain_core.tools import StructuredTool
    from sim_gui.engine.desktop_tools import DesktopTools
    said = {"library_search": {"query": "mug", "documents": 1, "passages": [{"n": 1, "document": "prices.md", "page": 1, "heading": "", "text": "450"}], "late": ["prices.md"]},
            "library_read": {"name": "prices.md", "page": 1, "pages": 1, "text": "450", "late": []}}
    desk = DesktopTools.__new__(DesktopTools)
    desk.worker = type("Worker", (), {"request": staticmethod(lambda kind, payload, timeout=60: said[kind])})
    tools = {tool.name: tool for tool in desk.library_tools(StructuredTool)}
    assert tools["library_search"].invoke({"query": "mug"}).endswith(
        "Changed since, and still being read again: prices.md. What stands here from them is their earlier text.")
    assert tools["library_read"].invoke({"document": "prices.md"}) == "prices.md · page 1 of 1\n\n450"


from playwright.sync_api import expect  # noqa: E402

from test_frontend import page  # noqa: F401,E402 (fixture)


def test_a_file_can_be_read_again_by_hand_and_a_dropped_one_cannot(page):  # noqa: F811
    docs = [{"id": name, "name": name + ".md", "kind": "text", "source": source, "size": 9, "pages": 1, "chunks": 1, "status": "ready", "progress": 1, "error": "",
             "refresh": "", "closed": name == "own"} for name, source in (("own", "F:/work/own.md"), ("dropped", "upload:dropped/dropped.md"))]
    page.evaluate("(docs) => { window.__fixtureReply = (method) => method === 'library' ? { result: { enabled: true, folder: 'F:/work', docs, "
                  "stats: { docs: 2, pages: 2, chunks: 2 }, mode: 'words', vectors: null, error: '' } } : undefined; }", docs)
    page.evaluate("() => document.querySelector('#library-link').click()")
    rows = page.locator(".library-row")
    expect(rows).to_have_count(2)
    expect(rows.nth(0).locator("small")).to_have_text("1 стр. · закрыт замком, агент его не видит")
    expect(rows.nth(1).locator('[data-action="library-retry"]')).to_have_count(0)
    rows.nth(0).locator('[data-action="library-retry"]').click()
    page.wait_for_function("window.__fixture.calls.some((call) => call.method === 'library' && call.args.action === 'retry' && call.args.doc === 'own')")
