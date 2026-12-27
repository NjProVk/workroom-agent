"""What a console command changes in a repository inside the project, in the workspace's other folders, and what cannot be put
back: said with the turn, not left out of it (sim_gui/engine/command_snapshots.py)."""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess

import pytest

from sim_gui.engine import command_snapshots
from sim_gui.engine.command_snapshots import CommandSnapshots, Record
from sim_gui.services import turns

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git is needed")


def git(folder, *words):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "core.autocrlf=false", *words], cwd=folder, check=True, capture_output=True)


def write(folder, files):
    for name, text in files.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(text, encoding="utf-8")


def there(folder):
    return {path.relative_to(folder).as_posix(): path.read_text(encoding="utf-8") for path in folder.rglob("*") if path.is_file() and ".git" not in path.relative_to(folder).parts}


def followed(copies, work, line="a command"):
    call = {"name": "run_command", "args": {"cmd_command": line}}
    copies.begin_turn()
    copies.pre_tool_use(call)
    work()
    copies.post_tool_use(call)
    return copies.take()


def put_back(writes, runtime):
    return turns.revert([{"role": "assistant", "turn_files": [{key: value for key, value in row.items() if key != "anchor"} for row in writes]}], 0, runtime)


@pytest.fixture
def shop(tmp_path):
    """A project with a repository of its own inside, another one nobody has committed to yet, and one git ignores."""
    shop = tmp_path / "shop"
    write(shop, {"top.txt": "top", ".gitignore": "/tools/\n", "api/server.txt": "server", "api/not-committed.txt": "the only copy", "new/a.txt": "a", "tools/own/run.txt": "run"})
    for name, commit in (("api", True), ("new", False), ("tools/own", True)):
        git(shop / name, "init", "-q")
        if commit:
            git(shop / name, "add", "server.txt" if name == "api" else ".")
            git(shop / name, "commit", "-qm", "first")
    return shop


def test_a_repository_inside_the_project_goes_back_with_the_turn(shop, tmp_path):
    before, runtime = there(shop), tmp_path / "chats" / "one"
    copies = CommandSnapshots(shop, runtime)

    def spoil():
        for name in ("top.txt", "api/server.txt", "new/a.txt", "tools/own/run.txt"):
            (shop / name).write_text("spoilt", encoding="utf-8")
        (shop / "api" / "not-committed.txt").unlink()
        write(shop, {"api/made/deep/x.txt": "x", "made/y.txt": "y"})
    writes = followed(copies, spoil)
    assert {Path(row["path"]).relative_to(shop).as_posix() for row in writes} == {"top.txt", "api/server.txt", "new/a.txt", "tools/own/run.txt", "api/not-committed.txt", "api/made/deep/x.txt", "made/y.txt"}
    assert copies.usable and not copies.missed and not copies.beyond
    put_back(writes, runtime)
    # The folders the command made are gone too.
    assert there(shop) == before and not (shop / "made").exists() and not (shop / "api" / "made").exists()
    # The same after the engine was started anew.
    copies = CommandSnapshots(shop, runtime)
    writes = followed(copies, lambda: (shop / "api" / "server.txt").write_text("again", encoding="utf-8"))
    put_back(writes, runtime)
    assert len(writes) == 1 and there(shop) == before


def test_a_chat_begun_by_an_older_version_lets_go_of_the_link(shop, tmp_path):
    # Its record held "api" as one link, and the add of a repository without a commit failed each time.
    runtime = tmp_path / "chats" / "one"
    old = Record(shutil.which("git"), shop, runtime / "core" / "shadow.git")
    old.begin()
    (old.folder / "info" / "exclude").write_text("node_modules/\n", encoding="utf-8")
    old.add("-A", "--", ".")
    assert b"160000" in old.call("ls-files", "-s", data=True)
    copies = CommandSnapshots(shop, runtime)
    writes = followed(copies, lambda: [(shop / name).write_text("spoilt", encoding="utf-8") for name in ("top.txt", "api/server.txt")])
    assert {Path(row["path"]).name for row in writes} == {"top.txt", "server.txt"}
    assert b"160000" not in copies.main.call("ls-files", "-s", data=True)


