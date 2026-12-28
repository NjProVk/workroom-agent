"""A chat deleted for good leaves neither its working copy of the project nor an empty branch behind, and no work is lost with it."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import time

import pytest

from sim_gui.services import worktrees
from test_qt_bridge import spin_until
from test_worktrees import bridge_on, git, repo  # noqa: F401 (fixture)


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


def branches(project):
    return {line.strip("*+ ") for line in git(project, "branch").splitlines()}


def made(repo, tmp_path, name="chat-1"):  # noqa: F811
    return worktrees.create(tmp_path / "data", str(repo), name, "workroom/" + name)


def commit(folder, text, message="the agent's own"):
    Path(folder, "app.py").write_text(text, encoding="utf-8")
    git(folder, "commit", "-qam", message)


def test_an_untouched_branch_goes_with_its_folder(repo, tmp_path):  # noqa: F811
    info = made(repo, tmp_path)
    assert worktrees.unmerged(info) is None
    assert worktrees.retire(info["root"], info, "Prices") == ("", "")
    assert not Path(info["root"]).exists() and branches(repo) == {"main"}
    assert not any((tmp_path / "data" / "worktrees").rglob("*.py"))


def test_work_that_is_nowhere_else_stays_on_its_branch(repo, tmp_path):  # noqa: F811
    info = made(repo, tmp_path)
    commit(info["root"], "print('two')\n")
    Path(info["root"], "new.py").write_text("n = 1\n", encoding="utf-8")
    assert worktrees.unmerged(info) == {"branch": "workroom/chat-1", "commits": 1, "loose": True, "hidden": []}
    assert worktrees.retire(info["root"], info, "Prices") == ("", "")
    assert not Path(info["root"]).exists() and "workroom/chat-1" in branches(repo)
    assert git(repo, "show", "workroom/chat-1:new.py") == "n = 1\n" and git(repo, "show", "workroom/chat-1:app.py") == "print('two')\n"
    assert git(repo, "log", "-1", "--format=%s", "workroom/chat-1").strip() == "Prices"


def test_a_merged_branch_goes(repo, tmp_path):  # noqa: F811
    info = made(repo, tmp_path)
    commit(info["root"], "print('two')\n")
    assert worktrees.merge(info, "Prices")["ok"] and worktrees.unmerged(info) is None
    worktrees.retire(info["root"], info, "Prices")
    assert branches(repo) == {"main"} and git(repo, "show", "main:app.py") == "print('two')\n"


def test_neither_a_hook_nor_a_missing_name_loses_the_work(repo, tmp_path, monkeypatch):  # noqa: F811
    info = made(repo, tmp_path)
    hook = Path(repo, ".git", "hooks", "pre-commit")
    hook.parent.mkdir(exist_ok=True)
    hook.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    hook.chmod(0o755)
    git(repo, "config", "--unset", "user.email")
    git(repo, "config", "--unset", "user.name")
    git(repo, "config", "commit.gpgsign", "true")
    for name in ("GIT_CONFIG_GLOBAL", "GIT_CONFIG_SYSTEM"):
        monkeypatch.setenv(name, os.devnull)
    git(repo, "config", "user.useConfigOnly", "true")
    Path(info["root"], "app.py").write_text("print('two')\n", encoding="utf-8")
    assert worktrees.retire(info["root"], info, "Prices") == ("", "")
    assert git(repo, "show", "workroom/chat-1:app.py") == "print('two')\n"


def test_work_off_every_branch_gets_one(repo, tmp_path):  # noqa: F811
    info = made(repo, tmp_path)
    git(info["root"], "checkout", "-q", "--detach")
    commit(info["root"], "print('two')\n")
    assert worktrees.retire(info["root"], info, "Prices") == ("", "")
    (kept,) = branches(repo) - {"main"}
    assert kept.startswith("workroom/chat-1") and git(repo, "show", kept + ":app.py") == "print('two')\n"


@pytest.mark.parametrize("committed", [True, False])
def test_a_repository_inside_is_no_part_of_the_branch(repo, tmp_path, committed):  # noqa: F811
    info = made(repo, tmp_path)
    inside = Path(info["root"], "web", "клон")
    inside.mkdir()
    git(inside, "init", "-q")
    (inside / "own.txt").write_text("here only", encoding="utf-8")
    if committed:
        git(inside, "add", "-A")
        git(inside, "-c", "user.name=T", "-c", "user.email=t@example.com", "commit", "-qm", "own")
    assert worktrees.retire(info["root"], info, "Prices") == ("inside", "web/клон")
    assert (inside / "own.txt").exists() and "workroom/chat-1" in branches(repo)
    assert worktrees.retire(info["root"], info, "Prices", drop=True) == ("", "")  # given up by the user
    assert not Path(info["root"]).exists() and branches(repo) == {"main"}


def test_the_folder_stays_when_the_project_cannot_be_asked(repo, tmp_path):  # noqa: F811
    info = made(repo, tmp_path)
    Path(info["root"], "new.py").write_text("n = 1\n", encoding="utf-8")
    repo.rename(repo.with_name("shop-2"))
    for known in (info, None):
        assert worktrees.retire(info["root"], known, "Prices")[0] == "git" and Path(info["root"], "new.py").exists()


@pytest.mark.skipif(os.name != "nt", reason="junctions")
@pytest.mark.parametrize("way", ["keep", "drop", "menu"])
def test_a_folder_of_the_project_linked_into_the_copy_is_not_emptied(repo, tmp_path, way):  # noqa: F811
    """Dependencies are not in a worktree, so they are linked there; `git worktree remove` went through the link."""
    (repo / ".gitignore").write_text("node_modules/\n", encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "ignore")
    for name in ("node_modules", "data"):
        (repo / name / "deep").mkdir(parents=True)
        (repo / name / "deep" / "file.txt").write_text("needed", encoding="utf-8")
    info = made(repo, tmp_path)
    for name in ("node_modules", "data"):
        subprocess.run(["cmd", "/c", "mklink", "/J", str(Path(info["root"], name)), str(repo / name)], capture_output=True, check=True)
    worktrees.remove(info) if way == "menu" else worktrees.retire(info["root"], info, "Prices", drop=way == "drop")
    assert not Path(info["root"]).exists()
    assert all((repo / name / "deep" / "file.txt").read_text(encoding="utf-8") == "needed" for name in ("node_modules", "data"))


@pytest.mark.parametrize("trouble", ["broken", "talks"])
def test_a_branch_git_cannot_tell_of_stays(repo, tmp_path, monkeypatch, trouble):  # noqa: F811
    info = made(repo, tmp_path)
    commit(info["root"], "print('two')\n")
    if trouble == "broken":
        gone = repo / ".git" / "refs" / "remotes" / "origin" / "old"
        gone.parent.mkdir(parents=True)
        gone.write_text("1" * 40 + "\n", encoding="utf-8")
    else:
        monkeypatch.setenv("GIT_TRACE", "1")
    assert worktrees.unmerged(info)["branch"] == "workroom/chat-1"
    worktrees.retire(info["root"], info, "Prices")
    monkeypatch.delenv("GIT_TRACE", raising=False)
    assert "workroom/chat-1" in branches(repo)


@pytest.fixture
def library(tmp_path):
    """Somebody's repository, to be cloned or taken in as a submodule."""
    folder = tmp_path / "library"
    folder.mkdir()
    git(folder, "init", "-q", "-b", "main")
    (folder / "pay.py").write_text("rate = 1\n", encoding="utf-8")
    git(folder, "add", "-A")
    git(folder, *WHO, "commit", "-qm", "start")
    return folder


