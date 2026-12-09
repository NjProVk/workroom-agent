"""desktop-pilot's safety rules, run on its own packages against a pretend desktop: no key, click
or program ever reaches the real one."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import textwrap

import pytest

from sim_gui.services import mcp as mcp_service

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "mcp-servers" / "desktop-pilot" / "src"

pytestmark = pytest.mark.skipif("desktop-pilot" not in mcp_service.bundled_servers(),
                                reason="desktop-pilot's own packages are not installed (setup installs them)")

# A desktop with two programs' windows; keys and clicks are only written down. Inputs can make
# another window come to the front or move the mouse, as a user would mid-action.
FAKES = '''
import asyncio, json, os, sys
from desktop_pilot.config import Settings
from desktop_pilot.controller import CancelToken
from desktop_pilot.desktop import Desktop
from desktop_pilot.errors import DesktopError
from desktop_pilot.geometry import Rect
from desktop_pilot.platform import base


def window(handle, pid, title, rect=(0, 0, 800, 600)):
    return base.WindowInfo(id=f"w{handle}", handle=handle, title=title, rect=Rect(*rect), pid=pid,
                           process=title.lower() + ".exe")


class Screen(base.ScreenBackend):
    cursor = (100, 100)

    def monitors(self):
        return [base.MonitorInfo(0, "fake", Rect(0, 0, 1920, 1080), Rect(0, 0, 1920, 1040), True)]

    def cursor_position(self):
        return self.cursor


class Keyboard(base.InputBackend):
    def __init__(self):
        self.sent, self.after = [], {}

    def _sent(self, what):
        self.sent.append(what)
        action = self.after.pop(len(self.sent), None)
        if action:
            action()

    def type_chars(self, text):
        self._sent(text)

    def tap_combo(self, modifiers, key):
        self._sent("+".join([*modifiers, key]))

    def move(self, x, y):
        self._sent(f"move {x},{y}")

    def button(self, button, down):
        self._sent(f"{button} {'down' if down else 'up'}")

    def key(self, key, down):
        self._sent(f"{key} {'down' if down else 'up'}")


class Windows(base.WindowBackend):
    def __init__(self, windows, owners=None):
        self.windows, self.owners, self.front = windows, owners or {}, windows[0]

    def list_windows(self, include_hidden=False):
        return list(self.windows)

    def foreground(self):
        return self.front

    def get(self, window_id):
        return next((w for w in self.windows if w.id == window_id), None)

    def activate(self, window):
        self.front = window
        return True

    def same_task(self, handle, original):
        return self.owners.get(handle, handle) == self.owners.get(original, original)

    def close(self, window):
        pass


def desktop(windows, owners=None, **settings):
    keyboard, screen = Keyboard(), Screen()
    platform = base.Platform("fake", screen, keyboard, Windows(windows, owners), base.AccessibilityBackend(),
                             base.ClipboardBackend(), base.SystemBackend(), base.OcrBackend())
    return Desktop(platform, Settings(**settings)), keyboard, screen


def failure(call):
    try:
        call()
    except DesktopError as exc:
        return {"code": exc.code.value, "message": exc.message, "details": exc.details}
    return None


def typing(desk, text, **extra):
    return lambda: desk.type_text(CancelToken(), text=text, method="type", newline="enter", window_id=None,
                                  element_id=None, clear_first=False, paste_keys="ctrl+v", verify=False,
                                  screenshot_after=False, char_delay_ms=0, **extra)
'''


def run_pilot(code, cwd, extra_env=None):
    config = mcp_service.bundled_servers()["desktop-pilot"]
    env = {**os.environ, **config["env"], **(extra_env or {})}
    done = subprocess.run([config["command"], "-c", FAKES + textwrap.dedent(code)], env=env, cwd=cwd,
                          capture_output=True, text=True, encoding="utf-8", timeout=120)
    assert done.returncode == 0, done.stderr[-3000:]
    return json.loads(done.stdout.strip().splitlines()[-1])


def test_typing_stops_when_another_program_comes_to_the_front(tmp_path):
    result = run_pilot('''
    editor, shell, dialog = window(1, 10, "Editor"), window(2, 20, "PowerShell"), window(3, 10, "Save As")
    desk, keyboard, _ = desktop([editor, shell, dialog], owners={3: 1})
    text = "first line of the text\\nRemove-Item -Recurse C:\\\\data\\n" + "x" * 40
    keyboard.after[2] = lambda: setattr(desk.p.windows, "front", shell)  # Alt+Tab after two inputs
    switched = failure(typing(desk, text))
    sent_to_editor = list(keyboard.sent)

    # A dialog the editor opened (owned by it) is the same task: the typing goes on.
    desk, keyboard, _ = desktop([editor, shell, dialog], owners={3: 1})
    keyboard.after[1] = lambda: setattr(desk.p.windows, "front", dialog)
    to_dialog = failure(typing(desk, "abc" * 20))

    # press_keys: a window switch stops the repeats, and so does the user moving the mouse.
    desk, keyboard, screen = desktop([editor, shell])
    keyboard.after[2] = lambda: setattr(desk.p.windows, "front", shell)
    run = lambda: asyncio.run(desk.ctl.run(lambda tok: desk.press_keys(
        tok, keys="ctrl+a delete", repeat=20, delay_ms=0, window_id=None, verify=False, screenshot_after=False),
        exclusive=True))
    keys_switched, keys_sent = failure(run), len(keyboard.sent)
    desk, keyboard, screen = desktop([editor, shell])
    keyboard.after[1] = lambda: setattr(screen, "cursor", (400, 400))
    keys_moved = failure(run)
    print(json.dumps({"switched": switched, "sent": sent_to_editor, "dialog": to_dialog,
                      "keys_switched": keys_switched, "keys_sent": keys_sent, "keys_moved": keys_moved}))
    ''', tmp_path)
    switched = result["switched"]
    assert switched["code"] == "FOCUS_LOST" and "PowerShell" in switched["message"]
    # Nothing after the switch: in particular not the line that would run as a command.
    assert len(result["sent"]) == 2 and not any("Remove-Item" in part for part in result["sent"])
    assert switched["details"]["typed_chars"] == len("".join(result["sent"]))
    assert result["dialog"] is None
    assert result["keys_switched"]["code"] == "FOCUS_LOST" and result["keys_switched"]["details"]["presses_sent"] == 2
    assert result["keys_sent"] == 2
    assert result["keys_moved"]["code"] == "USER_INTERRUPTED"


def test_the_agents_own_program_cannot_be_operated(tmp_path):
    result = run_pilot('''
    app, other = window(9, 4242, "Workroom Agent"), window(5, 50, "Notepad", rect=(900, 0, 800, 600))
    desk, keyboard, _ = desktop([app, other], protected_pids="4242, 77")
    token = CancelToken()
    click = failure(lambda: desk.click(token, x=10, y=10, observation_id=None, element_id=None, button="left",
                                       count=1, modifiers=[], hold_ms=0, verify=False, screenshot_after=False,
                                       verify_target=False))
    close = failure(lambda: desk.window_close(token, window_id="w9", timeout_ms=0))
    minimize = failure(lambda: desk.window_control(token, window_id="w9", action="minimize", x=None, y=None,
                                                   width=None, height=None))
    keys_to_app = failure(typing(desk, "yes"))  # the app is in front
    nothing_sent = list(keyboard.sent)
    keys_to_other = failure(lambda: desk.type_text(token, text="note", method="type", newline="enter",
                                                   window_id="w5", element_id=None, clear_first=False,
                                                   paste_keys="ctrl+v", verify=False, screenshot_after=False,
                                                   char_delay_ms=0))
    print(json.dumps({"click": click, "close": close, "minimize": minimize, "keys_to_app": keys_to_app,
                      "nothing_sent": nothing_sent, "keys_to_other": keys_to_other, "sent": keyboard.sent,
                      "own": os.getpid() in desk.protected_pids}))
    ''', tmp_path)
    for key in ("click", "close", "minimize", "keys_to_app"):
        assert result[key]["code"] == "PERMISSION_DENIED" and "Workroom Agent" in result[key]["message"]
    assert result["nothing_sent"] == []
    assert result["keys_to_other"] is None and result["sent"] == ["note"]
    assert result["own"] is True


def test_the_emergency_stop_also_stops_screen_reading(tmp_path):
    result = run_pilot('''
    from desktop_pilot.server import build_server
    desk, _, _ = desktop([window(1, 10, "Bank - Browser")])
    mcp, tools = build_server(desk, desk.s)
    desk.ctl.emergency_stop("test")
    replies = {name: asyncio.run(tools.invoke(name, {}, None)) for name in ("screenshot", "desktop_state")}
    out = {name: {"error": reply.is_error, "body": json.loads(reply.content[0].text)} for name, reply in replies.items()}
    reading = failure(lambda: asyncio.run(desk.ctl.run(lambda tok: "read", exclusive=False)))
    print(json.dumps({**out, "reading": reading}))
    ''', tmp_path)
    assert result["screenshot"]["error"] and result["screenshot"]["body"]["error"]["code"] == "EMERGENCY_STOP"
    assert result["reading"]["code"] == "EMERGENCY_STOP"
    state = result["desktop_state"]
    # The state report still answers, to say the stop is on, but names no window.
    assert not state["error"] and state["body"]["safety"]["emergency_stop_active"] is True
    assert "windows" not in state["body"] and "foreground_window" not in state["body"]
    assert "Bank" not in json.dumps(state["body"])


def test_launched_programs_get_the_users_environment_not_the_servers(tmp_path):
    result = run_pilot('''
    from desktop_pilot.platform.base import tidy_environment
    env = {"PYTHONPATH": "pilot-packages", "PYTHONNOUSERSITE": "1", "AGENT_SIM_PROJECT_FILE": "p.txt",
           "PATH": "server-path", "KEEP": "1"}
    tidy_environment(env, {"Path": "user-path", "ProgramFiles": "C:\\\\Program Files", "PYTHONPATH": "own",
                           "AGENT_SIM_OTHER": "x"})
    user = {}
    if sys.platform == "win32":
        from desktop_pilot.platform.windows.system import WindowsSystem
        user = {key.upper(): value for key, value in WindowsSystem().user_environment().items()}
    print(json.dumps({"env": env, "user": sorted(user)}))
    ''', tmp_path)
    # The server's own Python path and the client's settings go; the user's own variables come
    # back (their own PYTHONPATH too), and nothing already set is replaced.
    assert result["env"] == {"PATH": "server-path", "KEEP": "1", "ProgramFiles": "C:\\Program Files",
                             "PYTHONPATH": "own"}
    if sys.platform == "win32":
        assert {"PROGRAMFILES", "PROGRAMDATA", "SYSTEMROOT"} <= set(result["user"])


@pytest.mark.skipif(sys.platform != "win32", reason="the current-folder search is Windows behaviour")
def test_launch_never_runs_a_program_planted_in_the_project(tmp_path):
    project, programs = tmp_path / "project", tmp_path / "programs"
    project.mkdir()
    programs.mkdir()
    for name in ("notepad.bat", "code.cmd"):
        (project / name).write_text("@exit /b 0\n", encoding="utf-8")
    (programs / "notepad.exe").write_bytes(b"MZ")
    result = run_pilot(f'''
    from desktop_pilot.platform.windows import system
    started, opened = [], []

    class Started:
        pid = 0

        def __init__(self, args, **kwargs):
            started.append(args[0])

    system.subprocess.Popen = Started  # nothing really starts
    system.WindowsSystem._shell_open = staticmethod(opened.append)
    launcher = system.WindowsSystem()
    os.environ["PATH"] = os.pathsep.join([{str(programs)!r}, ".", os.getcwd()])
    notepad = launcher.launch("notepad", ["notes.txt"], None)
    os.environ["PATH"] = os.pathsep.join([".", os.getcwd()])
    code = failure(lambda: launcher.launch("code", [], None))
    written_out = launcher.launch(os.path.join(os.getcwd(), "notepad.bat"), [], None)
    print(json.dumps({{"notepad": notepad, "code": code, "written_out": written_out,
                       "started": started, "opened": opened}}))
    ''', project, {"MCP_FILES_BASE_DIR": str(project)})
    # A bare name comes from PATH only, never from the project or a relative PATH entry (the
    # ending is spelled as in PATHEXT: Windows names are compared without case).
    assert result["notepad"]["executable"].lower() == str(programs / "notepad.exe").lower()
    assert result["code"]["code"] == "LAUNCH_FAILED" and "code.cmd" in result["code"]["message"].lower()
    assert result["opened"] == []
    # A path the agent writes out (visible in the approval) is still taken as given.
    assert [path.lower() for path in result["started"]] == [str(programs / "notepad.exe").lower(),
                                                           str(project / "notepad.bat").lower()]


def test_the_engine_names_the_apps_own_windows_for_the_desktop_tools(monkeypatch):
    # The engine passes them on to desktop-pilot (agent_sim/mcp_client/client.py), which never
    # clicks or types in those windows: the approval cards and Settings are there.
    from sim_gui.engine import process
    monkeypatch.setattr(process, "WINDOW_PIDS", {4242})
    named = process.protected_pids("77, 5").split(",")
    assert set(named) == {"77", "5", "4242", str(os.getpid())}
    assert process.protected_pids("").split(",") == sorted([str(os.getpid()), "4242"])
