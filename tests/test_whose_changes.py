"""Whose the changes in a project's folder are (sim_gui/services/whose.py): this chat's, another chat's, or the user's and of other programs."""
from __future__ import annotations

import os

import pytest

from sim_gui.services import whose
from test_frontend import page, preload  # noqa: F401 (fixture)
from test_retry_tray_icons import ENGINE, FakeProcess, bridge_with_chat


def answer(*files, tools=(), complete=True, followed=True, at=2000.0, **more):
    return {"role": "assistant", "complete": complete, "ended": at, "turn_files": [{"path": file} for file in files], "blocks": [{"type": "tool", "name": name, "args": args, "state": "done"} for name, args in tools],
            **({"commands_followed": True} if followed else {}), **more}


def chat(identifier, *messages, project="C:/work/shop" if os.name == "nt" else "/work/shop", **more):
    return {"id": identifier, "title": f"Chat {identifier}", "project": project, "created": 1000.0, "updated": "2026-12-29", "status": "idle", "messages": list(messages), **more}


def summary(*files):
    return {"count": len(files), "added": 100, "files": [{"path": file, "mark": "m-" + file, "added": 10, "removed": 1, "chars_added": 5, "chars_removed": 0} for file in files]}


def told(session, changes, *others):
    out = whose.told_apart(session, changes, others)
    return {row["path"]: row.get("whose") if "by" not in row else row["by"]["title"] for row in out["files"]}, out.get("own")


def test_three_whose_and_one_by_two():
    one = chat("one", {"role": "user"}, answer("src/cart.ts", tools=[("run_command", {"cmd_command": "npm test"})]), answer(tools=[("edit_file", {"path": "src/total.ts"})]))
    two = chat("two", answer("src/banner.ts", "src/cart.ts"))
    out = whose.told_apart(one, summary("README.md", "src/banner.ts", "src/cart.ts", "src/total.ts"), [one, two])
    assert [(row["path"], row["whose"]) for row in out["files"]] == [("src/cart.ts", "own"), ("src/total.ts", "own"), ("README.md", "other"), ("src/banner.ts", "chat")]
    assert out["files"][0]["also"] == {"id": "two", "title": "Chat two"} and out["files"][3]["by"]["title"] == "Chat two" and out["own"] == {"count": 2, "added": 20, "removed": 2, "chars_added": 10, "chars_removed": 0}
    # Told anew, nothing of the time before stays.
    assert told(one, out)[0] == {"src/cart.ts": "own", "src/total.ts": "own", "README.md": "other", "src/banner.ts": "other"}


def test_a_file_is_one_however_it_is_written():
    root = "C:\\Work\\Shop" if os.name == "nt" else "/work/shop"
    one = chat("one", answer(os.path.join(root, "src", "Cart.ts"), tools=[("write_file", {"path": "./src/../src/b.ts"})]), project=root)
    assert told(one, summary("src/Cart.ts", "src/b.ts"))[0] == {"src/Cart.ts": "own", "src/b.ts": "own"}
    # Another chat of a folder inside this one; one of another project; and one that wrote before this chat began.
    inner, far, old = chat("in", answer("a.ts"), project=os.path.join(root, "src")), chat("far", answer("src/a.ts"), project=root + "2"), chat("old", answer("src/c.ts", at=500.0), project=root)
    assert told(one, summary("src/a.ts", "src/c.ts"), inner, far, old)[0] == {"src/a.ts": "Chat in", "src/c.ts": "other"}


@pytest.mark.parametrize("message, can", [
    (answer("a", tools=[("run_command", {})], followed=False), False), (answer("a", tools=[("run_command", {})]), True), (answer(tools=[("read_file", {})], followed=False), True),
    (answer(tools=[("mcp__files__write", {})]), False), (answer(tools=[("mcp__browser__browser_click", {})]), True),
])
def test_where_it_cannot_be_told_the_list_is_as_it_was(message, can):
    one, changes = chat("one", message), summary("a", "b")
    assert (whose.told_apart(one, changes, []) == changes) is not can and whose.told(one) is can


def test_while_an_answer_is_written_a_new_change_is_this_chats():
    one = chat("one", answer("a"), answer(complete=False, tools=[("run_command", {})], followed=False), status="running")
    one["changes"] = {"files": [{"path": "a", "mark": "m-a", "whose": "own"}, {"path": "README.md", "mark": "m-README.md", "whose": "other"}, {"path": "b", "mark": "older", "whose": "other"}]}
    assert told(one, summary("a", "README.md", "b", "c"))[0] == {"a": "own", "README.md": "other", "b": "own", "c": "own"}