WHO = ("-c", "user.name=T", "-c", "user.email=t@example.com")


@pytest.mark.parametrize("what", ["nothing", "edit", "commit", "stash"])
@pytest.mark.parametrize("how", ["submodule", "clone"])
def test_work_in_a_repository_inside_holds_the_folder(repo, library, tmp_path, how, what):  # noqa: F811
    files = ("-c", "protocol.file.allow=always")
    if how == "submodule":
        git(repo, *files, "submodule", "add", "-q", str(library), "lib")
        git(repo, "commit", "-qm", "with a library")
    info = made(repo, tmp_path)
    inside = Path(info["root"], "lib")
    git(info["root"], *files, *(("submodule", "update", "--init", "-q") if how == "submodule" else ("clone", "-q", str(library), "lib")))
    if what != "nothing":
        (inside / "pay.py").write_text("rate = 2\n", encoding="utf-8")
    if what in {"commit", "stash"}:
        git(inside, *WHO, *(("commit", "-qam", "half a day of work") if what == "commit" else ("stash", "-q")))
    if what != "nothing":
        assert worktrees.unmerged(info)["loose"]
    assert worktrees.retire(info["root"], info, "Prices") == (("", "") if what == "nothing" else ("inside", "lib"))
    assert inside.exists() is (what != "nothing")


