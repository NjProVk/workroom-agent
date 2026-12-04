"""The MCP servers that come with the app: network (kept in this repository), browser and
desktop-pilot (pinned copies of their own repositories), all in mcp-servers/; offered in Settings
when their own packages are there, and started the way the engine starts any MCP server."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
import re
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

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


def test_the_network_is_offered_only_with_its_own_packages(tmp_path):
    (tmp_path / "network").mkdir()
    (tmp_path / "network" / "server.py").write_text("", encoding="utf-8")
    (tmp_path / "network" / "packages" / "curl_cffi").mkdir(parents=True)
    assert mcp_service.bundled_servers(tmp_path, python="py") == {}
    (tmp_path / "network" / "packages" / "bs4").mkdir()
    network = mcp_service.bundled_servers(tmp_path, python="py")["network"]
    assert network["command"] == "py" and network["args"] == [str(tmp_path / "network" / "server.py")]
    assert network["env"] == {"PYTHONPATH": str(tmp_path / "network" / "packages"), "PYTHONNOUSERSITE": "1"}


def test_the_network_server_stands_on_its_own():
    # It runs on its own packages, never the engine's code, and speaks English like the rest.
    source = (ROOT / "mcp-servers" / "network" / "server.py").read_text(encoding="utf-8")
    assert "agent_sim" not in source and not re.search("[Ѐ-ӿ]", source)
    wanted = (ROOT / "mcp-servers" / "network" / "requirements.txt").read_text(encoding="utf-8")
    assert all(name in wanted for name in ("curl-cffi", "beautifulsoup4", "html2text", "mcp>=1"))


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


def test_the_browser_tab_takes_any_copy_of_the_browser_server(tmp_path):
    from sim_gui.services import browser
    assert browser.browser_source(str(browser.BUNDLED_SERVER)) == browser.BUNDLED_SERVER.resolve()
    # The user's own copy, whatever its folder is called: server.py beside its browser_mcp package.
    own = tmp_path / "any name" / "server.py"
    (own.parent / "browser_mcp").mkdir(parents=True)
    (own.parent / "browser_mcp" / "session.py").write_text("", encoding="utf-8")
    own.write_text("", encoding="utf-8")
    assert browser.browser_source(str(own)) == own.resolve()
    # Any other server.py, and anything that is not a server.py, is left as it is.
    other = tmp_path / "elsewhere" / "server.py"
    other.parent.mkdir()
    other.write_text("", encoding="utf-8")
    assert browser.browser_source(str(other)) is None
    assert browser.browser_source(str(own.parent / "browser_mcp" / "session.py")) is None


def test_the_browser_keeps_its_files_in_the_session_folder(tmp_path, monkeypatch):
    """Never in its own folder, which is read-only where the app is installed; the browser tab
    only adds the view relay."""
    from agent_sim.mcp_client import client
    from sim_gui.services import browser
    servers = {"browser": {"command": "py", "args": [str(browser.BUNDLED_SERVER)], "env": {"PYTHONPATH": "p"}},
               "other": {"command": "py", "args": ["other.py"], "env": {}}}
    runtime = tmp_path / "session"
    for embedded in (False, True):
        monkeypatch.setattr(client, "_prepare_mcp_servers",
                            lambda given: {name: {**config, "env": dict(config["env"])} for name, config in given.items()})
        browser.instrument_mcp(tmp_path, runtime, {"embedded_browser": embedded})
        prepared = client._prepare_mcp_servers(servers)
        assert prepared["browser"]["env"]["BROWSER_MCP_DATA_DIR"] == str(runtime / "browser-data")
        assert prepared["browser"]["env"]["PYTHONPATH"] == "p"
        assert prepared["other"] == servers["other"]
        relayed = str(Path(browser.__file__).parents[1] / "engine" / "browser_server.py") in prepared["browser"]["args"]
        assert relayed is embedded


def test_fingerprint_protection_is_on_unless_switched_off_in_settings(tmp_path, monkeypatch):
    from agent_sim.mcp_client import client
    from sim_gui.services import browser
    from sim_gui.services.settings import DEFAULTS
    assert DEFAULTS["browser_privacy"] is True
    servers = {"browser": {"command": "py", "args": [str(browser.BUNDLED_SERVER)], "env": {}}}
    for options, expected in (({}, "standard"), ({"browser_privacy": True}, "standard"), ({"browser_privacy": False}, "off")):
        monkeypatch.setattr(client, "_prepare_mcp_servers",
                            lambda given: {name: {**config, "env": dict(config["env"])} for name, config in given.items()})
        browser.instrument_mcp(tmp_path, tmp_path / "session", {"embedded_browser": False, **options})
        assert client._prepare_mcp_servers(servers)["browser"]["env"]["BROWSER_MCP_PRIVACY"] == expected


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


def run_server(config, steps, data=None):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    # The browser's screenshots and downloads go to the test's folder, as the app sends them to the session's.
    env = {**config["env"], **({"BROWSER_MCP_DATA_DIR": str(data)} if data else {})}

    async def run():
        params = StdioServerParameters(command=config["command"], args=config["args"], env=env)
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
def test_the_bundled_browser_opens_a_page_through_the_engines_client(tmp_path):
    async def steps(session):
        names = [tool.name for tool in (await session.list_tools()).tools]
        await session.call_tool("browser_init", {"headless": True})
        try:
            await session.call_tool("browser_navigate", {"url": "data:text/html,<title>Bundled</title><button>Go</button>"})
            found = await session.call_tool("browser_get_interactive_elements", {})
        finally:
            await session.call_tool("browser_close", {})
        return names, json.loads(found.content[0].text)

    names, found = run_server(mcp_service.bundled_servers()["browser"], steps, data=tmp_path)
    assert {"browser_navigate", "browser_click", "browser_type"} <= set(names)
    assert found["title"] == "Bundled" and found["count"] == 1


class Site(BaseHTTPRequestHandler):
    """A page, an API and a redirect, on this computer."""

    def log_message(self, *_):
        pass

    def do_GET(self):
        if self.path == "/old":
            self.send_response(302)
            self.send_header("Location", "/page")
            self.end_headers()
            return
        if self.path.startswith("/api"):
            body, kind = b'{"tables": ["T3", "T7"], "free": true}', "application/json"
        else:
            body = (b"<html><head><title>Harbor Cafe</title><script>var hidden = 1;</script></head>"
                    b"<body><nav>menu</nav><main><h1>Book a table</h1><p>Open from 9 to 23.</p></main></body></html>")
            kind = "text/html; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@pytest.mark.skipif("network" not in mcp_service.bundled_servers(),
                    reason="the network server's own packages are not installed (setup installs them)")
def test_the_bundled_network_reads_pages_and_apis_through_the_engines_client():
    site = ThreadingHTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=site.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{site.server_port}"

    async def steps(session):
        names = [tool.name for tool in (await session.list_tools()).tools]
        replies = {}
        for key, args in (("page", {"method": "GET", "url": f"{base}/old"}),
                          ("api", {"method": "GET", "url": f"{base}/api/tables"}),
                          ("metadata", {"method": "GET", "url": "http://169.254.169.254/latest/meta-data/"})):
            replies[key] = (await session.call_tool("http_request", args)).content[0].text
        return names, replies

    try:
        names, replies = run_server(mcp_service.bundled_servers()["network"], steps)
    finally:
        site.shutdown()
    assert {"http_request", "dns_lookup", "check_internet", "http_session_clear"} <= set(names)
    assert "http_download" not in names  # it writes to disk: only when turned on
    # A page arrives as clean text, after its redirect, without its scripts and menus.
    page = replies["page"]
    assert page.startswith("HTTP 200 OK") and "Redirects: 302 -> " in page and "Title: Harbor Cafe" in page
    assert "Book a table" in page and "Open from 9 to 23." in page and "hidden" not in page and "menu" not in page
    assert '"tables": [' in replies["api"] and '"free": true' in replies["api"]
    # Cloud metadata addresses are never fetched.
    assert replies["metadata"].startswith("Error: blocked URL")
