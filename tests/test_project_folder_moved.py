"""A project's folder was renamed: its chats, and all else the app keeps of it, go on in the new place at the user's word."""
from __future__ import annotations

from contextlib import closing
import json
import os
from pathlib import Path
import re

import pytest

from sim_gui.services import library, moved
from sim_gui.services.notebook import project_notebook
from test_library import read_all
from test_qt_bridge import spin_until
from test_worktrees import bridge_on, git, repo  # noqa: F401 (fixture)


@pytest.mark.parametrize("path, there", [
    ("F:/work/shop", "G:/new/shop-2"), ("F:/work/shop/", "G:/new/shop-2/"), ("F:/work/shop/src/a.py", "G:/new/shop-2/src/a.py"),
    ("F:/work/shop/run.bat --at http://127.0.0.1:80//a", "G:/new/shop-2/run.bat --at http://127.0.0.1:80//a"),
    ("F:/work/shop-old/a.py", None), ("F:/work", None), ("", None), ("F:/work/shop/a\nb", None), ("shop", None), ("About F:/work/shop", None)])
def test_a_path_inside_goes_along_and_a_text_does_not(path, there):
    assert moved.carried(path, "F:/work/shop", "G:/new/shop-2") == (path if there is None else there)
    assert moved.carried({"a": [path, 1, None]}, "F:/work/shop", "G:/new/shop-2") == {"a": [path if there is None else there, 1, None]}


@pytest.mark.skipif(os.name != "nt", reason="paths of Windows")
def test_windows_writes_one_path_in_more_ways_than_one():
    assert moved.carried("f:\\Work\\SHOP\\src", "F:/work/shop", "G:\\new") == "G:\\new\\src"


def ask(app, bridge, method, **args):
    said = {}
    hear = lambda raw: said.update({json.loads(raw)["id"]: json.loads(raw)})  # noqa: E731
    bridge.response.connect(hear)
    try:
        bridge.request(json.dumps({"id": "t", "method": method, "args": args}))
        spin_until(app, lambda: "t" in said and not bridge.tasks)
    finally:
        bridge.response.disconnect(hear)
    return said["t"]


@pytest.fixture
def desk(repo, tmp_path, monkeypatch):  # noqa: F811
    """A project with all that is bound to its folder, renamed while the app looked elsewhere."""
    app, bridge = bridge_on(tmp_path, repo, "off", monkeypatch)
    data, old, new = tmp_path / "data", str(repo.resolve()), str(repo.resolve().with_name("shop-2"))
    chats = [bridge.send_message({"text": text}) for text in ("Fix the price", "Write the docs")]
    bridge.settings.values["worktree_mode"] = "chat"
    chats.append(bridge.send_message({"text": "On a branch"}))
    for chat in chats:
        chat["status"] = "idle"
        bridge.stop_process(chat["id"])
    chats[0]["messages"].append({"id": "a1", "role": "assistant", "complete": True, "blocks": [{"type": "content", "text": f"See {old}"}],
                                 "turn_files": [{"path": str(repo / "app.py"), "backup": str(data / "runtime" / "b"), "after_hash": "h"}]})
    bridge.lock_desk.call("locks_add", {"paths": ["app.py"]}, old)
    with closing(project_notebook(data, old).connect()) as base, base:
        base.execute("INSERT INTO notes (title, body) VALUES ('Mugs', 'counted before delivery')")
    shelf = bridge.library.shelf(old)
    shelf.add_file(repo / "app.py")
    read_all(shelf)
    values = bridge.settings.values
    values["permission_projects"] = {old: ["run_command(npm test *)"], "*": ["run_command(make)"]}
    values.update(workspaces=[{"id": "w1", "name": "Shop", "folders": [old, str(tmp_path)]}], schedules=[{"id": "s1", "folder": old, "text": "look"}])
    bridge.queue.tasks[:] = [{"id": "q1", "text": "later", "folder": old, "status": "waiting", "chat": "", "run": "", "created": 1.0}]
    bridge.store.keep_note({"id": "n1", "made": "2026-12-20", "text": "mine", "project": old, "everywhere": False})
    del shelf
    bridge.look_at_places()
    spin_until(app, lambda: not bridge.tasks)
    os.rename(old, new)
    yield app, bridge, chats, old, new
    bridge.close()


