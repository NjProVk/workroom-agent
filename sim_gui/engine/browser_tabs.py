"""A tab of its own for each agent of a chat, in the chat's one browser.

A browser-mcp server keeps one current tab, and nearly every tool works in it. The main agent and its
subagents share the server, so one's page used to go from under another between two calls. Here the
session remembers the current tab of each: a call names its agent (the engine adds it beside the
arguments, in _meta: sim_gui/services/browser.py), and for that call the agent's tab is the current
one. Calls still run one after another. Cookies and sign-ins are the browser's: common to all.

Runs in the browser server's own Python beside its code: nothing of the app is imported here.
"""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager, suppress
import os

AGENT = "workroom/agent"  # in a call's _meta: the subagent that makes it (none: the main agent)
PERSON = "show:you"  # whoever records their own steps: the tab is theirs meanwhile, not the agent's
RECORDS = "The user is recording their own steps in this browser: it stays as it is until they stop. You may work in a tab of your own."
DONE = "workroom/done"    # with browser_close: the subagent has ended, the app closes its tabs


def serving():
    """The MCP call being served; None outside of one (the app's own view, the server's end)."""
    try:
        from mcp.server.lowlevel.server import request_ctx
        return request_ctx.get()
    except (ImportError, LookupError):
        return None


def call_meta():
    """The _meta of the MCP call being served; {} outside of one."""
    return getattr(getattr(serving(), "meta", None), "model_extra", None) or {}


class Turn(asyncio.Lock):
    """The session's lock: whoever takes it finds its own tab as the current one."""

    def __init__(self, session):
        super().__init__()
        self.session = session

    async def __aenter__(self):
        await self.acquire()
        self.session.take(str(call_meta().get(AGENT) or "")[:64])

    @asynccontextmanager
    async def of(self, agent):
        await self.acquire()
        try:
            self.session.take(agent)
            yield
        finally:
            self.release()


def one_picture_at_a_time(page):
    """For a picture of a part of a page Chrome moves the page under its camera and back. Another picture begun meanwhile
    (the app's panel asks for one every second) takes that for how the page stands and leaves it so: from then on every
    picture shows the page shifted."""
    send, camera = page.send, asyncio.Lock()

    async def in_turn(method, *arguments, **named):
        if method != "Page.captureScreenshot":
            return await send(method, *arguments, **named)
        async with camera:
            return await send(method, *arguments, **named)
    page.send = in_turn


