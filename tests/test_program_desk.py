"""The one place in the app that says yes or no for a chat under a security program
(sim_gui/services/program_desk.py): what the gate, the network server and the relay are told, what the
journal gets, and that a program which is empty or cannot be read lets nothing through."""
from __future__ import annotations

import asyncio

import pytest

from sim_gui.services.program_desk import Desk, Refused
from sim_gui.services.programs import Programs

PUBLIC = "93.184.216.34"
NAMES = {"example.com": [PUBLIC], "www.example.com": [PUBLIC], "api.example.com": [PUBLIC], "evil.test": ["151.101.1.69"], "pypi.org": ["151.101.0.223"],
         "rebind.example.com": ["192.168.1.1"], "shared.example.com": ["93.184.216.99"], "git.corp.example": ["10.0.0.5"]}


class Place:
    """A desk with one program for one chat, and names looked up in a table."""

    def __init__(self, folder, on=True, **fields):
        self.programs = Programs(folder / "data")
        self.asked = []
        self.mode = True
        (folder / "work").mkdir(exist_ok=True)
        entry = {"name": "Example", "folders": [str(folder / "work")], "targets": ["*.example.com", "example.com"],
                 "exclusions": ["admin.example.com", "93.184.216.99", "https://example.com/admin"], "helpers": ["pypi.org"], **fields}
        self.row = self.programs.save(entry)
        if on:
            self.programs.switch(self.row["id"], True, confirmed=True)
        self.desk = Desk(self.programs, on=lambda: self.mode, resolve=self.resolve)
        self.seat = self.desk.seat("chat-1", self.row["id"], title="Shop test")

    async def resolve(self, host):
        self.asked.append(host)
        return NAMES.get(host, [])

    def call(self, action, **body):
        return asyncio.run(self.desk.api(self.seat, action, body))

    def gate(self, *addresses, tool="fetch", **more):
        return self.call("gate", tool=tool, call="call-1", use="mcp", addresses=[{"text": text} for text in addresses], **more)

    def rows(self):
        rows = self.desk.journal(self.row["id"]).view()["rows"][::-1]
        return [{key: row.get(key) for key in ("who", "tool", "method", "target", "result", "rule")} for row in rows]


@pytest.fixture
def place(tmp_path):
    made = []

    def make(**fields):
        made.append(Place(tmp_path, **fields))
        return made[-1]
    yield make
    for one in made:
        one.desk.close()


# The gate --------------------------------------------------------------------------------------------
def test_an_address_inside_passes_and_one_outside_is_refused_in_words(place):
    here = place()
    assert here.gate("https://www.example.com/a")["allow"] is True
    refused = here.gate("https://www.example.com/", "https://evil.test/x")
    assert refused["allow"] is False
    assert "https://evil.test/x is outside" in refused["reason"] and "*.example.com" in refused["reason"]
    assert "Settings -> Bug bounty" in refused["reason"]
    assert [row["kind"] for row in refused["verdicts"]] == ["target", "outside"]
    assert here.rows() == [{"who": "agent", "tool": "fetch", "method": None, "target": "https://evil.test/x", "result": "refused", "rule": None}]


def test_what_is_under_an_excluded_name_is_refused_by_that_line(place):
    here = place()
    refused = here.gate("https://db.admin.example.com/")
    assert refused["allow"] is False and "excluded" in refused["reason"] and '"admin.example.com"' in refused["reason"]
    assert "An excluded name closes everything under it" in here.desk.rules("chat-1")


def test_the_refusal_names_the_line_that_decided(place):
    here = place()
    for address, line in (("https://admin.example.com/", "admin.example.com"), ("https://shared.example.com/", "93.184.216.99"),
                          ("https://example.com/admin/users", "https://example.com/admin")):
        refused = here.gate(address)
        assert refused["allow"] is False and "excluded" in refused["reason"] and line in refused["reason"]
    assert [row["rule"] for row in here.rows()] == ["admin.example.com", "93.184.216.99", "https://example.com/admin"]
    assert "192.168.1.1" in here.gate("https://rebind.example.com/")["reason"]
    assert "every program reads" in here.gate("https://evil.test\\@example.com/")["reason"]


