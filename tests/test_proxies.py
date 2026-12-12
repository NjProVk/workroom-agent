"""The user's proxies through relays on 127.0.0.1: clients use them with no login, the relay logs in
to the real proxy (HTTP or SOCKS5), no circle of relays, and the login is never shown or exported."""
from __future__ import annotations

import asyncio
import base64
import json
import socket
import struct
import threading
import urllib.request

import pytest

from sim_gui.services import proxies
from sim_gui.services.proxy_relay import ProxyRelay

USER, PASSWORD = "buyer", "s3cret:pass"


class Loop:
    """Servers for one test in a thread of their own."""

    def __init__(self):
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self.loop.run_forever, daemon=True)
        self.thread.start()
        self.seen = []

    def run(self, coroutine):
        return asyncio.run_coroutine_threadsafe(coroutine, self.loop).result(10)

    def serve(self, handler):
        async def start():
            server = await asyncio.start_server(handler, "127.0.0.1", 0)
            return server.sockets[0].getsockname()[1]
        return self.run(start())

    def close(self):
        self.loop.call_soon_threadsafe(self.loop.stop)


@pytest.fixture
def servers():
    loop = Loop()

    async def site(reader, writer):  # a web site: answers each request with what it was asked
        head = await reader.readuntil(b"\r\n\r\n")
        line = head.split(b"\r\n")[0].decode()
        body = json.dumps({"line": line, "headers": head.decode("latin-1")}).encode()
        writer.write(b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: %d\r\nConnection: close\r\n\r\n" % len(body) + body)
        await writer.drain()
        writer.close()

    async def http_proxy(reader, writer):  # an HTTP proxy that wants a login
        head = (await reader.readuntil(b"\r\n\r\n")).decode("latin-1")
        loop.seen.append(("http", head))
        wanted = "Proxy-Authorization: Basic " + base64.b64encode(f"{USER}:{PASSWORD}".encode()).decode()
        if wanted not in head:
            writer.write(b"HTTP/1.1 407 Proxy Authentication Required\r\nContent-Length: 0\r\n\r\n")
            await writer.drain()
            return writer.close()
        method, target, _ = head.split("\r\n")[0].split(" ")
        if method == "CONNECT":
            host, port = target.rsplit(":", 1)
            up_reader, up_writer = await asyncio.open_connection(host, int(port))
            writer.write(b"HTTP/1.1 200 Connection established\r\n\r\n")
        else:
            address = target.split("://", 1)[1]
            authority, _, path = address.partition("/")
            host, port = authority.rsplit(":", 1)
            up_reader, up_writer = await asyncio.open_connection(host, int(port))
            # As a proxy does: its own login is not passed on to the site.
            passed = "\r\n".join(line for line in head.split("\r\n") if not line.lower().startswith("proxy-authorization"))
            up_writer.write(passed.replace(f"{target} ", f"/{path} ", 1).encode("latin-1"))
        await writer.drain()
        await relay_bytes(reader, writer, up_reader, up_writer)

    async def socks_proxy(reader, writer):  # a SOCKS5 proxy that wants a login
        count = (await reader.readexactly(2))[1]
        methods = await reader.readexactly(count)
        loop.seen.append(("socks-methods", methods))
        writer.write(b"\x05\x02")
        await writer.drain()
        _, size = await reader.readexactly(2)
        user = (await reader.readexactly(size)).decode()
        size = (await reader.readexactly(1))[0]
        password = (await reader.readexactly(size)).decode()
        ok = (user, password) == (USER, PASSWORD)
        writer.write(b"\x01" + (b"\x00" if ok else b"\x01"))
        await writer.drain()
        if not ok:
            return writer.close()
        _, _, _, kind = await reader.readexactly(4)
        size = (await reader.readexactly(1))[0] if kind == 3 else 4
        host = (await reader.readexactly(size)).decode() if kind == 3 else socket.inet_ntoa(await reader.readexactly(4))
        port = struct.unpack(">H", await reader.readexactly(2))[0]
        loop.seen.append(("socks-connect", host, port))
        up_reader, up_writer = await asyncio.open_connection("127.0.0.1" if host == "site.test" else host, port)
        writer.write(b"\x05\x00\x00\x01" + bytes(6))
        await writer.drain()
        await relay_bytes(reader, writer, up_reader, up_writer)

    ports = {"site": loop.serve(site), "http": loop.serve(http_proxy), "socks": loop.serve(socks_proxy)}
    relay = ProxyRelay()
    yield loop, ports, relay
    relay.close()
    loop.close()


async def relay_bytes(reader, writer, up_reader, up_writer):
    async def copy(source, target):
        try:
            while data := await source.read(65536):
                target.write(data)
                await target.drain()
        except OSError:
            pass
        finally:
            target.close()
    await asyncio.gather(copy(reader, up_writer), copy(up_reader, writer))


def fetch(url, proxy):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
    with opener.open(url, timeout=10) as answer:
        return json.loads(answer.read())


def connect_through(port, target_port, socks=False):
    """A raw CONNECT (HTTP) or SOCKS5 CONNECT through the relay; the site's answer."""
    with socket.create_connection(("127.0.0.1", port), timeout=10) as conn:
        if socks:
            conn.sendall(b"\x05\x01\x00")
            assert conn.recv(2) == b"\x05\x00"
            name = b"site.test"
            conn.sendall(b"\x05\x01\x00\x03" + bytes([len(name)]) + name + struct.pack(">H", target_port))
            reply = conn.recv(10)
            if reply[1] != 0:
                return {"socks_error": reply[1]}
        else:
            conn.sendall(f"CONNECT 127.0.0.1:{target_port} HTTP/1.1\r\nHost: 127.0.0.1:{target_port}\r\n\r\n".encode())
            answer = b""
            while b"\r\n\r\n" not in answer:
                answer += conn.recv(4096)
            if b" 200 " not in answer.split(b"\r\n")[0]:
                return {"status": answer.split(b"\r\n")[0].decode(), "body": answer.decode("latin-1")}
        conn.sendall(b"GET /page HTTP/1.1\r\nHost: site\r\nConnection: close\r\n\r\n")
        data = b""
        while chunk := conn.recv(65536):
            data += chunk
        return json.loads(data.split(b"\r\n\r\n", 1)[1])


def test_an_http_proxy_with_a_login_is_used_through_the_relay_without_one(servers):
    loop, ports, relay = servers
    local = relay.apply([{"id": "a", "kind": "http", "host": "127.0.0.1", "port": ports["http"], "username": USER, "password": PASSWORD}])["a"]
    # A plain request with a whole address, as an HTTP client sends it to a proxy.
    answer = fetch(f"http://127.0.0.1:{ports['site']}/hello", f"http://127.0.0.1:{local}")
    assert answer["line"] == "GET /hello HTTP/1.1"
    assert "X-Workroom-Relay" not in answer["headers"]  # nothing of the app reaches the site
    # A tunnel (CONNECT), as HTTPS and browsers use it.
    assert connect_through(local, ports["site"])["line"] == "GET /page HTTP/1.1"
    assert all("Basic " in head for kind, head in loop.seen if kind == "http")


def test_a_socks5_proxy_with_a_login_takes_socks_and_http_clients(servers):
    loop, ports, relay = servers
    local = relay.apply([{"id": "s", "kind": "socks5", "host": "127.0.0.1", "port": ports["socks"], "username": USER, "password": PASSWORD}])["s"]
    assert connect_through(local, ports["site"], socks=True)["line"] == "GET /page HTTP/1.1"
    assert ("socks-connect", "site.test", ports["site"]) in loop.seen  # the name went to the proxy, not looked up here
    assert connect_through(local, ports["site"])["line"] == "GET /page HTTP/1.1"
    assert fetch(f"http://127.0.0.1:{ports['site']}/plain", f"http://127.0.0.1:{local}")["line"] == "GET /plain HTTP/1.1"


def test_a_wrong_login_is_said_plainly(servers):
    _, ports, relay = servers
    ports_now = relay.apply([{"id": "h", "kind": "http", "host": "127.0.0.1", "port": ports["http"], "username": USER, "password": "wrong"},
                             {"id": "s", "kind": "socks5", "host": "127.0.0.1", "port": ports["socks"], "username": USER, "password": "wrong"}])
    refused = connect_through(ports_now["h"], ports["site"])
    assert "502" in refused["status"] and "did not take the login" in refused["body"]
    assert connect_through(ports_now["s"], ports["site"], socks=True) == {"socks_error": 2}


def test_no_circle_of_relays(servers):
    _, ports, relay = servers
    first = relay.apply([{"id": "a", "kind": "http", "host": "127.0.0.1", "port": ports["http"]}])["a"]
    # A relay whose real proxy is a relay of this app: refused at once, not passed round and round.
    both = relay.apply([{"id": "a", "kind": "http", "host": "127.0.0.1", "port": ports["http"], "local_port": first},
                        {"id": "b", "kind": "http", "host": "127.0.0.1", "port": first}])
    assert "508" in connect_through(both["b"], ports["site"])["status"]
    # And in the settings the user cannot save one.
    saved = [{"id": "a", "name": "first", "local_port": first}]
    with pytest.raises(ValueError, match="proxyCircle"):
        proxies.clean({"name": "loop", "kind": "http", "host": "localhost", "port": first}, saved)


def test_a_proxy_switched_off_keeps_its_port_and_says_it_is_off(servers):
    _, ports, relay = servers
    row = {"id": "a", "kind": "http", "host": "127.0.0.1", "port": ports["http"], "username": USER, "password": PASSWORD}
    port = relay.apply([row])["a"]
    assert relay.apply([{**row, "local_port": port, "off": True}])["a"] == port
    refused = connect_through(port, ports["site"])
    assert "503" in refused["status"] and "switched off by the user" in refused["body"]
    assert connect_through(port, ports["site"], socks=True) == {"socks_error": 2}
    relay.apply([{**row, "local_port": port}])
    assert connect_through(port, ports["site"])["line"] == "GET /page HTTP/1.1"


def test_a_relay_keeps_its_port_and_takes_a_new_login_at_once(servers):
    _, ports, relay = servers
    port = relay.apply([{"id": "a", "kind": "http", "host": "127.0.0.1", "port": ports["http"], "username": USER, "password": "old"}])["a"]
    again = relay.apply([{"id": "a", "kind": "http", "host": "127.0.0.1", "port": ports["http"], "username": USER, "password": PASSWORD, "local_port": port}])
    assert again["a"] == port
    assert connect_through(port, ports["site"])["line"] == "GET /page HTTP/1.1"
    assert relay.apply([]) == {}


def test_a_pasted_line_fills_the_form_and_the_entry_is_checked():
    assert proxies.parse("socks5h://us%40er:p%3Ass@proxy.example.com:1080") == {
        "kind": "socks5", "host": "proxy.example.com", "port": 1080, "username": "us@er", "password": "p:ss"}
    assert proxies.parse("1.2.3.4:8080:user:pass") == {"kind": "http", "host": "1.2.3.4", "port": "8080", "username": "user", "password": "pass"}
    kept = proxies.clean({"name": "US-1", "kind": "socks5", "host": "proxy.example.com", "port": "1080", "defaults": ["browser", "nonsense"]}, [])
    assert kept["name"] == "us-1" and kept["port"] == 1080 and kept["defaults"] == ["browser"] and len(kept["id"]) == 12
    for bad, key in (({"name": "a b"}, "proxyBadName"), ({"kind": "ftp"}, "proxyBadKind"), ({"host": "http://x"}, "proxyBadHost"),
                     ({"port": "70000"}, "proxyBadPort"), ({"name": "us-1"}, "proxyNameTaken")):
        entry = {"name": "eu-1", "kind": "http", "host": "h.example", "port": 80, **bad}
        with pytest.raises(ValueError, match=key):
            proxies.clean(entry, [kept])


def test_the_login_is_kept_apart_never_shown_and_never_exported(tmp_path):
    from sim_gui.services import settings_transfer
    from sim_gui.services.settings import Settings
    entry = proxies.clean({"name": "us-1", "kind": "http", "host": "h.example", "port": 80, "defaults": ["http", "console"]}, [])
    proxies.set_login(entry, USER, PASSWORD)
    assert proxies.login(entry) == (USER, PASSWORD) and PASSWORD not in json.dumps(entry)
    proxies.set_login(entry, None, "")  # a form sent back with the password left empty keeps it
    assert proxies.login(entry) == (USER, PASSWORD)
    entry["local_port"] = 47920
    shown = proxies.public([entry])[0]
    assert shown["has_login"] and shown["url"] == "http://127.0.0.1:47920" and "protected_login" not in shown
    settings = Settings(tmp_path)
    settings.values["proxies"] = [entry]
    assert "protected_login" not in json.dumps(settings.public()["proxies"])
    exported = json.dumps(settings_transfer.export_settings(settings.values) if hasattr(settings_transfer, "export_settings")
                          else settings_transfer.scrub(settings.values))
    assert PASSWORD not in exported and "protected_login" not in exported
    rows = proxies.for_engine([entry])
    assert rows == [{"name": "us-1", "kind": "http", "note": "", "url": "http://127.0.0.1:47920", "defaults": ["http", "console"],
                     "enabled": True}]
    note = proxies.listing(rows)
    assert "http://127.0.0.1:47920" in note and PASSWORD not in note and USER not in note
    env = proxies.console_env(rows)
    assert env["HTTPS_PROXY"] == "http://127.0.0.1:47920" and "127.0.0.1" in env["NO_PROXY"]
    proxies.set_login(entry, None, None, clear=True)
    assert proxies.login(entry) == ("", "") and "protected_login" not in entry


def test_saving_a_proxy_starts_its_relay_and_the_engine_learns_only_its_address(tmp_path, monkeypatch):
    from test_qt_bridge import bridge_with_chat
    app, bridge, session = bridge_with_chat(tmp_path)
    try:
        revision = bridge.configuration_revision
        saved = bridge.proxy_save({"proxy": {"name": "us-1", "kind": "socks5", "note": "США", "defaults": ["browser", "console"]},
                                   "paste": f"socks5://{USER}:{PASSWORD}@proxy.example.com:1080"})
        entry = saved["proxies"][0]
        assert (entry["host"], entry["port"], entry["username"], entry["has_login"]) == ("proxy.example.com", 1080, USER, True)
        assert entry["url"].startswith("http://127.0.0.1:") and bridge.configuration_revision == revision + 1
        options = json.dumps(bridge.worker_options())
        assert PASSWORD not in options and "protected_login" not in options and entry["url"] in options
        from sim_gui.services import terminal
        assert terminal.EXTRA_ENV["HTTPS_PROXY"] == entry["url"]
        # A second proxy takes the browser: one default for each use.
        bridge.proxy_save({"proxy": {"name": "eu-1", "kind": "http", "host": "eu.example.com", "port": 8080, "defaults": ["browser"]}})
        rows = {row["name"]: row["defaults"] for row in bridge.settings.public()["proxies"]}
        assert rows == {"us-1": ["console"], "eu-1": ["browser"]}
        with pytest.raises(ValueError, match="proxyNameTaken"):
            bridge.proxy_save({"proxy": {"name": "us-1", "kind": "http", "host": "x.example", "port": 80}})
        bridge.proxy_remove({"id": entry["id"]})
        assert [row["name"] for row in bridge.settings.public()["proxies"]] == ["eu-1"] and "HTTPS_PROXY" not in terminal.EXTRA_ENV
    finally:
        bridge.close()


def test_a_proxy_switched_off_is_used_by_nothing_and_comes_back_at_its_address(tmp_path):
    from test_qt_bridge import bridge_with_chat
    from sim_gui.services import terminal
    from sim_gui.services.proxy_relay import RELAY
    app, bridge, session = bridge_with_chat(tmp_path)
    try:
        saved = bridge.proxy_save({"proxy": {"name": "us-1", "kind": "http", "host": "us.example.com", "port": 8080,
                                             "defaults": ["browser", "console"]}})
        entry = saved["proxies"][0]
        url, revision = entry["url"], bridge.configuration_revision
        off = bridge.proxy_switch({"id": entry["id"], "on": False})["proxies"][0]
        assert off["enabled"] is False and off["url"] == url and off["defaults"] == ["browser", "console"]
        # Its port stays (answering that it is off); the engine starts again, nothing uses it by default.
        assert RELAY.ports[entry["id"]] == int(url.rsplit(":", 1)[1]) and RELAY.upstreams[entry["id"]].off
        assert bridge.configuration_revision == revision + 1 and "HTTPS_PROXY" not in terminal.EXTRA_ENV
        engine_rows = bridge.worker_options()["proxies"]
        assert engine_rows[0]["enabled"] is False
        from sim_gui.services import mcp
        assert "AGENT_WEB_PROXY" not in mcp.proxy_env({"proxies": engine_rows})
        assert "switched off by the user" in proxies.listing(engine_rows)
        assert bridge.proxy_check({"id": entry["id"]}) == {"ok": False, "error": "proxyIsOff"}
        # Edited while off, it stays off.
        bridge.proxy_save({"proxy": {**off, "note": "later"}})
        assert bridge.settings.public()["proxies"][0]["enabled"] is False
        on = bridge.proxy_switch({"id": entry["id"], "on": True})["proxies"][0]
        assert on["enabled"] is True and on["url"] == url and terminal.EXTRA_ENV["HTTPS_PROXY"] == url
    finally:
        bridge.close()


def test_each_use_gets_the_proxy_chosen_for_it(monkeypatch):
    import os
    from sim_gui.services import mcp
    from agent_sim.tools import console_tools
    rows = [{"name": "us-1", "kind": "socks5", "note": "", "url": "http://127.0.0.1:47920", "defaults": ["http"]},
            {"name": "eu-1", "kind": "http", "note": "", "url": "http://127.0.0.1:47921", "defaults": ["browser", "console"]}]
    env = mcp.network_env({"proxies": rows})
    assert env["AGENT_WEB_PROXY"] == "http://127.0.0.1:47920"
    assert env["AGENT_WEB_ALLOW_HOSTS"] == "127.0.0.1:47920,127.0.0.1:47921"  # either may be named by the agent
    assert "AGENT_WEB_PROXY" not in mcp.network_env({"proxies": rows[1:]})
    monkeypatch.setattr(console_tools, "COMMAND_ENV", proxies.console_env(rows))
    command = console_tools._build_env(None)
    assert command["HTTPS_PROXY"] == "http://127.0.0.1:47921"
    # Commands only: the engine's own requests (to its model) do not go through the proxy.
    assert os.environ.get("HTTPS_PROXY") != "http://127.0.0.1:47921"
    from sim_gui.engine.browser_server import embedded_session

    class Original:
        def __init__(self):
            self.settings = {}

        async def initialize(self, proxy_string="", headless=False, *rest, **kwargs):
            return {"proxy": proxy_string}

    monkeypatch.setenv("AGENT_SIM_BROWSER_PROXY", "http://127.0.0.1:47921")

    async def run():
        session = embedded_session(Original, {})()
        return (await session.initialize("", False))["proxy"], (await session.initialize("socks5://other:1080", False))["proxy"]
    chosen, named = asyncio.run(run())
    assert chosen == "http://127.0.0.1:47921" and named == "socks5://other:1080"  # the agent's own choice stands
