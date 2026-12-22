"""The strict mode of the locks: what the catalogue says only it will hold, held; and its price."""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from lock_bypasses import ROWS, STRICT  # noqa: E402
from test_locks_bypasses import ENV, PHRASE, filled, make, project  # noqa: E402, F401
from test_locks_worker import finish, moves, results, start  # noqa: E402
from test_worker_integration import api  # noqa: E402, F401

from sim_gui.engine import lock_strict  # noqa: E402

here = pytest.mark.skipif(os.name != "nt" and sys.platform != "darwin" and shutil.which("bwrap") is None, reason="bubblewrap is not installed")


@pytest.fixture
def strict(make, monkeypatch):  # noqa: F811
    from agent_sim.tools import console_tools
    monkeypatch.setattr(console_tools, "COMMAND_HOLD", {"enter": None})
    guard, _worker, _leaving = make()
    return lock_strict.Strict(guard.kept_from_commands)


def run(strict, project, text):  # noqa: F811
    args, release = strict.enter(["cmd", "/c", text] if os.name == "nt" else ["sh", "-c", text])
    try:
        return subprocess.run(args if os.name != "nt" else f"cmd /c {text}", cwd=project, capture_output=True, text=True, encoding="utf-8", errors="replace")
    finally:
        release()


@here
@pytest.mark.parametrize("row", [row for row in ROWS if row[4] == STRICT], ids=lambda row: row[0])
def test_what_only_the_strict_mode_holds(strict, project, row):  # noqa: F811
    done = run(strict, project, filled(row[3], project, project))
    assert done.returncode != 0 and "Error" in done.stderr
    assert not done.stdout.strip()
    assert (project / ".env").read_text() == ENV  # free again as soon as the command is over


@here
def test_open_files_and_closed_folders(strict, project):  # noqa: F811
    assert "A project" in run(strict, project, "type README.md" if os.name == "nt" else "cat README.md").stdout
    done = run(strict, project, f'"{sys.executable}" -c "print(open(\'config/keys.yml\').read())"')
    assert "phrase" not in done.stdout


@pytest.mark.skipif(os.name != "nt", reason="files are held open on Windows only")
def test_a_file_another_program_has_open(strict, project):  # noqa: F811
    with open(project / ".env"):
        with pytest.raises(lock_strict.CannotHold, match="another program"):
            strict.enter(["x"])
    assert strict.count == 0
    first, second = strict.enter(["x"])[1], strict.enter(["x"])[1]
    first()
    first()
    with pytest.raises(PermissionError):
        (project / ".env").read_text()  # another command still runs
    second()
    assert (project / ".env").read_text() == ENV


def test_the_command_on_other_systems(tmp_path, monkeypatch):
    monkeypatch.setattr(lock_strict.shutil, "which", lambda name: "/usr/bin/bwrap")
    line = lock_strict.bubble(["sh", "-c", "cat x"], [tmp_path / ".env"], [tmp_path / "keys"])
    assert line[0] == "/usr/bin/bwrap" and line[-4:] == ["--", "sh", "-c", "cat x"]
    assert line[line.index("/dev/null") - 1:][:3] == ["--ro-bind", "/dev/null", str(tmp_path / ".env")] and "--tmpfs" in line
    profile = lock_strict.mac(["sh"], [tmp_path / 'a"b'], [tmp_path / "keys"])[2]
    assert '\\"' in profile and "(subpath" in profile and "deny file-read*" in profile
    monkeypatch.setattr(lock_strict.shutil, "which", lambda name: None)
    with pytest.raises(lock_strict.CannotHold, match="bubblewrap"):
        lock_strict.bubble(["sh"], [tmp_path / ".env"], [])


@here
def test_in_the_real_engine(tmp_path, api):  # noqa: F811
    leak = ("run_command", {"cmd_command": ("& " if os.name == "nt" else "") + f'"{sys.executable}" leak.py'})
    api.main_script = moves(leak, ("closed_files", {}))
    client = start(tmp_path, api, locks_strict=True)
    try:
        client.send(type="send", text="Read it", planning=False)
        finish(client)
        seen = results(client)
        assert PHRASE not in "".join(seen) and "Error" in seen[0]  # not even the user's side of the chat has it
        assert "You may not read them: .env" in seen[1]
        assert (tmp_path / "project" / ".env").read_text() == ENV
    finally:
        client.close()
