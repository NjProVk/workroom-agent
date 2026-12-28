"""The window's page for a browser at the other end of an SSH line (workroom serve): the same page over the same chats, while the app itself has no
screen. It is at 127.0.0.1 alone, so only that line leads to it; and since others may be logged in to this computer, a code lets one browser in, once
and for a few minutes. A browser that is in stays in through a reload, by a word of its own that it keeps for its tab.

One port is all: an SSH line carries one, so the page's socket goes over the port of its files.
"""
from __future__ import annotations

import json
import math
import os
from pathlib import Path
import re
import secrets
import selectors
import socket
import threading
import time
from urllib.parse import parse_qs, urlsplit

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtNetwork import QHostAddress
from PySide6.QtWebSockets import QWebSocketServer

from .page_server import PageServer, static_handler
from .services import themes

PORT, PORTS = 8770, 30        # the usual one, and how many are tried when it is taken
LETTERS = "23456789abcdefghjkmnpqrstuvwxyz"  # none is taken for another
LIFE, TRIES = 600, 10         # seconds a code lets somebody in, and wrong ones after which it does not
AWAY = 12 * 3600              # seconds a browser may be gone and still come back
OWN_HOST = re.compile(r"(?:127\.0\.0\.1|localhost):\d{1,5}")  # whatever port the line begins at on the other computer
PLENTY = 8_000_000            # bytes on their way to a browser that does not take them: the chats' news wait


def no_project(folder: str) -> bool:
    """The home folder, what it lies in, the root of a disk: a terminal opens there, and nobody has an agent work on all of it."""
    path, home = (Path(os.path.realpath(one)) for one in (folder, Path.home()))
    return path == path.parent or path in (home, *home.parents)


class Doorkeeper:
    """Who comes in: the code that is good now, and the browsers that are in."""
    def __init__(self, clock=time.time):
        self.clock, self.inside, self.life = clock, {}, LIFE
        self.anew()

    def lives(self, lasting: bool) -> None:
        """lasting: the code is good until it is used, for nobody sits before the terminal it is shown in: that is the journal of a service."""
        if (life := math.inf if lasting else LIFE) != self.life:
            self.life = life
            self.anew()

    def anew(self) -> None:
        letters = "".join(secrets.choice(LETTERS) for _ in range(8))
        self.code, self.until, self.tries = f"{letters[:4]}-{letters[4:]}", self.clock() + self.life, 0

    def current(self) -> str:
        if self.clock() >= self.until:
            self.anew()
        return self.code

    def take(self, code: str) -> str:
        """The word that lets this browser in again, for a code that is right; "": it is not."""
        right = secrets.compare_digest(self.current().encode(), code.strip().lower().encode("utf-8", "replace"))
        if not right:
            self.tries += 1
            if self.tries >= TRIES:
                self.anew()
            return ""
        self.anew()
        word = secrets.token_urlsafe(32)
        self.inside[word] = self.clock()
        return word

    def knows(self, word: str) -> bool:
        now = self.clock()
        self.inside = {one: seen for one, seen in self.inside.items() if now - seen < AWAY}
        if word not in self.inside:
            return False
        self.inside[word] = now
        return True


class Files(PageServer):
    """On a port that is told to people. On Windows two programs could listen at one otherwise, and the wrong one be asked for a code."""
    allow_reuse_address = os.name != "nt"
    daemon_threads = True


def handler(frontend, theme, favicon, media, language, still, inner: int):
    base = static_handler(frontend, theme, favicon, media, language, still, served=True)

    class Served(base):
        timeout = 30  # seconds for a request to be said
        disable_nagle_algorithm = True  # an answer that is being written goes over a few letters at a time

        def from_the_app(self):
            """This page, by the address it was given; not a site that found the port, and no name that somebody has led here."""
            return bool(OWN_HOST.fullmatch(self.headers.get("Host") or "")) and self.headers.get("Sec-Fetch-Site") in (None, "none", "same-origin")

        def do_GET(self):
            if "websocket" in (self.headers.get("Upgrade") or "").lower():
                return self.relay()
            return super().do_GET()

        def relay(self):
            """The page's socket goes on to the app's own (QWebSocketServer), byte by byte, both ways, until either ends."""
            self.close_connection = True
            if not self.from_the_app() or urlsplit(self.headers.get("Origin") or "").netloc != self.headers.get("Host"):
                self.send_error(404)
                return
            try:
                with socket.create_connection(("127.0.0.1", inner), timeout=10) as inside, selectors.DefaultSelector() as ready:
                    inside.settimeout(None)
                    inside.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, True)
                    self.connection.settimeout(None)
                    asked = "".join(f"{name}: {value}\r\n" for name, value in self.headers.items())
                    inside.sendall(self.raw_requestline + asked.encode("latin-1", "replace") + b"\r\n")
                    for one, other in ((self.connection, inside), (inside, self.connection)):
                        ready.register(one, selectors.EVENT_READ, other)
                    while True:
                        for end, _events in ready.select():
                            data = end.fileobj.recv(1 << 16)
                            if not data:
                                return
                            end.data.sendall(data)
            except (OSError, ValueError):
                pass  # one of the two is gone
    return Served