def test_a_name_the_program_has_nothing_to_do_with_is_not_even_looked_up(place):
    """The name of a host can carry what somebody wants to leak: a lookup would send it."""
    here = place(exclusions=["admin.example.com"], helpers=["pypi.org"])
    here.gate("https://secret-words.evil.test/")
    here.gate("https://admin.example.com/")
    assert here.asked == []
    here.gate("https://www.example.com/")
    assert here.asked == ["www.example.com"]


def test_the_names_of_one_call_are_looked_up_together(place):
    """A command that names a hundred hosts must not wait for each lookup in turn."""
    here, under_way = place(), []

    async def slow(host):
        under_way.append(host)
        here.most = max(getattr(here, "most", 0), len(under_way))
        await asyncio.sleep(0.01)
        under_way.remove(host)
        return [PUBLIC]
    here.desk.resolve = slow
    told = here.gate(*(f"https://a{number}.example.com/" for number in range(60)), "https://evil.test/")
    assert here.most >= 10 and [row["kind"] for row in told["verdicts"]] == ["target"] * 60 + ["outside"]


def test_a_name_is_looked_up_once_in_a_while(place):
    here = place()

    async def twice():
        for _ in range(3):
            await here.desk.api(here.seat, "gate", {"tool": "fetch", "call": "c", "use": "mcp", "addresses": [{"text": "https://www.example.com/"}]})
    asyncio.run(twice())
    assert here.asked == ["www.example.com"]


def test_who_did_it_is_written_down(place):
    here = place()
    here.gate("https://evil.test/", agent="Scout")
    here.desk.seat("chat-1", here.row["id"], title="Shop test", block="Recon")
    here.gate("https://evil.test/")
    here.gate("https://evil.test/", agent="Scout")
    assert [row["who"] for row in here.rows()] == ["subagent: Scout", "scheme: Recon", "scheme: Recon, subagent: Scout"]


# Nothing to go by ---------------------------------------------------------------------------------------
def test_an_empty_and_a_broken_program_let_nothing_through(place, tmp_path):
    here = place()
    here.programs.rows[0]["targets"] = []  # as a hand in the file could leave it
    here.programs.read_rules()
    for address in ("https://www.example.com/", "https://pypi.org/", "https://evil.test/"):
        refused = here.gate(address)
        assert refused["allow"] is False and "no targets" in refused["reason"]
    here.programs.path.write_text("{ broken", encoding="utf-8")
    here.programs.load()
    refused = here.gate("https://www.example.com/")
    assert refused["allow"] is False and "cannot be read" in refused["reason"]
    assert here.call("check", method="GET", url="https://www.example.com/")["allow"] is False


def test_a_program_the_user_switched_off_holds_nobody(place):
    here = place()
    here.programs.switch(here.row["id"], False)
    assert here.gate("https://evil.test/") == {"allow": True, "free": True}
    here.programs.switch(here.row["id"], True)
    assert here.gate("https://evil.test/")["allow"] is False
    here.mode = False  # the whole mode off
    assert here.gate("https://evil.test/")["allow"] is True
    assert here.call("check", method="POST", url="https://evil.test/")["allow"] is True


def test_nothing_goes_while_the_journal_cannot_be_written(place):
    here = place()
    here.desk.journal(here.row["id"]).failed = "OSError: the disk is full"
    refused = here.gate("https://www.example.com/")
    assert refused["allow"] is False and "journal" in refused["reason"] and "disk is full" in refused["reason"]


