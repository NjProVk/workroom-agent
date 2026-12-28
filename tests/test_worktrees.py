"""Git worktrees: a chat, a scheme's run or a webhook's run on a branch of its own, in a folder of its
own, merged into the project or deleted from the chat's menu."""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

from sim_gui.services import worktrees
from sim_gui.services.wrong import Wrong
from test_qt_bridge import spin_until


def git(folder, *args):
    return subprocess.run(["git", *args], cwd=folder, capture_output=True, text=True, check=True).stdout


def branch_gone(folder, name):
    """For a wait while the app deletes a branch in the background: on Windows a `git branch` run at
    that moment can fail (exit 128) on a file being replaced, which only means "not yet"."""
    listed = subprocess.run(["git", "branch"], cwd=folder, capture_output=True, text=True)
    return listed.returncode == 0 and name not in listed.stdout


def text_now(path):
    """For a wait while git writes a file in the background: on Windows git replaces a file by deleting
    it and writing it anew, and a read in between finds nothing, which only means "not yet"."""
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return None


@pytest.fixture
def repo(tmp_path):
    project = tmp_path / "shop"
    (project / "web").mkdir(parents=True)
    git(project, "init", "-q", "-b", "main")
    git(project, "config", "user.email", "t@example.com")
    git(project, "config", "user.name", "T")
    (project / "app.py").write_text("print('one')\n", encoding="utf-8")
    (project / "web" / "index.html").write_text("<p>one</p>\n", encoding="utf-8")
    git(project, "add", "-A")
    git(project, "commit", "-qm", "start")
    return project


def test_a_worktree_is_made_merged_and_deleted(repo, tmp_path):
    data = tmp_path / "data"
    info = worktrees.create(data, str(repo), "chat-1a2b", "workroom/chat-1a2b")
    work = info["root"]
    assert info["branch"] == "workroom/chat-1a2b" and info["base"] == "main" and info["path"] == work
    assert work.endswith("shop") and str(data) in work  # in the app's data folder, named as the project
    with open(f"{work}/app.py", "w", encoding="utf-8") as file:
        file.write("print('two')\n")
    # The project's own working copy is untouched until the branch is merged.
    assert (repo / "app.py").read_text(encoding="utf-8") == "print('one')\n"
    merged = worktrees.merge(info, "Price fix")
    assert merged["ok"] and merged["target"] == "main"
    assert (repo / "app.py").read_text(encoding="utf-8") == "print('two')\n"
    assert "Merge workroom/chat-1a2b" in git(repo, "log", "-1", "--format=%s")
    worktrees.remove(info)
    assert "workroom/chat-1a2b" not in git(repo, "branch") and not Path(work).exists()
    assert set(worktrees.known(str(repo))) == {repo.resolve()}


def test_a_shared_branch_is_taken_again_and_a_subfolder_maps_into_it(repo, tmp_path):
    data = tmp_path / "data"
    first = worktrees.create(data, str(repo / "web"), "shared-site", "workroom/site")
    again = worktrees.create(data, str(repo / "web"), "shared-site", "workroom/site")
    assert first["root"] == again["root"] and first["path"].endswith("web") and first["repo"] == str(repo.resolve())
    worktrees.remove(first)


def test_the_persons_own_worktree_on_a_disk_that_is_not_there_is_not_forgotten(repo, tmp_path):
    own, away = tmp_path / "usb" / "shop", tmp_path / "unplugged"
    git(repo, "worktree", "add", "-q", "-b", "mine", str(own))
    own.parent.rename(away)
    info = worktrees.create(tmp_path / "data", str(repo), "chat-1", "workroom/chat-1")
    worktrees.remove(info)
    away.rename(own.parent)
    assert git(own, "status", "--porcelain") == "" and git(own, "branch", "--show-current").strip() == "mine"
    assert "chat-1" not in git(repo, "worktree", "list") + git(repo, "branch")


def test_a_shared_folder_that_was_deleted_by_hand_is_made_again(repo, tmp_path):
    info = worktrees.create(tmp_path / "data", str(repo), "shared-1", "workroom/shared-1")
    shutil.rmtree(info["root"])
    again = worktrees.create(tmp_path / "data", str(repo), "shared-1", "workroom/shared-1")
    assert again["root"] == info["root"] and Path(again["path"], "app.py").exists() and git(again["root"], "branch", "--show-current").strip() == "workroom/shared-1"