def test_a_chat_says_that_its_folder_is_not_there(desk, tmp_path):
    app, bridge, chats, old, new = desk
    assert [ask(app, bridge, "folder_there", id=chat["id"])["result"] for chat in chats] == [{"path": old, "now": new, "taken": False}] * 3
    with pytest.raises(ValueError) as refused:
        bridge.send_message({"id": chats[0]["id"], "text": "Hello"})
    assert refused.value.told["key"] == "folderGone" and refused.value.told["values"] == {"path": old}
    for method in ("files", "git_status", "terminal_open"):  # and no console in the home folder instead
        assert ask(app, bridge, method, id=chats[0]["id"], path="")["wrong"]["key"] == "folderGone"
    os.rename(new, old)
    assert ask(app, bridge, "folder_there", id=chats[0]["id"])["result"] is None
    assert "where it was" in ask(app, bridge, "folder_moved", id=chats[0]["id"], folder=old)["error"]
    os.rename(old, new)
    os.rename(Path(new).parent / "shop-2", tmp_path / "away")  # not beside its old place: the user is asked
    (tmp_path / "away").rename(tmp_path / "data" / "away")
    assert ask(app, bridge, "folder_there", id=chats[0]["id"])["result"] == {"path": old, "now": "", "taken": False}
    (tmp_path / "data" / "away").rename(new)


def test_all_that_was_bound_to_the_folder_goes_on_in_the_new_one(desk, tmp_path):
    app, bridge, chats, old, new = desk
    done = ask(app, bridge, "folder_moved", id=chats[0]["id"], folder=new)["result"]
    assert done["folder"] == new and done["chats"] == 3
    # The chats, and what their turns can put back. What was said stays as it was said.
    assert [chat["project"] for chat in chats[:2]] == [new, new] and chats[2]["worktree"]["project"] == new
    answer = next(row for row in chats[0]["messages"] if row["id"] == "a1")
    assert answer["turn_files"][0]["path"] == str(Path(new, "app.py")) and answer["blocks"][0]["text"] == f"See {old}"
    # What is closed to the model is closed under its new name.
    assert bridge.lock_desk.check(new, {"path": str(Path(new, "app.py"))})["lock"]["rule"] == "/app.py"
    assert [note["title"] for note in project_notebook(tmp_path / "data", new).all()] == ["Mugs"]
    (doc,) = bridge.library.shelf(new).docs()
    assert doc["source"] == str(Path(new, "app.py")) and bridge.library.shelf(new).by_words("one")
    values = bridge.settings.values
    assert values["default_project"] == new and values["workspaces"][0]["folders"] == [new, str(tmp_path)] and values["schedules"][0]["folder"] == new
    assert values["permission_projects"] == {new: ["run_command(npm test *)"], "*": ["run_command(make)"]}
    assert bridge.queue.tasks[0]["folder"] == new and bridge.store.notes()[0]["project"] == new
    # git finds the way to the chat's own branch, and back.
    root = chats[2]["worktree"]["root"]
    assert git(root, "status", "--porcelain") == "" and Path(git(root, "rev-parse", "--git-common-dir").strip()).resolve() == Path(new, ".git").resolve()
    assert ask(app, bridge, "folder_there", id=chats[0]["id"])["result"] is None


@pytest.mark.parametrize("how", ["first message", "chosen"])
def test_a_chat_begun_in_the_renamed_folder_finds_all_of_it(desk, tmp_path, how):
    """The usual way: nobody presses anything in the old chats, and a closed file was open under its new name."""
    app, bridge, chats, old, new = desk
    told = []
    bridge.page_there = True
    bridge.changed.connect(lambda raw: told.append(json.loads(raw)["payload"]) if json.loads(raw)["type"] == "toast" else None)
    bridge.settings.values.update(worktree_mode="off", locks_enabled=True)
    if how == "chosen":
        bridge.request(json.dumps({"id": "f", "method": "use_folder", "args": {"folder": new}}))
    else:
        bridge.settings.values["default_project"] = new
        chats.append(bridge.send_message({"text": "Hello"}))
        assert chats[3]["project"] == new
    assert bridge.lock_desk.check(new, {"path": str(Path(new, "app.py"))})["lock"]["rule"] == "/app.py"
    assert [note["title"] for note in project_notebook(tmp_path / "data", new).all()] == ["Mugs"] and len(bridge.library.shelf(new).docs()) == 1
    assert [chat["project"] for chat in chats[:2]] == [new, new] and bridge.settings.values["workspaces"][0]["folders"] == [new, str(tmp_path)]
    assert len(told) == 1 and "(3)" in told[0]["good"] and new in told[0]["good"]
    spin_until(app, lambda: not bridge.tasks)


