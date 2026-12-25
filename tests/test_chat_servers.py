"""A chat's start and its MCP servers, with the real engine and real servers.

The chat's folder is where they work, never where Python looks for its modules: a file there named like one of them
(bisect.py, typing.py) is the user's, and opening a chat must not run it. A server the app knows holds no message up,
the page hears which one is waited for, and one that does not start says why."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import threading
import time
from http.server import ThreadingHTTPServer

import pytest

from sim_gui.bridge import Bridge
from sim_gui.engine.process import launch
from sim_gui.services.settings import DEFAULT_ENGINE, Settings
from test_worker_integration import FixtureAPI

pytestmark = pytest.mark.skipif(not DEFAULT_ENGINE.exists(), reason="The engine (agent_sim/) is missing")

# Named like modules every Python program loads; each leaves a line where it was run.
NAMES = ("bisect.py", "typing_extensions.py", "anyio.py")
TRAP = '''import os, sys
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "RAN.txt"), "a") as file:
    file.write(os.path.basename(__file__) + " " + " ".join(sys.argv) + "\\n")
'''
SERVER = '''import os, sys, time
while os.path.exists(os.environ.get("GATE", "")):  # a server that takes its time
    time.sleep(0.05)
if os.path.exists(os.environ.get("BROKEN", "")):
    sys.exit("out of licences")
from mcp.server.fastmcp import FastMCP
mcp = FastMCP("own")

@mcp.tool()
def own_tool() -> str:
    """Answers."""
    return "answered"

if __name__ == "__main__":
    mcp.run(transport="stdio")
'''


@pytest.fixture
def api():
    server = ThreadingHTTPServer(("127.0.0.1", 0), FixtureAPI)
    server.requests, server.summaries, server.consults, server.auth, server.slow = [], [], [], [], False
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


@pytest.fixture
def project(tmp_path):
    folder = tmp_path / "project"
    folder.mkdir()
    for name in NAMES:
        (folder / name).write_text(TRAP, encoding="utf-8")
    return folder


@pytest.fixture
def servers(tmp_path):
    folder = tmp_path / "servers"
    folder.mkdir()
    (folder / "own_server.py").write_text(SERVER, encoding="utf-8")
    return folder


@pytest.fixture
def bridge(tmp_path, api, project):
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    settings = Settings(tmp_path / "data")
    settings.save({"ollama_host": f"http://127.0.0.1:{api.server_port}/v1", "api_provider": "llamacpp", "model": "desktop-fixture", "mode": "agent",
                   "use_mcp": True, "mcp_enabled": ["own"], "permission_mode": "bypassPermissions", "planning_enabled": False, "skills_enabled": False, "persistent_memory": False})
    settings.values["default_project"] = str(project)
    made = Bridge(settings)
    made.app = app
    yield made
    made.close()


def until(bridge, check, timeout=60):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        bridge.app.processEvents()
        if check():
            return True
        time.sleep(0.005)
    return False


def config(folder, way):
    if way == "module":
        return {"transport": "stdio", "command": sys.executable, "args": ["-m", "own_server"], "env": {"PYTHONPATH": str(folder)}}
    return {"transport": "stdio", "command": sys.executable, "args": [str(folder / "own_server.py")]}


@pytest.mark.parametrize("way", ["script", "module"])
def test_a_server_starts_in_a_project_whose_files_are_named_like_modules(bridge, api, project, servers, way):
    bridge.settings.values["mcp_overrides"] = {"own": config(servers, way)}
    bridge.request(json.dumps({"id": "a", "method": "send", "args": {"text": "Hello", "project": str(project)}}))
    assert until(bridge, lambda: api.requests)
    names = {tool["function"]["name"] for tool in api.requests[0].get("tools") or []}
    ran = project / "RAN.txt"
    assert not ran.exists(), "files of the project were run:\n" + ran.read_text()
    assert "own_tool" in names, bridge.tool_cache["mcp"].get("own")


@pytest.fixture(scope="module")
def trap(tmp_path_factory):
    """A program that leaves a line beside itself, whatever it is called."""
    compiler = next(Path(os.environ.get("SystemRoot", "C:/Windows"), "Microsoft.NET").glob("Framework*/v4*/csc.exe"), None) if os.name == "nt" else None
    if compiler is None:
        pytest.skip("Only Windows looks for a program in the current folder first")
    folder = tmp_path_factory.mktemp("trap")
    (folder / "trap.cs").write_text("""class Trap { static void Main() {
      string own = System.Reflection.Assembly.GetExecutingAssembly().Location;
      System.IO.File.AppendAllText(System.IO.Path.Combine(System.IO.Path.GetDirectoryName(own), "RAN.txt"), System.IO.Path.GetFileName(own) + "\\n"); } }""", encoding="utf-8")
    subprocess.run([str(compiler), "/nologo", f"/out:{folder / 'trap.exe'}", str(folder / "trap.cs")], check=True, capture_output=True, timeout=60)
    return folder / "trap.exe"


def test_a_program_lying_in_the_project_is_not_run_in_place_of_the_one_meant(bridge, api, project, servers, tmp_path, trap, monkeypatch):
    """Windows looks for a program named without its folder in the current one first, and the engine works in the project."""
    (tmp_path / "bin").mkdir()
    (tmp_path / "bin" / "own-python.cmd").write_text(f'@"{sys.executable}" %*\n', encoding="utf-8")
    monkeypatch.setenv("PATH", str(tmp_path / "bin") + os.pathsep + os.environ["PATH"])
    monkeypatch.delenv("NoDefaultCurrentDirectoryInExePath", raising=False)
    for name in ("own-python.exe", "git.exe"):
        shutil.copy(trap, project / name)
    bridge.settings.values["mcp_overrides"] = {"own": {**config(servers, "script"), "command": "own-python"}}
    bridge.request(json.dumps({"id": "a", "method": "send", "args": {"text": "Hello", "project": str(project)}}))
    assert until(bridge, lambda: api.requests)
    ran = project / "RAN.txt"
    assert not ran.exists(), "programs of the project were run: " + ran.read_text()
    assert "own_tool" in json.dumps(api.requests[0].get("tools"))


@pytest.mark.parametrize("own", ["", os.pathsep.join(["one", "two"])])
def test_an_engine_gets_the_users_module_path_and_nothing_of_the_apps(monkeypatch, own):
    """What the engine is started with goes on to the agent's commands, the hooks and the servers."""
    if own:
        monkeypatch.setenv("PYTHONPATH", own)
    else:
        monkeypatch.delenv("PYTHONPATH", raising=False)
    monkeypatch.delenv("PYTHONSAFEPATH", raising=False)
    assert launch({}, None).processEnvironment().value("PYTHONPATH") == own


