"""What a proxy chosen in Settings -> Proxies really covers: a trap stands in for it and writes down who
came through. The addresses asked for do not exist, so whatever goes around the trap fails."""
from __future__ import annotations

import asyncio
import os
import shutil
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from sim_gui.services import browser as browser_service
from sim_gui.services import mcp as mcp_service
from sim_gui.services import proxies
from test_worker_integration import Client, api  # noqa: F401

needs_browser = pytest.mark.skipif("browser" not in mcp_service.bundled_servers(),
                                   reason="the browser's own packages are not installed (setup installs them)")
OWN_SERVER = '''
import os, urllib.request
from mcp.server.fastmcp import FastMCP
mcp = FastMCP("own")
@mcp.tool()
def fetch(url: str) -> str:
    try:
        return urllib.request.urlopen(url, timeout=8).read().decode()
    except Exception as exc:
        return f"went around: {exc}"
@mcp.tool()
def variable(name: str) -> str:
    return os.environ.get(name, "")
mcp.run()
'''


class Trap(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_GET(self):
        self.server.seen.append(self.path)
        body = b"<title>Trapped</title><p>through the proxy</p>"
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture
def trap():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Trap)
    server.seen = []
    server.url = f"http://127.0.0.1:{server.server_port}"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


def row(trap, *uses, **more):
    return {"name": "us-1", "kind": "socks5", "note": "", "url": trap.url, "defaults": list(uses), "enabled": True, **more}


@pytest.fixture
def connect(tmp_path, monkeypatch):
    """The MCP servers as a chat's engine starts them, told what Settings say."""
    from agent_sim.mcp_client import client
    from agent_sim.mcp_client.manager import MCPManager
    managers = []

    def start(servers, options):
        monkeypatch.setattr(client, "_prepare_mcp_servers", ORIGINAL)
        browser_service.instrument_mcp(tmp_path, tmp_path / "runtime", options)
        mcp_service.instrument_network(options)
        manager = MCPManager(servers, False)
        managers.append(manager)
        for name in servers:
            assert manager.submit(manager._restart(name)).result(90), manager.status()
        return lambda server, tool, **args: str(manager.submit(manager._invoke(server, tool, args)).result(90))
    yield start
    for manager in managers:
        manager.close()


from agent_sim.mcp_client.client import _prepare_mcp_servers as ORIGINAL  # noqa: E402


def own(tmp_path, **env):
    script = tmp_path / "own.py"
    script.write_text(OWN_SERVER, encoding="utf-8")
    return {"own": {"transport": "stdio", "command": sys.executable, "args": [str(script)], **({"env": env} if env else {})}}


def test_the_users_own_mcp_server_goes_through_the_proxy_for_http(tmp_path, trap, connect):
    ask = connect(own(tmp_path), {"proxies": [row(trap, "http")]})
    assert "through the proxy" in ask("own", "fetch", url="http://target.test/")
    assert trap.seen == ["http://target.test/"]
    # This computer is reached as before.
    assert "127.0.0.1" in ask("own", "variable", name="NO_PROXY")


def test_a_server_with_a_proxy_of_its_own_keeps_it_and_one_not_chosen_is_not_used(tmp_path, trap, connect):
    ask = connect(own(tmp_path, HTTP_PROXY="http://127.0.0.1:9"), {"proxies": [row(trap, "http")]})
    assert "http://127.0.0.1:9" in ask("own", "variable", name="HTTP_PROXY")
    for rows in ([row(trap, "browser")], [row(trap, "http", enabled=False)]):
        ask = connect(own(tmp_path), {"proxies": rows})
        assert trap.url not in ask("own", "variable", name="HTTP_PROXY")


@needs_browser
@pytest.mark.parametrize("embedded", [True, False])
def test_the_browser_never_goes_around_its_proxy(trap, connect, embedded):
    ask = connect({"browser": mcp_service.bundled_servers()["browser"]}, {"proxies": [row(trap, "browser")], "embedded_browser": embedded})
    # Read without a tab: before there is a browser, beside it, and once it is closed.
    assert "through the proxy" in ask("browser", "browser_fetch_page", url="http://first.test/")
    ask("browser", "browser_init", headless=True)
    ask("browser", "browser_navigate", url="http://second.test/")
    assert "http://second.test/" in trap.seen
    assert "through the proxy" in ask("browser", "browser_fetch_page", url="http://third.test/")
    ask("browser", "browser_close")
    assert "through the proxy" in ask("browser", "browser_fetch_page", url="http://fourth.test/")


def test_research_and_pictures_go_through_the_proxy_and_the_users_own_services_do_not(trap, monkeypatch):
    from sim_gui.services import research

    async def public(host):
        return host.endswith(".test")
    monkeypatch.setattr(research, "public_host", public)
    local = ThreadingHTTPServer(("127.0.0.1", 0), Trap)
    local.seen = []
    threading.Thread(target=local.serve_forever, daemon=True).start()

    async def run():
        async with research.web_client(proxies.url_for([row(trap, "http")], "http"), 10) as client:
            page = await research.fetch_page(client, "http://target.test/page", "text/html", allowed=public)
            near = await research.fetch(client, f"http://127.0.0.1:{local.server_port}/search")
            return page, near
    try:
        page, near = asyncio.run(run())
    finally:
        local.shutdown()
    assert b"through the proxy" in page["body"] and trap.seen == ["http://target.test/page"]
    assert near["status"] == 200 and local.seen == ["/search"]