def test_a_shared_branch_is_taken_again_after_the_project_was_moved(repo, tmp_path):
    first = worktrees.create(tmp_path / "data", str(repo), "shared-1", "workroom/shared-1")
    Path(first["root"], "new.py").write_text("n = 1\n", encoding="utf-8")
    project = repo.rename(tmp_path / "shop-2")
    git(project, "worktree", "repair", first["root"])
    again = worktrees.create(tmp_path / "data", str(project), "shared-1", "workroom/shared-1")
    assert Path(again["root"]) == Path(first["root"]).resolve() and Path(again["path"], "new.py").exists() and again["repo"] == str(project.resolve())


def test_a_folder_git_no_longer_knows_is_set_aside_and_one_it_cannot_tell_of_is_left(repo, tmp_path, monkeypatch):
    info = worktrees.create(tmp_path / "data", str(repo), "shared-1", "workroom/shared-1")
    Path(info["root"], "new.py").write_text("n = 1\n", encoding="utf-8")
    real = worktrees.git
    monkeypatch.setattr(worktrees, "git", lambda folder, *args, **rest: (False, "it takes too long") if args[:2] == ("worktree", "list") else real(folder, *args, **rest))
    with pytest.raises(ValueError, match="too long"):
        worktrees.create(tmp_path / "data", str(repo), "shared-1", "workroom/shared-1")
    monkeypatch.undo()
    assert Path(info["root"], "new.py").exists()
    for name in ("one", "two"):  # cloned anew into the same place, twice
        shutil.rmtree(repo / ".git", onexc=lambda remove, path, _error: (os.chmod(path, 0o700), remove(path)))
        git(repo, "init", "-q", "-b", "main")
        git(repo, "config", "user.email", "t@example.com")
        git(repo, "config", "user.name", "T")
        git(repo, "add", "-A")
        git(repo, "commit", "-qm", name)
        info = worktrees.create(tmp_path / "data", str(repo), "shared-1", "workroom/shared-1")
        assert not Path(info["root"], "new.py").exists() and Path(info["root"], "app.py").exists()
    aside = sorted(Path(info["root"]).parent.parent.glob("shared-1-*"))
    assert [path.name for path in aside] == ["shared-1-1", "shared-1-2"] and Path(info["aside"]).parent == aside[1]
    assert (aside[0] / "shop" / "new.py").read_text(encoding="utf-8") == "n = 1\n"


def test_a_conflict_leaves_the_project_as_it_was(repo, tmp_path):
    info = worktrees.create(tmp_path / "data", str(repo), "chat-c0ff", "workroom/chat-c0ff")
    with open(f"{info['root']}/app.py", "w", encoding="utf-8") as file:
        file.write("print('branch')\n")
    (repo / "app.py").write_text("print('main')\n", encoding="utf-8")
    git(repo, "commit", "-qam", "main moves on")
    merged = worktrees.merge(info, "Clash")
    assert not merged["ok"] and "taken back" in merged["error"]
    assert git(repo, "status", "--porcelain") == "" and (repo / "app.py").read_text(encoding="utf-8") == "print('main')\n"
    worktrees.remove(info)


def conflict(repo, tmp_path):
    """The person's own merge in the project, its conflict resolved by hand and not committed; and a chat with a branch of its own."""
    info = worktrees.create(tmp_path / "data", str(repo), "chat-f00d", "workroom/chat-f00d")
    Path(info["root"], "app.py").write_text("print('chat')\n", encoding="utf-8")
    git(repo, "switch", "-qc", "colleague")
    (repo / "app.py").write_text("print('colleague')\n", encoding="utf-8")
    (repo / "new.py").write_text("print('their new file')\n", encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "theirs")
    git(repo, "switch", "-q", "main")
    (repo / "app.py").write_text("print('main')\n", encoding="utf-8")
    git(repo, "commit", "-qam", "ours")
    subprocess.run(["git", "merge", "-q", "colleague"], cwd=repo, capture_output=True)
    return info