@ENGINE
def test_the_chat_that_is_looked_at_hears_of_another_ones_change(tmp_path):
    app, bridge, session = bridge_with_chat(tmp_path)
    other = bridge.store.create(str(tmp_path), {})
    other["title"] = "Banner"
    bridge.sessions[other["id"]] = other
    bridge.processes[session["id"]] = bridge.processes[other["id"]] = FakeProcess()
    try:
        bridge.visible = session["id"]
        session["messages"].append({"id": "a", **answer("mine.txt")})
        session["changes"] = bridge.whose(session, summary("mine.txt", "banner.txt"))
        assert session["changes"]["own"]["count"] == 1 and session["changes"]["files"][1]["whose"] == "other"
        other["messages"] = [{"id": "b", "role": "assistant", "complete": False, "blocks": []}]
        bridge.receive(other["id"], {"type": "turn_files", "payload": {"files": [{"path": "banner.txt"}], "complete": True, "followed": True}})
        assert session["changes"]["files"][1]["by"] == {"id": other["id"], "title": "Banner"}
    finally:
        bridge.close()


CHANGES = """(own) => { const s = window.__fixture.session, file = (path, more) => ({ path, status: 'M', added: 4, removed: 1, chars_added: 40, chars_removed: 9, old_bytes: 10, new_bytes: 20, mark: path, ...more });
  s.status = 'idle'; s.changes = { scope: 'session', count: 4, added: 16, removed: 4, chars_added: 1, chars_removed: 1, files: [...(own ? [file('src/cart.ts', { whose: 'own', also: { id: 'x', title: 'Скидки' } })] : []), file('src/banner.ts', { whose: 'chat', by: { id: 'two', title: 'Баннер' } }), file('README.md', { whose: 'other' })],
    own: { count: own ? 1 : 0, added: own ? 4 : 0, removed: 1, chars_added: 40, chars_removed: 9 } }; window.__fixture.emit(); }"""


def test_the_card_counts_only_what_this_chat_changed(page):  # noqa: F811
    page.set_default_timeout(8000)
    page.locator('.session-row[data-id="fixture-session"]').first.click()
    page.evaluate(CHANGES, True)
    card = page.locator("#change-card")
    card.locator(".change-card-others").wait_for()
    assert "Изменено файлов: 1" in card.inner_text() and card.inner_text().split()[3:6] == ["+4", "−1", "строки"] and card.locator(".change-card-others").inner_text() == "Файлов в этой папке изменил не этот чат: 2"
    card.locator(".change-card-others").click()
    rows = page.locator("#session-change-list")
    rows.locator(".change-group").first.wait_for()
    assert [" ".join(text.split()) for text in rows.locator(".change-group").all_inner_texts()] == ["Этот чат 1", "Не этот чат 2"]
    assert rows.locator(".change-whose").all_inner_texts() == ["и чат «Скидки»", "чат «Баннер»", "ты или другая программа"]
    # It has written nothing itself: no card under its answer, and the list still tells of the others.
    page.evaluate(CHANGES, False)
    page.wait_for_function("document.querySelector('#change-card').classList.contains('hidden')")
    assert [" ".join(text.split()) for text in rows.locator(".change-group").all_inner_texts()] == ["Не этот чат 2"]


def test_a_chat_read_before_is_read_on_from_there():
    def answer(name, at, **more): return {"id": name, "role": "assistant", "complete": True, "ended": at, "blocks": [{"type": "tool", "name": "edit_file", "state": "done", "args": {"path": name + ".py"}}], **more}  # noqa: E306
    chat = {"id": "read-on", "project": "C:/work/atlas" if os.name == "nt" else "/work/atlas", "messages": [answer("a", "2026-12-01T10:00:00"), answer("b", "2026-12-02T10:00:00")]}
    said = lambda since="2026-11-01T00:00:00": sorted(whose.written(chat, chat["project"], whose.moment(since)))
    assert said() == ["a.py", "b.py"] and said("2026-12-02T00:00:00") == ["b.py"]
    chat["messages"][-1]["blocks"].append({"type": "tool", "name": "write_file", "state": "done", "args": {"path": "late.py"}})  # the last answer was not finished
    chat["messages"].append(answer("c", "2026-12-03T10:00:00"))
    assert said() == ["a.py", "b.py", "c.py", "late.py"]
    del chat["messages"][1:]  # cut back to the first
    assert said() == ["a.py"]
    chat["messages"].append(answer("d", "2026-12-04T10:00:00"))
    assert said() == ["a.py", "d.py"] and said("2026-12-04T00:00:00") == ["d.py"]
    chat["messages"] = []
    assert said() == []
