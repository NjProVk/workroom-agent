"""An app that a console starts: one that cannot go on says why in that console, and not only in its log; and one at work ends when it is
asked to, for the uninstaller."""
import subprocess
import sys
import time

import pytest

from sim_gui.console import link


def test_why_the_app_did_not_start_reaches_the_console(tmp_path, monkeypatch):
    monkeypatch.setenv("WORKROOM_TRIAL", "1")
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    data = tmp_path / "data"
    (data / "sessions.sqlite3" / "in the way").mkdir(parents=True)  # no chats can be kept there
    with pytest.raises(link.NoApp) as told:
        link.reach(data, seconds=60)
    assert told.value.why == "start" and told.value.words.startswith("Workroom Agent: "), told.value.words


def test_a_package_without_main_py_is_started_by_its_module(tmp_path, monkeypatch):
    monkeypatch.setattr(link, "ROOT", tmp_path)  # as pip installs it: the packages, with what lies beside them in a checkout inside of them
    (tmp_path / "sim_gui" / "beside").mkdir(parents=True)
    command = link.start_command(tmp_path / "data")
    assert command[-6:] == ["-P", "-m", "sim_gui", "--for-console", "--data-dir", str(tmp_path / "data")]


def test_the_app_at_work_ends_when_it_is_asked_to(tmp_path, monkeypatch):
    monkeypatch.setenv("WORKROOM_TRIAL", "1")
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    asked = [sys.executable, str(link.ROOT / "main.py"), "--quit", "--data-dir", str(tmp_path)]
    assert subprocess.run(asked, timeout=60).returncode == 0 and link.connect(tmp_path) is None  # nothing is at work: nothing to do
    link.reach(tmp_path, seconds=60).close()
    assert subprocess.run(asked, timeout=60).returncode == 0  # it waits until the app has gone
    until = time.monotonic() + 5
    while (line := link.connect(tmp_path)) is not None and time.monotonic() < until:
        line.close()
        time.sleep(.1)
    assert line is None
