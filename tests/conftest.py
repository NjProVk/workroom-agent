"""Shared by the app's own tests."""
import sys

import pytest


def pytest_configure(config):
    config.addinivalue_line("markers", "real_servers: whether anybody listens at a model server's address is asked for real")


@pytest.fixture(autouse=True, scope="session")
def application():
    """Whichever test comes first, Qt gets the application that has windows: a menu or a tray icon made under the
    bare one ends the whole run, and Qt allows no second one."""
    from PySide6.QtWidgets import QApplication
    yield QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def servers_that_answer(request, monkeypatch):
    """The addresses of most checks are made up, and nobody listens there: a message to such a server would wait for it (sim_gui/server_wait.py)
    instead of going out, and the address may be that of a server somebody really has. The checks of the waiting itself ask for the truth."""
    waiting = sys.modules.get("sim_gui.server_wait")
    if waiting is not None and not request.node.get_closest_marker("real_servers"):
        monkeypatch.setattr(waiting.ServerWait, "must_wait", lambda *_args: False)
        monkeypatch.setattr(waiting.ServerWait, "fell", lambda *_args: False)
