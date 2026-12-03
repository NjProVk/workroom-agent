"""The MCP server that comes with the app (desktop-pilot): a pinned copy in mcp-servers/, offered in
Settings (off until switched on) when its own packages are there, and started the way the engine
starts any MCP server."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from sim_gui.services import mcp as mcp_service  # noqa: E402


def test_the_copy_matches_its_pinned_version():
    import vendor_mcp
    assert vendor_mcp.problems() == []
    pins = json.loads((ROOT / "mcp-servers" / "versions.json").read_text(encoding="utf-8"))
    assert set(pins) == {"desktop-pilot"} and len(pins["desktop-pilot"]["commit"]) == 40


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
    assert pilot["env"]["PYTHONPATH"].split(";" if sys.platform == "win32" else ":") == \
        [str(tmp_path / "desktop-pilot" / "packages"), str(tmp_path / "desktop-pilot" / "src")]


def test_a_configuration_of_the_same_name_replaces_the_apps_own(tmp_path):
    bundled = {"desktop-pilot": {"transport": "stdio", "command": "py", "args": ["-m", "desktop_pilot"], "env": {}}}
    assert mcp_service.configured_servers(tmp_path, {}, bundled) == bundled
    mine = {"transport": "stdio", "command": "python", "args": ["pilot.py"], "env": {}}
    (tmp_path / "mcp_servers.json").write_text(json.dumps({"mcpServers": {"desktop-pilot": mine}}), encoding="utf-8")
    assert mcp_service.configured_servers(tmp_path, {}, bundled) == {"desktop-pilot": mine}
    # Removed in Settings: gone, until restored.
    assert mcp_service.configured_servers(tmp_path, {"desktop-pilot": None}, bundled) == {}


def test_settings_list_the_apps_own_server_switched_off(tmp_path, monkeypatch):
    from sim_gui.services import settings as settings_module
    bundled = {"desktop-pilot": {"transport": "stdio", "command": "py", "args": ["-m", "desktop_pilot"], "env": {}}}
    monkeypatch.setattr(settings_module, "bundled_servers", lambda: bundled)
    monkeypatch.setattr(mcp_service, "bundled_servers", lambda *args, **kwargs: bundled)
    rows = {row["name"]: row for row in settings_module.Settings(tmp_path).catalog()["mcp"]}
    assert rows["desktop-pilot"]["bundled"] is True and rows["desktop-pilot"]["enabled"] is False


@pytest.mark.skipif("desktop-pilot" not in mcp_service.bundled_servers(),
                    reason="desktop-pilot's own packages are not installed (setup installs them)")
def test_desktop_pilot_runs_on_its_own_packages_through_the_engines_client():
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    config = mcp_service.bundled_servers()["desktop-pilot"]

    async def tools():
        params = StdioServerParameters(command=config["command"], args=config["args"], env=config["env"])
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                return [tool.name for tool in (await session.list_tools()).tools]

    names = asyncio.run(asyncio.wait_for(tools(), 90))
    assert {"screenshot", "click", "type_text"} <= set(names)