class Visitor(QObject):
    """One browser that is in."""
    def __init__(self, served, page, word: str):
        super().__init__(served)
        self.served, self.page, self.word = served, page, word
        self.viewer = served.bridge.join(self.send, full=lambda: page.bytesToWrite() > PLENTY)
        self.viewer.draws_page, self.viewer.terminal = True, served.terminal
        self.viewer.folder, self.viewer.space = served.chosen.get(word, (served.folder, None))
        self.viewer.chose = lambda: served.chosen.update({word: (self.viewer.folder, self.viewer.space)})
        page.setOutgoingFrameSize(64 * 1024 * 1024)
        page.textMessageReceived.connect(lambda raw: served.bridge.serve(self.viewer, raw))
        page.disconnected.connect(self.gone)

    def send(self, channel, raw):
        self.page.sendTextMessage(channel + raw)

    def gone(self):
        if self in self.served.visitors:
            self.served.visitors.remove(self)
            self.served.bridge.leave(self.viewer)
            self.served.changed.emit()
            self.page.deleteLater()
            self.deleteLater()


class Served(QObject):
    changed = Signal()  # the code is another one, or a browser came or left

    def __init__(self, bridge, frontend, port: int = PORT, favicon: bytes = b""):
        super().__init__(bridge)
        self.bridge, self.visitors, self.door = bridge, [], Doorkeeper()
        self.folder, self.terminal = None, ""  # where new chats begin, None: as in the window; the environment of their engines (viewers.py)
        self.chosen = {}                       # {the word of a browser: the folder and the workspace chosen in it}, for when it is reloaded
        self.sockets = QWebSocketServer("Workroom", QWebSocketServer.SslMode.NonSecureMode, self)
        if not self.sockets.listen(QHostAddress.SpecialAddress.LocalHost, 0):
            raise OSError(self.sockets.errorString())
        self.sockets.newConnection.connect(self.accept)
        values = bridge.settings.values
        made = handler(frontend, themes.base_of(values, False), favicon, lambda ticket: bridge.media_file(ticket), values.get("language") or "en", bool(values.get("less_motion")), self.sockets.serverPort())
        self.pages = None
        for one in range(port, port + PORTS) if port else (0,):
            try:
                self.pages = Files(("127.0.0.1", one), made)
                break
            except OSError as error:
                trouble = error
        if self.pages is None:
            self.sockets.close()
            raise OSError(f"127.0.0.1:{port}: {trouble}")
        self.port = self.pages.server_port
        threading.Thread(target=self.pages.serve_forever, name="served-page", daemon=True).start()
        self.timer = QTimer(self)  # a code that has run out gives way to another by itself
        self.timer.timeout.connect(self.look)
        self.timer.start(5000)
        self.shown = self.door.code

    def look(self):
        if self.door.current() != self.shown:
            self.shown = self.door.code
            self.changed.emit()

    def state(self) -> dict:
        code = self.door.current()
        self.shown = code
        return {"port": self.port, "url": f"http://127.0.0.1:{self.port}/#{code}", "visitors": len(self.visitors)}

    def accept(self):
        page = self.sockets.nextPendingConnection()
        asked = parse_qs(page.requestUrl().query())
        word, code = ((asked.get(name) or [""])[0] for name in ("word", "code"))
        if not (word and self.door.knows(word)):
            word = self.door.take(code) if code else ""
        if not word:
            page.sendTextMessage("n" + json.dumps({"why": "wrong" if code else "none"}))
            page.close()
            page.deleteLater()
            self.look()
            return
        page.sendTextMessage("w" + json.dumps({"word": word}))
        self.visitors.append(Visitor(self, page, word))
        self.shown = ""
        self.changed.emit()

    def close(self):
        self.timer.stop()
        for one in list(self.visitors):
            one.page.close()
            one.gone()
        self.sockets.close()
        threading.Thread(target=self.pages.shutdown, daemon=True).start()
        self.pages.server_close()
