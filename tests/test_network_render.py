"""http_request(render=True) of the app's network server (Settings -> Experimental): a page loaded in a
hidden Chrome that runs its scripts, where every connection the page makes passes the same guard as
the agent's own request; or the user's own server with Firecrawl's API instead of that Chrome."""
from __future__ import annotations

import json
import os
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from sim_gui.services import mcp as mcp_service
from test_bundled_mcp import NETWORK, needs_network, network_snippet, run_server

PACKAGES = NETWORK / "packages"


def chrome_found():
    """leanpage in the network server's packages, and a Chrome, Edge or Chromium it can start."""
    if "network" not in mcp_service.bundled_servers() or not (PACKAGES / "leanpage").is_dir():
        return False
    config = mcp_service.bundled_servers()["network"]
    found = subprocess.run([config["command"], "-c", "from leanpage.chromium import find_browser; find_browser()"],
                           env={**os.environ, **config["env"]}, capture_output=True, timeout=60)
    return found.returncode == 0


needs_chrome = pytest.mark.skipif(not chrome_found(), reason="leanpage (the network server's packages) or a Chrome is missing")


class Place(BaseHTTPRequestHandler):
    """A site on this computer that notes every request: pages that reach elsewhere, a redirect,
    a cookie to set and one to show, and a long page."""
    elsewhere = ""
    hits: list = []

    def log_message(self, *_):
        pass

    def reply(self, body, kind="text/html; charset=utf-8", status=200, extra=()):
        data = body.encode("utf-8")
        self.send_response(status)
        for name, value in [("Content-Type", kind), ("Content-Length", str(len(data))), *extra]:
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        Place.hits.append((self.server.server_port, self.path, self.headers.get("Host", "")))
        if self.path == "/away":
            self.reply("", status=302, extra=[("Location", Place.elsewhere)])
        elif self.path == "/set":
            self.reply("<title>Set</title><p>cookie set</p>", extra=[("Set-Cookie", "flavor=mint; Path=/")])
        elif self.path == "/cookie":
            self.reply(f"<title>Cookie</title><p>cookie: [{self.headers.get('Cookie', '')}]</p>")
        elif self.path == "/long":
            self.reply("<title>Long</title><main>" + "".join(f"<p>Paragraph {i} of a long page.</p>" for i in range(400)) + "</main>")
        elif self.path == "/page":
            # What the checks look for is asked by scripts the page waits for. The frame may ask or not:
            # the page is read, and closed, once its own text is ready.
            reach = Place.elsewhere
            self.reply("<html><head><title>Rendered</title></head><body><main><div id=out>static text</div>"
                       "<script>document.getElementById('out').textContent = 'built by script';</script>"
                       f"<script src='{reach}/steal.js'></script>"
                       "<script src='http://169.254.169.254/latest/meta-data/x.js'></script>"
                       "<script src='http://192.168.77.1/admin.js'></script>"
                       "<iframe src='http://192.168.77.1/admin'></iframe>"
                       f"<script>fetch('{reach}/fetch').catch(() => 0)</script></main></body></html>")
        else:
            self.reply('{"tables": ["T3", "T7"], "free": true}', kind="application/json")


def place():
    site = ThreadingHTTPServer(("127.0.0.1", 0), Place)
    threading.Thread(target=site.serve_forever, daemon=True).start()
    return site


def hits_on(site):
    return [hit for hit in Place.hits if hit[0] == site.server_port]


@needs_network
def test_render_is_in_the_tool_only_while_it_is_switched_on():
    """Off as it comes: the tool's schema and description are those of before (they open every
    prompt, and a model server's cache starts from them); on, one parameter is added."""
    async def steps(session):
        tool = next(tool for tool in (await session.list_tools()).tools if tool.name == "http_request")
        return tool.inputSchema, tool.description

    config = mcp_service.bundled_servers()["network"]
    off_schema, off_text = run_server(config, steps)
    on_schema, on_text = run_server(config, steps, extra={"AGENT_WEB_RENDER": "1"})
    assert "render" not in off_schema["properties"] and "render" not in off_text.lower()
    assert on_schema["properties"]["render"] == {"default": False, "title": "Render", "type": "boolean"}
    assert "Call without it first; use it only when the page came back empty or asks for" in on_text
    assert {key: value for key, value in on_schema["properties"].items() if key != "render"} == off_schema["properties"]
    assert on_schema["title"] == off_schema["title"] == "http_requestArguments"
    _schema, own_text = run_server(config, steps, extra={"AGENT_WEB_RENDER": "1", "AGENT_WEB_RENDER_URL": "http://127.0.0.1:3002"})
    assert "rendered by a server that runs its scripts" in own_text and "proxy and session_id do not apply" in own_text


