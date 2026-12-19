"""A file an answer names, shown selected in the system's file manager: only a file of the chat's
project, never a path outside it."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from sim_gui.services import workspace
from test_qt_bridge import bridge_with_chat


def test_each_system_shows_the_file_selected_in_its_folder(monkeypatch):
    path = Path("C:/work/my project/docs/REPORT_n3.md")
    assert workspace.reveal_command(path, "win32") == f'explorer /select,"{path}"'
    assert workspace.reveal_command(path, "darwin") == ["open", "-R", str(path)]
    monkeypatch.setattr(workspace.shutil, "which", lambda name: "/usr/bin/dbus-send" if name == "dbus-send" else None)
    shown = workspace.reveal_command(Path("/home/me/project/REPORT_n3.md"), "linux")
    assert shown[0] == "dbus-send" and "array:string:file:///home/me/project/REPORT_n3.md" in shown
    monkeypatch.setattr(workspace.shutil, "which", lambda name: None)
    assert workspace.reveal_command(Path("/home/me/project/REPORT_n3.md"), "linux") is None  # its folder opens


def test_only_a_file_of_the_chats_project_is_shown(tmp_path, monkeypatch):
    app, bridge, session = bridge_with_chat(tmp_path)
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "REPORT_n3.md").write_text("report", encoding="utf-8")
    (tmp_path.parent / "outside.txt").write_text("secret", encoding="utf-8")
    shown, answers = [], []
    monkeypatch.setattr(workspace, "reveal", lambda path: shown.append(path) or True)
    bridge.response.connect(lambda raw: answers.append(json.loads(raw)))
    try:
        ask = lambda path: bridge.request(json.dumps({"id": "r", "method": "reveal_path", "args": {"id": session["id"], "path": path}}))  # noqa: E731
        ask("docs/REPORT_n3.md")
        assert answers[-1]["error"] is None and shown == [(tmp_path / "docs" / "REPORT_n3.md").resolve()]
        for path in ("../outside.txt", str(tmp_path.parent / "outside.txt"), "docs/missing.md"):
            ask(path)
            assert answers[-1]["error"] and len(shown) == 1, path
    finally:
        bridge.close()
