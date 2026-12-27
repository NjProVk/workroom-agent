"""What the agent deletes can be had back, and does not lie about in the project: a key that .gitignore named at its old place
was taken by `git add -A` at the new one, and nobody ever cleared it."""
from __future__ import annotations

from datetime import datetime, timedelta
import os
from pathlib import Path
import shutil
import subprocess
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from agent_sim.core import agent_trash, file_history, folders
from agent_sim.core.permissions import PermissionContext, isolated_permissions
from agent_sim.tools import file_tools

CHAT = "0123456789abcdef0123456789abcdef"
needs_git = pytest.mark.skipif(not shutil.which("git"), reason="git is not installed")


@pytest.fixture
def project(monkeypatch, tmp_path):
    folder = tmp_path / "shop"
    (folder / "config").mkdir(parents=True)
    monkeypatch.setattr("agent_sim.core.config.get_files_base_path", lambda: folder)
    monkeypatch.setattr(file_tools, "get_files_base_path", lambda: folder)
    monkeypatch.setattr("agent_sim.core.config.get_settings", lambda: SimpleNamespace(
        files_sandbox_enabled=True, file_checkpoint_limit=100, file_checkpointing_enabled=True))
    monkeypatch.setattr("agent_sim.core.tool_results._session_dir", tmp_path / "runtime" / CHAT / "core")
    monkeypatch.setattr("agent_sim.core.confirmation.CONFIRMATION_INTERACTIVE", False)
    monkeypatch.setattr(file_history, "_histories", {})
    (folder / "config" / "keys.json").write_text('{"key": "sk-live-1"}', encoding="utf-8")
    (folder / "cart.js").write_text("total();\n", encoding="utf-8")
    with isolated_permissions(PermissionContext(mode="bypassPermissions")):
        yield folder


def delete(path, **more):
    said = file_tools.delete_file.invoke({"path": path, **more})
    return said, Path(said.split("Trash location: ")[1].split("\n")[0]) if "Trash location: " in said else None


def many(folder: Path) -> dict:
    folder.mkdir(parents=True)
    for number in range(310):
        (folder / f"{number}.js").write_text(f"{number}\n", encoding="utf-8")
    return {path.name: path.read_bytes() for path in folder.iterdir()}


def git(folder, *words):
    return subprocess.run(["git", *words], cwd=folder, capture_output=True, text=True, encoding="utf-8", check=True).stdout


@needs_git
def test_a_deleted_key_is_out_of_the_project_and_out_of_the_next_commit(project):
    git(project, "init", "-q")
    (project / ".gitignore").write_text("/config/keys.json\n", encoding="utf-8")
    _said, lies = delete("config/keys.json")
    assert lies.read_text(encoding="utf-8") == '{"key": "sk-live-1"}' and not lies.is_relative_to(project)
    assert lies.parts[-3:] == (lies.parts[-3], "config", "keys.json") and agent_trash.is_in(lies)
    git(project, "add", "-A")
    assert git(project, "diff", "--cached", "--name-only").split() == [".gitignore", "cart.js"]
    # The agent has it back by its own tools: the session's folder is one of those they reach.
    assert "sk-live-1" in file_tools.read_file.invoke({"path": str(lies)})
    assert "Restored" in file_history.rewind() and (project / "config" / "keys.json").is_file()


@needs_git
def test_a_folder_too_large_to_copy_stays_on_its_disk_out_of_gits_sight_and_goes_back(project):
    git(project, "init", "-q")
    was = many(project / "vendor" / "big")
    said, lies = delete("vendor/big")
    assert "too much to copy" in said and lies.is_relative_to(project) and not (project / "vendor" / "big").exists()
    git(project, "add", "-A")
    assert git(project, "diff", "--cached", "--name-only").split() == ["cart.js", "config/keys.json"]
    assert "Restored" in file_history.rewind()
    assert {path.name: path.read_bytes() for path in (project / "vendor" / "big").iterdir()} == was and not lies.exists()


def test_what_stands_in_its_place_meanwhile_is_not_written_over(project):
    many(project / "vendor")
    _said, lies = delete("vendor")
    (project / "vendor").mkdir()
    (project / "vendor" / "new.js").write_text("theirs\n", encoding="utf-8")
    assert "is there again" in file_history.rewind()
    assert lies.exists() and [path.name for path in (project / "vendor").iterdir()] == ["new.js"]


def test_changes_in_a_folder_and_its_deletion_are_taken_back_together(project):
    was = many(project / "vendor")
    file_tools.write_file.invoke({"path": "vendor/1.js", "content": "changed\n"})
    delete("vendor")
    file_tools.write_file.invoke({"path": "vendor/only.js", "content": "later\n"})
    assert "Restored 3" in file_history.rewind(3)
    assert {path.name: path.read_bytes() for path in (project / "vendor").iterdir()} == was


def test_the_projects_trash_is_cleared_after_a_month_and_after_its_chat(project):
    trash = project / agent_trash.PLACE
    old, young = (f"{datetime.now() - timedelta(days=days):%Y%m%d-%H%M%S}" for days in (31, 3))
    for name in (f"{old}-aaaaaa", f"{young}-bbbbbb", f"{young}-{CHAT[:8]}-cccccc"):  # the first two as an older version named them
        (trash / name).mkdir(parents=True)
        (trash / name / "keys.json").write_text("{}", encoding="utf-8")
    agent_trash.clear(project)
    assert {path.name for path in trash.iterdir()} == {".gitignore", f"{young}-bbbbbb", f"{young}-{CHAT[:8]}-cccccc"}
    assert (trash / ".gitignore").read_text(encoding="utf-8") == "*\n"
    agent_trash.clear(project, of=CHAT[:8])
    assert {path.name for path in trash.iterdir()} == {".gitignore", f"{young}-bbbbbb"}
    agent_trash.clear(project, days=2)
    assert not (project / ".agent_sim").exists()


@pytest.mark.skipif(os.name != "nt", reason="only Windows holds back a folder in use")
def test_a_large_folder_in_use_is_refused_whole(project):
    was = many(project / "vendor")
    with open(project / "vendor" / "1.js", "rb"):
        said, lies = delete("vendor")
    assert lies is None and "was not deleted" in said and "open" in said
    assert {path.name: path.read_bytes() for path in (project / "vendor").iterdir()} == was


def test_a_file_that_does_not_go_into_the_chats_folder_stays_on_its_own_disk(project, monkeypatch):
    real = folders.carry

    def too_long(source, target, copy=True):
        if not Path(target).is_relative_to(project):
            raise FileNotFoundError(3, "The system cannot find the path specified")
        real(source, target, copy)
    monkeypatch.setattr(folders, "carry", too_long)
    said, lies = delete("cart.js")
    assert lies.is_relative_to(project) and lies.read_text(encoding="utf-8") == "total();\n" and "too much" not in said
    assert "Restored" in file_history.rewind() and (project / "cart.js").read_text(encoding="utf-8") == "total();\n"
