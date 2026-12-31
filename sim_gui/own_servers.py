"""The servers that come with the app, in a copy that uv, pipx or pip has installed: what they run on is brought in at its first start
(agent_sim/core/server_packages.py), one server after another, while the app is used already."""
from __future__ import annotations

import os
import threading

from PySide6.QtCore import QObject, Signal

from agent_sim.core import own_files, server_packages
from agent_sim.core.bundled_servers import bundled_servers
from .services import browsers


class OwnServers(QObject):
    came = Signal(str)  # what is wrong; "": one more server is there, or all of them

    def __init__(self, bridge):
        super().__init__(bridge)
        self.bridge, self.held, self.trouble, self.thread, self.closed = bridge, [], "", None, False
        self.page = False  # whether somebody has the app's page before them, and not a terminal alone
        self.came.connect(self.told)

    def due(self) -> list[str]:
        """Those to be brought in now: the internet at once, another when it is switched on, and all of them once there is a window, where
        they can be. For a terminal alone they are 230 MB that it may never need."""
        values, idle = self.bridge.settings.values, self.idle()
        on = {"network", *(values.get("mcp_enabled") or []), *(["machine-pilot"] if values.get("devices_enabled") else [])}
        return [name for name in server_packages.missing() if (self.page or name in on) and name not in idle]

    @staticmethod
    def idle() -> list[str]:
        """Those that are neither brought in nor offered, for they would find nothing to work on: a container has no screen, and a browser only
        where somebody has put one in."""
        if not os.environ.get("WORKROOM_CONTAINER"):
            return []
        return [name for name in server_packages.missing() if name == "desktop-pilot" or name == "browser" and not browsers.find_browser()]

    def begin(self) -> None:
        if (self.thread is None or not self.thread.is_alive()) and self.due():
            self.trouble = ""
            self.thread = threading.Thread(target=self.work, name="own-servers", daemon=True)
            self.thread.start()
            self.told("")

    def work(self) -> None:
        while not self.closed and (left := self.due()):
            try:
                server_packages.bring(left[0], held=self.held, stopped=lambda: self.closed)
            except Exception as error:  # noqa: BLE001 - offline, most often: the others would not come either
                if not self.closed:
                    self.came.emit(str(error) or type(error).__name__)
                return
            if not self.closed:
                self.came.emit("")

    def told(self, trouble: str) -> None:
        self.trouble = trouble
        self.bridge.devices.apply()  # one of them is what Settings -> Devices runs on
        self.bridge.devices.tell()
        self.bridge.notify("own_servers", self.state())

    def state(self) -> dict:
        return {"coming": self.due(), "trouble": self.trouble}

    @staticmethod
    def mark() -> dict:
        """Among an engine's options: one that began before a server came makes way for the next, which has it."""
        return {"own_servers": sorted(bundled_servers())} if own_files.installer() else {}

    def close(self) -> None:
        self.closed = True
        for process in self.held:
            process.kill()