@needs_network
def test_the_relay_checks_every_connection_and_goes_where_it_checked(tmp_path):
    """The SOCKS5 relay the hidden Chrome sends everything through: refused are this computer's and
    the local network's addresses the user did not allow and cloud metadata; a name is looked up
    by the guard alone, again for each connection, and the connection goes to that answer."""
    listed, unlisted = place(), place()
    Place.hits = []
    code = f"""
import os, socket
os.environ["AGENT_WEB_ALLOW_HOSTS"] = "127.0.0.1:{listed.server_port}"
answers = {{"named.test": [["127.0.0.1"]], "rebind.test": [["127.0.0.1"], ["169.254.169.254"]]}}
looked_up = server._resolve_host
def resolve(host, timeout=0):
    if host in answers:
        return answers[host].pop(0) if len(answers[host]) > 1 else answers[host][0]
    return looked_up(host, timeout)
server._resolve_host = resolve
relay = server._GuardRelay().start()
def ask(host, port):
    with socket.create_connection(("127.0.0.1", relay.port), 10) as sock:
        sock.sendall(b"\\x05\\x01\\x00")
        assert sock.recv(2) == b"\\x05\\x00"
        try:
            address = bytes([1]) + socket.inet_aton(host)
        except OSError:
            address = bytes([3, len(host)]) + host.encode()
        sock.sendall(b"\\x05\\x01\\x00" + address + port.to_bytes(2, "big"))
        reply = sock.recv(10)
        if reply[1] != 0:
            return reply[1], ""
        sock.sendall(f"GET /api HTTP/1.0\\r\\nHost: {{host}}:{{port}}\\r\\n\\r\\n".encode())
        data = b""
        while chunk := sock.recv(65536):
            data += chunk
        return 0, data.decode("utf-8", "replace")
results = {{
    "listed": ask("127.0.0.1", {listed.server_port}),
    "unlisted": ask("127.0.0.1", {unlisted.server_port}),
    "metadata": ask("169.254.169.254", 80),
    "lan": ask("192.168.77.1", 80),
    "named": ask("named.test", {listed.server_port}),
    "rebind_first": ask("rebind.test", {listed.server_port}),
    "rebind_again": ask("rebind.test", {listed.server_port}),
}}
results["blocked"] = relay.take_blocked()
relay.close()
print(json.dumps(results))
"""
    try:
        result = network_snippet(code, tmp_path)
    finally:
        listed.shutdown()
        unlisted.shutdown()
    assert result["listed"][0] == 0 and '"free": true' in result["listed"][1]
    assert [result[key][0] for key in ("unlisted", "metadata", "lan", "rebind_again")] == [2, 2, 2, 2]
    # .test names are unknown to the system's DNS: only the guard's answer could take them anywhere.
    assert result["named"][0] == 0 and '"free": true' in result["named"][1]
    assert result["rebind_first"][0] == 0  # the second answer is checked, not the first one kept
    assert not hits_on(unlisted)
    assert sorted(hit[2] for hit in hits_on(listed)) == sorted(
        f"{host}:{listed.server_port}" for host in ("127.0.0.1", "named.test", "rebind.test"))
    blocked = result["blocked"]
    assert len(blocked) == 4 and all(item.startswith("blocked request of the page (") for item in blocked)
    assert "{{local-address:" not in " ".join(blocked)  # nothing here is a call to repeat once allowed
    assert any("cloud metadata address 169.254.169.254" in item for item in blocked)
    assert any(f"127.0.0.1:{unlisted.server_port} is on this computer or the local network" in item for item in blocked)
    assert any("192.168.77.1:80 is on this computer or the local network" in item for item in blocked)