def test_while_a_chat_of_it_is_at_work_only_what_is_closed_comes_along(desk):
    app, bridge, chats, old, new = desk
    chats[0]["status"] = "running"
    bridge.settings.values["locks_enabled"] = True
    bridge.follow(new)
    assert bridge.lock_desk.check(new, {"path": str(Path(new, "app.py"))})["lock"] and chats[1]["project"] == old
    chats[0]["status"] = "idle"
    bridge.follow(new)  # with the next chat all the rest
    assert chats[1]["project"] == new
    spin_until(app, lambda: not bridge.tasks)


@pytest.mark.parametrize("how", ["a look", "a new chat", "goes on"])
def test_another_folder_took_the_name(desk, how):
    app, bridge, chats, old, new = desk
    bridge.settings.values["locks_enabled"] = True
    Path(old).mkdir()
    Path(old, "app.py").write_text("another", encoding="utf-8")
    there = lambda: ask(app, bridge, "folder_there", id=chats[0]["id"])["result"]  # noqa: E731
    assert there() == {"path": old, "now": new, "taken": True}
    if how == "a look":
        bridge.look_at_places()
        spin_until(app, lambda: not bridge.tasks)
    if how == "a new chat":
        bridge.settings.values["worktree_mode"] = "off"
        fresh = bridge.send_message({"text": "Hello"})
        bridge.stop_process(fresh["id"])
    if how == "goes on":
        bridge.send_message({"id": chats[0]["id"], "text": "Go on here"})
        chats[0]["status"] = "idle"
    # What is closed is closed in both, whichever of them the project is in.
    assert all(bridge.lock_desk.check(place, {"path": str(Path(place, "app.py"))})["lock"] for place in (old, new))
    assert (there() is None) is (how != "a look") and chats[0]["project"] == old
    chats[0]["status"] = "idle"
    bridge.stop_process(chats[0]["id"])


def test_the_project_goes_to_another_folder_at_the_users_word_and_from_a_wrong_one_too(desk, tmp_path):
    app, bridge, chats, old, new = desk
    bridge.settings.values["locks_enabled"] = True
    wrong = tmp_path / "Documents"
    wrong.mkdir()
    for place in (str(wrong), new):  # the folder it is in is there both times
        assert ask(app, bridge, "folder_moved", id=chats[0]["id"], folder=place)["error"] is None
        assert chats[0]["project"] == place and bridge.lock_desk.check(place, {"path": str(Path(place, "app.py"))})["lock"]
    assert [note["title"] for note in project_notebook(tmp_path / "data", new).all()] == ["Mugs"] and len(bridge.library.shelf(new).docs()) == 1
    assert "where it was" in ask(app, bridge, "folder_moved", id=chats[0]["id"], folder=new)["error"]


def test_a_project_goes_into_a_folder_of_its_own_and_a_chat_there_stays(desk):
    app, bridge, chats, old, new = desk
    os.rename(new, old)
    deep = str(Path(old, "web"))
    bridge.settings.values["locks_enabled"] = True
    chats[1]["project"] = deep
    bridge.lock_desk.list(deep).set_rules([{"rule": "/index.html", "who": "nobody"}])
    assert ask(app, bridge, "folder_moved", id=chats[0]["id"], folder=deep)["error"] is None
    assert [chat["project"] for chat in chats[:2]] == [deep, deep] and "folder_moved" not in chats[1]
    assert {row["rule"] for row in bridge.lock_desk.list(deep).rules} == {"/index.html", "/app.py"}
    os.rename(old, new)


def test_a_branch_stays_with_its_repository_when_the_project_goes_to_another_one(desk, tmp_path):
    """A clone elsewhere has none of the chats' branches."""
    app, bridge, chats, old, new = desk
    os.rename(new, old)
    clone, chat = tmp_path / "clone", chats[2]
    git(tmp_path, "clone", "-q", old, str(clone))
    Path(chat["worktree"]["root"], "new.py").write_text("n = 1\n", encoding="utf-8")
    assert ask(app, bridge, "folder_moved", id=chat["id"], folder=str(clone))["error"] is None
    assert chat["worktree"]["project"] == str(clone.resolve()) and chat["worktree"]["repo"] == old
    ask(app, bridge, "session_action", id=chat["id"], action="delete")
    assert ask(app, bridge, "trash_work", id=chat["id"])["result"][0]["loose"]
    ask(app, bridge, "trash_purge", id=chat["id"], work="keep")
    assert git(old, "show", chat["worktree"]["branch"] + ":new.py") == "n = 1\n"
    os.rename(old, new)


