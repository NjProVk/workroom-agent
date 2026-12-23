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
AGENT = "show:"


def shape(url) -> tuple:
    """An address without what is one thing's own: its numbers and its question."""
    parts = urlsplit(url)
    return parts.scheme, parts.netloc, "".join("0" if letter.isdigit() else letter for letter in parts.path).replace("00", "0").replace("00", "0").rstrip("/")


class Run:
    def __init__(self, session, identifier, send_input):
        self.session, self.agent, self.send_input = session, AGENT + str(identifier), send_input
        self.tab, self.files, self.removers = None, {}, []

    @property
    def page(self):
        tab = self.session.tabs.get(self.tab)
        if tab is None:
            raise ValueError("The tab of this action was closed")
        return tab.page

    async def open(self):
        async with self.session.turn.of(self.agent):
            await self.session.use(await self.session.browser.new_page())
            self.tab = self.session.active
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

    async def shown(self, area):
        """A picture of the place for the person's question; its tab comes to the front for that moment."""
        session, page = self.session, self.page
        with suppress(Exception):
            async with asyncio.timeout(4), session.turn.of(self.agent):
                before = session.front
                await page.send("Page.bringToFront")
                try:
                    return await points.picture(page, area, PICTURE)
                finally:
                    if before in session.tabs and before != self.tab:
                        await session.tabs[before].page.send("Page.bringToFront")
        return ""

    async def marks(self, place):
        """A place the person has just pointed at, with all it can be found by later."""
        return await ask(self.page, "marks", place)

    async def dialog(self, accept):
        await self.session.tabs[self.tab].handle(bool(accept))

    async def seek(self, step, wait=0, date=None, risky="", picture=True):
        """Looks until the element is surely there or the time is over: a page takes a while to come."""
        end = asyncio.get_running_loop().time() + min(15, float(wait))
        while True:
            dialog = self.session.tabs[self.tab].dialog if self.tab in self.session.tabs else None
            if dialog is not None:
                return {"state": "dialog", "text": str(dialog[1].get("message") or "")[:1000], "kind": dialog[1].get("type")}
            found = None
            with suppress(Exception):  # between two pages there is nobody to ask
                found = await ask(self.page, "seek", step, date, risky)
                state = await points.ask(self.page, "state")
            if found and found["state"] == "sure" and state["ready"]:
                break
            if asyncio.get_running_loop().time() > end:
                found = found or {"state": "none"}
                break
            await asyncio.sleep(0.15)
        area = found.pop("area", None)
        if found["state"] != "sure" or found.get("risky"):
            area = area or await ask(self.page, "window")
            found["picture"] = await self.shown(area) if picture and area else ""
        return found

    async def act(self, step, value=None, place=None):
        """One step. {"ok"} says that it was done, not that it brought what it should: check() does."""
        page, do, place = self.page, step["do"], place or step.get("place")
        self.before = {"url": (await points.ask(page, "state"))["url"], "files": set(self.files), "tabs": {target["targetId"] for target in await self.session.targets()}}
        if do == "open":
            return await self.go(step["url"])
        kept = step.get("value") or {}
        if (step.get("secret") or kept.get("secret") or kept.get("kind") == "secret") and urlsplit(self.before["url"]).netloc != urlsplit(step["url"]).netloc:
            return {"ok": False, "why": "site"}  # a password is for the site it was shown on
        if do in {"back", "forward", "refresh"}:
            await self.history(do)
        elif do in {"type", "choose"}:
            return await self.fill(page, step, place, value or {})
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

    async def fill(self, page, step, place, value):
        if place.get("kind") == "choice":
            chosen = await ask(page, "option", place, value.get("text", ""), value.get("date"))
            if chosen is None:
                return {"ok": False, "why": "option"}
            await ask(page, "choose", place, chosen)
            return {"ok": True}
        words, way = str(value.get("text", "")), await ask(page, "ready", place)
        if way in {"gone", "disabled"}:
            return {"ok": False, "why": way}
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
            if shape(state["url"]) == shape(wanted["url"]) and (state["url"] != before["url"] or shape(wanted["url"]) == shape(before["url"])):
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
