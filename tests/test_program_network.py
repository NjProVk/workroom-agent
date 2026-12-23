"""The app's network server in a chat under a security program (mcp-servers/network/server.py): it asks
the program's desk before every request and every step of a redirect, sends the program's headers, and
sends nothing when the desk does not answer."""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from sim_gui.services import mcp as mcp_service
from test_bundled_mcp import needs_network, run_server
from test_network_render import needs_chrome
from test_program_relay import Field
from test_proxies import servers  # noqa: F401

pytestmark = needs_network


class Shop(BaseHTTPRequestHandler):
    """The target: notes every request; /out leads out of the program, /helper to a helper."""

    def log_message(self, *_):
        pass

    def answer(self):
        size = int(self.headers.get("Content-Length") or 0)
        self.server.seen.append((self.command, self.headers.get("Host", "").split(":")[0], self.path, dict(self.headers), self.rfile.read(size).decode()))
        base = f"http://target.test:{self.server.server_port}"
        moved = {"/out": "http://evil.test/collect?token=abcdef123456", "/admin-link": f"{base}/admin", "/hop": f"{base}/page",
                 "/helper": f"http://helper.test:{self.server.server_port}/file"}.get(self.path)
        if moved:
            self.send_response(307)
            self.send_header("Location", moved)
            self.send_header("Content-Length", "0")
            return self.end_headers()
        status = int(self.path[1:]) if self.path[1:].isdigit() else 200
        body = b"<title>Shop</title><main><h1>Harbor shop</h1><p id=out>open</p></main>"
        if self.path == "/page-with-parts":
            port = self.server.server_port
            body = (f"<html><head><title>Parts</title></head><body><main><div id=out>static</div><script>document.getElementById('out').textContent='built'"
                    f"</script><script src='http://www.target.test:{port}/part.js'></script><script src='http://evil.test:{port}/steal.js'></script>"
                    "</main></body></html>").encode()
        self.send_response(status)
        if status == 429:
            self.send_header("Retry-After", "900")
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_GET = do_POST = do_HEAD = answer


@pytest.fixture
def shop(tmp_path, servers):  # noqa: F811
    site = ThreadingHTTPServer(("127.0.0.1", 0), Shop)
    site.seen = []
    threading.Thread(target=site.serve_forever, daemon=True).start()
    here = Field(tmp_path, servers, headers=[{"name": "X-Bug-Bounty", "value": "me"}], user_agent="tester/1.0",
                 exclusions=["http://target.test/admin", f"http://target.test:{site.server_port}/admin"], helpers=["helper.test", "8.8.8.8"])
    here.names["helper.test"] = ["127.0.0.1"]
    here.web, here.port = site, site.server_port
    yield here
    site.shutdown()
    site.server_close()
    here.desk.close()


def environment(here, **more):
    return {"AGENT_WEB_PROXY": here.url("network"), "AGENT_WEB_PROGRAM": here.url("network") + "/workroom/program/",
            "AGENT_WEB_PROGRAM_TOKEN": here.seat.token, **more}


def ask(here, *calls, extra=None):
    """Each call's answer: (tool, arguments) or just the arguments of http_request."""
    async def steps(session):
        answers = []
        for call in calls:
            tool, args = call if isinstance(call, tuple) else ("http_request", {"method": "GET", **call})
            answers.append((await session.call_tool(tool, args)).content[0].text)
        return answers
    return run_server(mcp_service.bundled_servers()["network"], steps, extra=environment(here) if extra is None else extra)


def seen(here):
    return [(method, host, path) for method, host, path, _headers, _body in here.web.seen]


def test_a_target_is_reached_with_the_programs_headers_and_everything_is_written_down(shop):
    base = f"http://target.test:{shop.port}"
    page, moved = ask(shop, {"url": f"{base}/page", "headers": {"x-bug-bounty": "somebody", "User-Agent": "curl"}}, {"url": f"{base}/hop"})
    assert page.startswith("HTTP 200 OK") and "Harbor shop" in page
    assert moved.startswith("HTTP 200 OK") and "Redirects: 307 -> " in moved
    assert seen(shop) == [("GET", "target.test", "/page"), ("GET", "target.test", "/hop"), ("GET", "target.test", "/page")]
    for _method, _host, _path, headers, _body in shop.web.seen:
        assert headers["X-Bug-Bounty"] == "me" and headers["User-Agent"] == "tester/1.0" and "x-bug-bounty" not in headers
    assert shop.rows() == [("GET", f"{base}/page", "200"), ("GET", f"{base}/hop", "307"), ("GET", f"{base}/page", "200")]