def test_the_agent_hears_of_it_with_the_next_message(desk):
    app, bridge, chats, old, new = desk
    ask(app, bridge, "folder_moved", id=chats[0]["id"], folder=new)
    notice = chats[0]["messages"][-1]["blocks"][-1]
    assert notice["key"] == "folderMoved" and notice["detail"] == new
    for told in ({"from": old, "to": new}, None):
        bridge.send_message({"id": chats[0]["id"], "text": "Go on"})
        chats[0]["status"] = "idle"
        (sent,) = [command for command in bridge.processes[chats[0]["id"]].outbox if command["type"] == "send"]
        assert sent["folder_moved"] == told
        bridge.stop_process(chats[0]["id"])


def test_what_the_new_place_has_already_is_joined(desk, tmp_path):
    app, bridge, chats, old, new = desk
    bridge.lock_desk.call("locks_add", {"rule": "/web"}, new)
    with closing(project_notebook(tmp_path / "data", new).connect()) as base, base:
        base.execute("INSERT INTO notes (title, body) VALUES ('Plates', 'new')")
    ask(app, bridge, "folder_moved", id=chats[0]["id"], folder=new)
    closed = {row["rule"] for row in bridge.lock_desk.list(new).rules}
    assert {"/web", "/app.py"} <= closed
    assert sorted(note["title"] for note in project_notebook(tmp_path / "data", new).all()) == ["Mugs", "Plates"]


def test_the_stricter_of_two_locks_holds_and_no_document_or_note_stays_behind(desk, tmp_path):
    app, bridge, chats, old, new = desk
    data = tmp_path / "data"
    bridge.lock_desk.list(old).set_rules([{"rule": "/app.py", "who": "nobody", "hide": True, "programs": True}, {"rule": "/b", "who": "own"}])
    bridge.lock_desk.list(new).set_rules([{"rule": "/app.py", "who": "own", "hide": False, "programs": False}, {"rule": "/b", "who": "ask"}])
    for title, body in (("Mugs", "another"), ("Same", "one")):
        for place in (old, new) if title == "Same" else (new,):
            with closing(project_notebook(data, place).connect()) as base, base:
                base.execute("INSERT INTO notes (title, body) VALUES (?, ?)", (title, body))
    shelf = bridge.library.shelf(new)
    Path(new, "new.md").write_text("Plates are sold by the dozen", encoding="utf-8")
    shelf.add_file(Path(new, "new.md"))
    read_all(shelf)
    before = library.Shelf(data / "library" / library.folder_key(old))
    before.save_vectors("e", [(row["id"], [0.5, 0.25]) for row in before.without_vectors("e")])
    del shelf, before
    ask(app, bridge, "folder_moved", id=chats[0]["id"], folder=new)
    assert {row["rule"]: (row["who"], row["programs"], row["hide"]) for row in bridge.lock_desk.list(new).rules} == {
        "/app.py": ("nobody", False, True), "/b": ("ask", True, False)}
    assert {note["title"]: note["body"] for note in project_notebook(data, new).all()} == {
        "Mugs": "another", "Mugs (shop)": "counted before delivery", "Same": "one"}
    shelf = bridge.library.shelf(new)
    assert {Path(row["source"]).name: row["status"] for row in shelf.docs()} == {"new.md": "ready", "app.py": "ready"} and shelf.stale() == []
    assert [row["name"] for row in shelf.chunks(shelf.by_words("one"))] == ["app.py"] and [row["name"] for row in shelf.chunks(shelf.by_vector([1.0, 0.5], "e"))] == ["app.py"]
    assert not (data / "library" / library.folder_key(old)).exists()


def test_nothing_moves_when_the_locks_cannot(desk, tmp_path, monkeypatch):
    app, bridge, chats, old, new = desk
    monkeypatch.setattr(moved, "atomic_json", lambda *_args: (_ for _ in ()).throw(OSError("The disk is full")))
    assert "full" in ask(app, bridge, "folder_moved", id=chats[0]["id"], folder=new)["error"]
    assert chats[0]["project"] == old and bridge.settings.values["default_project"] == old


