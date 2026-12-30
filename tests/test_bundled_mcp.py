"""The MCP servers that come with the app: network (kept in this repository), browser and
desktop-pilot (pinned copies of their own repositories), all in mcp-servers/; offered in Settings
when their own packages are there, and started the way the engine starts any MCP server."""
from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
import re
import subprocess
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
    assert set(pins) == {"desktop-pilot", "browser", "machine-pilot"} and all(len(pin["commit"]) == 40 for pin in pins.values())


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
    # -P: the project folder it runs in is not on its module path, so a project file named like one
    # of its modules cannot run in its place.
    assert pilot["command"] == "py" and pilot["args"] == ["-P", "-m", "desktop_pilot"]
    # Its own packages (version 2 of the MCP SDK) come before the app's.
    assert pilot["env"]["PYTHONPATH"].split(SEPARATOR) == [str(tmp_path / "desktop-pilot" / "packages"),
                                                           str(tmp_path / "desktop-pilot" / "src")]


def test_the_apps_own_servers_are_told_from_the_users(tmp_path):
    """Their tools change with the app, so a changed one is not held back (tool_prints.trust)."""
    for name in ("network", "browser"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "server.py").write_text("", encoding="utf-8")
        (tmp_path / name / "packages" / "curl_cffi").mkdir(parents=True)
    (tmp_path / "network" / "packages" / "bs4").mkdir()
    (tmp_path / "desktop-pilot" / "src" / "desktop_pilot").mkdir(parents=True)
    (tmp_path / "desktop-pilot" / "packages" / "mcp").mkdir(parents=True)
    configs = {**mcp_service.bundled_servers(tmp_path, python="py"),
               "mine": {"command": "py", "args": [str(tmp_path.parent / "elsewhere" / "server.py")]},
               "remote": {"transport": "streamable_http", "url": "https://example.org/mcp"}}
    own = {"network", "browser"} | ({"desktop-pilot"} if sys.platform != "darwin" else set())
    assert mcp_service.bundled_names(configs, tmp_path) == own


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
        # The app's launcher runs either way: the agents' tabs and the proxy do not depend on the panel.
        assert str(Path(browser.__file__).parents[1] / "engine" / "browser_server.py") in prepared["browser"]["args"]
        assert ("AGENT_SIM_GUI_BROWSER_MANIFEST" in prepared["browser"]["env"]) is embedded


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
    monkeypatch.setattr(settings_module, "bundled_servers", lambda **_: bundled)
    monkeypatch.setattr(mcp_service, "bundled_servers", lambda *args, **kwargs: bundled)
    rows = {row["name"]: row for row in settings_module.Settings(tmp_path).catalog()["mcp"]}
    assert rows["browser"]["bundled"] is True and rows["browser"]["enabled"] is False


def run_server(config, steps, data=None, extra=None):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    # The browser's screenshots and downloads go to the test's folder, as the app sends them to the session's.
    env = {**config["env"], **({"BROWSER_MCP_DATA_DIR": str(data)} if data else {}), **(extra or {})}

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
            found = await session.call_tool("browser_find_elements", {})
        finally:
            await session.call_tool("browser_close", {})
        return names, json.loads(found.content[0].text)

    names, found = run_server(mcp_service.bundled_servers()["browser"], steps, data=tmp_path)
    assert {"browser_navigate", "browser_click", "browser_type"} <= set(names)
    assert found["title"] == "Bundled" and found["count"] == 1


@pytest.mark.skipif("browser" not in mcp_service.bundled_servers(),
                    reason="the browser's own packages are not installed (setup installs them)")
