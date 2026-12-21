"""The relay's ports of a chat under a security program (sim_gui/services/proxy_relay.py): the browser,
commands and the user's own MCP servers go out through them, and only where the program lets them;
straight out, or on through the proxy the user chose."""
from __future__ import annotations

import json
import socket
import struct
import urllib.error
import urllib.request

import pytest

from sim_gui.services.program_desk import USES, Desk
from sim_gui.services.programs import Programs
from test_proxies import PASSWORD, USER, servers  # noqa: F401


class Field:
    """A program over a site on this computer: target.test is it, evil.test is somebody else's."""

    def __init__(self, folder, servers, **fields):  # noqa: F811
        self.loop, self.ports, self.relay = servers
        self.site = self.ports["site"]
        self.names = {"target.test": ["127.0.0.1"], "www.target.test": ["127.0.0.1"], "evil.test": ["127.0.0.2"], "own.test": ["127.0.0.3"]}
        self.asked, self.proxies, self.mode = [], [], True
        self.programs = Programs(folder / "data")
        (folder / "work").mkdir(exist_ok=True)
        entry = {"name": "Example", "folders": [str(folder / "work")], "targets": ["target.test", "*.target.test", "127.0.0.1"],
                 "exclusions": [f"http://target.test:{self.site}/admin"], "helpers": [], "rate": 1000, "burst": 1000, **fields}
        self.row = self.programs.save(entry)
        self.programs.switch(self.row["id"], True, confirmed=True)
        self.desk = Desk(self.programs, on=lambda: self.mode, resolve=self.resolve, proxies=lambda: self.proxies)
        self.seat = self.desk.seat("chat-1", self.row["id"], title="Shop test")
        self.local = self.relay.guard(self.desk, self.seat)

    async def resolve(self, host):
        self.asked.append(host)
        return self.names.get(host, [])

    def url(self, use="console"):
        return f"http://127.0.0.1:{self.local[use]}"

    def fetch(self, url, use="console", **headers):
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({"http": self.url(use), "https": self.url(use)}))
        with opener.open(urllib.request.Request(url, headers=headers), timeout=10) as answer:
            return json.loads(answer.read())

    def refused(self, url, use="console"):
        with pytest.raises(urllib.error.HTTPError) as caught:
            self.fetch(url, use)
        return caught.value.code, caught.value.read().decode()

    def connect(self, target, use="console", socks=False):
        """A raw CONNECT (HTTP) or SOCKS5 CONNECT; the site's answer, or what the relay said."""
        host, port = target.rsplit(":", 1)
        with socket.create_connection(("127.0.0.1", self.local[use]), timeout=10) as conn:
            if socks:
                conn.sendall(b"\x05\x01\x00")
                assert conn.recv(2) == b"\x05\x00"
                conn.sendall(b"\x05\x01\x00\x03" + bytes([len(host)]) + host.encode() + struct.pack(">H", int(port)))
                reply = conn.recv(10)
                if reply[1] != 0:
                    return f"socks {reply[1]}"
            else:
                conn.sendall(f"CONNECT {target} HTTP/1.1\r\nHost: {target}\r\n\r\n".encode())
                head = b""
                while b"\r\n\r\n" not in head:
                    head += conn.recv(4096)
                if b" 200 " not in head.split(b"\r\n")[0]:
                    while chunk := conn.recv(4096):
                        head += chunk
                    return head.decode()
            conn.sendall(b"GET /page HTTP/1.1\r\nHost: site\r\nConnection: close\r\n\r\n")
            data = b""
            while chunk := conn.recv(65536):
                data += chunk
            return json.loads(data.split(b"\r\n\r\n", 1)[1])

    def rows(self):
        return [(row["method"], row["target"], row["result"]) for row in self.desk.journal(self.row["id"]).view()["rows"][::-1]]


@pytest.fixture
def field(tmp_path, servers):  # noqa: F811
    made = []

    def make(**fields):
        made.append(Field(tmp_path, servers, **fields))
        return made[-1]
    yield make
    for one in made:
        one.desk.close()


def test_each_kind_of_client_reaches_the_target(field):
    here = field()
    assert set(here.local) == set(USES) and len(set(here.local.values())) == len(USES)
    assert here.fetch(f"http://target.test:{here.site}/hello")["line"] == "GET /hello HTTP/1.1"
    assert here.connect(f"target.test:{here.site}")["line"] == "GET /page HTTP/1.1"
    assert here.connect(f"www.target.test:{here.site}", socks=True)["line"] == "GET /page HTTP/1.1"
    assert here.rows() == [("GET", f"http://target.test:{here.site}/hello", "200"), ("CONNECT", f"target.test:{here.site}", "connected"),
                           ("CONNECT", f"www.target.test:{here.site}", "connected")]