def test_a_list_of_locks_that_cannot_be_read_closes_the_new_place_too(desk, tmp_path):
    app, bridge, chats, old, new = desk
    bridge.settings.values["locks_enabled"] = True
    for path in (tmp_path / "data" / "locks").glob("*/locks.json"):
        path.write_text("{", encoding="utf-8")
    assert ask(app, bridge, "folder_moved", id=chats[0]["id"], folder=new)["error"] is None and chats[0]["project"] == new
    assert bridge.lock_desk.list(new).broken and bridge.lock_desk.check(new, {"path": str(Path(new, "web"))})["lock"]


@pytest.mark.parametrize("where", ["inside", "above", "another way"])
def test_what_is_closed_stays_closed_to_every_engine_that_starts_in_it(desk, tmp_path, where):
    """A chat in a folder of the project or in the one it lies in, and one that did not begin on the page."""
    app, bridge, chats, old, new = desk
    bridge.settings.values["locks_enabled"] = True
    folder = {"inside": str(Path(new, "web")), "above": str(Path(new).parent), "another way": new}[where]
    session = bridge.store.create(folder, bridge.settings.public())
    bridge.sessions[session["id"]] = session
    bridge.start_process(session, bridge.engine_options(session, {}))
    assert bridge.lock_desk.chat(folder).of(Path(new, "app.py")) is not None
    assert chats[0]["project"] == (old if where == "above" else new)  # nobody chose that folder: only the locks came
    bridge.lock_desk.list(new).set_rules([])  # what the user opens there stays open
    bridge.follow(folder)
    assert bridge.lock_desk.chat(folder).of(Path(new, "app.py")) is None
    bridge.stop_process(session["id"])
    spin_until(app, lambda: not bridge.tasks)


def test_the_eye_goes_along(tmp_path):
    from test_layer_book import CART, CODE, Work
    work = Work(tmp_path)
    old, new = str(work.root), str(work.root.with_name("shop-2"))
    work.put(cart_js=CART)
    work.ask("code", "cart.js", CODE)
    os.rename(old, new)
    work.book.moved(lambda one: moved.carried(one, old, new))
    work.root = Path(new)
    for _ in range(2):  # and after a start
        work.book.switch("code", False)
        assert work.read("cart.js") == CART and not os.path.exists(old)
        work.book.switch("code", True)
        assert work.read("cart.js") == CODE
        work.reopen()
    work.ask("more", "cart.js", CODE + "// more\n")
    assert work.book.about("more")["state"] == "on" and len(work.book.where) == 1
    work.book.close()


from test_worker_integration import Client, api  # noqa: F401,E402 (fixture)


def test_the_engine_tells_the_agent_once(tmp_path, api):  # noqa: F811
    api.main_script = lambda messages: None
    client = Client(tmp_path, api, mode="agent", permission="default")
    try:
        for text, told in (("one", {"from": "F:/work/shop", "to": "F:/work/shop-2"}), ("two", None)):
            client.send(type="send", text=text, planning=False, folder_moved=told)
            client.until("turn_finished", timeout=90)
            client.seen.clear()
        one, two = (str(request["messages"][-1]["content"]) for request in api.requests if request["messages"][-1]["role"] == "user")
        assert "it is F:/work/shop-2 now. Paths under F:/work/shop in what was said before" in one and one.endswith("one") and "renamed" not in two
    finally:
        client.close()


from playwright.sync_api import expect  # noqa: E402

from test_frontend import away, page  # noqa: F401,E402 (fixture)


def test_the_chats_head_says_it_and_takes_the_new_place(page):  # noqa: F811
    page.evaluate("""() => { window.__gone = { path: 'F:/work/atlas', now: '', taken: false }; window.__fixtureReply = (method, args) => method === 'folder_there' ? { result: window.__gone }
      : method === 'folder_moved' ? (window.__gone = null, { result: { folder: 'F:/work/atlas-2', chats: 3, sessions: [window.__fixture.session] } }) : undefined; }""")
    page.locator('.session-row[data-id="fixture-session"]').click()
    chip = page.locator("#folder-chip")
    expect(chip).to_have_text("Папки проекта нет на местеОна теперь здесь…")
    expect(chip).to_have_attribute("title", "Папки проекта нет на месте: F:/work/atlas. Если её переименовали или перенесли, покажи, где она теперь.")
    page.locator("#prompt").fill("Ещё раз")
    page.evaluate("""() => { const others = window.__fixtureReply; window.__fixtureReply = (method, args) => method === 'send'
      ? { error: 'x', wrong: { key: 'folderGone', values: { path: 'F:/work/atlas' } } } : others(method, args); }""")
    page.keyboard.press("Enter")
    expect(page.locator("#toasts")).to_contain_text("Папки проекта нет на месте: F:/work/atlas.")
    away(page)
    chip.click()
    expect(page.locator("#toasts .toast")).to_have_count(1)
    expect(page.locator("#toasts")).to_contain_text("Проект теперь здесь: F:/work/atlas-2. С ним перешли чаты (3), память, замки и настройки.")
    expect(chip).to_be_hidden()
    asked = page.evaluate("window.__fixture.calls.find((call) => call.method === 'folder_moved').args")
    assert asked == {"id": "fixture-session", "title": "Где теперь папка «atlas»?"}


