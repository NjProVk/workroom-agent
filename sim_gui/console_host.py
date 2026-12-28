"""The app a console has started (sim_gui/console/link.py): the same app, with no window until somebody asks for one.

It goes on when that console is cut off, and leaves by itself once nobody needs it (console_door.Stays). Somebody who opens the app
meanwhile gets the window over the same chats.
"""
from __future__ import annotations

from PySide6.QtCore import QCoreApplication, QTimer

from .console_door import ALONE, Door, Stays
from .one_app import single_instance


def run_for_consoles(settings, start, frontend, icon, browser, alone=ALONE):
    """start(): the bridge. browser(): the program that draws the window, or None. When this process has no screen (it was started from an
    SSH line) and nothing goes on that would be lost, it leaves its place to the start that asks for a window; else the window opens on
    the screen of that start."""
    application, host, around, why = QCoreApplication.instance(), None, {}, "closed"
    bridge = start()
    door = Door(bridge, settings.directory)

    def show():
        nonlocal host, why
        from . import web_host
        program = browser()
        if (web_host.blind() or program is None) and not bridge.at_work():
            why = "moved"
            QTimer.singleShot(0, application.quit)
            return "take"
        if program is None:
            return "busy"
        if host is None:
            host = web_host.make_window(settings, frontend, icon())
            host.goes_on = lambda: True  # Stays says when the app goes
            bridge.blind, bridge.on_that_screen = web_host.blind, lambda: host.around
            web_host.dress_window(host, settings, bridge, icon())
            host.executable = program
        host.around = dict(around)
        host.show_window()
        return ""
    server = single_instance(settings.directory, show, around=around)
    bridge.has_window = lambda: host is not None and (host.is_open() or host.tray.keeps_running())
    stays = Stays(door, bridge.has_window, application.quit, alone)
    code = application.exec()
    stays.timer.stop()
    if server is not None:
        server.close()
    door.close(why)
    bridge.close()
    if host is not None:
        host.close()
    return code
