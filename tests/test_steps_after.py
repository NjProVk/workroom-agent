"""The steps after a webhook's or a scheme's run: the commit takes the run's own work, the push goes only with something new,
and nothing is run after a step that failed."""
from __future__ import annotations

import subprocess
import sys

import pytest

from sim_gui import webhooks
from sim_gui.webhooks import at_start, git_steps, steps_after
from test_schemes import no_engine, turn  # noqa: F401

KEY = "sk-" + "or-v1-" + "9f8a7b6c5d4e3f2a1b0c" * 3  # built here, so that this file holds none


def git(folder, *args):
    return subprocess.run(["git", *args], cwd=folder, check=True, capture_output=True, text=True, encoding="utf-8").stdout.strip()


@pytest.fixture
def shop(tmp_path):
    """A project with a remote that has all of it, and a line of the user's own that is not committed."""
    remote, project = tmp_path / "remote.git", tmp_path / "shop"
    subprocess.run(["git", "init", "--bare", "-q", "-b", "main", str(remote)], check=True)
    project.mkdir()
    git(project, "init", "-q", "-b", "main")
    for name, value in (("user.name", "T"), ("user.email", "t@example.com"), ("commit.gpgsign", "false")):
        git(project, "config", name, value)
    for name in ("cart.py", "mine.py"):
        (project / name).write_text("a = 1\n", encoding="utf-8")
    git(project, "add", "-A")
    git(project, "commit", "-qm", "start")
    git(project, "remote", "add", "origin", str(remote))
    git(project, "push", "-q", "-u", "origin", "main")
    (project / "mine.py").write_text("a = 1\nb = 'not ready'\n", encoding="utf-8")
    return project


def remote_log(shop):
    return git(shop, "log", "--format=%s", "origin/main").splitlines()


def test_what_git_did_not_tell_of_at_the_start_is_nobodys_to_commit(shop, monkeypatch):
    with monkeypatch.context() as held:
        held.setattr(webhooks, "changed_files", lambda folder: None)  # it took too long, or another git was at work
        before = at_start(str(shop))
    assert before is None
    (shop / "cart.py").write_text("a = 2\n", encoding="utf-8")
    steps = git_steps(str(shop), "Run: fix", True, before)
    assert [row["ok"] for row in steps] == [False] and "Nothing was committed or pushed" in steps[0]["output"]
    assert git(shop, "log", "--format=%s") == "start" and git(shop, "status", "--porcelain").split() == ["M", "cart.py", "M", "mine.py"]


def test_with_nothing_new_nothing_is_pushed(shop):
    """The user's own commits on the branch are theirs to push."""
    git(shop, "commit", "-qam", "my own, not for others yet")
    before = at_start(str(shop))
    steps = git_steps(str(shop), "Run: look", True, before)
    assert [(row["step"], row["ok"], row["output"]) for row in steps] == [("git commit", True, "nothing to commit"), ("git push", True, "nothing new to push")]
    assert remote_log(shop) == ["start"]


def test_what_the_agent_committed_itself_is_pushed(shop):
    before = at_start(str(shop))
    (shop / "cart.py").write_text("a = 2\n", encoding="utf-8")
    git(shop, "commit", "-qm", "the agent's", "cart.py")
    steps = git_steps(str(shop), "Run: fix", True, before)
    assert all(row["ok"] for row in steps) and remote_log(shop) == ["the agent's", "start"]
    assert "went along" not in steps[-1]["output"]


def test_the_users_commits_that_go_along_are_told_of(shop):
    git(shop, "commit", "-qam", "my own")
    before = at_start(str(shop))
    (shop / "cart.py").write_text("a = 2\n", encoding="utf-8")
    steps = git_steps(str(shop), "Run: fix", True, before)
    assert remote_log(shop) == ["Run: fix", "my own", "start"]
    assert "Commits made before the run went along: 1" in steps[-1]["output"]