@needs_chrome
def test_a_rendered_page_reaches_only_what_the_agent_may(tmp_path):
    """The page's scripts run; what it asks of this computer, the local network or cloud metadata
    is not loaded, nor where a redirect or a second DNS answer would take it. Cookies stay with
    their session_id; long pages are cut and kept whole in a file; Chrome runs without the GPU and
    closes once idle."""
    listed, unlisted = place(), place()
    Place.hits = []
    Place.elsewhere = f"http://127.0.0.1:{unlisted.server_port}"
    base = f"http://127.0.0.1:{listed.server_port}"
    code = f"""
import os, time
os.environ.update(AGENT_WEB_RENDER="1", AGENT_WEB_RENDER_IDLE_S="5",
                  AGENT_WEB_ALLOW_HOSTS="127.0.0.1:{listed.server_port}")
answers = {{"named.test": [["127.0.0.1"]], "rebind.test": [["127.0.0.1"], ["169.254.169.254"]]}}
looked_up = server._resolve_host
def resolve(host, timeout=0):
    if host in answers:
        return answers[host].pop(0) if len(answers[host]) > 1 else answers[host][0]
    return looked_up(host, timeout)
server._resolve_host = resolve
get = lambda url, **more: server.http_request("GET", url, render=True, **more)
replies = {{
    "page": get("{base}/page"),
    "redirect": get("{base}/away"),
    "local": get("http://127.0.0.1:{unlisted.server_port}/page"),
    "named": get("http://named.test:{listed.server_port}/page"),
    "rebind": get("http://rebind.test:{listed.server_port}/page"),
    "set": get("{base}/set", session_id="jar"),
    "kept": get("{base}/cookie", session_id="jar"),
    "apart": get("{base}/cookie"),
    "cleared": server.http_session_clear("jar"),
    "after_clear": get("{base}/cookie", session_id="jar"),
    "long": get("{base}/long", max_chars=2000),
    "post": server.http_request("POST", "{base}/page", render=True),
}}
import leanpage
from leanpage import engine
replies["args"] = list(engine.options().args)
replies["running"] = [row["running"] for row in leanpage.stats()]
time.sleep(12)
replies["idle"] = [row["running"] for row in leanpage.stats()]
replies["keeper"] = server._render_keeper is None
replies["again"] = get("{base}/page")
print(json.dumps(replies))
"""
    try:
        replies = network_snippet(code, tmp_path)
    finally:
        listed.shutdown()
        unlisted.shutdown()
    page = replies["page"]
    assert page.startswith("HTTP 200 OK") and "Title: Rendered" in page and "built by script" in page
    assert "static text" not in page and "[rendered in a hidden Chrome: the page's scripts ran]" in page
    assert ("not loaded, the agent may not reach them: " in page and f"127.0.0.1:{unlisted.server_port} (this computer "
            "or the local network)" in page and "169.254.169.254:80 (cloud metadata)" in page
            and "192.168.77.1:80 (this computer or the local network)" in page)
    # A redirect the page makes to a local address: refused after something was sent, so not a
    # call to repeat once allowed (no mark); a local page itself: refused before Chrome, with it.
    assert replies["redirect"].startswith(f"Error: blocked request of the page (127.0.0.1:{unlisted.server_port} is on "
                                          "this computer or the local network")
    assert "{{local-address:" not in replies["redirect"]
    assert replies["local"].startswith("Error: blocked URL (") and \
        "{{local-address: 127.0.0.1:" + str(unlisted.server_port) + "}}" in replies["local"]
    assert not hits_on(unlisted)
    # Names reach Chrome's connections only through the guard: its answer, checked every time.
    assert replies["named"].startswith("HTTP 200 OK") and "built by script" in replies["named"]
    assert replies["rebind"].startswith("Error: blocked request of the page (cloud metadata address 169.254.169.254")
    hosts = [hit[2] for hit in hits_on(listed)]
    assert f"named.test:{listed.server_port}" in hosts and f"rebind.test:{listed.server_port}" not in hosts
    # Cookies: kept within a session_id, apart from other calls, gone with http_session_clear.
    assert "cookie: [flavor=mint]" in replies["kept"]
    assert "cookie: []" in replies["apart"] and "cookie: []" in replies["after_clear"]
    assert replies["cleared"] == "Cleared 1 session(s) for id 'jar'."
    long = replies["long"]
    assert "[OUTPUT TRUNCATED:" in long and "Paragraph 399 of a long page." in long
    saved = long.split("[Full rendered page: ", 1)[1].split("]", 1)[0]
    assert "Paragraph 200 of a long page." in open(saved, encoding="utf-8").read()
    assert replies["post"].startswith("Error: render=True loads a page with GET and no body")
    assert "--disable-gpu" in replies["args"] and replies["running"] == [True]
    # Idle: Chrome is closed, and the next page starts it again.
    assert replies["idle"] == [] and replies["keeper"] is True
    assert replies["again"].startswith("HTTP 200 OK")


