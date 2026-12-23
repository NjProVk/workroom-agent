"""The network server with a proxy chosen for HTTP tools (Settings -> Proxies), and the user's own
addresses: this computer and what the user allowed on the local network are asked straight, as a
browser does and as NO_PROXY is written; everything else goes through the proxy. A proxy elsewhere can
reach neither, and need not hear of them. Each step of a redirect is decided anew, or a page of the
user's own could lead the agent out past the proxy."""
from __future__ import annotations

import socket
import struct
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from test_bundled_mcp import needs_network, network_snippet

pytestmark = needs_network
FAR = "http://93.184.216.34"  # an address on the internet: only the proxy, a stand-in here, answers for it


class Place(BaseHTTPRequestHandler):
    """Both the user's own site and the proxy: each writes down what it was asked for."""

    def log_message(self, *_):
        pass

    def do_GET(self):
        self.server.seen.append(self.path)
        moved = {"/out": f"{FAR}/page", f"{FAR}/home": getattr(self.server, "home", "")}.get(self.path)
        body = b"" if moved else self.server.says
        self.send_response(302 if moved else 200)
        if moved:
            self.send_header("Location", moved)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture
def places():
    made = []

    def make(says):
        server = ThreadingHTTPServer(("127.0.0.1", 0), Place)
        server.seen, server.says, server.url = [], says, f"http://127.0.0.1:{server.server_port}"
        threading.Thread(target=server.serve_forever, daemon=True).start()
        made.append(server)
        return server
    site, proxy = make(b"the user's own site"), make(b"through the proxy")
    proxy.home = f"{site.url}/mine"
    yield site, proxy
    for server in made:
        server.shutdown()
        server.server_close()


def run(folder, site, calls, prepare="", **environment):
    """The calls' answers, from the server started with these settings and the user's site allowed."""
    environment = {"AGENT_WEB_ALLOW_HOSTS": f"127.0.0.1:{site.server_port},localhost:{site.server_port},192.168.77.0/24,nas.home", **environment}
    return network_snippet(f"""
import os
for name in list(os.environ):
    if name.lower().endswith("_proxy"):
        del os.environ[name]
os.environ.update({environment!r})
{prepare}
print(json.dumps([getattr(server, tool)(**arguments) for tool, arguments in {calls!r}]))
""", folder)


def get(url, **more):
    return "http_request", {"method": "GET", "url": url, **more}


@pytest.mark.parametrize("setting", ["AGENT_WEB_PROXY", "HTTP_PROXY"])
def test_this_computer_is_asked_straight_and_the_internet_through_the_proxy(places, tmp_path, setting):
    site, proxy = places
    near = f"http://localhost:{site.server_port}/by-name"
    mine, named, far = run(tmp_path, site, [get(f"{site.url}/mine"), get(near), get(f"{FAR}/page")], **{setting: proxy.url})
    assert "the user's own site" in mine and "the user's own site" in named and site.seen == ["/mine", "/by-name"]
    assert "through the proxy" in far and proxy.seen == [f"{FAR}/page"]
    assert "proxy taken from configuration" in far and "proxy taken from configuration" not in mine  # the answer says how it went


def test_each_step_of_a_redirect_finds_its_own_way(places, tmp_path):
    site, proxy = places
    out, home = run(tmp_path, site, [get(f"{site.url}/out"), get(f"{FAR}/home")], AGENT_WEB_PROXY=proxy.url)
    assert "through the proxy" in out and "the user's own site" in home
    assert proxy.seen == [f"{FAR}/page", f"{FAR}/home"] and site.seen == ["/out", "/mine"]


def test_a_download_goes_the_same_way(places, tmp_path):
    site, proxy = places
    calls = [("http_download", {"url": address, "dest_path": f"{name}.txt"}) for name, address in (("mine", f"{site.url}/mine"), ("far", f"{FAR}/page"),
                                                                                                   ("out", f"{site.url}/out"))]
    answers = run(tmp_path, site, calls, AGENT_WEB_PROXY=proxy.url)
    assert all(answer.startswith("Saved") for answer in answers), answers
    assert site.seen == ["/mine", "/out"] and proxy.seen == [f"{FAR}/page", f"{FAR}/page"]


