"""write_file replaces a whole file by what the model remembers of it. A change somebody else made since the
agent read it (the user's editor, another chat, a subagent) was gone without a word."""
from __future__ import annotations

from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from agent_sim.core.permissions import PermissionContext, isolated_permissions
from agent_sim.core.subagents import _job_session
from agent_sim.tools import file_tools

FIRST = "PORT = 8123\nHOST = 'a'\n"
THEIRS = FIRST + "TIMEOUT = 30  # added by the user meanwhile\n"


@pytest.fixture
def project(monkeypatch, tmp_path):
    monkeypatch.setattr("agent_sim.core.config.get_files_base_path", lambda: tmp_path)
    monkeypatch.setattr(file_tools, "get_files_base_path", lambda: tmp_path)
    monkeypatch.setattr("agent_sim.core.config.get_settings", lambda: SimpleNamespace(
        files_sandbox_enabled=True, file_checkpoint_limit=100, file_checkpointing_enabled=True))
    monkeypatch.setattr("agent_sim.core.tool_results._session_dir", tmp_path / ".session")
    monkeypatch.setattr("agent_sim.core.confirmation.CONFIRMATION_INTERACTIVE", False)
    file_tools.clear_read_cache()
    file_tools.forget_files()
    (tmp_path / "config.py").write_text(FIRST, encoding="utf-8")
    with isolated_permissions(PermissionContext(mode="bypassPermissions")):
        yield tmp_path
    file_tools.forget_files()


def use(tool, **args):
    return tool.invoke({"path": "config.py", **args})


def text(project):
    return (project / "config.py").read_text(encoding="utf-8")


def test_a_write_that_would_undo_somebody_elses_change_is_refused_once(project):
    use(file_tools.read_file)
    (project / "config.py").write_text(THEIRS, encoding="utf-8")
    refused = use(file_tools.write_file, content="PORT = 9000\nHOST = 'a'\n")
    assert refused.startswith("Error: nothing was written") and "+TIMEOUT = 30" in refused and "edit_file" in refused
    assert text(project) == THEIRS
    # Told once: the agent has seen the change now, and what it writes next is its own decision.
    assert use(file_tools.write_file, content="PORT = 9000\n").startswith("Updated")
    assert text(project) == "PORT = 9000\n"


def test_a_write_that_keeps_the_change_goes_through(project):
    # The agent saw it another way: git diff, grep, the console.
    use(file_tools.read_file)
    (project / "config.py").write_text(THEIRS, encoding="utf-8")
    assert use(file_tools.write_file, content=THEIRS.replace("8123", "9000")).startswith("Updated")
    # A line somebody took out must not come back either.
    (project / "config.py").write_text("PORT = 9000\n", encoding="utf-8")
    assert "HOST" in use(file_tools.write_file, content="PORT = 9001\nHOST = 'a'\n") and text(project) == "PORT = 9000\n"


def test_the_agents_own_writes_and_edits_are_no_surprise(project):
    use(file_tools.read_file)
    use(file_tools.edit_file, old_string="8123", new_string="8124")
    assert use(file_tools.write_file, content="PORT = 1\n").startswith("Updated")
    assert use(file_tools.write_file, content="PORT = 2\n").startswith("Updated")
    file_tools.multi_edit.invoke({"path": "config.py", "edits": [{"old_string": "2", "new_string": "3"}]})
    file_tools.apply_patch.invoke({"patch": "--- a/config.py\n+++ b/config.py\n@@ -1 +1 @@\n-PORT = 3\n+PORT = 4\n"})
    assert text(project) == "PORT = 4\n" and use(file_tools.write_file, content="PORT = 5\n").startswith("Updated")


def test_an_edit_on_top_of_the_change_does_not_hide_it(project):
    # edit_file puts its few lines into the file as it is now; the rest of it the agent still has not seen.
    use(file_tools.read_file)
    (project / "config.py").write_text(THEIRS, encoding="utf-8")
    use(file_tools.edit_file, old_string="8123", new_string="9000")
    refused = use(file_tools.write_file, content="PORT = 9000\nHOST = 'b'\n")
    assert refused.startswith("Error: nothing was written") and "TIMEOUT" in text(project)


