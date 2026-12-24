"""The steps a person showed once, done again in a tab of their own ("show it once", Settings -> Browser).

Runs beside browser_server.py. No model and no points of the screen: each step's element is looked for by its marks
(show_probe.js), pressed only when it is surely the same, and what came of it is held against what came when it was
shown. What to do when it is not the same is for the app to ask (sim_gui/shown_hub.py); nothing is decided here.

A run's tab belongs to an agent of its own (browser_tabs.py), so the chat's agent neither sees it nor waits for it."""
from __future__ import annotations

import asyncio
from contextlib import suppress
import os
from pathlib import Path
from urllib.parse import urlsplit

if __package__:
    from . import browser_points as points
    from .page_record import ask
else:
    import browser_points as points
    from page_record import ask

PICTURE = 900
SETTLED = 2.5  # how long an unknown site stands before it is asked about: a sign-in may only lead through it
AGENT = "show:"


def shape(url) -> tuple:
    """An address without what is one thing's own: its numbers and its question."""
    parts = urlsplit(url)
    return parts.scheme, parts.netloc, "".join("0" if letter.isdigit() else letter for letter in parts.path).replace("00", "0").replace("00", "0").rstrip("/")


def site(url) -> str:
    """Whose page an address is: how it is reached and the host's name (services/shown.py says it the same way)."""
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc.rpartition('@')[2]}".lower()


def known(url, step, sites) -> bool:
    """Whether a step may be done there: on the site it was shown on, or on one the person has said yes to since."""
    allowed = sites if sites is not None else [site(step["url"])] if step.get("url") else []
    return not allowed or site(url) in allowed


