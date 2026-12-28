"""The browser started before anything was written: the app makes the chat for it, the way its first message would."""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess

import pytest
from playwright.sync_api import expect
from PySide6.QtCore import QCoreApplication

from sim_gui.engine.process import AgentProcess
from test_frontend import page  # noqa: F401 (fixture)
from test_qt_bridge import bridge_with_chat, spin_until


@pytest.fixture
def desk(tmp_path, monkeypatch):
    monkeypatch.setattr(AgentProcess, "start", lambda self: None)
    monkeypatch.setattr("sim_gui.bridge.tempfile.gettempdir", lambda: str(tmp_path / "Temp"))
    _app, bridge, _chat = bridge_with_chat(tmp_path, {"language": "ru", "use_mcp": True, "mcp_enabled": ["browser"], "default_project": ""})
    yield bridge
    bridge.close()


def start(bridge, **args):
    said = []
    bridge.response.connect(said.append)
    bridge.request(json.dumps({"id": "b", "method": "browser_start", "args": args}))
    spin_until(QCoreApplication.instance(), lambda: said, timeout=20)  # a chat's own branch is made aside
    bridge.response.disconnect(said.append)
    told = json.loads(said[-1])
    assert told["error"] is None, told["error"]
    return bridge.sessions[told["result"]["id"]]


def test_with_the_temporary_folder_chosen_the_chat_gets_one_of_its_own(desk, tmp_path):
    # "Choose a project folder first", with the temporary folder chosen right there under the message.
    session = start(desk, mode={"planning_enabled": False}, model="another-model")
    folder = Path(session["project"])
    assert session["temporary"] is True and folder.is_dir() and folder.parent == (tmp_path / "Temp" / "AgentSim").resolve()
    assert session["title"] == "Браузер · Временная папка" and session["workspace_id"] == "" and session["mode"] == {"planning_enabled": False}
    assert desk.visible == session["id"] and session["status"] == "starting" and session["id"] in desk.processes
    # The system has cleared Temp since: the next press makes the folder again instead of refusing.
    shutil.rmtree(folder)
    assert start(desk, id=session["id"]) is session and folder.is_dir()
    # What is written then goes on in this chat and this folder.
    session["status"] = "idle"
    desk.send_message({"id": session["id"], "text": "Look at the page"})
    assert Path(session["project"]) == folder and len(list(folder.parent.iterdir())) == 1


def test_a_folder_that_is_gone_is_still_refused(desk, tmp_path):
    desk.settings.values["default_project"] = str(tmp_path / "gone")
    with pytest.raises(AssertionError, match="Choose a project folder first"):
        start(desk)


@pytest.mark.skipif(shutil.which("git") is None, reason="git is needed")
def test_a_chat_begun_with_the_browser_works_on_a_branch_of_its_own_too(desk, tmp_path):
    # With "each chat on its own branch" chosen it worked in the project itself.
    shop = tmp_path / "shop"
    shop.mkdir()
    (shop / "cart.py").write_text("total = 0\n", encoding="utf-8")
    for words in (["init", "-q"], ["add", "."], ["-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "first"]):
        subprocess.run(["git", *words], cwd=shop, check=True, capture_output=True)
    desk.settings.save({"default_project": str(shop), "worktree_mode": "chat"})
    session = start(desk)
    assert session["worktree"]["branch"] and Path(session["project"]) != shop and (Path(session["project"]) / "cart.py").is_file()
    assert session["title"] == "Браузер · shop" and not session.get("temporary")


def test_nothing_is_said_to_load_where_nothing_loads(page):  # noqa: F811
    page.locator('[data-action="new"]').first.click()
    page.locator('[data-action="toggle-details"]').click()
    page.locator('[data-action="details-tab"][data-tab="browser"]').click()
    expect(page.locator('.browser-empty [data-browser="start"]')).to_be_enabled()
    expect(page.locator(".browser-status")).to_have_text("")
    page.locator('.browser-empty [data-browser="start"]').click()
    expect(page.locator(".browser-status")).not_to_have_text("")