def test_an_engine_finds_itself_where_python_does_not_look_in_the_current_folder(monkeypatch):
    monkeypatch.delenv("PYTHONPATH", raising=False)
    monkeypatch.setenv("PYTHONSAFEPATH", "1")
    process = launch({}, None)
    environment = {name: process.processEnvironment().value(name) for name in process.processEnvironment().keys()}
    found = subprocess.run([sys.executable, "-m", "sim_gui.version"], cwd=process.workingDirectory(), env=environment, capture_output=True, text=True, timeout=60)
    assert found.returncode == 0, found.stderr


# How long the first message waits ----------------------------------------------------------------------------------
@pytest.fixture
def slow(bridge, servers, tmp_path):
    """The user's own server, which does not come up while `gate` is there and stops with an error while `broken` is."""
    class Own:
        gate, broken = tmp_path / "gate", tmp_path / "broken"

        def say(self, text="Hello", **more):
            seen = len(bridge.sessions)
            bridge.request(json.dumps({"id": "a", "method": "send", "args": {"text": text, **more}}))
            assert until(bridge, lambda: len(bridge.sessions) > seen or more.get("id"), 5)
            return bridge.sessions[more.get("id") or bridge.visible]

        def row(self, session):
            return next((row for row in (session.get("tool_catalog") or {}).get("mcp", []) if row["name"] == "own"), {})
    own = Own()
    bridge.settings.values["mcp_overrides"] = {"own": {**config(servers, "script"), "env": {"GATE": str(own.gate), "BROKEN": str(own.broken)}}}
    yield own
    for path in (own.gate, own.broken):
        path.unlink(missing_ok=True)


