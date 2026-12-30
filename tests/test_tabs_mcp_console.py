"""Tab sides and pinned tabs in the settings, MCP calls in the background, and starting the app
without a console window."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
import sys
import time
from types import SimpleNamespace

import pytest

from sim_gui.services.settings import DEFAULT_ENGINE, DEFAULTS, ROOT, Settings, clean_pinned_tabs

engine_needed = pytest.mark.skipif(not DEFAULT_ENGINE.exists(), reason="The engine (agent_sim/) is missing")


def settings(tmp_path):
    return Settings(tmp_path, "")


def test_tab_sides_and_pins_are_checked(tmp_path):
    values = settings(tmp_path)
    assert DEFAULTS["browser_tab_side"] == "left" and DEFAULTS["pinned_tabs"] == [] and DEFAULTS["mcp_background"] is False
    saved = values.save({"browser_tab_side": "right", "changes_tab_side": "right", "changes_open_in_tab": True,
                         "pinned_tabs": [{"key": "agent:tests", "side": "left", "label": "  tests  "},
                                         {"key": "ext:context-bars", "side": "right"},
                                         {"key": "agent:tests", "side": "right"}]})
    assert saved["browser_tab_side"] == "right" and saved["changes_open_in_tab"] is True
    # The first pin of a tab counts; the label is tidied.
    assert saved["pinned_tabs"] == [{"key": "agent:tests", "side": "left", "label": "tests"},
                                    {"key": "ext:context-bars", "side": "right", "label": ""}]
    for bad in ({"browser_tab_side": "top"}, {"pinned_tabs": [{"key": "browser", "side": "left"}]},
                {"pinned_tabs": [{"key": "agent:x", "side": "middle"}]}, {"pinned_tabs": "agent:x"},
                {"pinned_tabs": [{"key": "agent:a\nb", "side": "left"}]}):
        with pytest.raises(ValueError):
            values.save(bad)
    with pytest.raises(ValueError):
        clean_pinned_tabs([{"key": f"agent:{n}", "side": "left"} for n in range(41)])


def test_tab_settings_stay_in_the_app_and_background_mcp_reaches_the_engine(tmp_path):
    from sim_gui.bridge import Bridge
    values = settings(tmp_path)
    values.save({"mcp_background": True, "browser_tab_side": "right"})
    bridge = Bridge(values)
    try:
        options = bridge.worker_options()
        assert options["mcp_background"] is True
        assert not {"browser_tab_side", "changes_tab_side", "pinned_tabs", "changes_open_in_tab"} & set(options)
        # Switching background MCP calls on or off takes a new engine: the tools change.
        assert "mcp_background" in bridge.restart_options()
    finally:
        bridge.close()


# MCP calls in the background ---------------------------------------------------------------------
@pytest.fixture
def engine(tmp_path):
    if not DEFAULT_ENGINE.exists():
        pytest.skip("Sibling agent_sim checkout required")
    sys.path.insert(0, str(DEFAULT_ENGINE.parent))
    from agent_sim.core.background_tasks import background_tasks
    from agent_sim.core import tool_results
    folder = tmp_path / "session"
    folder.mkdir()
    original = tool_results.get_session_dir
    tool_results.get_session_dir = lambda: folder
    told = []
    background_tasks.listeners.append(told.append)
    yield SimpleNamespace(tasks=background_tasks, told=told, folder=folder)
    background_tasks.listeners.remove(told.append)
    tool_results.get_session_dir = original


def fake_mcp_tool(seconds=0.4, reply="found atlas", schema=None, name="slow_search"):
    from langchain_core.tools import StructuredTool

    calls = []

    async def run(**arguments):
        calls.append(arguments)
        await asyncio.sleep(seconds)
        return reply + " " + json.dumps(arguments, sort_keys=True)

    schema = schema or {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}
    tool = StructuredTool(name=name, description="Search slowly.", args_schema=schema, coroutine=run,
                          func=lambda **arguments: asyncio.run(run(**arguments)))
    return tool, calls


def wrapped(tool, background=True, rules=()):
    from agent_sim.mcp_client import client
    from sim_gui.engine.desktop_tools import DesktopTools
    host = SimpleNamespace(rules=list(rules), options={"mcp_background": background}, pilot="")
    wrap = DesktopTools.mcp_wrapper(host, client.wrap_mcp_tool)
    return wrap(tool, require_confirmation=False, server_name="slow", exposed_name=tool.name)


def until(check, timeout=10):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if check():
            return True
        time.sleep(0.05)
    raise AssertionError("Timed out")


def test_an_mcp_call_can_run_in_the_background(engine):
    tool, calls = fake_mcp_tool()
    offered = wrapped(tool)
    properties = offered.args_schema["properties"]
    assert "run_in_background" in properties and properties["query"] == {"type": "string"}
    started = time.monotonic()
    answer = json.loads(asyncio.run(offered.ainvoke({"query": "atlas", "run_in_background": True})))
    assert time.monotonic() - started < 0.3  # it did not wait for the call
    task = engine.tasks.tasks[answer["task_id"]]
    assert answer["status"] == "running" and task.process.poll() is None
    assert task.label.startswith("MCP slow/slow_search") and '"query": "atlas"' in task.label
    until(task.done.is_set)
    # The server got only its own arguments; the agent hears the result as for a command.
    assert calls == [{"query": "atlas"}]
    assert task.status == "completed" and task.process.poll() == 0
    assert Path(answer["output_file"]).read_text(encoding="utf-8") == 'found atlas {"query": "atlas"}'
    until(lambda: engine.told == [task])  # the engine hears of it just after the task ends
    notice = engine.tasks.notice(task)
    assert "has finished: completed" in notice and "found atlas" in notice
    assert '"status": "completed"' in engine.tasks.output(task.id)
    # Without the argument the call is as it always was.
    assert asyncio.run(offered.ainvoke({"query": "plain"})) == 'found atlas {"query": "plain"}'


def test_a_background_mcp_call_is_stopped_or_times_out(engine):
    from sim_gui.engine import mcp_background
    tool, _calls = fake_mcp_tool(seconds=30)
    offered = wrapped(tool)
    answer = json.loads(asyncio.run(offered.ainvoke({"query": "x", "run_in_background": True})))
    task = engine.tasks.tasks[answer["task_id"]]
    time.sleep(0.2)
    assert "the MCP call was cancelled" in engine.tasks.stop(task.id)  # task_stop and the app's Stop
    assert task.done.is_set() and task.status == "stopped"
    assert "already finished" in engine.tasks.stop(task.id)
    # A call that runs past its time is cancelled.
    started = json.loads(mcp_background.start(lambda: asyncio.sleep(30), "MCP slow/x", timeout=0.3))
    late = engine.tasks.tasks[started["task_id"]]
    until(late.done.is_set)
    assert late.status == "timeout" and "did not end within" in late.output.read_text(encoding="utf-8")
    # A command started in the background is still stopped by the engine itself.
    assert engine.tasks.stop("nope") == "Error: unknown background task ID."


def test_background_mcp_is_offered_only_when_switched_on(engine):
    tool, _ = fake_mcp_tool()
    assert "run_in_background" not in wrapped(tool, background=False).args_schema["properties"]
    # Off: the argument is not the app's and reaches the server unchanged (a tool may have its own).
    own, calls = fake_mcp_tool(name="own_search", schema={"type": "object", "properties": {"run_in_background": {"type": "boolean"}}})
    assert asyncio.run(wrapped(own).ainvoke({"run_in_background": True})).startswith("found atlas")
    assert calls == [{"run_in_background": True}]
    asker, _ = fake_mcp_tool(name="ask_user", schema={"type": "object", "properties": {"question": {"type": "string"}}})
    assert "run_in_background" not in wrapped(asker).args_schema["properties"]


def test_a_denied_mcp_call_never_starts_in_the_background(engine):
    from agent_sim.core.permissions import get_permission_context
    tool, calls = fake_mcp_tool()
    offered = wrapped(tool)
    context = get_permission_context()
    saved = list(context.deny_rules) if hasattr(context, "deny_rules") else None
    before = len(engine.tasks.tasks)
    try:
        if saved is None:
            pytest.skip("This engine keeps its deny rules elsewhere")
        context.deny_rules.append("slow_search")
        reply = asyncio.run(offered.ainvoke({"query": "x", "run_in_background": True}))
    finally:
        if saved is not None:
            context.deny_rules[:] = saved
    assert reply.startswith("Tool call denied") and calls == [] and len(engine.tasks.tasks) == before


# A real engine with a small MCP server of the test's own -----------------------------------------
SLOW_SERVER = """
import asyncio
from mcp.server.fastmcp import FastMCP

