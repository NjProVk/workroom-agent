"""The servers that come with the app, in a copy that uv, pipx or pip has installed: what they run on is brought in at its first start
(agent_sim/core/server_packages.py), one server after another, while the app is used already."""
from __future__ import annotations

import threading

from PySide6.QtCore import QObject, Signal

from agent_sim.core import own_files, server_packages
from agent_sim.core.bundled_servers import bundled_servers


class OwnServers(QObject):
    came = Signal(str)  # what is wrong; "": one more server is there, or all of them

    def __init__(self, bridge):
        super().__init__(bridge)
        self.bridge, self.held, self.trouble, self.thread, self.closed = bridge, [], "", None, False
        self.came.connect(self.told)

    def begin(self) -> None:
        if (self.thread is None or not self.thread.is_alive()) and server_packages.missing():
            self.trouble = ""
            self.thread = threading.Thread(target=self.work, name="own-servers", daemon=True)
            self.thread.start()
            self.told("")

    def work(self) -> None:
        for name in server_packages.missing():
            if self.closed:
                return
            try:
                server_packages.bring(name, held=self.held)
            except Exception as error:  # noqa: BLE001 - offline, most often: the others would not come either
                if not self.closed:
                    self.came.emit(str(error) or type(error).__name__)
                return
            self.came.emit("")

    def told(self, trouble: str) -> None:
        self.trouble = trouble
        self.bridge.notify("own_servers", self.state())

    def state(self) -> dict:
        return {"coming": server_packages.missing(), "trouble": self.trouble}

    @staticmethod
    def mark() -> dict:
        """Among an engine's options: one that began before a server came makes way for the next, which has it."""
        return {"own_servers": sorted(bundled_servers())} if own_files.installer() else {}

    def close(self) -> None:
        self.closed = True
        for process in self.held:
            process.kill()