def test_files_git_does_not_see_are_named_and_hold_a_folder_nobody_was_asked_about(repo, tmp_path):  # noqa: F811
    (repo / ".gitignore").write_text(".env\nout/\n*.db\nnode_modules/\n*.log\n", encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "ignore")
    (repo / ".env").write_text("KEY=1", encoding="utf-8")
    info = made(repo, tmp_path)
    root = Path(info["root"])
    for name, text in ((".env", "KEY=1"), ("run.log", "x"), ("node_modules/a.js", "x"), ("out/Звіт.txt", "three days"), ("shop.db", "orders")):
        (root / name).parent.mkdir(exist_ok=True)
        (root / name).write_text(text, encoding="utf-8")
    # The key is the project's own, and the rest is made anew by itself.
    assert worktrees.unmerged(info) == {"branch": "workroom/chat-1", "commits": 0, "loose": False, "hidden": ["out/Звіт.txt", "shop.db"]}
    assert worktrees.retire(str(root), info, "Prices", unasked=True) == ("hidden", "out/Звіт.txt, shop.db") and (root / "shop.db").exists()
    assert worktrees.retire(str(root), info, "Prices") == ("", "") and not root.exists()


def test_a_library_taken_without_its_history_is_no_work(repo, library, tmp_path):  # noqa: F811
    """The commit the project names may stand on no branch that was fetched."""
    files = ("-c", "protocol.file.allow=always")
    git(repo, *files, "submodule", "add", "-q", str(library), "lib")
    git(repo, "commit", "-qm", "with a library")
    git(library, *WHO, "commit", "-qm", "more", "--allow-empty", "--amend")  # what the project names is on no branch any more
    info = made(repo, tmp_path)
    git(info["root"], *files, "submodule", "update", "--init", "-q")
    assert worktrees.unmerged(info) is None and worktrees.retire(info["root"], info, "Prices") == ("", "")


@pytest.mark.parametrize("what", ["nothing", "edit", "commit"])
def test_a_working_copy_inside_the_copy_goes_unless_there_is_work_in_it(repo, tmp_path, what):  # noqa: F811
    """What agents make for themselves; its commits are in the project's own repository."""
    (repo / ".gitignore").write_text(".worktrees/\n", encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "ignore")
    info = made(repo, tmp_path)
    inside = Path(info["root"], ".worktrees", "try")
    git(info["root"], "worktree", "add", "-q", "-b", "try", str(inside))
    if what == "edit":
        (inside / "app.py").write_text("print('two')\n", encoding="utf-8")
    if what == "commit":
        commit(inside, "print('two')\n")
    assert worktrees.unmerged(info) == (None if what != "edit" else {"branch": "workroom/chat-1", "commits": 0, "loose": True, "hidden": []})
    assert worktrees.retire(info["root"], info, "Prices") == (("inside", ".worktrees/try") if what == "edit" else ("", ""))
    assert "try" in branches(repo) and len(git(repo, "worktree", "list").splitlines()) == (3 if what == "edit" else 1)