# A request of the network server --------------------------------------------------------------------------
def test_a_request_gets_the_programs_headers_and_leaves_a_line(place):
    here = place(headers=[{"name": "X-Bug-Bounty", "value": "me"}], user_agent="tester/1.0")

    async def work():
        told = await here.desk.api(here.seat, "check", {"method": "POST", "url": "https://www.example.com/login?token=abc123secret", "tool": "http_request"})
        assert told["allow"] and told["kind"] == "target"
        assert told["headers"] == {"X-Bug-Bounty": "me", "User-Agent": "tester/1.0"}
        await here.desk.api(here.seat, "done", {"id": told["id"], "status": 302})
        helper = await here.desk.api(here.seat, "check", {"method": "GET", "url": "https://pypi.org/simple/", "tool": "http_request"})
        assert helper["allow"] and helper["kind"] == "helper" and helper["headers"] == {}
        await here.desk.api(here.seat, "done", {"id": helper["id"], "status": "timeout"})
    asyncio.run(work())
    assert here.rows() == [
        {"who": "agent", "tool": "http_request", "method": "POST", "target": "https://www.example.com/login?token=***", "result": "302", "rule": "*.example.com"},
        {"who": "agent", "tool": "http_request", "method": "GET", "target": "https://pypi.org/simple/", "result": "timeout", "rule": "pypi.org"}]


@pytest.mark.parametrize("method, allowed", [("GET", True), ("HEAD", True), ("POST", False), ("PUT", False), ("DELETE", False), ("OPTIONS", False)])
def test_a_helper_is_only_read(place, method, allowed):
    here = place()
    told = here.call("check", method=method, url="https://pypi.org/legacy/", tool="http_request")
    assert told["allow"] is allowed
    if not allowed:
        assert "only be read" in told["reason"] and here.rows()[-1]["result"] == "refused"


def test_a_redirect_out_of_the_program_is_said_as_one(place):
    here = place()
    told = here.call("check", method="GET", url="https://evil.test/in", hop="https://www.example.com/out", tool="http_request")
    assert told["allow"] is False and "redirect" in told["reason"] and "https://evil.test/in" in told["reason"]


def test_a_private_network_the_program_names_is_reached_and_its_address_told(place):
    here = place(targets=["*.corp.example", "10.0.0.0/8"], exclusions=[])
    told = here.call("check", method="GET", url="https://git.corp.example/", tool="http_request")
    assert told["allow"] and told["addresses"] == ["10.0.0.5"]


def test_a_lookup_of_a_target_named_with_a_port_is_a_lookup_of_the_target(place):
    here = place(targets=["www.example.com:8443"], exclusions=[])
    assert here.call("check", method="DNS", url="www.example.com", tool="dns_lookup")["allow"] is True
    assert here.call("check", method="TCP", url="www.example.com:443", tool="check_internet")["allow"] is False


def test_a_host_in_trouble_waits_for_the_users_word(place):
    here = place(rate=1000, burst=1000)

    async def ask(status):
        told = await here.desk.api(here.seat, "check", {"method": "GET", "url": "https://www.example.com/", "tool": "http_request"})
        if told["allow"]:
            await here.desk.api(here.seat, "done", {"id": told["id"], "status": status})
        return told

    async def work():
        here.desk.pace(here.programs.get(here.row["id"])).pause = 0.01
        for _ in range(6):
            assert (await ask(503))["allow"]
        told = await ask(200)
        assert told["allow"] is False and told["asks"] == "www.example.com" and "6 times" in told["reason"]
        gate = await here.desk.api(here.seat, "gate", {"tool": "fetch", "call": "c", "use": "mcp", "addresses": [{"text": "https://www.example.com/"}]})
        assert gate["allow"] and gate["asks"] == [{"host": "www.example.com", "errors": 6}]
        await here.desk.api(here.seat, "resume", {"host": "www.example.com"})
        assert (await ask(200))["allow"]
    asyncio.run(work())


def test_a_long_retry_after_is_said_with_its_time(place):
    here = place()

    async def work():
        told = await here.desk.api(here.seat, "check", {"method": "GET", "url": "https://www.example.com/", "tool": "http_request"})
        await here.desk.api(here.seat, "done", {"id": told["id"], "status": 429, "retry_after": 900})
        return await here.desk.api(here.seat, "check", {"method": "GET", "url": "https://www.example.com/", "tool": "http_request"})
    told = asyncio.run(work())
    assert told["allow"] is False and ("900 s" in told["reason"] or "899 s" in told["reason"])