class Proxy(BaseHTTPRequestHandler):
    """An HTTP proxy that takes CONNECT and notes where it was asked to go."""
    asked: list = []

    def log_message(self, *_):
        pass

    def do_CONNECT(self):
        import socket
        Proxy.asked.append(self.path)
        host, _, port = self.path.rpartition(":")
        upstream = socket.create_connection((host, int(port)), 10)
        self.send_response(200)
        self.end_headers()
        self.connection.settimeout(10)
        upstream.settimeout(10)

        def pump(source, target):
            try:
                while chunk := source.recv(65536):
                    target.sendall(chunk)
            except OSError:
                pass
            finally:
                for end in (source, target):
                    try:
                        end.shutdown(socket.SHUT_RDWR)
                    except OSError:
                        pass

        other = threading.Thread(target=pump, args=(upstream, self.connection), daemon=True)
        other.start()
        pump(self.connection, upstream)
        other.join(10)
        self.close_connection = True


@needs_chrome
def test_a_rendered_page_goes_through_the_proxy_of_the_call(tmp_path):
    """The proxy named in the call carries the page's connections (checked like the call's own
    proxy); what the guard refuses never reaches it."""
    listed, unlisted = place(), place()
    Place.hits, Proxy.asked = [], []
    Place.elsewhere = f"http://127.0.0.1:{unlisted.server_port}"
    proxy = ThreadingHTTPServer(("127.0.0.1", 0), Proxy)
    threading.Thread(target=proxy.serve_forever, daemon=True).start()
    code = f"""
import os
os.environ.update(AGENT_WEB_RENDER="1",
                  AGENT_WEB_ALLOW_HOSTS="127.0.0.1:{listed.server_port}, 127.0.0.1:{proxy.server_port}")
replies = {{
    "through": server.http_request("GET", "http://127.0.0.1:{listed.server_port}/page", render=True,
                                   proxy="http://127.0.0.1:{proxy.server_port}"),
    "refused_proxy": server.http_request("GET", "http://127.0.0.1:{listed.server_port}/page", render=True,
                                         proxy="http://169.254.169.254:3128"),
}}
print(json.dumps(replies))
"""
    try:
        replies = network_snippet(code, tmp_path)
    finally:
        for server in (listed, unlisted, proxy):
            server.shutdown()
    assert replies["through"].startswith("HTTP 200 OK") and "built by script" in replies["through"]
    assert f"127.0.0.1:{listed.server_port}" in Proxy.asked
    assert all(str(unlisted.server_port) not in asked and "169.254" not in asked for asked in Proxy.asked)
    assert not hits_on(unlisted)
    assert replies["refused_proxy"].startswith("Error: blocked proxy (cloud metadata address")