def test_a_copy_without_its_git_is_not_taken_for_a_part_of_what_lies_around_it(repo, tmp_path):  # noqa: F811
    """People keep their home folder in git, and the app's data lie in it."""
    info = made(repo, tmp_path)
    git(tmp_path, "init", "-q", "-b", "main")
    git(tmp_path, *WHO, "commit", "-qm", "home", "--allow-empty")
    Path(info["root"], ".git").unlink()
    assert worktrees.read(info["root"]) is None and worktrees.unmerged(info)["loose"]
    why, said = worktrees.retire(info["root"], info, "Prices")
    assert why == "git" and "not a git repository" in said and Path(info["root"], "app.py").exists()
    assert git(tmp_path, "log", "--format=%s").split() == ["home"] and git(tmp_path, "diff", "--cached", "--name-only") == ""


def test_a_folder_full_of_files_git_does_not_see_is_named_once(repo, tmp_path, monkeypatch):  # noqa: F811
    (repo / ".gitignore").write_text("data/\nout/\n", encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "ignore")
    info = made(repo, tmp_path)
    for name in ("data/a/1.txt", "data/a/2.txt", "data/b/3.txt", "data/4.txt", "data/logs/5.txt", "out/one.txt"):
        for top in (repo, Path(info["root"])):
            (top / name).parent.mkdir(parents=True, exist_ok=True)
            (top / name).write_text(name, encoding="utf-8")
    assert worktrees.unmerged(info) is None  # all of it is in the project too
    for name in ("data/a/1.txt", "data/a/2.txt", "data/b/3.txt", "data/4.txt", "out/one.txt"):
        Path(info["root"], name).write_text("another", encoding="utf-8")
    assert worktrees.hidden(info) == ["data/ (4)", "out/one.txt"]
    real = worktrees.git
    monkeypatch.setattr(worktrees, "git", lambda folder, *args, **rest: (False, "it takes too long") if "--ignored" in args else real(folder, *args, **rest))
    assert worktrees.unmerged(info)["loose"] and worktrees.retire(info["root"], info, "Prices", unasked=True)[0] == "git"


@pytest.mark.skipif(os.name != "nt", reason="only Windows holds back a file that is open")
def test_a_copy_a_program_holds_open_goes_later(repo, tmp_path):  # noqa: F811
    info = made(repo, tmp_path)
    commit(info["root"], "print('two')\n")
    with open(Path(info["root"], "app.py"), "rb"):
        assert worktrees.retire(info["root"], info, "Prices") == ("open", "")
    assert "workroom/chat-1" in branches(repo) and worktrees.strays(tmp_path / "data", set(), 30) == []
    os.utime(info["root"], (time.time() - 7200, time.time() - 7200))
    assert worktrees.strays(tmp_path / "data", set(), 30) == [info["root"]]
    assert worktrees.retire(info["root"], None, "Prices") == ("", "") and not Path(info["root"]).exists()


def begun(bridge, app, text="Fix the price"):
    chat = bridge.send_message({"text": text})
    chat["status"] = "idle"
    bridge.fresh_sessions.discard(chat["id"])
    return chat


def deleted(app, bridge, chat):
    ask(app, bridge, "session_action", id=chat["id"], action="delete")


