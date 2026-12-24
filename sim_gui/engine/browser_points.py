"""The user points at places of a page in the app's browser panel, and the agent changes them ("point and
fix", Settings -> Browser): what is under the pointer, a place described with its picture, and the same
places seen again after the agent's turn.

Runs beside browser_server.py in the browser server's own Python. What an element is and how it is found
again is said by point_probe.js, run in a JavaScript world of its own inside the page; here is what only the
browser's protocol knows (the styles' files and lines, pictures) and the tabs."""
from __future__ import annotations

import asyncio
from contextlib import suppress
import json
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

# In brackets: after "return" its comment of several lines would end the statement.
PROBE = "(" + Path(__file__).with_name("point_probe.js").read_text(encoding="utf-8").strip() + ")"
WORLD = "workroom-points"
QUICK = {"point_look", "point_step", "point_pick"}  # like the user's input, they do not wait for the agent
PICTURE, THUMB = 1200, 480  # the longest side: for the model, and for the chat
RULES = 6
# All that is seen again after a turn, and one page of it: whoever waits is the user.
AGAIN_LIMIT, LOAD_LIMIT, FIND_LIMIT = 10, 4, 2.5


async def world(line):
    """The id of our world in the page's document: Chrome answers with the same one until the page goes."""
    frame = (await line.send("Page.getFrameTree"))["frameTree"]["frame"]["id"]
    return (await line.send("Page.createIsolatedWorld", {"frameId": frame, "worldName": WORLD}))["executionContextId"]


async def evaluate(line, name, *arguments, by_value=True, probe=PROBE):
    call = f"{probe}.{name}({', '.join(map(json.dumps, arguments))})"
    for again in (True, True, False):
        try:
            reply = await line.send("Runtime.evaluate", {"expression": call, "contextId": await world(line), "returnByValue": by_value, "awaitPromise": True})
            break
        except Exception as exc:  # the page went to another between the two requests: that one has a world too
            if not again or "context" not in str(exc):
                raise
            await asyncio.sleep(0.05)
    if "exceptionDetails" in reply:
        detail = reply["exceptionDetails"]
        raise ValueError((detail.get("exception") or {}).get("description") or detail.get("text") or "The page did not answer")
    return reply["result"]


async def ask(line, name, *arguments):
    """The value of one of the probe's functions."""
    return (await evaluate(line, name, *arguments)).get("value")


class Line:
    """A protocol session of our own with a tab: what is switched on in it (the styles, the tree) stays
    off in the one the browser's tools use."""

    def __init__(self, page):
        self.cdp, self.target, self.session = page._cdp, page.target_id, None

    async def __aenter__(self):
        self.session = (await self.cdp.send("Target.attachToTarget", {"targetId": self.target, "flatten": True}))["sessionId"]
        return self

    async def __aexit__(self, *_):
        with suppress(Exception):
            await self.cdp.send("Target.detachFromTarget", {"sessionId": self.session})

    async def send(self, method, params=None):
        return await self.cdp.send(method, params, self.session)

    def on(self, method, callback):
        return self.cdp.on(method, callback, self.session)


def file_of(address):
    """An address as a file of the project is named: without the site."""
    parts = urlsplit(address)
    return parts.path if parts.scheme in {"http", "https"} else address


async def rules(line, node, sheets):
    """The page's own CSS rules for the element, the strongest first, with the file and the line."""
    matched = (await line.send("CSS.getMatchedStylesForNode", {"nodeId": node})).get("matchedCSSRules") or []
    rows = []
    for row in reversed(matched):
        rule = row["rule"]
        if rule.get("origin") != "regular" or rule["selectorList"]["text"].strip() == "*":
            continue
        sheet, style = sheets.get(rule.get("styleSheetId")) or {}, rule["style"]
        file = file_of(sheet.get("sourceURL") or "")
        if sheet.get("ownerNode") and sheet.get("isInline"):
            # A development server puts a file's styles into the page and names the file on the tag.
            with suppress(Exception):
                owner = (await line.send("DOM.describeNode", {"backendNodeId": sheet["ownerNode"]}))["node"].get("attributes") or []
                file = dict(zip(owner[::2], owner[1::2])).get("data-vite-dev-id") or file
        rows.append({"selector": rule["selectorList"]["text"], "file": file, "css": " ".join(str(style.get("cssText") or "").split()),
                     "line": int((style.get("range") or {}).get("startLine", -1)) + int(sheet.get("startLine") or 0) + 1 if "range" in style else 0,
                     "media": ", ".join(media["text"] for media in rule.get("media") or [])})
        if len(rows) == RULES:
            break
    return rows


async def origin(page, reference):
    """Where the element comes from: its CSS rules and, when a framework tells, its source file."""
    found, sheets = {"rules": [], "source": None}, {}
    async with Line(page) as line:
        line.on("CSS.styleSheetAdded", lambda event: sheets.update({event["header"]["styleSheetId"]: event["header"]}))
        element = (await evaluate(line, "find", reference, by_value=False)).get("objectId")
        if element is None:
            return found
        with suppress(Exception):
            await line.send("DOM.enable")
            await line.send("DOM.getDocument", {"depth": 0})
            node = (await line.send("DOM.requestNode", {"objectId": element}))["nodeId"]
            await line.send("CSS.enable")
            found["rules"] = await rules(line, node, sheets)
        with suppress(Exception):
            backend = (await line.send("DOM.describeNode", {"objectId": element}))["node"]["backendNodeId"]
            own = (await line.send("DOM.resolveNode", {"backendNodeId": backend}))["object"]["objectId"]
            said = await line.send("Runtime.callFunctionOn", {"objectId": own, "returnByValue": True,
                                                              "functionDeclaration": f"function() {{ return {PROBE}.source(this) }}"})
            found["source"] = said["result"].get("value")
    return found