def test_the_workspaces_other_folders_are_followed_too(shop, tmp_path):
    site, inside, runtime = tmp_path / "site", shop / "api", tmp_path / "chats" / "one"
    write(site, {"index.html": "<p>"})
    before = there(shop), there(site)
    copies = CommandSnapshots(shop, runtime, folders=[site, inside])
    writes = followed(copies, lambda: [path.write_text("spoilt", encoding="utf-8") for path in (site / "index.html", inside / "server.txt")])
    assert {Path(row["path"]).name for row in writes} == {"index.html", "server.txt"} and len(writes) == 2
    put_back(writes, runtime)
    assert (there(shop), there(site)) == before


def test_the_project_may_lie_in_another_folder_of_the_workspace(shop, tmp_path):
    write(tmp_path / "work", {"notes.txt": "notes"})
    shutil.move(shop, tmp_path / "work" / "shop")
    shop, runtime = tmp_path / "work" / "shop", tmp_path / "chats" / "one"
    copies = CommandSnapshots(shop, runtime, folders=[tmp_path / "work"])
    writes = followed(copies, lambda: [path.write_text("spoilt", encoding="utf-8") for path in (shop / "top.txt", tmp_path / "work" / "notes.txt")])
    assert sorted(Path(row["path"]).name for row in writes) == ["notes.txt", "top.txt"]


def test_what_is_not_put_back_is_said(shop, tmp_path):
    runtime = tmp_path / "chats" / "one"
    write(tmp_path / "data", {f"{number}.csv": "1" for number in range(30)})
    copies = CommandSnapshots(shop, runtime, max_files=20, folders=[tmp_path / "data", tmp_path / "not there"])
    before = there(shop)

    def clone_and_drop():
        write(shop, {"cloned/readme.txt": "theirs"})
        git(shop / "cloned", "init", "-q")
        for path in sorted((shop / "api").rglob("*"), reverse=True):
            path.chmod(0o700)
        shutil.rmtree(shop / "api")
    writes = followed(copies, clone_and_drop)
    # A clone stays where it is; of a repository that was deleted the files come back, its commits do not.
    assert copies.beyond == {shop / "cloned": "made", shop / "api": "history", tmp_path / "data": "large"}
    assert {Path(row["path"]).name for row in writes} == {"server.txt", "not-committed.txt"}
    put_back(writes, runtime)
    assert there(shop) == {**before, "cloned/readme.txt": "theirs"}
    # The next turn has none of it but the folder that is too large.
    followed(copies, lambda: None)
    assert copies.beyond == {tmp_path / "data": "large"}


def test_what_went_without_a_copy_is_named(shop, tmp_path):
    # Git ignores them, and they are too large or too many to be recorded all the same: "done, 1 file" was all there was to read.
    write(shop, {".gitignore": "*.sqlite\ndata/\nraw/\n*.log\n", "server.log": "line", **{f"data/{number}.csv": "1" for number in range(120)}, **{f"raw/x/{number}.csv": "1" for number in range(120)}})
    for name in ("base.sqlite", "stays.sqlite"):
        (shop / name).write_bytes(b"0" * 1_100_000)
    copies = CommandSnapshots(shop, tmp_path / "chats" / "one")

    def clean():
        for path in [shop / "base.sqlite", shop / "server.log", shop / "top.txt", *(shop / "raw" / "x").iterdir()]:
            path.unlink()
        shutil.rmtree(shop / "data")
    writes = followed(copies, clean)
    assert [Path(row["path"]).name for row in writes] == ["top.txt"]
    assert copies.beyond == {shop / "base.sqlite": "lost", shop / "data": "lost", shop / "raw" / "x": "lost"}