def test_a_folder_that_came_back_is_seen_when_the_window_is(page):  # noqa: F811
    page.evaluate("() => { window.__gone = { path: 'F:/work/atlas', now: '', taken: false }; window.__fixtureReply = (method) => method === 'folder_there' ? { result: window.__gone } : undefined; }")
    page.locator('.session-row[data-id="fixture-session"]').click()
    expect(page.locator("#folder-chip")).to_be_visible()
    page.evaluate("() => { window.__gone = null; window.dispatchEvent(new Event('focus')); }")
    expect(page.locator("#folder-chip")).to_be_hidden()


@pytest.mark.parametrize("taken, chip, title", [
    (False, "Папки проекта нет на местеОна теперь «atlas-2»", "Папка проекта теперь здесь: F:/work/atlas-2. Нажми, и чаты, память, замки и настройки перейдут за ней."),
    (True, "На месте проекта другая папкаПрежняя теперь «atlas-2»", "На месте папки проекта теперь другая: F:/work/atlas. Прежняя здесь: F:/work/atlas-2. "
     "Нажми, и проект перейдёт туда, или пиши дальше, и он останется здесь.")])
def test_a_place_the_app_sees_is_taken_with_one_press(page, taken, chip, title):  # noqa: F811
    page.evaluate("""(taken) => { window.__fixtureReply = (method, args) => method === 'folder_there' ? { result: { path: 'F:/work/atlas', now: 'F:/work/atlas-2', taken } }
      : method === 'folder_moved' ? { result: { folder: args.folder, chats: 3, sessions: [window.__fixture.session] } } : undefined; }""", taken)
    page.locator('.session-row[data-id="fixture-session"]').click()
    button = page.locator("#folder-chip")
    plain = lambda text: re.sub("[\u2066-\u2069\u200e\u200f]", "", text)  # noqa: E731
    expect(button).to_be_visible()
    assert plain(button.inner_text()).replace("\n", "") == chip and plain(button.get_attribute("title")) == title
    button.click()
    expect(page.locator("#toasts")).to_contain_text("Проект теперь здесь: F:/work/atlas-2.")
    assert page.evaluate("window.__fixture.calls.find((call) => call.method === 'folder_moved').args") == {"id": "fixture-session", "folder": "F:/work/atlas-2"}


def test_who_writes_on_stays_with_the_folder_that_is_there(page):  # noqa: F811
    page.evaluate("""() => { window.__taken = { path: 'F:/work/atlas', now: 'F:/work/atlas-2', taken: true };
      window.__fixtureReply = (method) => method === 'folder_there' ? { result: window.__taken } : void (method === 'send' && (window.__taken = null)); }""")
    page.locator('.session-row[data-id="fixture-session"]').click()
    expect(page.locator("#folder-chip")).to_be_visible()
    page.locator("#prompt").fill("Дальше")
    page.keyboard.press("Enter")
    expect(page.locator("#folder-chip")).to_be_hidden()


def test_what_went_well_by_itself_is_said_without_alarm(page):  # noqa: F811
    page.evaluate("() => { window.__fixture.send('toast', { good: 'Проект теперь здесь: F:/work/atlas-2.' }); }")
    note = page.locator("#toasts .toast")
    expect(note).to_have_text("Проект теперь здесь: F:/work/atlas-2.")
    expect(note).not_to_have_class(re.compile("error"))


def test_the_folders_own_menu_takes_the_project_elsewhere(page):  # noqa: F811
    page.locator('.session-row[data-id="fixture-session"]').click()
    page.evaluate("() => { window.__fixtureReply = (method) => method === 'folder_moved' ? { result: null } : undefined; }")
    page.locator('[data-action="folder-menu"]').first.click()
    page.locator("#popover").get_by_role("menuitem", name="Папку проекта перенесли…").click()
    page.wait_for_function("window.__fixture.calls.some((call) => call.method === 'folder_moved' && call.args.title.startsWith('Где теперь папка «'))")