async def picture(page, clip, side, about=None):
    """A part of the page without what a person typed there: it goes to a model, to a phone, to a channel. When that cannot
    be covered there is no picture: the callers do without. about: the place in it to draw a line around."""
    scale, hidden = min(1, side / max(clip["width"], clip["height"])), await ask(page, "covers", clip)
    data = await page.send("Page.captureScreenshot", {"format": "jpeg", "quality": 82, "captureBeyondViewport": False, "clip": {**clip, "scale": scale}})
    hidden += [place for place in await ask(page, "covers", clip) if place not in hidden]  # the page may have moved meanwhile
    return "data:image/jpeg;base64," + (await ask(page, "covered", data["data"], clip, hidden, about) if hidden or about else data["data"])


async def pick(page, reference):
    """All that is said of a place the user marked, with its picture; None when it is gone."""
    found = await ask(page, "describe", reference)
    if not found:
        return None
    clip = found.pop("clip")
    found.update(await origin(page, reference))
    with suppress(Exception):  # another tab is in front: the place is described without a picture
        async with asyncio.timeout(3):
            if clip:
                found.update(image=await picture(page, clip, PICTURE), thumb=await picture(page, clip, THUMB))
    return found


async def quick(page, kind, arguments):
    if kind == "point_look":
        return await ask(page, "look", float(arguments["x"]), float(arguments["y"]))
    if kind == "point_step":
        way = arguments.get("way")
        if way not in {"up", "down", "left", "right"}:
            raise ValueError("Unknown direction")
        return await ask(page, "step", arguments["place"], way, bool(arguments.get("still")))
    return await pick(page, arguments["place"])


async def where(page, places):
    """Where the marked places are now, for the picture just taken: a box each, or None."""
    with suppress(Exception):  # the page is on its way to another: the next picture asks again
        async with asyncio.timeout(2):
            return await ask(page, "where", places)
    return [None] * len(places)


# After the agent's turn ------------------------------------------------------------------------------------

def local(url) -> bool:
    """A page of this computer: the user's own work, which may be loaded anew."""
    parts = urlsplit(url)
    host = parts.hostname or ""
    return parts.scheme == "file" or host in {"localhost", "::1", "0.0.0.0"} or host.startswith("127.") or host.endswith(".localhost")


def same_page(one, other) -> bool:
    """The part after # is a place on the page, unless the site keeps its own addresses there."""
    def address(url):
        parts = urlsplit(url)
        return urlunsplit(parts if parts.fragment.startswith(("/", "!")) else parts._replace(fragment=""))
    return address(one) == address(other)


async def settled(page, born, places):
    """Until the new document is there, loaded, and what was marked is drawn in it."""
    loop = asyncio.get_running_loop()
    load, find = loop.time() + LOAD_LIMIT, None
    while True:
        with suppress(Exception):
            state = await ask(page, "state")
            if state["born"] != born and (state["ready"] or loop.time() > load):
                find = find or loop.time() + FIND_LIMIT
                if not await ask(page, "missing", places) or loop.time() > find:
                    break
        if loop.time() > load + FIND_LIMIT:
            break
        await asyncio.sleep(0.1)
    await asyncio.sleep(0.25)  # what comes in with a short movement has arrived


async def seen(page, places):
    rows, back = [], None
    for place in places:
        shown = await ask(page, "show", place)
        back = back or (shown and shown["from"])
        rows.append({"image": await picture(page, shown["clip"], THUMB)} if shown and shown["clip"] else {"missing": True})
    if back:
        await ask(page, "scroll", *back)
    return rows


async def again(session, shown, pages, hidden):
    """The marked places as they look now. pages: [{url, places}]. The page the user has open is loaded anew when
    it is of this computer; another local page is looked at in a tab of its own, kept in `hidden` while it is there.
    Another site's page is only looked at where it is open. A row for each place: {image}, {missing}, or {closed}."""
    found = [[{"closed": True}] * len(row["places"]) for row in pages]
    targets = await session.targets()
    with suppress(TimeoutError):
        async with asyncio.timeout(AGAIN_LIMIT):
            async with session.turn.of(session.owner(shown, targets)):
                await look_again(session, shown, pages, hidden, found)
    return found


async def look_again(session, shown, pages, hidden, found):
    page, spare = session.tabs[shown].page, None
    if session.front != shown:
        await page.send("Page.bringToFront")
        session.front = shown
    try:
        # The open page first: it is the one being looked at.
        state = await ask(page, "state")
        for index in sorted(range(len(pages)), key=lambda index: not same_page(pages[index]["url"], state["url"])):
            url, places = pages[index]["url"], pages[index]["places"]
            with suppress(Exception):  # one page that does not open leaves the others theirs
                if same_page(url, state["url"]):
                    if local(url):
                        await page.send("Page.reload")
                        await settled(page, state["born"], places)
                    found[index] = await seen(page, places)
                elif local(url) and not session.file_problem(url):
                    if urlsplit(url).scheme == "file":
                        await session.allow_downloads(False)
                    if spare is None:
                        spare = await session.browser.new_page()
                        hidden.add(spare.target_id)
                        session.front = None
                        await spare.send("Page.bringToFront")
                    await spare.goto(url, wait_until=session.wait_until, allow_file=True)
                    await settled(spare, None, places)
                    found[index] = await seen(spare, places)
    finally:
        if spare is not None:
            with suppress(Exception):
                await asyncio.shield(spare.close())
            hidden.discard(spare.target_id)
            with suppress(Exception):
                await page.send("Page.bringToFront")
            session.front = shown