def test_nothing_is_sent_outside_nor_after_a_redirect_out(shop):
    base = f"http://target.test:{shop.port}"
    outside, excluded, away, to_excluded = ask(shop, {"url": "https://evil.test/x"}, {"url": f"{base}/admin/users"}, {"url": f"{base}/out"},
                                               {"url": f"{base}/admin-link"})
    assert outside.startswith("Error: ") and "https://evil.test/x is outside the program" in outside
    assert "excluded" in excluded and "/admin" in excluded
    assert "Stopped at a redirect" in away and "/out sends on to http://evil.test/collect?token=abcdef123456" in away
    assert "Stopped at a redirect" in to_excluded and "excluded" in to_excluded
    assert seen(shop) == [("GET", "target.test", "/out"), ("GET", "target.test", "/admin-link")]
    assert [row[2] for row in shop.rows()] == ["refused", "refused", "307", "refused", "307", "refused"]
    assert shop.rows()[3][1] == "http://evil.test/collect?token=***"


@pytest.mark.parametrize("address", ["https://target.test@evil.test/", "https://evil.test\\@target.test/", "https://target.test.evil.test/",
                                     "https://evil.test#target.test", "https://evil.test?target.test", "https://t\u0430rget.test/"])
def test_deceptive_addresses_stop_here_too(shop, address):
    answer, = ask(shop, {"url": address})
    assert answer.startswith("Error: ") and seen(shop) == []


def test_a_helper_is_read_and_never_written_to(shop):
    base = f"http://helper.test:{shop.port}"
    read, written, sent_on = ask(shop, {"url": f"{base}/file"}, {"method": "POST", "url": f"{base}/file", "data": {"a": "1"}},
                                 {"method": "POST", "url": f"http://target.test:{shop.port}/helper", "data": {"password": "hunter2"}})
    assert read.startswith("HTTP 200 OK") and "only be read" in written
    assert "Stopped at a redirect" in sent_on and "only be read" in sent_on
    assert seen(shop) == [("GET", "helper.test", "/file"), ("POST", "target.test", "/helper")]
    assert "X-Bug-Bounty" not in shop.web.seen[0][3]  # who tests is the target's to know, not a helper's


def test_a_busy_target_is_not_asked_again_by_itself_and_its_retry_after_is_kept(shop):
    base = f"http://target.test:{shop.port}"
    first, second = ask(shop, {"url": f"{base}/429"}, {"url": f"{base}/page"})
    assert first.startswith("HTTP 429") and len(seen(shop)) == 1  # no retries of its own
    assert "Retry-After" in second and "come back in" in second


def test_the_way_out_is_not_the_agents_to_choose(shop):
    named, = ask(shop, {"url": f"http://target.test:{shop.port}/page", "proxy": "http://127.0.0.1:9"})
    assert named.startswith("Error: ") and "leave proxy" in named and seen(shop) == []


def test_nothing_in_the_environment_leads_past_the_relay(shop):
    """The user's NO_PROXY, or an address of their own the agent may reach elsewhere: here the relay sees
    every request. target.test is known to the relay alone, so past it there is nowhere to go."""
    page, = ask(shop, {"url": f"http://target.test:{shop.port}/page"}, extra=environment(shop, NO_PROXY="*", no_proxy="*"))
    assert page.startswith("HTTP 200 OK") and seen(shop) == [("GET", "target.test", "/page")]