def with_tabs(base):
    """The browser server's Session with a current tab for each agent."""

    class Session(base):
        def __init__(self):
            super().__init__()
            self.lock = self.turn = Turn(self)
            self.agent = ""    # whose tab is the current one now; "" is the main agent
            self.others = {}   # agent -> (its current tab, what it captures of the network) meanwhile
            self.owners = {}   # tab -> its agent
            self.front = None  # the tab Chrome shows
            self.lent = {}     # a tab the person records in -> the agent it is taken from
            self.left = {}     # an ended subagent -> the address it was at, should it be continued

        def take(self, agent):
            if agent == self.agent:
                return
            self.others[self.agent] = (self.active, self.traffic)
            self.agent = agent
            self.active, traffic = self.others.pop(agent, (None, None))
            self.traffic = traffic or type(self.traffic)()
            self._dialog_changed()

        def current(self, agent):
            """An agent's current tab, whoever works now."""
            return self.active if agent == self.agent else self.others.get(agent, (None,))[0]

        def owner(self, tab, targets):
            """Whose tab it is; a window a page opened is its opener's."""
            openers = {target["targetId"]: target.get("openerId") for target in targets}
            seen = set()
            while tab and tab not in self.owners and tab not in seen:
                seen.add(tab)
                tab = openers.get(tab)
            return self.owners.get(tab, "")

        async def own_targets(self):
            targets = await self.targets()
            return [target for target in targets if self.owner(target["targetId"], targets) == self.agent]

        async def use(self, page):
            if page.target_id not in self.tabs:
                one_picture_at_a_time(page)
            if page.target_id not in self.owners:
                self.owners[page.target_id] = self.agent
                # A tab behind another's still counts as seen: its page goes on drawing and its timers
                # run, so it does not fall asleep under its agent, and the app's panel can show it.
                with suppress(Exception):
                    await page.send("Emulation.setFocusEmulationEnabled", {"enabled": True})
            await super().use(page)
            self.front = self.active

        async def ensure(self):
            if self.browser is not None and self.browser.browser_started:
                with suppress(Exception):  # the browser has just gone: the base starts it anew
                    mine = [target["targetId"] for target in await self.own_targets()]
                    if self.active not in mine:
                        if mine:
                            await self.switch(mine[-1])
                        else:
                            await self.open_tab()
            await super().ensure()
            if self.active != self.front:
                await self.page.send("Page.bringToFront")
                self.front = self.active

        async def lend(self, tab):
            """The tab is the person's from now on; its agent goes on in another, at the same address. Under the lock."""
            targets = await self.targets()
            agent = self.owner(tab, targets)
            if agent == PERSON:
                return
            self.owners[tab], self.lent[tab] = PERSON, agent
            if self.current(agent) != tab:
                return
            address = next((target["url"] for target in targets if target["targetId"] == tab), "")
            if address.startswith(("http://", "https://")):
                self.left[agent] = address
            if agent == self.agent:
                self.take(PERSON)
                self.active = tab
                self._dialog_changed()
            self.others[agent] = (None, self.others[agent][1])

        async def give_back(self, tab):
            """The recording is over: every tab of it is the agent's again, and an agent that needed none meanwhile is where
            it was. Under the lock."""
            agent = next(iter(self.lent.values()), "")
            for one, owner in list(self.owners.items()):
                if owner == PERSON:
                    self.owners[one] = self.lent.get(one, agent)
            self.lent.clear()
            self.take(agent)
            self.others.pop(PERSON, None)
            if self.active is None and tab in self.tabs:
                self.left.pop(agent, None)
                self.active = tab
                self._dialog_changed()

        async def open_tab(self):
            await self.use(await self.browser.new_page())
            address = self.left.pop(self.agent, "")
            if address:
                with suppress(Exception):  # the page may be gone by now: a blank tab then
                    await self.navigate(address)

        async def leave(self, ended=False):
            """The agent's tabs close; the browser stays, with the sign-ins, for the others."""
            agent, mine = self.agent, await self.own_targets()
            address = next((target["url"] for target in mine if target["targetId"] == self.active), "")
            if len(mine) == len(await self.targets()):
                # Chrome may end with its last tab.
                self.take("")
                await self.use(await self.browser.new_page())
                self.take(agent)
            for target in mine:
                tab = self.tabs.pop(target["targetId"], None)
                with suppress(Exception):
                    if tab is None:
                        await self.browser._cdp.send("Target.closeTarget", {"targetId": target["targetId"]})
                    else:
                        tab.dispose()
                        await tab.page.close()
                self.owners.pop(target["targetId"], None)
            self.traffic.reset()
            self.active = None
            self._dialog_changed()
            if ended:
                if address.startswith(("http://", "https://")):
                    self.left[agent] = address
                self.take("")
                self.others.pop(agent, None)

        async def close(self):
            await super().close()
            self.others.clear()
            self.owners.clear()
            self.lent.clear()
            self.front = None

    return Session


class Own:
    """What the tools see of the session: the tabs of the agent that calls, as if they were all there
    is. A subagent neither closes nor restarts the browser the others work in."""

    def __init__(self, session):
        self._session = session

    def __getattr__(self, name):
        return getattr(self._session, name)

    @property
    def settings(self):
        # browser_close forgets the browser's settings: a subagent's, only its copy of them.
        return dict(self._session.settings) if self._session.agent else self._session.settings

    async def targets(self):
        return await self._session.own_targets()

    async def switch(self, target_id):
        if target_id not in {target["targetId"] for target in await self.targets()}:
            raise ValueError(f"Tab not found: {target_id}")
        await self._session.switch(target_id)

    async def initialize(self, *positional, **named):
        session = self._session
        if not (session.agent or session.lent) or session.browser is None or not session.browser.browser_started:
            return await session.initialize(*positional, **named)
        await session.ensure()
        return {"status": "success", "message": "The browser of this chat is already running, and you have a tab of your "
                                                "own in it. Its settings are the main agent's and stay as they are."}

    async def close(self):
        session = self._session
        if session.lent and not session.agent and serving() is not None:
            raise ValueError(RECORDS)
        # Outside a call the server ends: session.agent is only who called last, and the browser goes too.
        if not session.agent or serving() is None:
            await session.close()
        elif session.browser is not None and session.browser.browser_started:
            await session.leave(ended=bool(call_meta().get(DONE)))


def with_proxy(base):
    """The proxy chosen for the browser in Settings -> Proxies (AGENT_SIM_BROWSER_PROXY), wherever the
    agent names none: for the browser, and for pages read without a tab, whether one is open or not."""
    chosen = os.environ.get("AGENT_SIM_BROWSER_PROXY", "")

    class Session(base):
        async def initialize(self, *positional, **named):
            if chosen:
                if positional and not str(positional[0] or "").strip():
                    positional = (chosen, *positional[1:])
                elif not positional and not str(named.get("proxy_string") or "").strip():
                    named["proxy_string"] = chosen
            return await super().initialize(*positional, **named)

        def fetcher(self):
            if chosen and not self.settings.get("proxy_string"):
                self.settings["proxy_string"] = chosen
            return super().fetcher()

    return Session