def test_nothing_outside_the_program_is_connected_to(field):
    here = field()
    code, text = here.refused("http://evil.test/x")
    assert code == 403 and "http://evil.test/x is outside the program" in text
    said = here.connect("evil.test:443")
    assert said.startswith("HTTP/1.1 403 Refused by the security program") and "evil.test:443 is outside" in said
    assert here.connect("evil.test:443", socks=True) == "socks 2"
    assert "403" in here.connect("151.101.1.69:443")  # a bare address no rule names
    assert "403" in here.connect("target.test.evil.test:443")
    assert "403" in here.connect("evil.test\\@target.test:443")
    assert {result for _method, _target, result in here.rows()} == {"refused"} and len(here.rows()) == 6


@pytest.mark.parametrize("size", [20, 3_000_000])
def test_a_refused_request_hears_why_though_it_was_still_sending(field, size):
    """The answer is ready before the body is read. Closed at once, the connection would break off and take
    the answer with it: the client shows "connection reset", and nobody knows why."""
    here = field()
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({"http": here.url()}))
    for _ in range(8):
        with pytest.raises(urllib.error.HTTPError) as caught:
            opener.open(urllib.request.Request("http://evil.test/x", data=b"x" * size, method="POST"), timeout=10)
        assert caught.value.code == 403 and "outside the program" in caught.value.read().decode()


def test_an_excluded_page_is_stopped_in_a_plain_request(field):
    here = field()
    assert here.refused(f"http://target.test:{here.site}/admin/users")[0] == 403
    assert here.refused(f"http://target.test:{here.site}/x/..%2fadmin")[0] == 403
    assert here.fetch(f"http://target.test:{here.site}/administrator")["line"] == "GET /administrator HTTP/1.1"