def test_a_reading_of_a_part_does_not_make_the_whole_known_again(project):
    use(file_tools.read_file)
    (project / "config.py").write_text(THEIRS, encoding="utf-8")
    use(file_tools.read_file, start_line=1, max_lines=1)
    assert use(file_tools.write_file, content="PORT = 9000\nHOST = 'a'\n").startswith("Error: nothing was written")
    use(file_tools.read_file, force=True)
    (project / "config.py").write_text(THEIRS + "RETRIES = 3\n", encoding="utf-8")
    assert "+RETRIES = 3" in use(file_tools.write_file, content=THEIRS.replace("30", "60"))


def test_a_file_never_read_and_one_taken_away_are_written_as_before(project):
    assert use(file_tools.write_file, content="PORT = 1\n").startswith("Updated")
    use(file_tools.read_file)
    (project / "config.py").unlink()
    assert use(file_tools.write_file, content="PORT = 2\n").startswith("Created")


def test_what_a_command_of_the_agents_own_changed_is_no_surprise(project):
    use(file_tools.read_file)
    (project / "config.py").write_text("PORT=8123\nHOST='a'\n", encoding="utf-8")  # its formatter
    file_tools.forget_files([project / "config.py"])
    assert use(file_tools.write_file, content="PORT = 9000\n").startswith("Updated")


def test_a_subagents_change_is_news_to_the_agent_that_sent_it(project):
    use(file_tools.read_file)
    token = _job_session.set("job-1")
    try:
        use(file_tools.read_file)
        use(file_tools.edit_file, old_string="HOST = 'a'", new_string="HOST = 'subagent'")
    finally:
        _job_session.reset(token)
    refused = use(file_tools.write_file, content="PORT = 9000\nHOST = 'a'\n")
    assert refused.startswith("Error: nothing was written") and "+HOST = 'subagent'" in refused


def test_a_chat_opened_again_remembers_what_it_had_read(project, tmp_path):
    use(file_tools.read_file)
    kept = file_tools.known_files()
    file_tools.forget_files()
    (project / "config.py").write_text(THEIRS, encoding="utf-8")
    file_tools.restore_known_files(kept)
    refused = use(file_tools.write_file, content="PORT = 9000\nHOST = 'a'\n")
    assert refused.startswith("Error: nothing was written") and "read_file" in refused and text(project) == THEIRS


def test_a_dry_run_writes_nothing_and_asks_nothing(project):
    use(file_tools.read_file)
    (project / "config.py").write_text(THEIRS, encoding="utf-8")
    assert use(file_tools.write_file, content="PORT = 9000\n", dry_run=True).startswith("[dry-run]")
    assert use(file_tools.write_file, content="PORT = 9000\n").startswith("Error: nothing was written")


def test_a_long_file_read_anew_piece_by_piece_is_known_again(project):
    lines = [f"line {number} of a file too long for one reading\n" for number in range(150)]
    (project / "config.py").write_text("".join(lines), encoding="utf-8")

    def read_all():
        import re
        start = {"start_line": 1, "start_column": 1}
        for _piece in range(40):
            told = re.search(r"start_line=(\d+), start_column=(\d+)", use(file_tools.read_file, **start))
            if not told:
                return
            start = {"start_line": int(told[1]), "start_column": int(told[2])}
        raise AssertionError("the file never ended")
    read_all()
    (project / "config.py").write_text("".join(lines) + "THEIRS\n", encoding="utf-8")
    use(file_tools.read_file)  # only its beginning
    assert "+THEIRS" in use(file_tools.write_file, content="mine\n")
    (project / "config.py").write_text("".join(lines) + "THEIRS AGAIN\n", encoding="utf-8")
    read_all()
    assert use(file_tools.write_file, content="mine\n").startswith("Updated")