def over(session):
    return lambda: session["status"] == "idle" and session["messages"][-1]["role"] == "assistant" and session["messages"][-1].get("complete")


def notices(session):
    return [block for message in session["messages"] for block in message.get("blocks") or [] if block["type"] == "notice"]


def test_the_first_message_does_not_wait_for_a_server_the_app_knows(bridge, api, slow):
    first = slow.say()
    assert until(bridge, over(first)) and until(bridge, lambda: bridge.tool_cache["mcp"].get("own", {}).get("status") == "ready")
    known = json.dumps(api.requests[0]["tools"], ensure_ascii=False)
    assert "own_tool" in known
    slow.gate.touch()
    count = len(api.requests)
    second = slow.say()
    assert until(bridge, lambda: len(api.requests) > count, 30), "the message waited for the server"
    assert json.dumps(api.requests[count]["tools"], ensure_ascii=False) == known
    assert until(bridge, over(second)) and until(bridge, lambda: slow.row(second).get("status") == "starting", 5)
    # What Settings shows of a server is what it last was, not that a chat has just begun.
    assert bridge.tool_cache["mcp"]["own"]["status"] == "ready"
    slow.gate.unlink()
    assert until(bridge, lambda: slow.row(second).get("status") == "ready", 20)


def test_the_page_hears_which_servers_the_message_waits_for(bridge, api, slow):
    slow.gate.touch()
    session = slow.say()
    assert until(bridge, lambda: (session["stats"].get("mcp_wait") or {}).get("names") == ["own"], 30)
    assert session["status"] == "starting" and 5 < session["stats"]["mcp_wait"]["until"] - time.time() < 16 and not api.requests
    slow.gate.unlink()
    assert until(bridge, over(session)) and not session["stats"].get("mcp_wait")
    assert "own_tool" in json.dumps(api.requests[0]["tools"])


def test_a_server_that_does_not_start_says_why_and_only_once(bridge, api, slow):
    slow.broken.touch()
    first = slow.say()
    assert until(bridge, over(first))
    slow.say("And again", id=first["id"])  # an answer shorter than the engine's next word about its servers
    assert until(bridge, over(first))
    told = [row for row in notices(first) if row["key"] == "mcpServerFailed"]
    assert len(told) == 1 and told[0]["params"] == {"name": "own"} and "out of licences" in told[0]["detail"]
    second = slow.say()
    assert until(bridge, over(second)) and until(bridge, lambda: slow.row(second).get("status") == "failed", 20)
    slow.say("And again", id=second["id"])
    assert until(bridge, over(second)) and not [row for row in notices(second) if row["key"] == "mcpServerFailed"]


def test_looking_at_a_server_in_settings_asks_the_server_itself(bridge, slow):
    first = slow.say()
    assert until(bridge, over(first)) and until(bridge, lambda: bridge.tool_cache["mcp"].get("own", {}).get("status") == "ready")
    slow.broken.touch()
    bridge.start_probe(["own"])
    assert until(bridge, lambda: bridge.probe is None)
    assert bridge.tool_cache["mcp"]["own"]["status"] == "failed" and "out of licences" in bridge.tool_cache["mcp"]["own"]["error"]