app = FastMCP("slow")


@app.tool()
async def slow_search(query: str) -> str:
    \"\"\"Search for a word, slowly.\"\"\"
    await asyncio.sleep(1.5)
    return "found " + query


app.run()
"""


@engine_needed
def test_the_agent_runs_an_mcp_tool_in_the_background(tmp_path):
    from test_worker_integration import Client, FixtureAPI
    from http.server import ThreadingHTTPServer
    import threading
    from sim_gui.engine.process import worker_python

    api = ThreadingHTTPServer(("127.0.0.1", 0), FixtureAPI)
    api.requests, api.summaries, api.consults, api.auth, api.slow = [], [], [], [], False
    threading.Thread(target=api.serve_forever, daemon=True).start()
    script = tmp_path / "slow_server.py"
    script.write_text(SLOW_SERVER, encoding="utf-8")

    def main(messages):
        if not any(message.get("role") == "tool" for message in messages):
            return "slow_search", {"query": "atlas", "run_in_background": True}
        return None
    api.main_script = main
    options = {"use_mcp": True, "mcp_background": True, "mcp_enabled": ["slow"],
               "mcp_overrides": {"slow": {"transport": "stdio", "command": worker_python({}), "args": [str(script)]}},
               "mcp_approvals": [{"server": "slow", "tool": "*"}]}
    client = Client(tmp_path, api, mode="agent", permission="bypassPermissions", extra_options=options)
    try:
        client.send(type="send", text="Search for atlas in the background")
        client.until("turn_finished", timeout=90)
        started = next(event["payload"]["content"] for event in client.seen
                       if event["type"] == "tool_result" and event["payload"].get("name") == "slow_search")
        assert '"task_id"' in started and "runs on while you work" in started
        first = next(row for row in api.requests if any(
            tool["function"]["name"] == "slow_search" for tool in row.get("tools") or []))
        tool = next(row for row in first["tools"] if row["function"]["name"] == "slow_search")
        assert "run_in_background" in tool["function"]["parameters"]["properties"]
        system = "\n".join(str(row.get("content")) for row in first["messages"] if row["role"] == "system")
        assert "MCP calls in the background" in system
        done = client.until("background_done", timeout=30)["payload"]
        assert "has finished: completed" in done["text"] and "found atlas" in done["text"]
        assert done["detail"].startswith("MCP slow/slow_search")
    finally:
        client.close()
        api.shutdown()
        api.server_close()


# Starting without a console window ----------------------------------------------------------------
def test_start_bat_opens_the_app_without_a_console():
    start = (ROOT / "start.bat").read_text(encoding="utf-8")
    assert r'start "" ".venv\Scripts\pythonw.exe" main.py' in start and "exit /b 0" in start
    # The console stays available to watch the output.
    assert "python.exe" in (ROOT / "start-console.bat").read_text(encoding="utf-8")


def test_without_a_console_the_output_goes_to_a_log(tmp_path, monkeypatch):
    from sim_gui.app import log_output
    assert log_output(tmp_path) is None  # with a console nothing changes
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)
    (tmp_path / "agent-sim.log").write_text("x" * 50, encoding="utf-8")
    log = log_output(tmp_path, limit=10)
    try:
        print("Telegram replies: offline", file=sys.stderr)
        sys.stderr.flush()
        assert log == tmp_path / "agent-sim.log"
        assert "Telegram replies: offline" in log.read_text(encoding="utf-8")
        assert (tmp_path / "agent-sim.old.log").read_text(encoding="utf-8") == "x" * 50  # the long one is kept aside
    finally:
        sys.stderr.close()


@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
def test_a_start_failure_without_a_console_is_written_down():
    import subprocess
    # pythonw has no console: the reason lands in a file next to main.py and in a message box
    # (replaced here, so the test does not wait for a click).
    code = ("import sys, ctypes; ctypes.windll.user32.MessageBoxW = lambda *a: 0; sys.stderr = None; "
            f"sys.path.insert(0, {str(ROOT)!r}); import main; main.report('boom: no PySide6')")
    log = ROOT / "agent-sim-start-error.log"
    log.unlink(missing_ok=True)
    try:
        subprocess.run([sys.executable, "-c", code], timeout=30, check=True)
        assert log.read_text(encoding="utf-8") == "boom: no PySide6"
    finally:
        log.unlink(missing_ok=True)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows shortcuts")
def test_the_shortcut_opens_the_app_with_pythonw(tmp_path):
    import os
    import subprocess
    from test_retry_tray_icons import qt_app
    from sim_gui.bridge import Bridge
    qt_app()
    values = settings(tmp_path / "data")
    assert values.public()["can_make_shortcut"] == "windows"
    bridge = Bridge(values)
    try:
        paths = bridge.make_shortcut([tmp_path])
    finally:
        bridge.close()
    link = tmp_path / "Workroom Agent.lnk"
    assert paths == [str(link)] and link.is_file()
    assert (tmp_path / "data" / "agent-sim.ico").stat().st_size > 1000
    read = ("$l = (New-Object -ComObject WScript.Shell).CreateShortcut($env:LINK); "
            "Write-Output $l.TargetPath; Write-Output $l.Arguments; Write-Output $l.WorkingDirectory")
    shown = subprocess.run(["powershell", "-NoProfile", "-Command", read], env={**os.environ, "LINK": str(link)},
                           capture_output=True, text=True, timeout=60).stdout.splitlines()
    assert shown[0].lower().endswith("pythonw.exe") and shown[1].strip('"') == str(ROOT / "main.py") and shown[2] == str(ROOT)
