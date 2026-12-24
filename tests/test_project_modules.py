"""A chat's folder is where the app's programs work, never where Python looks for its modules: a file there named like
one of them (bisect.py, typing.py) is the user's, and opening a chat must not run it. With the real engine."""
from __future__ import annotations

import json
import os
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
SERVER = '''from mcp.server.fastmcp import FastMCP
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
                   "use_mcp": True, "mcp_enabled": ["own"], "planning_enabled": False, "skills_enabled": False, "persistent_memory": False})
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


@pytest.mark.parametrize("own", ["", os.pathsep.join(["one", "two"])])
def test_an_engine_gets_the_users_module_path_and_nothing_of_the_apps(monkeypatch, own):
    """What the engine is started with goes on to the agent's commands, the hooks and the servers."""
    if own:
        monkeypatch.setenv("PYTHONPATH", own)
    else:
        monkeypatch.delenv("PYTHONPATH", raising=False)
    assert launch({}, None).processEnvironment().value("PYTHONPATH") == own
