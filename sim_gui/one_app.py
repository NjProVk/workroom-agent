"""One app for a data folder: a second start of it finds the one at work and has it show its window."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QTimer
from PySide6.QtNetwork import QLocalServer, QLocalSocket

# What a program needs to open a window on this desktop, on Linux: an app that was started from an SSH line has none of it.
DESKTOP = ("DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY", "XDG_RUNTIME_DIR", "XDG_SESSION_TYPE", "XDG_CURRENT_DESKTOP", "DBUS_SESSION_BUS_ADDRESS")


def name_of(directory: Path) -> str:
    return "AgentSim-" + hashlib.sha1(str(directory.resolve()).encode()).hexdigest()[:16]


def single_instance(directory: Path, show, screen=lambda: None, around=None):
    """A second start of the app shows this one's window instead of an "already open" box, asks about the screen
    (main.py --screen, the command a key of the system's own can start), or ends this one (--quit). show() may answer with a word for that start: "take" to have
    it take this one's place. around: gets what that start has of a desktop."""
    name, server = name_of(directory), QLocalServer()
    QLocalServer.removeServer(name)
    if not server.listen(name):
        return None

    def connected():
        socket = server.nextPendingConnection()

        def read():
            asked, _space, desktop = bytes(socket.readAll()).partition(b" ")
            if asked == b"show":
                if around is not None and desktop:
                    around.update({name: str(value) for name, value in json.loads(desktop).items() if name in DESKTOP})
                if word := show():
                    socket.write(word.encode("ascii"))
                    socket.waitForBytesWritten(1000)  # this app may be about to leave
            elif asked == b"screen":
                screen()
            elif asked == b"quit":
                QTimer.singleShot(0, QCoreApplication.instance().quit)
            # The new start keeps the line open until this: its request is never cut short.
            socket.disconnectFromServer()

        socket.readyRead.connect(read)
        if socket.bytesAvailable():
            read()  # it arrived before the signal was connected

    server.newConnection.connect(connected)
    return server


def ask_running_instance(directory: Path, what=b"show") -> bool | str:
    """Tell the app already running on this data folder to show its window, to ask about the screen, or to end. False: none was reached; the
    word it answered with, if it did."""
    socket = QLocalSocket()
    socket.connectToServer(name_of(directory))
    if not socket.waitForConnected(1500):
        return False
    desktop = {name: os.environ[name] for name in DESKTOP if name in os.environ} if os.name != "nt" and what == b"show" else {}
    socket.write(what + (b" " + json.dumps(desktop).encode() if desktop else b""))
    if not socket.waitForBytesWritten(1500):
        return False
    # The running app closes the line once it has read the request.
    socket.waitForDisconnected(3000)
    return bytes(socket.readAll()).decode("ascii", "replace") or True