@pytest.mark.parametrize("resolved", [True, False])
def test_a_merge_of_the_persons_own_is_not_touched(repo, tmp_path, resolved):
    info = conflict(repo, tmp_path)
    if resolved:
        (repo / "app.py").write_text("print('both, by hand')\n", encoding="utf-8")
        git(repo, "add", "app.py")
    before = git(repo, "status", "--porcelain"), (repo / "app.py").read_bytes()
    with pytest.raises(Wrong, match="merge in the project is not finished") as refused:
        worktrees.merge(info, "Price fix")
    assert refused.value.told["key"] == "worktreeHalfDone" and refused.value.told["values"] == {"what": "merge"}
    assert (git(repo, "status", "--porcelain"), (repo / "app.py").read_bytes()) == before and (repo / "new.py").is_file()
    assert git(repo, "rev-parse", "--verify", "MERGE_HEAD")
    # Theirs finished, the chat's goes in: the refusal holds nothing up for longer.
    (repo / "app.py").write_text("print('chat')\n", encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "merged by hand")
    assert worktrees.merge(info, "Price fix")["ok"]
    worktrees.remove(info)


def test_a_rebase_of_the_persons_own_is_not_touched(repo, tmp_path):
    info = conflict(repo, tmp_path)
    git(repo, "merge", "--abort")
    subprocess.run(["git", "rebase", "colleague"], cwd=repo, capture_output=True)
    with pytest.raises(Wrong, match="rebase in the project is not finished"):
        worktrees.merge(info, "Price fix")
    worktrees.remove(info)


def test_a_change_of_the_persons_own_that_stands_in_the_way_stays(repo, tmp_path):
    info = worktrees.create(tmp_path / "data", str(repo), "chat-beef", "workroom/chat-beef")
    Path(info["root"], "app.py").write_text("print('chat')\n", encoding="utf-8")
    (repo / "app.py").write_text("print('not committed yet')\n", encoding="utf-8")
    refused = worktrees.merge(info, "Price fix")
    assert not refused["ok"] and "app.py" in refused["error"]
    assert (repo / "app.py").read_text(encoding="utf-8") == "print('not committed yet')\n"
    worktrees.remove(info)


def test_no_worktree_outside_a_repository_or_before_the_first_commit(tmp_path):
    plain = tmp_path / "plain"
    plain.mkdir()
    assert worktrees.top(str(plain)) is None
    with pytest.raises(ValueError, match="not in a git repository"):
        worktrees.create(tmp_path / "data", str(plain), "x", "workroom/x")
    git(plain, "init", "-q")
    with pytest.raises(ValueError, match="no commit yet"):
        worktrees.create(tmp_path / "data", str(plain), "x", "workroom/x")


def bridge_on(tmp_path, project, mode, monkeypatch):
    from sim_gui.engine.process import AgentProcess
    from test_qt_bridge import bridge_with_chat
    monkeypatch.setattr(AgentProcess, "start", lambda self: None)
    app, bridge, _session = bridge_with_chat(tmp_path, {"default_project": str(project), "worktree_mode": mode})
    return app, bridge


def test_new_chats_work_on_branches_of_their_own_and_go_back_when_deleted(repo, tmp_path, monkeypatch):
    app, bridge = bridge_on(tmp_path, repo, "chat", monkeypatch)
    try:
        first = bridge.send_message({"text": "Fix the price"})
        second = bridge.send_message({"text": "Write the docs"})
        assert first["worktree"]["branch"] == "workroom/chat-" + first["id"][:8]
        assert first["project"] != second["project"] and first["project"].endswith("shop")
        assert str(repo.resolve()).casefold() not in first["project"].casefold()
        # The project's own working copy is never one of the chat's folders.
        space = {"id": "w1", "name": "Shop", "folders": [str(repo.resolve()), str(tmp_path)]}
        bridge.settings.values["workspaces"] = [space]
        first["workspace_id"] = "w1"
        assert str(repo.resolve()) not in bridge.extra_folders(first)
        # Deleted: the chat works in the project folder again, the branch and its folder are gone.
        root = first["worktree"]["root"]
        first["status"] = "idle"
        bridge.worktree_action("x", "worktree_remove", {"id": first["id"]})
        spin_until(app, lambda: branch_gone(repo, "workroom/chat-" + first["id"][:8]), timeout=20)
        assert not Path(root).exists()
        assert first["project"] == str(repo.resolve()) and "worktree" not in first
        assert first["messages"][-1]["blocks"][-1]["key"] == "worktreeRemoved"
    finally:
        bridge.close()