class Firecrawl(BaseHTTPRequestHandler):
    """The user's own rendering server, as Firecrawl's API answers: POST /v2/scrape."""
    asked: list = []
    final = ""

    def log_message(self, *_):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
        Firecrawl.asked.append({"path": self.path, "auth": self.headers.get("Authorization"), "body": body})
        meta = {"url": Firecrawl.final or body["url"], "sourceURL": body["url"], "statusCode": 200,
                "contentType": "text/html; charset=utf-8"}
        data = json.dumps({"success": True, "data": {"rawHtml": "<title>Elsewhere</title><main><p>Rendered by "
                                                     "your own server.</p></main>", "metadata": meta}}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


@needs_network
def test_the_users_own_rendering_server_takes_the_place_of_chrome(tmp_path):
    """With its address set the page goes to the user's server (Firecrawl's API) with its key; the
    page's address is checked here first, and a page that went somewhere the agent may not reach
    is not passed on."""
    Firecrawl.asked, Firecrawl.final = [], ""
    own = ThreadingHTTPServer(("127.0.0.1", 0), Firecrawl)
    threading.Thread(target=own.serve_forever, daemon=True).start()
    code = f"""
import os
os.environ.update(AGENT_WEB_RENDER="1", AGENT_WEB_RENDER_URL="http://127.0.0.1:{own.server_port}",
                  AGENT_WEB_RENDER_KEY="fc-secret-key")
answers = {{"news.example": ["93.184.215.14"]}}
looked_up = server._resolve_host
server._resolve_host = lambda host, timeout=0: answers.get(host) or looked_up(host, timeout)
get = lambda url: server.http_request("GET", url, render=True, headers={{"Accept-Language": "de"}}, timeout=20)
replies = {{"page": get("https://news.example/today"), "local": get("http://127.0.0.1:9/page"),
           "proxy": server.http_request("GET", "https://news.example/today", render=True, proxy="http://8.8.8.8:3128"),
           "jar": server.http_request("GET", "https://news.example/today", render=True, session_id="jar")}}
print(json.dumps(replies))
"""
    try:
        replies = network_snippet(code, tmp_path)
        Firecrawl.final = "http://169.254.169.254/latest/meta-data/"
        went = network_snippet(code, tmp_path)
    finally:
        own.shutdown()
    page = replies["page"]
    assert page.startswith("HTTP 200 OK") and "Title: Elsewhere" in page and "Rendered by your own server." in page
    assert f"rendered by http://127.0.0.1:{own.server_port}" in page and "fc-secret-key" not in page
    first = Firecrawl.asked[0]
    assert first["path"] == "/v2/scrape" and first["auth"] == "Bearer fc-secret-key"
    assert first["body"] == {"url": "https://news.example/today", "formats": ["rawHtml"], "timeout": 20000,
                             "headers": {"Accept-Language": "de"}}
    # A local address is refused here, before the server is asked (and may be allowed by the user).
    assert replies["local"].startswith("Error: blocked URL (") and "{{local-address: 127.0.0.1:9}}" in replies["local"]
    # What does not apply there is said, not dropped: a proxy is refused, a session_id noted.
    assert replies["proxy"].startswith("Error: render=True goes through the user's own rendering server")
    assert "[session_id does not apply to the rendering server: no cookies were kept]" in replies["jar"]
    assert len(Firecrawl.asked) == 4
    assert went["page"].startswith("Error: blocked URL (cloud metadata address 169.254.169.254")
    assert "Rendered by your own server." not in went["page"]


def test_only_the_apps_network_server_hears_about_rendering(tmp_path, monkeypatch):
    """What Settings -> Experimental says goes into the network server's own environment: never
    into the engine's (the agent's commands copy that), nor to any other server."""
    from agent_sim.mcp_client import client
    servers = {"network": {"command": "py", "args": [str(tmp_path / "network" / "server.py")], "env": {"PYTHONPATH": "p"}},
               "other": {"command": "py", "args": ["other.py"], "env": {}}}
    url = "http://192.168.1.20:3002"
    for options, expected in (
            ({}, {"AGENT_WEB_RENDER": "0"}),
            ({"web_render": False, "web_render_url": url}, {"AGENT_WEB_RENDER": "0"}),
            ({"web_render": True}, {"AGENT_WEB_RENDER": "1"}),  # the key goes only with its server
            ({"web_render": True, "web_render_url": url},
             {"AGENT_WEB_RENDER": "1", "AGENT_WEB_RENDER_URL": url, "AGENT_WEB_RENDER_KEY": "fc-key"})):
        monkeypatch.setattr(client, "_prepare_mcp_servers",
                            lambda given: {name: {**config, "env": dict(config["env"])} for name, config in given.items()})
        mcp_service.instrument_network(options, "fc-key", folder=tmp_path)
        prepared = client._prepare_mcp_servers(servers)
        assert prepared["network"]["env"] == {"PYTHONPATH": "p", **expected}
        assert prepared["other"]["env"] == {}


def test_rendering_is_off_as_it_comes_and_its_key_stays_a_secret(tmp_path, monkeypatch):
    from sim_gui.engine.process import AgentProcess
    from test_qt_bridge import bridge_with_chat
    sent = {}
    original = AgentProcess.__init__

    def init(self, *args, secrets=None, **kwargs):
        sent.update(secrets or {})
        original(self, *args, secrets=secrets, **kwargs)

    monkeypatch.setattr(AgentProcess, "__init__", init)
    monkeypatch.setattr(AgentProcess, "start", lambda self: None)
    app, bridge, session = bridge_with_chat(tmp_path)
    try:
        settings = bridge.settings
        assert settings.values["web_render"] is False and settings.values["web_render_url"] == ""
        for wrong in ("ftp://render.local", "render.local:3002", "http://user:pass@render.local:3002"):
            with pytest.raises(ValueError, match="Rendering pages: the server address"):
                settings.save({"web_render_url": wrong})
        with pytest.raises(ValueError, match="Rendering pages: the key"):
            settings.save({"web_render_key": "two words"})
        shown = settings.save({"web_render": True, "web_render_url": " http://192.168.1.20:3002 ", "web_render_key": "fc-key"})
        assert shown["web_render_url"] == "http://192.168.1.20:3002" and shown["has_web_render_key"] is True
        assert "fc-key" not in json.dumps(shown) and settings.web_render_key() == "fc-key"
        options = bridge.worker_options()
        assert options["web_render"] is True and "fc-key" not in json.dumps(options)
        changed = options["web_render_key_at"]
        assert changed > 0  # engines start again with a new key
        # The page sends its draft back on Save: when the key changed is the app's to say.
        settings.save({**shown, "web_render_key_at": 1})
        assert settings.values["web_render_key_at"] == changed
        bridge.send_message({"id": session["id"], "text": "Hello"})
        assert sent["render_key"] == "fc-key"
        settings.save({"clear_web_render_key": True})
        assert settings.web_render_key() == "" and settings.public()["has_web_render_key"] is False
    finally:
        bridge.close()


@needs_network
def test_a_table_inside_a_table_is_read_instead_of_failing(tmp_path):
    """html2text's table padding broke on nested tables (Wikipedia's articles have them): the
    whole request answered "Error: IndexError". Such a page is read without the padding."""
    code = """
html = "<title>Nested</title><table><tr><td><table><tr><td>inner cell</td></tr></table></td><td>outer cell</td></tr></table>"
print(json.dumps(server._extract_text(html, "https://example.org/")))
"""
    text = network_snippet(code, tmp_path)
    assert "Title: Nested" in text and "inner cell" in text and "outer cell" in text


@needs_chrome
def test_render_works_through_the_engines_client():
    """Started as the engine starts it (the MCP client's short environment), the server finds
    Chrome, renders and closes it with the session."""
    listed, unlisted = place(), place()
    Place.hits = []
    Place.elsewhere = f"http://127.0.0.1:{unlisted.server_port}"

    async def steps(session):
        result = await session.call_tool("http_request", {"method": "GET", "render": True,
                                                          "url": f"http://127.0.0.1:{listed.server_port}/page"})
        return result.content[0].text

    try:
        text = run_server(mcp_service.bundled_servers()["network"], steps,
                          extra={"AGENT_WEB_RENDER": "1", "AGENT_WEB_ALLOW_HOSTS": f"127.0.0.1:{listed.server_port}"})
    finally:
        listed.shutdown()
        unlisted.shutdown()
    assert text.startswith("HTTP 200 OK") and "built by script" in text, text
    assert f"127.0.0.1:{unlisted.server_port} (this computer or the local network)" in text
    assert not hits_on(unlisted)