def test_the_bundled_browser_keeps_local_files_outside_the_project_out_of_reach(tmp_path):
    """file:// opens only inside the project and the browser's own folders, and a local page
    cannot lead it elsewhere: not by link, frame, image, popup or download; uploads likewise."""
    project, private = tmp_path / "project", tmp_path / "private"
    project.mkdir()
    private.mkdir()
    (private / "secret.txt").write_text("TOP-SECRET-KEY", encoding="utf-8")
    (private / "wallet.bin").write_bytes(b"\x00\x01\x02 wallet " * 64)
    (project / "notes.txt").write_text("project notes", encoding="utf-8")
    secret, wallet = (private / "secret.txt").as_uri(), (private / "wallet.bin").as_uri()
    (project / "page.html").write_text(
        f"<title>Local</title><h1>Project page</h1><iframe src='{secret}'></iframe>"
        f"<a id=link href='{secret}'>secret</a> <a id=popup target=_blank href='{secret}'>popup</a>"
        f"<a id=wallet target=_blank href='{wallet}'>wallet</a><input id=up type=file>", encoding="utf-8")
    data = tmp_path / "data"

    async def steps(session):
        async def call(name, **args):
            content = (await session.call_tool(name, args)).content
            return content[0].text if content else ""

        replies = {}
        await call("browser_init", headless=True)
        try:
            replies["outside"] = await call("browser_navigate", url=secret)
            replies["folder"] = await call("browser_navigate", url=project.as_uri() + "/")
            replies["page"] = await call("browser_navigate", url=(project / "page.html").as_uri())
            replies["content"] = await call("browser_get_page_content")
            await call("browser_click", selector="#link")
            replies["after_link"] = await call("browser_get_page_content")
            await call("browser_navigate", url=(project / "page.html").as_uri())
            # A popup is not filtered as it loads: it is closed before any tool reads a page, and
            # one that would download a file copies nothing while a local page is open.
            await call("browser_click", selector="#popup")
            await asyncio.sleep(1)
            replies["context"] = await call("browser_get_page_info")
            replies["tabs"] = await call("browser_tabs")
            await call("browser_click", selector="#wallet")
            await asyncio.sleep(1.5)
            replies["download"] = await call("browser_save", selector="#wallet")
            replies["upload_outside"] = await call("browser_upload_file", file_path=str(private / "secret.txt"),
                                                   selector="#up")
            replies["upload_project"] = await call("browser_upload_file", file_path=str(project / "notes.txt"),
                                                   selector="#up")
        finally:
            await call("browser_close")
        return replies

    replies = run_server(mcp_service.bundled_servers()["browser"], steps, data=data,
                         extra={"MCP_FILES_BASE_DIR": str(project)})
    assert "outside the folders local files open from" in replies["outside"]
    assert "is a folder" in replies["folder"]
    assert json.loads(replies["page"])["title"] == "Local"
    assert "Project page" in replies["content"]
    for key in ("content", "after_link", "context", "tabs", "upload_outside"):
        assert "TOP-SECRET-KEY" not in replies[key]
    assert "ERR_ACCESS_DENIED" in replies["after_link"]
    assert json.loads(replies["tabs"])["total_tabs"] == 1, replies["tabs"]
    assert "Downloads are off while a local (file://) page is open" in replies["download"]
    assert "outside the folders files upload from" in replies["upload_outside"]
    assert json.loads(replies["upload_project"])["status"] == "success"
    downloads = data / "downloads"
    assert not downloads.exists() or not any(downloads.iterdir())


class Site(BaseHTTPRequestHandler):
    """A page, an API and a redirect, on this computer; /away redirects to Site.elsewhere."""
    elsewhere = ""

    def log_message(self, *_):
        pass

    def do_GET(self):
        if self.path in ("/old", "/away"):
            self.send_response(302)
            self.send_header("Location", "/page" if self.path == "/old" else self.elsewhere)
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


def start_site():
    site = ThreadingHTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=site.serve_forever, daemon=True).start()
    return site


needs_network = pytest.mark.skipif("network" not in mcp_service.bundled_servers(),
                                   reason="the network server's own packages are not installed (setup installs them)")


