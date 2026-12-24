"""What a person does in the app's browser panel, written down as steps to be done again ("show it once",
Settings -> Browser).

Runs beside browser_server.py, through which all of the person's input goes, so nothing is put into the page to spy on
it. A step is what was done and where: the element by the marks it can be found by later (show_probe.js), never by a
point of the screen. Typing is one step, with the field's last word. A password, a code or a card's number is not
written down: the step says what kind it was and has a salted print, by which the app sees whether it is one of the
user's own secrets."""
from __future__ import annotations

import asyncio
from contextlib import suppress
import hashlib
import hmac
from pathlib import Path
import time
from urllib.parse import urlsplit

if __package__:
    from . import browser_points as points
else:
    import browser_points as points

SHOW = "(" + Path(__file__).with_name("show_probe.js").read_text(encoding="utf-8").strip() + f")({points.PROBE})"
STEPS = 200
THUMB = 420
EFFECT = 2.5   # how long a click is watched for what it brings
WRITES = {"POST", "PUT", "PATCH", "DELETE"}
ALONE = {"Enter", "Escape"}  # keys that do something by themselves; the others move about in a field


async def ask(line, name, *arguments):
    return (await points.evaluate(line, name, *arguments, probe=SHOW)).get("value")


class Recorder:
    def __init__(self, session, salt):
        self.session, self.salt = session, str(salt).encode()
        self.steps, self.field, self.watching, self.look = [], None, None, None  # field: the one being written in
        self.missed = 0  # what the person did while the page answered nobody, and no step says so

    def add(self, do, **more):
        step = {"n": len(self.steps) + 1, "do": do, "at": round(time.time(), 1), "effect": {}, **more}
        if len(self.steps) < STEPS:
            self.steps.append(step)
        return step

    async def begin(self, page):
        """The page it begins on is the first step."""
        state = await points.ask(page, "state")
        self.add("open", url=state["url"], title=state["title"])

    async def end(self, page):
        with suppress(Exception):
            await self.commit(page)
        await self.settle()

    async def settle(self):
        """What the last click brought is known by now, or no longer waited for: another step begins."""
        watching, self.watching = self.watching, None
        if watching is not None:
            await self.look()
            watching.cancel()
            with suppress(asyncio.CancelledError, Exception):
                await watching

    async def commit(self, page):
        """The field that was written in becomes a step, if it says something else than before."""
        field, self.field = self.field, None
        if field is None:
            return
        now = await ask(page, "holds", field["place"]) or field.get("said")  # a list that led to another page has said it before
        if now is None or (now.get("value") == field["before"] if "value" in now else not now.get("filled")):
            return
        place = field["place"]
        if now.get("secret"):
            value = await ask(page, "raw", place)
            self.add("type", place=place, url=place["url"], secret=now["secret"], print=hmac.new(self.salt, value.encode(), hashlib.sha256).hexdigest())
            return
        found = {key: now[key] for key in ("text", "option", "date") if key in now}
        step = self.add("choose" if place["kind"] == "choice" else "type", place=place, url=place["url"], **found)
        if place["kind"] == "choice":  # a list may lead to another page by itself
            step["effect"] = field.get("effect", {})

    async def before(self, page, kind, arguments):
        """The step an input makes, told by the page as it is before that input."""
        if kind == "click" and int(arguments.get("count", 1)) < 2:
            await self.settle()
            place = await ask(page, "pressed", float(arguments["x"]), float(arguments["y"]))
            if place is None or (self.field and place["path"] == self.field["place"]["path"]):
                return
            await self.commit(page)
            area, plain = place.pop("area"), place.pop("plain")
            if place["kind"] in {"text", "choice"}:
                await self.write_in(page, place)
            elif not plain:  # a click on nothing in particular is no step
                step = self.add("check" if place["kind"] == "check" else "click", place=place, url=place["url"])
                if area:
                    with suppress(Exception):
                        step["image"] = await points.picture(page, area, THUMB)
                await self.watch(page, step["effect"], place["url"])
        elif kind in {"text", "key"}:
            key = arguments.get("key")
            if key == "Tab":
                await self.commit(page)
            elif key in ALONE and not (self.field and self.field["place"]["kind"] == "choice"):
                await self.settle()
                place = self.field["place"] if self.field else await ask(page, "focused")
                await self.commit(page)
                url = place["url"] if place else (await points.ask(page, "state"))["url"]
                await self.watch(page, self.add("key", key=key, place=place, url=url)["effect"], url)
            elif self.field is None:
                place = await ask(page, "focused")
                if place:
                    await self.write_in(page, place)
            if self.field and self.field["place"]["kind"] == "choice" and self.watching is None:
                await self.watch(page, self.field.setdefault("effect", {}), self.field["place"]["url"])
        elif kind == "choose":
            await self.settle()
            await self.commit(page)
            await self.write_in(page, {**await ask(page, "marks", arguments["place"]), "kind": "choice"})
            await self.watch(page, self.field.setdefault("effect", {}), self.field["place"]["url"])
        elif kind == "release":
            await self.commit(page)  # a slider that was dragged says its value; any other drag cannot be done again
        elif kind in {"navigate", "history", "tab", "new_tab", "close"}:
            await self.settle()
            if page is not None:
                with suppress(Exception):
                    await self.commit(page)

    async def write_in(self, page, place):
        now = await ask(page, "holds", place)
        self.field = {"place": place, "before": (now or {}).get("value", "")}

    async def after(self, page, kind, arguments, opener=None):
        """The steps that are known once they are done."""
        last = self.steps[-1] if self.steps else None
        if kind == "navigate":
            state = await points.ask(page, "state")
            self.add("open", url=state["url"], title=state["title"])
        elif kind == "history":
            self.add(str(arguments.get("direction") or "refresh"))
        elif kind == "new_tab":
            self.add("new_tab")
        elif kind == "tab":
            state = await points.ask(page, "state")
            self.add("tab", url=state["url"], title=state["title"], opened=bool(opener))
        elif kind == "press":
            place = await ask(page, "pressed", float(arguments["x"]), float(arguments["y"]))
            if place and place["kind"] == "text":
                await self.write_in(page, place)
        elif kind in {"click", "key", "choose"}:
            if self.field and self.field["place"]["kind"] == "choice":
                said = await ask(page, "holds", self.field["place"])
                if said and said.get("value") != self.field["before"]:
                    self.field["said"] = said
                if kind == "choose":
                    await self.commit(page)
            elif last and last["do"] == "check" and kind == "click" and "on" not in last:
                last["on"] = bool((await ask(page, "holds", last["place"]) or {}).get("on"))

    async def watch(self, page, effect, url):
        """From before the input on: whether the page goes elsewhere, a file comes, a tab opens, something is sent."""
        cdp, before = page._cdp, {target["targetId"] for target in await self.session.targets()}

        def file(event):
            effect["download"] = str(event.get("suggestedFilename") or "file")[:200]

        def sent(event):
            request = event.get("request") or {}
            if request.get("method") in WRITES and event.get("type") not in {"Ping", "Preflight"}:
                effect.setdefault("sends", f"{request['method']} {urlsplit(request.get('url') or '').path}"[:200])
        removers = [cdp.on("Browser.downloadWillBegin", file), cdp.on("Network.requestWillBeSent", sent, page.session_id)]

        async def look():
            with suppress(Exception):  # between two pages there is nobody to ask, and a tab may be gone
                state = await points.ask(page, "state")
                if not points.same_page(state["url"], url):
                    effect.update(url=state["url"], title=state["title"])
                if any(target["targetId"] not in before and target.get("openerId") == page.target_id for target in await self.session.targets()):
                    effect["opens"] = True
        self.look = look
        self.watching = asyncio.ensure_future(self.watched(removers))

    async def watched(self, removers):
        try:
            end = asyncio.get_running_loop().time() + EFFECT
            while asyncio.get_running_loop().time() < end:
                await asyncio.sleep(0.08)
                await self.look()
        finally:
            for remove in removers:
                remove()