def test_a_key_is_neither_committed_nor_pushed(shop):
    before = at_start(str(shop))
    (shop / "настройки.py").write_text(f"a = 2\nTOKEN = '{KEY}'\n", encoding="utf-8")
    (shop / "cart.py").write_text("a = 2\n", encoding="utf-8")
    steps = git_steps(str(shop), "Run: fix", True, before)
    assert steps[-1]["step"] == "git commit" and not steps[-1]["ok"] and "настройки.py:2" in steps[-1]["output"] and KEY not in steps[-1]["output"]
    assert git(shop, "log", "--format=%s") == "start" and not git(shop, "diff", "--cached", "--name-only")
    # Nor one the agent committed by itself.
    git(shop, "add", "настройки.py")
    git(shop, "commit", "-qm", "the agent's")
    steps = git_steps(str(shop), "Run: fix", True, before)
    assert steps[-1]["step"] == "git push" and not steps[-1]["ok"] and "Nothing was pushed" in steps[-1]["output"]
    assert remote_log(shop) == ["start"]
    # The user switched the guard off (Settings -> Permissions).
    assert git_steps(str(shop), "Run: fix", True, before, keys=False)[-1]["ok"]


def test_a_key_of_the_users_own_file_stops_nothing(shop):
    (shop / "mine.py").write_text(f"TOKEN = '{KEY}'\n", encoding="utf-8")
    git(shop, "add", "mine.py")  # staged already, and it stays so
    before = at_start(str(shop))
    (shop / "cart.py").write_text("a = 2\n", encoding="utf-8")
    steps = git_steps(str(shop), "Run: fix", True, before)
    assert all(row["ok"] for row in steps), steps
    assert git(shop, "show", "--name-only", "--format=", "HEAD") == "cart.py" and git(shop, "diff", "--cached", "--name-only") == "mine.py"


def making(name):
    return f'"{sys.executable}" -c "open(\'{name}\', \'w\')"'


def test_nothing_is_run_after_a_step_that_failed(shop):
    git(shop, "remote", "set-url", "origin", str(shop / "no-such-place"))
    before = at_start(str(shop))
    (shop / "cart.py").write_text("a = 2\n", encoding="utf-8")
    steps = steps_after(str(shop), "Run: fix", "push", before, [making("deployed"), making("told")])
    assert [row["ok"] for row in steps] == [True, True, False, False, False]
    assert steps[2]["step"] == "git push" and steps[3]["output"] == "Not run: git push failed" == steps[4]["output"]
    assert not (shop / "deployed").exists() and not (shop / "told").exists()
    # Of several commands the first that fails is the last one run.
    steps = steps_after(str(shop), "", "none", None, [making("first"), "exit 3", making("third")])
    assert [row["ok"] for row in steps] == [True, False, False] and (shop / "first").exists() and not (shop / "third").exists()
    assert steps[2]["output"] == "Not run: exit 3 failed"


@pytest.mark.parametrize("git_does", ["push", "none"])
def test_a_scheme_and_a_webhook_go_by_it(shop, tmp_path, no_engine, monkeypatch, git_does):  # noqa: F811
    """The runs themselves: the push fails, so the command that would put the work on a server is not run."""
    from test_qt_bridge import bridge_with_chat, spin_until
    app, bridge, _ = bridge_with_chat(tmp_path, {"language": "en"})
    git(shop, "remote", "set-url", "origin", str(shop / "no-such-place"))
    try:
        saved = bridge.schemes.save({"name": "Fix", "project": str(shop), "blocks": [{"id": "one", "name": "One", "start": True, "tools": "all"}],
                                     "after": {"git": git_does, "commands": [making("deployed")], "notify": False}})
        run = bridge.schemes.runs[bridge.schemes.start(saved["id"], "Fix the cart")["run"]]
        (shop / "cart.py").write_text("a = 2\n", encoding="utf-8")
        turn(bridge, run["chats"]["one"], 'Done.\n<handoff>{"confident": true, "output": "fixed"}</handoff>')
        spin_until(app, lambda: run.get("after") is not None)
        assert run["status"] == "done" and (shop / "deployed").exists() is (git_does == "none"), run["after"]
        assert [row["ok"] for row in run["after"]] == ([True, True, False, False] if git_does == "push" else [True])
        assert git(shop, "status", "--porcelain").split()[-1] in ("mine.py", "deployed")
    finally:
        bridge.close()