def test_a_workspaces_chats_share_one_branch(repo, tmp_path, monkeypatch):
    app, bridge = bridge_on(tmp_path, repo, "shared", monkeypatch)
    try:
        bridge.settings.values["workspaces"] = [{"id": "w1abcdef9", "name": "Shop site", "folders": [str(repo)]}]
        bridge.settings.values["active_workspace"] = "w1abcdef9"
        first = bridge.send_message({"text": "Fix the price"})
        second = bridge.send_message({"text": "Write the docs"})
        assert first["project"] == second["project"] and first["worktree"]["branch"] == "workroom/shop-site-w1abcdef"
        assert first["worktree"]["shared"] is True
    finally:
        bridge.close()


def test_merging_a_chats_branch_brings_its_work_into_the_project(repo, tmp_path, monkeypatch):
    app, bridge = bridge_on(tmp_path, repo, "chat", monkeypatch)
    responses = []
    bridge.response.connect(lambda raw: responses.append(raw))
    try:
        chat = bridge.send_message({"text": "Fix the price"})
        chat["status"] = "idle"
        Path(chat["project"], "app.py").write_text("print('fixed')\n", encoding="utf-8")
        bridge.worktree_action("m", "worktree_merge", {"id": chat["id"]})
        spin_until(app, lambda: text_now(repo / "app.py") == "print('fixed')\n", timeout=20)
        spin_until(app, lambda: any('"m"' in raw for raw in responses), timeout=10)
        assert chat["messages"][-1]["blocks"][-1]["key"] == "worktreeMerged"
    finally:
        bridge.close()


def test_a_webhook_call_works_and_commits_on_a_branch_of_its_own(repo, tmp_path, monkeypatch):
    """A webhook with its own branch per call: what arrived and the agent's work are in the call's
    worktree, its Git step commits there, and the project's main branch and working copy are untouched."""
    app, bridge = bridge_on(tmp_path, repo, "off", monkeypatch)
    try:
        made = bridge.webhooks.save({"name": "Price repair", "project": str(repo), "git": "commit", "worktree": True,
                                     "permission_mode": "bypassPermissions"})
        hook = made["hooks"][0]
        chat = bridge.webhooks.start(hook, {"message": "The price is wrong", "files": [{"name": "log.txt", "content": "x"}]}, bridge.webhooks.own_branch(hook))
        session = bridge.sessions[chat]
        work = Path(session["project"])
        branch = session["worktree"]["branch"]
        assert branch.startswith("workroom/price-repair-") and work != repo.resolve()
        assert list(work.glob(".workroom/incoming/*/log.txt")) and not (repo / ".workroom").exists()
        (work / "app.py").write_text("print('fixed')\n", encoding="utf-8")
        bridge.receive(chat, {"type": "content", "payload": "Fixed."})
        bridge.receive(chat, {"type": "turn_finished"})
        spin_until(app, lambda: chat not in bridge.webhooks.runs, timeout=30)
        assert git(repo, "log", "-1", "--format=%s", branch).startswith("Price repair: The price is wrong")
        assert git(repo, "log", "-1", "--format=%s", "main").strip() == "start"
        assert (repo / "app.py").read_text(encoding="utf-8") == "print('one')\n" and git(repo, "status", "--porcelain") == ""
    finally:
        bridge.close()


def test_a_schemes_run_works_on_a_branch_of_its_own(repo, tmp_path, monkeypatch):
    app, bridge = bridge_on(tmp_path, repo, "off", monkeypatch)
    try:
        saved = bridge.schemes.save({"name": "Night fix", "project": str(repo), "worktree": True, "max_steps": 5,
                                     "after": {"notify": False, "git": "commit", "commands": []},
                                     "blocks": [{"id": "fix", "name": "Fixer", "prompt": "Fix it.", "start": True, "main": True, "tools": "all"}],
                                     "links": []})
        assert saved["schemes"][0]["worktree"] is True
        assert bridge.schemes.start(saved["id"], "Fix the price")["waiting"] == "copy"
        spin_until(app, lambda: bridge.schemes.runs, timeout=20)
        [run] = bridge.schemes.runs.values()
        parent = bridge.sessions[run["chat"]]
        assert run["project"] == parent["project"] and parent["worktree"]["branch"].startswith("workroom/night-fix-")
        assert Path(run["project"]).resolve() != repo.resolve() and run["git_before"]["files"] == {}
        bridge.schemes.stop(run["id"])
    finally:
        bridge.close()