def test_a_proxy_named_in_the_call_is_used_as_named(places, tmp_path):
    site, proxy = places
    allowed = f"127.0.0.1:{site.server_port},127.0.0.1:{proxy.server_port}"
    answer, = run(tmp_path, site, [get(f"{site.url}/mine", proxy=proxy.url)], AGENT_WEB_ALLOW_HOSTS=allowed)
    assert "through the proxy" in answer and proxy.seen == [f"{site.url}/mine"] and site.seen == []


def test_an_address_of_the_local_network_the_user_allowed_is_asked_straight(places, tmp_path):
    """Nothing is sent here: a stand-in for the session writes down the way each request would go."""
    site, proxy = places
    prepare = """
names = {"nas.home": ["192.168.77.5"], "both.example": ["192.168.77.5", "93.184.216.34"], "site.example": ["93.184.216.34"], "seen.example": ["::ffff:93.184.216.34"]}
looked_up = server._resolve_host
server._resolve_host = lambda host, timeout=0: names.get(host) or looked_up(host)
class Answer:
    status_code, headers, url = 200, {"Content-Type": "text/plain"}, ""
    def iter_content(self, *_args, **_named):
        yield self.way.encode()
    def close(self):
        pass
class Session:
    curl_options = {}
    def request(self, method, url, **given):
        answer = Answer()
        answer.way = "way: " + (next(iter((given.get("proxies") or {}).values()), "") or "straight")
        return answer
    def close(self):
        pass
server._make_session = lambda *_args: Session()
"""
    hosts = ["nas.home", "192.168.77.9", "[::ffff:192.168.77.9]", "both.example", "site.example", "seen.example"]
    answers = run(tmp_path, site, [get(f"http://{host}/") for host in hosts], prepare, AGENT_WEB_PROXY=proxy.url)
    ways = ["straight" if "way: straight" in answer else "proxy" if f"way: {proxy.url}" in answer else answer for answer in answers]
    assert ways == ["straight", "straight", "straight", "proxy", "proxy", "proxy"]


def test_an_address_the_user_did_not_allow_is_refused_as_before(places, tmp_path):
    site, proxy = places
    answer, = run(tmp_path, site, [get(f"{site.url}/mine")], AGENT_WEB_PROXY=proxy.url, AGENT_WEB_ALLOW_HOSTS="")
    assert answer.startswith("Error: blocked URL") and site.seen == [] and proxy.seen == []


def test_a_rendered_pages_own_requests_go_the_same_way(places, tmp_path):
    """The relay between the hidden Chrome and the web, asked over SOCKS5 as Chrome does."""
    site, proxy = places
    prepare = f"""
import socket, struct
def through(host, port, path):
    with socket.create_connection(("127.0.0.1", relay.port), 10) as conn:
        conn.sendall(bytes([5, 1, 0]))
        conn.recv(2)
        conn.sendall(bytes([5, 1, 0, 3, len(host)]) + host.encode() + struct.pack(">H", port))
        if conn.recv(10)[1] != 0:
            return "refused"
        conn.sendall(f"GET {{path}} HTTP/1.1\\r\\nHost: x\\r\\nConnection: close\\r\\n\\r\\n".encode())
        found = b""
        while chunk := conn.recv(65536):
            found += chunk
        return found.decode()
relay = server._GuardRelay().start()
server.through = through
"""
    tunnel = Tunnel()
    try:
        mine, far = run(tmp_path, site, [("through", {"host": "127.0.0.1", "port": site.server_port, "path": "/mine"}),
                                         ("through", {"host": "93.184.216.34", "port": 80, "path": "/page"})], prepare, AGENT_WEB_PROXY=tunnel.url)
    finally:
        tunnel.close()
    assert "the user's own site" in mine and site.seen == ["/mine"]
    assert far == "refused" and tunnel.asked == ["93.184.216.34:80"]


class Tunnel:
    """A proxy that writes down where a CONNECT wants to go, and lets nothing through."""

    def __init__(self):
        self.asked, self.server = [], socket.create_server(("127.0.0.1", 0))
        self.url = f"http://127.0.0.1:{self.server.getsockname()[1]}"
        threading.Thread(target=self.serve, daemon=True).start()

    def serve(self):
        while True:
            try:
                conn, _address = self.server.accept()
            except OSError:
                return
            with conn:
                head = b""
                while b"\r\n\r\n" not in head and (chunk := conn.recv(4096)):
                    head += chunk
                if head:
                    self.asked.append(head.split(b" ")[1].decode())
                    conn.sendall(b"HTTP/1.1 403 No\r\nContent-Length: 0\r\n\r\n")

    def close(self):
        self.server.close()
