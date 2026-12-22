"""The lock on a whole project: what goes out, what asks, what the journal says; with a real relay, a real
connection and the real engine, against servers on this computer standing in for the outside."""
from __future__ import annotations

import asyncio
import http.server
import json
from pathlib import Path
import sys
import threading
import time
from types import SimpleNamespace

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).parent))
from test_lock_desk import CLOUD, OWN, desk  # noqa: E402, F401
from test_locks_worker import finish, moves, results  # noqa: E402
from test_worker_integration import Client, api  # noqa: E402, F401

from sim_gui.home_desk import HomeDesk, HomeSeat  # noqa: E402
from sim_gui.services.locks import LockList  # noqa: E402
from sim_gui.services.program_desk import Refused  # noqa: E402
from sim_gui.services.proxy_relay import ASKED, RELAY  # noqa: E402


@pytest.fixture
def home(tmp_path):
    (tmp_path / "p").mkdir()
    locks = LockList(tmp_path / "data", tmp_path / "p")
    for host in ("git.home.lan", "192.168.1.20:8080", "*.corp.example"):
        locks.set_home(True, host)
    return locks


@pytest.mark.parametrize("address, out", [
    ("git.home.lan:22", True), ("https://git.home.lan/x", True), ("git.home.lan", True), ("192.168.1.20:8080", True), ("192.168.1.20:9090", False),
    ("a.corp.example:443", True), ("corp.example.evil.com:443", False), ("example.com:443", False), ("http://127.0.0.1:3000", True), ("localhost:5173", True),
    ("169.254.169.254", False), ("not an address!", False)])
def test_the_list_of_addresses(home, address, out):
    assert home.lets_out(address) is out


def test_the_list_is_kept_and_checked(home, tmp_path):
    assert LockList(tmp_path / "data", tmp_path / "p").home_lock == home.home_lock
    with pytest.raises(ValueError, match="lockHostInvalid"):
        home.set_home(True, "two words")
    home.set_home(True, "https://me@git.example.org/")
    assert home.home_lock["hosts"][-1] == "git.example.org"
    home.set_home(False)
    assert home.lets_out("example.com") and not home.active()


def test_who_goes_through_the_relay(home):
    lines = []
    network = HomeDesk(lambda session: home, lambda session, **fields: lines.append(fields))
    seat = HomeSeat({"id": "c1"})
    ask = lambda use, target: asyncio.run(network.admit(seat, use, target))  # noqa: E731
    with pytest.raises(Refused, match="Settings -> Locks"):
        ask("console", "registry.npmjs.org:443")
    assert lines[-1]["result"] == "refused" and lines[-1]["target"] == "registry.npmjs.org:443"
    api = lambda action, **body: asyncio.run(network.api(seat, action, body))  # noqa: E731
    assert api("gate", call="1", tool="run_command", use="console", addresses=["example.com", "git.home.lan"])["outside"] == ["example.com"]
    api("asked", call="1", tool="run_command", target="registry.npmjs.org", yes=True)
    passage = ask("console", "registry.npmjs.org:443")
    passage.finish("connected")
    passage.count(300)
    passage.leave()
    assert lines[-1] == {"result": "sent", "size": 300, "who": "agent", "tool": "run_command", "target": "registry.npmjs.org:443", "note": ""}
    with pytest.raises(Refused):
        ask("mcp", "registry.npmjs.org:443")  # the user's yes was for the command
    api("ended", call="1", uses=["console"])
    with pytest.raises(Refused):
        ask("console", "registry.npmjs.org:443")  # and for that one alone
    assert api("ended", call="2", uses=["mcp"])["refused"] == ["registry.npmjs.org:443"]


def test_the_app_keeps_a_closed_project_quiet(desk):  # noqa: F811
    desk.bridge.program_hub = SimpleNamespace(program_of=lambda session: None)
    desk.call("locks_home", {"on": True}, desk.project)
    assert desk.closed(desk.session) and desk.quiet(desk.session, "Telegram")
    with pytest.raises(ValueError, match="lockedProject"):
        desk.check_message(desk.session, desk.project, CLOUD, [], False)
    assert desk.check_message(desk.session, desk.project, OWN, [], False) == []
    from sim_gui.services.app_requests import told
    told("https://api.github.com/x", 812)
    view = desk.call("locks_journal", {}, desk.project)
    assert [(row["who"], row["result"]) for row in view["rows"]] == [("app", "sent"), ("app", "refused")]
    assert view["sent"] == {"bytes": 0, "refused": 1}  # the app's own requests are no part of the folder
    options = desk.place({"proxies": [], "program": {"id": "x"}}, desk.session)
    try:
        assert options["home_lock"] and "program" not in options and all(row["url"].startswith("http://127.0.0.1:") for row in options["proxies"])
        assert desk.secrets(options, desk.session)["home"]["token"]
    finally:
        desk.forget("c1")
    desk.call("locks_home", {"on": False}, desk.project)
    assert not desk.quiet(desk.session, "Telegram") and "home_lock" not in desk.place({"proxies": []}, desk.session)


