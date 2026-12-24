"""Launch a browser-mcp server (the bundled copy or the user's own) with a tab for each agent of the
chat (browser_tabs.py), the user's proxy and, with the app's Browser panel on, an authenticated
local view relay.

Runs under the browser server's original Python interpreter. The original Session
owns the browser: GUI and MCP operate the very same pages, cookies and dialogs.
No original browser source or MCP configuration is modified.
"""
from __future__ import annotations

import argparse
import asyncio
from contextlib import suppress
import concurrent.futures
import importlib.util
import json
import os
from pathlib import Path
import secrets
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

if __package__:
    from . import browser_points as points
    from . import page_record, page_replay
    from .browser_tabs import PERSON, Own, with_proxy, with_tabs
else:  # run as a script: its own folder is on the path
    import browser_points as points
    import page_record
    import page_replay
    from browser_tabs import PERSON, Own, with_proxy, with_tabs


INPUT = {"click", "move", "scroll", "text", "key", "press", "drag", "release", "choose"}
DRAG_POINTS = 200
QUICK = INPUT | points.QUICK
KEYS = {"Enter": 13, "Tab": 9, "Backspace": 8, "Escape": 27, "ArrowLeft": 37, "ArrowRight": 39, "ArrowUp": 38,
        "ArrowDown": 40, "Delete": 46, "Home": 36, "End": 35, "PageUp": 33, "PageDown": 34, " ": 32}
# Input must answer quickly; a page that hangs should not hold the user's next click for long.
INPUT_TIMEOUT, ACTION_TIMEOUT = 8, 20
PICTURE_TIMEOUT = 4


async def send_input(page, kind, arguments):
    if kind in {"press", "drag", "release"}:
        # The user drags in the view: the button goes down, the pointer passes each position the
        # user's pointer passed with the button held, and the button comes up where it was let go.
        rows = list(arguments.get("points") or [])[-DRAG_POINTS:] if kind == "drag" else [arguments]
        points = [(float(row["x"]), float(row["y"])) for row in rows]
        held = {"button": "left", "buttons": 1}
        if kind == "press":
            x, y = points[0]
            await page.send("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": x, "y": y, "button": "none"})
            await page.send("Input.dispatchMouseEvent", {"type": "mousePressed", "x": x, "y": y, **held, "clickCount": 1})
        elif kind == "drag":
            for x, y in points:
                await page.send("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": x, "y": y, **held})
        else:
            x, y = points[0]
            await page.send("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": x, "y": y, **held})
            await page.send("Input.dispatchMouseEvent", {"type": "mouseReleased", "x": x, "y": y, "button": "left",
                                                         "buttons": 0, "clickCount": 1})
        return
    if kind in {"click", "move"}:
        x, y = float(arguments["x"]), float(arguments["y"])
        # Pages react to the pointer arriving first: hover menus, and buttons that only take a
        # click once the pointer is over them.
        await page.send("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": x, "y": y, "button": "none"})
        if kind == "move":
            return
        count = max(1, min(3, int(arguments.get("count", 1))))
        for event in ("mousePressed", "mouseReleased"):
            await page.send("Input.dispatchMouseEvent", {"type": event, "x": x, "y": y, "button": "left",
                                                         "buttons": 1 if event == "mousePressed" else 0, "clickCount": count})
    elif kind == "scroll":
        await page.send("Input.dispatchMouseEvent", {"type": "mouseWheel", "x": float(arguments.get("x", 0)),
            "y": float(arguments.get("y", 0)), "deltaX": float(arguments.get("dx", 0)), "deltaY": float(arguments.get("dy", 0))})
    elif kind == "text":
        await page.send("Input.insertText", {"text": str(arguments.get("text", ""))[:20000]})
    elif kind == "key":
        key = arguments.get("key")
        if key not in KEYS:
            raise ValueError("Unsupported browser key")
        for event in ("keyDown", "keyUp"):
            await page.send("Input.dispatchKeyEvent", {"type": event, "key": key, "windowsVirtualKeyCode": KEYS[key],
                                                     "nativeVirtualKeyCode": KEYS[key], "modifiers": int(arguments.get("modifiers", 0)) & 15})