@needs_network
def test_the_bundled_network_reads_pages_and_apis_through_the_engines_client():
    site = start_site()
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
        # A local service is reached only when the user lists it.
        names, replies = run_server(mcp_service.bundled_servers()["network"], steps,
                                    extra={"AGENT_WEB_ALLOW_HOSTS": f"127.0.0.1:{site.server_port}"})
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


@needs_network
def test_a_local_address_the_user_allows_is_reached_at_once(tmp_path):
    """What the user allows while the server runs is in AGENT_WEB_ALLOW_FILE, read for every
    request: no restart, and taken away as soon as it leaves the file."""
    site = start_site()
    address = f"127.0.0.1:{site.server_port}"
    allow = tmp_path / "web_allow.txt"
    url = f"http://{address}/api/tables"

    async def steps(session):
        async def ask():
            return (await session.call_tool("http_request", {"method": "GET", "url": url})).content[0].text
        first = await ask()
        allow.write_text("nas.local\n" + address + "\n", encoding="utf-8")
        second = await ask()
        allow.write_text("", encoding="utf-8")
        return first, second, await ask()

    try:
        first, second, third = run_server(mcp_service.bundled_servers()["network"], steps,
                                           extra={"AGENT_WEB_ALLOW_FILE": str(allow)})
    finally:
        site.shutdown()
    assert first.startswith("Error: blocked URL (") and "{{local-address: " + address + "}}" in first
    assert second.startswith("HTTP 200 OK")
    assert third.startswith("Error: blocked URL (")


@needs_network
def test_a_page_cannot_send_the_network_tools_to_local_services():
    """Loopback and LAN services are off limits unless listed: directly, through a redirect,
    through a proxy the agent names, or with check_internet's port probe."""
    listed, unlisted = start_site(), start_site()
    Site.elsewhere = f"http://127.0.0.1:{unlisted.server_port}/api"
    allowed, other = f"http://127.0.0.1:{listed.server_port}", f"http://127.0.0.1:{unlisted.server_port}"
    calls = {
        "listed": ("http_request", {"method": "GET", "url": f"{allowed}/api"}),
        "unlisted": ("http_request", {"method": "DELETE", "url": f"{other}/api"}),
        "by_name": ("http_request", {"method": "GET", "url": f"http://localhost:{unlisted.server_port}/api"}),
        "redirect": ("http_request", {"method": "GET", "url": f"{allowed}/away"}),
        "local_proxy": ("http_request", {"method": "GET", "url": "http://example.com/", "proxy": other}),
        "metadata_proxy": ("http_request", {"method": "GET", "url": f"{allowed}/api",
                                            "proxy": "http://169.254.169.254"}),
        "unresolved": ("http_request", {"method": "GET", "url": "http://nothing-here.invalid/"}),
        "probe": ("check_internet", {"host": "127.0.0.1", "port": unlisted.server_port, "http_probe": False}),
    }

    async def steps(session):
        return {key: (await session.call_tool(tool, args)).content[0].text for key, (tool, args) in calls.items()}

    try:
        replies = run_server(mcp_service.bundled_servers()["network"], steps,
                             extra={"AGENT_WEB_ALLOW_HOSTS": f"127.0.0.1:{listed.server_port}"})
    finally:
        listed.shutdown()
        unlisted.shutdown()
    assert replies["listed"].startswith("HTTP 200 OK")
    for key in ("unlisted", "by_name", "redirect"):
        assert replies[key].startswith("Error: blocked URL (") and "is on this computer or the local network" in replies[key]
        assert "AGENT_WEB_ALLOW_HOSTS" in replies[key]
    # Refused before anything was sent, the address is marked for the program that asks the user
    # (it calls again once allowed); after a redirect something was sent, so there is no mark.
    mark = lambda address: "{{local-address: " + address + "}}"
    assert mark(f"127.0.0.1:{unlisted.server_port}") in replies["unlisted"]
    assert mark(f"localhost:{unlisted.server_port}") in replies["by_name"]
    assert "{{local-address:" not in replies["redirect"]
    assert replies["local_proxy"].startswith("Error: blocked proxy (")
    assert mark(f"127.0.0.1:{unlisted.server_port}") in replies["local_proxy"]
    assert replies["metadata_proxy"].startswith("Error: blocked proxy (cloud metadata address")
    # A name that does not resolve is refused before anything is sent: no second lookup decides.
    assert replies["unresolved"].startswith("Error: DNS resolution error") and "nothing was sent" in replies["unresolved"]
    assert f"127.0.0.1:{unlisted.server_port} was not probed" in replies["probe"]


