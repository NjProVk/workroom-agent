"""Launch a browser-mcp server (the bundled copy or the user's own) with an authenticated local view relay.

Runs under the browser server's original Python interpreter. The original Session
owns the browser: GUI and MCP operate the very same pages, cookies and dialogs.
No original browser source or MCP configuration is modified.
"""
from __future__ import annotations

import argparse
import asyncio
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


INPUT = {"click", "move", "scroll", "text", "key", "press", "drag", "release"}
DRAG_POINTS = 200
KEYS = {"Enter": 13, "Tab": 9, "Backspace": 8, "Escape": 27, "ArrowLeft": 37, "ArrowRight": 39, "ArrowUp": 38,
        "ArrowDown": 40, "Delete": 46, "Home": 36, "End": 35, "PageUp": 33, "PageDown": 34, " ": 32}
# Input must answer quickly; a page that hangs should not hold the user's next click for long.
INPUT_TIMEOUT, ACTION_TIMEOUT = 8, 20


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

    class Session(base):
        def __init__(self):
            super().__init__()
            self.settings["headless"] = True
            registry.update(session=self, loop=asyncio.get_running_loop())

        async def initialize(self, *positional, **kwargs):
            # The proxy chosen for the browser in Settings -> Proxies, when the agent names none.
            chosen = os.environ.get("AGENT_SIM_BROWSER_PROXY", "")
            if chosen:
                if positional and not str(positional[0] or "").strip():
                    positional = (chosen, *positional[1:])
                elif not positional and not str(kwargs.get("proxy_string") or "").strip():
                    kwargs["proxy_string"] = chosen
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
    registry = {}
    access_token = secrets.token_urlsafe(32)
    manifest = Path(os.environ["AGENT_SIM_GUI_BROWSER_MANIFEST"])

    original.Session = embedded_session(original.Session, registry)

    async def action(kind, arguments):
        session = registry["session"]
        if kind == "close":
            async with session.lock:
                await session.close()
            return {"available": True, "connected": False, "tabs": []}
        if kind == "state" and session.browser is None:
            return {"connected": False, "available": True, "tabs": []}
        if kind == "frame":
            if session.browser is None:
                return {"connected": False, "available": True, "tabs": []}
            # Passive frame capture does not wait for an agent's long navigation/tool lock.
            tab = session.tabs.get(session.active)
            if tab is None:
                return {"connected": False, "available": True, "tabs": []}
            data = await tab.page.send("Page.captureScreenshot", {"format": "jpeg", "quality": 65, "captureBeyondViewport": False})
            viewport = await tab.page.evaluate("({width:innerWidth,height:innerHeight,url:location.href,title:document.title})")
            tabs = [{"id": target["targetId"], "title": target["title"], "url": target["url"]} for target in await session.targets()]
            return {"connected": True, "image": "data:image/jpeg;base64," + data["data"], "active": session.active, "tabs": tabs, **viewport}
        if kind in INPUT:
            # The user's input goes straight to the page: waiting for the agent's lock (held for a
            # whole navigation or wait) lost clicks, and every later click queued behind them.
            if session.browser is None:
                raise ValueError("The browser is not running")
            tab = session.tabs.get(session.active)
            if tab is None:
                raise ValueError("No open tab")
            await send_input(tab.page, kind, arguments)
            return {"connected": True, "active": session.active}
        async with session.lock:
            await session.ensure()
            if kind == "navigate":
                url = str(arguments.get("url", ""))
                if urlsplit(url).scheme not in {"http", "https", "about", "file"}:
                    raise ValueError("Use an HTTP(S), file or about URL")
                await session.navigate(url)
            elif kind == "tab":
                await session.switch(str(arguments["id"]))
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
            elif kind not in {"state", "init"}:
                raise ValueError("Unknown browser action")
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
                if not 0 < size <= 100000:
                    raise ValueError("Invalid relay request size")
                command = json.loads(self.rfile.read(size))
                if not registry.get("loop"):
                    result = {"available": True, "connected": False, "starting": True}
                else:
                    future = asyncio.run_coroutine_threadsafe(action(command["action"], command.get("args", {})), registry["loop"])
                    try:
                        result = future.result(timeout=INPUT_TIMEOUT if command["action"] in INPUT else ACTION_TIMEOUT)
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
    sys.argv = [str(source), *remaining]
    try:
        original.main()
    finally:
        manifest.unlink(missing_ok=True)
        relay.shutdown()
        relay.server_close()


if __name__ == "__main__":
    main()