class Run:
    def __init__(self, session, identifier, send_input):
        self.session, self.agent, self.send_input = session, AGENT + str(identifier), send_input
        self.tab, self.tabs, self.files, self.removers = None, [], {}, []

    @property
    def page(self):
        tab = self.session.tabs.get(self.tab)
        if tab is None and any(one in self.session.tabs for one in self.tabs):  # a window that closed itself: back to where it came from
            self.tab = next(one for one in reversed(self.tabs) if one in self.session.tabs)
            tab = self.session.tabs[self.tab]
        if tab is None:
            raise ValueError("The tab of this action was closed")
        return tab.page

    async def open(self):
        async with self.session.turn.of(self.agent):
            await self.session.use(await self.session.browser.new_page())
            self.tab = self.session.active
            self.tabs.append(self.tab)
        cdp = self.page._cdp

        def begins(event):
            self.files[event["guid"]] = {"name": str(event.get("suggestedFilename") or "file"), "frame": event.get("frameId"), "state": "inProgress", "path": ""}

        def moves(event):
            file = self.files.get(event["guid"])
            if file:
                file.update(state=event.get("state"), path=event.get("filePath") or file["path"])
        self.removers = [cdp.on("Browser.downloadWillBegin", begins), cdp.on("Browser.downloadProgress", moves)]

    async def close(self):
        for remove in self.removers:
            remove()
        async with self.session.turn.of(self.agent):
            await self.session.leave(ended=True)

    async def shown(self, area, about=None):
        """A picture of the place for the person's question; its tab comes to the front for that moment."""
        session, page = self.session, self.page
        with suppress(Exception):
            async with asyncio.timeout(4), session.turn.of(self.agent):
                before = session.front
                await page.send("Page.bringToFront")
                try:
                    return await points.picture(page, area, PICTURE, about)
                finally:
                    if before in session.tabs and before != self.tab:
                        await session.tabs[before].page.send("Page.bringToFront")
        return ""

    async def marks(self, place):
        """A place the person has just pointed at, with all it can be found by later."""
        return await ask(self.page, "marks", place)

    async def dialog(self, accept):
        await self.session.tabs[self.tab].handle(bool(accept))

    async def seek(self, step, wait=0, date=None, risky="", picture=True, sites=None):
        """Looks until the element is surely there or the time is over: a page takes a while to come. sites: where the
        step may be done; on any other site nothing is looked for."""
        clock, strange = asyncio.get_running_loop().time, None
        end = clock() + min(15, float(wait))
        while True:
            dialog = self.session.tabs[self.tab].dialog if self.tab in self.session.tabs else None
            if dialog is not None:
                return {"state": "dialog", "text": str(dialog[1].get("message") or "")[:1000], "kind": dialog[1].get("type")}
            found, url = None, ""
            with suppress(Exception):  # between two pages there is nobody to ask
                state = await points.ask(self.page, "state")
                url = state["url"]
                if known(url, step, sites):
                    strange, found = None, await ask(self.page, "seek", step, date, risky)
                elif urlsplit(url).scheme in {"http", "https", "file"}:
                    strange = strange or clock()
                    if clock() > min(end, strange + SETTLED):
                        found = {"state": "site"}
            if found and (found["state"] == "site" or found["state"] == "sure" and state["ready"]):
                break
            if clock() > end:
                found = found or {"state": "none"}
                break
            await asyncio.sleep(0.15)
        area, about = found.pop("area", None), found.pop("about", None)
        if found["state"] != "sure" or found.get("risky"):
            area = area or await ask(self.page, "window")
            found["picture"] = await self.shown(area, about) if picture and area else ""
        return {**found, "url": url}

    async def act(self, step, value=None, place=None, sites=None):
        """One step. {"ok"} says that it was done, not that it brought what it should: check() does."""
        page, do, place = self.page, step["do"], place or step.get("place")
        self.before = {"url": (await points.ask(page, "state"))["url"], "files": set(self.files), "tabs": {target["targetId"] for target in await self.session.targets()}}
        if do == "open":
            return await self.go(step["url"])
        if do == "tab":
            return await self.turn_to(step["url"])
        if do not in {"back", "forward", "refresh"} and not known(self.before["url"], step, sites):
            return {"ok": False, "why": "site", "url": self.before["url"]}
        if do in {"back", "forward", "refresh"}:
            await self.history(do)
        elif do in {"type", "choose"}:
            return await self.fill(page, step, place, value or {}, sites)
        elif do == "key":
            if place:
                await ask(page, "ready", place)
            await self.send_input(page, "key", {"key": step["key"]})
        elif do in {"click", "check"}:
            spot = await ask(page, "spot", place)
            if "why" in spot:
                return {"ok": False, **spot}
            if do != "check" or (await ask(page, "holds", place) or {}).get("on") != step.get("on"):
                await self.send_input(page, "click", spot)
        else:
            return {"ok": False, "why": "unknown"}
        return {"ok": True}

    async def turn_to(self, url):
        """To the tab that opened, where check() already is, or back to an earlier one of this run."""
        if shape(self.before["url"]) != shape(url):
            for tab in [one for one in self.tabs if one != self.tab]:
                with suppress(Exception):
                    if tab in self.session.tabs and shape((await points.ask(self.session.tabs[tab].page, "state"))["url"]) == shape(url):
                        async with self.session.turn.of(self.agent):
                            await self.session.switch(tab)
                            self.tab = tab
                        break
        return {"ok": True}  # should it be another page after all, the next step does not find its place there

    async def go(self, url):
        problem = self.session.file_problem(url)
        if problem or urlsplit(url).scheme not in {"http", "https", "file"}:
            return {"ok": False, "why": "address"}
        try:
            await self.page.goto(url, wait_until=self.session.wait_until, allow_file=True)
        except Exception as exc:
            return {"ok": False, "why": "address", "text": f"{type(exc).__name__}: {exc}"[:200]}
        return {"ok": True}

    async def history(self, direction):
        if direction == "refresh":
            await self.page.send("Page.reload")
            return
        history = await self.page.send("Page.getNavigationHistory")
        index = history["currentIndex"] + (-1 if direction == "back" else 1)
        if 0 <= index < len(history["entries"]):
            await self.page.send("Page.navigateToHistoryEntry", {"entryId": history["entries"][index]["id"]})

    async def fill(self, page, step, place, value, sites):
        if place.get("kind") == "choice":
            chosen = await ask(page, "option", place, value.get("text", ""), value.get("date"))
            if chosen is None:
                return {"ok": False, "why": "option"}
            await ask(page, "choose", place, chosen)
            return {"ok": True}
        words, way = str(value.get("text", "")), await ask(page, "ready", place)
        if way in {"gone", "disabled"}:
            return {"ok": False, "why": way}
        url = (await points.ask(page, "state"))["url"]
        if not known(url, step, sites):  # it went elsewhere this very moment
            return {"ok": False, "why": "site", "url": url}
        if way == "set":
            await ask(page, "put", place, words)
        elif words:
            await self.send_input(page, "text", {"text": words})
        else:
            await self.send_input(page, "key", {"key": "Delete"})
        await asyncio.sleep(0.05)
        now = await ask(page, "raw", place)
        # A field may write a number its own way (12 000,00): the same letters and digits are the same words.
        same = [[letter for letter in text.casefold() if letter.isalnum()] for text in (now, words)]
        return {"ok": True} if now == words or same[0] == same[1] else {"ok": False, "why": "value"}

    async def check(self, step, after=None):
        """Whether the step brought what it brought when it was shown: a file, a tab, another page. after: the next
        step, whose place on a page of another address says as much."""
        wanted, before = step.get("effect") or {}, self.before
        if wanted.get("opens"):
            for target in await self.session.targets():
                if target["targetId"] not in before["tabs"] and target.get("openerId") == self.tab:
                    async with self.session.turn.of(self.agent):
                        await self.session.switch(target["targetId"])
                        self.tab = target["targetId"]
                        self.tabs.append(self.tab)
                    before["tabs"].add(target["targetId"])
                    break
            else:
                return {"done": False, "why": "opens"}
        if wanted.get("download"):
            return await self.arrived(before)
        state = await points.ask(self.page, "state")
        told = {"url": state["url"], "title": state["title"]}
        if not state["ready"]:
            return {"done": False, "why": "loading", **told}
        if step["do"] == "open":
            return {"done": True, **told}
        if wanted.get("url") and not wanted.get("opens"):
            # also: the same page where the person has said the site is now.
            if any(shape(state["url"]) == shape(url) and (state["url"] != before["url"] or shape(url) == shape(before["url"])) for url in [wanted["url"], *step.get("also", [])]):
                return {"done": True, **told}
            if state["url"] != before["url"] and after and after.get("place") and (await ask(self.page, "seek", after, None, ""))["state"] == "sure":
                return {"done": True, **told}
            return {"done": False, "why": "page", **told}
        return {"done": True, **told}

    async def arrived(self, before):
        new = [file for guid, file in self.files.items() if guid not in before["files"]]
        if not new:
            return {"done": False, "why": "file"}
        file = new[-1]
        if file["state"] == "canceled":
            return {"done": False, "why": "file", "failed": True}
        if file["state"] != "completed":
            return {"done": False, "why": "loading"}
        path = Path(file["path"]) if file["path"] else self.newest(file["name"])
        if path is None or not path.is_file():
            return {"done": False, "why": "loading"}
        return {"done": True, "download": {"name": file["name"], "path": str(path), "size": path.stat().st_size}}

    def newest(self, name):
        """Chrome that does not say where it put a file: the newest one of that name, "(1)" and all."""
        stem, suffix = os.path.splitext(name)
        found = [path for path in Path(self.session.download_dir).glob("*" + suffix) if path.stem.startswith(stem)]
        return max(found, key=lambda path: path.stat().st_mtime, default=None)
