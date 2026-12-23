"""Shared by the app's own tests."""
import pytest


@pytest.fixture(autouse=True, scope="session")
def application():
    """Whichever test comes first, Qt gets the application that has windows: a menu or a tray icon made under the
    bare one ends the whole run, and Qt allows no second one."""
    from PySide6.QtWidgets import QApplication
    yield QApplication.instance() or QApplication([])