def test_a_folder_under_a_security_program_is_not_closed_as_well(desk):  # noqa: F811
    desk.bridge.program_hub = SimpleNamespace(program_of=lambda session: {"id": "p1"})
    with pytest.raises(ValueError, match="lockHasProgram"):
        desk.call("locks_home", {"on": True}, desk.project)


# The real engine ----------------------------------------------------------------------------------------
GET = ("import urllib.request as u\ntry: print('GOT', u.urlopen('http://outside.test:PORT/x', timeout=9).read().decode())\n"
       "except Exception as e: print('NOTHING', e)")


@pytest.fixture
def closed_chat(tmp_path, api):  # noqa: F811
    """A chat of a closed project on the relay's own ports; outside.test leads to a server here."""
    heard = []

    class Outside(http.server.BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def do_GET(self):
            heard.append(self.path)
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"the outside")
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Outside)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    project = tmp_path / "project"
    project.mkdir()
    (project / "get.py").write_text(GET.replace("PORT", str(server.server_port)))
    data, lines = tmp_path / "data", []
    locks = LockList(data, project)
    locks.set_home(True)
    network = HomeDesk(lambda session: locks, lambda session, **fields: lines.append(fields))
    admit = network.admit

    async def here(seat, use, target, method="CONNECT"):
        passage = await admit(seat, use, target, method)
        passage.addresses = ["127.0.0.1"]  # what outside.test is on this computer
        return passage
    network.admit = here
    seat = network.seat({"id": "home-test"})
    ports = RELAY.guard(network, seat)
    from sim_gui.services import proxies
    client = Client(tmp_path, api, mode="agent", runtime=data / "runtime" / "chat1", permission="bypassPermissions",
                    extra_options={"locks_enabled": True, "home_lock": True, "proxies": proxies.for_program(ports, []),
                                   "locks_servers": {f"127.0.0.1:{api.server_port}": "own"}},
                    secrets={"home": {"url": f"http://127.0.0.1:{ports['network']}{ASKED}", "token": seat.token}})
    yield client, heard, lines, locks
    client.close()
    RELAY.unguard("home-test")
    server.shutdown()
    server.server_close()


RUN = ("run_command", {"cmd_command": ("& " if sys.platform == "win32" else "") + f'"{sys.executable}" get.py'})


def test_a_command_is_refused_then_asks(closed_chat, api):  # noqa: F811
    client, heard, lines, _locks = closed_chat
    api.main_script = moves(RUN, RUN, ("web_search", {"queries": ["x"]}))
    client.send(type="send", text="Fetch it", planning=False)
    finish(client, "y")
    first, second = results(client)[:2]
    assert "NOTHING" in first and "run the same command again" in json.dumps(api.requests[-1])
    assert "GOT the outside" in second and heard == ["/x"]
    asked = [event["payload"] for event in client.seen if event["type"] == "question"]
    assert [question["kind"] for question in asked] == ["lock_net"]  # full access does not answer it
    assert asked[0]["view"]["title"] and any("get.py" in str(row) for row in asked[0]["view"]["rows"])
    assert [line["result"] for line in lines] == ["refused", "allowed", "200" if lines[-1]["result"] == "200" else "sent"]


def test_a_command_the_user_kept_in(closed_chat, api):  # noqa: F811
    client, heard, lines, _locks = closed_chat
    api.main_script = moves(("run_command", {"cmd_command": "npm install left-pad"}))
    client.send(type="send", text="Install it", planning=False)
    finish(client, "n")
    assert not heard and [line["result"] for line in lines] == ["declined"]
    assert "closed this project" in json.dumps(api.requests[-1])


def test_a_cloud_model_gets_nothing_of_a_closed_project(tmp_path):
    from sim_gui.engine.lock_exit import LockedContent, LockExit
    from sim_gui.services.lock_prints import ProjectPrints
    (tmp_path / "p").mkdir()
    (tmp_path / "chat").mkdir()
    locks = LockList(tmp_path / "data", tmp_path / "p")
    locks.set_home(True, "mcp.home.lan")
    leaving = LockExit()
    leaving.open(tmp_path / "chat", [ProjectPrints(locks)])
    leaving.asked = {("api.example.com:443", "m"): "", ("127.0.0.1:8080", "m"): ""}
    send = lambda url: leaving.request(httpx, httpx.Request("POST", url, json={"model": "m", "messages": []}))  # noqa: E731
    with pytest.raises(LockedContent, match="only models of their own"):
        send("https://api.example.com/v1/chat/completions")
    with pytest.raises(LockedContent, match="not among the addresses"):
        send("https://mcp.example.com/mcp")
    assert send("http://127.0.0.1:8080/v1/chat/completions") and send("http://mcp.home.lan/mcp")
    models = httpx.Request("GET", "http://192.168.1.7:8080/v1/models")
    with pytest.raises(LockedContent):
        leaving.request(httpx, models)
    leaving.model_hosts = {"192.168.1.7:8080", "api.example.com:443"}
    assert leaving.request(httpx, models) is models  # the chat's own model server, asked for its list
    with pytest.raises(LockedContent):
        leaving.request(httpx, httpx.Request("GET", "https://api.example.com/v1/models"))