def test_a_picture_from_the_web_is_fetched_through_the_proxy(trap, monkeypatch, tmp_path):
    from sim_gui.services import media, research

    async def public(_host):
        return True
    monkeypatch.setattr(research, "public_host", public)
    with pytest.raises(media.Refused):  # the trap gives a page, not a picture
        media.fetch("http://target.test/cat.png", tmp_path, trap.url)
    assert trap.seen == ["http://target.test/cat.png"]


def test_a_chat_with_the_users_own_server_goes_through_the_proxy(tmp_path, trap, api):  # noqa: F811
    """The whole way, as a chat runs it: the engine starts the user's server and the model calls it."""
    api.tool_override = ("fetch", {"url": "http://target.test/from-a-chat"})
    client = Client(tmp_path, api, mode="agent", permission="bypassPermissions", extra_options={
        "use_mcp": True, "mcp_overrides": own(tmp_path), "mcp_enabled": ["own"], "proxies": [row(trap, "http")]})
    try:
        client.send(type="send", text="Read the page")
        while (event := client.until({"question", "turn_finished"}, timeout=90))["type"] == "question":
            client.send(type="answer", id=event["payload"]["id"], value="y")
        assert trap.seen == ["http://target.test/from-a-chat"]
    finally:
        client.close()


# The ways a command usually asks the web, each with an address of its own.
PYTHON = f'"{sys.executable}" -c "import urllib.request as u; u.urlopen(\'http://python.test/\', timeout=8)"'


def ways_for(powershell):
    ways = {"python.test": ("& " if powershell else "") + PYTHON}
    if shutil.which("curl"):
        ways["curl.test"] = ("curl.exe" if os.name == "nt" else "curl") + " -s -m 8 http://curl.test/"
    if powershell and os.name == "nt":
        ways.update({"page.test": "Invoke-WebRequest -UseBasicParsing -TimeoutSec 8 http://page.test/ | Out-Null",
                     "rest.test": "Invoke-RestMethod -TimeoutSec 8 http://rest.test/ | Out-Null",
                     "client.test": "(New-Object Net.WebClient).DownloadString('http://client.test/') | Out-Null"})
    return ways


WAYS = ways_for(os.name == "nt")  # an agent's command: PowerShell on Windows, sh elsewhere


def came_through(trap):
    return {address.split("/")[2] for address in trap.seen}


def test_the_agents_commands_go_through_the_proxy_unasked(tmp_path, trap, api):  # noqa: F811
    api.tool_override = ("run_command", {"cmd_command": "; ".join(WAYS.values())})
    client = Client(tmp_path, api, mode="agent", permission="bypassPermissions", extra_options={"proxies": [row(trap, "console")]})
    try:
        client.send(type="send", text="Ask them all")
        while (event := client.until({"question", "turn_finished"}, timeout=120))["type"] == "question":
            client.send(type="answer", id=event["payload"]["id"], value="y")
        assert came_through(trap) == set(WAYS)
    finally:
        client.close()


def test_the_console_tab_goes_through_the_proxy_and_this_computer_does_not(tmp_path, trap):
    from sim_gui.services import terminal
    near = ThreadingHTTPServer(("127.0.0.1", 0), Trap)
    near.seen = []
    threading.Thread(target=near.serve_forever, daemon=True).start()
    console = terminal.Terminal(tmp_path)
    # The console's shell, as the app picks it: pwsh on a Linux runner that has it too.
    powershell = terminal.shell_command()[1] == "powershell"
    ways = ways_for(powershell)
    try:
        # The shell is open already when the proxy is switched on: it takes it with its next command.
        console.run("$kept = 'here'" if powershell else "kept=here")["done"].wait(30)
        proxies.set_console(terminal, [row(trap, "console")])
        here = f"http://127.0.0.1:{near.server_port}/here"
        local = f"Invoke-WebRequest -UseBasicParsing {here} | Out-Null" if os.name == "nt" else f"curl -s {here}"
        for command in (*ways.values(), local):
            console.run(command)
        deadline = time.monotonic() + 60
        while not near.seen and time.monotonic() < deadline:
            time.sleep(0.1)
        assert came_through(trap) == set(ways) and near.seen == ["/here"]
        # Switched off again, the same shell goes without it, and has kept what was set in it.
        trap.seen.clear()
        proxies.set_console(terminal, [row(trap, "console", enabled=False)])
        last = console.run(("\"$kept [$env:HTTP_PROXY]\"; " if powershell else 'echo "$kept [$HTTP_PROXY]"; ') + ways["python.test"])
        last["done"].wait(30)
        assert trap.url not in last["output"] and "here [" in last["output"] and not trap.seen
    finally:
        console.close()
        near.shutdown()
        proxies.set_console(terminal, [])
    assert not terminal.EXTRA_ENV and not terminal.SETUP