def test_a_chat_deleted_for_good_takes_its_copy_of_the_project_along(repo, tmp_path, monkeypatch):  # noqa: F811
    app, bridge = bridge_on(tmp_path, repo, "chat", monkeypatch)
    try:
        chat, other = begun(bridge, app), begun(bridge, app, "Write the docs")
        root, branch = Path(chat["worktree"]["root"]), chat["worktree"]["branch"]
        commit(root, "print('two')\n")
        deleted(app, bridge, chat)
        assert root.is_dir()  # it comes back from the trash as it was
        row = next(row for row in ask(app, bridge, "trash")["result"]["chats"] if row["id"] == chat["id"])
        assert row["branch"] == branch
        assert bridge.summary(other)["worktree"] == other["worktree"] and bridge.summary({**other, "worktree": None})["worktree"] is None
        assert "worktree" in bridge.summary({key: value for key, value in other.items() if key != "worktree"})
        ask(app, bridge, "trash_purge", id=chat["id"])
        assert not root.exists() and branch in branches(repo)
        assert Path(other["worktree"]["root"]).is_dir() and other["worktree"]["branch"] in branches(repo)
        deleted(app, bridge, other)
        ask(app, bridge, "trash_purge", id=other["id"])
        assert not Path(other["worktree"]["root"]).exists() and branches(repo) == {"main", branch}
    finally:
        bridge.close()


def test_a_chat_back_from_a_daily_copy_works_in_the_project_when_its_own_copy_is_gone(repo, tmp_path, monkeypatch):  # noqa: F811
    app, bridge = bridge_on(tmp_path, repo, "chat", monkeypatch)
    try:
        chat = begun(bridge, app)
        bridge.store.save(chat)
        for old in bridge.backup_directory.glob("sessions-*"):
            old.unlink()
        copy = bridge.store.backup(bridge.backup_directory, 7)
        deleted(app, bridge, chat)
        ask(app, bridge, "trash_purge", id=chat["id"])
        assert not Path(chat["worktree"]["root"]).exists()
        assert ask(app, bridge, "backup_restore", name=copy.name, id=chat["id"])["error"] is None
        back = bridge.sessions[chat["id"]]
        assert back["project"] == str(repo.resolve()) and not back.get("worktree")
        assert ask(app, bridge, "files", id=chat["id"], path="")["error"] is None
    finally:
        bridge.close()


def test_the_work_on_a_branch_is_named_before_it_goes(repo, tmp_path, monkeypatch):  # noqa: F811
    app, bridge = bridge_on(tmp_path, repo, "chat", monkeypatch)
    try:
        chat, empty = begun(bridge, app), begun(bridge, app, "Nothing yet")
        commit(chat["worktree"]["root"], "print('two')\n")
        deleted(app, bridge, chat)
        deleted(app, bridge, empty)
        named = [{"branch": chat["worktree"]["branch"], "project": "shop", "commits": 1, "loose": False, "hidden": []}]
        assert ask(app, bridge, "trash_work", id="")["result"] == named == ask(app, bridge, "trash_work", id=chat["id"])["result"]
        assert ask(app, bridge, "trash_work", id=empty["id"])["result"] == []
        ask(app, bridge, "trash_purge", id="", work="drop")
        assert branches(repo) == {"main"} and not Path(chat["worktree"]["root"]).exists()
    finally:
        bridge.close()


def test_a_copy_two_chats_work_in_goes_with_the_last_of_them(repo, tmp_path, monkeypatch):  # noqa: F811
    """A chat made from another one works where that one does."""
    app, bridge = bridge_on(tmp_path, repo, "chat", monkeypatch)
    try:
        chat = begun(bridge, app)
        chat["messages"].append({"id": "a1", "role": "assistant", "complete": True, "blocks": [{"type": "content", "text": "Done"}]})
        fork = bridge.fork_session({"id": chat["id"], "message_id": "a1"})["session"]
        root = Path(chat["worktree"]["root"])
        assert fork["worktree"] == chat["worktree"]
        older = bridge.fork_session({"id": chat["id"], "message_id": "a1"})["session"]
        del older["worktree"]  # as they were until 0.11.2
        for row in (chat, fork):
            deleted(app, bridge, row)
            assert ask(app, bridge, "trash_work", id=row["id"])["result"] == []
            ask(app, bridge, "trash_purge", id=row["id"])
            assert root.is_dir()
        deleted(app, bridge, older)
        ask(app, bridge, "trash_purge", id=older["id"])
        assert not root.exists() and branches(repo) == {"main"}
    finally:
        bridge.close()