def test_files_that_only_changed_hands_between_two_gits_are_no_change(shop, tmp_path):
    # `git init` in a folder of the project, or the .git of one inside deleted: every file in it looked made by the command,
    # and "revert this turn" would have deleted them.
    write(shop, {"docs/one.txt": "one", "docs/draft.tmp": "ignored by the project", ".gitignore": "/tools/\n*.tmp\n"})
    runtime, before = tmp_path / "chats" / "one", there(shop)
    copies = CommandSnapshots(shop, runtime)
    assert followed(copies, lambda: git(shop / "docs", "init", "-q")) == [] and not copies.beyond

    def no_git():
        for path in (shop / "api" / ".git").rglob("*"):
            path.chmod(0o700)
        shutil.rmtree(shop / "api" / ".git")
        (shop / "api" / "server.txt").write_text("spoilt", encoding="utf-8")
    writes = followed(copies, no_git)
    assert [Path(row["path"]).name for row in writes] == ["server.txt"] and copies.beyond == {shop / "api": "history"}
    put_back(writes, runtime)
    assert there(shop) == before


def test_git_is_asked_only_when_something_looks_different(shop, tmp_path, monkeypatch):
    copies, asked = CommandSnapshots(shop, tmp_path / "chats" / "one"), []
    real = Record.run
    monkeypatch.setattr(Record, "run", lambda self, *words, **more: (asked.append((self.top.name, [word for word in words if not word.startswith("-")][0])), real(self, *words, **more))[1])
    assert followed(copies, lambda: None) == [] and asked
    asked.clear()
    assert followed(copies, lambda: None) == [] and asked == []
    # Of the same length, a moment later.
    assert len(followed(copies, lambda: (shop / "api" / "server.txt").write_text("SERVER", encoding="utf-8"))) == 1
    assert {folder for folder, _word in asked} == {"api"} and sum(word == "cat-file" for _folder, word in asked) == 1


def test_a_file_git_ignores_that_a_command_made_is_followed_by_the_next(shop, tmp_path):
    runtime = tmp_path / "chats" / "one"
    (shop / ".gitignore").write_text(".env\n", encoding="utf-8")
    copies = CommandSnapshots(shop, runtime)
    assert followed(copies, lambda: (shop / ".env").write_text("KEY=1", encoding="utf-8")) == []
    writes = followed(copies, lambda: (shop / ".env").unlink())
    assert [Path(row["path"]).name for row in writes] == [".env"] and writes[0]["ignored"]
    put_back(writes, runtime)
    assert (shop / ".env").read_text(encoding="utf-8") == "KEY=1"


def test_more_contents_than_one_git_is_asked_for(shop, tmp_path, monkeypatch):
    monkeypatch.setattr(command_snapshots, "AT_ONCE", 7)
    runtime = tmp_path / "chats" / "one"
    write(shop, {f"many/{number}.txt": f"file {number}\n" * number for number in range(40)})
    before = there(shop)
    copies = CommandSnapshots(shop, runtime)
    writes = followed(copies, lambda: [path.write_text("same", encoding="utf-8") for path in (shop / "many").iterdir()])
    assert len(writes) == 40
    put_back(writes, runtime)
    assert there(shop) == before


@pytest.mark.skipif(os.name == "nt", reason="a link and a mode as other systems have them")
def test_a_link_goes_back_as_a_link_and_a_private_file_private(shop, tmp_path):
    # The text of a link was written into the file it led to.
    runtime = tmp_path / "chats" / "one"
    write(shop, {"v1.txt": "one", "v2.txt": "two", "key.pem": "key", "run.sh": "echo"})
    (shop / "key.pem").chmod(0o600)
    (shop / "run.sh").chmod(0o755)
    (shop / "current").symlink_to("v1.txt")
    (shop / "folder").symlink_to("api")
    copies = CommandSnapshots(shop, runtime)

    def work():
        for name, to in (("current", "v2.txt"), ("folder", "new")):
            (shop / name).unlink()
            (shop / name).symlink_to(to)
        for name in ("key.pem", "run.sh"):
            (shop / name).unlink()
    writes = followed(copies, work)
    assert sorted(Path(row["path"]).name for row in writes) == ["current", "folder", "key.pem", "run.sh"]
    put_back(writes, runtime)
    assert os.readlink(shop / "current") == "v1.txt" and os.readlink(shop / "folder") == "api"
    assert (shop / "v1.txt").read_text() == "one" and (shop / "v2.txt").read_text() == "two"
    assert (shop / "key.pem").stat().st_mode & 0o777 == 0o600 and (shop / "run.sh").stat().st_mode & 0o777 == 0o755
