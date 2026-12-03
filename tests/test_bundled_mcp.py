"""The MCP servers that come with the app (browser, desktop-pilot): pinned copies in mcp-servers/,
offered in Settings (off until switched on) when their own packages are there, and started the way
the engine starts any MCP server."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from sim_gui.services import mcp as mcp_service  # noqa: E402

SEPARATOR = ";" if sys.platform == "win32" else ":"


def test_the_copies_match_their_pinned_versions():
    import vendor_mcp
    assert vendor_mcp.problems() == []
    pins = json.loads((ROOT / "mcp-servers" / "versions.json").read_text(encoding="utf-8"))
    assert set(pins) == {"desktop-pilot", "browser"} and all(len(pin["commit"]) == 40 for pin in pins.values())


def test_the_browser_is_offered_only_with_its_own_packages(tmp_path):
    (tmp_path / "browser").mkdir()
    (tmp_path / "browser" / "server.py").write_text("", encoding="utf-8")
    assert mcp_service.bundled_servers(tmp_path, python="py") == {}
    (tmp_path / "browser" / "packages" / "curl_cffi").mkdir(parents=True)
    browser = mcp_service.bundled_servers(tmp_path, python="py")["browser"]
    assert browser["command"] == "py" and browser["args"] == [str(tmp_path / "browser" / "server.py")]
    # Its own packages come before the app's.
    assert browser["env"]["PYTHONPATH"].split(SEPARATOR) == [str(tmp_path / "browser" / "packages"),
                                                             str(tmp_path / "browser")]


def test_desktop_pilot_is_offered_only_with_its_own_packages(tmp_path):
    (tmp_path / "desktop-pilot" / "src" / "desktop_pilot").mkdir(parents=True)
    assert mcp_service.bundled_servers(tmp_path, python="py") == {}
    (tmp_path / "desktop-pilot" / "packages" / "mcp").mkdir(parents=True)
    pilot = mcp_service.bundled_servers(tmp_path, python="py").get("desktop-pilot")
    if sys.platform == "darwin":
        assert pilot is None  # it runs on Windows and Linux
        return
    assert pilot["command"] == "py" and pilot["args"] == ["-m", "desktop_pilot"]
    # Its own packages (version 2 of the MCP SDK) come before the app's.
    assert pilot["env"]["PYTHONPATH"].split(SEPARATOR) == [str(tmp_path / "desktop-pilot" / "packages"),
                                                           str(tmp_path / "desktop-pilot" / "src")]


def test_the_browser_tab_takes_the_bundled_browser_and_the_users_own(tmp_path):
    from sim_gui.services import browser
    assert browser.browser_source(str(browser.BUNDLED_SERVER), tmp_path) == browser.BUNDLED_SERVER.resolve()
    own = tmp_path / "mcp_tools" / "NewMCPBrowser" / "server.py"
    own.parent.mkdir(parents=True)
    own.write_text("", encoding="utf-8")
    assert browser.browser_source(str(own), tmp_path) == own.resolve()
    # Any other server.py, or the user's copy outside the engine's folder, is left as it is.
    other = tmp_path / "elsewhere" / "server.py"
    other.parent.mkdir()
    other.write_text("", encoding="utf-8")
    assert browser.browser_source(str(other), tmp_path) is None
    assert browser.browser_source(str(own), tmp_path / "elsewhere") is None


def test_a_configuration_of_the_same_name_replaces_the_apps_own(tmp_path):
    bundled = {"desktop-pilot": {"transport": "stdio", "command": "py", "args": ["-m", "desktop_pilot"], "env": {}}}
    assert mcp_service.configured_servers(tmp_path, {}, bundled) == bundled
    mine = {"transport": "stdio", "command": "python", "args": ["pilot.py"], "env": {}}
    (tmp_path / "mcp_servers.json").write_text(json.dumps({"mcpServers": {"desktop-pilot": mine}}), encoding="utf-8")
    assert mcp_service.configured_servers(tmp_path, {}, bundled) == {"desktop-pilot": mine}
    # Removed in Settings: gone, until restored.
    assert mcp_service.configured_servers(tmp_path, {"desktop-pilot": None}, bundled) == {}


def test_settings_list_the_apps_own_servers_switched_off(tmp_path, monkeypatch):
    from sim_gui.services import settings as settings_module
    bundled = {"browser": {"transport": "stdio", "command": "py", "args": ["server.py"], "env": {}}}
    monkeypatch.setattr(settings_module, "bundled_servers", lambda: bundled)
    monkeypatch.setattr(mcp_service, "bundled_servers", lambda *args, **kwargs: bundled)
    rows = {row["name"]: row for row in settings_module.Settings(tmp_path).catalog()["mcp"]}
    assert rows["browser"]["bundled"] is True and rows["browser"]["enabled"] is False


def run_server(config, steps):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    async def run():
        params = StdioServerParameters(command=config["command"], args=config["args"], env=config["env"])
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                return await steps(session)

    return asyncio.run(asyncio.wait_for(run(), 120))


@pytest.mark.skipif("desktop-pilot" not in mcp_service.bundled_servers(),
                    reason="desktop-pilot's own packages are not installed (setup installs them)")
def test_desktop_pilot_runs_on_its_own_packages_through_the_engines_client():
    async def steps(session):
        return [tool.name for tool in (await session.list_tools()).tools]

    names = run_server(mcp_service.bundled_servers()["desktop-pilot"], steps)
    assert {"screenshot", "click", "type_text"} <= set(names)


@pytest.mark.skipif("browser" not in mcp_service.bundled_servers(),
                    reason="the browser's own packages are not installed (setup installs them)")
def test_the_bundled_browser_opens_a_page_through_the_engines_client():
    async def steps(session):
        names = [tool.name for tool in (await session.list_tools()).tools]
        await session.call_tool("browser_init", {"headless": True})
        try:
            await session.call_tool("browser_navigate", {"url": "data:text/html,<title>Bundled</title><button>Go</button>"})
            found = await session.call_tool("browser_get_interactive_elements", {})
        finally:
            await session.call_tool("browser_close", {})
        return names, json.loads(found.content[0].text)

    names, found = run_server(mcp_service.bundled_servers()["browser"], steps)
    assert {"browser_navigate", "browser_click", "browser_type"} <= set(names)
    assert found["title"] == "Bundled" and found["count"] == 1