def embedded_session(base, registry):
    """The browser server's own Session, run inside the app: no window of its own (the app's
    Browser panel shows the pages), and the app's relay finds it in registry."""

    class Session(with_proxy(base)):
        def __init__(self):
            super().__init__()
            self.settings["headless"] = True
            registry.update(session=self, loop=asyncio.get_running_loop())

        async def initialize(self, *positional, **kwargs):
            # The embedded GUI view replaces a separate visible Chromium window.
            asked = positional[1] if len(positional) >= 2 else kwargs.get("headless", False)
            if len(positional) >= 2:
                positional = (*positional[:1], True, *positional[2:])
            else:
                kwargs["headless"] = True
            result = await super().initialize(*positional, **kwargs)
            if isinstance(result, dict) and asked is False:
                # Said, so that the agent does not take "headless": true for a broken argument.
                result["window"] = ("This browser has no window of its own: the app shows its pages in its "
                                    "Browser panel, where the user sees them and can click and type. "
                                    "headless=false changes nothing here.")
            return result

    return Session


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--server", required=True)
    args, remaining = parser.parse_known_args()
    source = Path(args.server).resolve()
    sys.path.insert(0, str(source.parent))
    specification = importlib.util.spec_from_file_location("desktop_original_browser", source)
    original = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(original)
    sys.argv = [str(source), *remaining]
    tabbed = with_tabs(original.Session)
    if not os.environ.get("AGENT_SIM_GUI_BROWSER_MANIFEST"):
        # Settings -> Browser: no panel in the app, the browser has a window of its own.
        shown = with_proxy(tabbed)
        original.Session = lambda: Own(shown())
        original.main()
        return
    registry = {"picked": None, "pictures": {}, "hidden": set(),  # tabs of the app's own, open for a moment
                "recorder": None,  # while the person shows how something is done
                "runs": {}}  # what was shown, being done again: id -> page_replay.Run
    access_token = secrets.token_urlsafe(32)
    manifest = Path(os.environ["AGENT_SIM_GUI_BROWSER_MANIFEST"])
    embedded = embedded_session(tabbed, registry)
    original.Session = lambda: Own(embedded())

    def viewed(session):
        """The tab the panel shows: a subagent's the user picked there, while it is open; else the
        main agent's; else the one that works now."""
        for tab in (registry["picked"], session.current(""), session.active):
            if tab in session.tabs:
                return tab
        return None

    async def picture(session, shown):
        """The tab's picture for the panel and what the page is called; kept for while another tab is in front."""
        page = session.tabs[shown].page
        try:
            data = await asyncio.wait_for(page.send("Page.captureScreenshot", {
                "format": "jpeg", "quality": 65, "captureBeyondViewport": False}), PICTURE_TIMEOUT)
        except TimeoutError:
            if shown in registry["pictures"]:
                return  # an agent brought its own tab to the front in the middle of it: the last one does
            raise
        viewport = await page.evaluate("({width:innerWidth,height:innerHeight,url:location.href,title:document.title})")
        registry["pictures"][shown] = {"image": "data:image/jpeg;base64," + data["data"], "active": shown, **viewport}

    async def noted(what, *arguments):
        """The recorder's part of an input. Whatever goes wrong with it, the person's click arrives all the same."""
        if registry["recorder"] is not None:
            recorder = registry["recorder"]
            try:
                async with asyncio.timeout(4):
                    await getattr(recorder, what)(*arguments)
            except Exception:
                recorder.missed += what == "before" and arguments[1] in {"click", "text", "key", "choose"}

    async def record(kind, arguments):
        session, recorder = registry["session"], registry["recorder"]
        if kind == "record_start":
            shown = viewed(session) if session.browser is not None else None
            if shown is None:
                raise ValueError("No open tab")
            async with session.turn.of(session.owner(shown, await session.targets())):
                await session.lend(shown)
            registry.update(picked=shown, recorder=page_record.Recorder(session, arguments.get("salt")))
            await registry["recorder"].begin(session.tabs[shown].page)
        elif kind == "record_stop" and recorder is not None:
            tab = viewed(session) if session.browser is not None else None
            if tab in session.tabs:
                await noted("end", session.tabs[tab].page)
            registry["recorder"] = None
            if session.browser is not None:
                async with session.turn.of(PERSON):
                    await session.give_back(tab)
                registry["picked"] = tab if tab != session.current("") else None  # the page they worked in stays before them
        recorder = recorder or registry["recorder"]
        return {"on": registry["recorder"] is not None, "steps": recorder.steps if recorder else [], "missed": recorder.missed if recorder else 0}

    async def replay(kind, arguments):
        """A step of an action that was shown once (page_replay.py), in its own tab."""
        session, runs, identifier = registry["session"], registry["runs"], str(arguments.pop("id"))
        if session.browser is None:
            raise ValueError("The browser is not running")
        if kind == "replay_open":
            runs[identifier] = page_replay.Run(session, identifier, send_input)
            await runs[identifier].open()
            return {"tab": runs[identifier].tab}
        run = runs.pop(identifier, None) if kind == "replay_close" else runs.get(identifier)
        if run is None:
            if kind == "replay_close":
                return {}
            raise ValueError("This action is not running")
        if kind == "replay_show":
            registry["picked"] = run.tab  # in the panel from now on
            return {}
        work = {"replay_marks": run.marks, "replay_dialog": run.dialog, "replay_seek": run.seek, "replay_act": run.act, "replay_check": lambda step, next=None: run.check(step, next), "replay_close": run.close}[kind]
        return await work(**arguments) or {}

    async def action(kind, arguments):
        session = registry["session"]
        if kind == "close":
            async with session.turn.of(""):
                await session.close()
            return {"available": True, "connected": False, "tabs": []}
        if kind == "state" and session.browser is None:
            return {"connected": False, "available": True, "tabs": []}
        if kind == "frame":
            if session.browser is None:
                return {"connected": False, "available": True, "tabs": []}
            # Passive frame capture does not wait for an agent's long navigation/tool lock.
            shown = viewed(session)
            if shown is None:
                return {"connected": False, "available": True, "tabs": []}
            targets = [target for target in await session.targets() if target["targetId"] not in registry["hidden"]]
            pictures = registry["pictures"]
            for closed in pictures.keys() - {target["targetId"] for target in targets}:
                del pictures[closed]
            # Chrome draws no new picture of a still page behind another tab, and asking for one hangs.
            # The browser free, the tab comes to the front; an agent at work, its last picture does.
            if shown != session.front and session.lock.locked() and shown not in pictures and session.front in session.tabs:
                shown = session.front
            if shown == session.front:
                await picture(session, shown)
            elif not session.lock.locked():
                async with session.turn.of(session.owner(shown, targets)):
                    await session.tabs[shown].page.send("Page.bringToFront")
                    session.front = shown
                    await picture(session, shown)
            if shown not in pictures:  # its tab is still being opened by the agent at work
                return {"connected": False, "available": True, "tabs": []}
            tabs = [{"id": target["targetId"], "title": target["title"], "url": target["url"],
                     "agent": session.owner(target["targetId"], targets)} for target in targets]
            places = arguments.get("places")  # what the user marked, or is about to
            marked = {"places": await points.where(session.tabs[shown].page, places)} if places else {}
            if registry["recorder"] is not None:
                marked["recording"] = len(registry["recorder"].steps)
            return {"connected": True, "tabs": tabs, **pictures[shown], **marked}
        if kind.startswith("replay_"):
            return await replay(kind, arguments)
        if kind in {"record_start", "record_take", "record_stop"}:
            return await record(kind, arguments)
        if kind in QUICK or kind == "point_again":
            # The user's input goes straight to the page: waiting for the agent's lock (held for a
            # whole navigation or wait) lost clicks, and every later click queued behind them.
            if session.browser is None:
                raise ValueError("The browser is not running")
            shown = viewed(session)
            if shown is None:
                raise ValueError("No open tab")
            if kind == "point_again":
                return await points.again(session, shown, arguments["pages"], registry["hidden"])
            if kind in points.QUICK:
                return await points.quick(session.tabs[shown].page, kind, arguments)
            page = session.tabs[shown].page
            if kind == "click":
                # An opened list is a window of the browser's own, in no picture: the panel shows its choices itself.
                choices = await page_record.ask(page, "list", float(arguments["x"]), float(arguments["y"]))
                if choices:
                    return {"connected": True, "active": shown, "choices": choices}
            await noted("before", page, kind, arguments)
            if kind == "choose":
                if not await page_record.ask(page, "choose", arguments["place"], str(arguments.get("value"))):
                    raise ValueError("This list has changed: open it again")
            else:
                await send_input(page, kind, arguments)
            await noted("after", page, kind, arguments)
            return {"connected": True, "active": shown}
        # What the user does in the panel is done in the tab it shows, as the agent whose tab it is.
        wanted = None if kind == "new_tab" or session.browser is None else \
            str(arguments["id"]) if kind == "tab" else viewed(session)
        targets = await session.targets() if wanted else []
        agent = session.owner(wanted, targets) if wanted else PERSON if kind == "new_tab" and session.lent else ""
        left = viewed(session) if session.browser is not None else None
        await noted("before", session.tabs[left].page if left in session.tabs else None, kind, arguments)
        async with session.turn.of(agent):
            await session.ensure()
            if wanted and wanted != session.active:
                await session.switch(wanted)
            registry["picked"] = session.active if agent else None
            if kind == "tab" and session.lent:
                await session.lend(session.active)
                registry["picked"] = session.active
            if kind == "navigate":
                url = str(arguments.get("url", ""))
                if urlsplit(url).scheme not in {"http", "https", "about", "file"}:
                    raise ValueError("Use an HTTP(S), file or about URL")
                await session.navigate(url)
            elif kind == "new_tab":
                await session.use(await session.browser.new_page())
            elif kind == "history":
                direction = arguments.get("direction", "refresh")
                if direction == "refresh":
                    await session.page.send("Page.reload")
                else:
                    history = await session.page.send("Page.getNavigationHistory")
                    index = history["currentIndex"] + (-1 if direction == "back" else 1)
                    if 0 <= index < len(history["entries"]):
                        await session.page.send("Page.navigateToHistoryEntry", {"entryId": history["entries"][index]["id"]})
            elif kind == "dialog":
                await session.tab.handle(bool(arguments.get("accept")), str(arguments.get("text", "")))
            elif kind not in {"state", "init", "tab"}:
                raise ValueError("Unknown browser action")
            opened = any(target["targetId"] == wanted and target.get("openerId") == left for target in targets)
            await noted("after", session.page, kind, arguments, opened)
            return {"connected": True, "active": session.active}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def do_POST(self):
            if self.headers.get("Authorization") != "Bearer " + access_token:
                self.send_error(403)
                return
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= 400000:
                    raise ValueError("Invalid relay request size")
                command = json.loads(self.rfile.read(size))
                if not registry.get("loop"):
                    result = {"available": True, "connected": False, "starting": True}
                else:
                    future = asyncio.run_coroutine_threadsafe(action(command["action"], command.get("args", {})), registry["loop"])
                    try:
                        result = future.result(timeout=INPUT_TIMEOUT if command["action"] in QUICK else ACTION_TIMEOUT)
                    except concurrent.futures.TimeoutError:
                        future.cancel()
                        raise ValueError("Browser action timed out")
                body = json.dumps({"result": result, "error": None}).encode("utf-8")
            except Exception as exc:
                body = json.dumps({"result": None, "error": str(exc)}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass

    relay = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=relay.serve_forever, daemon=True).start()
    manifest.parent.mkdir(parents=True, exist_ok=True)
    temporary = manifest.with_suffix(".tmp")
    temporary.write_text(json.dumps({"port": relay.server_port, "token": access_token, "pid": os.getpid()}), encoding="utf-8")
    temporary.replace(manifest)
    try:
        original.main()
    finally:
        manifest.unlink(missing_ok=True)
        relay.shutdown()
        relay.server_close()


if __name__ == "__main__":
    main()
