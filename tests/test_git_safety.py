"""The app runs git in the user's project on its own (the changes list, the files of a turn, a run's
commit). A repository's config can name a program git starts by itself on every status; the app's
calls must never start it, nor touch another computer through a path a model wrote."""
from __future__ import annotations

import shutil
import subprocess
import sys

import pytest

from sim_gui import webhooks
from sim_gui.services import workspace, worktrees

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git is needed")


@pytest.fixture
def planted(tmp_path):
    """A repository whose config names a file-system monitor that leaves a mark when it runs."""
    project, mark = tmp_path / "project", tmp_path / "ran.txt"
    project.mkdir()
    subprocess.run(["git", "init", "-q", str(project)], check=True)
    hook = tmp_path / "monitor.py"
    hook.write_text(f"open({str(mark)!r}, 'w').write('ran')\n", encoding="utf-8")
    command = f'"{sys.executable}" "{hook}"'.replace("\\", "/")
    subprocess.run(["git", "-C", str(project), "config", "core.fsmonitor", command], check=True)
    (project / "a.txt").write_text("one\n", encoding="utf-8")
    return project, mark


def test_plain_git_status_would_start_the_planted_program(planted):
    project, mark = planted
    subprocess.run(["git", "-C", str(project), "status"], capture_output=True)
    assert mark.exists()  # the danger is real: without the app's guard the program runs


def test_the_apps_own_git_calls_never_start_it(planted):
    project, mark = planted
    assert workspace.git_status(str(project))["available"] is not None
    workspace.git(str(project), "ls-files", "-z", "--cached", "--others")
    worktrees.top(str(project))
    assert webhooks.changed_files(str(project)) is not None
    assert not mark.exists()


@pytest.mark.parametrize("path", ["//attacker.example/share/a.png", "\\\\attacker.example\\share\\a.png",
                                  "\\\\?\\UNC\\attacker.example\\share\\a.png", "\\\\.\\pipe\\x"])
def test_a_path_naming_another_computer_is_refused_before_it_is_touched(tmp_path, path):
    assert workspace.remote_path(path)
    with pytest.raises(ValueError):
        workspace.inside(str(tmp_path), path)


@pytest.mark.parametrize("path", ["C:/work/a.png", "docs/a.png", "\\\\?\\C:\\work\\a.png", "/home/user/a.png"])
def test_local_paths_are_not_taken_for_remote_ones(path):
    assert not workspace.remote_path(path)