def test_a_redirect_out_of_the_program_ends_at_the_relay(field, servers):  # noqa: F811
    here = field()

    async def sends_away(reader, writer):
        await reader.readuntil(b"\r\n\r\n")
        writer.write(b"HTTP/1.1 302 Found\r\nLocation: http://evil.test/collect\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
        await writer.drain()
        writer.close()
    port = here.loop.serve(sends_away)
    code, text = here.refused(f"http://target.test:{port}/start")
    assert code == 403 and "evil.test/collect" in text
    assert here.rows() == [("GET", f"http://target.test:{port}/start", "302"), ("GET", "http://evil.test/collect", "refused")]


def test_a_plain_request_carries_the_programs_headers_over_the_clients_own(field):
    here = field(headers=[{"name": "X-Bug-Bounty", "value": "me"}], user_agent="tester/1.0")
    sent = here.fetch(f"http://target.test:{here.site}/", **{"X-bug-bounty": "somebody else", "User-Agent": "curl/8"})["headers"]
    assert "X-Bug-Bounty: me\r\n" in sent and "User-Agent: tester/1.0\r\n" in sent
    assert "somebody else" not in sent and "curl/8" not in sent


def test_the_connection_goes_to_the_address_that_was_checked(field):
    """A name that answers one address to the check and another a moment later (DNS rebinding)."""
    here = field()
    answers = [["127.0.0.1"], ["127.0.0.2"]]

    async def changing(host):
        here.asked.append(host)
        return answers.pop(0)
    here.desk.resolve = changing
    assert here.connect(f"target.test:{here.site}")["line"] == "GET /page HTTP/1.1"
    assert here.asked == ["target.test"]


def test_a_name_that_leads_into_the_users_network_is_refused(field):
    here = field(targets=["*.target.test"])
    here.names["www.target.test"] = ["192.168.1.1"]
    said = here.connect("www.target.test:80")
    assert "403" in said and "192.168.1.1" in said


def test_a_name_that_leads_nowhere_is_said_so(field):
    here = field()
    assert "502" in here.connect("gone.target.test:443") and "gone.target.test" in here.connect("gone.target.test:443")
    assert here.rows()[0][2].startswith("unreachable")


def test_the_way_out_is_the_users_proxy_when_there_is_one(field, servers):  # noqa: F811
    """Settings -> Proxies hold under a program too, or the program names a proxy of its own; one that
    is gone stops everything: nothing goes straight out in its place."""
    here = field()
    loop, ports, relay = servers
    row = {"id": "aaaaaaaaaaaa", "name": "us-1", "kind": "http", "host": "127.0.0.1", "port": ports["http"], "username": USER, "password": PASSWORD}
    relay.apply([row])
    here.proxies = [{**row, "defaults": ["console"], "local_port": 1, "enabled": True}]
    # The proxy looks names up itself, so here the target goes by its address.
    assert here.connect(f"127.0.0.1:{here.site}")["line"] == "GET /page HTTP/1.1"
    assert [head.split(" ")[1] for kind, head in loop.seen if kind == "http"] == [f"127.0.0.1:{here.site}"]
    assert here.connect(f"127.0.0.1:{here.site}", use="browser")["line"] == "GET /page HTTP/1.1"
    assert len(loop.seen) == 1  # not chosen for the browser
    here.programs.save({**here.programs.get(here.row["id"]), "proxy": "aaaaaaaaaaaa"})
    assert here.connect(f"127.0.0.1:{here.site}", use="browser")["line"] == "GET /page HTTP/1.1"
    assert here.fetch(f"http://127.0.0.1:{here.site}/plain", use="mcp")["line"] == "GET /plain HTTP/1.1"
    assert len(loop.seen) == 3
    assert "403" in here.connect("evil.test:443") and len(loop.seen) == 3
    here.programs.save({**here.programs.get(here.row["id"]), "proxy": "direct"})
    assert here.connect(f"127.0.0.1:{here.site}")["line"] == "GET /page HTTP/1.1" and len(loop.seen) == 3
    here.programs.save({**here.programs.get(here.row["id"]), "proxy": "bbbbbbbbbbbb"})
    said = here.connect(f"127.0.0.1:{here.site}")
    assert "503" in said and "gone from Settings" in said and len(loop.seen) == 3


def test_a_name_goes_to_the_users_proxy_as_a_name(field, servers):  # noqa: F811
    here = field()
    loop, ports, relay = servers
    row = {"id": "aaaaaaaaaaaa", "name": "us-1", "kind": "socks5", "host": "127.0.0.1", "port": ports["socks"], "username": USER, "password": PASSWORD}
    relay.apply([row])
    here.proxies = [{**row, "defaults": ["console"], "local_port": 1, "enabled": True}]
    here.programs.save({**here.programs.get(here.row["id"]), "targets": ["site.test", "127.0.0.1"]})
    here.names["site.test"] = ["127.0.0.1"]
    assert here.connect(f"site.test:{here.site}")["line"] == "GET /page HTTP/1.1"
    assert ("socks-connect", "site.test", here.site) in loop.seen


def test_a_broken_program_stops_everything_and_one_switched_off_nothing(field):
    here = field()
    here.programs.path.write_text("{", encoding="utf-8")
    here.programs.load()
    said = here.connect(f"target.test:{here.site}")
    assert "403" in said and "cannot be read" in said
    here.mode = False
    here.names["evil.test"] = ["127.0.0.1"]
    assert here.connect(f"127.0.0.1:{here.site}")["line"] == "GET /page HTTP/1.1"


def test_the_ports_stay_a_chats_own_and_go_with_it(field):
    here = field()
    assert here.relay.guard(here.desk, here.seat) == here.local
    second = here.desk.seat("chat-2", here.row["id"])
    assert not set(here.relay.guard(here.desk, second).values()) & set(here.local.values())
    here.relay.unguard("chat-1")
    with pytest.raises(OSError):
        socket.create_connection(("127.0.0.1", here.local["console"]), timeout=2).close()


def test_a_guarded_port_is_no_ones_real_proxy(field, servers):  # noqa: F811
    """One of the user's relays pointed at a chat's own port would go round in a circle."""
    here = field()
    _loop, _ports, relay = servers
    port = relay.apply([{"id": "c", "kind": "http", "host": "127.0.0.1", "port": here.local["console"]}])["c"]
    with socket.create_connection(("127.0.0.1", port), timeout=10) as conn:
        conn.sendall(b"CONNECT target.test:443 HTTP/1.1\r\nHost: target.test:443\r\n\r\n")
        assert b" 508 " in conn.recv(4096).split(b"\r\n")[0]


def ask(here, action, body, token=None):
    request = urllib.request.Request(f"{here.url('network')}/workroom/program/{action}", data=json.dumps(body).encode(), method="POST",
                                     headers={"Authorization": f"Bearer {here.seat.token if token is None else token}"})
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=10) as answer:
        return json.loads(answer.read())


def test_the_network_server_asks_on_the_same_port_with_the_chats_token(field):
    here = field()
    told = ask(here, "check", {"method": "GET", "url": f"http://target.test:{here.site}/"})
    assert told["allow"] and told["kind"] == "target"
    ask(here, "done", {"id": told["id"], "status": 200})
    assert ask(here, "check", {"method": "GET", "url": "https://evil.test/"})["allow"] is False
    with pytest.raises(urllib.error.HTTPError) as caught:
        ask(here, "check", {"method": "GET", "url": "https://evil.test/"}, token="guess")
    assert caught.value.code == 401
    assert [result for _method, _target, result in here.rows()] == ["200", "refused"]
