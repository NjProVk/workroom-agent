"""Keys on their way into git: what the agent writes into a file git would take gets a notice, and a
commit or a push of the agent's that would carry a key out asks the user first, full access or not."""
from __future__ import annotations

import subprocess
from types import SimpleNamespace

import pytest

from sim_gui.engine import secret_guard

TOKEN = "ghp_" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8"
OPENROUTER = "sk-or-v1-" + "0123456789abcdef" * 4


def git(folder, *args):
    subprocess.run(["git", *args], cwd=folder, check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path):
    git(tmp_path, "init", "-q")
    git(tmp_path, "config", "user.email", "test@example.org")
    git(tmp_path, "config", "user.name", "Test")
    (tmp_path / ".gitignore").write_text(".env\n", encoding="utf-8")
    (tmp_path / "app.py").write_text("print('hi')\n", encoding="utf-8")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-qm", "start")
    return tmp_path


class Desk:
    """The worker as the guard sees it: the user's answer to a card, and the chat's notices."""
    def __init__(self, answer="y"):
        self.answer, self.asked, self.notices = answer, [], []

    def question(self, kind, message, default=None, check=None, extra=None):
        self.asked.append({"kind": kind, "message": message, "extra": extra})
        return self.answer

    def event(self, kind, payload=None):
        self.notices.append(payload)


def test_the_keys_in_a_text_are_found_with_their_lines():
    text = f"a = 1\nTOKEN = '{TOKEN}'\nkey = 'sk-xxxxxxxxxxxxxxxxxxxxxxxx'  # an example\nb = \"{OPENROUTER}\"\n"
    assert secret_guard.found(text) == [(2, "GitHub"), (4, "sk-…")]
    assert secret_guard.found("API_KEY=changeme-please\nPASSWORD=hunter2hunter2X\n") == [(2, "NAME=…")]


def test_a_key_written_where_git_would_take_it_gets_a_notice(repo):
    desk = Desk()
    guard = secret_guard.SecretGuard(desk, repo)
    guard.pre_tool_use({"name": "write_file", "args": {"path": "config.py", "content": f"KEY = '{TOKEN}'\n"}})
    assert desk.notices == [{"key": "secretWritten", "detail": "config.py:1 · GitHub"}]
    # A file git ignores is where a key belongs; a change that adds none says nothing.
    guard.pre_tool_use({"name": "write_file", "args": {"path": ".env", "content": f"KEY={TOKEN}\n"}})
    guard.pre_tool_use({"name": "edit_file", "args": {"path": "app.py", "old_string": "hi", "new_string": "hello"}})
    assert len(desk.notices) == 1 and desk.asked == []
    # A change made of several edits is read whole.
    guard.pre_tool_use({"name": "multi_edit", "args": {"path": "app.py", "edits": [
        {"old_string": "print", "new_string": "x = 1\nprint"}, {"old_string": "hi", "new_string": OPENROUTER}]}})
    assert desk.notices[-1] == {"key": "secretWritten", "detail": "app.py · sk-…"}


def test_a_file_outside_any_repository_gets_no_notice(tmp_path):
    desk = Desk()
    secret_guard.SecretGuard(desk, tmp_path).pre_tool_use(
        {"name": "write_file", "args": {"path": "notes.txt", "content": TOKEN}})
    assert desk.notices == []


def test_a_commit_that_carries_a_key_asks_first(repo):
    (repo / "config.py").write_text(f"KEY = '{TOKEN}'\n", encoding="utf-8")
    git(repo, "add", "config.py")
    desk = Desk(answer="n")
    guard = secret_guard.SecretGuard(desk, repo)
    refused = guard.pre_tool_use({"name": "run_command", "args": {"cmd_command": 'git commit -m "config"'}})
    assert refused["behavior"] == "deny" and "config.py:1" in refused["reason"] and ".gitignore" in refused["reason"]
    card = desk.asked[0]
    assert card["kind"] == "secret" and "config.py:1: GitHub" in card["message"]
    desk.answer = "y"
    assert guard.pre_tool_use({"name": "run_command", "args": {"cmd_command": "git commit -m config"}})["behavior"] == "allow"
    # Nothing staged with a key: no card.
    git(repo, "reset", "-q")
    assert guard.pre_tool_use({"name": "run_command", "args": {"cmd_command": "git commit -m config"}}) is None


def test_a_commit_after_git_add_reads_what_the_add_will_take(repo):
    (repo / "new.py").write_text(f"KEY = '{OPENROUTER}'\n", encoding="utf-8")
    (repo / ".env").write_text(f"KEY={TOKEN}\n", encoding="utf-8")
    desk = Desk(answer="n")
    refused = secret_guard.SecretGuard(desk, repo).pre_tool_use(
        {"name": "run_command", "args": {"cmd_command": "git add -A && git commit -m all"}})
    assert refused["behavior"] == "deny"
    assert "new.py:1: sk-…" in desk.asked[0]["message"] and ".env" not in desk.asked[0]["message"]


def test_a_push_reads_the_commits_no_remote_has_yet(repo):
    (repo / "config.py").write_text(f"KEY = '{TOKEN}'\n", encoding="utf-8")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "key")
    desk = Desk(answer="n")
    refused = secret_guard.SecretGuard(desk, repo).pre_tool_use(
        {"name": "run_command", "args": {"cmd_command": "git push origin main"}})
    assert refused["behavior"] == "deny" and "config.py:1: GitHub" in desk.asked[0]["message"]


def test_a_command_in_another_folder_is_read_there(repo, tmp_path_factory):
    (repo / "config.py").write_text(f"KEY = '{TOKEN}'\n", encoding="utf-8")
    git(repo, "add", ".")
    desk = Desk(answer="n")
    elsewhere = tmp_path_factory.mktemp("project")
    guard = secret_guard.SecretGuard(desk, elsewhere)
    assert guard.pre_tool_use({"name": "run_command", "args": {"cmd_command": "git commit -m x", "cwd": str(repo)}})["behavior"] == "deny"
    assert guard.pre_tool_use({"name": "run_command", "args": {"cmd_command": f'git -C "{repo}" commit -m x'}})["behavior"] == "deny"


def test_full_access_still_shows_the_card_of_a_key_on_its_way_out():
    from sim_gui.engine.worker import Worker
    owner = SimpleNamespace(permission_context=SimpleNamespace(mode="bypassPermissions", ask_rules=[]), options={})
    assert Worker.full_access(owner, "approval") is True
    assert Worker.full_access(owner, "secret") is False

def test_full_access_does_not_answer_a_rule_of_the_users(monkeypatch):
    """The engine asks about a command that names what may not be changed; in full access that card was answered by itself."""
    from agent_sim.core.confirmation import QUESTION_EXTRA
    from sim_gui.engine import worker
    shown = []
    owner = SimpleNamespace(permission_context=SimpleNamespace(mode="bypassPermissions", ask_rules=[]), options={}, shutting_down=False, control=None,
                            device_gate=None, secrets=SimpleNamespace(screen=lambda text: shown.append(text) or (_ for _ in ()).throw(StopIteration)))
    owner.full_access = lambda kind: worker.Worker.full_access(owner, kind)
    assert worker.Worker.question(owner, "confirm", "run it?") == "y" and not shown
    token = QUESTION_EXTRA.set({"purpose": "tool_permission", "reason": "Confirmation required by rule: edit_file(private/*) (the command names private)"})
    try:
        with pytest.raises(StopIteration):  # it goes on to draw the card
            worker.Worker.question(owner, "confirm", "run it?")
    finally:
        QUESTION_EXTRA.reset(token)
    assert shown == ["run it?"]