def test_a_chat_taken_back_before_it_began_leaves_no_branch(repo, tmp_path, monkeypatch):  # noqa: F811
    app, bridge = bridge_on(tmp_path, repo, "chat", monkeypatch)
    try:
        chat = bridge.send_message({"text": "Fix the price"})
        assert len(branches(repo)) == 2
        assert bridge.withdraw(chat, bridge.processes.get(chat["id"]))["deleted"]
        spin_until(app, lambda: branches(repo) == {"main"} and not Path(chat["worktree"]["root"]).exists())
    finally:
        bridge.close()


def test_what_older_versions_left_goes_after_a_month(repo, tmp_path, monkeypatch):  # noqa: F811
    app, bridge = bridge_on(tmp_path, repo, "chat", monkeypatch)
    try:
        chat = begun(bridge, app)
        old, young = made(repo, tmp_path, "chat-old"), made(repo, tmp_path, "chat-young")
        Path(old["root"], "new.py").write_text("n = 1\n", encoding="utf-8")
        long_ago = time.time() - 40 * 86400
        for info in (old, {"root": chat["worktree"]["root"]}):
            inside = Path(git(info["root"], "rev-parse", "--absolute-git-dir").strip())
            for path in [Path(info["root"]), *Path(info["root"]).rglob("*"), inside, *inside.rglob("*")]:
                os.utime(path, (long_ago, long_ago))
        bridge.maintain_storage()
        bridge.pool.waitForDone(20000)
        assert not Path(old["root"]).exists() and Path(young["root"]).is_dir() and Path(chat["worktree"]["root"]).is_dir()
        assert git(repo, "show", "workroom/chat-old:new.py") == "n = 1\n"
    finally:
        bridge.close()


def test_after_a_month_in_the_trash_a_copy_with_files_git_does_not_see_stays_and_is_told_of(repo, tmp_path, monkeypatch):  # noqa: F811
    (repo / ".gitignore").write_text("*.db\n", encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "ignore")
    app, bridge = bridge_on(tmp_path, repo, "chat", monkeypatch)
    told = []
    try:
        bridge.page_there = True
        bridge.changed.connect(lambda raw: told.append(json.loads(raw)["payload"]) if json.loads(raw)["type"] == "toast" else None)
        chat, plain = begun(bridge, app), begun(bridge, app, "Nothing to keep")
        root = Path(chat["worktree"]["root"])
        (root / "shop.db").write_text("orders", encoding="utf-8")
        for row in (chat, plain):
            deleted(app, bridge, row)
            bridge.store.connection.execute("UPDATE trash SET deleted='2026-01-01T00:00:00+00:00' WHERE id=?", (row["id"],))
        bridge.store.connection.commit()
        for _ in range(2):  # the second time nobody hears of it again
            bridge.maintain_storage()
            spin_until(app, lambda: not bridge.tasks, 30)
        assert (root / "shop.db").exists() and not Path(plain["worktree"]["root"]).exists() and bridge.store.trashed() == []
        assert len(told) == 1 and str(root) in told[0]["text"] and "shop.db" in told[0]["text"]
        assert worktrees.strays(bridge.settings.directory, set(), 30) == []
    finally:
        bridge.close()


from playwright.sync_api import expect  # noqa: E402

from test_frontend import page  # noqa: F401,E402 (fixture)


def trash(page, *work):  # noqa: F811
    page.evaluate("""(work) => { window.__fixture.trashWork = work; window.__fixture.trash = { days: 30, backups: [], chats: [
      { id: 'gone', title: 'Цены в корзине', project: 'F:/work/shop', branch: 'workroom/chat-1', deleted: new Date().toISOString(), messages: 2 }] }; }""", list(work))
    page.locator("#trash-button").click()
    return page.locator(".trash-modal")