def test_the_users_own_addresses_go_by_the_relay_too_and_only_where_the_program_lets_them(shop):
    """Without a program they are asked past the user's proxy. Here this computer is reached through the
    relay, and the local network only when a line of the program names it."""
    passed = []
    admit = shop.desk.admit

    async def watched(seat, use, target, method="CONNECT"):
        passed.append((use, target))
        return await admit(seat, use, target, method)
    shop.desk.admit = watched
    allowed = environment(shop, AGENT_WEB_ALLOW_HOSTS=f"127.0.0.1:{shop.port},192.168.77.0/24")
    here, lan = ask(shop, {"url": f"http://127.0.0.1:{shop.port}/page"}, {"url": "http://192.168.77.9/admin"}, extra=allowed)
    assert here.startswith("HTTP 200 OK") and passed == [("network", f"http://127.0.0.1:{shop.port}/page")]
    assert lan.startswith("Error: ") and "192.168.77.9" in lan and "outside the program" in lan


@pytest.mark.parametrize("harm", [{"AGENT_WEB_PROGRAM_TOKEN": "guess"}, {"AGENT_WEB_PROGRAM": "http://127.0.0.1:9/workroom/program/"}, {"AGENT_WEB_PROXY": ""}])
def test_without_an_answer_nothing_is_sent(shop, harm):
    answers = ask(shop, {"url": f"http://target.test:{shop.port}/page"}, ("dns_lookup", {"hostname": "target.test"}), extra=environment(shop, **harm))
    assert answers[0].startswith("Error: ") and "nothing was sent" in answers[0] and seen(shop) == []
    if "AGENT_WEB_PROXY" not in harm:
        assert answers[1].startswith("Error: ") and "nothing was sent" in answers[1]


def test_lookups_and_probes_keep_to_the_program(shop):
    outside, probe = ask(shop, ("dns_lookup", {"hostname": "evil.test"}), ("check_internet", {"host": "evil.test", "port": 443}))
    assert outside.startswith("Error: ") and "outside the program" in outside
    assert "was not probed" in probe and "outside the program" in probe
    assert "HTTP: not probed" in probe  # its own test address is outside too
    assert {(method, result) for method, _target, result in shop.rows()} == {("DNS", "refused"), ("TCP", "refused"), ("GET", "refused")}


def test_a_download_keeps_to_the_program_at_every_step(shop, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    base = f"http://target.test:{shop.port}"
    saved, away = ask(shop, ("http_download", {"url": f"{base}/hop", "dest_path": "page.html"}), ("http_download", {"url": f"{base}/out", "dest_path": "x.html"}),
                      extra=environment(shop, AGENT_WEB_ALLOW_DOWNLOAD="1"))
    assert saved.startswith("Saved ") and "Stopped at a redirect" in away
    assert all(headers["X-Bug-Bounty"] == "me" for *_rest, headers, _body in shop.web.seen)


@needs_chrome
def test_a_rendered_page_loads_its_parts_only_from_inside(shop):
    page, = ask(shop, {"url": f"http://target.test:{shop.port}/page-with-parts", "render": True}, extra=environment(shop, AGENT_WEB_RENDER="1"))
    assert page.startswith("HTTP 200 OK") and "built" in page
    assert "not loaded" in page and "evil.test" in page and "security program" in page
    assert ("GET", "www.target.test", "/part.js") in seen(shop) and not any(host == "evil.test" for _method, host, _path in seen(shop))


def test_a_rendering_server_of_the_users_is_not_used(shop):
    page, = ask(shop, {"url": f"http://target.test:{shop.port}/page", "render": True},
                extra=environment(shop, AGENT_WEB_RENDER="1", AGENT_WEB_RENDER_URL="http://127.0.0.1:9"))
    assert page.startswith("Error: ") and "rendering server" in page and seen(shop) == []


def test_without_a_program_nothing_changes(shop):
    """A chat of another folder: no desk, no headers, the server as it always was."""
    base = f"http://127.0.0.1:{shop.port}"
    page, = ask(shop, {"url": f"{base}/page"}, extra={"AGENT_WEB_ALLOW_HOSTS": f"127.0.0.1:{shop.port}"})
    assert page.startswith("HTTP 200 OK") and "X-Bug-Bounty" not in shop.web.seen[0][3] and shop.rows() == []
