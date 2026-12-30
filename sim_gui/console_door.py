"""The app's door for terminals (sim_gui/console): a socket of the system's own, which this user alone may open and no network reaches.

A console sends lines of JSON, {"id", "method", "args"}, as the page does by its web socket, and gets its answers and the news
in lines too; each is a viewer of its own (viewers.py). An app that was started for a console has no window until one is asked for
(web_host.run), and goes by itself once nobody needs it (Stays). A console that is cut off, an SSH line that broke, stops nothing.
"""
from __future__ import annotations

import os
from pathlib import Path
import time

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtNetwork import QLocalServer

from .console import place

PLENTY = 1_000_000     # bytes on their way to a console that does not take them: the chats' news wait for it
TOO_MUCH = 64_000_000  # ... and with so many its line is cut: it comes back and asks for what it shows
LONGEST = 200_000_000  # one request: a message with its pictures
ALONE = 60             # seconds the app stays once nobody needs it: the next console finds it at the ready
ON_ITS_WAY_OUT = 2     # ... and when the next thing typed is likely the command that updates it: on Windows no file of an app at work can be replaced


class Line(QObject):
    """One console."""
    def __init__(self, door, socket):
        super().__init__(door)
        self.door, self.socket, self.waiting, self.reading = door, socket, bytearray(), False
        self.viewer = door.bridge.join(self.send, full=lambda: socket.bytesToWrite() > PLENTY)
        socket.setParent(self)
        socket.readyRead.connect(self.read)
        socket.disconnected.connect(self.gone)

    def send(self, _channel, raw):
        self.socket.write(raw.encode("utf-8", "replace") + b"\n")
        if self.socket.bytesToWrite() > TOO_MUCH:
            self.socket.abort()

    def read(self):
        self.waiting += bytes(self.socket.readAll())
        if self.reading:
            return  # a request waits for something, and the next ones came meanwhile: they are taken in their order
        self.reading = True
        try:
            while self.door is not None:
                line, end, rest = self.waiting.partition(b"\n")
                if not end:
                    if len(self.waiting) > LONGEST:
                        self.socket.abort()
                    return
                self.waiting = bytearray(rest)
                self.door.bridge.serve(self.viewer, line.decode("utf-8", "replace"))
        finally:
            self.reading = False

    def gone(self):
        door, self.door = self.door, None
        if door is not None:
            door.bridge.leave(self.viewer)
            door.lines.remove(self)
            door.moved.emit()
            self.deleteLater()


class Door(QObject):
    moved = Signal()  # a console came or left

    def __init__(self, bridge, directory: Path):
        super().__init__(bridge)
        self.bridge, self.lines, self.trouble, self.going = bridge, [], "", None
        bridge.door = self
        self.server = QLocalServer(self)
        self.server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        self.server.newConnection.connect(self.accept)
        for address in place.doors(directory):
            if os.name != "nt" and Path(address).parent == place.own_corner() and not self.corner(Path(address).parent):
                continue
            QLocalServer.removeServer(address)  # of an app that did not close: this one holds the folder's lock now
            if self.server.listen(address):
                break
            self.trouble = f"{address}: {self.server.errorString()}"
        else:
            print("No terminal can reach the app: " + self.trouble)

    @staticmethod
    def corner(folder: Path) -> bool:
        try:
            folder.mkdir(mode=0o700, exist_ok=True)
        except OSError:
            return False
        return place.is_own(folder)

    def accept(self):
        while socket := self.server.nextPendingConnection():
            line = Line(self, socket)
            self.lines.append(line)
            self.moved.emit()
            line.read()  # what came before the signal was connected

    def close(self, why="closed"):
        """The app ends: the consoles hear why (moved: another one takes its place, and they go over to it)."""
        self.server.close()
        if self.going is not None:
            self.going.stop()
        for line in list(self.lines):
            line.send("c", '{"type": "app_gone", "payload": "%s"}' % why)
            line.socket.waitForBytesWritten(300)
            line.socket.disconnectFromServer()


    def let_go(self, then, soonest=1.5, latest=10.0):
        """The app is about to be replaced by a newer one, whose installer waits for its files: the consoles' programs hold them too. Each keeps
        what is being written in it, and ends. then(): once they have, or when that takes too long."""
        self.server.close()
        for line in list(self.lines):
            line.send("c", '{"type": "app_gone", "payload": "update"}')
        begun, ended, self.going = time.monotonic(), [], QTimer(self)

        def look():
            now = time.monotonic()
            if not self.lines:
                ended.append(now)
            if now - begun >= latest or now - begun >= soonest and ended and now - ended[0] >= 0.5:  # a program ends a moment after its line
                self.going.stop()
                then()
        self.going.timeout.connect(look)
        self.going.start(50)


class Stays(QObject):
    """How long the app stays when no window of it is open: while a console is, while a chat works (its console may have been cut off, and
    comes back), and a little longer, so that the next console need not wait for a start."""
    def __init__(self, door, window, leave, alone=ALONE):
        """window(): whether there is a window, or a tray icon that opens one. leave(): ends the app."""
        super().__init__(door)
        self.door, self.window, self.leave, self.alone, self.since = door, window, leave, alone, time.monotonic()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.look)
        self.timer.start(1000)

    def look(self):
        if self.door.lines or self.window() or self.door.bridge.at_work():
            self.since = time.monotonic()
        elif time.monotonic() - self.since >= (min(self.alone, ON_ITS_WAY_OUT) if self.door.bridge.told_of_command else self.alone):
            self.timer.stop()
            self.leave()