# Connections of the relay ------------------------------------------------------------------------------------
def test_a_connection_is_told_where_to_go_and_who_asked(place):
    here = place()

    async def work():
        await here.desk.api(here.seat, "gate", {"tool": "browser_navigate", "call": "c9", "use": "browser", "agent": "Scout",
                                                "addresses": [{"text": "https://www.example.com/"}]})
        let_in = await here.desk.admit(here.seat, "browser", "www.example.com:443")
        assert [str(ip) for ip in let_in.addresses] == [PUBLIC] and let_in.host == "www.example.com" and let_in.port == 443
        let_in.finish("connected")
        with pytest.raises(PermissionError) as refused:
            await here.desk.admit(here.seat, "browser", "evil.test:443")
        assert "outside" in str(refused.value)
        # What the relay refused during the call is told to whoever made it, once.
        told = await here.desk.api(here.seat, "ended", {"call": "c9", "use": "browser"})
        assert "evil.test:443" in told["note"]
        assert (await here.desk.api(here.seat, "ended", {"call": "c9", "use": "browser"}))["note"] == ""
        late = await here.desk.admit(here.seat, "browser", "www.example.com:443")  # a page still at work after the call
        late.finish("connected")
    asyncio.run(work())
    assert here.rows() == [
        {"who": "subagent: Scout", "tool": "browser_navigate", "method": "CONNECT", "target": "www.example.com:443", "result": "connected", "rule": "*.example.com"},
        {"who": "subagent: Scout", "tool": "browser_navigate", "method": "CONNECT", "target": "evil.test:443", "result": "refused", "rule": None},
        {"who": None, "tool": "browser", "method": "CONNECT", "target": "www.example.com:443", "result": "connected", "rule": "*.example.com"}]


def test_many_refusals_are_told_shortly(place):
    """A page asks for a dozen hosts of others (counters, fonts): the reason once, then their names, and
    not again with every page."""
    here = place()

    async def load(use, *hosts):
        for host in hosts:
            with pytest.raises(Refused):
                await here.desk.admit(here.seat, use, f"{host}:443")
        return (await here.desk.api(here.seat, "ended", {"call": "c1", "use": use}))["note"]

    async def work():
        note = await load("browser", *(f"cdn{number}.test" for number in range(12)), "cdn1.test")
        assert note.count("is outside the program") == 1 and "cdn0.test:443 is outside" in note
        assert note.count("cdn1.test:443") == 1 and "cdn8.test:443" in note and "3 more" in note and len(note) < 900
        assert await load("browser", "cdn1.test", "cdn11.test") == ""
        assert "cdn50.test:443 is outside" in await load("browser", "cdn1.test", "cdn50.test")
        # A command that tries the same address again is told again: all it saw is "403".
        assert "evil.test" in await load("console", "evil.test") and "evil.test" in await load("console", "evil.test")
    asyncio.run(work())


def test_what_the_browser_asks_by_itself_is_not_told(place):
    """Chrome asks its maker for the time, for updates and for accounts, whatever page is open. A page may
    need the same hosts (a sign-in with Google): then the agent hears of it."""
    here = place()

    async def load(tool, *hosts):
        await here.desk.api(here.seat, "gate", {"tool": tool, "call": "c1", "use": "browser", "addresses": []})
        for host in hosts:
            with pytest.raises(Refused):
                await here.desk.admit(here.seat, "browser", f"{host}:443")
        return (await here.desk.api(here.seat, "ended", {"call": "c1", "use": "browser"}))["note"]

    async def work():
        assert await load("browser_init", "accounts.google.com", "clients2.google.com", "edge.microsoft.com", "leanpage.invalid") == ""
        assert here.rows()[-1]["target"] == "edge.microsoft.com:443"  # a name that cannot exist is not even written down
        assert here.desk.journal(here.row["id"]).view()["rows"][0]["note"] == "browser"
        assert "accounts.google.com:443 is outside" in await load("browser_navigate", "accounts.google.com", "leanpage.invalid")
        assert "evil.test:443 is outside" in await load("browser_init", "evil.test")
    asyncio.run(work())