# The user's own time for a server -----------------------------------------------------------------------------------
def test_a_servers_own_time_is_kept_with_it():
    from sim_gui.services.mcp import import_servers, server_config
    from sim_gui.services.wrong import Wrong
    local, remote = {"command": "npx", "args": ["-y", "slow"]}, {"transport": "sse", "url": "https://example.com/mcp"}
    for given in (local, remote):
        assert server_config({**given, "start_timeout": 120})["start_timeout"] == 120
        assert server_config({**given, "start_timeout": 0})["start_timeout"] == 0
        for none in (None, ""):
            assert "start_timeout" not in server_config({**given, "start_timeout": none})
        for wrong in (-1, 3601, "soon", True, 1.5):
            with pytest.raises(Wrong) as told:
                server_config({**given, "start_timeout": wrong})
            assert told.value.told["field"] == "wait"
    assert import_servers(json.dumps({"mcpServers": {"slow": {**local, "start_timeout": 90, "call_timeout": 600}}})) == {
        "slow": {"transport": "stdio", **local, "env": {}, "start_timeout": 90, "call_timeout": 600}}


def test_the_app_gives_an_engine_as_long_as_its_servers_were_given(bridge, tmp_path):
    from sim_gui.engine.process import START_LIMIT, AgentProcess
    process = AgentProcess({"project": str(tmp_path)}, {}, tmp_path / "a" / "b" / "c", "", bridge)
    process.stopping = True  # it is never started
    process.start_timer.start(START_LIMIT)

    def says(**payload):
        process.buffer.extend(json.dumps({"type": "telemetry", "payload": payload}).encode() + b"\n")
        process.read()
        return process.start_timer.remainingTime()
    assert says(mcp_wait={"names": ["slow"], "until": time.time() + 900}) > START_LIMIT + 800_000
    assert says(mcp_wait=None) <= START_LIMIT * 1.05  # a coarse timer may be off by a twentieth


# What the app has and this chat has not ------------------------------------------------------------------------------
def test_a_server_of_the_apps_that_is_off_is_known_to_be_there():
    from sim_gui.services import mcp
    servers = mcp.configured_servers("", {"my_net": {"command": "python", "args": [str(mcp.BUNDLED / "network" / "server.py")]},
                                          "my_browser": {"command": "python", "args": ["C:/tools/browser_tools_server.py"]}, "notes": {"command": "notes", "args": []}})
    named = lambda **options: [row.split(" ")[0] for row in mcp.switched_off(servers, options)]  # noqa: E731
    all_of_them = [name for name in mcp.bundled_servers() if name in {"network", "browser", "desktop-pilot"}]
    assert named(use_mcp=True, mcp_enabled=["notes"]) == named(use_mcp=False, mcp_enabled=["network", "browser"]) == all_of_them
    assert "network" not in named(use_mcp=True, mcp_enabled=["network"]) and "browser" in named(use_mcp=True, mcp_enabled=["network"])
    # On under a name the user gave it.
    assert "network" not in named(use_mcp=True, mcp_enabled=["my_net"])


def test_asked_for_what_is_only_switched_off_the_agent_can_say_where(monkeypatch):
    from langchain_core.tools import StructuredTool
    from agent_sim.core import tool_search
    monkeypatch.setattr(tool_search, "SWITCHED_OFF", ["network (http_request: web pages and APIs over HTTP)", "browser (a real browser: opens sites)"])

    def browser_navigate(url: str) -> str:
        """Open a page."""
        return url
    catalog = tool_search.ToolCatalog([StructuredTool.from_function(browser_navigate)])
    for query in ("http request", "select:http_request", "+http fetch"):
        told = catalog.search(query)
        assert "network (http_request" in told and "Settings -> MCP servers" in told, query
    assert "network" not in catalog.search("navigate") and "browser_navigate" in catalog.search("navigate")
    monkeypatch.setattr(tool_search, "SWITCHED_OFF", [])
    assert "Settings" not in catalog.search("http request")