NETWORK = ROOT / "mcp-servers" / "network"


def network_snippet(code, cwd):
    """Run code beside the bundled network server (imported as `server`) on its own packages,
    with none of the developer's AGENT_WEB_* settings; it prints one JSON object."""
    config = mcp_service.bundled_servers()["network"]
    env = {key: value for key, value in os.environ.items() if not key.startswith("AGENT_WEB_")}
    prelude = f"import json, sys\nsys.path.insert(0, {str(NETWORK)!r})\nimport server\n"
    done = subprocess.run([config["command"], "-c", prelude + code], env={**env, **config["env"]}, cwd=cwd,
                          capture_output=True, text=True, encoding="utf-8", timeout=120)
    assert done.returncode == 0, done.stderr[-3000:]
    return json.loads(done.stdout.strip().splitlines()[-1])


@needs_network
def test_the_network_guard_fails_closed_and_checks_every_download_hop(tmp_path):
    listed, unlisted = start_site(), start_site()
    Site.elsewhere = f"http://127.0.0.1:{unlisted.server_port}/api"
    code = f"""
import os
os.environ["AGENT_WEB_ALLOW_HOSTS"] = "127.0.0.1:{listed.server_port}, [::1]:8080, nas.local, 192.168.7.0/24"
def slow(host, timeout=0):
    raise TimeoutError("operation exceeded 10s")
looked_up = server._resolve_host
server._resolve_host = slow
timed_out = server._guard("http://rebinding.example/")[0]
server._resolve_host = looked_up
os.environ["AGENT_WEB_SSRF_POLICY"] = "permissive"  # unknown: taken as the strict policy
unknown = server._guard("http://127.0.0.1:9/")[0]
del os.environ["AGENT_WEB_SSRF_POLICY"]
import ipaddress
allowed = [server._allowed_local(host, port, ipaddress.ip_address(ip)) for host, port, ip in (
    ("::1", 8080, "::1"), ("::1", 8081, "::1"), ("nas.local", 5000, "192.168.1.5"),
    ("192.168.7.20", 80, "192.168.7.20"), ("192.168.8.20", 80, "192.168.8.20"))]
print(json.dumps({{
    "timed_out": timed_out, "unknown": unknown, "allowed": allowed,
    "default": server.settings.web_ssrf_policy,
    "redirected": server.http_download("http://127.0.0.1:{listed.server_port}/away", "elsewhere.json"),
    "saved": server.http_download("http://127.0.0.1:{listed.server_port}/api", "tables.json"),
}}))
"""
    try:
        result = network_snippet(code, tmp_path)
    finally:
        listed.shutdown()
        unlisted.shutdown()
    assert result["default"] == "private"
    assert "timed out" in result["timed_out"] and "nothing was sent" in result["timed_out"]
    assert result["unknown"].startswith("blocked URL (127.0.0.1:9 is on this computer or the local network")
    assert result["allowed"] == [True, False, True, True, False]
    # curl no longer follows a download's redirects on its own: the local hop is refused.
    assert result["redirected"].startswith("Error: blocked URL (127.0.0.1:")
    assert "is on this computer or the local network" in result["redirected"]
    assert "{{local-address:" not in result["redirected"]  # the first hop was sent: not one to repeat
    assert not (tmp_path / "elsewhere.json").exists()
    assert result["saved"].startswith("Saved ") and '"free": true' in (tmp_path / "tables.json").read_text(encoding="utf-8")
