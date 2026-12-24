"""Agents of one chat in one browser: each subagent has a tab of its own, the sign-ins are common
(sim_gui/engine/browser_tabs.py). The browser is real; only the agents are stood in for."""
from __future__ import annotations

import asyncio
import contextvars
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from sim_gui.engine.subagents import CURRENT_SUBAGENT
from sim_gui.services import browser as browser_service
from sim_gui.services import mcp as mcp_service
from sim_gui.services.browser import relay_request
from test_worker_integration import Client, api  # noqa: F401

pytestmark = pytest.mark.skipif("browser" not in mcp_service.bundled_servers(),
                                reason="the browser's own packages are not installed (setup installs them)")


class Site(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_GET(self):
        name = self.path.strip("/") or "home"
        body = (f"<title>{name}</title><h1>page {name}</h1><p>cookies: {self.headers.get('Cookie', '')}</p>"
                f"<button onclick=\"document.title='{name} pressed'\" style='width:300px;height:200px'>Press</button>"
                f"<a id=window href=/{name}-window target=_blank>open</a>").encode()
        self.send_response(200)
        if name == "login":
            self.send_header("Set-Cookie", "who=me; Path=/")
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture
def site():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()
    server.server_close()


class Chat:
    """The chat's MCP manager, called by the main agent ("") or by a subagent."""

    def __init__(self, manager, runtime):
        self.manager, self.runtime = manager, runtime

    async def ask(self, agent, tool, **args):
        raw = self.manager._states["browser"]["tools"][tool]
        context = contextvars.copy_context()
        context.run(CURRENT_SUBAGENT.set, {"id": agent} if agent else None)
        result = await asyncio.create_task(self.manager._proxy("browser", raw).ainvoke(args), context=context)
        text = result if isinstance(result, str) else "\n".join(row.get("text", "") for row in result)
        try:
            return json.loads(text)
        except ValueError:
            return text

    async def at(self, agent):
        return (await self.ask(agent, "browser_execute_js", js_code="document.title"))

    async def tabs(self, agent):
        return [row["title"] for row in (await self.ask(agent, "browser_tabs"))["tabs"]]


@pytest.fixture(params=[True, False], ids=["panel", "own window"])
def chat(tmp_path, monkeypatch, request):
    from agent_sim.mcp_client import client
    from agent_sim.mcp_client.manager import MCPManager
    monkeypatch.setattr(client, "_prepare_mcp_servers", client._prepare_mcp_servers)
    runtime = tmp_path / "runtime"
    browser_service.instrument_mcp(tmp_path, runtime, {"embedded_browser": request.param})
    manager = MCPManager({"browser": mcp_service.bundled_servers()["browser"]}, False)
    monkeypatch.setattr(client, "_global_mcp_client", manager)
    assert manager.submit(manager._restart("browser")).result(90), manager.status()
    chat = Chat(manager, runtime)
    chat.panel = request.param
    asyncio.run(chat.ask("", "browser_init", headless=True))
    yield chat
    manager.close()


def test_agents_that_browse_at_once_stay_on_their_own_pages(chat, site):
    async def browse(agent, page):
        for step in range(4):
            await chat.ask(agent, "browser_navigate", url=f"{site}/{page}{step}")
            assert f"{page}{step}" in str(await chat.at(agent))
            await chat.ask(agent, "browser_click", selector="button")
            assert f"{page}{step} pressed" in str(await chat.at(agent))

    async def run():
        await asyncio.gather(browse("", "main"), browse("one", "first"), browse("two", "second"))
        # Each sees its own tab and no other's, and cannot take another's.
        assert [await chat.tabs(agent) for agent in ("", "one", "two")] == [["main3 pressed"], ["first3 pressed"], ["second3 pressed"]]
        other = (await chat.ask("two", "browser_tabs"))["current_tab_id"]
        assert "Tab not found" in str(await chat.ask("one", "browser_tabs", action="switch", tab_id=other))
        assert "Tab not found" in str(await chat.ask("", "browser_tabs", action="close", tab_id=other))
        assert "second3" in str(await chat.at("two"))
    asyncio.run(run())


def test_a_sign_in_is_common_and_a_window_belongs_to_who_opened_it(chat, site):
    async def run():
        await chat.ask("", "browser_navigate", url=f"{site}/login")
        await chat.ask("one", "browser_navigate", url=f"{site}/inside")
        assert "cookies: who=me" in str(await chat.ask("one", "browser_get_page_content"))
        await chat.ask("one", "browser_execute_js", js_code="document.querySelector('#window').click()")
        await asyncio.sleep(1)
        assert sorted(await chat.tabs("one")) == ["inside", "inside-window"] and await chat.tabs("") == ["login"]
    asyncio.run(run())


def test_a_subagent_neither_closes_nor_restarts_the_browser_of_the_others(chat, site):
    async def run():
        await chat.ask("", "browser_navigate", url=f"{site}/main")
        await chat.ask("one", "browser_navigate", url=f"{site}/first")
        answer = await chat.ask("one", "browser_init", headless=True)
        assert answer["status"] == "success" and "already running" in answer["message"]
        assert "first" in str(await chat.at("one"))
        await chat.ask("one", "browser_close")
        assert "main" in str(await chat.at("")) and await chat.tabs("") == ["main"]
        assert await chat.tabs("one") != ["main"]  # a blank tab of its own again
        # The main agent's close is the browser's, as before.
        await chat.ask("", "browser_close")
        # With none running, a subagent starts it (without a window: a Linux runner has no display).
        assert (await chat.ask("one", "browser_init", headless=True))["status"] == "success"
        await chat.ask("one", "browser_navigate", url=f"{site}/again")
        assert "again" in str(await chat.at("one"))
    asyncio.run(run())


class Ending:
    """The server's session as the server ends: a subagent made the last call."""

    def __init__(self, started):
        self.agent, self.done, self.lent = "one", [], {}
        self.browser = None if started is None else type("Browser", (), {"browser_started": started})()

    async def close(self):
        self.done.append("browser")

    async def leave(self, ended=False):
        self.done.append("tabs")


@pytest.mark.parametrize("started", [True, False, None], ids=["running", "stopped", "closed"])
def test_the_browser_ends_with_its_server_whoever_called_last(started):
    from sim_gui.engine.browser_tabs import Own
    session = Ending(started)
    asyncio.run(Own(session).close())
    assert session.done == ["browser"]


def test_an_ended_subagents_tab_closes_and_one_continued_is_where_it_was(chat, site):
    async def run():
        # Only the subagent browsed: the browser and its sign-ins stay for the main agent.
        await chat.ask("one", "browser_navigate", url=f"{site}/login")
        await chat.ask("one", "browser_navigate", url=f"{site}/first")
        await asyncio.to_thread(browser_service.subagent_ended, "one")
        await chat.ask("", "browser_navigate", url=f"{site}/main")
        assert await chat.tabs("") == ["main"]
        assert "cookies: who=me" in str(await chat.ask("", "browser_get_page_content"))
        if chat.panel:
            assert [tab["title"] for tab in relay_request(chat.runtime)["tabs"]] in (["main"], ["", "main"], ["main", ""])
        assert "first" in str(await chat.at("one"))
        assert "main" in str(await chat.at(""))
    asyncio.run(run())


def test_the_network_is_captured_for_each_agent_apart(chat, site):
    async def run():
        await chat.ask("one", "browser_navigate", url=f"{site}/first", use_network=True)
        await chat.ask("", "browser_navigate", url=f"{site}/main", use_network=True)
        mine = str(await chat.ask("one", "browser_network", action="list"))
        assert "/first" in mine and "/main" not in mine
    asyncio.run(run())


def test_a_page_does_not_fall_asleep_while_another_agent_works(chat, site):
    async def run():
        await chat.ask("one", "browser_navigate", url=f"{site}/first")
        await chat.ask("one", "browser_execute_js", js_code="(() => { window.frames_ = 0; const on = () => { window.frames_++; requestAnimationFrame(on); }; on(); })()")
        await chat.ask("", "browser_navigate", url=f"{site}/main")
        before = await chat.ask("one", "browser_execute_js", js_code="window.frames_")
        await chat.at("")
        await asyncio.sleep(1)
        after = await chat.ask("one", "browser_execute_js", js_code="window.frames_")
        assert after["result"] - before["result"] > 10, (before, after)
    asyncio.run(run())


def test_the_panel_shows_the_main_agents_tab_or_the_one_picked(chat, site):
    if not chat.panel:
        pytest.skip("the browser has a window of its own")

    async def run():
        await chat.ask("", "browser_navigate", url=f"{site}/main")
        await chat.ask("one", "browser_navigate", url=f"{site}/first")
    asyncio.run(run())
    frame = relay_request(chat.runtime)
    assert frame["title"] == "main" and frame["image"].startswith("data:image/jpeg")
    by_agent = {tab["agent"]: tab for tab in frame["tabs"]}
    assert by_agent["one"]["title"] == "first" and by_agent[""]["id"] == frame["active"]
    # A subagent's tab picked in the panel: shown and clicked there, the main agent stays on its own.
    relay_request(chat.runtime, "tab", {"id": by_agent["one"]["id"]})
    frame = relay_request(chat.runtime)
    assert frame["title"] == "first" and frame["active"] == by_agent["one"]["id"]
    asyncio.run(chat.at(""))  # the main agent works meanwhile
    relay_request(chat.runtime, "click", {"x": 100, "y": 200})
    deadline = time.monotonic() + 5
    while relay_request(chat.runtime)["title"] != "first pressed" and time.monotonic() < deadline:
        time.sleep(0.1)
    assert relay_request(chat.runtime)["title"] == "first pressed"
    assert "main" in str(asyncio.run(chat.at(""))) and "pressed" not in str(asyncio.run(chat.at("")))
    relay_request(chat.runtime, "navigate", {"url": f"{site}/elsewhere"})
    assert "elsewhere" in str(asyncio.run(chat.at("one")))
    # The subagent ends: the panel is back at the main agent's tab.
    browser_service.USED["one"] = {"browser"}
    browser_service.subagent_ended("one")
    asyncio.run(chat.at(""))
    assert relay_request(chat.runtime)["title"] == "main"


def test_a_subagent_that_ends_as_the_engine_stops_ends_in_peace(monkeypatch):
    from agent_sim.mcp_client import client
    from agent_sim.mcp_client.manager import MCPManager
    manager = MCPManager({}, False)
    monkeypatch.setattr(client, "_global_mcp_client", manager)
    manager.close()
    deadline = time.monotonic() + 5
    while not manager._loop.is_closed() and time.monotonic() < deadline:
        time.sleep(0.05)
    browser_service.USED["late"] = {"browser"}
    browser_service.subagent_ended("late")
    assert "late" not in browser_service.USED


def test_two_real_subagents_and_the_main_agent_browse_in_one_chat(tmp_path, api, site):  # noqa: F811
    """The whole way: the engine, its subagents at work together, the MCP server, Chrome."""
    api.subagent_scenario, api.child_rounds = True, 3
    done = lambda messages: sum(row.get("role") == "tool" for row in messages)  # noqa: E731

    def child(messages):
        mine = "first" if any("Look at first" in str(row.get("content")) for row in messages) else "second"
        return [("browser_navigate", {"url": f"{site}/{mine}"}), ("browser_click", {"selector": "button"}),
                ("browser_execute_js", {"js_code": "'I am at ' + document.title"})][done(messages)]

    def main(messages):
        return [("browser_navigate", {"url": f"{site}/main"}),
                [("delegate_task", {"task": f"Look at {name}", "name": name, "agent": "general-purpose"}) for name in ("first", "second")],
                None, ("browser_execute_js", {"js_code": "'I am at ' + document.title"})][done(messages)] if done(messages) < 4 else None
    api.child_tool, api.main_script = child, main
    client = Client(tmp_path, api, mode="agent", permission="bypassPermissions", extra_options={
        "subagents_enabled": True, "subagents_allow_mcp": True, "subagents_can_ask": True, "subagents_max_concurrent": 2, "use_mcp": True, "mcp_enabled": ["browser"]})
    try:
        client.send(type="send", text="Look at both pages")
        while (event := client.until({"question", "turn_finished"}, timeout=120))["type"] == "question":
            client.send(type="answer", id=event["payload"]["id"], value="y")
        told = [str(event["payload"]["event"]["payload"].get("content")) for event in client.seen
                if event["type"] == "subagent_event" and event["payload"]["event"]["type"] == "tool_result"]
        # Each pressed the button of its own page and read its own title, side by side.
        assert sorted(text.split("I am at ")[1].split("'")[0].split('"')[0] for text in told if "I am at " in text and "result" in text) \
            == ["first pressed", "second pressed"], told
        deadline = time.monotonic() + 10  # their tabs close once they have ended
        while len(relay_request(client.runtime)["tabs"]) > 1 and time.monotonic() < deadline:
            time.sleep(0.2)
        frame = relay_request(client.runtime)
        assert frame["title"] == "main" and [tab["agent"] for tab in frame["tabs"]] == [""]
    finally:
        client.close()