def test_a_way_out_of_the_calls_own_is_refused_and_written_down(place):
    here = place()
    refused = here.gate("https://www.example.com/", proxy="HTTPS_PROXY")
    assert refused["allow"] is False and "HTTPS_PROXY" in refused["reason"] and "the app picks the way out" in refused["reason"]
    assert here.rows()[-1]["target"] == "https://www.example.com" and here.rows()[-1]["result"] == "refused"
    here.programs.switch(here.row["id"], False)
    assert here.gate("https://www.example.com/", proxy="HTTPS_PROXY")["allow"] is True


def test_a_tunnel_to_a_site_with_an_excluded_page_is_open_and_a_plain_request_to_the_page_is_not(place):
    here = place()

    async def work():
        (await here.desk.admit(here.seat, "console", "example.com:443")).finish("connected")
        with pytest.raises(PermissionError, match="excluded"):
            await here.desk.admit(here.seat, "console", "http://example.com:443/admin", method="GET")
        plain = await here.desk.admit(here.seat, "console", "http://example.com/shop", method="GET")
        assert plain.port == 80
        plain.finish("200")
    asyncio.run(work())


def test_the_network_servers_own_connection_is_not_counted_twice(place):
    here = place()

    async def work():
        told = await here.desk.api(here.seat, "check", {"method": "GET", "url": "https://www.example.com/a", "tool": "http_request"})
        (await here.desk.admit(here.seat, "network", "www.example.com:443")).finish("connected")
        await here.desk.api(here.seat, "done", {"id": told["id"], "status": 200})
        # With no request announced, a connection there is one like any other.
        (await here.desk.admit(here.seat, "network", "www.example.com:443")).finish("connected")
    asyncio.run(work())
    assert [(row["method"], row["result"]) for row in here.rows()] == [("GET", "200"), ("CONNECT", "connected")]


def test_this_computer_is_let_through_without_a_line(place):
    here = place()

    async def work():
        own = await here.desk.admit(here.seat, "console", "127.0.0.1:3000")
        assert own.own and [str(ip) for ip in own.addresses] == ["127.0.0.1"]
        own.finish("connected")
    asyncio.run(work())
    assert here.gate("http://localhost:3000/")["allow"] is True and here.rows() == []


def test_tunnels_keep_to_the_rate(place):
    here = place(rate=50, burst=2)

    async def work():
        import time
        started = time.monotonic()
        for _ in range(12):
            (await here.desk.admit(here.seat, "browser", "www.example.com:443")).leave()
        targets = time.monotonic() - started
        started = time.monotonic()
        for _ in range(12):  # a package index is not the one to be spared
            (await here.desk.admit(here.seat, "console", "pypi.org:443")).leave()
        return targets, time.monotonic() - started
    targets, helpers = asyncio.run(work())
    assert targets >= 0.19 and helpers < 0.15


# The rules as the agent reads them ---------------------------------------------------------------------------
def test_the_agent_reads_which_machines_it_may_work_from(place):
    here = place()
    assert "machine" not in here.desk.rules("chat-1")
    here.programs.save({**here.programs.get(here.row["id"]), "machines": [{"id": "m-0a1b2c3d", "name": "kali-vps"}]})
    assert "kali-vps" in here.desk.rules("chat-1") and "machine_run" in here.desk.rules("chat-1")


def test_the_agent_can_read_the_rules_and_search_them(place):
    here = place(targets=["*.example.com", *(f"shop{number}.example.org" for number in range(300))], automation="forbidden",
                 forbidden="No load tests.\nNo password guessing.", headers=[{"name": "X-Bug-Bounty", "value": "me"}], rate=2)
    text = here.desk.rules("chat-1")
    for piece in ("Example", "*.example.com", "admin.example.com", "pypi.org", "No load tests.", "X-Bug-Bounty: me", "2 requests a second", "scanners"):
        assert piece in text, piece
    assert "shop299.example.org" not in text and "query" in text and len(text) < 9000
    assert "shop299.example.org" in here.desk.rules("chat-1", "shop299")
    here.programs.switch(here.row["id"], False)
    assert "switched off" in here.desk.rules("chat-1")
    assert "no program" in here.desk.rules("another chat")