def purged(page):  # noqa: F811
    return page.evaluate("window.__fixture.calls.filter((call) => call.method === 'trash_purge').map((call) => call.args)")


def test_the_trash_asks_about_work_that_is_only_on_a_branch(page):  # noqa: F811
    window, box = trash(page, {"branch": "workroom/chat-1", "project": "shop", "commits": 2, "loose": True}), page.locator(".settings-confirm")
    expect(window.locator(".trash-row small")).to_contain_text("shop · ⎇ workroom/chat-1 · ")
    window.locator('[data-action="trash-purge"]').click()
    expect(box).to_contain_text("Есть работа, которую не слили в проект: workroom/chat-1 (shop).")
    box.locator('[data-confirm="no"]').click()
    assert purged(page) == []
    window.locator('[data-action="trash-purge"]').click()
    box.get_by_role("button", name="Удалить, работу оставить").click()
    expect(box).to_have_count(0)
    assert purged(page) == [{"id": "gone", "work": "keep"}]
    window.locator('[data-action="trash-empty"]').click()
    expect(box).to_contain_text("workroom/chat-1 (shop)")
    box.get_by_role("button", name="Удалить всё").click()
    expect(box).to_have_count(0)
    assert purged(page)[1:] == [{"id": "", "work": "drop"}]


def test_the_trash_names_files_that_git_does_not_see(page):  # noqa: F811
    window = trash(page, {"branch": "workroom/chat-1", "project": "shop", "commits": 0, "loose": False, "hidden": ["a.db", "b.db", "c.db", "d.db", "out/e.xlsx"]})
    window.locator('[data-action="trash-purge"]').click()
    box = page.locator(".settings-confirm")
    expect(box).to_contain_text("Пропадут и файлы, которых не видит git: a.db, b.db, c.db, d.db и ещё 1.")
    expect(box).not_to_contain_text("не слили")
    expect(box.get_by_role("button")).to_have_count(2)
    box.get_by_role("button", name="Удалить навсегда").click()
    expect(box).to_have_count(0)
    assert purged(page) == [{"id": "gone", "work": "drop"}]


def test_the_trash_asks_as_ever_when_nothing_is_left_on_a_branch(page):  # noqa: F811
    trash(page).locator('[data-action="trash-purge"]').click()
    box = page.locator(".settings-confirm")
    expect(box).to_contain_text("Её больше нельзя будет восстановить из корзины.")
    expect(box.get_by_role("button")).to_have_count(2)
    box.locator('[data-confirm="yes"]').click()
    expect(box).to_have_count(0)
    assert purged(page) == [{"id": "gone", "work": "keep"}]


def test_a_chat_is_put_in_the_trash_with_its_branch_named(page):  # noqa: F811
    page.evaluate("""() => window.__fixture.send('session_summary', { ...window.__fixture.session, messages: undefined,
      worktree: { branch: 'workroom/chat-9', root: 'F:/w', repo: 'F:/work/atlas', project: 'F:/work/atlas' } })""")
    row = page.locator('.session-row[data-id="fixture-session"]')
    row.click(button="right")
    # Known from the first word of it, not from the next start of the app.
    expect(page.locator('#popover [data-action="worktree-merge"]')).to_have_count(1)
    page.locator('#popover [data-action="session-delete"]').click()
    expect(page.locator(".settings-confirm")).to_contain_text("Её ветка workroom/chat-9 и рабочая папка хранятся столько же.")
    page.locator('.settings-confirm [data-confirm="no"]').click()
    page.evaluate("() => window.__fixture.send('session_summary', { id: 'fixture-session', worktree: null })")  # merged and deleted
    row.click(button="right")
    expect(page.locator('#popover [data-action="session-delete"]')).to_have_count(1)
    expect(page.locator('#popover [data-action="worktree-merge"]')).to_have_count(0)
